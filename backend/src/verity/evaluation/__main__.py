"""Command line entry point: `verity-eval` or `python -m verity.evaluation`."""

import argparse
import json
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

from verity.config import ChunkingSettings, get_settings
from verity.embeddings import get_embedder
from verity.errors import ConfigurationError
from verity.evaluation.dataset import DEFAULT_DATASET, load_dataset
from verity.evaluation.judge import Judge, ModelJudge, OverlapJudge
from verity.evaluation.report import render_report
from verity.evaluation.runner import (
    Variant,
    evaluate_generation,
    evaluate_retrieval,
    evaluate_threshold,
    indexed_corpus,
)
from verity.llm import get_generator
from verity.logs import configure_logging

_THRESHOLDS = [0.0, 0.2, 0.25, 0.3, 0.4, 0.5]


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate retrieval and answers.")
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--output", type=Path, default=DEFAULT_DATASET / "results")
    parser.add_argument(
        "--judge",
        choices=["overlap", "model"],
        default="overlap",
        help="model grades with LLM_MODEL and needs OPENAI_API_KEY",
    )
    args = parser.parse_args()

    settings = get_settings()
    configure_logging("WARNING", json_output=False)
    dataset = load_dataset(args.dataset)
    embedder = get_embedder()
    generator = get_generator()
    judge: Judge = OverlapJudge(embedder)
    if args.judge == "model":
        from verity.openai_client import create_openai_client

        judge = ModelJudge(create_openai_client(settings), settings.llm_model)

    def rag(**changes: object):  # type: ignore[no-untyped-def]
        return settings.rag.model_copy(update=changes)

    search_variants = [
        Variant("Full-text only", rag(mode="lexical", reranker="none")),
        Variant("Semantic only", rag(mode="semantic", reranker="none")),
        Variant(
            "Hybrid, equal weights",
            rag(mode="hybrid", reranker="none", semantic_weight=1.0, lexical_weight=1.0),
        ),
        Variant("Hybrid, default weights", rag(mode="hybrid", reranker="none")),
        Variant("Hybrid + sentence reranker", rag(mode="hybrid", reranker="sentence")),
        Variant("Hybrid + cross-encoder", rag(mode="hybrid", reranker="cross_encoder")),
    ]
    chunk_settings = [
        ChunkingSettings(strategy="recursive", chunk_size=60, chunk_overlap=15),
        ChunkingSettings(strategy="recursive", chunk_size=100, chunk_overlap=20),
        ChunkingSettings(strategy="recursive", chunk_size=200, chunk_overlap=40),
        ChunkingSettings(strategy="fixed", chunk_size=60, chunk_overlap=15),
        ChunkingSettings(strategy="fixed", chunk_size=200, chunk_overlap=40),
    ]
    chunk_variants = [
        Variant(
            f"{chunking.strategy}, {chunking.chunk_size} tokens, {chunking.chunk_overlap} overlap",
            settings.rag,
            chunking,
        )
        for chunking in chunk_settings
    ]

    skipped: dict[str, str] = {}
    search = []
    with indexed_corpus(dataset, settings.chunking, embedder) as corpus:
        for variant in search_variants:
            print(f"Retrieval: {variant.name}")
            try:
                search.append(evaluate_retrieval(corpus, dataset, variant))
            except ConfigurationError as error:
                skipped[variant.name] = error.message
        print("Threshold")
        thresholds = evaluate_threshold(corpus, dataset, settings.rag, _THRESHOLDS)
        print(f"Generation: {generator.provider}")
        generation = evaluate_generation(corpus, dataset, settings.rag, generator, judge)

    chunking_scores = []
    for variant in chunk_variants:
        print(f"Chunking: {variant.name}")
        with indexed_corpus(dataset, variant.chunking, embedder) as corpus:
            chunking_scores.append(evaluate_retrieval(corpus, dataset, variant))

    now = datetime.now(UTC)
    answerable = sum(question.answerable for question in dataset.questions)
    args.output.mkdir(parents=True, exist_ok=True)
    report = render_report(
        when=now,
        embedding_model=embedder.model_id,
        documents=len(dataset.documents),
        answerable=answerable,
        unanswerable=len(dataset.questions) - answerable,
        search=search,
        chunking=chunking_scores,
        thresholds=thresholds,
        active_threshold=settings.rag.similarity_threshold,
        generation=generation,
        skipped=skipped,
    )
    (args.output / "report.md").write_text(report, encoding="utf-8")
    raw = {
        "generated_at": now.isoformat(),
        "embedding_model": embedder.model_id,
        "rag_settings": settings.rag.model_dump(),
        "chunking_settings": settings.chunking.model_dump(),
        "search": [asdict(row) for row in search],
        "chunking": [asdict(row) for row in chunking_scores],
        "thresholds": [asdict(row) for row in thresholds],
        "generation": asdict(generation),
        "skipped": skipped,
    }
    (args.output / "results.json").write_text(
        json.dumps(raw, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(f"Wrote {args.output / 'report.md'}")


if __name__ == "__main__":
    main()
