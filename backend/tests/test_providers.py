"""The OpenAI integration against a scripted HTTP transport, and optionally the real API."""

import json
import os
from uuid import uuid4

import httpx
import pytest
from openai import OpenAI

from verity.config import EMBEDDING_DIMENSIONS, Settings
from verity.embeddings.base import EmbeddingError, EmbeddingResult
from verity.embeddings.cache import CachedQueryEmbedder
from verity.embeddings.openai import OpenAIEmbedder
from verity.errors import ConfigurationError
from verity.llm.base import AnswerRequest, LLMError, Turn, Usage
from verity.llm.openai import OpenAIGenerator
from verity.openai_client import create_llm_client, create_openai_client
from verity.redis_client import get_redis
from verity.retrieval.types import Passage
from verity.storage import LocalStorage

PASSAGE = Passage(
    uuid4(), uuid4(), uuid4(), "Handbook", "Staff receive 27 days of annual leave.", 0.9
)
REQUEST = AnswerRequest("How much annual leave do staff get?", [PASSAGE])


def client(handler) -> OpenAI:
    transport = httpx.MockTransport(handler)
    return OpenAI(api_key="test", http_client=httpx.Client(transport=transport), max_retries=0)


def sse(*chunks: dict) -> httpx.Response:
    body = "".join(f"data: {json.dumps(chunk)}\n\n" for chunk in chunks) + "data: [DONE]\n\n"
    return httpx.Response(200, text=body, headers={"content-type": "text/event-stream"})


def chunk(content: str | None = None, finish: str | None = None, usage: dict | None = None) -> dict:
    choices = (
        [] if usage else [{"index": 0, "delta": {"content": content}, "finish_reason": finish}]
    )
    return {
        "id": "x", "object": "chat.completion.chunk", "created": 0, "model": "m",
        "choices": choices, "usage": usage,
    }  # fmt: skip


def test_streaming_answer_and_usage():
    sent = {}

    def handler(request: httpx.Request) -> httpx.Response:
        sent.update(json.loads(request.content))
        return sse(
            chunk("27 days "),
            chunk("[1]."),
            chunk(finish="stop"),
            chunk(usage={"prompt_tokens": 90, "completion_tokens": 5, "total_tokens": 95}),
        )

    usage = Usage()
    text = "".join(OpenAIGenerator(client(handler), "some-model", 500).stream(REQUEST, usage))
    assert text == "27 days [1]."
    assert (usage.input_tokens, usage.output_tokens) == (90, 5)
    assert sent["model"] == "some-model"
    assert sent["max_completion_tokens"] == 500
    assert "temperature" not in sent
    assert "reasoning_effort" not in sent
    assert PASSAGE.content in sent["messages"][-1]["content"]


def test_truncated_answer_says_so():
    handler = lambda _: sse(chunk("Part"), chunk(finish="length"))  # noqa: E731
    text = "".join(OpenAIGenerator(client(handler), "m", 50).stream(REQUEST, Usage()))
    assert "cut off" in text


@pytest.mark.parametrize(
    ("status", "message"),
    [(401, "API key"), (404, "LLM_MODEL"), (429, "limiting"), (500, "error")],
)
def test_provider_errors_become_safe_messages(status, message):
    def handler(_):
        return httpx.Response(status, json={"error": {"message": "internal detail sk-123"}})

    with pytest.raises(LLMError, match=message) as error:
        list(OpenAIGenerator(client(handler), "m", 50).stream(REQUEST, Usage()))
    assert "sk-123" not in error.value.message


def test_unreachable_provider():
    def handler(request):
        raise httpx.ConnectError("no route", request=request)

    with pytest.raises(LLMError, match="could not be reached"):
        list(OpenAIGenerator(client(handler), "m", 50).stream(REQUEST, Usage()))


def test_question_rewrite():
    def handler(_):
        return httpx.Response(
            200,
            json={
                "id": "x", "object": "chat.completion", "created": 0, "model": "m",
                "choices": [{"index": 0, "finish_reason": "stop",
                             "message": {"role": "assistant", "content": " Does leave expire? "}}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 4, "total_tokens": 14},
            },
        )  # fmt: skip

    usage = Usage()
    generator = OpenAIGenerator(client(handler), "m", 50)
    history = [Turn("How much leave?", "27 days")]
    assert generator.standalone_question("Does it expire?", history, usage) == "Does leave expire?"
    assert usage.output_tokens == 4


def test_embeddings_are_batched_ordered_and_sized():
    batches = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        batches.append(body)
        data = [
            {"object": "embedding", "index": i, "embedding": [float(len(text))] * 3}
            for i, text in enumerate(body["input"])
        ]
        usage = {"prompt_tokens": 7, "total_tokens": 7}
        return httpx.Response(
            200, json={"object": "list", "model": "m", "data": data[::-1], "usage": usage}
        )

    result = OpenAIEmbedder(client(handler), "m", batch_size=2).embed(["a", "bb", "ccc"])
    assert [vector[0] for vector in result.vectors] == [1, 2, 3]
    assert result.tokens == 14
    assert [len(batch["input"]) for batch in batches] == [2, 1]
    assert batches[0]["dimensions"] == EMBEDDING_DIMENSIONS


