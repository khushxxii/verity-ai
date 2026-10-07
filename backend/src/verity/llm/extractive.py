"""Answers by quoting documents, with no language model.

For development without an API key and for repeatable tests. It is a real, if limited, method: it
returns the sentences closest to the question, word for word, each with its true source. It cannot
combine facts or explain them. Production refuses this mode and the interface labels its answers.
"""

from collections.abc import Iterator

from verity.embeddings.base import Embedder
from verity.ingestion.chunking import sentence_spans
from verity.llm.base import AnswerRequest, Turn, Usage
from verity.retrieval.rerank import cosine, with_topic

# The ranking knows more than a single sentence does, so quotes come from the best passages only.
_MAX_PASSAGES = 3
_MAX_SENTENCES = 3
_MIN_WORDS = 4


class ExtractiveGenerator:
    provider = "extractive"
    model = "sentence-quotes"

    def __init__(self, embedder: Embedder):
        self._embedder = embedder

    def stream(self, request: AnswerRequest, usage: Usage) -> Iterator[str]:
        candidates: list[tuple[int, str]] = []
        contexts: list[str] = []
        seen: set[str] = set()
        for number, passage in enumerate(request.passages[:_MAX_PASSAGES], start=1):
            for start, end in sentence_spans(passage.content):
                sentence = " ".join(passage.content[start:end].split()).lstrip("-*• ")
                if len(sentence.split()) >= _MIN_WORDS and sentence not in seen:
                    seen.add(sentence)
                    candidates.append((number, sentence))
                    contexts.append(with_topic(passage.heading, sentence))
        if not candidates:
            yield "The retrieved passages do not contain a full sentence that answers this."
            return
        vectors = self._embedder.embed([request.question, *contexts]).vectors
        scored = sorted(
            ((cosine(vectors[0], vector), index) for index, vector in enumerate(vectors[1:])),
            reverse=True,
        )
        best_score = scored[0][0]
        chosen = [index for score, index in scored[:_MAX_SENTENCES] if score >= best_score * 0.8]
        for position, index in enumerate(chosen):
            number, sentence = candidates[index]
            yield ("\n\n" if position else "") + f"{sentence} [{number}]"

    def standalone_question(self, question: str, history: list[Turn], usage: Usage) -> str | None:
        return None
