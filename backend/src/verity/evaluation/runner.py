"""Runs the evaluation through the same ingestion, search and generation code as the product."""

import io
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import UUID, uuid4

from sqlalchemy import delete, select

from verity.auth.context import AccessContext
from verity.config import ChunkingSettings, RagSettings, get_settings
from verity.db.models import (
    AnswerStatus,
    Chunk,
    Collection,
    Document,
    DocumentSection,
    IngestionJob,
    JobStatus,
    Organisation,
    Role,
)
from verity.db.session import get_session_factory, tenant_session
from verity.embeddings.base import Embedder
from verity.evaluation.dataset import Dataset, Question
from verity.evaluation.judge import Judge
from verity.evaluation.metrics import (
    mean,
    ndcg_at_k,
    percentile,
    precision_at_k,
    recall_at_k,
    reciprocal_rank,
)
from verity.ingestion.parsers import ParserLimits
from verity.ingestion.pipeline import IngestionPipeline
from verity.llm.base import AnswerGenerator
from verity.rag.factory import get_reranker
from verity.rag.pipeline import Answer, RagPipeline
from verity.rag.retriever import Retriever
from verity.retrieval.store import PostgresPassageStore
from verity.retrieval.types import Passage
from verity.storage import LocalStorage

CUTOFFS = (1, 3, 5)
_DEPTH = 10


@dataclass(frozen=True, slots=True)
class Variant:
    name: str
    rag: RagSettings
    chunking: ChunkingSettings = field(default_factory=ChunkingSettings)


@dataclass(slots=True)
class RetrievalScores:
    variant: str
    chunks: int
    precision: dict[int, float]
    recall: dict[int, float]
    ndcg: dict[int, float]
    mrr: float
    median_ms: float
    by_kind: dict[str, float]  # MRR for each kind of question
    by_split: dict[str, float]  # MRR for each split
    # Per question, so that a surprising average can be traced.
    first_hit: dict[str, int | None] = field(default_factory=dict)


@dataclass(slots=True)
class ThresholdScores:
    threshold: float
    answerable_kept: float
    unanswerable_refused: float


@dataclass(slots=True)
class GenerationScores:
    generator: str
    judge: str
    questions: int
    faithfulness: float
    answer_relevance: float
    context_relevance: float
    citation_correctness: float
    key_facts_found: float
    answered: float
    unanswerable_refused: float
    failures: list[dict[str, str]] = field(default_factory=list)


class Corpus:
    """The dataset indexed as a temporary organisation, isolated like any other tenant."""

    def __init__(self, ctx: AccessContext, names: dict[UUID, str], embedder: Embedder):
        self.ctx = ctx
        self.embedder = embedder
        self._names = names
        with tenant_session(ctx.organisation_id) as db:
            sections = {
                (section.document_id, section.position): section.content
                for section in db.scalars(select(DocumentSection))
            }
            self._chunks = [
                (
                    chunk.id,
                    names[chunk.document_id],
                    sections[(chunk.document_id, chunk.section_position)],
                    chunk.char_start,
                    chunk.char_end,
                )
                for chunk in db.scalars(select(Chunk))
            ]
        self.size = len(self._chunks)

    def retriever(self, rag: RagSettings) -> Retriever:
        store = PostgresPassageStore(get_session_factory(), self.ctx, self.embedder.model_id)
        # No query cache here, because it would hide the cost of embedding.
        return Retriever(store, self.embedder, get_reranker(rag.reranker), rag)

    def relevance(self, question: Question) -> dict[UUID, set[int]]:
        """Which evidence items each chunk holds. More than half of a quote counts."""
        found: dict[UUID, set[int]] = {}
        for index, evidence in enumerate(question.evidence):
            matched = False
            for chunk_id, document, section, start, end in self._chunks:
                if document != evidence.document:
                    continue
                at = section.find(evidence.quote)
                if at < 0:
                    continue
                overlap = min(end, at + len(evidence.quote)) - max(start, at)
                if overlap > len(evidence.quote) / 2:
                    found.setdefault(chunk_id, set()).add(index)
                    matched = True
            if not matched:
                raise ValueError(f"{question.id}: no chunk holds the evidence {evidence.quote!r}")
        return found


