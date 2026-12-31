"""Conversations, and answering a question from start to stored result."""

import time
from collections.abc import Generator
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from itertools import pairwise
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy.orm import Session

from verity.auth.context import AccessContext
from verity.config import Settings
from verity.db.models import (
    AnswerStatus,
    Conversation,
    Message,
    MessageRole,
    MessageSource,
    QueryMetric,
)
from verity.db.session import tenant_session
from verity.embeddings.base import EmbeddingError
from verity.errors import AppError, NotFoundError
from verity.llm.base import AnswerGenerator, LLMError, Turn
from verity.logs import get_logger
from verity.rag.citations import Citation
from verity.rag.pipeline import Answer, Delta, RagPipeline
from verity.rag.query import normalise_question
from verity.rag.retriever import Retrieval
from verity.repositories import conversations

logger = get_logger(__name__)

WITHHELD = (
    "This answer drew on a document you no longer have access to, so it is hidden. "
    "Ask again to get an answer from the documents you can read now."
)


@dataclass(frozen=True, slots=True)
class SourceView:
    """One source of an answer, as the current reader is allowed to see it."""

    marker: int
    cited: bool
    document_id: UUID | None
    document_title: str
    chunk_id: UUID | None
    page_number: int | None
    heading: str | None
    content: str | None
    excerpt_start: int
    excerpt_end: int
    support: float | None
    similarity: float | None
    available: bool


@dataclass(frozen=True, slots=True)
class MessageView:
    id: UUID
    role: MessageRole
    content: str
    created_at: datetime
    status: AnswerStatus | None = None
    trace: dict[str, Any] | None = None
    sources: tuple[SourceView, ...] = ()
    withheld: bool = False


def get(db: Session, ctx: AccessContext, conversation_id: UUID) -> Conversation:
    conversation = conversations.get(db, ctx, conversation_id)
    if conversation is None:
        raise NotFoundError("Conversation not found.")
    return conversation


def rename(db: Session, ctx: AccessContext, conversation_id: UUID, title: str) -> Conversation:
    conversation = get(db, ctx, conversation_id)
    conversation.title = title.strip()
    db.commit()
    return conversation


def remove(db: Session, ctx: AccessContext, conversation_id: UUID) -> None:
    db.delete(get(db, ctx, conversation_id))
    db.commit()


def message_views(db: Session, ctx: AccessContext, conversation_id: UUID) -> list[MessageView]:
    """Messages with their sources, filtered by what the reader can access today."""
    messages = conversations.messages(db, conversation_id)
    sources = [source for message in messages for source in message.sources]
    readable = conversations.readable_documents(
        db, ctx, {source.document_id for source in sources if source.document_id}
    )
    readable_ids = conversations.readable_collection_ids(db, ctx)
    chunks = conversations.chunks_by_id(
        db,
        {
            source.chunk_id
            for source in sources
            if source.chunk_id and source.document_id in readable
        },
    )

    def view(source: MessageSource) -> SourceView:
        document = readable.get(source.document_id) if source.document_id else None
        chunk = chunks.get(source.chunk_id) if source.chunk_id else None
        return SourceView(
            marker=source.marker,
            cited=source.cited,
            document_id=document.id if document else None,
            document_title=document.title if document else "Deleted document",
            chunk_id=chunk.id if chunk else None,
            page_number=chunk.page_number if chunk else None,
            heading=chunk.heading if chunk else None,
            content=chunk.content if chunk else None,
            excerpt_start=source.excerpt_start,
            excerpt_end=source.excerpt_end,
            support=source.support,
            similarity=source.similarity,
            available=chunk is not None,
        )

    views = []
    for message in messages:
        # The model saw every passage, cited or not, so any of them may have shaped the answer.
        # Once a document is deleted, the collection it was in still decides.
        withheld = any(
            source.document_id not in readable
            if source.document_id
            else source.collection_id not in readable_ids
            for source in message.sources
        )
        views.append(
            MessageView(
                id=message.id,
                role=message.role,
                content=WITHHELD if withheld else message.content,
                created_at=message.created_at,
                status=message.status,
                trace=message.trace,
                sources=() if withheld else tuple(view(source) for source in message.sources),
                withheld=withheld,
            )
        )
    return views


@dataclass(frozen=True, slots=True)
class Started:
    conversation_id: UUID
    title: str


@dataclass(frozen=True, slots=True)
class SourcesFound:
    sources: tuple[SourceView, ...]


@dataclass(frozen=True, slots=True)
class Finished:
    message: MessageView


@dataclass(frozen=True, slots=True)
class Failed:
    message: str


