from uuid import UUID

from kombu.exceptions import OperationalError

from verity.jobs.celery_app import celery_app
from verity.logs import get_logger

logger = get_logger(__name__)


def enqueue_ingestion(organisation_id: UUID, job_id: UUID) -> bool:
    """Queue a job. Call it after the commit, or the worker may not find the row.

    If the broker is down the job row remains, and `requeue_stale_jobs` queues it later.
    """
    try:
        celery_app.send_task("verity.ingest_document", args=[str(organisation_id), str(job_id)])
    except (OperationalError, ConnectionError, TimeoutError):
        logger.error("broker_unavailable", job_id=str(job_id))
        return False
    return True
