from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Protocol

from verity.retrieval.types import Passage


class LLMError(Exception):
    """Generation failed. `message` is safe to show to a user."""

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


@dataclass(slots=True)
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    # Which model wrote the answer, when the generator can choose between several.
    model: str | None = None

    def add(self, other: "Usage") -> None:
        self.input_tokens += other.input_tokens
        self.output_tokens += other.output_tokens


@dataclass(frozen=True, slots=True)
class Turn:
    question: str
    answer: str


@dataclass(frozen=True, slots=True)
class AnswerRequest:
    question: str
    # Numbered from 1 in this order. Those numbers are the citation markers.
    passages: list[Passage]
    history: list[Turn] = field(default_factory=list)


class AnswerGenerator(Protocol):
    @property
    def provider(self) -> str: ...

    @property
    def model(self) -> str: ...

    def stream(self, request: AnswerRequest, usage: Usage) -> Iterator[str]:
        """Yield the answer in pieces and add what it cost to `usage`."""
        ...

    def standalone_question(self, question: str, history: list[Turn], usage: Usage) -> str | None:
        """Rewrite a follow-up so that it can be searched for alone, or None if unsupported."""
        ...
