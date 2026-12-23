from uuid import UUID, uuid4

import pytest

from verity.auth.context import AccessContext
from verity.config import RagSettings
from verity.db.models import Role
from verity.db.session import get_session_factory
from verity.rag.context import assemble_context
from verity.rag.retriever import Retriever
from verity.retrieval.fusion import reciprocal_rank_fusion
from verity.retrieval.rerank import CrossEncoderReranker, NoReranker, SentenceReranker
from verity.retrieval.store import PostgresPassageStore
from verity.retrieval.types import Passage


def passage(content="text", **fields) -> Passage:
    defaults = {"similarity": 0.5, "token_count": 10}
    return Passage(uuid4(), uuid4(), uuid4(), "Doc", content, **(defaults | fields))


def test_fusion_rewards_agreement():
    both = passage(semantic_rank=2)
    semantic_only = passage(semantic_rank=1)
    lexical_only = passage(lexical_rank=1)
    both_again = passage(lexical_rank=2)
    both_again.chunk_id = both.chunk_id
    fused = reciprocal_rank_fusion([semantic_only, both], [lexical_only, both_again], k=60)
    assert fused[0].chunk_id == both.chunk_id
    assert fused[0].fused_score == pytest.approx(2 / 62)
    assert (fused[0].semantic_rank, fused[0].lexical_rank) == (2, 2)
    assert len(fused) == 3


def test_fusion_weights():
    semantic, lexical = passage(semantic_rank=1), passage(lexical_rank=1)
    fused = reciprocal_rank_fusion([semantic], [lexical], semantic_weight=0.5, lexical_weight=2)
    assert fused[0] is lexical


def test_context_respects_budget_limit_and_duplicates():
    a, copy, big, b, c = (
        passage("alpha"),
        passage("Alpha "),
        passage("big", token_count=95),
        passage("beta"),
        passage("gamma"),
    )
    assert assemble_context([a, copy, big, b, c], max_tokens=100, limit=2) == [a, b]


def test_sentence_reranker_finds_the_precise_sentence(embedder):
    broad = passage("Travel travel travel policy text. Hotels and trains.", similarity=0.4)
    exact = passage("Many other words come first. The hotel limit is 180 euros.", similarity=0.4)
    ranked = SentenceReranker(embedder).rerank("hotel limit euros", [broad, exact])
    assert ranked[0] is exact
    assert ranked[0].rerank_score > ranked[1].rerank_score


def test_cross_encoder_orders_by_model_score(monkeypatch):
    class Model:
        def rerank(self, query, documents):
            return [float(len(document)) for document in documents]

    reranker = CrossEncoderReranker("any")
    monkeypatch.setattr(reranker, "_load", lambda: Model())
    short, long = passage("a"), passage("abc")
    assert reranker.rerank("q", [short, long]) == [long, short]


@pytest.fixture
def library(admin, queue):
    admin.upload("leave.md", b"# Leave\n\nStaff receive 27 days of annual holiday each year.")
    admin.upload("travel.md", b"# Travel\n\nHotel bookings are limited to 180 euros per night.")
    admin.upload("errors.md", b"# Errors\n\nCode ERR-4417 means the payment gateway timed out.")
    queue.run()
    return AccessContext(UUID(admin.user_id), UUID(admin.organisation_id), Role.ADMIN)


@pytest.fixture
def store(library, embedder):
    return PostgresPassageStore(get_session_factory(), library, embedder.model_id)


def test_semantic_search_ranks_by_similarity(store, embedder):
    found = store.semantic(embedder.embed(["annual holiday days"]).vectors[0], 3)
    assert found[0].document_title == "Leave"
    assert [p.semantic_rank for p in found] == [1, 2, 3]
    assert found[0].similarity > found[1].similarity


def test_full_text_search_stems_and_needs_only_some_words(store, embedder):
    question = "Is there a limit when I am booking hotels in Paris?"
    found = store.lexical(question, embedder.embed([question]).vectors[0], 5)
    assert [p.document_title for p in found] == ["Travel"]


@pytest.mark.parametrize("query", ["a & b | !c", "':*", "the of and", "“quotes” (x", "\\"])
def test_full_text_search_survives_odd_input(store, embedder, query):
    store.lexical(query, embedder.embed([query]).vectors[0], 5)


def retriever(store, embedder, **settings) -> Retriever:
    return Retriever(store, embedder, NoReranker(), RagSettings(reranker="none", **settings))


def test_hybrid_uses_both_searches(store, embedder):
    found = retriever(store, embedder, similarity_threshold=0.1).retrieve("ERR-4417 payment")
    assert found.passages[0].document_title == "Errors"
    assert found.passages[0].semantic_rank == 1
    assert found.passages[0].lexical_rank == 1
    assert set(found.timings_ms) == {
        "embedding", "semantic", "lexical", "rerank", "assembly", "total",
    }  # fmt: skip


@pytest.mark.parametrize(
    ("mode", "missing"), [("semantic", "lexical_rank"), ("lexical", "semantic_rank")]
)
def test_single_modes_skip_the_other_search(store, embedder, mode, missing):
    found = retriever(store, embedder, mode=mode).retrieve("annual holiday days")
    assert found.passages
    assert all(getattr(p, missing) is None for p in found.passages)


def test_threshold_removes_weak_matches(store, embedder):
    assert (
        retriever(store, embedder, similarity_threshold=0.95).retrieve("holiday bonus").passages
        == []
    )


def test_top_k_limits_the_result(store, embedder):
    found = retriever(store, embedder, similarity_threshold=0, top_k=1).retrieve("days")
    assert len(found.passages) == 1


def test_vectors_from_another_model_are_ignored(library):
    other = PostgresPassageStore(get_session_factory(), library, "another-model")
    assert other.semantic([0.1] * 384, 5) == []


def test_access_lost_between_search_and_answer_drops_the_passage(store, embedder, monkeypatch):
    monkeypatch.setattr(store, "readable", lambda ids: set())
    assert retriever(store, embedder).retrieve("annual holiday days").passages == []


def test_few_permitted_rows_are_found_among_many(admin, outsider, queue, embedder, store):
    """The vector index must keep scanning past other tenants' closer rows."""
    lines = "\n\n".join(f"Annual holiday days, entry {n} for Globex staff." for n in range(300))
    for part in range(3):
        outsider.upload(f"big{part}.txt", f"Part {part}.\n\n{lines}".encode())
    queue.run()
    found = store.semantic(embedder.embed(["annual holiday days entry staff"]).vectors[0], 3)
    assert len(found) == 3
