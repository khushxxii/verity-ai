import math

import pytest

from fakes import ScriptedGenerator, WordEmbedder
from verity.config import ChunkingSettings, RagSettings
from verity.evaluation.dataset import Dataset, Evidence, Question, load_dataset
from verity.evaluation.judge import OverlapJudge
from verity.evaluation.metrics import ndcg_at_k, precision_at_k, recall_at_k, reciprocal_rank
from verity.evaluation.runner import (
    Variant,
    evaluate_generation,
    evaluate_retrieval,
    evaluate_threshold,
    indexed_corpus,
)

# Second passage holds evidence 0, fourth repeats it and adds evidence 1.
RANKING = [set(), {0}, set(), {0, 1}]


def test_precision_counts_positions():
    assert precision_at_k(RANKING, 1) == 0
    assert precision_at_k(RANKING, 4) == 0.5
    assert precision_at_k([{0}], 5) == 0.2


def test_recall_counts_each_evidence_once():
    assert recall_at_k(RANKING, 2, 3) == 0.5
    assert recall_at_k(RANKING, 2, 4) == 1
    assert recall_at_k([{0}, {0}], 2, 2) == 0.5


def test_reciprocal_rank():
    assert reciprocal_rank(RANKING) == 0.5
    assert reciprocal_rank([set(), set()]) == 0


def test_ndcg():
    assert ndcg_at_k([{0}, {1}], 2, 2) == pytest.approx(1)
    assert ndcg_at_k([{0, 1}], 2, 1) == pytest.approx(1)
    assert ndcg_at_k([set(), {0}], 1, 2) == pytest.approx(1 / math.log2(3))
    # Repeating the same evidence earns nothing.
    assert ndcg_at_k([{0}, {0}], 2, 2) < 1


def test_overlap_judge_separates_supported_from_invented():
    judge = OverlapJudge(WordEmbedder())
    passages = ["Staff receive 27 days of annual leave."]
    verdict = judge.assess(
        "How much annual leave?",
        "Staff receive 27 days of annual leave. [1] Pilots fly purple aircraft on Sundays. [1]",
        passages,
    )
    assert verdict.faithfulness == 0.5
    assert verdict.answer_relevance > 0.3


def test_shipped_dataset_is_consistent():
    dataset = load_dataset()  # also checks that each quote exists
    assert len({question.id for question in dataset.questions}) == len(dataset.questions) >= 70
    assert {question.split for question in dataset.questions} == {"development", "holdout"}


@pytest.mark.usefixtures("_environment")
def test_runner_scores_a_small_corpus_and_cleans_up(owner_engine):
    dataset = Dataset(
        documents={
            "leave.md": b"# Leave\n\nStaff receive 27 days of annual holiday.",
            "hotel.md": b"# Hotels\n\nThe nightly limit is 180 euros.",
        },
        questions=[
            Question(
                id="a",
                kind="direct",
                split="development",
                question="What is the nightly limit for hotels?",
                expected_answer="180 euros",
                key_facts=["180 euros"],
                evidence=[Evidence(document="hotel.md", quote="The nightly limit is 180 euros.")],
            ),
            Question(
                id="b",
                kind="unanswerable",
                split="holdout",
                question="Zebra xylophone quantum?",
                expected_answer="",
                key_facts=[],
                evidence=[],
            ),
        ],
    )
    embedder, rag = WordEmbedder(), RagSettings(reranker="none", similarity_threshold=0.2)
    with indexed_corpus(dataset, ChunkingSettings(), embedder) as corpus:
        scores = evaluate_retrieval(corpus, dataset, Variant("x", rag))
        assert scores.mrr == 1
        assert scores.recall[1] == 1
        kept = evaluate_threshold(corpus, dataset, rag, [0.0, 0.2, 1.0])
        assert [row.unanswerable_refused for row in kept] == [0, 1, 1]
        result = evaluate_generation(
            corpus, dataset, rag, ScriptedGenerator(), OverlapJudge(embedder)
        )
        assert result.key_facts_found == 1
        assert result.citation_correctness == 1
        assert result.unanswerable_refused == 1
    with owner_engine.connect() as connection:
        for table in ("organisations", "documents", "chunks"):
            count = connection.exec_driver_sql(f"SELECT count(*) FROM {table}").scalar()  # noqa: S608
            assert count == 0
