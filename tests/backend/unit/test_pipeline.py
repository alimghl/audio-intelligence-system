import wave
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from uuid import UUID, uuid4

import numpy as np
import pytest

from backend import storage
from backend.config import get_settings
from backend.db.models import Job
from backend.db.session import session_scope
from backend.db.setup import init_db
from backend.engines.base import Transcription
from backend.engines.fake import FakeTranscriber
from backend.errors import PermanentError, TransientError
from backend.pipeline import runner
from backend.pipeline.subtitles import srt_timestamp, to_srt
from backend.schemas import JobStatus, Segment
from backend.worker import tasks
from tests.backend.helpers import requires_ffmpeg, write_wav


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
    assert list(job.stage_timings) == [
        "normalize",
        "transcribe",
        "postprocess",
        "save",
    ]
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


# ---------- long audio: pieces, checkpoints, resume ----------


def _long_wav(path: Path, seconds: float, pause_at: tuple[float, ...] = ()) -> Path:
    """Speech-like tone with 1 s pauses at the given seconds (numpy: fast for long files)."""
    rate = 16_000
    samples = 0.3 * np.sin(2 * np.pi * 220 * np.arange(int(seconds * rate)) / rate)
    for at in pause_at:
        samples[int(at * rate) : int((at + 1) * rate)] = 0
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes((samples * 32767).astype("<i2").tobytes())
    return path


class RecordingTranscriber(FakeTranscriber):
    """Fake engine that remembers each call and can fail on a chosen call."""

    def __init__(self, fail_on_call: int | None = None) -> None:
        super().__init__(segment_s=5)
        self.calls: list[tuple[float, str | None]] = []
        self.fail_on_call = fail_on_call

    def transcribe(self, audio_path: Path, *, language: str | None = None) -> Transcription:
        if self.fail_on_call == len(self.calls) + 1:
            self.calls.append((-1, language))
            raise TransientError("GPU out of memory")
        result = super().transcribe(audio_path, language=language)
        self.calls.append((result.duration, language))
        return result


@pytest.fixture
def short_chunks(monkeypatch: pytest.MonkeyPatch, db: None) -> None:
    monkeypatch.setenv("JOB_CHUNK_S", "60")
    monkeypatch.setenv("JOB_CHUNK_SEARCH_S", "10")
    get_settings.cache_clear()


@requires_ffmpeg
@pytest.mark.usefixtures("short_chunks")
def test_long_audio_is_transcribed_in_pieces_cut_at_pauses(tmp_path: Path) -> None:
    job_id = _job(_long_wav(tmp_path / "long.wav", 150, pause_at=(47, 104)))
    engine = RecordingTranscriber()

    runner.process_job(job_id, transcriber=engine)

    job = _load(job_id)
    assert job.status == JobStatus.DONE
    assert "split" in job.stage_timings
    assert "load_model" not in job.stage_timings
    assert len(engine.calls) == 3  # ceil(150 / 60)
    lengths = [duration for duration, _ in engine.calls]
    assert 47 <= lengths[0] <= 48  # cut inside the pause at 47-48 s, not at the even 50 s
    assert sum(lengths) == pytest.approx(150, abs=0.1)
    with session_scope() as session:
        segments = session.get_one(Job, job_id).segments
        starts = [s.start_s for s in segments]
        assert starts == sorted(starts)
        assert segments[-1].end_s == pytest.approx(150, abs=0.1)
        assert [s.idx for s in segments] == list(range(len(segments)))
    assert not storage.chunks_dir(job_id).exists()  # checkpoints are removed once saved


@requires_ffmpeg
@pytest.mark.usefixtures("short_chunks")
def test_a_retry_resumes_from_the_last_finished_piece(tmp_path: Path) -> None:
    job_id = _job(_long_wav(tmp_path / "long.wav", 150))

    with pytest.raises(TransientError):
        runner.process_job(job_id, transcriber=RecordingTranscriber(fail_on_call=3))
    assert _load(job_id).progress > 0.5  # two of three pieces were done

    runner.mark_retrying(job_id, "GPU out of memory")
    second = RecordingTranscriber()
    runner.process_job(job_id, transcriber=second)

    assert len(second.calls) == 1  # only the piece that failed
    job = _load(job_id)
    assert job.status == JobStatus.DONE
    assert job.duration_s == pytest.approx(150, abs=0.1)


@requires_ffmpeg
@pytest.mark.usefixtures("short_chunks")
def test_later_pieces_keep_the_language_of_the_first_confident_piece(tmp_path: Path) -> None:
    job_id = _job(_long_wav(tmp_path / "long.wav", 150))
    engine = RecordingTranscriber()

    runner.process_job(job_id, transcriber=engine)

    assert [language for _, language in engine.calls] == [None, "en", "en"]


@requires_ffmpeg
@pytest.mark.usefixtures("db")
def test_the_transcript_is_cleaned_before_it_is_saved(tmp_path: Path) -> None:
    class Noisy(FakeTranscriber):
        def transcribe(self, audio_path: Path, *, language: str | None = None) -> Transcription:
            result = super().transcribe(audio_path, language=language)
            noisy = [
                Segment(id=0, start=0, end=2, text="  Hello   there ."),
                Segment(id=1, start=2, end=4, text="Hello there."),
                Segment(id=2, start=4, end=6, text="Thanks for watching!"),
            ]
            return replace(result, segments=noisy)

    job_id = _job(write_wav(tmp_path / "in.wav", 6))

    runner.process_job(job_id, transcriber=Noisy())

    with session_scope() as session:
        segments = session.get_one(Job, job_id).segments
        assert [(s.start_s, s.end_s, s.text) for s in segments] == [(0, 4, "Hello there.")]


@requires_ffmpeg
@pytest.mark.usefixtures("short_chunks")
def test_engines_without_a_language_confidence_still_keep_one_language(tmp_path: Path) -> None:
    class NoConfidence(RecordingTranscriber):
        def transcribe(self, audio_path: Path, *, language: str | None = None) -> Transcription:
            return replace(
                super().transcribe(audio_path, language=language), language_probability=None
            )

    job_id = _job(_long_wav(tmp_path / "long.wav", 150))
    engine = NoConfidence()

    runner.process_job(job_id, transcriber=engine)

    assert [language for _, language in engine.calls] == [None, "en", "en"]
