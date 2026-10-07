"""Measures search latency and index recall on a large synthetic corpus.

    uv run python scripts/benchmark_retrieval.py --chunks 20000

The vectors form random clusters, as real passages about related topics do. The rows are added as
a temporary organisation, next to whatever the database holds, and removed at the end.
"""

import argparse
import time
from uuid import UUID, uuid4

import numpy as np
from sqlalchemy import create_engine, delete, insert, select, text

from verity.auth.context import AccessContext
from verity.config import EMBEDDING_DIMENSIONS, get_settings
from verity.db.models import (
    Chunk,
    Collection,
    Document,
    DocumentStatus,
    Organisation,
    Role,
)
from verity.db.session import get_session_factory, tenant_session
from verity.evaluation.metrics import percentile
from verity.retrieval.store import PostgresPassageStore

MODEL = "benchmark"
CHUNKS_PER_DOCUMENT = 50
# One document in this many is in the collection that the restricted reader can open.
RARE = 50
QUERIES = 60
LIMIT = 30
# Made-up words, so that each occurs in a realistic share of the passages.
WORDS = [f"word{number}" for number in range(5000)]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--chunks", type=int, default=20_000)
    count = parser.parse_args().chunks
    rng = np.random.default_rng(7)
    centres = rng.normal(size=(200, EMBEDDING_DIMENSIONS))
    organisation, everyone, rare = uuid4(), uuid4(), uuid4()
    try:
        fill(organisation, everyone, rare, count, centres, rng)
        admin = AccessContext(uuid4(), organisation, Role.ADMIN)
        queries = [sample(centres, rng) for _ in range(QUERIES)]
        print(f"{count:,} passages, {LIMIT} results per search, {QUERIES} searches\n")
        print(f"{'':<32}{'median ms':>10}{'p95 ms':>9}{'recall':>9}")
        for scope, collections in (("all documents", None), (f"1 in {RARE} documents", [rare])):
            store = PostgresPassageStore(get_session_factory(), admin, MODEL, collections)
            timings, recalls = [], []
            for vector in queries:
                started = time.perf_counter()
                found = store.semantic(vector, LIMIT)
                timings.append((time.perf_counter() - started) * 1000)
                exact = exact_search(organisation, vector, collections)
                recalls.append(len({p.chunk_id for p in found} & exact) / len(exact))
            show(f"By meaning, {scope}", timings, sum(recalls) / len(recalls))
            timings = []
            for vector in queries:
                words = " ".join(rng.choice(WORDS, 6))
                started = time.perf_counter()
                store.lexical(words, vector, LIMIT)
                timings.append((time.perf_counter() - started) * 1000)
            show(f"By words, {scope}", timings, None)
    finally:
        with tenant_session(organisation) as db:
            db.execute(delete(Document).where(Document.organisation_id == organisation))
            db.execute(delete(Organisation).where(Organisation.id == organisation))
            db.commit()


def fill(
    organisation: UUID,
    everyone: UUID,
    rare: UUID,
    count: int,
    centres: np.ndarray,
    rng: np.random.Generator,
) -> None:
    started = time.perf_counter()
    with tenant_session(organisation) as db:
        db.add(Organisation(id=organisation, name="Benchmark (temporary)"))
        db.flush()
        for collection, name in ((everyone, "Everyone"), (rare, "Rare")):
            db.add(Collection(id=collection, organisation_id=organisation, name=name))
        db.commit()
        for number in range(count // CHUNKS_PER_DOCUMENT):
            document = uuid4()
            db.execute(
                insert(Document).values(
                    id=document,
                    organisation_id=organisation,
                    collection_id=everyone if number % RARE else rare,
                    title=f"Document {number}",
                    filename=f"{number}.txt",
                    file_type="txt",
                    size_bytes=1,
                    content_sha256=str(document),
                    storage_key=str(document),
                    status=DocumentStatus.INDEXED,
                )
            )
            db.execute(
                insert(Chunk),
                [
                    chunk(organisation, document, i, centres, rng)
                    for i in range(CHUNKS_PER_DOCUMENT)
                ],
            )
            db.commit()
    # Autovacuum does this within a minute on a running system. Only the owner may ask for it.
    owner = create_engine(get_settings().migration_database_url or get_settings().database_url)
    with owner.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
        connection.execute(text("VACUUM ANALYZE documents, chunks"))
    print(f"Indexed in {time.perf_counter() - started:.0f} s")


def chunk(
    organisation: UUID, document: UUID, position: int, centres: np.ndarray, rng: np.random.Generator
) -> dict[str, object]:
    content = " ".join(rng.choice(WORDS, 150))
    return {
        "id": uuid4(),
        "organisation_id": organisation,
        "document_id": document,
        "position": position,
        "section_position": 0,
        "char_start": 0,
        "char_end": len(content),
        "content": content,
        "token_count": 200,
        "embedding_model": MODEL,
        "embedding": sample(centres, rng),
    }


def sample(centres: np.ndarray, rng: np.random.Generator) -> list[float]:
    vector = centres[rng.integers(len(centres))] + rng.normal(size=EMBEDDING_DIMENSIONS)
    return (vector / np.linalg.norm(vector)).tolist()


def exact_search(
    organisation: UUID, vector: list[float], collections: list[UUID] | None
) -> set[UUID]:
    """The true nearest neighbours, found by reading every row."""
    with tenant_session(organisation) as db:
        db.execute(text("SET LOCAL enable_indexscan = off"))
        query = (
            select(Chunk.id)
            .join(Document, Document.id == Chunk.document_id)
            .where(Chunk.embedding_model == MODEL)
            .order_by(Chunk.embedding.cosine_distance(vector))
            .limit(LIMIT)
        )
        if collections:
            query = query.where(Document.collection_id.in_(collections))
        return set(db.scalars(query))


def show(name: str, timings: list[float], recall: float | None) -> None:
    found = "" if recall is None else f"{recall:.1%}"
    print(f"{name:<32}{percentile(timings, 0.5):>10.1f}{percentile(timings, 0.95):>9.1f}{found:>9}")


if __name__ == "__main__":
    main()
