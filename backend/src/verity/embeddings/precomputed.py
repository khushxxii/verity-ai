"""Known passages with their vectors, so that a demo's sample documents are not embedded again for
every guest. On a very small server that takes half a minute each time.
"""

import hashlib
import json
from pathlib import Path

from verity.embeddings.base import Embedder, EmbeddingResult


class PrecomputedEmbedder:
    """Answers from a file and passes everything it does not know to the real model."""

    def __init__(self, inner: Embedder, path: Path):
        self._inner = inner
        stored = json.loads(path.read_text())
        # Vectors of another model would be silently wrong.
        self._vectors: dict[str, list[float]] = (
            stored["vectors"] if stored["model"] == inner.model_id else {}
        )

    @property
    def model_id(self) -> str:
        return self._inner.model_id

    def embed(self, texts: list[str]) -> EmbeddingResult:
        known = [self._vectors.get(_key(text)) for text in texts]
        missing = [text for text, vector in zip(texts, known, strict=True) if vector is None]
        result = self._inner.embed(missing) if missing else EmbeddingResult([])
        fresh = iter(result.vectors)
        return EmbeddingResult([vector or next(fresh) for vector in known], result.tokens)


class RecordingEmbedder:
    """Remembers what it embeds, to write the file that `PrecomputedEmbedder` reads."""

    def __init__(self, inner: Embedder):
        self._inner = inner
        self._vectors: dict[str, list[float]] = {}

    @property
    def model_id(self) -> str:
        return self._inner.model_id

    def embed(self, texts: list[str]) -> EmbeddingResult:
        result = self._inner.embed(texts)
        self._vectors.update(zip(map(_key, texts), result.vectors, strict=True))
        return result

    def save(self, path: Path) -> None:
        path.write_text(json.dumps({"model": self.model_id, "vectors": self._vectors}))


def _key(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()
