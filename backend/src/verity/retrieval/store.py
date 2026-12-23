"""PostgreSQL implementation of passage search.

Both searches filter on organisation and collection access inside the SQL. A passage the caller
may not read is never fetched, so it cannot affect ranking, reach the model or appear in a trace.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any
from uuid import UUID

from sqlalchemy import Float, Select, Text, Uuid, cast, column, func, select, text
from sqlalchemy.dialects.postgresql import TSQUERY
from sqlalchemy.orm import Session, sessionmaker

from verity.auth.context import AccessContext, readable_collections
from verity.db.models import Chunk, Document
from verity.db.session import bind_tenant
from verity.retrieval.types import Passage


class PostgresPassageStore:
    def __init__(
        self,
        sessions: sessionmaker[Session],
        ctx: AccessContext,
        embedding_model: str,
        collection_ids: list[UUID] | None = None,
    ):
        self._sessions = sessions
        self._ctx = ctx
        self._embedding_model = embedding_model
        self._collection_ids = collection_ids

    @contextmanager
    def _session(self) -> Iterator[Session]:
        # One short transaction per search, so that no connection is held while the model writes.
        with self._sessions() as session:
            bind_tenant(session, self._ctx.organisation_id)
            yield session

    def _permitted(self, query: Select[*tuple[Any, ...]]) -> Select[*tuple[Any, ...]]:
        query = query.join(Document, Document.id == Chunk.document_id).where(
            Chunk.organisation_id == self._ctx.organisation_id,
            Document.collection_id.in_(readable_collections(self._ctx)),
        )
        if self._collection_ids:
            # Narrows the search. It cannot widen it, because both conditions must hold.
            query = query.where(Document.collection_id.in_(self._collection_ids))
        return query

    def _passages(self, vector: list[float]) -> Select[*tuple[Any, ...]]:
        similarity = (1 - Chunk.embedding.cosine_distance(vector)).label("similarity")
        return self._permitted(
            select(Chunk, Document.title, Document.collection_id, similarity).select_from(Chunk)
        ).where(Chunk.embedding_model == self._embedding_model)

    def semantic(self, vector: list[float], limit: int) -> list[Passage]:
        query = (
            self._passages(vector).order_by(Chunk.embedding.cosine_distance(vector)).limit(limit)
        )
        with self._session() as session:
            # The index scan returns nearest neighbours before the access filter runs. Iterative
            # scan keeps going until enough permitted rows are found, so a user with access to
            # little of a large index still gets full results.
            session.execute(text("SET LOCAL hnsw.iterative_scan = 'strict_order'"))
            session.execute(
                text("SELECT set_config('hnsw.ef_search', :value, true)"),
                {"value": str(min(max(limit * 2, 40), 1000))},
            )
            rows = session.execute(query).all()
        return [_to_passage(row, semantic_rank=rank) for rank, row in enumerate(rows, start=1)]

    def lexical(self, query: str, vector: list[float], limit: int) -> list[Passage]:
        # plainto_tsquery joins terms with AND, which rejects most natural questions because no
        # passage holds every word. OR keeps them, and ts_rank_cd still favours fuller matches.
        # The input was already normalised to quoted lexemes, so the replacement is safe.
        all_terms = cast(func.plainto_tsquery("english", query), Text)
        any_term = cast(func.replace(all_terms, " & ", " | "), TSQUERY)
        # A database function, because under row-level security a plain `@@` cannot use its index.
        # It is limited to the current organisation, and access is still checked here.
        match = func.match_chunks(any_term, self._embedding_model).table_valued(
            column("chunk_id", Uuid), column("score", Float), name="match"
        )
        # The best passages are picked first, so that text and vectors are read only for those.
        best = (
            self._permitted(
                select(Chunk.id, match.c.score)
                .select_from(match)
                .join(Chunk, Chunk.id == match.c.chunk_id)
            )
            .order_by(match.c.score.desc(), Document.title, Chunk.position)
            .limit(limit)
            .subquery()
        )
        statement = (
            self._passages(vector)
            .join(best, best.c.id == Chunk.id)
            .order_by(best.c.score.desc(), Document.title, Chunk.position)
        )
        with self._session() as session:
            rows = session.execute(statement).all()
        return [_to_passage(row, lexical_rank=rank) for rank, row in enumerate(rows, start=1)]

    def readable(self, chunk_ids: list[UUID]) -> set[UUID]:
        query = self._permitted(select(Chunk.id).select_from(Chunk)).where(Chunk.id.in_(chunk_ids))
        with self._session() as session:
            return set(session.scalars(query))


def _to_passage(
    row: Any, *, semantic_rank: int | None = None, lexical_rank: int | None = None
) -> Passage:
    chunk: Chunk = row.Chunk
    return Passage(
        chunk_id=chunk.id,
        document_id=chunk.document_id,
        collection_id=row.collection_id,
        document_title=row.title,
        content=chunk.content,
        similarity=float(row.similarity),
        page_number=chunk.page_number,
        heading=chunk.heading,
        token_count=chunk.token_count,
        injection_flag=chunk.injection_flag,
        semantic_rank=semantic_rank,
        lexical_rank=lexical_rank,
    )
