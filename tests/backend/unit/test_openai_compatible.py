"""The OpenAI-compatible engine against a fake HTTP server: requests, mapping, error policy."""

from collections.abc import Callable, Iterator
from pathlib import Path

import httpx
import pytest
from pydantic import ValidationError

from backend.config import Settings, get_settings
from backend.engines.base import Transcriber
from backend.engines.capabilities import effective_capabilities
from backend.engines.factory import get_transcriber
from backend.engines.openai_compatible_engine import (
    ApiConfig,
    OpenAICompatibleTranscriber,
    api_config,
    language_code,
    to_segments,
)
from backend.errors import PermanentError, TransientError
from tests.backend.helpers import requires_ffmpeg, write_wav

Handler = Callable[[httpx.Request], httpx.Response]

BASE_URL = "https://stt.example.test/v1"
CONFIG = ApiConfig(base_url=BASE_URL, model="whisper-test", api_key="sk-test")

VERBOSE_JSON = {
    "task": "transcribe",
    "language": "English",
    "duration": 6.0,
    "text": "Hello there. How can I help?",
    "segments": [
        {"id": 0, "start": 0.0, "end": 2.5, "text": " Hello there.", "avg_logprob": -0.21,
         "no_speech_prob": 0.01},
        {"id": 1, "start": 2.5, "end": 2.5, "text": "  ", "avg_logprob": -0.3,
         "no_speech_prob": 0.02},
        {"id": 2, "start": 2.5, "end": 4.0, "text": " Thank you.", "avg_logprob": -1.4,
         "no_speech_prob": 0.92},
        {"id": 3, "start": 4.0, "end": 6.0, "text": " How can I help?", "avg_logprob": -0.18,
         "no_speech_prob": 0.03},
    ],
}  # fmt: skip


def _engine(handler: Handler, config: ApiConfig = CONFIG) -> OpenAICompatibleTranscriber:
    return OpenAICompatibleTranscriber(config, transport=httpx.MockTransport(handler))


def _respond(status: int = 200, body: object = VERBOSE_JSON, **headers: str) -> Handler:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, json=body, headers=headers)

    return handler


def _capture(seen: list[httpx.Request], body: object = VERBOSE_JSON) -> Handler:
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=body)

    return handler


@pytest.fixture
def wav(tmp_path: Path) -> Path:
    return write_wav(tmp_path / "piece.wav", 6)


# ---------- mapping ----------


def test_language_names_and_codes_both_become_codes() -> None:
    assert language_code("English") == "en"
    assert language_code("spanish") == "es"
    assert language_code("ur") == "ur"
    assert language_code(None) is None
    assert language_code("Klingon") is None


def test_to_segments_drops_empty_and_silent_lines_and_renumbers() -> None:
    segments = to_segments(VERBOSE_JSON["segments"], no_speech_prob=0.6)

    assert [(s.id, s.start, s.end, s.text) for s in segments] == [
        (0, 0.0, 2.5, "Hello there."),
        (1, 4.0, 6.0, "How can I help?"),
    ]
    assert segments[0].avg_logprob == -0.21


def test_a_no_speech_threshold_of_one_keeps_every_spoken_segment() -> None:
    segments = to_segments(VERBOSE_JSON["segments"], no_speech_prob=1.0)

    assert [s.text for s in segments] == ["Hello there.", "Thank you.", "How can I help?"]


def test_engine_satisfies_the_protocol() -> None:
    assert isinstance(_engine(_respond()), Transcriber)


# ---------- requests ----------


@requires_ffmpeg
def test_transcribe_posts_to_the_configured_service(wav: Path) -> None:
    seen: list[httpx.Request] = []

    result = _engine(_capture(seen)).transcribe(wav)

    request = seen[0]
    body = request.content
    assert request.url == f"{BASE_URL}/audio/transcriptions"
    assert request.headers["authorization"] == "Bearer sk-test"
    assert b'name="model"\r\n\r\nwhisper-test' in body
    assert b'name="response_format"\r\n\r\nverbose_json' in body
    assert b'name="timestamp_granularities[]"\r\n\r\nsegment' in body
    assert b"Content-Type: audio/flac" in body and b"fLaC" in body
    assert b'name="language"' not in body  # detection is left to the model

    assert result.language == "en"
    assert result.detected_language == "en"
    assert result.language_probability is None
    assert result.duration == 6.0
    assert result.engine.model_dump() == {
        "name": "openai_compatible",
        "model": "whisper-test",
        "device": "api",
        "compute_type": "stt.example.test",
    }


@requires_ffmpeg
def test_no_key_means_no_authorization_header(wav: Path) -> None:
    seen: list[httpx.Request] = []
    config = ApiConfig(base_url="http://localhost:9000/v1", model="small")

    _engine(_capture(seen), config).transcribe(wav)

    assert "authorization" not in seen[0].headers
    assert seen[0].url == "http://localhost:9000/v1/audio/transcriptions"


@requires_ffmpeg
@pytest.mark.parametrize(
    ("upload_format", "mime", "magic"),
    [("wav", b"audio/wav", b"RIFF"), ("mp3", b"audio/mpeg", b"ID3")],
)
def test_the_upload_format_is_configurable(
    wav: Path, upload_format: str, mime: bytes, magic: bytes
) -> None:
    seen: list[httpx.Request] = []
    config = ApiConfig(base_url=BASE_URL, model="m", upload_format=upload_format)  # type: ignore[arg-type]

    _engine(_capture(seen), config).transcribe(wav)

    assert b"Content-Type: " + mime in seen[0].content
    assert magic in seen[0].content


