"""Engine, sessions and the tenant context used by row-level security."""

from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache
from typing import Any
from uuid import UUID

from sqlalchemy import Connection, Engine, create_engine, event, text
from sqlalchemy.orm import Session, SessionTransaction, sessionmaker

from verity.config import get_settings


@lru_cache
def get_engine() -> Engine:
    settings = get_settings()
    return create_engine(
        settings.database_url,
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_pool_size,
        pool_pre_ping=True,
    )


@lru_cache
def get_session_factory() -> sessionmaker[Session]:
    return sessionmaker(get_engine(), expire_on_commit=False)


@event.listens_for(Session, "after_begin")
def _apply_tenant(session: Session, _transaction: SessionTransaction, conn: Connection) -> None:
    """Set the tenant at the start of every transaction.

    `set_config(..., true)` lasts for the transaction only, so a pooled connection can never carry
    one request's tenant into the next.
    """
    organisation_id = session.info.get("organisation_id")
    if organisation_id is not None:
        _set_tenant(conn, organisation_id)


def _set_tenant(conn: Any, organisation_id: UUID) -> None:
    conn.execute(
        text("SELECT set_config('app.current_organisation', :id, true)"),
        {"id": str(organisation_id)},
    )


def bind_tenant(session: Session, organisation_id: UUID) -> None:
    """Limit the session to one organisation. Without this, tenant tables look empty."""
    session.info["organisation_id"] = organisation_id
    if session.in_transaction():
        _set_tenant(session, organisation_id)


@contextmanager
def tenant_session(organisation_id: UUID | None = None) -> Iterator[Session]:
    with get_session_factory()() as session:
        if organisation_id is not None:
            bind_tenant(session, organisation_id)
        yield session