@contextmanager
def indexed_corpus(
    dataset: Dataset, chunking: ChunkingSettings, embedder: Embedder
) -> Iterator[Corpus]:
    organisation_id, collection_id = uuid4(), uuid4()
    names: dict[UUID, str] = {}
    settings = get_settings()
    with TemporaryDirectory() as directory:
        storage = LocalStorage(Path(directory))
        ingestion = IngestionPipeline(
            get_session_factory(),
            storage,
            embedder,
            chunking,
            ParserLimits(settings.max_document_pages, settings.max_document_characters),
        )
        try:
            with tenant_session(organisation_id) as db:
                db.add(Organisation(id=organisation_id, name="Evaluation (temporary)"))
                db.flush()
                db.add(Collection(id=collection_id, organisation_id=organisation_id, name="Corpus"))
                db.commit()
            for name, content in dataset.documents.items():
                _ingest(ingestion, storage, organisation_id, collection_id, name, content, names)
            ctx = AccessContext(uuid4(), organisation_id, Role.ADMIN)
            yield Corpus(ctx, names, embedder)
        finally:
            with tenant_session(organisation_id) as db:
                db.execute(delete(Document).where(Document.organisation_id == organisation_id))
                db.execute(delete(Organisation).where(Organisation.id == organisation_id))
                db.commit()


def _ingest(
    ingestion: IngestionPipeline,
    storage: LocalStorage,
    organisation_id: UUID,
    collection_id: UUID,
    name: str,
    content: bytes,
    names: dict[UUID, str],
) -> None:
    stem, _, extension = name.rpartition(".")
    document_id, job_id = uuid4(), uuid4()
    key = f"{document_id}.{extension}"
    storage.save(key, io.BytesIO(content))
    with tenant_session(organisation_id) as db:
        db.add(
            Document(
                id=document_id,
                organisation_id=organisation_id,
                collection_id=collection_id,
                title=stem.replace("-", " "),
                filename=name,
                file_type=extension,
                size_bytes=len(content),
                content_sha256=str(document_id),
                storage_key=key,
                current_job_id=job_id,
            )
        )
        db.flush()
        db.add(IngestionJob(id=job_id, organisation_id=organisation_id, document_id=document_id))
        db.commit()
    names[document_id] = name
    if ingestion.run(organisation_id, job_id) is not JobStatus.SUCCEEDED:
        raise RuntimeError(f"{name} could not be indexed")


def evaluate_retrieval(corpus: Corpus, dataset: Dataset, variant: Variant) -> RetrievalScores:
    # The threshold and context budget are lifted, so this measures ranking and nothing else.
    settings = variant.rag.model_copy(
        update={"similarity_threshold": 0.0, "top_k": _DEPTH, "max_context_tokens": 100_000}
    )
    retriever = corpus.retriever(settings)
    retriever.retrieve("warm up")  # loads models outside the timing
    questions = [question for question in dataset.questions if question.answerable]
    rankings: list[tuple[Question, list[set[int]]]] = []
    timings = []
    for question in questions:
        relevant = corpus.relevance(question)
        started = time.perf_counter()
        passages = retriever.retrieve(question.question).passages
        timings.append((time.perf_counter() - started) * 1000)
        rankings.append((question, [relevant.get(p.chunk_id, set()) for p in passages]))

    kinds = sorted({question.kind for question in questions})
    return RetrievalScores(
        variant=variant.name,
        chunks=corpus.size,
        precision={k: mean([precision_at_k(r, k) for _, r in rankings]) for k in CUTOFFS},
        recall={
            k: mean([recall_at_k(r, len(q.evidence), k) for q, r in rankings]) for k in CUTOFFS
        },
        ndcg={k: mean([ndcg_at_k(r, len(q.evidence), k) for q, r in rankings]) for k in CUTOFFS},
        mrr=mean([reciprocal_rank(r) for _, r in rankings]),
        median_ms=percentile(timings, 0.5),
        by_kind={
            kind: mean([reciprocal_rank(r) for q, r in rankings if q.kind == kind])
            for kind in kinds
        },
        by_split={
            split: mean([reciprocal_rank(r) for q, r in rankings if q.split == split])
            for split in ("development", "holdout")
        },
        first_hit={
            q.id: next((rank for rank, found in enumerate(r, start=1) if found), None)
            for q, r in rankings
        },
    )


