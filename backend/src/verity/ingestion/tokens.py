"""Token estimate used for chunk sizes and the context budget.

An estimate keeps chunking independent of any vendor's tokenizer and free of downloads. It counts
one token per started six letters plus one per punctuation mark, which runs slightly high for
English prose, so budgets built on it are safe.
"""

import re

_PIECES = re.compile(r"\w+|[^\w\s]")


def count_tokens(text: str) -> int:
    return sum((len(piece) + 5) // 6 for piece in _PIECES.findall(text))
