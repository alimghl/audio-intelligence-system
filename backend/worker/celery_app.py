from celery import Celery
from celery.signals import setup_logging

from backend.config import get_settings
from backend.observability import configure_logging

celery_app = Celery("audio_intelligence", broker=get_settings().redis_url)
celery_app.conf.worker_hijack_root_logger = False  # keep our JSON logging


@setup_logging.connect
def _setup_logging(**_: object) -> None:
    """Celery calls this instead of configuring its own logging."""
    configure_logging()
