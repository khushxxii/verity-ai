"""Splits sections into passages.

A chunk is always an exact slice of its section, and never crosses a page. That is what makes
page numbers in citations correct and lets the viewer highlight the passage by offset.
"""

import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass

from verity.config import ChunkingSettings
from verity.ingestion.parsers import Section
from verity.ingestion.tokens import count_tokens

_PARAGRAPH_BREAK = re.compile(r"\n\s*\n")
# A sentence ends at ., ! or ? before whitespace and a capital, digit or opening mark, or at a
# line break. Abbreviations sometimes split early, which costs little because units are repacked.
_SENTENCE_BREAK = re.compile(r"(?<=[.!?])[\"')\]]*\s+(?=[\"'(\[]?[A-Z0-9])|\n+")
_WORD = re.compile(r"\S+")


@dataclass(frozen=True, slots=True)
class Span:
    start: int
    end: int
    tokens: int
    starts_paragraph: bool = False


@dataclass(frozen=True, slots=True)
class TextChunk:
    text: str
    section_position: int
    char_start: int
    char_end: int
    token_count: int
    page_number: int | None
    heading: str | None


def chunk_sections(sections: list[Section], settings: ChunkingSettings) -> list[TextChunk]:
    split = _STRATEGIES[settings.strategy]
    return [
        TextChunk(
            text=section.text[span.start : span.end],
            section_position=position,
            char_start=span.start,
            char_end=span.end,
            token_count=span.tokens,
            page_number=section.page_number,
            heading=section.heading,
        )
        for position, section in enumerate(sections)
        for span in split(section.text, settings)
    ]


def sentence_spans(text: str) -> list[tuple[int, int]]:
    """Offsets of the sentences in `text`. Also used to pick citation excerpts."""
    return [(start, end) for start, end in _slices(text, 0, len(text), _SENTENCE_BREAK)]


def split_recursive(text: str, settings: ChunkingSettings) -> list[Span]:
    """Pack whole sentences up to the size limit, preferring to break between paragraphs."""
    units = list(_units(text, settings.chunk_size))
    return _pack(text, units, settings.chunk_size, settings.chunk_overlap, by_paragraph=True)


def split_fixed(text: str, settings: ChunkingSettings) -> list[Span]:
    """Plain sliding window over words. Kept as a baseline for the evaluation."""
    units = [_span(text, m.start(), m.end()) for m in _WORD.finditer(text)]
    return _pack(text, units, settings.chunk_size, settings.chunk_overlap, by_paragraph=False)


def _span(text: str, start: int, end: int, *, starts_paragraph: bool = False) -> Span:
    return Span(start, end, count_tokens(text[start:end]), starts_paragraph)


def _slices(
    text: str, start: int, end: int, separator: re.Pattern[str]
) -> Iterator[tuple[int, int]]:
    cursor = start
    for match in separator.finditer(text, start, end):
        if text[cursor : match.start()].strip():
            yield cursor, match.start()
        cursor = match.end()
    if text[cursor:end].strip():
        yield cursor, end


def _units(text: str, limit: int) -> Iterator[Span]:
    for paragraph_start, paragraph_end in _slices(text, 0, len(text), _PARAGRAPH_BREAK):
        first = True
        for start, end in _slices(text, paragraph_start, paragraph_end, _SENTENCE_BREAK):
            sentence = _span(text, start, end, starts_paragraph=first)
            first = False
            if sentence.tokens <= limit:
                yield sentence
            else:
                # A single sentence over the limit, usually a table or a list without stops.
                yield from (
                    _span(text, m.start(), m.end()) for m in _WORD.finditer(text, start, end)
                )


def _pack(
    text: str, units: list[Span], limit: int, overlap: int, *, by_paragraph: bool
) -> list[Span]:
    chunks: list[Span] = []
    current: list[Span] = []
    size = 0
    carried = 0  # units at the front of `current` repeated from the previous chunk

    def flush() -> None:
        chunks.append(_span(text, current[0].start, current[-1].end))

    for unit in units:
        full = size + unit.tokens > limit
        # Ending at a paragraph is worth a chunk that is slightly short of the limit.
        tidy_end = by_paragraph and unit.starts_paragraph and size >= limit * 0.75
        if len(current) > carried and (full or tidy_end):
            flush()
            tail: list[Span] = []
            tail_size = 0
            for previous in reversed(current):
                if tail_size + previous.tokens > overlap:
                    break
                tail.insert(0, previous)
                tail_size += previous.tokens
            current, size, carried = tail, tail_size, len(tail)
        # The carried text must not push the new unit over the limit.
        while carried and size + unit.tokens > limit:
            size -= current.pop(0).tokens
            carried -= 1
        current.append(unit)
        size += unit.tokens
    if len(current) > carried:
        flush()
    return chunks


_STRATEGIES: dict[str, Callable[[str, ChunkingSettings], list[Span]]] = {
    "recursive": split_recursive,
    "fixed": split_fixed,
}
