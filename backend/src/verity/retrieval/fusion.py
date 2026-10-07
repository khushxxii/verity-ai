from uuid import UUID

from verity.retrieval.types import Passage


def reciprocal_rank_fusion(
    semantic: list[Passage],
    lexical: list[Passage],
    *,
    k: int = 60,
    semantic_weight: float = 1.0,
    lexical_weight: float = 1.0,
) -> list[Passage]:
    """Merge two rankings by position: score = sum of weight / (k + rank).

    Cosine similarity and ts_rank_cd are on unrelated scales, so their scores cannot be added.
    Ranks can. `k` softens the lead of the very first results.
    """
    merged: dict[UUID, Passage] = {}
    for passage in semantic:
        passage.fused_score = semantic_weight / (k + (passage.semantic_rank or 0))
        merged[passage.chunk_id] = passage
    for passage in lexical:
        score = lexical_weight / (k + (passage.lexical_rank or 0))
        if known := merged.get(passage.chunk_id):
            known.lexical_rank = passage.lexical_rank
            known.fused_score += score
        else:
            passage.fused_score = score
            merged[passage.chunk_id] = passage
    # Ties are broken by text, not by id, so that evaluation runs are repeatable.
    return sorted(merged.values(), key=lambda p: (-p.fused_score, p.document_title, p.content))
