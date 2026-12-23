from celery import Celery
from celery.signals import setup_logging

from verity.config import get_settings
from verity.logs import configure_logging

settings = get_settings()

celery_app = Celery("verity", broker=settings.redis_url, include=["verity.jobs.tasks"])
celery_app.conf.update(
    # Results live in PostgreSQL, next to the document they describe.
    task_ignore_result=True,
    # Acknowledge after the work, so a worker that dies mid-task leaves it to be picked up again.
    # The job ownership check makes a second delivery harmless.
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    # A hostile file may make a parser loop. The soft limit records a failure, the hard one kills.
    task_soft_time_limit=600,
    task_time_limit=660,
    worker_max_tasks_per_child=200,
    broker_connection_retry_on_startup=True,
    # Must exceed the time limit, or Redis hands a running task to a second worker.
    broker_transport_options={"visibility_timeout": 1800, "socket_connect_timeout": 3},
    task_publish_retry_policy={"max_retries": 1},
    beat_schedule={
        "requeue-stale-jobs": {"task": "verity.requeue_stale_jobs", "schedule": 300.0},
        "delete-expired-sessions": {
            "task": "verity.delete_expired_sessions",
            "schedule": 3600.0,
        },
        "delete-expired-guests": {
            "task": "verity.delete_expired_guests",
            "schedule": 900.0,
        },
    },
)


@setup_logging.connect
def _configure_logging(**_kwargs: object) -> None:
    configure_logging(settings.log_level, json_output=settings.log_json)