AskEvent = Started | SourcesFound | Delta | Finished | Failed


class AnswerService:
    """Runs one question through the pipeline and records the outcome.

    It opens its own short database sessions. The request's session would otherwise stay open,
    and hold a pooled connection, for as long as the model takes to write.
    """

    def __init__(
        self,
        ctx: AccessContext,
        pipeline: RagPipeline,
        generator: AnswerGenerator,
        settings: Settings,
    ):
        self._ctx = ctx
        self._pipeline = pipeline
        self._generator = generator
        self._settings = settings

    def ask(self, question: str, conversation_id: UUID | None) -> Generator[AskEvent]:
        """Store the question now, so that errors surface before a response has started."""
        question = normalise_question(question)
        with tenant_session(self._ctx.organisation_id) as db:
            if conversation_id is None:
                conversation = Conversation(
                    organisation_id=self._ctx.organisation_id,
                    user_id=self._ctx.user_id,
                    title=_title(question),
                )
                db.add(conversation)
                db.flush()
                history: list[Turn] = []
            else:
                found = conversations.get(db, self._ctx, conversation_id, lock=True)
                if found is None:
                    raise NotFoundError("Conversation not found.")
                conversation = found
                history = _history(message_views(db, self._ctx, conversation.id))
            db.add(
                Message(
                    organisation_id=self._ctx.organisation_id,
                    conversation_id=conversation.id,
                    position=conversations.next_position(db, conversation.id),
                    role=MessageRole.USER,
                    content=question,
                )
            )
            conversation.updated_at = datetime.now(UTC)
            db.commit()
        started = Started(conversation.id, conversation.title)
        return self._answer(started, question, history)

    def _answer(self, started: Started, question: str, history: list[Turn]) -> Generator[AskEvent]:
        clock = time.perf_counter()
        retrieval: Retrieval | None = None
        saved = False
        try:
            yield started
            for event in self._pipeline.run(question, history):
                match event:
                    case Retrieval():
                        retrieval = event
                        yield SourcesFound(_live_sources(event, {}))
                    case Delta():
                        yield event
                    case Answer():
                        view = self._save(started.conversation_id, event, clock)
                        saved = True
                        yield Finished(view)
        except GeneratorExit:
            # The reader closed the page or pressed stop.
            if not saved:
                self._save_failure(
                    started.conversation_id,
                    "This answer was stopped before it finished.",
                    retrieval,
                    clock,
                )
            raise
        except Exception as error:
            text = _failure_text(error)
            self._save_failure(started.conversation_id, text, retrieval, clock)
            yield Failed(text)

    def _save(self, conversation_id: UUID, answer: Answer, clock: float) -> MessageView:
        retrieval = answer.retrieval
        total_ms = round((time.perf_counter() - clock) * 1000)
        trace = {
            "provider": self._generator.provider,
            "model": answer.usage.model or self._generator.model,
            "searched_for": retrieval.query,
            "mode": self._settings.rag.mode,
            "reranker": self._settings.rag.reranker,
            "candidates": retrieval.candidates,
            "passages": len(retrieval.passages),
            "removed_citations": answer.removed_markers,
            "retrieval_ms": retrieval.timings_ms["total"],
            "generation_ms": answer.generation_ms,
            "total_ms": total_ms,
            "input_tokens": answer.usage.input_tokens,
            "output_tokens": answer.usage.output_tokens,
        }
        sources = _live_sources(retrieval, answer.citations)
        collection_ids = {
            marker: passage.collection_id
            for marker, passage in enumerate(retrieval.passages, start=1)
        }
        with tenant_session(self._ctx.organisation_id) as db:
            message = self._add_message(db, conversation_id, answer.text, answer.status, trace)
            db.add_all(
                MessageSource(
                    organisation_id=self._ctx.organisation_id,
                    message_id=message.id,
                    marker=source.marker,
                    chunk_id=source.chunk_id,
                    document_id=source.document_id,
                    collection_id=collection_ids[source.marker],
                    cited=source.cited,
                    support=source.support,
                    excerpt_start=source.excerpt_start,
                    excerpt_end=source.excerpt_end,
                    similarity=source.similarity,
                )
                for source in sources
            )
            db.add(self._metric(answer, total_ms))
            db.commit()
        logger.info(
            "question_answered",
            conversation_id=str(conversation_id),
            status=answer.status,
            passages=len(retrieval.passages),
            citations=len(answer.citations),
            removed_citations=answer.removed_markers,
            flagged_passages=sum(passage.injection_flag for passage in retrieval.passages),
            retrieval_ms=retrieval.timings_ms["total"],
            generation_ms=answer.generation_ms,
            total_ms=total_ms,
        )
        return MessageView(
            message.id,
            MessageRole.ASSISTANT,
            answer.text,
            message.created_at,
            answer.status,
            trace,
            sources,
        )

    def _save_failure(
        self, conversation_id: UUID, text: str, retrieval: Retrieval | None, clock: float
    ) -> None:
        with tenant_session(self._ctx.organisation_id) as db:
            if conversations.get(db, self._ctx, conversation_id) is None:
                return  # deleted while the answer was being written
            self._add_message(db, conversation_id, text, AnswerStatus.FAILED, None)
            db.add(
                QueryMetric(
                    organisation_id=self._ctx.organisation_id,
                    user_id=self._ctx.user_id,
                    status=AnswerStatus.FAILED,
                    passages_retrieved=len(retrieval.passages) if retrieval else 0,
                    citations=0,
                    retrieval_ms=retrieval.timings_ms["total"] if retrieval else 0,
                    generation_ms=0,
                    total_ms=round((time.perf_counter() - clock) * 1000),
                    provider=self._generator.provider,
                    model=self._generator.model,
                )
            )
            db.commit()

    def _add_message(
        self,
        db: Session,
        conversation_id: UUID,
        content: str,
        status: AnswerStatus,
        trace: dict[str, Any] | None,
    ) -> Message:
        conversation = conversations.get(db, self._ctx, conversation_id, lock=True)
        if conversation is None:
            raise NotFoundError("The conversation was deleted.")
        message = Message(
            id=uuid4(),
            organisation_id=self._ctx.organisation_id,
            conversation_id=conversation_id,
            position=conversations.next_position(db, conversation_id),
            role=MessageRole.ASSISTANT,
            content=content,
            status=status,
            trace=trace,
            created_at=datetime.now(UTC),
        )
        db.add(message)
        conversation.updated_at = datetime.now(UTC)
        db.flush()
        return message

    def _metric(self, answer: Answer, total_ms: int) -> QueryMetric:
        settings = self._settings
        cost = (
            answer.usage.input_tokens * settings.llm_input_cost_per_mtok
            + answer.usage.output_tokens * settings.llm_output_cost_per_mtok
            + answer.retrieval.embedding_tokens * settings.embedding_cost_per_mtok
        ) / 1_000_000
        return QueryMetric(
            organisation_id=self._ctx.organisation_id,
            user_id=self._ctx.user_id,
            status=answer.status,
            passages_retrieved=len(answer.retrieval.passages),
            citations=len(answer.citations),
            retrieval_ms=answer.retrieval.timings_ms["total"],
            generation_ms=answer.generation_ms,
            total_ms=total_ms,
            input_tokens=answer.usage.input_tokens,
            output_tokens=answer.usage.output_tokens,
            embedding_tokens=answer.retrieval.embedding_tokens,
            cost_usd=Decimal(str(round(cost, 6))),
            provider=self._generator.provider,
            model=answer.usage.model or self._generator.model,
        )


