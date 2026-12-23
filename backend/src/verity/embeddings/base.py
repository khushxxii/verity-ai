from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True, slots=True)
class EmbeddingResult:
    vectors: list[list[float]]
    # Tokens billed by a remote provider. Zero for a local model.
    tokens: int = 0


class EmbeddingError(Exception):
    """The provider failed in a way that may succeed later."""


class Embedder(Protocol):
    @property
    def model_id(self) -> str:
        """Identifies the vector space. Stored with each chunk and matched at query time."""
        ...

    def embed(self, texts: list[str]) -> EmbeddingResult: ...
