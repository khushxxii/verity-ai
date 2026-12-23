from uuid import UUID

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from verity.auth.context import AccessContext
from verity.db.models import (
    AccessLevel,
    Collection,
    CollectionGrant,
    CollectionVisibility,
    Role,
)
from verity.errors import ConflictError, NotFoundError, ValidationFailedError
from verity.repositories import collections, identity


def create(
    db: Session,
    ctx: AccessContext,
    *,
    name: str,
    description: str,
    visibility: CollectionVisibility,
) -> Collection:
    ctx.require_admin()
    collection = Collection(
        organisation_id=ctx.organisation_id,
        name=name.strip(),
        description=description.strip(),
        visibility=visibility,
    )
    db.add(collection)
    _commit_unique_name(db)
    return collection


def update(
    db: Session,
    ctx: AccessContext,
    collection_id: UUID,
    *,
    name: str | None,
    description: str | None,
    visibility: CollectionVisibility | None,
) -> Collection:
    ctx.require_admin()
    collection = _get(db, ctx, collection_id)
    if name is not None:
        collection.name = name.strip()
    if description is not None:
        collection.description = description.strip()
    if visibility is not None:
        collection.visibility = visibility
    _commit_unique_name(db)
    return collection


def remove(db: Session, ctx: AccessContext, collection_id: UUID) -> None:
    ctx.require_admin()
    db.delete(_get(db, ctx, collection_id))
    try:
        db.commit()
    except IntegrityError as error:
        db.rollback()
        raise ConflictError(
            "Move or delete the documents in this collection first.", code="collection_not_empty"
        ) from error


def list_grants(db: Session, ctx: AccessContext, collection_id: UUID) -> list[CollectionGrant]:
    ctx.require_admin()
    _get(db, ctx, collection_id)
    return collections.grants(db, ctx, collection_id)


def set_grant(
    db: Session, ctx: AccessContext, collection_id: UUID, user_id: UUID, access: AccessLevel
) -> CollectionGrant:
    ctx.require_admin()
    _get(db, ctx, collection_id)
    member = identity.membership(db, ctx.organisation_id, user_id)
    if member is None:
        raise NotFoundError("Member not found.")
    if access is AccessLevel.WRITE and member.role is Role.VIEWER:
        raise ValidationFailedError("A viewer can only be given read access.")
    grant = db.get(CollectionGrant, (collection_id, user_id))
    if grant is None:
        grant = CollectionGrant(
            collection_id=collection_id, user_id=user_id, organisation_id=ctx.organisation_id
        )
        db.add(grant)
    grant.access = access
    db.commit()
    return grant


def remove_grant(db: Session, ctx: AccessContext, collection_id: UUID, user_id: UUID) -> None:
    ctx.require_admin()
    _get(db, ctx, collection_id)
    grant = db.get(CollectionGrant, (collection_id, user_id))
    if grant is not None:
        db.delete(grant)
        db.commit()


def _get(db: Session, ctx: AccessContext, collection_id: UUID) -> Collection:
    collection = collections.get_readable(db, ctx, collection_id)
    if collection is None:
        raise NotFoundError("Collection not found.")
    return collection


def _commit_unique_name(db: Session) -> None:
    try:
        db.commit()
    except IntegrityError as error:
        db.rollback()
        raise ConflictError(
            "A collection with this name already exists.", code="name_taken"
        ) from error
