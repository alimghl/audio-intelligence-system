"""Transcription endpoints: upload audio, follow the job, and fetch the transcript and audio.

The API side of a job. It validates and stores uploads, records the job and queues it; the
worker does the transcription (backend/worker/tasks.py -> backend/pipeline/runner.py).
Route docstrings are published as the endpoint descriptions in Swagger and docs/openapi.json,
so they are written for API users; developer notes go in comments.

Routes (prefix /v1/transcriptions unless noted):
    create_transcription  POST   ""                 Upload a file and queue a job (202)
    list_transcriptions   GET    ""                 Recent jobs; users see only their own
    get_transcription     GET    /{id}              Status, stage, progress, timings, quality
    get_result            GET    /{id}/result       Transcript as JSON or SRT, once DONE
    get_audio             GET    /{id}/audio        Original upload as a download
    get_audio_link        GET    /{id}/audio-link   Signed one-hour URL for audio players
    get_signed_audio      GET    /v1/media/{id}/audio  Audio for a signed URL, no login

Helpers:
    enqueue               Send the job_id to the worker queue (replaced in tests)
    _visible_job          Load a job the caller may see, else 404
    _audio_file           File response for a job's original upload
    _summary              Job row -> list item
    _quality              Stored quality JSON -> QualityReport
    _supported_languages  Language hint for error messages
    _too_large            The 413 error for oversized uploads
"""

import mimetypes
import re
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile, status
from fastapi.responses import FileResponse, PlainTextResponse
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from backend import storage
from backend.api.openapi import errors
from backend.config import get_settings
from backend.db.models import Job
from backend.db.session import DbSession
from backend.engines.capabilities import effective_capabilities
from backend.errors import PermanentError
from backend.observability import bind_context, get_logger
from backend.pipeline import audio
from backend.pipeline.subtitles import to_srt
from backend.schemas import (
    EngineInfo,
    JobCreated,
    JobDetail,
    JobList,
    JobStatus,
    JobSummary,
    MediaLink,
    QualityReport,
    Segment,
    TranscriptResult,
)
from backend.security import CurrentPrincipal, Principal, media_signature_valid, sign_media
from backend.worker.celery_app import TRANSCRIBE_TASK, celery_app

log = get_logger(__name__)

router = APIRouter(prefix="/v1/transcriptions", tags=["transcriptions"])
media_router = APIRouter(prefix="/v1/media", tags=["transcriptions"])

_LANGUAGE = re.compile(r"^[a-z]{2,3}$")
_AUDIO_LINK_TTL_S = 3600

_AUDIO_BODY = {
    200: {
        "description": "The original audio file. Supports `Range` requests.",
        "content": {"audio/*": {"schema": {"type": "string", "format": "binary"}}},
    }
}
_SRT_BODY = {
    200: {
        "description": "JSON transcript, or an SRT file when `format=srt`.",
        "content": {
            "application/x-subrip": {
                "schema": {"type": "string"},
                "example": "1\n00:00:00,000 --> 00:00:04,200\nThanks for calling.\n",
            }
        },
    }
}


def enqueue(job_id: UUID) -> None:
    """Hand the job to the worker. Kept separate so tests can replace it."""
    celery_app.send_task(TRANSCRIBE_TASK, args=[str(job_id)])


