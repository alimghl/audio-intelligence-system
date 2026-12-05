"""Pick the engine from settings. One instance per process, so the model loads only once."""

from functools import lru_cache

from backend.config import get_settings
from backend.engines.base import Transcriber


@lru_cache(maxsize=1)
def get_transcriber() -> Transcriber:
    settings = get_settings()
    match settings.stt_engine:
        case "fake":
            from backend.engines.fake import FakeTranscriber

            return FakeTranscriber()
        case "faster_whisper":
            from backend.engines.faster_whisper_engine import FasterWhisperTranscriber

            return FasterWhisperTranscriber(
                model=settings.stt_model,
                device=settings.stt_device,
                compute_type=settings.stt_compute_type,
                batch_size=settings.stt_batch_size,
                download_root=str(settings.hf_home / "hub") if settings.hf_home else None,
            )
        case "openai_compatible":
            from backend.engines.openai_compatible_engine import (
                OpenAICompatibleTranscriber,
                api_config,
            )

            return OpenAICompatibleTranscriber(api_config(settings))
