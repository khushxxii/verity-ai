"""Second-stage ranking of the fused candidates."""

import threading
from typing import Any, Protocol

from verity.embeddings.base import Embedder
from verity.errors import ConfigurationError
from verity.ingestion.chunking import sentence_spans
from verity.retrieval.types import Passage
from verity.text import key_terms, term_coverage


class Reranker(Protocol):
    @property
    def name(self) -> str: ...

    def rerank(self, query: str, passages: list[Passage]) -> list[Passage]: ...


def _by_score(passages: list[Passage]) -> list[Passage]:
    return sorted(passages, key=lambda p: (-(p.rerank_score or 0.0), p.document_title, p.content))


class NoReranker:
    name = "none"

    def rerank(self, query: str, passages: list[Passage]) -> list[Passage]:
        return passages


# How much exact word matches add to a similarity score. Tuned on the development questions.
_TERM_BONUS = 0.1


class SentenceReranker:
    """Scores a passage by its best sentence, the passage as a whole, and exact word matches.

    A passage vector averages everything in it, which hides one sentence that answers the
    question exactly. This reuses the embedding model, so it needs no extra download.
    """

    name = "sentence"

    def __init__(self, embedder: Embedder):
        self._embedder = embedder

    def rerank(self, query: str, passages: list[Passage]) -> list[Passage]:
        if not passages:
            return passages
        sentences: list[str] = []
        owners: list[int] = []
        for index, passage in enumerate(passages):
            for start, end in sentence_spans(passage.content):
                sentences.append(with_topic(passage.heading, passage.content[start:end]))
                owners.append(index)
        vectors = self._embedder.embed([query, *sentences]).vectors
        best = [0.0] * len(passages)
        for owner, vector in zip(owners, vectors[1:], strict=True):
            best[owner] = max(best[owner], cosine(vectors[0], vector))
        terms = key_terms(query)
        for passage, sentence_score in zip(passages, best, strict=True):
            passage.rerank_score = (
                sentence_score + passage.similarity
            ) / 2 + _TERM_BONUS * term_coverage(terms, passage.searchable_text)
        return _by_score(passages)


def with_topic(heading: str | None, sentence: str) -> str:
    """A sentence with its nearest heading, because "It lasts 36 months" alone says little."""
    return f"{heading.rsplit(' > ', 1)[-1]}: {sentence}" if heading else sentence


class CrossEncoderReranker:
    """Reads question and passage together. Slower and usually the most accurate choice."""

    name = "cross_encoder"

    def __init__(self, model: str):
        self._model_name = model
        self._model: Any = None
        self._lock = threading.Lock()

    def _load(self) -> Any:
        with self._lock:
            if self._model is None:
                from fastembed.rerank.cross_encoder import TextCrossEncoder

                try:
                    self._model = TextCrossEncoder(self._model_name)
                except Exception as error:
                    raise ConfigurationError(
                        "The cross-encoder model could not be loaded. Allow a first download from "
                        "Hugging Face, or set RAG__RERANKER to sentence or none."
                    ) from error
            return self._model

    def rerank(self, query: str, passages: list[Passage]) -> list[Passage]:
        scores = self._load().rerank(query, [p.searchable_text for p in passages])
        for passage, score in zip(passages, scores, strict=True):
            passage.rerank_score = float(score)
        return _by_score(passages)


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    norm = (sum(x * x for x in a) * sum(y * y for y in b)) ** 0.5
    return dot / norm if norm else 0.0
