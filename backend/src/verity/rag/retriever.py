"""Stages 2 to 8 of the pipeline: from a standalone query to the passages for the model."""

import time
from dataclasses import dataclass, field

from verity.config import RagSettings
from verity.embeddings.base import Embedder
from verity.logs import get_logger
from verity.rag.context import assemble_context
from verity.retrieval.fusion import reciprocal_rank_fusion
from verity.retrieval.rerank import Reranker
from verity.retrieval.types import Passage, PassageStore
from verity.text import key_terms, term_coverage

logger = get_logger(__name__)

# A passage below the similarity threshold still counts when it holds nearly every key term.
# Embeddings are weak on codes and names, where the exact words are the evidence.
_LEXICAL_MATCH = 0.75


@dataclass(slots=True)
class Retrieval:
    query: str
    passages: list[Passage]
    candidates: int = 0
    embedding_tokens: int = 0
    timings_ms: dict[str, int] = field(default_factory=dict)


class Retriever:
    def __init__(
        self,
        store: PassageStore,
        embedder: Embedder,
        reranker: Reranker,
        settings: RagSettings,
    ):
        self._store = store
        self._embedder = embedder
        self._reranker = reranker
        self._settings = settings

    def retrieve(self, query: str) -> Retrieval:
        config = self._settings
        clock = _Clock()

        embedded = self._embedder.embed([query])
        vector = embedded.vectors[0]
        clock.mark("embedding")

        semantic = (
            self._store.semantic(vector, config.candidates) if config.mode != "lexical" else []
        )
        clock.mark("semantic")
        lexical = (
            self._store.lexical(query, vector, config.candidates)
            if config.mode != "semantic"
            else []
        )
        clock.mark("lexical")

        fused = reciprocal_rank_fusion(
            semantic,
            lexical,
            k=config.rrf_k,
            semantic_weight=config.semantic_weight,
            lexical_weight=config.lexical_weight,
        )
        relevant = self._relevant(query, fused)
        # Only the best candidates are reranked. The rest keep their fused order behind them.
        head = self._reranker.rerank(query, relevant[: config.rerank_candidates])
        ranked = head + relevant[config.rerank_candidates :]
        clock.mark("rerank")

        # Access may have changed since the search, and this check does not depend on the search
        # queries being right.
        readable = self._store.readable([passage.chunk_id for passage in ranked])
        permitted = [passage for passage in ranked if passage.chunk_id in readable]
        if len(permitted) != len(ranked):
            logger.warning("passages_dropped_by_access_check", count=len(ranked) - len(permitted))
        context = assemble_context(permitted, config.max_context_tokens, config.top_k)
        clock.mark("assembly")
        return Retrieval(query, context, len(fused), embedded.tokens, clock.finish())

    def _relevant(self, query: str, passages: list[Passage]) -> list[Passage]:
        terms = key_terms(query)
        # One ordinary word proves little, but one code such as HX-3307 does.
        distinctive = len(terms) >= 2 or any(c.isdigit() for term in terms for c in term)
        return [
            passage
            for passage in passages
            if passage.similarity >= self._settings.similarity_threshold
            or (distinctive and term_coverage(terms, passage.searchable_text) >= _LEXICAL_MATCH)
        ]


class _Clock:
    def __init__(self) -> None:
        self._start = self._last = time.perf_counter()
        self._timings: dict[str, int] = {}

    def mark(self, stage: str) -> None:
        now = time.perf_counter()
        self._timings[stage] = round((now - self._last) * 1000)
        self._last = now

    def finish(self) -> dict[str, int]:
        self._timings["total"] = elapsed_ms(self._start)
        return self._timings


def elapsed_ms(started: float) -> int:
    return round((time.perf_counter() - started) * 1000)
