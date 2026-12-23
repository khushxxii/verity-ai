from concurrent.futures import ThreadPoolExecutor
from uuid import UUID

from kombu.exceptions import OperationalError

from verity.config import get_settings
from verity.embeddings import get_embedder
from verity.jobs.celery_app import celery_app
from verity.logs import get_logger

logger = get_logger(__name__)

_thread = ThreadPoolExecutor(max_workers=1, thread_name_prefix="jobs")


def enqueue_ingestion(organisation_id: UUID, job_id: UUID) -> bool:
    """Queue a job. Call it after the commit, or the worker may not find the row.

    If the broker is down the job row remains, and `requeue_stale_jobs` queues it later.
    """
    if get_settings().job_runner == "thread":
        _thread.submit(_run_ingestion, organisation_id, job_id)
        return True
    try:
        celery_app.send_task("verity.ingest_document", args=[str(organisation_id), str(job_id)])
    except (OperationalError, ConnectionError, TimeoutError):
        logger.error("broker_unavailable", job_id=str(job_id))
        return False
    return True


def warm_up_embedder() -> None:
    """Load the model once the queued documents are done, so that the first question need not wait.

    Only for JOB_RUNNER=thread, where the API and the jobs share one process and one model.
    """
    if get_settings().job_runner == "thread":
        _thread.submit(lambda: get_embedder().embed(["warm up"]))


def _run_ingestion(organisation_id: UUID, job_id: UUID) -> None:
    from verity.jobs.tasks import ingest_document  # imports this module

    ingest_document.apply(args=[str(organisation_id), str(job_id)])
