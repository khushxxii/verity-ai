from collections.abc import Iterator
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Request
from redis import Redis
from sqlalchemy.orm import Session

from verity.auth.context import AccessContext
from verity.config import Settings, get_settings
from verity.db.models import User, UserSession
from verity.db.session import bind_tenant, get_session_factory
from verity.errors import AuthenticationError, PermissionDeniedError
from verity.redis_client import get_redis
from verity.repositories import identity
from verity.services import accounts
from verity.storage import FileStorage, get_storage


def get_db() -> Iterator[Session]:
    with get_session_factory()() as session:
        yield session


Db = Annotated[Session, Depends(get_db)]
Config = Annotated[Settings, Depends(get_settings)]
Storage = Annotated[FileStorage, Depends(get_storage)]
RedisClient = Annotated[Redis, Depends(get_redis)]


@dataclass(frozen=True, slots=True)
class CurrentLogin:
    session: UserSession
    user: User


def get_login(request: Request, db: Db, settings: Config) -> CurrentLogin:
    token = request.cookies.get(settings.session_cookie_name)
    if not token:
        raise AuthenticationError("Sign in to continue.")
    return CurrentLogin(*accounts.authenticate(db, settings, token))


Login = Annotated[CurrentLogin, Depends(get_login)]


def get_access(login: Login, db: Db) -> AccessContext:
    """The caller's role, read from the database each time so that changes apply at once.

    The organisation comes from the session, not from the request. A client has no parameter to
    tamper with. This also binds the database session to that organisation.
    """
    organisation_id = login.session.organisation_id
    membership = (
        identity.membership(db, organisation_id, login.user.id) if organisation_id else None
    )
    if membership is None:
        raise PermissionDeniedError("Create or join an organisation first.", code="no_organisation")
    bind_tenant(db, membership.organisation_id)
    return AccessContext(login.user.id, membership.organisation_id, membership.role)


Access = Annotated[AccessContext, Depends(get_access)]


def client_address(request: Request) -> str:
    """The caller's address. X-Forwarded-For counts only as far as our own proxies wrote it."""
    settings = get_settings()
    if settings.proxy_secret:
        # The middleware has checked that the web application sent this request.
        return request.headers.get("x-client-address", "unknown")
    hops = settings.trusted_proxy_hops
    forwarded = request.headers.get("x-forwarded-for", "").split(",")
    if hops and len(forwarded) >= hops and forwarded[-hops].strip():
        return forwarded[-hops].strip()
    return request.client.host if request.client else "unknown"
