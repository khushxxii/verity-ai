import hashlib
import re
from pathlib import PurePosixPath
from typing import BinaryIO
from uuid import UUID, uuid4

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from verity.auth.context import AccessContext
from verity.config import Settings
from verity.db.models import Document, DocumentStatus, IngestionJob
from verity.errors import (
    ConflictError,
    NotFoundError,
    PayloadTooLargeError,
    PermissionDeniedError,
)
from verity.ingestion.validation import clean_filename, detect_file_type
from verity.jobs.queue import enqueue_ingestion
from verity.logs import get_logger
from verity.repositories import collections, documents
from verity.storage import FileStorage

logger = get_logger(__name__)


def get(db: Session, ctx: AccessContext, document_id: UUID) -> Document:
    document = documents.get(db, ctx, document_id)
    if document is None:
        raise NotFoundError("Document not found.")
    return document


def title_from(filename: str) -> str:
    """Turns "travel-policy_v2.pdf" into "Travel policy v2". Dashes in dates and codes stay."""
    words = re.sub(r"_|(?<=[^\W\d])-(?=[^\W\d])", " ", PurePosixPath(filename).stem).strip()
    return words[:1].upper() + words[1:] or filename


def upload(
    db: Session,
    ctx: AccessContext,
    storage: FileStorage,
    settings: Settings,
    *,
    collection_id: UUID,
    raw_filename: str | None,
    file: BinaryIO,
) -> Document:
    ctx.require_editor()
    _require_writable(db, ctx, collection_id)
    filename = clean_filename(raw_filename)
    size, digest = _measure(file, settings.max_upload_bytes)
    file_type = detect_file_type(filename, file)
    if existing := documents.duplicate_of(db, collection_id, digest):
        raise _duplicate(existing)

    document_id, job_id = uuid4(), uuid4()
    document = Document(
        id=document_id,
        organisation_id=ctx.organisation_id,
        collection_id=collection_id,
        uploaded_by_id=ctx.user_id,
        title=title_from(filename),
        filename=filename,
        file_type=file_type,
        size_bytes=size,
        content_sha256=digest,
        # Nothing in the key comes from the user.
        storage_key=f"{ctx.organisation_id}/{document_id}.{file_type}",
        current_job_id=job_id,
    )
    storage.save(document.storage_key, file)
    try:
        db.add(document)
        db.flush()
        db.add(
            IngestionJob(id=job_id, organisation_id=ctx.organisation_id, document_id=document_id)
        )
        db.commit()
    except IntegrityError as error:
        # The same file was uploaded twice at once, and the unique constraint caught it.
        db.rollback()
        storage.delete(document.storage_key)
        existing = documents.duplicate_of(db, collection_id, digest)
        if existing:
            raise _duplicate(existing) from error
        raise
    except Exception:
        db.rollback()
        storage.delete(document.storage_key)
        raise
    enqueue_ingestion(ctx.organisation_id, job_id)
    logger.info("document_uploaded", document_id=str(document_id), file_type=file_type, bytes=size)
    return get(db, ctx, document_id)


def reindex(db: Session, ctx: AccessContext, document_id: UUID) -> Document:
    document = get(db, ctx, document_id)
    _require_document_writable(db, ctx, document)
    job = IngestionJob(id=uuid4(), organisation_id=ctx.organisation_id, document_id=document.id)
    db.add(job)
    document.current_job_id = job.id
    document.status = DocumentStatus.UPLOADED
    document.error_code = document.error_message = None
    db.commit()
    enqueue_ingestion(ctx.organisation_id, job.id)
    return document


def update(
    db: Session,
    ctx: AccessContext,
    document_id: UUID,
    *,
    title: str | None,
    collection_id: UUID | None,
) -> Document:
    document = get(db, ctx, document_id)
    _require_document_writable(db, ctx, document)
    if title is not None:
        document.title = title.strip()
    if collection_id is not None and collection_id != document.collection_id:
        _require_writable(db, ctx, collection_id)
        if existing := documents.duplicate_of(db, collection_id, document.content_sha256):
            raise _duplicate(existing)
        document.collection_id = collection_id
    db.commit()
    db.expire(document)
    return get(db, ctx, document_id)


def remove(db: Session, ctx: AccessContext, storage: FileStorage, document_id: UUID) -> None:
    document = get(db, ctx, document_id)
    _require_document_writable(db, ctx, document)
    key = document.storage_key
    db.delete(document)
    db.commit()
    # After the commit: a leftover file is harmless, a record without its file is not.
    try:
        storage.delete(key)
    except Exception:
        logger.exception("stored_file_not_deleted", storage_key=key)
    logger.info("document_deleted", document_id=str(document_id))


def _require_writable(db: Session, ctx: AccessContext, collection_id: UUID) -> None:
    if collections.get_readable(db, ctx, collection_id) is None:
        raise NotFoundError("Collection not found.")
    if not collections.is_writable(db, ctx, collection_id):
        raise PermissionDeniedError("You can read this collection but not change it.")


def _require_document_writable(db: Session, ctx: AccessContext, document: Document) -> None:
    ctx.require_editor()
    _require_writable(db, ctx, document.collection_id)


def _measure(file: BinaryIO, limit: int) -> tuple[int, str]:
    digest = hashlib.sha256()
    size = 0
    file.seek(0)
    while block := file.read(1024 * 1024):
        size += len(block)
        if size > limit:
            raise PayloadTooLargeError(
                f"The file is larger than the {limit // (1024 * 1024)} MB limit."
            )
        digest.update(block)
    file.seek(0)
    return size, digest.hexdigest()


def _duplicate(existing: Document) -> ConflictError:
    return ConflictError(
        f"This file is already in the collection as “{existing.title}”.",
        code="duplicate_document",
        details={"document_id": str(existing.id)},
    )
