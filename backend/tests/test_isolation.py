"""Attempts to reach data across organisations and past collection permissions."""

from uuid import uuid4

import pytest
from sqlalchemy import func, insert, select, text, update
from sqlalchemy.exc import DBAPIError

from fakes import WordEmbedder
from verity.auth.context import AccessContext
from verity.db.models import TENANT_TABLES, Chunk, Collection, Document, Role
from verity.db.session import get_session_factory
from verity.retrieval.store import PostgresPassageStore

SECRET = b"The Falcon acquisition price is 42 million dollars."
QUESTION = "What is the Falcon acquisition price?"


@pytest.fixture
def secret_document(admin, queue):
    """A document in a collection that only Acme's admin can read."""
    board = admin.post("/collections", json={"name": "Board", "visibility": "restricted"}).json()
    document = admin.upload("falcon.txt", SECRET, board["id"]).json()
    queue.run()
    return document


def document_requests(client, document_id):
    url = f"/documents/{document_id}"
    return [
        client.get(url),
        client.get(f"{url}/content"),
        client.get(f"{url}/file"),
        client.patch(url, json={"title": "Mine now"}),
        client.post(f"{url}/reindex"),
        client.delete(url),
    ]


def test_other_organisation_cannot_reach_a_document_by_id(admin, outsider, secret_document):
    responses = document_requests(outsider, secret_document["id"])
    # 404 rather than 403, so that an id cannot be confirmed to exist.
    assert {response.status_code for response in responses} == {404}
    assert admin.get(f"/documents/{secret_document['id']}").json()["title"] == "Falcon"


def test_other_organisation_finds_nothing(outsider, llm, secret_document):
    assert outsider.get("/documents").json()["total"] == 0
    assert outsider.get("/documents", params={"q": "falcon"}).json()["total"] == 0
    assert outsider.post("/search", json={"query": QUESTION}).json() == []
    events = outsider.ask(QUESTION)
    assert events[-1]["message"]["status"] == "no_evidence"
    assert "42 million" not in str(events)
    assert llm.requests == []  # nothing ever reached the model


def test_naming_a_foreign_collection_does_not_widen_the_search(outsider, llm, secret_document):
    foreign = secret_document["collection"]["id"]
    events = outsider.ask(QUESTION, collection_ids=[foreign])
    assert events[-1]["message"]["status"] == "no_evidence"
    search = {"query": QUESTION, "collection_ids": [foreign]}
    assert outsider.post("/search", json=search).json() == []
    assert outsider.get("/documents", params={"collection_id": foreign}).json()["total"] == 0
    assert outsider.upload("x.txt", b"Words", foreign).status_code == 404
    own = outsider.upload("x.txt", b"Words").json()
    moved = outsider.patch(f"/documents/{own['id']}", json={"collection_id": foreign})
    assert moved.status_code == 404
    assert outsider.patch(f"/collections/{foreign}", json={"name": "x"}).status_code == 404
    assert outsider.delete(f"/collections/{foreign}").status_code == 404


def test_restricted_collection_is_hidden_from_members(join, llm, secret_document):
    editor = join("Eve", "editor")
    responses = document_requests(editor, secret_document["id"])
    assert {response.status_code for response in responses} == {404}
    assert [c["name"] for c in editor.get("/collections").json()] == ["General"]
    assert editor.ask(QUESTION)[-1]["message"]["status"] == "no_evidence"
    assert editor.get("/dashboard").json()["documents"]["indexed"] == 0
    assert editor.get("/suggested-questions").json() == []
    assert llm.requests == []


