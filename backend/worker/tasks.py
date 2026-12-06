"""Celery tasks. Thin wrappers: the work itself lives in backend.pipeline."""

from uuid import UUID

from celery import Task

from backend.config import get_settings
from backend.errors import PermanentError, TransientError
from backend.observability import bind_context, clear_context, get_logger
from backend.pipeline.runner import mark_failed, mark_retrying, process_job
from backend.worker.celery_app import TRANSCRIBE_TASK, celery_app

log = get_logger(__name__)


def retry_delay(attempt: int) -> int:
    """Exponential backoff in seconds: 10, 20, 40, ... capped at 5 minutes."""
    return min(10 * 2**attempt, 300)


@celery_app.task(bind=True, name=TRANSCRIBE_TASK)
def transcribe(self: Task, job_id: str) -> None:
    """Run one job and apply the retry policy to whatever error the pipeline raises.

    The pipeline (process_job) does the work and raises one of two error types; this task only
    decides what happens next: fail the job, retry it later, or report a crash.
    """
    # Tag every log line from this run with the job and attempt number.
    clear_context()
    bind_context(job_id=job_id, attempt=self.request.retries + 1)
    job_uuid = UUID(job_id)
    try:
        process_job(job_uuid)
    except PermanentError as exc:
        # Retrying cannot help: unreadable or corrupt audio, credentials the STT API
        # rejects, or a request or response it refuses. Fail now; the message is shown
        # to the user.
        log.warning("job_failed", reason=str(exc))
        mark_failed(job_uuid, str(exc))
    except TransientError as exc:
        # Likely to pass on a later try: a timeout or network error reaching the STT API,
        # its rate limit (429) or outage (5xx), or GPU out of memory. Retry with
        # exponential backoff; once JOB_MAX_RETRIES is used up, fail the job.
        if self.request.retries >= get_settings().job_max_retries:
            log.error("job_failed_after_retries", reason=str(exc))
            mark_failed(job_uuid, f"Gave up after repeated temporary errors: {exc}")
            return
        delay = retry_delay(self.request.retries)
        log.warning("job_retry_scheduled", reason=str(exc), delay_s=delay)
        mark_retrying(job_uuid, str(exc))  # back to QUEUED, stage "waiting to retry"
        raise self.retry(exc=exc, countdown=delay) from exc
    except Exception:
        # A bug, not a known failure: log the traceback, fail the job, and re-raise so
        # Celery records it too.
        log.exception("job_crashed")
        mark_failed(job_uuid, "Unexpected error while processing the file")
        raise
