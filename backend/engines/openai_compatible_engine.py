"""Speech-to-text through any OpenAI-compatible transcription API.

Works with every service that implements `POST {base_url}/audio/transcriptions` the way the
OpenAI API does: hosted ones (Groq, OpenAI, others) and self-hosted Whisper servers. The
address, model, key, upload format and limits all come from settings; nothing here is tied
to one provider.

Each call sends one file (in the pipeline: one piece of at most about JOB_CHUNK_S seconds),
re-encoded in the configured format, and asks for `verbose_json` with segment timestamps.
That response format is part of the API contract this engine needs: a model that cannot
return segments with timestamps is rejected with a readable error.

These APIs return no language confidence and no speech/silence split, so those optional
fields stay None and the quality checks that need them are skipped. Segments the model marks
as probably silent are dropped, using Whisper's own rule with a configurable threshold.
"""

import subprocess  # noqa: S404 - fixed argument list, never a shell
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit

import httpx

from backend.config import Settings
from backend.engines.base import Transcription
from backend.engines.languages import WHISPER_LANGUAGES
from backend.errors import PermanentError, TransientError
from backend.observability import get_logger
from backend.schemas import EngineInfo, Segment

log = get_logger(__name__)

UploadFormat = Literal["flac", "wav", "mp3"]

# ffmpeg codec and MIME type for each upload format the engine can produce.
_FORMATS: dict[str, tuple[str, str]] = {
    "flac": ("flac", "audio/flac"),
    "wav": ("pcm_s16le", "audio/wav"),
    "mp3": ("libmp3lame", "audio/mpeg"),
}
# A segment is silence when it is likely to contain no speech AND was decoded with low
# confidence; this second half of Whisper's rule is what keeps real quiet speech.
_NO_SPEECH_LOGPROB = -1.0
_ENCODE_TIMEOUT_S = 300
_LANGUAGE_CODES = {name.lower(): code for code, name in WHISPER_LANGUAGES.items()}


@dataclass(frozen=True, slots=True)
class ApiConfig:
    """Everything the engine needs to know about the service. Built from settings."""

    base_url: str
    model: str
    api_key: str | None = None
    timeout_s: float = 300.0
    max_upload_mb: float = 25.0
    upload_format: UploadFormat = "flac"
    no_speech_prob: float = 0.6  # 1.0 keeps every segment


def api_config(settings: Settings) -> ApiConfig:
    """Read the engine's settings. Settings already refuse a missing address or model."""
    key = settings.stt_api_key
    return ApiConfig(
        base_url=settings.stt_api_base_url or "",
        model=settings.stt_api_model or "",
        api_key=key.get_secret_value() if key else None,
        timeout_s=settings.stt_api_timeout_s,
        max_upload_mb=settings.stt_api_max_upload_mb,
        upload_format=settings.stt_api_upload_format,
        no_speech_prob=settings.stt_api_no_speech_prob,
    )


def language_code(value: str | None) -> str | None:
    """APIs report the language as a code ("en") or a name ("English"); we use codes."""
    if not value:
        return None
    value = value.strip().lower()
    if value in WHISPER_LANGUAGES:
        return value
    return _LANGUAGE_CODES.get(value)


def to_segments(raw: list[dict[str, Any]], *, no_speech_prob: float) -> list[Segment]:
    """Map API segments to our schema: drop empty and silent ones, ids 0..n-1, end >= start."""
    segments: list[Segment] = []
    for item in raw:
        text = str(item.get("text") or "").strip()
        logprob = item.get("avg_logprob")
        silent = (
            (item.get("no_speech_prob") or 0.0) > no_speech_prob
            and logprob is not None
            and logprob < _NO_SPEECH_LOGPROB
        )
        if not text or silent:
            continue
        start = max(0.0, round(float(item["start"]), 3))
        end = max(start, round(float(item["end"]), 3))
        segments.append(
            Segment(
                id=len(segments),
                start=start,
                end=end,
                text=text,
                avg_logprob=round(float(logprob), 4) if logprob is not None else None,
            )
        )
    return segments


def encode(source: Path, destination: Path, upload_format: UploadFormat) -> Path:
    """Re-encode any input as 16 kHz mono audio in the upload format."""
    codec, _ = _FORMATS[upload_format]
    command = [
        "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
        "-i", str(source), "-vn", "-ac", "1", "-ar", "16000", "-c:a", codec, str(destination),
    ]  # fmt: skip
    try:
        completed = subprocess.run(  # noqa: S603
            command, capture_output=True, timeout=_ENCODE_TIMEOUT_S, check=False
        )
    except subprocess.TimeoutExpired as exc:
        raise TransientError("encoding audio for upload timed out") from exc
    if completed.returncode != 0:
        detail = completed.stderr.decode(errors="replace").strip().splitlines()
        raise PermanentError(f"cannot encode audio: {detail[-1] if detail else 'unknown error'}")
    return destination


