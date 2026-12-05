import wave
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from backend.config import get_settings
from backend.engines import faster_whisper_engine as fw
from backend.engines.base import Transcriber
from backend.engines.device import DeviceChoice
from backend.engines.factory import get_transcriber
from backend.engines.fake import FakeTranscriber
from backend.errors import PermanentError, TransientError
from tests.backend.helpers import requires_ffmpeg


def _write_wav(path: Path, seconds: float, rate: int = 16_000) -> Path:
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(b"\x00\x00" * int(seconds * rate))
    return path


def _raw(start: float, end: float, text: str, logprob: float = -0.2) -> SimpleNamespace:
    return SimpleNamespace(start=start, end=end, text=text, avg_logprob=logprob)


def test_fake_segments_cover_the_whole_file(tmp_path: Path) -> None:
    result = FakeTranscriber(segment_s=5).transcribe(_write_wav(tmp_path / "a.wav", 12))

    assert result.duration == 12
    assert [(segment.id, segment.start, segment.end) for segment in result.segments] == [
        (0, 0, 5),
        (1, 5, 10),
        (2, 10, 12),
    ]
    assert result.engine.name == "fake"


def test_fake_rejects_missing_and_corrupt_files(tmp_path: Path) -> None:
    engine = FakeTranscriber()
    with pytest.raises(PermanentError):
        engine.transcribe(tmp_path / "missing.wav")
    bad = tmp_path / "bad.wav"
    bad.write_bytes(b"not a wav")
    with pytest.raises(PermanentError):
        engine.transcribe(bad)


def test_engines_satisfy_the_protocol() -> None:
    assert isinstance(FakeTranscriber(), Transcriber)
    assert isinstance(fw.FasterWhisperTranscriber(), Transcriber)


def test_to_segments_cleans_and_renumbers() -> None:
    segments = fw.to_segments(
        [
            _raw(0.0, 2.5004, "  Hello there. "),
            _raw(2.5, 3.0, "   "),
            _raw(3.0, 2.9, "Short."),
        ]
    )

    assert [(segment.id, segment.start, segment.end, segment.text) for segment in segments] == [
        (0, 0.0, 2.5, "Hello there."),
        (1, 3.0, 3.0, "Short."),
    ]


def _fake_build(fail_on_cuda: bool):
    calls: list[str] = []

    def build(self: fw.FasterWhisperTranscriber, choice: DeviceChoice) -> object:
        calls.append(choice.device)
        if choice.device == "cuda" and fail_on_cuda:
            raise RuntimeError("CUDA failed with error no kernel image is available")
        return object()

    return build, calls


@pytest.fixture
def gpu_visible(monkeypatch: pytest.MonkeyPatch) -> None:
    def resolve(requested: str = "auto", compute_type: str = "auto") -> DeviceChoice:
        if requested == "cpu":
            return DeviceChoice("cpu", "int8")
        return DeviceChoice("cuda", "int8_float16")

    monkeypatch.setattr(fw, "resolve_device", resolve)
    monkeypatch.setattr(fw, "check_cuda_libs", lambda: None)


@pytest.mark.usefixtures("gpu_visible")
def test_auto_falls_back_to_cpu_when_gpu_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    build, calls = _fake_build(fail_on_cuda=True)
    monkeypatch.setattr(fw.FasterWhisperTranscriber, "_build", build)

    engine = fw.FasterWhisperTranscriber(device="auto")
    engine.load()
    engine.load()

    assert calls == ["cuda", "cpu"]
    assert engine.info.device == "cpu"
    assert engine.info.compute_type == "int8"


@pytest.mark.usefixtures("gpu_visible")
def test_auto_falls_back_when_cuda_libs_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    build, calls = _fake_build(fail_on_cuda=False)
    monkeypatch.setattr(fw.FasterWhisperTranscriber, "_build", build)

    def missing() -> None:
        raise OSError("libcublas.so.12: cannot open shared object file")

    monkeypatch.setattr(fw, "check_cuda_libs", missing)

    engine = fw.FasterWhisperTranscriber(device="auto")
    engine.load()

    assert calls == ["cpu"]


@pytest.mark.usefixtures("gpu_visible")
def test_explicit_cuda_fails_fast(monkeypatch: pytest.MonkeyPatch) -> None:
    build, calls = _fake_build(fail_on_cuda=True)
    monkeypatch.setattr(fw.FasterWhisperTranscriber, "_build", build)

    with pytest.raises(RuntimeError, match="CUDA"):
        fw.FasterWhisperTranscriber(device="cuda").load()
    assert calls == ["cuda"]


class _RaisingPipeline:
    def __init__(self, exc: Exception) -> None:
        self.exc = exc

    def transcribe(self, *args: object, **kwargs: object) -> object:
        raise self.exc


def test_gpu_errors_are_transient(tmp_path: Path) -> None:
    engine = fw.FasterWhisperTranscriber()
    engine._pipeline = _RaisingPipeline(RuntimeError("CUDA failed with error out of memory"))  # type: ignore[assignment]

    with pytest.raises(TransientError):
        engine.transcribe(_write_wav(tmp_path / "a.wav", 1))


def test_load_audio_reads_normalized_wav_directly(tmp_path: Path) -> None:
    samples = fw.load_audio(_write_wav(tmp_path / "a.wav", 2))
    assert samples.dtype == np.float32
    assert len(samples) == 32_000


@requires_ffmpeg
def test_load_audio_decodes_other_formats_with_ffmpeg(tmp_path: Path) -> None:
    samples = fw.load_audio(_write_wav(tmp_path / "a.wav", 1.5, rate=44_100))
    assert abs(len(samples) - 24_000) < 50


