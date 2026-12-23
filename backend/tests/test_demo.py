"""The public demo: guests, their limits and the deletion of their workspaces."""

import time
from datetime import timedelta
from pathlib import Path
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr, ValidationError
from redis import RedisError
from sqlalchemy import func, select, text

from verity.config import DemoSettings, Settings
from verity.db.base import Base
from verity.db.models import Organisation, User
from verity.embeddings.precomputed import PrecomputedEmbedder, RecordingEmbedder
from verity.jobs.queue import enqueue_ingestion
from verity.main import create_app
from verity.services import demo

CORPUS = Path(__file__).parents[1] / "evaluation" / "corpus"
QUESTION = "How many days of annual leave do staff receive?"


@pytest.fixture
def demo_settings(monkeypatch, settings):
    values = DemoSettings(
        enabled=True,
        documents_path=CORPUS,
        questions_per_day=4,
        questions_per_address_per_day=3,
        uploads_per_day=2,
        guests_per_day=4,
        guests_per_address_per_hour=3,
    )
    monkeypatch.setattr(settings, "demo", values)
    monkeypatch.setattr(settings, "registration_enabled", False)
    return values


@pytest.fixture
def guest(demo_settings, new_client):
    def start():
        client = new_client()
        response = client.post("/auth/demo")
        assert response.status_code == 201, response.text
        return client

    return start


def age(owner_engine, hours):
    with owner_engine.begin() as connection:
        connection.execute(
            text("UPDATE users SET created_at = created_at - :age"), {"age": timedelta(hours=hours)}
        )


def stored_files(storage):
    return [path for path in storage._root.rglob("*") if path.is_file()]


def test_there_is_no_demo_by_default(new_client, admin):
    assert new_client().post("/auth/demo").status_code == 404
    assert new_client().get("/auth/options").json() == {"demo": False, "registration": True}
    assert admin.get("/auth/me").json()["demo"] is None


def test_guest_gets_a_workspace_with_the_sample_documents(guest, queue):
    client = guest()
    queue.run()
    me = client.get("/auth/me").json()
    assert me["role"] == "admin"
    assert me["demo"]["uploads_per_day"] == 2
    assert client.get("/auth/options").json() == {"demo": True, "registration": False}
    found = client.get("/documents", params={"limit": 100}).json()
    assert found["total"] == len(demo.sample_documents(CORPUS))
    assert {document["status"] for document in found["items"]} == {"indexed"}
    assert client.get("/suggested-questions").json() == list(demo.QUESTIONS)
    assert client.ask(QUESTION)[-1]["message"]["status"] == "answered"


def test_guests_cannot_see_each_other(guest, queue):
    first, second = guest(), guest()
    secret = first.upload("mine.txt", b"The codeword is heliotrope.").json()
    queue.run()
    assert second.get(f"/documents/{secret['id']}").status_code == 404
    assert "heliotrope" not in str(second.post("/search", json={"query": "codeword"}).json())


def test_nobody_else_gets_an_account(guest, new_client):
    client = guest()
    invitation = {"email": "friend@example.com", "role": "viewer"}
    assert client.post("/invitations", json=invitation).status_code == 403
    account = {"name": "A", "email": "a@b.example", "password": "correct horse battery"}
    assert new_client().post("/auth/register", json=account).status_code == 403


def test_questions_are_limited_by_address_and_in_total(guest, queue, llm, monkeypatch):
    client = guest()
    queue.run()
    for _ in range(3):
        client.ask(QUESTION)
    # A new workspace does not give the same address more questions.
    refused = guest().post("/ask", json={"question": QUESTION})
    assert refused.status_code == 429
    assert refused.json()["error"]["code"] == "demo_limit"
    assert "You have used" in refused.json()["error"]["message"]

    monkeypatch.setattr("verity.api.routes.assistant.client_address", lambda _: "198.51.100.1")
    client.ask(QUESTION)
    monkeypatch.setattr("verity.api.routes.assistant.client_address", lambda _: "198.51.100.2")
    refused = client.post("/ask", json={"question": QUESTION})
    assert refused.status_code == 429
    assert "This demo has answered" in refused.json()["error"]["message"]
    assert len(llm.requests) == 4  # nothing more reached the model


def test_no_question_is_answered_without_the_counter(guest, queue, llm, monkeypatch):
    client = guest()
    queue.run()

    class Broken:
        def pipeline(self):
            raise RedisError

    real = demo.check_daily_allowance
    monkeypatch.setattr(demo, "check_daily_allowance", lambda _, *rest: real(Broken(), *rest))
    assert client.post("/ask", json={"question": QUESTION}).status_code == 503
    assert llm.requests == []


def test_uploads_and_reindexing_share_a_limit(guest, queue):
    client = guest()
    document = client.upload("one.txt", b"First words.").json()
    assert client.post(f"/documents/{document['id']}/reindex").status_code == 202
    assert client.upload("two.txt", b"Other words.").status_code == 429
    assert client.post(f"/documents/{document['id']}/reindex").status_code == 429