def test_grant_opens_and_closes_access(admin, join, secret_document):
    viewer = join("Vera", "viewer")
    grant = f"/collections/{secret_document['collection']['id']}/grants/{viewer.user_id}"
    admin.put(grant, json={"access": "read"})
    answer = viewer.ask(QUESTION)
    assert "42 million" in answer[-1]["message"]["content"]

    # Reading is not writing.
    url = f"/documents/{secret_document['id']}"
    assert viewer.get(url).json()["can_edit"] is False
    assert viewer.delete(url).status_code == 403
    assert viewer.post(f"{url}/reindex").status_code == 403

    # Revoking hides the document, the old answer and its sources, and keeps both from the model.
    admin.delete(grant)
    conversation_id = answer[0]["conversation_id"]
    history = viewer.get(f"/conversations/{conversation_id}")
    assert "42 million" not in history.text
    assert history.json()["messages"][1]["withheld"] is True


def test_old_answer_stays_hidden_after_the_document_is_deleted(admin, join, secret_document):
    viewer = join("Vera", "viewer")
    grant = f"/collections/{secret_document['collection']['id']}/grants/{viewer.user_id}"
    admin.put(grant, json={"access": "read"})
    conversation_id = viewer.ask(QUESTION)[0]["conversation_id"]
    admin.delete(grant)
    admin.delete(f"/documents/{secret_document['id']}")
    assert "42 million" not in viewer.get(f"/conversations/{conversation_id}").text


def test_revoked_answers_are_not_sent_as_history(admin, join, queue, llm, secret_document):
    viewer = join("Vera", "viewer")
    grant = f"/collections/{secret_document['collection']['id']}/grants/{viewer.user_id}"
    admin.put(grant, json={"access": "read"})
    conversation_id = viewer.ask(QUESTION)[0]["conversation_id"]
    admin.delete(grant)
    admin.upload("public.txt", b"The Falcon price list for lunch is public.")
    queue.run()
    viewer.ask("Tell me the Falcon price again", conversation_id)
    assert llm.requests[-1].history == []
    assert "42 million" not in str(llm.requests[-1])


def test_editor_with_read_grant_cannot_write(admin, join, secret_document):
    editor = join("Eve", "editor")
    collection_id = secret_document["collection"]["id"]
    grant = f"/collections/{collection_id}/grants/{editor.user_id}"
    admin.put(grant, json={"access": "read"})
    assert editor.upload("x.txt", b"Words", collection_id).status_code == 403
    admin.put(grant, json={"access": "write"})
    assert editor.upload("x.txt", b"Words", collection_id).status_code == 202


def test_viewer_cannot_change_documents(admin, join):
    document = admin.upload("a.txt", b"Words here.").json()
    viewer = join("Vera", "viewer")
    url = f"/documents/{document['id']}"
    assert viewer.get(url).status_code == 200
    assert viewer.upload("b.txt", b"More").status_code == 403
    assert viewer.patch(url, json={"title": "x"}).status_code == 403
    assert viewer.delete(url).status_code == 403


def test_conversations_are_private_even_from_admins(admin, join, outsider, queue):
    member = join("Max", "viewer")
    admin.upload("a.txt", b"The office opens at eight.")
    queue.run()
    conversation_id = member.ask("When does the office open?")[0]["conversation_id"]
    for other in (admin, outsider):
        url = f"/conversations/{conversation_id}"
        assert other.get(url).status_code == 404
        assert other.patch(url, json={"title": "x"}).status_code == 404
        assert other.delete(url).status_code == 404
        body = {"question": "And then?", "conversation_id": conversation_id}
        assert other.post("/ask", json=body).status_code == 404
        assert other.get("/conversations", params={"q": "office"}).json()["total"] == 0


def test_every_route_needs_a_login(new_client):
    from verity.main import app

    client = new_client()
    public = {
        "/auth/options",
        "/auth/demo",
        "/auth/register",
        "/auth/login",
        "/invitations/preview",
    }
    paths = app.openapi()["paths"]
    checked = 0
    for path, operations in paths.items():
        if not path.startswith("/api/v1"):
            continue
        short = path.removeprefix("/api/v1")
        for method in operations:
            if short in public:
                continue
            url = short
            for name in (
                "document_id",
                "collection_id",
                "conversation_id",
                "user_id",
                "organisation_id",
                "invitation_id",
            ):
                url = url.replace(f"{{{name}}}", str(uuid4()))
            response = client.request(method.upper(), url)
            assert response.status_code == 401, (method, path, response.status_code)
            checked += 1
    assert checked > 30


