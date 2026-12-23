"""Small lexical helpers shared by retrieval, citation checks and evaluation."""

import re

_WORD = re.compile(r"[^\W_]+(?:[-.'’][^\W_]+)*")
_STOP_WORDS = frozenset(
    """
    a about after all also am an and any are as at be been before being between both but by can
    could did do does doing for from get gets give had has have having he her here him his how i if
    in into is it its just like many may me might more most much must my need no nor not of on once
    only or other our ours out over per please she should so some such tell than that the their
    them then there these they this those through to too under until up us use used very was we
    were what when where which while who whom whose why will with would you your
    """.split()  # noqa: SIM905
)


def _stem(word: str) -> str:
    # Deliberately light: enough to match "expenses" with "expense" and "approved" with "approve".
    for suffix in ("ings", "ing", "edly", "ed", "es", "s", "ly", "e"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 4:
            return word[: -len(suffix)]
    return word


def key_terms(text: str) -> set[str]:
    """The distinct meaningful words of a text, lower-cased and lightly stemmed."""
    words = (match.group().lower().replace("’", "'") for match in _WORD.finditer(text))
    return {_stem(word) for word in words if word not in _STOP_WORDS}


def term_coverage(terms: set[str], text: str) -> float:
    """Share of `terms` that appear in `text`."""
    return len(terms & key_terms(text)) / len(terms) if terms else 0.0
