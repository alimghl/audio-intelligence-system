"""Calls the configured OpenAI-compatible API for real.

Runs with `make test-slow` only when STT_API_BASE_URL and STT_API_MODEL are set (in `.env`
or the environment), so it works against whichever service you configured.
"""

from pathlib import Path

import pytest

from backend.config import get_settings
from backend.engines.openai_compatible_engine import OpenAICompatibleTranscriber, api_config

SAMPLES = Path(__file__).resolve().parents[2] / "samples"
_settings = get_settings()

pytestmark = [
    pytest.mark.slow,
    pytest.mark.skipif(
        not (_settings.stt_api_base_url and _settings.stt_api_model),
        reason="STT_API_BASE_URL and STT_API_MODEL are not set",
    ),
]


def test_api_transcribes_jfk_with_timestamps() -> None:
    engine = OpenAICompatibleTranscriber(api_config(get_settings()))

    result = engine.transcribe(SAMPLES / "jfk.flac")

    text = " ".join(segment.text for segment in result.segments).lower()
    assert "ask not what your country can do for you" in text
    assert result.language == "en"
    assert 10.5 < result.duration < 11.5
    starts = [segment.start for segment in result.segments]
    assert starts == sorted(starts)
    assert result.engine.device == "api"
