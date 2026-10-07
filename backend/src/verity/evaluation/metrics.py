"""Ranking metrics.

Each retrieved passage is described by the set of evidence items it contains, by index. A question
may need several items. Overlapping chunks can hold the same item twice, so an item is credited
only once in recall and NDCG. Otherwise more overlap would look like better retrieval.
"""

import math
from collections.abc import Sequence

Ranking = Sequence[set[int]]


def precision_at_k(ranking: Ranking, k: int) -> float:
    """Share of the first k positions that hold a relevant passage."""
    return sum(1 for found in ranking[:k] if found) / k


def recall_at_k(ranking: Ranking, evidence_count: int, k: int) -> float:
    """Share of the evidence items found in the first k passages."""
    return len(set().union(*ranking[:k])) / evidence_count


def reciprocal_rank(ranking: Ranking) -> float:
    """1 / position of the first relevant passage, or 0."""
    return next((1 / rank for rank, found in enumerate(ranking, start=1) if found), 0.0)


def ndcg_at_k(ranking: Ranking, evidence_count: int, k: int) -> float:
    """Discounted gain of newly found evidence, divided by the best possible value."""
    seen: set[int] = set()
    gain = 0.0
    for rank, found in enumerate(ranking[:k], start=1):
        gain += len(found - seen) / math.log2(rank + 1)
        seen |= found
    # One passage can hold several items, so the ideal places all of them first. That is
    # reachable only when a single chunk holds them, which makes this a strict bound.
    ideal = max(
        sum(1 / math.log2(rank + 1) for rank in range(1, min(evidence_count, k) + 1)),
        gain,
    )
    return gain / ideal


def mean(values: Sequence[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def percentile(values: Sequence[float], share: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, math.ceil(share * len(ordered)) - 1)] if ordered else 0.0
