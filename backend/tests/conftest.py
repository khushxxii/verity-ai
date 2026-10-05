"""Shared fixtures.

Tests run against a real PostgreSQL with pgvector and a real Redis, because tenant isolation,
full-text search and vector search are database behaviour. The application connects as the same
restricted role as in production, so row-level security is active in every test.
"""

import json
import os
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import UUID

_worker = os.environ.get("PYTEST_XDIST_WORKER", "gw0").removeprefix("gw")
_HOST = os.environ.get("TEST_DATABASE_HOST", "localhost:5432")
_OWNER = os.environ.get("TEST_DATABASE_OWNER", "verity:verity")
_APP = os.environ.get("TEST_DATABASE_APP", "verity_app:verity_app")
_DATABASE = f"verity_test_{_worker}"
_REDIS = os.environ.get("TEST_REDIS_URL", "redis://localhost:6379")

# Set before the application is imported. A developer's .env must not affect the tests.
os.environ.update(
    ENVIRONMENT="test",
    DATABASE_URL=f"postgresql+psycopg://{_APP}@{_HOST}/{_DATABASE}",
    MIGRATION_DATABASE_URL=f"postgresql+psycopg://{_OWNER}@{_HOST}/{_DATABASE}",
    REDIS_URL=f"{_REDIS}/{int(_worker) + 1}",
    PUBLIC_ORIGIN="http://localhost:3000",
    LLM_PROVIDER="openai",
    OPENAI_API_KEY=os.environ.get("OPENAI_API_KEY") or "test-key",
    LOG_LEVEL="WARNING",
    LOG_JSON="true",
    RATE_LIMIT_REGISTER_PER_HOUR="1000",
    RATE_LIMIT_REQUESTS_PER_MINUTE="100000",
    RATE_LIMIT_QUESTIONS_PER_MINUTE="1000",
    RATE_LIMIT_UPLOADS_PER_MINUTE="1000",
    MAX_UPLOAD_BYTES=str(2 * 1024 * 1024),
    RAG__RERANKER="none",
    RAG__SIMILARITY_THRESHOLD="0.2",
)

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from fakes import ScriptedGenerator, WordEmbedder
from verity.config import get_settings
from verity.db.base import Base
from verity.db.session import bind_tenant, get_session_factory
from verity.jobs import tasks
from verity.main import app
from verity.redis_client import get_redis
from verity.storage import LocalStorage, get_storage

PASSWORD = "correct horse battery"


@pytest.fixture(scope="session")
def _database() -> Iterator[None]:
    admin = create_engine(
        f"postgresql+psycopg://{_OWNER}@{_HOST}/postgres", isolation_level="AUTOCOMMIT"
    )
    with admin.connect() as connection:
        connection.execute(text(f"DROP DATABASE IF EXISTS {_DATABASE} WITH (FORCE)"))
        connection.execute(text(f"CREATE DATABASE {_DATABASE}"))
    command.upgrade(Config(str(Path(__file__).parents[1] / "alembic.ini")), "head")
    yield
    admin.dispose()


@pytest.fixture(scope="session")
def owner_engine(_database: None) -> Iterator[Any]:
    engine = create_engine(os.environ["MIGRATION_DATABASE_URL"])
    yield engine
    engine.dispose()


@pytest.fixture
def embedder() -> WordEmbedder:
    return WordEmbedder()


@pytest.fixture
def llm() -> ScriptedGenerator:
    return ScriptedGenerator()


@dataclass
class Queue:
    """Collects queued jobs. `run` executes them with the real task code."""

    jobs: list[tuple[UUID, UUID]]

    def run(self) -> None:
        while self.jobs:
            organisation_id, job_id = self.jobs.pop(0)
            tasks.ingest_document.apply(args=[str(organisation_id), str(job_id)])


@pytest.fixture
def queue(monkeypatch: pytest.MonkeyPatch) -> Queue:
    queue = Queue([])

    def enqueue(organisation_id: UUID, job_id: UUID) -> bool:
        queue.jobs.append((organisation_id, job_id))
        return True

    monkeypatch.setattr("verity.services.documents.enqueue_ingestion", enqueue)
    monkeypatch.setattr("verity.jobs.tasks.enqueue_ingestion", enqueue)
    return queue