@router.post(
    "",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Upload audio for transcription",
    response_description="The job was queued.",
    responses=errors(401, 413, 415, 422, 503),
)
def create_transcription(
    principal: CurrentPrincipal,
    session: DbSession,
    file: Annotated[UploadFile, File(description="Audio file to transcribe")],
    language: Annotated[str | None, Form(description="ISO 639-1 code; empty = detect")] = None,
) -> JobCreated:
    """Upload an audio file (multipart form) and start a background transcription job.

    The file type, language, size and duration are checked against `GET /v1/capabilities`
    before anything is queued. The response returns at once with `202` and a `job_id`; poll
    `GET /v1/transcriptions/{job_id}` until `status` is `DONE` or `FAILED`.

    Roles: any authenticated caller. The job belongs to the signed-in user.
    """
    # Entry point of every transcription: validate -> save and probe -> create job -> enqueue.
    # All checks run here, before queuing, so a bad file is refused at once and never
    # reaches the worker. The work itself happens later in the worker (backend/worker/tasks.py).

    # 1. Check the request against the same capabilities the web app reads, so both agree.
    settings = get_settings()
    caps = effective_capabilities(settings)
    filename = Path(file.filename or "").name  # keep the base name only; never a path
    if Path(filename).suffix.lower() not in caps.formats:
        raise HTTPException(
            status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            f"Unsupported file type. Use one of: {', '.join(sorted(caps.formats))}",
        )
    language = (language or "").strip().lower() or None
    if language and not _LANGUAGE.match(language):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "language must be an ISO code")
    if language and language not in caps.languages:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"The speech model '{caps.model}' does not support language '{language}'. "
            + _supported_languages(caps.languages),
        )
    if not language and not caps.auto_detect:
        only = next(iter(caps.languages))
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"The speech model '{caps.model}' cannot detect the language. Choose '{only}'.",
        )
    if file.size is not None and file.size > caps.max_upload_mb * 1024 * 1024:
        raise _too_large(caps.max_upload_mb)

    # 2. Stream the file to disk (stopping at the size limit), then ask ffprobe whether it
    #    is really audio and how long it is. On any failure the job folder is deleted.
    job_id = uuid4()
    bind_context(job_id=str(job_id))
    destination = storage.original_path(job_id, filename)
    try:
        size = storage.save_upload(file.file, destination, caps.max_upload_mb * 1024 * 1024)
        info = audio.probe(destination)
    except storage.UploadTooLargeError:
        storage.delete_job_files(job_id)
        raise _too_large(caps.max_upload_mb) from None
    except PermanentError as exc:
        storage.delete_job_files(job_id)
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc).capitalize()) from exc

    if info.duration_s > caps.max_duration_s:
        storage.delete_job_files(job_id)
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"Audio is {info.duration_s / 60:.0f} min long; "
            f"the limit is {caps.max_duration_s / 60:.0f} min",
        )

    # 3. Record the job as QUEUED before enqueuing, so the worker always finds its row.
    job = Job(
        id=job_id,
        owner_id=principal.user_id,
        filename=filename,
        size_bytes=size,
        language_hint=language,
        duration_s=info.duration_s,
    )
    session.add(job)
    session.commit()

    # 4. Send only the job_id to Redis; the database stays the source of truth. If the
    #    queue is down, mark the job FAILED (so it does not wait forever) and return 503.
    try:
        enqueue(job_id)
    except Exception as exc:
        log.exception("enqueue_failed")
        job.status = JobStatus.FAILED
        job.error = "The job queue is unavailable. Please try again."
        session.commit()
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, job.error) from exc

    log.info("job_created", size_bytes=size, audio_s=info.duration_s, codec=info.codec)
    return JobCreated(job_id=job_id, status=job.status)


@router.get("", summary="List transcription jobs", responses=errors(401, 422))
def list_transcriptions(
    principal: CurrentPrincipal,
    session: DbSession,
    limit: Annotated[int, Query(ge=1, le=200, description="Most jobs to return")] = 50,
) -> JobList:
    """Most recent jobs first.

    Roles: `user` sees their own jobs; `admin` and `service` see all jobs.
    """
    query = select(Job).options(selectinload(Job.owner)).order_by(Job.created_at.desc())
    if not principal.sees_all_jobs:
        query = query.where(Job.owner_id == principal.user_id)
    jobs = session.scalars(query.limit(limit))
    return JobList(items=[_summary(job) for job in jobs])


@router.get("/{job_id}", summary="Get job status", responses=errors(401, 404, 422))
def get_transcription(job_id: UUID, principal: CurrentPrincipal, session: DbSession) -> JobDetail:
    """Status, stage, progress, per-stage timings, attempts, error and quality report.

    Roles: the owner, `admin`, `service`. Other users get `404`.
    """
    job = _visible_job(session, job_id, principal)
    return JobDetail(
        **_summary(job).model_dump(),
        stage=job.stage,
        stage_timings=job.stage_timings or {},
        size_bytes=job.size_bytes,
        language=job.language,
        attempts=job.attempts,
        error=job.error,
        finished_at=job.finished_at,
        quality=_quality(job),
    )


@router.get(
    "/{job_id}/result",
    response_model=TranscriptResult,
    summary="Download the transcript",
    responses={**_SRT_BODY, **errors(401, 404, 409, 422)},
)
def get_result(
    job_id: UUID,
    principal: CurrentPrincipal,
    session: DbSession,
    format: Annotated[  # noqa: A002
        Literal["json", "srt"], Query(description="json for segments, srt for subtitles")
    ] = "json",
) -> TranscriptResult | PlainTextResponse:
    """The transcript as JSON (segments with timestamps) or as an SRT subtitle file.

    Returns `409` until the job is `DONE`.

    Roles: the owner, `admin`, `service`. Other users get `404`.
    """
    job = _visible_job(session, job_id, principal)
    if job.status != JobStatus.DONE:
        raise HTTPException(status.HTTP_409_CONFLICT, f"Transcript not ready (job is {job.status})")

    segments = [
        Segment(
            id=row.idx, start=row.start_s, end=row.end_s, text=row.text, avg_logprob=row.avg_logprob
        )
        for row in job.segments
    ]
    if format == "srt":
        name = f"{Path(job.filename).stem}.srt"
        return PlainTextResponse(
            to_srt(segments),
            media_type="application/x-subrip",
            headers={"Content-Disposition": f'attachment; filename="{name}"'},
        )
    return TranscriptResult(
        job_id=job.id,
        language=job.language,
        duration=job.duration_s or 0.0,
        engine=EngineInfo.model_validate(job.engine),
        segments=segments,
        quality=_quality(job),
    )


