"""Users, organisations, memberships, sessions and invitations."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session, joinedload

from verity.db.models import Invitation, Membership, Role, User, UserSession


def user_by_email(db: Session, email: str) -> User | None:
    return db.scalar(select(User).where(User.email == email))


def session_by_token_hash(db: Session, token_hash: str) -> tuple[UserSession, User] | None:
    row = db.execute(
        select(UserSession, User)
        .join(User, User.id == UserSession.user_id)
        .where(UserSession.token_hash == token_hash, UserSession.expires_at > func.now())
    ).one_or_none()
    return (row[0], row[1]) if row else None


def delete_other_sessions(db: Session, user_id: UUID, keep: UUID) -> None:
    db.execute(delete(UserSession).where(UserSession.user_id == user_id, UserSession.id != keep))


def membership(db: Session, organisation_id: UUID, user_id: UUID) -> Membership | None:
    return db.scalar(
        select(Membership)
        .where(Membership.organisation_id == organisation_id, Membership.user_id == user_id)
        .options(joinedload(Membership.organisation))
    )


def memberships_of_user(db: Session, user_id: UUID) -> list[Membership]:
    return list(
        db.scalars(
            select(Membership)
            .where(Membership.user_id == user_id)
            .options(joinedload(Membership.organisation))
            .order_by(Membership.created_at)
        )
    )


def members(db: Session, organisation_id: UUID) -> list[Membership]:
    return list(
        db.scalars(
            select(Membership)
            .join(User)
            .where(Membership.organisation_id == organisation_id)
            .options(joinedload(Membership.user))
            .order_by(func.lower(User.name))
        )
    )


def lock_admins(db: Session, organisation_id: UUID) -> list[Membership]:
    """Lock every admin row, so two admins cannot demote each other at the same moment."""
    return list(
        db.scalars(
            select(Membership)
            .where(Membership.organisation_id == organisation_id, Membership.role == Role.ADMIN)
            .order_by(Membership.id)
            .with_for_update()
        )
    )


def pending_invitations(db: Session, organisation_id: UUID) -> list[Invitation]:
    return list(
        db.scalars(
            select(Invitation)
            .where(
                Invitation.organisation_id == organisation_id,
                Invitation.accepted_at.is_(None),
                Invitation.expires_at > func.now(),
            )
            .order_by(Invitation.created_at.desc())
        )
    )


def open_invitation(db: Session, token_hash: str, now: datetime) -> Invitation | None:
    return db.scalar(
        select(Invitation)
        .where(
            Invitation.token_hash == token_hash,
            Invitation.accepted_at.is_(None),
            Invitation.expires_at > now,
        )
        .options(joinedload(Invitation.organisation))
        .with_for_update(of=Invitation)
    )