def _failure_text(error: Exception) -> str:
    if isinstance(error, LLMError | AppError):
        return error.message
    if isinstance(error, EmbeddingError):
        return "The search service is unavailable right now. Try again shortly."
    logger.exception("answer_failed")
    return "Something went wrong while answering. Try again."


def _title(question: str) -> str:
    if len(question) <= 80:
        return question
    return question[:80].rsplit(" ", 1)[0] + "…"


def _history(views: list[MessageView]) -> list[Turn]:
    """Completed question and answer pairs. Withheld and failed answers never reach the model."""
    turns = []
    for question, answer in pairwise(views):
        if (
            question.role is MessageRole.USER
            and answer.role is MessageRole.ASSISTANT
            and answer.status is not AnswerStatus.FAILED
            and not answer.withheld
        ):
            turns.append(Turn(question.content, answer.content))
    return turns


def _live_sources(retrieval: Retrieval, citations: dict[int, Citation]) -> tuple[SourceView, ...]:
    sources = []
    for marker, passage in enumerate(retrieval.passages, start=1):
        citation = citations.get(marker)
        start, end = citation.excerpt if citation else (0, 0)
        sources.append(
            SourceView(
                marker=marker,
                cited=citation is not None,
                document_id=passage.document_id,
                document_title=passage.document_title,
                chunk_id=passage.chunk_id,
                page_number=passage.page_number,
                heading=passage.heading,
                content=passage.content,
                excerpt_start=start,
                excerpt_end=end,
                support=citation.support if citation else None,
                similarity=passage.similarity,
                available=True,
            )
        )
    return tuple(sources)
