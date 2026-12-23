from collections.abc import Generator
from contextlib import closing
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from verity.api import schemas
from verity.api.deps import Access, Config, Db, RedisClient, client_address
from verity.api.streaming import EventStreamResponse
from verity.llm import get_generator
from verity.rag.factory import build_pipeline, build_retriever
from verity.rag.pipeline import Delta
from verity.repositories import conversations as repository
from verity.services import conversations, demo, insights
from verity.services.conversations import (
    AnswerService,
    AskEvent,
    Failed,
    Finished,
    SourcesFound,
    Started,
)
from verity.services.rate_limit import check_rate_limit

router = APIRouter(tags=["assistant"])


@router.post(
    "/ask",
    response_class=StreamingResponse,
    responses={
        200: {
            "description": "Server-sent events: started, sources, delta (repeated), then "
            "finished or failed.",
            "content": {"text/event-stream": {}},
        }
    },
)
def ask(
    body: schemas.AskInput,
    request: Request,
    ctx: Access,
    db: Db,
    settings: Config,
    redis: RedisClient,
) -> EventStreamResponse:
    """Ask a question. Omit `conversation_id` to start a new conversation."""
    check_rate_limit(redis, "ask", str(ctx.user_id), settings.rate_limit_questions_per_minute, 60)
    if settings.demo.enabled:
        demo.check_question(redis, settings.demo, client_address(request))
    # Give the connection back before the answer is written.
    db.close()
    service = AnswerService(
        ctx, build_pipeline(ctx, body.collection_ids), get_generator(), settings
    )
    return EventStreamResponse(_encode_all(service.ask(body.question, body.conversation_id)))


def _encode_all(events: Generator[AskEvent]) -> Generator[str]:
    # Closing this generator closes the one inside it.
    with closing(events):
        for event in events:
            yield f"data: {_schema(event).model_dump_json()}\n\n"


def _schema(event: AskEvent) -> BaseModel:
    match event:
        case Started():
            return schemas.StartedEvent.model_validate(event)
        case SourcesFound():
            return schemas.SourcesEvent.model_validate(event)
        case Delta():
            return schemas.DeltaEvent.model_validate(event)
        case Finished():
            return schemas.FinishedEvent.model_validate(event)
        case Failed():
            return schemas.FailedEvent.model_validate(event)


@router.post("/search")
def search_passages(
    body: schemas.SearchInput, ctx: Access, db: Db, settings: Config, redis: RedisClient
) -> list[schemas.SearchResult]:
    """Retrieval without generation."""
    check_rate_limit(redis, "ask", str(ctx.user_id), settings.rate_limit_questions_per_minute, 60)
    db.close()
    found = build_retriever(ctx, body.collection_ids).retrieve(body.query)
    return [
        schemas.SearchResult(
            document_id=passage.document_id,
            document_title=passage.document_title,
            chunk_id=passage.chunk_id,
            page_number=passage.page_number,
            heading=passage.heading,
            content=passage.content,
            similarity=passage.similarity,
        )
        for passage in found.passages
    ]


@router.get("/suggested-questions")
def suggested_questions(ctx: Access, db: Db, settings: Config) -> list[str]:
    if settings.demo.enabled:
        return list(demo.QUESTIONS)
    return insights.suggested_questions(db, ctx)


@router.get("/conversations")
def list_conversations(
    ctx: Access,
    db: Db,
    q: Annotated[str | None, Query(max_length=200)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> schemas.ConversationPage:
    found, total = repository.search(db, ctx, q, limit, offset)
    return schemas.ConversationPage(
        items=[schemas.ConversationOut.model_validate(c) for c in found], total=total
    )


@router.get("/conversations/{conversation_id}")
def get_conversation(conversation_id: UUID, ctx: Access, db: Db) -> schemas.ConversationDetail:
    conversation = conversations.get(db, ctx, conversation_id)
    return schemas.ConversationDetail(
        **schemas.ConversationOut.model_validate(conversation).model_dump(),
        messages=[
            schemas.MessageOut.model_validate(view)
            for view in conversations.message_views(db, ctx, conversation.id)
        ],
    )


@router.patch("/conversations/{conversation_id}")
def rename_conversation(
    conversation_id: UUID, body: schemas.ConversationPatch, ctx: Access, db: Db
) -> schemas.ConversationOut:
    return schemas.ConversationOut.model_validate(
        conversations.rename(db, ctx, conversation_id, body.title)
    )


@router.delete("/conversations/{conversation_id}", status_code=204)
def delete_conversation(conversation_id: UUID, ctx: Access, db: Db) -> None:
    conversations.remove(db, ctx, conversation_id)
