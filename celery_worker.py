from datetime import timedelta
from celery import Celery

from app.config import settings
from app.utils import setup_logging


setup_logging()

celery_app = Celery(
    "ai_kyiv_news",
    broker=settings.rabbitmq_url,
    backend=settings.redis_url,
    include=["app.tasks"],
)

celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    enable_utc=True,
    result_expires=3600,
)
celery_app.conf.beat_schedule = {
    "parse-news-sites-every-30-minutes": {
        "task": "tasks.parse_sites_task",
        "schedule": timedelta(minutes=30),
    },
    "parse-news-telegram-every-30-minutes": {
        "task": "tasks.parse_telegram_task",
        "schedule": timedelta(minutes=30),
    },
    "publish-next-pending-every-5-minutes": {
        "task": "tasks.publish_next_pending_task",
        "schedule": timedelta(minutes=5),
    },
}
