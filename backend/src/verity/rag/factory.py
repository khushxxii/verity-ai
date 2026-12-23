from functools import lru_cache
from uuid import UUID

from verity.auth.context import AccessContext
from verity.config import RagSettings, get_settings
from verity.db.session import get_session_factory
from verity.embeddings import get_embedder
from verity.embeddings.cache import CachedQueryEmbedder
from verity.llm import get_generator
from verity.rag.pipeline import RagPipeline
from verity.rag.retriever import Retriever
from verity.redis_client import get_redis
from verity.retrieval.rerank import (
    CrossEncoderReranker,
    NoReranker,
    Reranker,
    SentenceReranker,
)
from verity.retrieval.store import PostgresPassageStore


@lru_cache
def get_reranker(name: str) -> Reranker:
    match name:
        case "sentence":
            return SentenceReranker(get_embedder())
        case "cross_encoder":
            return CrossEncoderReranker(get_settings().rag.cross_encoder_model)
        case _:
            return NoReranker()


def build_retriever(
    ctx: AccessContext,
    collection_ids: list[UUID] | None = None,
    settings: RagSettings | None = None,
) -> Retriever:
    """Wire retrieval for one caller. The caller's permissions are fixed in the store."""
    settings = settings or get_settings().rag
    embedder = get_embedder()
    return Retriever(
        store=PostgresPassageStore(get_session_factory(), ctx, embedder.model_id, collection_ids),
        embedder=CachedQueryEmbedder(embedder, get_redis()),
        reranker=get_reranker(settings.reranker),
        settings=settings,
    )


def build_pipeline(
    ctx: AccessContext,
    collection_ids: list[UUID] | None = None,
    settings: RagSettings | None = None,
) -> RagPipeline:
    settings = settings or get_settings().rag
    return RagPipeline(build_retriever(ctx, collection_ids, settings), get_generator(), settings)