def test_new_guests_are_limited(guest, new_client, monkeypatch):
    for _ in range(3):
        guest()
    assert new_client().post("/auth/demo").status_code == 429
    monkeypatch.setattr("verity.api.routes.auth.client_address", lambda _: "198.51.100.1")
    guest()
    monkeypatch.setattr("verity.api.routes.auth.client_address", lambda _: "198.51.100.2")
    refused = new_client().post("/auth/demo")
    assert refused.json()["error"]["code"] == "demo_limit"


def test_expired_guests_are_deleted_with_everything(
    admin, guest, queue, storage, demo_settings, owner_engine, tenant_db
):
    admin.upload("keep.txt", b"Real words.")
    old = guest()
    old.post("/organisations", json={"name": "Second"})
    old.upload("more.txt", b"More words.")
    queue.run()
    old.ask(QUESTION)
    age(owner_engine, 25)
    fresh = guest()
    queue.run()
    fresh_organisation = UUID(fresh.get("/auth/me").json()["organisation"]["id"])
    samples = len(demo.sample_documents(CORPUS))
    assert len(stored_files(storage)) == 2 * samples + 2

    assert demo.delete_expired(storage, demo_settings) == 1

    assert old.get("/auth/me").status_code == 401
    assert fresh.get("/documents").json()["total"] == samples
    # The real account is as old as the guest and stays.
    assert admin.get("/documents").json()["total"] == 1
    assert len(stored_files(storage)) == samples + 1
    db = tenant_db(None)
    assert db.scalar(select(func.count()).select_from(User)) == 2
    assert db.scalar(select(func.count()).select_from(Organisation)) == 2
    with owner_engine.connect() as connection:
        for table in ("documents", "chunks", "conversations", "messages", "query_metrics"):
            column = Base.metadata.tables[table].c.organisation_id
            found = set(connection.scalars(select(column)))
            assert found <= {UUID(admin.organisation_id), fresh_organisation}, table


def test_nothing_is_deleted_when_the_demo_is_off(
    guest, storage, demo_settings, owner_engine, tenant_db
):
    guest()
    age(owner_engine, 100)
    off = demo_settings.model_copy(update={"enabled": False})
    assert demo.delete_expired(storage, off) == 0
    assert tenant_db(None).scalar(select(func.count()).select_from(User)) == 1


def test_a_demo_with_open_registration_does_not_start():
    with pytest.raises(ValidationError, match="REGISTRATION_ENABLED"):
        Settings(demo=DemoSettings(enabled=True), registration_enabled=True)


def test_precomputed_vectors_cover_the_sample_documents(guest, queue, settings, embedder, tmp_path):
    target = tmp_path / "vectors.json"
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(demo, "get_embedder", lambda: embedder)
        demo.write_vectors(settings, target)
    settings.demo = settings.demo.model_copy(update={"vectors_path": target})
    client = guest()
    embedder.calls.clear()
    queue.run()
    assert embedder.calls == []
    client.upload("own.txt", b"Something new.")
    queue.run()
    assert len(embedder.calls) == 1
    assert client.get("/documents", params={"q": "own"}).json()["items"][0]["status"] == "indexed"


def test_vectors_of_another_model_are_ignored(tmp_path, embedder):
    path = tmp_path / "vectors.json"
    recorder = RecordingEmbedder(embedder)
    recorder.embed(["Known text"])
    recorder.save(path)
    path.write_text(path.read_text().replace(embedder.model_id, "other-model"))
    embedder.calls.clear()
    PrecomputedEmbedder(embedder, path).embed(["Known text"])
    assert embedder.calls == [["Known text"]]


@pytest.mark.usefixtures("_environment")
def test_only_the_web_application_reaches_a_protected_api(monkeypatch, settings):
    monkeypatch.setattr(settings, "proxy_secret", SecretStr("s3cret"))
    client = TestClient(create_app(), base_url="http://localhost:3000/api")
    assert client.get("/health/live").status_code == 200
    assert client.get("/v1/auth/options").status_code == 403
    wrong = {"x-proxy-secret": "guess"}
    assert client.get("/v1/auth/options", headers=wrong).status_code == 403
    right = {"x-proxy-secret": "s3cret", "x-client-address": "198.51.100.7"}
    assert client.get("/v1/auth/options", headers=right).status_code == 200


def test_jobs_can_run_inside_the_api_process(
    demo_settings, new_client, monkeypatch, settings, embedder
):
    monkeypatch.setattr(settings, "job_runner", "thread")
    monkeypatch.setattr("verity.services.documents.enqueue_ingestion", enqueue_ingestion)
    monkeypatch.setattr("verity.jobs.queue.get_embedder", lambda: embedder)
    client = new_client()
    client.post("/auth/demo")
    for _ in range(100):
        found = client.get("/documents", params={"status": "indexed"}).json()["total"]
        if found == len(demo.sample_documents(CORPUS)):
            break
        time.sleep(0.1)
    else:
        pytest.fail("The sample documents were not indexed")
