from collections.abc import Iterator
from typing import Annotated, BinaryIO
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Form, Query, UploadFile
from fastapi.responses import StreamingResponse

from verity.api import schemas
from verity.api.deps import Access, Config, Db, RedisClient, Storage
from verity.db.models import DocumentStatus
from verity.errors import NotFoundError
from verity.ingestion.validation import CONTENT_TYPES
from verity.repositories import collections
from verity.repositories import documents as repository
from verity.repositories.documents import DocumentFilter, DocumentSort
from verity.services import demo, documents
from verity.services.rate_limit import check_rate_limit

router = APIRouter(prefix="/documents", tags=["documents"])


@router.get("")
def list_documents(
    ctx: Access,
    db: Db,
    q: Annotated[str | None, Query(max_length=200)] = None,
    status: DocumentStatus | None = None,
    collection_id: UUID | None = None,
    file_type: Annotated[str | None, Query(max_length=10)] = None,
    sort: DocumentSort = "newest",
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> schemas.DocumentPage:
    found, total = repository.search(
        db, ctx, DocumentFilter(q, status, collection_id, file_type, sort, limit, offset)
    )
    return schemas.DocumentPage(items=[schemas.DocumentOut.of(d) for d in found], total=total)


@router.post("", status_code=202)
def upload_document(
    file: UploadFile,
    collection_id: Annotated[UUID, Form()],
    ctx: Access,
    db: Db,
    settings: Config,
    storage: Storage,
    redis: RedisClient,
) -> schemas.DocumentOut:
    """Store a file and queue it for indexing. Follow `status` to see when it is ready."""
    check_rate_limit(redis, "upload", str(ctx.user_id), settings.rate_limit_uploads_per_minute, 60)
    if settings.demo.enabled:
        demo.check_upload(redis, settings.demo, ctx.user_id)
    document = documents.upload(
        db,
        ctx,
        storage,
        settings,
        collection_id=collection_id,
        raw_filename=file.filename,
        file=file.file,
    )
    return schemas.DocumentOut.of(document)


@router.get("/{document_id}")
def get_document(document_id: UUID, ctx: Access, db: Db) -> schemas.DocumentDetail:
    document = documents.get(db, ctx, document_id)
    return schemas.DocumentDetail(
        **schemas.DocumentOut.of(document).model_dump(),
        can_edit=collections.is_writable(db, ctx, document.collection_id),
    )


@router.get("/{document_id}/content")
def get_content(document_id: UUID, ctx: Access, db: Db) -> schemas.DocumentContent:
    """Extracted text, and where each indexed passage sits in it."""
    document = documents.get(db, ctx, document_id)
    return schemas.DocumentContent(
        sections=[
            schemas.SectionOut.model_validate(section)
            for section in repository.sections(db, document.id)
        ],
        chunks=[
            schemas.ChunkOut.model_validate(chunk) for chunk in repository.chunks(db, document.id)
        ],
    )


@router.get("/{document_id}/file")
def download(
    document_id: UUID, ctx: Access, db: Db, storage: Storage, inline: bool = False
) -> StreamingResponse:
    document = documents.get(db, ctx, document_id)
    try:
        stream = storage.open(document.storage_key)
    except FileNotFoundError as error:
        raise NotFoundError("The original file is missing.") from error
    # A browser may only render formats that cannot run scripts in this origin.
    disposition = "inline" if inline and document.file_type != "docx" else "attachment"
    content_type = CONTENT_TYPES[document.file_type]
    if document.file_type == "md":
        content_type = CONTENT_TYPES["txt"]
    return StreamingResponse(
        _blocks(stream),
        media_type=content_type,
        headers={
            "Content-Disposition": f"{disposition}; filename*=UTF-8''{quote(document.filename)}",
            "Content-Length": str(document.size_bytes),
        },
    )


def _blocks(stream: BinaryIO) -> Iterator[bytes]:
    with stream:
        while block := stream.read(256 * 1024):
            yield block


@router.patch("/{document_id}")
def update_document(
    document_id: UUID, body: schemas.DocumentPatch, ctx: Access, db: Db
) -> schemas.DocumentOut:
    return schemas.DocumentOut.of(
        documents.update(db, ctx, document_id, title=body.title, collection_id=body.collection_id)
    )


@router.post("/{document_id}/reindex", status_code=202)
def reindex_document(
    document_id: UUID, ctx: Access, db: Db, settings: Config, redis: RedisClient
) -> schemas.DocumentOut:
    if settings.demo.enabled:
        demo.check_upload(redis, settings.demo, ctx.user_id)
    return schemas.DocumentOut.of(documents.reindex(db, ctx, document_id))


@router.delete("/{document_id}", status_code=204)
def delete_document(document_id: UUID, ctx: Access, db: Db, storage: Storage) -> None:
    documents.remove(db, ctx, storage, document_id)