class OpenAICompatibleTranscriber:
    """The `Transcriber` used when STT_ENGINE=openai_compatible.

    Flow of one call: encode the piece -> check its size -> POST it -> map the answer to our
    segments. Every failure becomes a TransientError (the worker retries) or a PermanentError
    (the job fails), so the retry policy in backend/worker/tasks.py works the same as for
    the local engine.
    """

    name = "openai_compatible"

    def __init__(self, config: ApiConfig, transport: httpx.BaseTransport | None = None) -> None:
        self._config = config
        self._host = urlsplit(config.base_url).netloc or config.base_url
        # Self-hosted servers often need no key, so the header is sent only when one is set.
        headers = {"Authorization": f"Bearer {config.api_key}"} if config.api_key else {}
        self._client = httpx.Client(
            base_url=config.base_url.rstrip("/"),
            headers=headers,
            timeout=httpx.Timeout(config.timeout_s, connect=10.0),
            transport=transport,
        )

    def load(self) -> None:
        """Nothing to load: the model runs behind the API."""
        return None

    @property
    def info(self) -> EngineInfo:
        # The host is recorded with every transcript, so results show which service made them.
        return EngineInfo(
            name=self.name, model=self._config.model, device="api", compute_type=self._host
        )

    def transcribe(self, audio_path: Path, *, language: str | None = None) -> Transcription:
        if not audio_path.is_file():
            raise PermanentError(f"audio file not found: {audio_path.name}")
        started = time.perf_counter()
        limit = int(self._config.max_upload_mb * 1024 * 1024)
        # Encode into a temporary folder that is removed as soon as the upload is done.
        with tempfile.TemporaryDirectory(prefix="stt-api-") as folder:
            upload = Path(folder) / f"audio.{self._config.upload_format}"
            encode(audio_path, upload, self._config.upload_format)
            size = upload.stat().st_size
            # Check the service's size limit here: a clear message beats an HTTP 413.
            if size > limit:
                raise PermanentError(
                    f"audio piece is {size / 1_048_576:.1f} MB as {self._config.upload_format}, "
                    f"over the {self._config.max_upload_mb:g} MB upload limit "
                    "(STT_API_MAX_UPLOAD_MB); lower JOB_CHUNK_S or use a smaller upload format"
                )
            body = self._post(upload, language)

        # Without segments there are no timestamps, and the transcript would be useless.
        if not isinstance(body.get("segments"), list):
            raise PermanentError(
                f"model '{self._config.model}' at {self._host} returned no segment timestamps; "
                "use a model that supports response_format=verbose_json"
            )
        segments = to_segments(body["segments"], no_speech_prob=self._config.no_speech_prob)
        code = language or language_code(body.get("language"))
        duration = float(body.get("duration") or (segments[-1].end if segments else 0.0))
        log.info(
            "stt_transcribed",
            engine=self.name,
            host=self._host,
            model=self._config.model,
            audio_s=round(duration, 1),
            upload_mb=round(size / 1_048_576, 2),
            segments=len(segments),
            language=code,
            took_s=round(time.perf_counter() - started, 2),
        )
        return Transcription(
            segments=segments,
            language=code,
            duration=round(duration, 3),
            engine=self.info,
            # The API names the language it heard only when none was given, without a confidence.
            detected_language=None if language else code,
            language_probability=None,
            speech_s=None,
        )

    def _post(self, upload: Path, language: str | None) -> dict[str, Any]:
        """Send one file to `POST /audio/transcriptions` and return the JSON answer."""
        # verbose_json with segment granularity returns timestamped segments; temperature 0
        # keeps the output deterministic. Without a language the service detects it.
        data: dict[str, str | list[str]] = {
            "model": self._config.model,
            "response_format": "verbose_json",
            "timestamp_granularities[]": ["segment"],
            "temperature": "0",
        }
        if language:
            data["language"] = language
        _, mime = _FORMATS[self._config.upload_format]
        try:
            with upload.open("rb") as handle:
                response = self._client.post(
                    "/audio/transcriptions",
                    data=data,
                    files={"file": (upload.name, handle, mime)},
                )
        # No answer at all (timeout, DNS, refused connection) is temporary: retry later.
        except httpx.TimeoutException as exc:
            raise TransientError(f"{self._host} did not answer in time") from exc
        except httpx.TransportError as exc:
            raise TransientError(f"cannot reach {self._host}: {exc}") from exc
        if response.is_success:
            # A success that is not JSON means a wrong base URL or a broken service.
            try:
                return response.json()
            except ValueError as exc:
                raise PermanentError(f"{self._host} did not return JSON") from exc
        raise _error_for(response, self._host)


def _error_for(response: httpx.Response, host: str) -> Exception:
    """Map an HTTP failure to the retry policy: retry rate limits and outages, not bad input."""
    try:
        detail = response.json()["error"]["message"]
    except ValueError, KeyError, TypeError:
        detail = response.text[:200] or response.reason_phrase
    status = response.status_code
    # 401/403: a wrong or missing key; retrying would fail the same way.
    if status in (401, 403):
        return PermanentError(f"{host} rejected the credentials ({status}); check STT_API_KEY")
    # 429: rate limit; the worker's backoff gives the quota time to reset.
    if status == 429:
        wait = response.headers.get("retry-after")
        hint = f", retry after {wait} s" if wait else ""
        return TransientError(f"{host} rate limit reached{hint}")
    # 5xx: the service is down or overloaded; worth trying again.
    if status >= 500:
        return TransientError(f"{host} is unavailable ({status}): {detail}")
    # Any other 4xx: the request itself is wrong (bad model ID, unsupported file); fail now.
    return PermanentError(f"{host} refused the request ({status}): {detail}")
