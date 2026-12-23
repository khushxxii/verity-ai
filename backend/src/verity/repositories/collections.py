from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from verity.auth.context import AccessContext, readable_collections, writable_collections
from verity.db.models import Collection, CollectionGrant, Document, User


def list_readable(db: Session, ctx: AccessContext) -> list[tuple[Collection, int, bool]]:
    """Readable collections with their document count and whether the caller can write."""
    count = (
        select(func.count())
        .where(Document.collection_id == Collection.id)
        .correlate(Collection)
        .scalar_subquery()
    )
    rows = db.execute(
        select(Collection, count, Collection.id.in_(writable_collections(ctx)))
        .where(Collection.id.in_(readable_collections(ctx)))
        .order_by(func.lower(Collection.name))
    )
    return [(row[0], row[1], row[2]) for row in rows]


def get_readable(db: Session, ctx: AccessContext, collection_id: UUID) -> Collection | None:
    return db.scalar(
        select(Collection).where(
            Collection.id == collection_id, Collection.id.in_(readable_collections(ctx))
        )
    )


def is_writable(db: Session, ctx: AccessContext, collection_id: UUID) -> bool:
    return bool(
        db.scalar(
            select(func.count()).where(
                Collection.id == collection_id, Collection.id.in_(writable_collections(ctx))
            )
        )
    )


def grants(db: Session, ctx: AccessContext, collection_id: UUID) -> list[CollectionGrant]:
    return list(
        db.scalars(
            select(CollectionGrant)
            .join(User, User.id == CollectionGrant.user_id)
            .where(
                CollectionGrant.collection_id == collection_id,
                CollectionGrant.organisation_id == ctx.organisation_id,
            )
            .order_by(func.lower(User.name))
        )
    )
