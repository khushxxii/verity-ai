from datetime import UTC, datetime, timedelta
from functools import lru_cache
from pathlib import Path
from uuid import UUID

from celery import Task
from celery.exceptions import SoftTimeLimitExceeded
from sqlalchemy import delete, select

from verity.config import get_settings
from verity.db.models import (
    Document,
    DocumentStatus,
    IngestionJob,
    JobStatus,
    Organisation,
    UserSession,
)
from verity.db.session import get_session_factory, tenant_session
from verity.embeddings import Embedder, get_embedder
from verity.embeddings.precomputed import PrecomputedEmbedder
from verity.errors import ConfigurationError
from verity.ingestion.parsers import ParserLimits
from verity.ingestion.pipeline import IngestionPipeline
from verity.jobs.celery_app import celery_app
from verity.jobs.queue import enqueue_ingestion
from verity.logs import get_logger
from verity.services import demo
from verity.storage import get_storage

logger = get_logger(__name__)

_MAX_RETRIES = 4


@lru_cache
def _precomputed(path: Path) -> Embedder:
    return PrecomputedEmbedder(get_embedder(), path)


def build_ingestion_pipeline() -> IngestionPipeline:
    settings = get_settings()
    return IngestionPipeline(
        get_session_factory(),
        get_storage(),
        _precomputed(vectors) if (vectors := settings.demo.vectors_path) else get_embedder(),
        settings.chunking,
        ParserLimits(settings.max_document_pages, settings.max_document_characters),
    )


@celery_app.task(name="verity.ingest_document", bind=True, max_retries=_MAX_RETRIES)
def ingest_document(self: Task, organisation_id: str, job_id: str) -> None:
    pipeline = build_ingestion_pipeline()
    org, job = UUID(organisation_id), UUID(job_id)
    try:
        pipeline.run(org, job)
    except SoftTimeLimitExceeded:
        pipeline.fail(org, job, "timeout", "Processing took too long. Split the document up.")
    except ConfigurationError as error:
        # Retrying cannot fix a missing key or model. The reason goes to the log for operators.
        logger.error("ingestion_misconfigured", reason=error.message)
        pipeline.fail(
            org, job, error.code, "Indexing is not set up correctly. Ask your administrator."
        )
    except Exception as error:
        if self.request.retries >= _MAX_RETRIES:
            logger.exception("ingestion_gave_up", job_id=job_id)
            pipeline.fail(
                org, job, "internal_error", "Processing failed several times. Try re-indexing it."
            )
            return
        logger.warning("ingestion_retrying", job_id=job_id, error_type=type(error).__name__)
        raise self.retry(exc=error, countdown=5 * 3**self.request.retries) from error


@celery_app.task(name="verity.requeue_stale_jobs")
def requeue_stale_jobs() -> None:
    """Queue documents again whose job was lost, for example while Redis was unavailable."""
    cutoff = datetime.now(UTC) - timedelta(minutes=get_settings().stale_job_minutes)
    with tenant_session() as session:
        organisation_ids = list(session.scalars(select(Organisation.id)))
    # Row-level security hides documents until a tenant is set, so this goes one by one.
    for organisation_id in organisation_ids:
        with tenant_session(organisation_id) as session:
            jobs = session.scalars(
                select(IngestionJob)
                .join(Document, Document.current_job_id == IngestionJob.id)
                .where(
                    Document.status.in_([DocumentStatus.UPLOADED, DocumentStatus.PROCESSING]),
                    IngestionJob.status.in_([JobStatus.QUEUED, JobStatus.RUNNING]),
                    IngestionJob.created_at < cutoff,
                    (IngestionJob.started_at.is_(None)) | (IngestionJob.started_at < cutoff),
                )
            ).all()
        for job in jobs:
            logger.info("ingestion_requeued", job_id=str(job.id))
            enqueue_ingestion(organisation_id, job.id)


@celery_app.task(name="verity.delete_expired_sessions")
def delete_expired_sessions() -> None:
    with tenant_session() as session:
        session.execute(delete(UserSession).where(UserSession.expires_at < datetime.now(UTC)))
        session.commit()


@celery_app.task(name="verity.delete_expired_guests")
def delete_expired_guests() -> None:
    """Does nothing unless this installation is a public demo."""
    demo.delete_expired(get_storage(), get_settings().demo)
