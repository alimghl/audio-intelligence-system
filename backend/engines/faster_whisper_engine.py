"""Local speech-to-text with faster-whisper (CTranslate2), batched for speed."""

import ctypes
import subprocess  # noqa: S404 - fixed argument list, never a shell
import sys
import threading
import time
import wave
from collections.abc import Iterable
from pathlib import Path

import numpy as np
from faster_whisper import BatchedInferencePipeline, WhisperModel
from faster_whisper.transcribe import Segment as WhisperSegment
from faster_whisper.utils import download_model

from backend.engines.base import Transcription
from backend.engines.device import DeviceChoice, resolve_device
from backend.errors import PermanentError, TransientError
from backend.observability import get_logger
from backend.schemas import EngineInfo, Segment

log = get_logger(__name__)

_SAMPLE_RATE = 16_000
_CUDA_LIBS = ("libcublas.so.12",)
PRELOADED_MODELS_DIR = Path("/opt/models")


def check_cuda_libs() -> None:
    """Raise OSError if a CUDA library CTranslate2 needs cannot be loaded (Linux only)."""
    if not sys.platform.startswith("linux"):
        return
    for name in _CUDA_LIBS:
        ctypes.CDLL(name)


def load_audio(path: Path) -> np.ndarray:
    """Return 16 kHz mono float32 samples, the input format Whisper expects.

    The pipeline always passes normalized 16 kHz mono WAV, which is read directly. Anything
    else (e.g. a file given to the CLI) is decoded with ffmpeg. We avoid faster-whisper's own
    PyAV decoder, which is not compatible with PyAV 15+.
    """
    try:
        with wave.open(str(path), "rb") as wav:
            if (wav.getframerate(), wav.getnchannels(), wav.getsampwidth()) == (_SAMPLE_RATE, 1, 2):
                pcm = wav.readframes(wav.getnframes())
                return np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
    except wave.Error, EOFError:
        pass  # not a plain PCM WAV; let ffmpeg handle it

    command = [
        "ffmpeg", "-nostdin", "-loglevel", "error", "-i", str(path),
        "-f", "s16le", "-ac", "1", "-ar", str(_SAMPLE_RATE), "-",
    ]  # fmt: skip
    try:
        completed = subprocess.run(command, capture_output=True, timeout=1800, check=False)  # noqa: S603
    except subprocess.TimeoutExpired as exc:
        raise TransientError("decoding audio timed out") from exc
    if completed.returncode != 0 or not completed.stdout:
        detail = completed.stderr.decode(errors="replace").strip().splitlines()
        raise PermanentError(f"cannot decode audio: {detail[-1] if detail else 'no audio data'}")
    return np.frombuffer(completed.stdout, dtype=np.int16).astype(np.float32) / 32768.0


def to_segments(raw: Iterable[WhisperSegment]) -> list[Segment]:
    """Map engine segments to our schema: skip empty text, ids 0..n-1, end >= start."""
    segments: list[Segment] = []
    for item in raw:
        text = item.text.strip()
        if not text:
            continue
        start = max(0.0, round(item.start, 3))
        end = max(start, round(item.end, 3))
        segments.append(
            Segment(
                id=len(segments),
                start=start,
                end=end,
                text=text,
                avg_logprob=round(item.avg_logprob, 4),
            )
        )
    return segments


