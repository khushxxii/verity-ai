import pytest
from sqlalchemy import func, select

from files import make_docx, make_pdf
from verity.db.models import Chunk, Document, IngestionJob, JobStatus
from verity.embeddings.base import EmbeddingError
from verity.services.documents import title_from

LEAVE = (
    b"# Leave policy\n\nEmployees receive 27 days of annual leave.\n\n"
    b"## Carry over\n\nUp to 5 days."
)


def test_upload_is_queued_then_indexed(admin, queue):
    response = admin.upload("Leave_policy.md", LEAVE)
    assert response.status_code == 202
    document = response.json()
    assert document["status"] == "uploaded"
    assert document["title"] == "Leave policy"
    assert document["collection"]["name"] == "General"

    queue.run()
    indexed = admin.get(f"/documents/{document['id']}").json()
    assert indexed["status"] == "indexed"
    assert indexed["chunk_count"] == 2
    assert indexed["indexed_at"]
    assert indexed["can_edit"] is True


@pytest.mark.parametrize(
    ("name", "content", "pages"),
    [
        ("a.pdf", make_pdf(["Page one words.", "Page two words."]), 2),
        ("a.docx", make_docx([("Heading 1", "Title"), ("Normal", "Body words here.")]), None),
        ("a.txt", b"Plain words.", None),
    ],
)
def test_each_format_is_indexed(admin, queue, name, content, pages):
    document = admin.upload(name, content).json()
    queue.run()
    indexed = admin.get(f"/documents/{document['id']}").json()
    assert (indexed["status"], indexed["page_count"]) == ("indexed", pages)


def test_content_offsets_match_the_text(admin, queue):
    document = admin.upload("a.pdf", make_pdf(["First page here.", "Second page here."])).json()
    queue.run()
    content = admin.get(f"/documents/{document['id']}/content").json()
    texts = [
        content["sections"][c["section_position"]]["content"][c["char_start"] : c["char_end"]]
        for c in content["chunks"]
    ]
    assert texts == ["First page here.", "Second page here."]


def test_original_file_can_be_downloaded(admin):
    document = admin.upload("notes é.md", b"<script>alert(1)</script>").json()
    response = admin.get(f"/documents/{document['id']}/file", params={"inline": True})
    assert response.content == b"<script>alert(1)</script>"
    assert response.headers["content-type"].startswith("text/plain")
    assert "notes%20%C3%A9.md" in response.headers["content-disposition"]


def test_failed_ingestion_explains_itself(admin, queue):
    document = admin.upload("scan.pdf", make_pdf([""])).json()
    queue.run()
    failed = admin.get(f"/documents/{document['id']}").json()
    assert failed["status"] == "failed"
    assert failed["error_code"] == "no_text"
    assert "OCR" in failed["error_message"]


def test_same_file_twice_is_a_conflict_within_a_collection(admin):
    first = admin.upload("a.txt", b"The same words.").json()
    again = admin.upload("renamed.txt", b"The same words.")
    assert again.status_code == 409
    assert again.json()["error"]["details"]["document_id"] == first["id"]
    other = admin.post("/collections", json={"name": "Other"}).json()["id"]
    assert admin.upload("a.txt", b"The same words.", other).status_code == 202


@pytest.mark.parametrize(
    ("name", "content", "status"),
    [
        ("a.exe", b"MZ", 422),
        ("a.pdf", b"not a pdf", 422),
        ("a.txt", b"", 422),
        ("a.txt", b"x" * (2 * 1024 * 1024 + 1), 413),
    ],
)
def test_bad_uploads_are_refused(admin, storage, tenant_db, name, content, status):
    assert admin.upload(name, content).status_code == status
    db = tenant_db(admin.organisation_id)
    assert db.scalar(select(func.count()).select_from(Document)) == 0
    assert list(storage._root.rglob("*")) == []


def test_delete_removes_everything(admin, queue, storage, tenant_db):
    document = admin.upload("a.md", LEAVE).json()
    queue.run()
    assert admin.delete(f"/documents/{document['id']}").status_code == 204
    assert admin.get(f"/documents/{document['id']}").status_code == 404
    db = tenant_db(admin.organisation_id)
    assert db.scalar(select(func.count()).select_from(Chunk)) == 0
    assert [path for path in storage._root.rglob("*") if path.is_file()] == []


