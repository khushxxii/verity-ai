"""Text extraction. Each parser returns sections: a page for PDFs, a heading's text otherwise."""

import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from typing import BinaryIO

import docx
from docx.document import Document as DocxDocument
from docx.table import Table
from docx.text.paragraph import Paragraph
from pypdf import PdfReader
from pypdf.errors import PyPdfError

from verity.ingestion.errors import IngestionError


@dataclass(slots=True)
class Section:
    text: str
    page_number: int | None = None
    heading: str | None = None


@dataclass(slots=True)
class ParsedDocument:
    sections: list[Section] = field(default_factory=list)
    page_count: int | None = None
    author: str | None = None


@dataclass(frozen=True, slots=True)
class ParserLimits:
    max_pages: int
    max_characters: int


def parse_document(file: BinaryIO, file_type: str, limits: ParserLimits) -> ParsedDocument:
    parsed = _PARSERS[file_type](file, limits)
    if sum(len(section.text) for section in parsed.sections) > limits.max_characters:
        raise IngestionError(
            "too_much_text", "The document holds too much text to index. Split it and try again."
        )
    return parsed


def _parse_pdf(file: BinaryIO, limits: ParserLimits) -> ParsedDocument:
    try:
        reader = PdfReader(file)
        # Many PDFs are encrypted with an empty password only to restrict printing.
        if reader.is_encrypted and not reader.decrypt(""):
            raise IngestionError(
                "encrypted", "The PDF is password protected. Remove the password and try again."
            )
        page_count = len(reader.pages)
        if page_count > limits.max_pages:
            raise IngestionError(
                "too_many_pages",
                f"The PDF has {page_count} pages. The limit is {limits.max_pages}.",
            )
        sections: list[Section] = []
        characters = 0
        for number, page in enumerate(reader.pages, start=1):
            text = page.extract_text() or ""
            characters += len(text)
            # Checked per page so that a hostile file cannot exhaust memory first.
            if characters > limits.max_characters:
                raise IngestionError(
                    "too_much_text",
                    "The document holds too much text to index. Split it and try again.",
                )
            sections.append(Section(text=text, page_number=number))
        metadata = reader.metadata
        author = metadata.author if metadata else None
    except IngestionError:
        raise
    except (PyPdfError, ValueError, KeyError, TypeError, AttributeError, RecursionError) as error:
        # pypdf raises assorted built-in errors on malformed files.
        raise IngestionError(
            "unreadable", "The PDF is damaged and could not be read. Export it again and retry."
        ) from error
    if not any(section.text.strip() for section in sections):
        raise IngestionError(
            "no_text",
            "No text was found. The PDF looks like a scan, so run text recognition (OCR) first.",
        )
    return ParsedDocument(sections, page_count=page_count, author=_clean_author(author))


def _parse_docx(file: BinaryIO, _limits: ParserLimits) -> ParsedDocument:
    try:
        document = docx.Document(file)
    except Exception as error:  # python-docx raises many unrelated types on malformed input
        raise IngestionError(
            "unreadable", "The Word document is damaged and could not be read."
        ) from error
    builder = _SectionBuilder()
    for block in _docx_blocks(document):
        if isinstance(block, Table):
            rows = []
            for row in block.rows:
                cells = [" ".join(cell.text.split()) for cell in row.cells]
                rows.append(" | ".join(cells))
            builder.add("\n".join(rows))
            continue
        style = (block.style.name or "") if block.style else ""
        match = re.fullmatch(r"Heading (\d)", style)
        if match or style == "Title":
            builder.start(block.text, level=int(match.group(1)) if match else 0)
        else:
            builder.add(block.text)
    return ParsedDocument(
        builder.finish(), author=_clean_author(document.core_properties.author or None)
    )


def _docx_blocks(document: DocxDocument) -> Iterator[Paragraph | Table]:
    yield from document.iter_inner_content()


def _parse_markdown(file: BinaryIO, _limits: ParserLimits) -> ParsedDocument:
    builder = _SectionBuilder()
    in_code = False
    for line in file.read().decode("utf-8-sig").splitlines():
        if line.lstrip().startswith(("```", "~~~")):
            in_code = not in_code
        match = None if in_code else re.fullmatch(r"(#{1,6})\s+(.+?)\s*#*\s*", line)
        if match:
            builder.start(match.group(2), level=len(match.group(1)))
        else:
            builder.add(line, separator="\n")
    return ParsedDocument(builder.finish())


def _parse_text(file: BinaryIO, _limits: ParserLimits) -> ParsedDocument:
    return ParsedDocument([Section(text=file.read().decode("utf-8-sig"))])


class _SectionBuilder:
    """Groups blocks under headings and records each heading's full path."""

    def __init__(self) -> None:
        self._sections: list[Section] = []
        self._path: list[tuple[int, str]] = []
        self._current = Section(text="")

    def start(self, heading: str, level: int) -> None:
        heading = " ".join(heading.split())
        if not heading:
            return
        self._path = [entry for entry in self._path if entry[0] < level]
        self._path.append((level, heading))
        self._flush()
        self._current = Section(text="", heading=" > ".join(name for _, name in self._path)[:500])

    def add(self, text: str, separator: str = "\n\n") -> None:
        self._current.text += (separator if self._current.text else "") + text

    def finish(self) -> list[Section]:
        self._flush()
        return self._sections

    def _flush(self) -> None:
        if self._current.text.strip():
            self._sections.append(self._current)


def _clean_author(author: str | None) -> str | None:
    cleaned = "".join(c for c in author or "" if c.isprintable()).strip()
    return cleaned[:300] or None


_PARSERS: dict[str, Callable[[BinaryIO, ParserLimits], ParsedDocument]] = {
    "pdf": _parse_pdf,
    "docx": _parse_docx,
    "md": _parse_markdown,
    "txt": _parse_text,
}
