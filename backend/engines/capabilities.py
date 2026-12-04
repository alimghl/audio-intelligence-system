"""What the configured speech-to-text engine can accept, and the limits that follow from it.

Different models support different languages and different inputs. Rather than hardcoding
one list in the API and another in the UI, every engine declares its capabilities, the API
publishes the result at GET /v1/capabilities, and the UI builds its pickers from that. The
upload endpoint enforces the same list, so the UI can never offer something the backend
then refuses.

Capabilities are static (derived from settings), so the API can answer without loading a model.
"""

from dataclasses import dataclass

from backend.config import Settings
from backend.engines.languages import WHISPER_LANGUAGES
from backend.pipeline.audio import SUPPORTED_EXTENSIONS


@dataclass(frozen=True, slots=True)
class EngineCapabilities:
    """What one engine/model supports. None means "no limit of its own"."""

    languages: dict[str, str]  # ISO code -> display name
    formats: frozenset[str] = SUPPORTED_EXTENSIONS  # extensions it can be fed, with the dot
    auto_detect: bool = True  # can it work out the language itself?
    max_duration_s: int | None = None
    max_upload_mb: int | None = None


@dataclass(frozen=True, slots=True)
class EffectiveCapabilities:
    """Engine capabilities combined with the service's own limits. This is what is enforced."""

    engine: str
    model: str
    languages: dict[str, str]
    formats: frozenset[str]
    auto_detect: bool
    max_duration_s: int
    max_upload_mb: int


def whisper_capabilities(model: str) -> EngineCapabilities:
    """Multilingual Whisper models take every language; the `.en` variants are English only."""
    if model.endswith(".en"):
        return EngineCapabilities(languages={"en": WHISPER_LANGUAGES["en"]}, auto_detect=False)
    return EngineCapabilities(languages=dict(WHISPER_LANGUAGES))


def engine_capabilities(settings: Settings) -> EngineCapabilities:
    match settings.stt_engine:
        case "fake":
            return EngineCapabilities(languages=dict(WHISPER_LANGUAGES))
        case "faster_whisper":
            return whisper_capabilities(settings.stt_model)
        case "openai_compatible":
            raise NotImplementedError("STT_ENGINE=openai_compatible is not implemented yet")


def effective_capabilities(settings: Settings) -> EffectiveCapabilities:
    """The engine's limits tightened by the service's own (MAX_UPLOAD_MB, MAX_DURATION_S)."""
    engine = engine_capabilities(settings)
    model = "fake" if settings.stt_engine == "fake" else settings.stt_model
    return EffectiveCapabilities(
        engine=settings.stt_engine,
        model=model,
        languages=engine.languages,
        formats=engine.formats & SUPPORTED_EXTENSIONS,
        auto_detect=engine.auto_detect,
        max_duration_s=min(filter(None, (engine.max_duration_s, settings.max_duration_s))),
        max_upload_mb=min(filter(None, (engine.max_upload_mb, settings.max_upload_mb))),
    )
