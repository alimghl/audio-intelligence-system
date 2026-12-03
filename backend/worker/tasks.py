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
    clear_context()
    bind_context(job_id=job_id, attempt=self.request.retries + 1)
    job_uuid = UUID(job_id)
    try:
        process_job(job_uuid)
    except PermanentError as exc:
        log.warning("job_failed", reason=str(exc))
        mark_failed(job_uuid, str(exc))
    except TransientError as exc:
        if self.request.retries >= get_settings().job_max_retries:
            log.error("job_failed_after_retries", reason=str(exc))
            mark_failed(job_uuid, f"Gave up after repeated temporary errors: {exc}")
            return
        delay = retry_delay(self.request.retries)
        log.warning("job_retry_scheduled", reason=str(exc), delay_s=delay)
        mark_retrying(job_uuid, str(exc))
        raise self.retry(exc=exc, countdown=delay) from exc
    except Exception:
        log.exception("job_crashed")
        mark_failed(job_uuid, "Unexpected error while processing the file")
        raise
