from collections.abc import Iterator
from pathlib import Path
from uuid import UUID, uuid4

import pytest

from backend import storage
from backend.db.models import Job
from backend.db.session import session_scope
from backend.db.setup import init_db
from backend.engines.fake import FakeTranscriber
from backend.errors import PermanentError, TransientError
from backend.pipeline import runner
from backend.pipeline.subtitles import srt_timestamp, to_srt
from backend.schemas import JobStatus, Segment
from backend.worker import tasks
from tests.conftest import requires_ffmpeg, write_wav


@pytest.fixture
def db(test_env: Path) -> Iterator[None]:
    init_db()
    yield


def _job(source: Path | None = None, filename: str = "talk.wav") -> UUID:
    job_id = uuid4()
    if source is not None:
        target = storage.original_path(job_id, filename)
        target.parent.mkdir(parents=True)
        target.write_bytes(source.read_bytes())
    with session_scope() as session:
        session.add(Job(id=job_id, filename=filename, size_bytes=1))
    return job_id


def _load(job_id: UUID) -> Job:
    with session_scope() as session:
        return session.get_one(Job, job_id)


@requires_ffmpeg
@pytest.mark.usefixtures("db")
def test_process_job_runs_every_stage(tmp_path: Path) -> None:
    job_id = _job(write_wav(tmp_path / "in.wav", 7, rate=44_100))

    runner.process_job(job_id, transcriber=FakeTranscriber(segment_s=5))

    job = _load(job_id)
    assert job.status == JobStatus.DONE
    assert job.attempts == 1
    assert job.duration_s == pytest.approx(7, abs=0.05)
    assert list(job.stage_timings) == ["normalize", "load_model", "transcribe", "save"]
    assert storage.normalized_path(job_id).is_file()


@requires_ffmpeg
@pytest.mark.usefixtures("db")
def test_reprocessing_replaces_segments_instead_of_duplicating(tmp_path: Path) -> None:
    job_id = _job(write_wav(tmp_path / "in.wav", 6))
    runner.process_job(job_id, transcriber=FakeTranscriber(segment_s=5))
    runner.mark_retrying(job_id, "simulated restart")  # pretend the first run did not finish

    runner.process_job(job_id, transcriber=FakeTranscriber(segment_s=5))

    with session_scope() as session:
        assert len(session.get_one(Job, job_id).segments) == 2


@requires_ffmpeg
@pytest.mark.usefixtures("db")
def test_corrupt_file_raises_permanent_error(tmp_path: Path) -> None:
    broken = tmp_path / "broken.mp3"
    broken.write_bytes(b"\x00" * 1024)
    job_id = _job(broken, filename="broken.mp3")

    with pytest.raises(PermanentError):
        runner.process_job(job_id, transcriber=FakeTranscriber())


@pytest.mark.usefixtures("db")
def test_task_marks_permanent_failures_without_retrying(monkeypatch: pytest.MonkeyPatch) -> None:
    job_id = _job()

    def fail(_: UUID) -> None:
        raise PermanentError("could not decode audio")

    monkeypatch.setattr(tasks, "process_job", fail)
    tasks.transcribe.apply(args=[str(job_id)])

    job = _load(job_id)
    assert job.status == JobStatus.FAILED
    assert job.error == "could not decode audio"


@pytest.mark.usefixtures("db")
def test_task_gives_up_after_max_retries(monkeypatch: pytest.MonkeyPatch) -> None:
    job_id = _job()

    def flaky(_: UUID) -> None:
        raise TransientError("GPU out of memory")

    monkeypatch.setenv("JOB_MAX_RETRIES", "0")
    tasks.get_settings.cache_clear()
    monkeypatch.setattr(tasks, "process_job", flaky)
    tasks.transcribe.apply(args=[str(job_id)])

    job = _load(job_id)
    assert job.status == JobStatus.FAILED
    assert "GPU out of memory" in (job.error or "")


def test_retry_delay_backs_off_and_is_capped() -> None:
    assert [tasks.retry_delay(n) for n in range(7)] == [10, 20, 40, 80, 160, 300, 300]


@pytest.mark.parametrize(
    ("seconds", "expected"),
    [(0, "00:00:00,000"), (1.5, "00:00:01,500"), (3725.0429, "01:02:05,043"), (-1, "00:00:00,000")],
)
def test_srt_timestamp(seconds: float, expected: str) -> None:
    assert srt_timestamp(seconds) == expected


def test_to_srt_numbers_cues_from_one() -> None:
    segments = [
        Segment(id=0, start=0, end=1.2, text="Hello."),
        Segment(id=1, start=1.2, end=3, text="World."),
    ]
    assert to_srt(segments) == (
        "1\n00:00:00,000 --> 00:00:01,200\nHello.\n\n2\n00:00:01,200 --> 00:00:03,000\nWorld.\n"
    )
