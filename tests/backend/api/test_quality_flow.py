"""A flagged transcript, end to end: worker -> database -> API -> admin metrics."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from backend.api import transcriptions
from backend.db.models import Job
from backend.db.session import session_scope
from backend.engines.base import Transcription
from backend.engines.fake import FakeTranscriber
from backend.pipeline.runner import process_job
from backend.schemas import EngineInfo, Segment
from tests.backend.helpers import requires_ffmpeg, write_wav

pytestmark = requires_ffmpeg

Login = Callable[[str], dict[str, str]]


class OneWordHindi:
    """What Whisper does when Hindi is forced on English audio: a single stray word."""

    name = "stub"

    def load(self) -> None:
        return None

    def transcribe(self, audio_path: Path, *, language: str | None = None) -> Transcription:
        return Transcription(
            segments=[Segment(id=0, start=0, end=2, text="नमस्ते", avg_logprob=-0.4)],
            language=language,
            duration=30.0,
            engine=EngineInfo(name="stub", model="stub", device="cpu", compute_type="none"),
            detected_language="en",
            language_probability=0.94,
            speech_s=20.0,
        )


@pytest.fixture
def queued(monkeypatch: pytest.MonkeyPatch) -> list[UUID]:
    jobs: list[UUID] = []
    monkeypatch.setattr(transcriptions, "enqueue", jobs.append)
    return jobs


def _upload(api: TestClient, headers: dict[str, str], path: Path, **form: str) -> str:
    with path.open("rb") as fh:
        response = api.post(
            "/v1/transcriptions", headers=headers, files={"file": (path.name, fh)}, data=form
        )
    assert response.status_code == 202, response.text
    return response.json()["job_id"]


def test_wrong_language_is_flagged_and_visible_everywhere(
    api: TestClient, login: Login, queued: list[UUID], tmp_path: Path
) -> None:
    alice = login("alice")
    job_id = _upload(api, alice, write_wav(tmp_path / "call.wav", 30), language="hi")

    process_job(queued[0], transcriber=OneWordHindi())

    detail = api.get(f"/v1/transcriptions/{job_id}", headers=alice).json()
    assert detail["status"] == "DONE"
    codes = {flag["code"] for flag in detail["quality"]["flags"]}
    assert codes == {"too_few_words", "language_mismatch"}
    assert detail["quality"]["metrics"]["detected_language"] == "en"

    result = api.get(f"/v1/transcriptions/{job_id}/result", headers=alice).json()
    assert result["quality"]["flags"] == detail["quality"]["flags"]

    listed = api.get("/v1/transcriptions", headers=alice).json()["items"]
    assert listed[0]["needs_review"] is True

    overview = api.get("/v1/admin/overview", headers=login("root")).json()
    assert overview["flagged"] == 1
    assert overview["flag_counts"] == {"too_few_words": 1, "language_mismatch": 1}


def test_a_clean_transcript_is_not_flagged(
    api: TestClient, login: Login, queued: list[UUID], tmp_path: Path
) -> None:
    alice = login("alice")
    job_id = _upload(api, alice, write_wav(tmp_path / "talk.wav", 12))

    process_job(queued[0], transcriber=FakeTranscriber(segment_s=2))

    detail = api.get(f"/v1/transcriptions/{job_id}", headers=alice).json()
    assert detail["quality"]["flags"] == []
    assert api.get("/v1/transcriptions", headers=alice).json()["items"][0]["needs_review"] is False
    assert api.get("/v1/admin/overview", headers=login("root")).json()["flagged"] == 0


def test_overview_reports_retries_and_speed(
    api: TestClient, login: Login, queued: list[UUID], tmp_path: Path
) -> None:
    _upload(api, login("alice"), write_wav(tmp_path / "talk.wav", 12))
    process_job(queued[0], transcriber=FakeTranscriber(segment_s=2))
    with session_scope() as session:
        session.get_one(Job, queued[0]).attempts = 3

    data = api.get("/v1/admin/overview", headers=login("root")).json()

    assert data["retried"] == 1
    assert data["realtime_factor"] is not None
    assert data["speed_device"] == "cpu"  # the fake engine reports cpu
    assert data["p95_processing_s"] is not None


def test_speed_describes_one_device_and_never_mixes_cpu_with_gpu(
    api: TestClient, login: Login, queued: list[UUID], tmp_path: Path
) -> None:
    for name in ("old.wav", "new.wav"):
        _upload(api, login("alice"), write_wav(tmp_path / name, 12))
    for job_id in queued:
        process_job(job_id, transcriber=FakeTranscriber(segment_s=2))
    long_ago = datetime.now(UTC) - timedelta(hours=2)
    with session_scope() as session:
        old = session.get_one(Job, queued[0])
        old.engine = {**old.engine, "device": "cuda"}
        old.started_at, old.finished_at = long_ago, long_ago + timedelta(seconds=1)
        old.duration_s = 3600  # a huge factor that would dominate if it were averaged in

    data = api.get("/v1/admin/overview", headers=login("root")).json()

    assert data["speed_device"] == "cpu"  # the most recent job ran on cpu
    assert data["realtime_factor"] < 1000  # and the cuda job is not part of the figure


def test_speed_is_empty_before_any_job_has_finished(api: TestClient, login: Login) -> None:
    data = api.get("/v1/admin/overview", headers=login("root")).json()

    assert data["realtime_factor"] is None
    assert data["speed_device"] is None