@pytest.mark.parametrize(("status", "kind"), [(401, ConfigurationError), (503, EmbeddingError)])
def test_embedding_errors_separate_retryable_from_permanent(status, kind):
    handler = lambda _: httpx.Response(status, json={"error": {"message": "x"}})  # noqa: E731
    with pytest.raises(kind):
        OpenAIEmbedder(client(handler), "m", 8).embed(["a"])


def test_missing_key_names_the_variable():
    with pytest.raises(ConfigurationError, match="OPENAI_API_KEY"):
        create_openai_client(Settings(_env_file=None, openai_api_key=None))


def test_query_cache_avoids_repeat_work_and_stores_no_text():
    class Counter:
        model_id = "counter"
        calls = 0

        def embed(self, texts):
            self.calls += 1
            return EmbeddingResult([[0.5, 0.25]] * len(texts), tokens=3)

    redis = get_redis()
    redis.flushdb()
    inner = Counter()
    cached = CachedQueryEmbedder(inner, redis)
    assert cached.embed(["private question"]).tokens == 3
    again = cached.embed(["private question"])
    assert again.vectors == [[0.5, 0.25]]
    assert again.tokens == 0
    assert inner.calls == 1
    assert all(b"private" not in key for key in redis.keys("*"))


def test_production_refuses_unsafe_settings():
    safe = {"_env_file": None, "environment": "production"}
    with pytest.raises(ValueError, match="https"):
        Settings(**safe, public_origin="http://verity.example")
    with pytest.raises(ValueError, match="development mode"):
        Settings(**safe, public_origin="https://verity.example", llm_provider="extractive")


def test_the_second_model_answers_when_the_first_is_at_its_limit():
    asked = []

    def handler(request: httpx.Request) -> httpx.Response:
        model = json.loads(request.content)["model"]
        asked.append(model)
        if model == "first":
            return httpx.Response(429, json={"error": {"message": "x"}})
        return sse(chunk("27 days [1]."), chunk(finish="stop"))

    usage = Usage()
    generator = OpenAIGenerator(client(handler), "first", 50, fallback_model="second")
    assert "".join(generator.stream(REQUEST, usage)) == "27 days [1]."
    assert asked == ["first", "second"]
    assert usage.model == "second"


def test_both_models_at_their_limit_is_reported():
    generator = OpenAIGenerator(
        client(lambda _: httpx.Response(429, json={"error": {"message": "x"}})),
        "first",
        50,
        fallback_model="second",
    )
    with pytest.raises(LLMError, match="limiting requests"):
        list(generator.stream(REQUEST, Usage()))


def test_ollama_needs_no_key_and_costs_nothing():
    settings = Settings(_env_file=None, llm_provider="ollama", openai_api_key=None)
    assert settings.llm_ready
    assert settings.llm_input_cost_per_mtok == settings.llm_output_cost_per_mtok == 0
    assert create_llm_client(settings).base_url.port == 11434


def test_groq_uses_its_own_key_and_address():
    without = Settings(_env_file=None, llm_provider="groq", openai_api_key="openai-key")
    assert not without.llm_ready
    with pytest.raises(ConfigurationError, match="GROQ_API_KEY"):
        create_llm_client(without)
    api = create_llm_client(Settings(_env_file=None, llm_provider="groq", groq_api_key="groq-key"))
    assert api.api_key == "groq-key"
    assert api.base_url.host == "api.groq.com"


def test_a_configured_value_wins_over_the_provider_default(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "ollama")
    monkeypatch.setenv("LLM_MODEL", "other:7b")
    settings = Settings(_env_file=None)
    assert settings.llm_model == "other:7b"
    assert settings.llm_reasoning_effort == "none"
    assert Settings(_env_file=None, llm_provider="openai").llm_reasoning_effort is None


def test_storage_keys_cannot_escape_the_root(tmp_path):
    storage = LocalStorage(tmp_path / "files")
    with pytest.raises(ValueError, match="escapes"):
        storage.open("../../etc/passwd")
    storage.delete("missing")


@pytest.mark.live_openai
@pytest.mark.skipif(
    os.environ.get("RUN_LIVE_OPENAI") != "1", reason="set RUN_LIVE_OPENAI=1 and OPENAI_API_KEY"
)
def test_live_openai_answers_from_the_passage():
    from verity.rag.citations import validate_answer

    settings = Settings()
    api = create_openai_client(settings)
    usage = Usage()
    generator = OpenAIGenerator(api, settings.llm_model, settings.llm_max_output_tokens)
    answer = validate_answer("".join(generator.stream(REQUEST, usage)), [PASSAGE])
    assert "27" in answer.text
    assert 1 in answer.citations
    assert usage.output_tokens > 0
    vectors = OpenAIEmbedder(api, "text-embedding-3-small", 8).embed(["hello"]).vectors
    assert len(vectors[0]) == EMBEDDING_DIMENSIONS


def test_a_reached_spending_limit_is_not_called_a_busy_provider():
    def handler(_: httpx.Request) -> httpx.Response:
        error = {"message": "x", "type": "y", "code": "project_spend_limit_exceeded"}
        return httpx.Response(429, json={"error": error})

    with pytest.raises(LLMError, match="usage limit"):
        list(OpenAIGenerator(client(handler), "m", 500).stream(REQUEST, Usage()))
