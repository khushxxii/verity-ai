"""Test doubles for the parts that need a model. Everything else in the tests is real."""

import hashlib
import math
from collections.abc import Iterator

from verity.config import EMBEDDING_DIMENSIONS
from verity.embeddings.base import EmbeddingResult
from verity.llm.base import AnswerRequest, Turn, Usage
from verity.text import key_terms


class WordEmbedder:
    """Deterministic vectors where texts that share words are close together."""

    model_id = "test:words"

    def __init__(self) -> None:
        self.calls: list[list[str]] = []

    def embed(self, texts: list[str]) -> EmbeddingResult:
        self.calls.append(texts)
        return EmbeddingResult([self._vector(text) for text in texts], tokens=len(texts))

    @staticmethod
    def _vector(text: str) -> list[float]:
        vector = [0.0] * EMBEDDING_DIMENSIONS
        for term in key_terms(text) or {"empty"}:
            digest = hashlib.sha256(term.encode()).digest()
            vector[int.from_bytes(digest[:4], "big") % EMBEDDING_DIMENSIONS] += 1.0
        norm = math.sqrt(sum(value * value for value in vector))
        return [value / norm for value in vector]


class ScriptedGenerator:
    """Returns a fixed reply, or quotes the first passage, and records what it was given."""

    provider = "scripted"
    model = "scripted-1"

    def __init__(self) -> None:
        self.reply: str | None = None
        self.error: Exception | None = None
        self.requests: list[AnswerRequest] = []

    def stream(self, request: AnswerRequest, usage: Usage) -> Iterator[str]:
        self.requests.append(request)
        if self.error:
            raise self.error
        usage.add(Usage(1000, 100))
        reply = self.reply
        if reply is None:
            reply = f"{request.passages[0].content.splitlines()[0]} [1]"
        for start in range(0, len(reply), 12):
            yield reply[start : start + 12]

    def standalone_question(self, question: str, history: list[Turn], usage: Usage) -> str | None:
        return None
