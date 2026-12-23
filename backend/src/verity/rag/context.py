from verity.retrieval.types import Passage


def assemble_context(passages: list[Passage], max_tokens: int, limit: int) -> list[Passage]:
    """Pick the passages for the model, best first, within the token budget.

    Identical text from two documents is included once. A passage that does not fit is skipped
    rather than cut, because a citation must refer to a whole stored chunk.
    """
    chosen: list[Passage] = []
    seen: set[str] = set()
    used = 0
    for passage in passages:
        if len(chosen) == limit:
            break
        fingerprint = " ".join(passage.content.split()).casefold()
        if fingerprint in seen or used + passage.token_count > max_tokens:
            continue
        seen.add(fingerprint)
        chosen.append(passage)
        used += passage.token_count
    return chosen