@requires_ffmpeg
def test_a_chosen_language_is_sent_and_kept(wav: Path) -> None:
    seen: list[httpx.Request] = []

    result = _engine(_capture(seen, {**VERBOSE_JSON, "language": "Spanish"})).transcribe(
        wav, language="en"
    )

    assert b'name="language"\r\n\r\nen' in seen[0].content
    assert result.language == "en"
    assert result.detected_language is None  # the API does not identify a language it was given


# ---------- errors ----------


@requires_ffmpeg
@pytest.mark.parametrize(
    ("status", "error", "text"),
    [
        (401, PermanentError, "STT_API_KEY"),
        (403, PermanentError, "STT_API_KEY"),
        (400, PermanentError, "file is empty"),
        (404, PermanentError, "file is empty"),
        (429, TransientError, "retry after 7 s"),
        (500, TransientError, "unavailable"),
        (503, TransientError, "unavailable"),
    ],
)
def test_http_errors_follow_the_retry_policy(
    wav: Path, status: int, error: type[Exception], text: str
) -> None:
    handler = _respond(status, {"error": {"message": "file is empty"}}, **{"retry-after": "7"})

    with pytest.raises(error, match=text):
        _engine(handler).transcribe(wav)


@requires_ffmpeg
@pytest.mark.parametrize("exc", [httpx.ReadTimeout("slow"), httpx.ConnectError("refused")])
def test_network_failures_are_retried(wav: Path, exc: Exception) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise exc

    with pytest.raises(TransientError, match="stt.example.test"):
        _engine(handler).transcribe(wav)


@requires_ffmpeg
def test_a_model_without_segment_timestamps_is_rejected(wav: Path) -> None:
    with pytest.raises(PermanentError, match="verbose_json"):
        _engine(_respond(body={"text": "Hello there."})).transcribe(wav)


@requires_ffmpeg
def test_a_piece_over_the_upload_limit_fails_with_advice(wav: Path) -> None:
    config = ApiConfig(base_url=BASE_URL, model="m", max_upload_mb=0.0001)

    with pytest.raises(PermanentError, match="STT_API_MAX_UPLOAD_MB"):
        _engine(_respond(), config).transcribe(wav)


def test_a_missing_file_fails_without_calling_the_api(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("no request expected")

    with pytest.raises(PermanentError, match="not found"):
        _engine(handler).transcribe(tmp_path / "missing.wav")


# ---------- settings, factory, capabilities ----------


@pytest.mark.parametrize(
    ("env", "missing"),
    [
        ({}, "STT_API_BASE_URL and STT_API_MODEL"),
        ({"stt_api_base_url": BASE_URL}, "STT_API_MODEL"),
        ({"stt_api_model": "m"}, "STT_API_BASE_URL"),
    ],
)
def test_the_address_and_model_are_required(env: dict[str, str], missing: str) -> None:
    with pytest.raises(ValidationError, match=missing):
        Settings(_env_file=None, stt_engine="openai_compatible", **env)


def test_the_key_is_optional() -> None:
    settings = Settings(
        _env_file=None,
        stt_engine="openai_compatible",
        stt_api_base_url="http://localhost:9000/v1",
        stt_api_model="small",
    )

    assert api_config(settings).api_key is None


@pytest.fixture
def api_env(monkeypatch: pytest.MonkeyPatch) -> Iterator[pytest.MonkeyPatch]:
    monkeypatch.setenv("STT_ENGINE", "openai_compatible")
    monkeypatch.setenv("STT_API_BASE_URL", BASE_URL)
    monkeypatch.setenv("STT_API_MODEL", "whisper-test")
    monkeypatch.setenv("STT_API_KEY", "sk-test")
    monkeypatch.setenv("STT_API_UPLOAD_FORMAT", "mp3")
    monkeypatch.setenv("STT_API_MAX_UPLOAD_MB", "100")
    monkeypatch.setenv("STT_API_TIMEOUT_S", "60")
    monkeypatch.setenv("STT_API_NO_SPEECH_PROB", "0.8")
    get_settings.cache_clear()
    get_transcriber.cache_clear()
    yield monkeypatch
    get_settings.cache_clear()
    get_transcriber.cache_clear()


def test_every_setting_reaches_the_engine(api_env: pytest.MonkeyPatch) -> None:
    engine = get_transcriber()

    assert isinstance(engine, OpenAICompatibleTranscriber)
    assert api_config(get_settings()) == ApiConfig(
        base_url=BASE_URL,
        model="whisper-test",
        api_key="sk-test",
        timeout_s=60.0,
        max_upload_mb=100.0,
        upload_format="mp3",
        no_speech_prob=0.8,
    )


def test_capabilities_default_to_every_whisper_language(api_env: pytest.MonkeyPatch) -> None:
    caps = effective_capabilities(get_settings())

    assert (caps.engine, caps.model, caps.auto_detect) == (
        "openai_compatible",
        "whisper-test",
        True,
    )
    assert {"en", "es", "ur"} <= set(caps.languages)


def test_capabilities_follow_a_configured_language_list(api_env: pytest.MonkeyPatch) -> None:
    api_env.setenv("STT_API_LANGUAGES", "EN, ur")
    get_settings.cache_clear()

    caps = effective_capabilities(get_settings())

    assert caps.languages == {"en": "English", "ur": "Urdu"}
    assert caps.auto_detect is True


def test_a_single_configured_language_turns_detection_off(api_env: pytest.MonkeyPatch) -> None:
    api_env.setenv("STT_API_LANGUAGES", "en")
    get_settings.cache_clear()

    caps = effective_capabilities(get_settings())

    assert (list(caps.languages), caps.auto_detect) == (["en"], False)
