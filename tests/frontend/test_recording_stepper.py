"""Processing stepper visibility: hide internal model loading and short-audio splitting."""

import pytest

pytest.importorskip("streamlit", reason="UI dependencies are in the 'ui' group")

from views import recording  # noqa: E402


def test_short_recording_hides_split_and_load_model(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(recording, "_chunk_threshold_s", lambda: 660)
    html = recording._stepper(
        {
            "status": "PROCESSING",
            "stage": "transcribe",
            "stage_timings": {"normalize": 1.1},
            "duration_s": 25.0,
        }
    )

    assert "Preparing audio" in html
    assert "Transcribing" in html
    assert "Splitting long audio" not in html
    assert "Loading speech model" not in html


def test_long_recording_shows_split_but_not_load_model(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(recording, "_chunk_threshold_s", lambda: 660)
    html = recording._stepper(
        {"status": "PROCESSING", "stage": "normalize", "stage_timings": {}, "duration_s": 1200.0}
    )

    assert "Splitting long audio" in html
    assert "Transcribing" in html
    assert "Loading speech model" not in html
