from itertools import pairwise

import pytest
from pydantic import ValidationError

from verity.config import ChunkingSettings
from verity.ingestion.chunking import chunk_sections, sentence_spans
from verity.ingestion.parsers import Section
from verity.ingestion.tokens import count_tokens

PARAGRAPH = " ".join(f"Sentence number {n} talks about topic {n}." for n in range(12))
TEXT = "\n\n".join([PARAGRAPH] * 4)


@pytest.fixture(params=["recursive", "fixed"])
def settings(request):
    return ChunkingSettings(strategy=request.param, chunk_size=80, chunk_overlap=20)


def test_chunks_are_exact_slices_within_the_limit(settings):
    chunks = chunk_sections([Section(TEXT, page_number=3)], settings)
    assert len(chunks) > 3
    for chunk in chunks:
        assert TEXT[chunk.char_start : chunk.char_end] == chunk.text
        assert chunk.token_count <= settings.chunk_size
        assert chunk.page_number == 3


def test_every_word_is_covered(settings):
    chunks = chunk_sections([Section(TEXT)], settings)
    covered = set()
    for chunk in chunks:
        covered.update(range(chunk.char_start, chunk.char_end))
    missed = {TEXT[i] for i in range(len(TEXT)) if i not in covered}
    assert missed <= {" ", "\n"}


def test_neighbours_overlap(settings):
    chunks = chunk_sections([Section(PARAGRAPH)], settings)
    for left, right in pairwise(chunks):
        assert right.char_start < left.char_end
        assert right.char_start > left.char_start


def test_no_overlap_when_disabled():
    settings = ChunkingSettings(chunk_size=80, chunk_overlap=0)
    chunks = chunk_sections([Section(PARAGRAPH)], settings)
    for left, right in pairwise(chunks):
        assert right.char_start >= left.char_end


def test_recursive_breaks_between_sentences():
    settings = ChunkingSettings(chunk_size=80, chunk_overlap=0)
    for chunk in chunk_sections([Section(TEXT)], settings):
        assert chunk.text.startswith("Sentence")
        assert chunk.text.endswith(".")


def test_one_huge_sentence_is_still_split():
    text = "word " * 500
    chunks = chunk_sections([Section(text)], ChunkingSettings(chunk_size=50, chunk_overlap=10))
    assert all(chunk.token_count <= 50 for chunk in chunks)
    assert len(chunks) > 10


def test_pages_are_never_merged():
    chunks = chunk_sections(
        [Section("Short one.", page_number=1), Section("Short two.", page_number=2)],
        ChunkingSettings(),
    )
    assert [(c.page_number, c.section_position) for c in chunks] == [(1, 0), (2, 1)]


def test_short_text_is_one_chunk():
    chunks = chunk_sections([Section("Just this.")], ChunkingSettings())
    assert [c.text for c in chunks] == ["Just this."]


def test_overlap_must_be_smaller_than_half():
    with pytest.raises(ValidationError):
        ChunkingSettings(chunk_size=100, chunk_overlap=60)


def test_sentence_spans():
    text = 'It costs 3.50 today. "Really?" Yes.\nNew line'
    assert [text[a:b] for a, b in sentence_spans(text)] == [
        "It costs 3.50 today.",
        '"Really?',
        "Yes.",
        "New line",
    ]


def test_token_estimate():
    assert count_tokens("") == 0
    assert count_tokens("a cat, sat") == 4
    assert count_tokens("internationalisation") == 4
