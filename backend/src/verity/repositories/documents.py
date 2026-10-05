from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from sqlalchemy import ColumnElement, Select, func, or_, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session, joinedload

from verity.auth.context import AccessContext, readable_collections
from verity.db.models import Chunk, Document, DocumentSection, DocumentStatus

DocumentSort = Literal["newest", "oldest", "title", "size"]


@dataclass(frozen=True, slots=True)
class DocumentFilter:
    search: str | None = None
    status: DocumentStatus | None = None
    collection_id: UUID | None = None
    file_type: str | None = None
    sort: DocumentSort = "newest"
    limit: int = 25
    offset: int = 0


_ORDER: dict[DocumentSort, ColumnElement] = {
    "newest": Document.created_at.desc(),
    "oldest": Document.created_at.asc(),
    "title": func.lower(Document.title).asc(),
    "size": Document.size_bytes.desc(),
}


def readable(ctx: AccessContext) -> Select[Document]:
    """The only starting point for reading documents."""
    return select(Document).where(
        Document.organisation_id == ctx.organisation_id,
        Document.collection_id.in_(readable_collections(ctx)),
    )


def get(db: Session, ctx: AccessContext, document_id: UUID) -> Document | None:
    return db.scalar(
        readable(ctx)
        .where(Document.id == document_id)
        .options(joinedload(Document.collection), joinedload(Document.uploaded_by))
    )


def search(db: Session, ctx: AccessContext, filters: DocumentFilter) -> tuple[list[Document], int]:
    query = readable(ctx)
    if filters.search:
        # autoescape stops % and _ in the search box from acting as wildcards.
        query = query.where(
            or_(
                Document.title.icontains(filters.search, autoescape=True),
                Document.filename.icontains(filters.search, autoescape=True),
            )
        )
    if filters.status:
        query = query.where(Document.status == filters.status)
    if filters.collection_id:
        query = query.where(Document.collection_id == filters.collection_id)
    if filters.file_type:
        query = query.where(Document.file_type == filters.file_type)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    page = db.scalars(
        query.options(joinedload(Document.collection), joinedload(Document.uploaded_by))
        .order_by(_ORDER[filters.sort], Document.id)
        .limit(filters.limit)
        .offset(filters.offset)
    )
    return list(page), total


def counts_by_status(db: Session, ctx: AccessContext) -> dict[DocumentStatus, int]:
    rows = db.execute(
        readable(ctx).with_only_columns(Document.status, func.count()).group_by(Document.status)
    )
    found = {row[0]: row[1] for row in rows}
    return {status: found.get(status, 0) for status in DocumentStatus}


def duplicate_of(db: Session, collection_id: UUID, content_sha256: str) -> Document | None:
    return db.scalar(
        select(Document).where(
            Document.collection_id == collection_id, Document.content_sha256 == content_sha256
        )
    )


def sections(db: Session, document_id: UUID) -> list[DocumentSection]:
    return list(
        db.scalars(
            select(DocumentSection)
            .where(DocumentSection.document_id == document_id)
            .order_by(DocumentSection.position)
        )
    )


def chunks(db: Session, document_id: UUID) -> list[Chunk]:
    return list(
        db.scalars(select(Chunk).where(Chunk.document_id == document_id).order_by(Chunk.position))
    )


def sample_headings(db: Session, ctx: AccessContext, limit: int) -> list[tuple[str, str]]:
    """Title and heading pairs from recently indexed documents, for suggested questions."""
    recent = (
        readable(ctx)
        .with_only_columns(Document.id, Document.title, Document.indexed_at)
        .where(Document.status == DocumentStatus.INDEXED)
        .order_by(Document.indexed_at.desc())
        .limit(limit)
        .subquery()
    )
    rows = db.execute(
        select(recent.c.title, DocumentSection.heading)
        .join(DocumentSection, DocumentSection.document_id == recent.c.id)
        .where(DocumentSection.heading.is_not(None))
        .ext(distinct_on(recent.c.indexed_at, recent.c.id))
        .order_by(
            recent.c.indexed_at.desc(),
            recent.c.id,
            # Deeper headings name a specific topic. The first one often repeats the title.
            func.length(DocumentSection.heading).desc(),
        )
        .limit(limit)
    )
    return [(title, heading) for title, heading in rows if heading]
