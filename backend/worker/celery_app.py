from celery import Celery

from backend.config import get_settings

celery_app = Celery("audio_intelligence", broker=get_settings().redis_url)
