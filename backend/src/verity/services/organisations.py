"""Administration of one organisation: its name, members and invitations."""

from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import delete, update
from sqlalchemy.orm import Session

from verity.auth.context import AccessContext
from verity.auth.tokens import hash_token, new_token
from verity.config import Settings
from verity.db.models import Invitation, Membership, Organisation, Role, UserSession
from verity.errors import ConflictError, NotFoundError
from verity.repositories import identity
from verity.services.accounts import normalise_email


def rename(db: Session, ctx: AccessContext, name: str) -> Organisation:
    ctx.require_admin()
    organisation = db.get_one(Organisation, ctx.organisation_id)
    organisation.name = name.strip()
    db.commit()
    return organisation


def list_members(db: Session, ctx: AccessContext) -> list[Membership]:
    ctx.require_admin()
    return identity.members(db, ctx.organisation_id)


def change_role(db: Session, ctx: AccessContext, user_id: UUID, role: Role) -> Membership:
    ctx.require_admin()
    membership = _member(db, ctx, user_id)
    if membership.role is Role.ADMIN and role is not Role.ADMIN:
        _require_another_admin(db, ctx, user_id)
    membership.role = role
    db.commit()
    return membership


def remove_member(db: Session, ctx: AccessContext, user_id: UUID) -> None:
    ctx.require_admin()
    membership = _member(db, ctx, user_id)
    if membership.role is Role.ADMIN:
        _require_another_admin(db, ctx, user_id)
    db.execute(
        update(UserSession)
        .where(UserSession.user_id == user_id, UserSession.organisation_id == ctx.organisation_id)
        .values(organisation_id=None)
    )
    db.delete(membership)  # the database removes their collection grants with it
    db.commit()


def _member(db: Session, ctx: AccessContext, user_id: UUID) -> Membership:
    membership = identity.membership(db, ctx.organisation_id, user_id)
    if membership is None:
        raise NotFoundError("Member not found.")
    return membership


def _require_another_admin(db: Session, ctx: AccessContext, user_id: UUID) -> None:
    if all(admin.user_id == user_id for admin in identity.lock_admins(db, ctx.organisation_id)):
        raise ConflictError(
            "An organisation needs at least one admin. Make someone else an admin first.",
            code="last_admin",
        )


def list_invitations(db: Session, ctx: AccessContext) -> list[Invitation]:
    ctx.require_admin()
    return identity.pending_invitations(db, ctx.organisation_id)


def invite(
    db: Session, ctx: AccessContext, settings: Settings, *, email: str, role: Role
) -> tuple[Invitation, str]:
    """Create an invitation and return it with its one-time token.

    The application sends no email. The admin copies the link, which is shown only once because
    only its hash is kept.
    """
    ctx.require_admin()
    email = normalise_email(email)
    user = identity.user_by_email(db, email)
    if user and identity.membership(db, ctx.organisation_id, user.id):
        raise ConflictError("This person is already a member.", code="already_member")
    # A new invitation replaces an earlier one, so an old link stops working.
    db.execute(
        delete(Invitation).where(
            Invitation.organisation_id == ctx.organisation_id,
            Invitation.email == email,
            Invitation.accepted_at.is_(None),
        )
    )
    token = new_token()
    invitation = Invitation(
        organisation_id=ctx.organisation_id,
        email=email,
        role=role,
        token_hash=hash_token(token),
        invited_by_id=ctx.user_id,
        expires_at=datetime.now(UTC) + timedelta(hours=settings.invitation_ttl_hours),
    )
    db.add(invitation)
    db.commit()
    return invitation, token


def revoke_invitation(db: Session, ctx: AccessContext, invitation_id: UUID) -> None:
    ctx.require_admin()
    invitation = db.get(Invitation, invitation_id)
    if invitation is None or invitation.organisation_id != ctx.organisation_id:
        raise NotFoundError("Invitation not found.")
    db.delete(invitation)
    db.commit()