def evaluate_threshold(
    corpus: Corpus, dataset: Dataset, rag: RagSettings, thresholds: list[float]
) -> list[ThresholdScores]:
    """How the cut-off trades lost answers against questions that should be refused."""
    results = []
    for threshold in thresholds:
        retriever = corpus.retriever(rag.model_copy(update={"similarity_threshold": threshold}))
        kept, refused = [], []
        for question in dataset.questions:
            passages = retriever.retrieve(question.question).passages
            if question.answerable:
                relevant = corpus.relevance(question)
                kept.append(float(any(p.chunk_id in relevant for p in passages)))
            else:
                refused.append(float(not passages))
        results.append(ThresholdScores(threshold, mean(kept), mean(refused)))
    return results


def evaluate_generation(
    corpus: Corpus,
    dataset: Dataset,
    rag: RagSettings,
    generator: AnswerGenerator,
    judge: Judge,
) -> GenerationScores:
    pipeline = RagPipeline(corpus.retriever(rag), generator, rag)
    faithfulness, relevance, context, citations, facts = [], [], [], [], []
    answered, refused = [], []
    failures: list[dict[str, str]] = []
    for question in dataset.questions:
        answer = _final(pipeline, question.question)
        passages = answer.retrieval.passages
        if not question.answerable:
            # Refusing means giving no answer that claims to be backed by a source.
            refused.append(float(answer.status is not AnswerStatus.ANSWERED))
            continue
        answered.append(float(answer.status is AnswerStatus.ANSWERED))
        relevant = corpus.relevance(question)
        context.append(mean([float(p.chunk_id in relevant) for p in passages]))
        citations.append(_citation_correctness(answer, passages, relevant))
        found = mean(
            [float(fact.casefold() in answer.text.casefold()) for fact in question.key_facts]
        )
        facts.append(found)
        if answer.status is AnswerStatus.ANSWERED:
            verdict = judge.assess(
                question.question, answer.text, [passage.content for passage in passages]
            )
            faithfulness.append(verdict.faithfulness)
            relevance.append(verdict.answer_relevance)
        if found < 1:
            failures.append(
                {
                    "id": question.id,
                    "question": question.question,
                    "expected": question.expected_answer,
                    "answer": answer.text,
                }
            )
    return GenerationScores(
        generator=f"{generator.provider} ({generator.model})",
        judge=judge.name,
        questions=len(dataset.questions),
        faithfulness=mean(faithfulness),
        answer_relevance=mean(relevance),
        context_relevance=mean(context),
        citation_correctness=mean(citations),
        key_facts_found=mean(facts),
        answered=mean(answered),
        unanswerable_refused=mean(refused),
        failures=failures,
    )


def _final(pipeline: RagPipeline, question: str) -> Answer:
    *_, last = pipeline.run(question)
    assert isinstance(last, Answer)
    return last


def _citation_correctness(
    answer: Answer, passages: list[Passage], relevant: dict[UUID, set[int]]
) -> float:
    """Share of cited passages that hold labelled evidence. No citation scores zero."""
    cited = [passages[marker - 1].chunk_id for marker in answer.citations]
    return mean([float(chunk_id in relevant) for chunk_id in cited])