@router.get(
    "/{job_id}/audio",
    response_class=FileResponse,
    summary="Download the original audio",
    responses={**_AUDIO_BODY, **errors(401, 404, 422)},
)
def get_audio(job_id: UUID, principal: CurrentPrincipal, session: DbSession) -> FileResponse:
    """The original upload as an attachment.

    Browsers cannot add auth headers to `<audio>` tags; use the audio-link endpoint for that.

    Roles: the owner, `admin`, `service`. Other users get `404`.
    """
    return _audio_file(_visible_job(session, job_id, principal))


@router.get(
    "/{job_id}/audio-link", summary="Get a signed audio URL", responses=errors(401, 404, 422)
)
def get_audio_link(job_id: UUID, principal: CurrentPrincipal, session: DbSession) -> MediaLink:
    """A signed URL for the audio, valid for one hour, for players that cannot send headers.

    Anyone holding the URL can play the file until it expires, so do not log or share it.

    Roles: the owner, `admin`, `service`. Other users get `404`.
    """
    job = _visible_job(session, job_id, principal)
    expires_at = int(time.time()) + _AUDIO_LINK_TTL_S
    signature = sign_media(f"audio:{job.id}", expires_at)
    return MediaLink(
        url=f"/v1/media/{job.id}/audio?expires={expires_at}&signature={signature}",
        expires_at=datetime.fromtimestamp(expires_at, UTC),
    )


@media_router.get(
    "/{job_id}/audio",
    response_class=FileResponse,
    summary="Stream audio from a signed URL",
    responses={**_AUDIO_BODY, **errors(403, 404, 422)},
)
def get_signed_audio(
    job_id: UUID,
    session: DbSession,
    expires: Annotated[int, Query(description="Unix time the link expires")],
    signature: Annotated[str, Query(max_length=128, description="HMAC from the audio-link")],
) -> FileResponse:
    """Serve audio for a URL from the audio-link endpoint. Supports `Range`, so players can seek.

    Roles: no authentication; the signature is the credential. A wrong or expired signature
    returns `403`.
    """
    if not media_signature_valid(f"audio:{job_id}", expires, signature):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This audio link is invalid or has expired")
    job = session.get(Job, job_id)
    if job is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Transcription not found")
    return _audio_file(job, inline=True)


def _audio_file(job: Job, *, inline: bool = False) -> FileResponse:
    """Return the job's original upload, played in the browser (inline) or downloaded.

    Raises 404 when the file is gone from storage even though the job still exists.
    """
    path = storage.original_path(job.id, job.filename)
    if not path.is_file():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Audio file is no longer available")
    return FileResponse(
        path,
        media_type=mimetypes.guess_type(job.filename)[0] or "application/octet-stream",
        filename=job.filename,
        content_disposition_type="inline" if inline else "attachment",
    )


def _visible_job(session: Session, job_id: UUID, principal: Principal) -> Job:
    """Load a job the caller may see. Other users' jobs look like they do not exist."""
    job = session.get(Job, job_id)
    if job is None or not (principal.sees_all_jobs or job.owner_id == principal.user_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Transcription not found")
    return job


def _summary(job: Job) -> JobSummary:
    """Build the short list item for a job; needs_review is true when it has quality flags."""
    return JobSummary(
        job_id=job.id,
        filename=job.filename,
        status=job.status,
        progress=job.progress,
        duration_s=job.duration_s,
        owner=job.owner.username if job.owner else None,
        owner_name=job.owner.full_name if job.owner else None,
        needs_review=bool(job.quality and job.quality.get("flags")),
        created_at=job.created_at,
    )


def _quality(job: Job) -> QualityReport | None:
    """Turn the quality JSON stored on the job into a report; None until the job is DONE."""
    return QualityReport.model_validate(job.quality) if job.quality else None


def _supported_languages(languages: dict[str, str]) -> str:
    """Short enough for an error message: list a few, point to the full list otherwise."""
    if len(languages) <= 12:
        return f"Supported: {', '.join(sorted(languages))}"
    return "See GET /v1/capabilities for the supported languages."


def _too_large(limit_mb: int) -> HTTPException:
    """The 413 error for an upload over MAX_UPLOAD_MB, used before and during streaming."""
    return HTTPException(
        status.HTTP_413_CONTENT_TOO_LARGE, f"File is larger than the {limit_mb} MB limit"
    )