def test_reindex_keeps_chunk_ids(admin, queue, tenant_db):
    document = admin.upload("a.md", LEAVE).json()
    queue.run()
    db = tenant_db(admin.organisation_id)
    before = set(db.scalars(select(Chunk.id)))
    assert admin.post(f"/documents/{document['id']}/reindex").json()["status"] == "uploaded"
    queue.run()
    db.rollback()
    assert set(db.scalars(select(Chunk.id))) == before
    assert admin.get(f"/documents/{document['id']}").json()["status"] == "indexed"


def test_an_older_job_cannot_overwrite_a_newer_one(admin, queue, tenant_db):
    document = admin.upload("a.md", LEAVE).json()
    admin.post(f"/documents/{document['id']}/reindex")
    queue.jobs.reverse()  # the newer job finishes first
    queue.run()
    statuses = tenant_db(admin.organisation_id).scalars(
        select(IngestionJob.status).order_by(IngestionJob.created_at)
    )
    assert list(statuses) == [JobStatus.SUPERSEDED, JobStatus.SUCCEEDED]


def test_document_deleted_while_queued(admin, queue):
    document = admin.upload("a.md", LEAVE).json()
    admin.delete(f"/documents/{document['id']}")
    queue.run()
    assert admin.get("/documents").json()["total"] == 0


def test_temporary_failure_is_retried(admin, queue, embedder, monkeypatch):
    real, calls = embedder.embed, []

    def flaky(texts):
        calls.append(1)
        if len(calls) < 3:
            raise EmbeddingError("status 503")
        return real(texts)

    monkeypatch.setattr(embedder, "embed", flaky)
    document = admin.upload("a.md", LEAVE).json()
    queue.run()
    assert len(calls) == 3
    assert admin.get(f"/documents/{document['id']}").json()["status"] == "indexed"


def test_repeated_failure_ends_as_failed_without_leaking_details(
    admin, queue, embedder, monkeypatch
):
    def broken(_texts):
        raise EmbeddingError("secret internal host 10.0.0.5")

    monkeypatch.setattr(embedder, "embed", broken)
    document = admin.upload("a.md", LEAVE).json()
    queue.run()
    failed = admin.get(f"/documents/{document['id']}").json()
    assert failed["status"] == "failed"
    assert "10.0.0.5" not in str(failed)


def test_library_filters_and_sorting(admin, queue):
    admin.upload("beta.txt", b"Beta words.")
    admin.upload("alpha_100%.md", b"Alpha words that are longer.")
    queue.run()
    admin.upload("gamma.txt", b"Gamma words.")

    def titles(**params):
        return [d["title"] for d in admin.get("/documents", params=params).json()["items"]]

    assert titles() == ["Gamma", "Alpha 100%", "Beta"]
    assert titles(sort="title") == ["Alpha 100%", "Beta", "Gamma"]
    assert titles(q="ALPH") == ["Alpha 100%"]
    assert titles(q="%") == ["Alpha 100%"]
    assert titles(status="uploaded") == ["Gamma"]
    assert titles(file_type="txt", sort="oldest") == ["Beta", "Gamma"]
    assert titles(limit=1, offset=1) == ["Alpha 100%"]
    assert admin.get("/documents", params={"limit": 1000}).status_code == 422


def test_rename_and_move(admin):
    document = admin.upload("a.txt", b"Words.").json()
    other = admin.post("/collections", json={"name": "Other"}).json()["id"]
    updated = admin.patch(
        f"/documents/{document['id']}", json={"title": "New name", "collection_id": other}
    ).json()
    assert (updated["title"], updated["collection"]["name"]) == ("New name", "Other")


@pytest.mark.parametrize(
    ("filename", "title"),
    [
        ("travel-policy_v2.pdf", "Travel policy v2"),
        ("2024-01-05-minutes.md", "2024-01-05-minutes"),
        ("HX-500.txt", "HX-500"),
        ("___.txt", "___.txt"),
    ],
)
def test_title_comes_from_the_file_name(filename, title):
    assert title_from(filename) == title
