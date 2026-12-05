"""Runs one transcription job through its stages and records progress in the database.

Stages: normalize (with pre-processing) -> [split when longer than chunk threshold] ->
transcribe (including model load) -> postprocess -> save. Long audio is transcribed piece by
piece with a checkpoint after each piece, so a retry resumes instead of starting over. New work
is added here as a further stage.
"""

import shutil
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from uuid import UUID

from sqlalchemy import delete

from backend import storage
from backend.config import get_settings
from backend.db.models import Job, SegmentRow, utcnow
from backend.db.session import session_scope
from backend.engines.base import Transcriber, Transcription
from backend.engines.factory import get_transcriber
from backend.observability import get_logger
from backend.pipeline import audio, chunking, postprocess, quality
from backend.schemas import JobStatus, QualityReport

log = get_logger(__name__)

# Share of the progress bar each stage completes when it finishes.
_PROGRESS_AFTER = {
    "normalize": 0.08,
    "split": 0.12,
    "transcribe": 0.92,
    "postprocess": 0.95,
    "save": 1.0,
}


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

    settings = get_settings()
    source = storage.original_path(job_id, filename)
    wav = storage.normalized_path(job_id)
    timings: dict[str, float] = {}

    with _stage(job_id, "normalize", timings):
        info = audio.probe(source)
        # ffmpeg decodes far faster than real time; the floor covers slow disks and startup.
        audio.normalize(
            source,
            wav,
            timeout_s=max(120.0, info.duration_s / 2),
            preprocess=settings.audio_preprocess,
        )

    threshold_s = settings.job_chunk_s + settings.job_chunk_search_s
    duration = chunking.wav_duration(wav)
    if duration > threshold_s:
        with _stage(job_id, "split", timings):
            energies, duration = chunking.frame_energies(wav)
            spans = chunking.plan_chunks(
                energies,
                duration,
                target_s=settings.job_chunk_s,
                search_s=settings.job_chunk_search_s,
            )
        log.info("audio_split", pieces=len(spans), lengths_s=[round(s.duration) for s in spans])
    else:
        spans = [chunking.ChunkSpan(0, 0.0, round(duration, 3))]

    engine = transcriber or get_transcriber()
    start_progress = _PROGRESS_AFTER["split" if "split" in timings else "normalize"]
    with _stage(job_id, "transcribe", timings):
        engine.load()  # instant once loaded; the first run may download the model
        raw = _transcribe_pieces(
            job_id, engine, wav, spans, language_hint, start_progress=start_progress
        )

    with _stage(job_id, "postprocess", timings):
        segments, cleanup = postprocess.clean_segments(raw.segments)
        result = replace(raw, segments=segments)
    if cleanup.changed:
        log.info(
            "transcript_cleaned",
            kept=cleanup.kept,
            dropped_empty=cleanup.dropped_empty,
            dropped_hallucinations=cleanup.dropped_hallucinations,
            merged_repeats=cleanup.merged_repeats,
            fixed_timestamps=cleanup.fixed_timestamps,
        )

    report = quality.assess(result, language_hint)
    with _stage(job_id, "save", timings):
        _save_result(job_id, result, timings, report)
    shutil.rmtree(storage.chunks_dir(job_id), ignore_errors=True)  # checkpoints are not needed now

    log.info(
        "job_done",
        segments=len(result.segments),
        pieces=len(spans),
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


def _transcribe_pieces(
    job_id: UUID,
    engine: Transcriber,
    wav: Path,
    spans: list[chunking.ChunkSpan],
    language_hint: str | None,
    *,
    start_progress: float = _PROGRESS_AFTER["normalize"],
) -> Transcription:
    """Transcribe each piece, reusing checkpoints from earlier attempts, and stitch them."""
    folder = storage.chunks_dir(job_id)
    folder.mkdir(parents=True, exist_ok=True)
    total_s = max(spans[-1].end, 0.001)
    end_progress = _PROGRESS_AFTER["transcribe"]
    language = language_hint
    pieces: list[tuple[chunking.ChunkSpan, Transcription]] = []
    resumed = 0

    for span in spans:
        if len(spans) > 1:
            _update(job_id, stage=f"transcribe:{span.index + 1}/{len(spans)}")
        checkpoint = folder / f"{span.index:04d}.json"
        result = chunking.load_checkpoint(checkpoint, span)
        if result is not None:
            resumed += 1
        else:
            if len(spans) == 1:
                piece_path = wav  # nothing to cut
            else:
                piece_path = chunking.write_chunk(wav, span, folder / f"{span.index:04d}.wav")
            result = engine.transcribe(piece_path, language=language)
            chunking.save_checkpoint(checkpoint, span, result)
            if piece_path != wav:
                piece_path.unlink(missing_ok=True)
        pieces.append((span, result))

        # Keep every piece in the language the first confident piece was heard in.
        # Otherwise a quiet or noisy piece could switch the transcript to another language.
        if language is None and _confident(result):
            language = result.language

        done = (span.end / total_s) * (end_progress - start_progress) + start_progress
        _update(job_id, progress=round(min(done, end_progress), 4))

    if resumed:
        log.info("transcription_resumed", reused_pieces=resumed, pieces=len(spans))
    return chunking.merge(pieces)


def _confident(result: Transcription) -> bool:
    """Trust the language of a piece. Engines that report no confidence (APIs) are trusted."""
    return bool(
        result.language
        and (
            result.language_probability is None
            or result.language_probability >= quality.MIN_LANGUAGE_PROBABILITY
        )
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