@pytest.fixture
def storage(tmp_path: Path) -> LocalStorage:
    return LocalStorage(tmp_path)


@pytest.fixture
def _environment(
    owner_engine: Any,
    monkeypatch: pytest.MonkeyPatch,
    embedder: WordEmbedder,
    llm: ScriptedGenerator,
    queue: Queue,
    storage: LocalStorage,
) -> Iterator[None]:
    with owner_engine.begin() as connection:
        tables = ", ".join(table.name for table in Base.metadata.sorted_tables)
        connection.execute(text(f"TRUNCATE {tables} CASCADE"))
    get_redis().flushdb()
    monkeypatch.setattr("verity.rag.factory.get_embedder", lambda: embedder)
    monkeypatch.setattr("verity.jobs.tasks.get_embedder", lambda: embedder)
    monkeypatch.setattr("verity.rag.factory.get_generator", lambda: llm)
    monkeypatch.setattr("verity.api.routes.assistant.get_generator", lambda: llm)
    monkeypatch.setattr("verity.jobs.tasks.get_storage", lambda: storage)
    app.dependency_overrides[get_storage] = lambda: storage
    yield
    app.dependency_overrides.clear()


class ApiClient(TestClient):
    """One browser: its own cookies, and helpers for common steps."""

    user_id: str
    organisation_id: str

    def register(self, name: str, email: str, invitation_token: str | None = None) -> "ApiClient":
        body = {"name": name, "email": email, "password": PASSWORD}
        if invitation_token:
            body["invitation_token"] = invitation_token
        response = self.post("/auth/register", json=body)
        assert response.status_code == 201, response.text
        self.user_id = response.json()["id"]
        return self

    def create_organisation(self, name: str) -> "ApiClient":
        response = self.post("/organisations", json={"name": name})
        assert response.status_code == 201, response.text
        self.organisation_id = response.json()["id"]
        return self

    def collection(self, name: str = "General") -> str:
        return next(c["id"] for c in self.get("/collections").json() if c["name"] == name)

    def upload(self, name: str, content: bytes, collection_id: str | None = None) -> Any:
        return self.post(
            "/documents",
            files={"file": (name, content)},
            data={"collection_id": collection_id or self.collection()},
        )

    def ask(self, question: str, conversation_id: str | None = None, **extra: Any) -> list[dict]:
        body = {"question": question, "conversation_id": conversation_id, **extra}
        response = self.post("/ask", json=body)
        assert response.status_code == 200, response.text
        return [
            json.loads(line.removeprefix("data: "))
            for line in response.text.splitlines()
            if line.startswith("data: ")
        ]


@pytest.fixture
def new_client(_environment: None) -> Callable[[], ApiClient]:
    return lambda: ApiClient(
        app, base_url="http://localhost:3000/api/v1", raise_server_exceptions=False
    )


@pytest.fixture
def admin(new_client: Callable[[], ApiClient]) -> ApiClient:
    """Ada, the admin of Acme."""
    return new_client().register("Ada", "ada@acme.example").create_organisation("Acme")


@pytest.fixture
def outsider(new_client: Callable[[], ApiClient]) -> ApiClient:
    """Omar, the admin of a different organisation."""
    return new_client().register("Omar", "omar@globex.example").create_organisation("Globex")


@pytest.fixture
def join(admin: ApiClient, new_client: Callable[[], ApiClient]) -> Callable[[str, str], ApiClient]:
    """Invite and register a member of Acme."""

    def add(name: str, role: str) -> ApiClient:
        email = f"{name.lower()}@acme.example"
        invitation = admin.post("/invitations", json={"email": email, "role": role}).json()
        token = invitation["link"].rsplit("/", 1)[1]
        return new_client().register(name, email, token)

    return add


@pytest.fixture
def tenant_db(_environment: None) -> Iterator[Callable[[str | UUID | None], Session]]:
    """Database sessions as the application role, optionally bound to an organisation."""
    opened: list[Session] = []

    def open_session(organisation_id: str | UUID | None) -> Session:
        session = get_session_factory()()
        if organisation_id is not None:
            bind_tenant(session, UUID(str(organisation_id)))
        opened.append(session)
        return session

    yield open_session
    for session in opened:
        session.close()


@pytest.fixture
def settings() -> Any:
    return get_settings()
