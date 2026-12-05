"""Runs the real model (downloads tiny.en on first run). Skipped by default: `make test-slow`."""

from pathlib import Path

import pytest

from backend.engines.faster_whisper_engine import FasterWhisperTranscriber

SAMPLES = Path(__file__).resolve().parents[2] / "samples"

pytestmark = pytest.mark.slow


@pytest.fixture(scope="module")
def engine() -> FasterWhisperTranscriber:
    model = FasterWhisperTranscriber(model="tiny.en", device="auto", batch_size=4)
    model.load()
    return model


def test_jfk_transcript_has_fine_grained_timestamps(engine: FasterWhisperTranscriber) -> None:
    result = engine.transcribe(SAMPLES / "jfk.flac")

    text = " ".join(segment.text for segment in result.segments).lower()
    assert "ask not what your country can do for you" in text
    assert result.language == "en"
    assert 10.5 < result.duration < 11.5
    assert len(result.segments) >= 2
    starts = [segment.start for segment in result.segments]
    assert starts == sorted(starts)
    assert all(segment.end <= result.duration + 0.5 for segment in result.segments)