@requires_ffmpeg
def test_undecodable_audio_is_permanent(tmp_path: Path) -> None:
    broken = tmp_path / "broken.mp3"
    broken.write_bytes(b"\x00" * 2048)
    engine = fw.FasterWhisperTranscriber()
    engine._pipeline = _RaisingPipeline(AssertionError("must not be reached"))  # type: ignore[assignment]

    with pytest.raises(PermanentError, match="cannot decode audio"):
        engine.transcribe(broken)


def test_transcribe_missing_file_is_permanent(tmp_path: Path) -> None:
    with pytest.raises(PermanentError):
        fw.FasterWhisperTranscriber().transcribe(tmp_path / "nope.wav")


def test_unknown_runtime_errors_are_not_hidden(tmp_path: Path) -> None:
    engine = fw.FasterWhisperTranscriber()
    engine._pipeline = _RaisingPipeline(RuntimeError("something else"))  # type: ignore[assignment]

    with pytest.raises(RuntimeError, match="something else"):
        engine.transcribe(_write_wav(tmp_path / "a.wav", 1))


@pytest.fixture
def fresh_factory(monkeypatch: pytest.MonkeyPatch):
    def _set(engine: str) -> None:
        monkeypatch.setenv("STT_ENGINE", engine)
        get_settings.cache_clear()
        get_transcriber.cache_clear()

    yield _set
    get_settings.cache_clear()
    get_transcriber.cache_clear()


def test_factory_returns_one_cached_engine(fresh_factory) -> None:
    fresh_factory("fake")
    first = get_transcriber()
    assert isinstance(first, FakeTranscriber)
    assert get_transcriber() is first


def test_factory_faster_whisper_is_lazy(fresh_factory) -> None:
    fresh_factory("faster_whisper")
    engine = get_transcriber()
    assert isinstance(engine, fw.FasterWhisperTranscriber)
    assert engine._pipeline is None


# ---------- language check ----------


class _FakePipeline:
    """Stands in for faster-whisper's batched pipeline: fixed output, scripted language check."""

    def __init__(self, detected: tuple[str, float] | Exception, info_language: str = "hi") -> None:
        self.detected = detected
        self.info = SimpleNamespace(
            language=info_language,
            language_probability=1.0,
            duration=30.0,
            duration_after_vad=20.0,
        )
        self.model = self

    def transcribe(self, *args: object, **kwargs: object):
        return iter([_raw(0.0, 2.0, "word")]), self.info

    def detect_language(self, *args: object, **kwargs: object):
        if isinstance(self.detected, Exception):
            raise self.detected
        return self.detected[0], self.detected[1], []


def _engine_with(pipeline: _FakePipeline) -> fw.FasterWhisperTranscriber:
    engine = fw.FasterWhisperTranscriber()
    engine._pipeline = pipeline  # type: ignore[assignment]
    return engine


def test_a_chosen_language_is_cross_checked_against_what_the_model_hears(tmp_path: Path) -> None:
    engine = _engine_with(_FakePipeline(("en", 0.93)))

    result = engine.transcribe(_write_wav(tmp_path / "a.wav", 1), language="hi")

    assert result.language == "hi"  # decoded as the user asked
    assert result.detected_language == "en"  # but the model hears English
    assert result.language_probability == 0.93
    assert result.speech_s == 20.0


def test_automatic_detection_reuses_the_models_own_answer(tmp_path: Path) -> None:
    pipeline = _FakePipeline(RuntimeError("must not be called"), info_language="ur")
    pipeline.info.language_probability = 0.88

    result = _engine_with(pipeline).transcribe(_write_wav(tmp_path / "a.wav", 1))

    assert (result.language, result.detected_language) == ("ur", "ur")
    assert result.language_probability == 0.88


def test_a_failing_language_check_never_fails_the_transcription(tmp_path: Path) -> None:
    engine = _engine_with(_FakePipeline(RuntimeError("encoder exploded")))

    result = engine.transcribe(_write_wav(tmp_path / "a.wav", 1), language="hi")

    assert len(result.segments) == 1
    assert result.detected_language is None
    assert result.language_probability is None


def test_resolve_model_source_uses_preloaded_when_cache_empty(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    preloaded = tmp_path / "opt_models"
    (preloaded / "small").mkdir(parents=True)
    (preloaded / "small" / "model.bin").write_bytes(b"weights")
    monkeypatch.setattr(fw, "PRELOADED_MODELS_DIR", preloaded)

    def miss(*args: object, **kwargs: object) -> str:
        raise FileNotFoundError("not cached")

    monkeypatch.setattr(fw, "download_model", miss)

    engine = fw.FasterWhisperTranscriber(model="small", download_root=str(tmp_path / "hub"))
    assert engine._resolve_model_source() == (str(preloaded / "small"), None)

    other = fw.FasterWhisperTranscriber(model="medium", download_root=str(tmp_path / "hub"))
    assert other._resolve_model_source() == ("medium", str(tmp_path / "hub"))


def test_resolve_model_source_prefers_populated_cache(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    preloaded = tmp_path / "opt_models"
    (preloaded / "small").mkdir(parents=True)
    (preloaded / "small" / "model.bin").write_bytes(b"weights")
    monkeypatch.setattr(fw, "PRELOADED_MODELS_DIR", preloaded)

    cached_dir = str(
        tmp_path / "hub" / "models--Systran--faster-whisper-small" / "snapshots" / "abc"
    )
    monkeypatch.setattr(fw, "download_model", lambda *a, **kw: cached_dir)

    engine = fw.FasterWhisperTranscriber(model="small", download_root=str(tmp_path / "hub"))
    assert engine._resolve_model_source() == (cached_dir, str(tmp_path / "hub"))
