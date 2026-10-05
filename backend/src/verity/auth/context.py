"""The authenticated caller, and the SQL that decides what they can reach.

Every query that reads or changes a document goes through `readable_collections` or
`writable_collections`. Keeping the rules in this one place is what makes them auditable.
"""

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import ColumnElement, Select, and_, exists, false, or_, select

from verity.db.models import (
    AccessLevel,
    Collection,
    CollectionGrant,
    CollectionVisibility,
    Role,
)
from verity.errors import PermissionDeniedError


@dataclass(frozen=True, slots=True)
class AccessContext:
    user_id: UUID
    organisation_id: UUID
    role: Role

    @property
    def is_admin(self) -> bool:
        return self.role is Role.ADMIN

    @property
    def can_edit(self) -> bool:
        return self.role in (Role.ADMIN, Role.EDITOR)

    def require_admin(self) -> None:
        if not self.is_admin:
            raise PermissionDeniedError("Only an admin can do this.")

    def require_editor(self) -> None:
        if not self.can_edit:
            raise PermissionDeniedError("Your role is read-only. Ask an admin for editor access.")


def readable_collections(ctx: AccessContext) -> Select[UUID]:
    """Ids of the collections the caller can read."""
    query = select(Collection.id).where(Collection.organisation_id == ctx.organisation_id)
    if ctx.is_admin:
        return query
    return query.where(
        or_(
            Collection.visibility == CollectionVisibility.ORGANISATION,
            _has_grant(ctx, AccessLevel.READ, AccessLevel.WRITE),
        )
    )


def writable_collections(ctx: AccessContext) -> Select[UUID]:
    """Ids of the collections the caller can add documents to or change."""
    query = select(Collection.id).where(Collection.organisation_id == ctx.organisation_id)
    if ctx.is_admin:
        return query
    if ctx.role is not Role.EDITOR:
        return query.where(false())
    return query.where(
        or_(
            Collection.visibility == CollectionVisibility.ORGANISATION,
            _has_grant(ctx, AccessLevel.WRITE),
        )
    )


def _has_grant(ctx: AccessContext, *levels: AccessLevel) -> ColumnElement[bool]:
    return exists().where(
        and_(
            CollectionGrant.collection_id == Collection.id,
            CollectionGrant.organisation_id == ctx.organisation_id,
            CollectionGrant.user_id == ctx.user_id,
            CollectionGrant.access.in_(levels),
        )
    )