# Row-level security, tested below the application's own filters.


def test_database_hides_rows_without_a_tenant(admin, tenant_db, secret_document):
    db = tenant_db(None)
    for table in TENANT_TABLES:
        assert db.scalar(text(f"SELECT count(*) FROM {table}")) == 0, table  # noqa: S608
    bound = tenant_db(admin.organisation_id)
    assert bound.scalar(select(func.count()).select_from(Chunk)) == 1


def test_database_blocks_an_unfiltered_query_from_another_tenant(
    admin, outsider, tenant_db, secret_document
):
    db = tenant_db(outsider.organisation_id)
    assert db.scalars(select(Document)).all() == []
    changed = db.execute(update(Document).values(title="stolen"))
    assert changed.rowcount == 0
    with pytest.raises(DBAPIError, match="row-level security"):
        db.execute(
            insert(Collection).values(
                id=uuid4(), organisation_id=admin.organisation_id, name="x", description=""
            )
        )


def test_tenant_does_not_survive_in_a_pooled_connection(admin, tenant_db, secret_document):
    with tenant_db(admin.organisation_id) as db:
        assert db.scalar(select(func.count()).select_from(Document)) == 1
    for _ in range(25):
        with get_session_factory()() as fresh:
            assert fresh.scalar(select(func.count()).select_from(Document)) == 0


def test_every_table_with_a_tenant_has_a_policy(owner_engine):
    with owner_engine.connect() as connection:
        tenant_tables = set(
            connection.scalars(
                text(
                    "SELECT table_name FROM information_schema.columns "
                    "WHERE column_name = 'organisation_id' AND table_schema = 'public'"
                )
            )
        )
        protected = set(connection.scalars(text("SELECT tablename FROM pg_policies")))
        restricted = connection.execute(
            text("SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = 'verity_app'")
        ).one()
    # These are read before the tenant is known: at login and when accepting an invitation.
    assert tenant_tables - protected == {"memberships", "invitations", "user_sessions"}
    assert protected == set(TENANT_TABLES)
    assert tuple(restricted) == (False, False)


def test_store_filters_hold_without_row_level_security(
    admin, outsider, embedder, owner_engine, secret_document
):
    """The application's own filters are enough by themselves: run them as the table owner."""
    from sqlalchemy.orm import sessionmaker

    vector = embedder.embed([QUESTION]).vectors[0]

    def store(client):
        ctx = AccessContext(client.user_id, client.organisation_id, Role.ADMIN)
        return PostgresPassageStore(sessionmaker(owner_engine), ctx, embedder.model_id)

    assert len(store(admin).semantic(vector, 10)) == 1
    chunk_id = store(admin).lexical(QUESTION, vector, 10)[0].chunk_id
    assert store(outsider).semantic(vector, 10) == []
    assert store(outsider).lexical(QUESTION, vector, 10) == []
    assert store(outsider).readable([chunk_id]) == set()


def test_match_function_only_sees_the_current_organisation(admin, outsider, queue, tenant_db):
    """It bypasses row-level security to use the index, so it has to repeat the tenant check."""
    admin.upload("a.txt", b"The falcon project.")
    outsider.upload("b.txt", b"Another falcon.")
    queue.run()

    def matches(organisation_id):
        query = text("SELECT chunk_id FROM match_chunks('falcon'::tsquery, :model)")
        return set(tenant_db(organisation_id).scalars(query, {"model": WordEmbedder.model_id}))

    found = matches(admin.organisation_id)
    assert len(found) == 1
    assert found.isdisjoint(matches(outsider.organisation_id))
    assert matches(None) == set()
