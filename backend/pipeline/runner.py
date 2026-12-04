"""Runs one transcription job through its stages and records progress in the database.

Stages today: normalize -> load_model -> transcribe -> save. Pre-processing, chunking and
indexing for Q&A will slot in as further stages without changing the job contract.
"""

import time
from collections.abc import Iterator
from contextlib import contextmanager
from uuid import UUID

from sqlalchemy import delete

from backend import storage
from backend.db.models import Job, SegmentRow, utcnow
from backend.db.session import session_scope
from backend.engines.base import Transcriber, Transcription
from backend.engines.factory import get_transcriber
from backend.observability import get_logger
from backend.pipeline import audio, quality
from backend.schemas import JobStatus, QualityReport

log = get_logger(__name__)

# Share of the progress bar each stage completes when it finishes.
_PROGRESS_AFTER = {"normalize": 0.10, "load_model": 0.15, "transcribe": 0.95, "save": 1.0}


def process_job(job_id: UUID, transcriber: Transcriber | None = None) -> None:
    """Transcribe one job. Raises TransientError/PermanentError for the caller to handle."""
    with session_scope() as session:
        job = session.get(Job, job_id)
        if job is None:
            log.warning("job_not_found")
            return
        if job.status == JobStatus.DONE:
            log.info("job_already_done")
            return
        job.status = JobStatus.PROCESSING
        job.attempts += 1
        job.error = None
        job.started_at = job.started_at or utcnow()
        filename, language_hint = job.filename, job.language_hint

    source = storage.original_path(job_id, filename)
    wav = storage.normalized_path(job_id)
    timings: dict[str, float] = {}

    with _stage(job_id, "normalize", timings):
        info = audio.probe(source)
        # ffmpeg decodes far faster than real time; the floor covers slow disks and startup.
        audio.normalize(source, wav, timeout_s=max(120.0, info.duration_s / 2))

    engine = transcriber or get_transcriber()
    with _stage(job_id, "load_model", timings):
        engine.load()  # instant once loaded; the first run may download the model

    with _stage(job_id, "transcribe", timings):
        result = engine.transcribe(wav, language=language_hint)

    report = quality.assess(result, language_hint)
    with _stage(job_id, "save", timings):
        _save_result(job_id, result, timings, report)

    log.info(
        "job_done",
        segments=len(result.segments),
        audio_s=result.duration,
        took_s=round(sum(timings.values()), 2),
    )
    if report.flags:
        log.warning(
            "quality_flagged",
            flags=[flag.code for flag in report.flags],
            words=report.metrics.words,
            words_per_min=report.metrics.words_per_min,
            language=result.language,
            detected_language=result.detected_language,
            language_probability=report.metrics.language_probability,
        )


def mark_failed(job_id: UUID, message: str) -> None:
    """Record a final failure. The message is shown to the user, so keep it readable."""
    with session_scope() as session:
        job = session.get(Job, job_id)
        if job is None:
            return
        job.status = JobStatus.FAILED
        job.error = message[:1000]
        job.finished_at = utcnow()


def mark_retrying(job_id: UUID, message: str) -> None:
    """Put a job back in the queue after a temporary failure."""
    with session_scope() as session:
        job = session.get(Job, job_id)
        if job is None:
            return
        job.status = JobStatus.QUEUED
        job.stage = "waiting to retry"
        job.error = message[:1000]


@contextmanager
def _stage(job_id: UUID, name: str, timings: dict[str, float]) -> Iterator[None]:
    """Mark the stage as current, time it, and advance progress when it completes."""
    _update(job_id, stage=name)
    started = time.perf_counter()
    yield
    timings[name] = round(time.perf_counter() - started, 3)
    _update(job_id, progress=_PROGRESS_AFTER[name], stage_timings=dict(timings))
    log.info("stage_done", stage=name, took_s=timings[name])


def _update(job_id: UUID, **fields: object) -> None:
    with session_scope() as session:
        job = session.get(Job, job_id)
        if job is not None:
            for key, value in fields.items():
                setattr(job, key, value)


def _save_result(
    job_id: UUID, result: Transcription, timings: dict[str, float], report: QualityReport
) -> None:
    with session_scope() as session:
        session.execute(delete(SegmentRow).where(SegmentRow.job_id == job_id))
        session.add_all(
            SegmentRow(
                job_id=job_id,
                idx=segment.id,
                start_s=segment.start,
                end_s=segment.end,
                text=segment.text,
                avg_logprob=segment.avg_logprob,
            )
            for segment in result.segments
        )
        job = session.get_one(Job, job_id)
        job.status = JobStatus.DONE
        job.stage = None
        job.error = None
        job.duration_s = result.duration
        job.language = result.language
        job.engine = result.engine.model_dump()
        job.finished_at = utcnow()
        job.stage_timings = dict(timings)
        job.quality = report.model_dump()
