"""The question-answering pipeline.

It knows nothing about HTTP, sessions or the database. Everything it needs is passed in, so it
runs the same way from the API, the evaluation script and unit tests with fakes.

 1. normalise the question and resolve follow-ups      rag.query
 2. embed the query                                    embeddings
 3. semantic retrieval, permission filter in SQL       retrieval.store
 4. full-text retrieval, permission filter in SQL      retrieval.store
 5. reciprocal rank fusion                             retrieval.fusion
 6. relevance threshold and optional reranking         retrieval.rerank
 7. permission check repeated on the final passages    retrieval.store
 8. context assembly                                   rag.context
 9. generation                                         llm
10. citation extraction and validation                 rag.citations
11. delivery as a stream of events                     this module
"""

import time
from collections.abc import Iterator
from dataclasses import dataclass

from verity.config import RagSettings
from verity.db.models import AnswerStatus
from verity.llm.base import AnswerGenerator, AnswerRequest, Turn, Usage
from verity.rag.citations import Citation, plain_markers, validate_answer
from verity.rag.query import normalise_question, search_query
from verity.rag.retriever import Retrieval, Retriever, elapsed_ms

NO_EVIDENCE_ANSWER = (
    "I could not find anything in the documents you have access to that answers this. "
    "Try different wording, or check that the right document has been uploaded and indexed."
)


@dataclass(slots=True)
class Answer:
    text: str
    status: AnswerStatus
    retrieval: Retrieval
    citations: dict[int, Citation]
    removed_markers: int
    usage: Usage
    generation_ms: int


@dataclass(frozen=True, slots=True)
class Delta:
    text: str


PipelineEvent = Retrieval | Delta | Answer


class RagPipeline:
    def __init__(
        self,
        retriever: Retriever,
        generator: AnswerGenerator,
        settings: RagSettings,
    ):
        self._retriever = retriever
        self._generator = generator
        self._settings = settings

    def run(self, question: str, history: list[Turn] | None = None) -> Iterator[PipelineEvent]:
        """Yield one `Retrieval`, any number of `Delta`s, then one `Answer`."""
        limit = self._settings.history_turns
        history = (history or [])[-limit:] if limit else []
        usage = Usage()
        started = time.perf_counter()
        question = normalise_question(question)
        query = search_query(question, history, self._generator, usage)
        rewrite_ms = elapsed_ms(started)

        retrieval = self._retriever.retrieve(query)
        retrieval.timings_ms["query"] = rewrite_ms
        yield retrieval

        if not retrieval.passages:
            yield Delta(NO_EVIDENCE_ANSWER)
            yield Answer(
                NO_EVIDENCE_ANSWER, AnswerStatus.NO_EVIDENCE, retrieval, {}, 0, usage, rewrite_ms
            )
            return

        started = time.perf_counter()
        pieces: list[str] = []
        request = AnswerRequest(question, retrieval.passages, history)
        for piece in plain_markers(self._generator.stream(request, usage)):
            pieces.append(piece)
            yield Delta(piece)

        validated = validate_answer("".join(pieces), retrieval.passages)
        # An answer without a single valid citation is not presented as grounded.
        status = AnswerStatus.ANSWERED if validated.citations else AnswerStatus.UNSUPPORTED
        yield Answer(
            validated.text,
            status,
            retrieval,
            validated.citations,
            validated.removed_markers,
            usage,
            rewrite_ms + elapsed_ms(started),
        )
