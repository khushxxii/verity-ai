import threading
import time

import httpx
import pytest
import uvicorn
from sqlalchemy import select

from verity.db.models import QueryMetric
from verity.llm.base import LLMError
from verity.main import app

QUESTION = "How many days of annual leave do staff receive?"


@pytest.fixture
def library(admin, queue):
    admin.upload("handbook.md", b"# Leave\n\nStaff receive 27 days of annual leave.")
    queue.run()
    return admin


def test_answer_with_sources_is_streamed_and_stored(library):
    events = library.ask(QUESTION)
    assert [e["type"] for e in events[:2]] == ["started", "sources"]
    streamed = "".join(e["text"] for e in events if e["type"] == "delta")
    message = events[-1]["message"]
    assert streamed.replace(" ", "") == message["content"].replace(" ", "")
    source = message["sources"][0]
    assert source["cited"] is True
    assert source["document_title"] == "Handbook"
    assert source["heading"] == "Leave"
    excerpt = source["content"][source["excerpt_start"] : source["excerpt_end"]]
    assert excerpt == "Staff receive 27 days of annual leave."
    assert message["trace"]["model"] == "scripted-1"

    stored = library.get(f"/conversations/{events[0]['conversation_id']}").json()
    assert stored["title"] == QUESTION
    assert [m["role"] for m in stored["messages"]] == ["user", "assistant"]
    assert stored["messages"][1] == message


def test_follow_up_gets_history_and_keeps_order(library, llm):
    conversation_id = library.ask(QUESTION)[0]["conversation_id"]
    library.ask("Does it apply to all staff?", conversation_id)
    assert [turn.question for turn in llm.requests[1].history] == [QUESTION]
    messages = library.get(f"/conversations/{conversation_id}").json()["messages"]
    assert [m["role"] for m in messages] == ["user", "assistant"] * 2


def test_provider_failure_is_reported_and_recorded(library, llm):
    llm.error = LLMError("The model provider is limiting requests.")
    events = library.ask(QUESTION)
    assert events[-1] == {"type": "failed", "message": "The model provider is limiting requests."}
    messages = library.get(f"/conversations/{events[0]['conversation_id']}").json()["messages"]
    assert messages[1]["status"] == "failed"
    assert library.get("/analytics").json()["queries"]["failed"] == 1


def test_unexpected_failure_hides_the_cause(library, llm):
    llm.error = RuntimeError("postgres://user:secret@host")
    assert "secret" not in str(library.ask(QUESTION))


def test_missing_key_is_a_clear_error(library, monkeypatch, settings):
    from verity.llm import get_generator

    monkeypatch.setattr(settings, "openai_api_key", None)
    monkeypatch.setattr("verity.rag.factory.get_generator", get_generator)
    get_generator.cache_clear()
    response = library.post("/ask", json={"question": QUESTION})
    get_generator.cache_clear()
    assert response.status_code == 503
    assert "OPENAI_API_KEY" in response.json()["error"]["message"]
    assert library.get("/auth/me").json()["assistant"]["ready"] is False
    assert library.get("/conversations").json()["total"] == 0


@pytest.mark.parametrize("question", ["", " ", "x", "y" * 2001])
def test_question_length_is_checked(library, question):
    assert library.post("/ask", json={"question": question}).status_code == 422


def test_conversations_can_be_searched_renamed_and_deleted(library):
    first = library.ask(QUESTION)[0]["conversation_id"]
    library.ask("Something unrelated entirely?")
    assert library.get("/conversations").json()["total"] == 2
    assert library.get("/conversations", params={"q": "27 days"}).json()["items"][0]["id"] == first
    url = f"/conversations/{first}"
    assert library.patch(url, json={"title": "Leave"}).json()["title"] == "Leave"
    assert library.delete(url).status_code == 204
    assert library.get(url).status_code == 404


def test_citation_survives_reindex_but_not_deletion(library, queue):
    conversation_id = library.ask(QUESTION)[0]["conversation_id"]
    document_id = library.get("/documents").json()["items"][0]["id"]

    def source():
        messages = library.get(f"/conversations/{conversation_id}").json()["messages"]
        return messages[1]["sources"][0]

    library.post(f"/documents/{document_id}/reindex")
    queue.run()
    assert source()["available"] is True
    library.delete(f"/documents/{document_id}")
    assert source()["available"] is False
    assert source()["content"] is None


def test_analytics_come_from_recorded_questions(library, tenant_db):
    library.ask(QUESTION)
    library.ask("zebra xylophone quantum")
    data = library.get("/analytics", params={"days": 7}).json()
    queries = data["queries"]
    assert (queries["questions"], queries["retrieved"], queries["answered"]) == (2, 1, 1)
    assert (queries["input_tokens"], queries["output_tokens"]) == (1000, 100)
    # 1000 input tokens at $1 and 100 output tokens at $5 per million, plus the embeddings.
    assert float(queries["cost_usd"]) == pytest.approx(0.0015, abs=1e-6)
    assert data["documents"]["indexed"] == 1
    assert data["jobs"]["succeeded"] == 1
    assert data["daily"][0]["questions"] == 2
    metric = tenant_db(library.organisation_id).scalars(select(QueryMetric)).first()
    assert not any("leave" in str(value) for value in vars(metric).values())


def test_logs_never_contain_questions_or_passages(library, capsys, caplog):
    import logging

    caplog.set_level(logging.DEBUG)
    library.ask(QUESTION)
    logged = caplog.text + capsys.readouterr().out
    assert "annual leave" not in logged
    assert "ada@acme.example" not in logged


def test_suggestions_come_from_real_headings(library):
    assert library.get("/suggested-questions").json() == ["What does Handbook say about “Leave”?"]


def test_question_limit(library, monkeypatch, settings):
    monkeypatch.setattr(settings, "rate_limit_questions_per_minute", 1)
    library.ask(QUESTION)
    assert library.post("/ask", json={"question": QUESTION}).status_code == 429


def test_health(new_client):
    client = new_client()
    assert client.get("http://localhost:3000/api/health/live").json() == {"status": "ok"}
    ready = client.get("http://localhost:3000/api/health/ready")
    assert ready.json() == {"database": "ok", "redis": "ok"}


def test_leaving_stops_the_model_and_is_recorded(library, llm, monkeypatch):
    """Needs a real server: the test client cannot disconnect in the middle of a response."""
    closed = threading.Event()

    def endless(request, usage):
        try:
            while True:
                time.sleep(0.01)
                yield "word "
        finally:
            closed.set()

    monkeypatch.setattr(llm, "stream", endless)
    server = uvicorn.Server(uvicorn.Config(app, port=0, log_config=None))
    thread = threading.Thread(target=server.run)
    thread.start()
    try:
        while not server.started:
            time.sleep(0.01)
        port = server.servers[0].sockets[0].getsockname()[1]
        with httpx.stream(
            "POST",
            f"http://127.0.0.1:{port}/api/v1/ask",
            json={"question": QUESTION},
            cookies=dict(library.cookies),
        ) as response:
            next(line for line in response.iter_lines() if '"delta"' in line)
        assert closed.wait(timeout=5)
    finally:
        server.should_exit = True
        thread.join()

    conversation = library.get("/conversations").json()["items"][0]
    answer = library.get(f"/conversations/{conversation['id']}").json()["messages"][1]
    assert answer["status"] == "failed"
    assert "stopped" in answer["content"]
