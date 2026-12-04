from celery import Celery
from celery.signals import setup_logging

from backend.config import get_settings
from backend.observability import configure_logging

TRANSCRIBE_TASK = "transcriptions.process"

celery_app = Celery(
    "audio_intelligence",
    broker=get_settings().redis_url,
    include=["backend.worker.tasks"],
)
celery_app.conf.update(
    worker_hijack_root_logger=False,  # keep our JSON logging
    task_ignore_result=True,  # job state lives in Postgres
    task_acks_late=True,  # a crashed worker hands the job to the next one
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,  # long jobs: do not reserve work another worker could take
    broker_connection_retry_on_startup=True,
)


@setup_logging.connect
def _setup_logging(**_: object) -> None:
    """Celery calls this instead of configuring its own logging."""
    configure_logging()
