from uuid import UUID

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session, selectinload

from verity.auth.context import AccessContext, readable_collections
from verity.db.models import Chunk, Conversation, Document, Message


def owned(ctx: AccessContext) -> Select[Conversation]:
    """Conversations are private to the person who had them. Admins get no exception."""
    return select(Conversation).where(
        Conversation.organisation_id == ctx.organisation_id, Conversation.user_id == ctx.user_id
    )


def get(
    db: Session, ctx: AccessContext, conversation_id: UUID, *, lock: bool = False
) -> Conversation | None:
    query = owned(ctx).where(Conversation.id == conversation_id)
    return db.scalar(query.with_for_update() if lock else query)


def search(
    db: Session, ctx: AccessContext, text: str | None, limit: int, offset: int
) -> tuple[list[Conversation], int]:
    query = owned(ctx)
    if text:
        in_messages = (
            select(Message.id)
            .where(
                Message.conversation_id == Conversation.id,
                Message.content.icontains(text, autoescape=True),
            )
            .exists()
        )
        query = query.where(Conversation.title.icontains(text, autoescape=True) | in_messages)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    page = db.scalars(
        query.order_by(Conversation.updated_at.desc(), Conversation.id).limit(limit).offset(offset)
    )
    return list(page), total


def messages(db: Session, conversation_id: UUID) -> list[Message]:
    return list(
        db.scalars(
            select(Message)
            .where(Message.conversation_id == conversation_id)
            .order_by(Message.position)
            .options(selectinload(Message.sources))
        )
    )


def next_position(db: Session, conversation_id: UUID) -> int:
    highest = db.scalar(
        select(func.max(Message.position)).where(Message.conversation_id == conversation_id)
    )
    return 0 if highest is None else highest + 1


def readable_documents(
    db: Session, ctx: AccessContext, document_ids: set[UUID]
) -> dict[UUID, Document]:
    if not document_ids:
        return {}
    rows = db.scalars(
        select(Document).where(
            Document.id.in_(document_ids),
            Document.organisation_id == ctx.organisation_id,
            Document.collection_id.in_(readable_collections(ctx)),
        )
    )
    return {document.id: document for document in rows}


def readable_collection_ids(db: Session, ctx: AccessContext) -> set[UUID]:
    return set(db.scalars(readable_collections(ctx)))


def chunks_by_id(db: Session, chunk_ids: set[UUID]) -> dict[UUID, Chunk]:
    if not chunk_ids:
        return {}
    return {chunk.id: chunk for chunk in db.scalars(select(Chunk).where(Chunk.id.in_(chunk_ids)))}
