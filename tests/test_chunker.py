"""Page chunking for parallel extraction of long policies (pure code)."""

import itertools

from policy_report import chunker
from policy_report.pdf_reader import Page, PdfDoc, Word


def _doc(words_per_page: list[int], texts: list[str] | None = None) -> PdfDoc:
    pages = []
    for i, n in enumerate(words_per_page):
        text = texts[i] if texts else " ".join(["word"] * n)
        ws = [Word("word", "word", 0, 0, 1, 1) for _ in range(n)]
        pages.append(Page(i + 1, text, 600, 800, ws))
    return PdfDoc("ab" * 32, "x.pdf", pages)


def test_every_page_covered_with_one_page_overlap():
    doc = _doc([1000] * 30)
    chunks = chunker.plan_chunks(doc, 8000)
    covered = {p for c in chunks for p in range(c.first_page, c.last_page + 1)}
    assert covered == set(range(1, 31))
    assert chunks[0].first_page == 1 and chunks[-1].last_page == 30
    for a, b in itertools.pairwise(chunks):
        assert b.first_page == a.last_page  # exactly one shared page
    assert all(c.words <= 8000 for c in chunks)
    assert [c.index for c in chunks] == list(range(len(chunks)))


def test_small_doc_is_one_chunk():
    chunks = chunker.plan_chunks(_doc([100] * 5), 8000)
    assert [(c.first_page, c.last_page) for c in chunks] == [(1, 5)]


def test_huge_single_pages_still_move_forward():
    chunks = chunker.plan_chunks(_doc([9000, 9000, 9000]), 8000)
    assert [(c.first_page, c.last_page) for c in chunks] == [(1, 1), (2, 2), (3, 3)]


def test_chunk_text_keeps_true_page_numbers():
    doc = _doc([10] * 6)
    c = chunker.plan_chunks(doc, 25)[1]
    text = chunker.chunk_text(doc, c)
    assert f'<page number="{c.first_page}">' in text
    assert '<page number="1">' not in text


def test_outline_finds_headings_once():
    texts = [
        "ACME POLICY\nSECTION I - PROPERTY\nWe cover your things.",
        "ACME POLICY\nExclusions\nWe do not cover flood or mold in the home.",
    ]
    out = chunker.outline(_doc([10, 10], texts))
    assert "p1: SECTION I - PROPERTY" in out
    assert "p2: Exclusions" in out
    assert out.count("ACME POLICY") == 1  # running header kept once
    assert "We cover" not in out
