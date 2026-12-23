from dataclasses import dataclass
from typing import Protocol
from uuid import UUID


@dataclass(slots=True)
class Passage:
    """A chunk found by retrieval, with the evidence for its rank."""

    chunk_id: UUID
    document_id: UUID
    collection_id: UUID
    document_title: str
    content: str
    similarity: float
    page_number: int | None = None
    heading: str | None = None
    token_count: int = 0
    injection_flag: bool = False
    semantic_rank: int | None = None
    lexical_rank: int | None = None
    fused_score: float = 0.0
    rerank_score: float | None = None

    @property
    def searchable_text(self) -> str:
        """The passage with its heading, which often holds the code or term being asked about."""
        return f"{self.heading}\n{self.content}" if self.heading else self.content


class PassageStore(Protocol):
    """Searches the passages one caller may read. Access rules belong to the implementation."""

    def semantic(self, vector: list[float], limit: int) -> list[Passage]: ...

    def lexical(self, query: str, vector: list[float], limit: int) -> list[Passage]: ...

    def readable(self, chunk_ids: list[UUID]) -> set[UUID]:
        """Of the given chunks, those the caller can read right now."""
        ...
