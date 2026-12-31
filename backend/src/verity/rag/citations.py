"""Citation extraction and validation.

The model only ever writes a number. Document names, pages and excerpts are looked up from the
passages that were retrieved, so a made-up reference has nothing to resolve to and is removed.
"""

import re
from collections.abc import Iterator
from dataclasses import dataclass

from verity.ingestion.chunking import sentence_spans
from verity.retrieval.types import Passage
from verity.text import key_terms, term_coverage

_MARKER_GROUP = re.compile(r"[ \t]*\[(\d{1,3}(?:\s*[,;]\s*\d{1,3})*)\]")
_IMAGE = re.compile(r"!\[([^\]]*)\]\([^)]*\)")
_LINK = re.compile(r"\[([^\]]+)\]\((?:[^()]|\([^()]*\))*\)")
_BARE_URL_TAG = re.compile(r"<(?:https?://|/?[a-zA-Z])[^>]*>")
_EXCERPT_SENTENCES = 2

# Some models, such as gpt-oss, cite as 【1】 or 【1†L2-L4】 whatever the prompt says, and write
# narrow spaces and unbreakable hyphens that keep "27 days" from matching the same words in a
# document.
_LENTICULAR = re.compile(r"【\s*(\d{1,3}(?:\s*[,;]\s*\d{1,3})*)\s*(?:†[^】]*)?】")
_PLAIN = str.maketrans({"\u00a0": " ", "\u2009": " ", "\u202f": " ", "\u2011": "-"})
_LONGEST_MARKER = 60


@dataclass(slots=True)
class Citation:
    marker: int
    # Share of the citing sentence's key terms found in the passage. The lowest value is kept
    # when a passage is cited more than once.
    support: float
    excerpt: tuple[int, int]


@dataclass(slots=True)
class ValidatedAnswer:
    text: str
    citations: dict[int, Citation]
    removed_markers: int


def plain_markers(pieces: Iterator[str]) -> Iterator[str]:
    """Rewrite citation marks and special spaces to the usual form while an answer is streaming."""
    held = ""
    for piece in pieces:
        held = _LENTICULAR.sub(r"[\1]", held + piece.translate(_PLAIN))
        # A mark can arrive in parts, so wait for its end, but not for ever.
        start = held.rfind("【")
        if start < 0 or "】" in held[start:] or len(held) - start > _LONGEST_MARKER:
            start = len(held)
        if start:
            yield held[:start]
            held = held[start:]
    if held:
        yield held


def validate_answer(raw: str, passages: list[Passage]) -> ValidatedAnswer:
    text = strip_active_content(raw)
    removed = 0

    def keep_known(match: re.Match[str]) -> str:
        nonlocal removed
        numbers = [int(number) for number in re.findall(r"\d+", match.group(1))]
        known = [number for number in dict.fromkeys(numbers) if 1 <= number <= len(passages)]
        removed += len(set(numbers)) - len(known)
        return " " + "".join(f"[{number}]" for number in known) if known else ""

    text = _MARKER_GROUP.sub(keep_known, text)
    # Adjacent groups such as "[1] [2]" read better without the gap.
    text = re.sub(r"(\[\d+\]) (?=\[\d+\])", r"\1", text).strip()

    citations: dict[int, Citation] = {}
    for claim, markers in claims(text):
        terms = key_terms(claim)
        for marker in markers:
            content = passages[marker - 1].content
            support = term_coverage(terms, passages[marker - 1].searchable_text)
            known_citation = citations.get(marker)
            if known_citation is None:
                citations[marker] = Citation(marker, support, best_excerpt(terms, content))
            else:
                known_citation.support = min(known_citation.support, support)
    return ValidatedAnswer(text, citations, removed)


def claims(text: str) -> list[tuple[str, list[int]]]:
    """Pair each cited statement with its markers. Statements without a marker are left out."""
    result: list[tuple[str, list[int]]] = []
    for line in text.splitlines():
        cursor = 0
        for match in re.finditer(r"(?:\s*\[\d+\])+", line):
            before = line[cursor : match.start()]
            spans = sentence_spans(before)
            statement = before[spans[-1][0] : spans[-1][1]] if spans else before
            cursor = match.end()
            markers = [int(number) for number in re.findall(r"\d+", match.group())]
            if key_terms(statement):
                result.append((statement.strip(), markers))
            elif result:
                # Only punctuation separates this marker from the last one: same statement.
                result[-1][1].extend(markers)
    return result


def best_excerpt(terms: set[str], content: str) -> tuple[int, int]:
    """Offsets of the short run of sentences that shares the most terms with the claim."""
    spans = sentence_spans(content)
    if not spans:
        return 0, len(content)
    best = spans[0]
    best_score = (-1.0, 0)
    for index in range(len(spans)):
        for last in range(index, min(index + _EXCERPT_SENTENCES, len(spans))):
            start, end = spans[index][0], spans[last][1]
            # Between equal matches, the shorter excerpt points more precisely.
            score = (term_coverage(terms, content[start:end]), start - end)
            if score > best_score:
                best, best_score = (start, end), score
    return best


def strip_active_content(text: str) -> str:
    """Remove links, images and HTML from an answer.

    A document could try to make the model write an image or link whose address carries private
    text to another server. Answers never need them, so they are removed whoever asked for them.
    """
    text = _IMAGE.sub(r"\1", text)
    text = _LINK.sub(r"\1", text)
    return _BARE_URL_TAG.sub("", text)
