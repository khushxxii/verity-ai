"""Cleaning applied to extracted text before it is chunked."""

import re
import unicodedata
from collections import Counter

from verity.ingestion.parsers import Section

_MIN_PAGES_FOR_REPEATS = 4


def clean_text(text: str) -> str:
    # Drops lone surrogates, which some PDFs produce and PostgreSQL rejects.
    text = text.encode("utf-8", "ignore").decode("utf-8")
    text = unicodedata.normalize("NFC", text).replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("\u00ad", "").replace("\u00a0", " ")
    text = "".join(c for c in text if c in "\n\t" or unicodedata.category(c) not in ("Cc", "Cf"))
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r" ?\n ?", "\n", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def unwrap_lines(text: str) -> str:
    """Undo the line wrapping of a PDF page, keeping lines that look like headings or lists."""
    text = re.sub(r"(?<=[a-z])-\n(?=[a-z])", "", text)
    return re.sub(r"(?<=[^\n.:;!?])\n(?=[a-z(])", " ", text)


def remove_repeated_lines(pages: list[str]) -> list[str]:
    """Remove running headers and footers: edge lines found on most pages.

    Digits are ignored in the comparison so that "Page 3 of 9" matches "Page 4 of 9".
    """
    if len(pages) < _MIN_PAGES_FOR_REPEATS:
        return pages

    def key(line: str) -> str:
        return re.sub(r"\d+", "#", line.strip().lower())

    split = [page.split("\n") for page in pages]
    counts = Counter(
        candidate
        for lines in split
        for candidate in {key(line) for line in lines[:2] + lines[-2:] if line.strip()}
    )
    repeated = {line for line, count in counts.items() if count > len(pages) * 0.6}

    cleaned = []
    for lines in split:
        last = len(lines) - 2
        kept = [
            line
            for index, line in enumerate(lines)
            if not ((index < 2 or index >= last) and key(line) in repeated)
        ]
        # A page made only of repeated lines is content, such as a set of identical forms.
        cleaned.append("\n".join(kept if any(kept) else lines).strip())
    return cleaned


def preprocess(sections: list[Section]) -> list[Section]:
    texts = [clean_text(section.text) for section in sections]
    if sections and sections[0].page_number is not None:
        texts = [unwrap_lines(text) for text in remove_repeated_lines(texts)]
    return [
        Section(text=text, page_number=section.page_number, heading=section.heading)
        for section, text in zip(sections, texts, strict=True)
        if text
    ]