class FasterWhisperTranscriber:
    name = "faster_whisper"

    def __init__(
        self,
        model: str = "small",
        device: str = "auto",
        compute_type: str = "auto",
        batch_size: int = 4,
        download_root: str | None = None,
    ) -> None:
        self._model_name = model
        self._download_root = download_root
        self._device = device
        self._compute_type = compute_type
        self._batch_size = batch_size
        self._pipeline: BatchedInferencePipeline | None = None
        self._choice: DeviceChoice | None = None
        self._lock = threading.Lock()

    def load(self) -> None:
        self._ensure_loaded()

    def _ensure_loaded(self) -> BatchedInferencePipeline:
        if self._pipeline is not None:
            return self._pipeline
        with self._lock:
            if self._pipeline is None:
                self._choice, model = self._load_with_fallback()
                self._pipeline = BatchedInferencePipeline(model)
        return self._pipeline

    def _load_with_fallback(self) -> tuple[DeviceChoice, WhisperModel]:
        choice = resolve_device(self._device, self._compute_type)
        if choice.device != "cuda":
            return choice, self._build(choice)
        try:
            check_cuda_libs()
            return choice, self._build(choice)
        except Exception as exc:
            if self._device == "cuda":
                raise
            log.warning("stt_gpu_unavailable_using_cpu", error=str(exc))
            cpu = resolve_device("cpu", "auto")
            return cpu, self._build(cpu)

    def _resolve_model_source(self) -> tuple[str, str | None]:
        """Prefer an already-cached model, then the image-preloaded dir, else download."""
        if self._download_root:
            try:
                cached = download_model(
                    self._model_name, cache_dir=self._download_root, local_files_only=True
                )
                return cached, self._download_root
            except Exception:  # noqa: S110 - cache miss; fall back to preloaded or download
                pass
        preloaded = PRELOADED_MODELS_DIR / self._model_name
        if (preloaded / "model.bin").is_file():
            return str(preloaded), None
        return self._model_name, self._download_root

    def _build(self, choice: DeviceChoice) -> WhisperModel:
        """Load the model and run it once on silence, surfacing GPU problems now."""
        started = time.perf_counter()
        model_source, download_root = self._resolve_model_source()
        model = WhisperModel(
            model_source,
            device=choice.device,
            compute_type=choice.compute_type,
            download_root=download_root,
        )
        silence = np.zeros(_SAMPLE_RATE, dtype=np.float32)
        warmup, _ = model.transcribe(silence, language="en", beam_size=1, vad_filter=False)
        list(warmup)
        log.info(
            "stt_model_ready",
            model=self._model_name,
            device=choice.device,
            compute_type=choice.compute_type,
            load_s=round(time.perf_counter() - started, 2),
        )
        return model

    @property
    def info(self) -> EngineInfo:
        choice = self._choice
        return EngineInfo(
            name=self.name,
            model=self._model_name,
            device=choice.device if choice else self._device,
            compute_type=choice.compute_type if choice else self._compute_type,
        )

    def transcribe(self, audio_path: Path, *, language: str | None = None) -> Transcription:
        if not audio_path.is_file():
            raise PermanentError(f"audio file not found: {audio_path.name}")
        samples = load_audio(audio_path)
        pipeline = self._ensure_loaded()
        started = time.perf_counter()
        try:
            raw, info = pipeline.transcribe(
                samples,
                language=language,
                batch_size=self._batch_size,
                vad_filter=True,
                without_timestamps=False,
            )
            segments = to_segments(raw)
        except RuntimeError as exc:
            message = str(exc)
            if "CUDA" in message or "out of memory" in message.lower():
                raise TransientError(f"GPU error during transcription: {message}") from exc
            raise

        detected, probability = info.language, info.language_probability
        if language:
            # With a language given the model does not identify one, so ask it separately.
            # This is what lets us warn when the wrong language was chosen.
            detected, probability = self._identify_language(samples)

        log.info(
            "stt_transcribed",
            audio_s=round(info.duration, 1),
            speech_s=round(info.duration_after_vad, 1),
            segments=len(segments),
            language=info.language,
            detected_language=detected,
            language_probability=round(probability, 3) if probability is not None else None,
            took_s=round(time.perf_counter() - started, 2),
        )
        return Transcription(
            segments=segments,
            language=info.language,
            duration=round(info.duration, 3),
            engine=self.info,
            detected_language=detected,
            language_probability=round(probability, 4) if probability is not None else None,
            speech_s=round(info.duration_after_vad, 3),
        )

    def _identify_language(self, samples: np.ndarray) -> tuple[str | None, float | None]:
        """Ask the model what language it hears. Never fails the job: this is only a check."""
        try:
            pipeline = self._ensure_loaded()
            code, probability, _ = pipeline.model.detect_language(
                samples, vad_filter=True, language_detection_segments=2
            )
        except Exception as exc:
            log.warning("language_check_failed", error=str(exc))
            return None, None
        return code, float(probability)
