"""Registration, login, sessions and organisations."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from verity.auth.passwords import hash_password, needs_rehash, verify_password
from verity.auth.tokens import hash_token, new_token
from verity.config import Settings
from verity.db.models import (
    Collection,
    Invitation,
    Membership,
    Organisation,
    Role,
    User,
    UserSession,
)
from verity.db.session import bind_tenant
from verity.errors import (
    AuthenticationError,
    ConflictError,
    NotFoundError,
    PermissionDeniedError,
    ValidationFailedError,
)
from verity.repositories import identity

_TOUCH_INTERVAL = timedelta(minutes=5)


@dataclass(frozen=True, slots=True)
class Login:
    user: User
    session: UserSession
    token: str


def normalise_email(email: str) -> str:
    return email.strip().lower()


def register(
    db: Session,
    settings: Settings,
    *,
    name: str,
    email: str,
    password: str,
    invitation_token: str | None = None,
) -> Login:
    email = normalise_email(email)
    invitation = _invitation(db, invitation_token) if invitation_token else None
    if invitation is None and not settings.registration_enabled:
        raise PermissionDeniedError("Registration is by invitation only.")
    if invitation and invitation.email != email:
        raise ValidationFailedError("This invitation was sent to a different email address.")
    user = User(email=email, name=name.strip(), password_hash=hash_password(password))
    db.add(user)
    try:
        db.flush()
    except IntegrityError as error:
        db.rollback()
        raise ConflictError(
            "An account with this email already exists. Sign in instead.", code="email_taken"
        ) from error
    organisation_id = _join(db, invitation, user) if invitation else None
    return _start_session(db, settings, user, organisation_id)


def login(db: Session, settings: Settings, *, email: str, password: str) -> Login:
    user = identity.user_by_email(db, normalise_email(email))
    if not verify_password(password, user.password_hash if user else None) or user is None:
        raise AuthenticationError("The email or password is incorrect.", code="bad_credentials")
    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(password)
    memberships = identity.memberships_of_user(db, user.id)
    return _start_session(
        db, settings, user, memberships[0].organisation_id if memberships else None
    )


def _start_session(
    db: Session, settings: Settings, user: User, organisation_id: UUID | None
) -> Login:
    token = new_token()
    session = UserSession(
        token_hash=hash_token(token),
        user_id=user.id,
        organisation_id=organisation_id,
        expires_at=datetime.now(UTC) + timedelta(hours=settings.session_ttl_hours),
    )
    db.add(session)
    db.commit()
    return Login(user, session, token)


def authenticate(db: Session, settings: Settings, token: str) -> tuple[UserSession, User]:
    found = identity.session_by_token_hash(db, hash_token(token))
    now = datetime.now(UTC)
    if found is None:
        raise AuthenticationError("Your session has ended. Sign in again.")
    session, user = found
    # Activity extends a session up to a fixed maximum age. Writing at most every few minutes
    # avoids a database write on each request.
    if now - session.last_seen_at > _TOUCH_INTERVAL:
        session.last_seen_at = now
        session.expires_at = min(
            now + timedelta(hours=settings.session_ttl_hours),
            session.created_at + timedelta(hours=settings.session_absolute_ttl_hours),
        )
        db.commit()
    return session, user


def logout(db: Session, session: UserSession) -> None:
    db.delete(session)
    db.commit()


def change_password(
    db: Session, session: UserSession, user: User, *, current: str, new: str
) -> None:
    if not verify_password(current, user.password_hash):
        raise ValidationFailedError("The current password is incorrect.", code="bad_password")
    user.password_hash = hash_password(new)
    identity.delete_other_sessions(db, user.id, keep=session.id)
    db.commit()


def create_organisation(
    db: Session, session: UserSession, user: User, *, name: str
) -> Organisation:
    organisation = Organisation(name=name.strip())
    db.add(organisation)
    db.flush()
    db.add(Membership(organisation_id=organisation.id, user_id=user.id, role=Role.ADMIN))
    bind_tenant(db, organisation.id)
    db.add(
        Collection(
            organisation_id=organisation.id,
            name="General",
            description="Documents everyone in the organisation can read.",
        )
    )
    session.organisation_id = organisation.id
    db.commit()
    return organisation


def switch_organisation(
    db: Session, session: UserSession, user: User, organisation_id: UUID
) -> None:
    if identity.membership(db, organisation_id, user.id) is None:
        raise NotFoundError("Organisation not found.")
    session.organisation_id = organisation_id
    db.commit()


def preview_invitation(db: Session, token: str) -> tuple[Invitation, bool]:
    """The invitation, and whether its email already has an account."""
    invitation = _invitation(db, token)
    return invitation, identity.user_by_email(db, invitation.email) is not None


def accept_invitation(db: Session, session: UserSession, user: User, token: str) -> None:
    invitation = _invitation(db, token)
    if invitation.email != user.email:
        raise PermissionDeniedError(
            f"This invitation is for {invitation.email}. Sign in with that account to accept it."
        )
    session.organisation_id = _join(db, invitation, user)
    db.commit()


def _invitation(db: Session, token: str) -> Invitation:
    invitation = identity.open_invitation(db, hash_token(token), datetime.now(UTC))
    if invitation is None:
        raise NotFoundError("This invitation has expired or was already used.")
    return invitation


def _join(db: Session, invitation: Invitation, user: User) -> UUID:
    if identity.membership(db, invitation.organisation_id, user.id) is None:
        db.add(
            Membership(
                organisation_id=invitation.organisation_id, user_id=user.id, role=invitation.role
            )
        )
    invitation.accepted_at = datetime.now(UTC)
    db.flush()
    return invitation.organisation_id
