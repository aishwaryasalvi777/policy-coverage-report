"""Split a long policy into page chunks for parallel extraction (pure code, no AI).

Why: one Opus call over a 70-page policy takes 10-20 minutes. Several smaller calls run at the
same time finish in roughly the time of one chunk. Chunks follow page boundaries (so page
numbers stay true for the verifier) and overlap by one page, so a rule that starts at the bottom
of one page and ends at the top of the next is seen whole by at least one chunk. Every chunk also
gets an outline of the whole policy's headings, so a cross-reference such as "the exclusions in
Section I" still makes sense to a chunk that cannot see Section I.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .pdf_reader import Page, PdfDoc

_HEADING_WORD = re.compile(
    r"^(section|part|coverage|exclusions?|conditions|definitions)\b", re.IGNORECASE
)
OUTLINE_MAX_LINES = 200


@dataclass(frozen=True)
class Chunk:
    index: int  # 0-based
    first_page: int  # 1-based, inclusive
    last_page: int  # 1-based, inclusive
    words: int

    @property
    def key(self) -> str:
        return f"chunk{self.index}:{self.first_page}-{self.last_page}"


def page_words(page: Page) -> int:
    return len(page.words)


def plan_chunks(doc: PdfDoc, target_words: int, overlap_pages: int = 1) -> list[Chunk]:
    """Greedy page chunks of about target_words each, neighbours sharing overlap_pages pages.

    Every page lands in at least one chunk. A single page bigger than the target is a chunk on
    its own (and is not repeated as overlap, so the plan always moves forward).
    """
    n = len(doc.pages)
    if n == 0:
        return []
    counts = [page_words(p) for p in doc.pages]
    chunks: list[Chunk] = []
    start = 0
    while True:
        end, words = start, counts[start]
        while words < target_words and end + 1 < n:
            end += 1
            words += counts[end]
        chunks.append(Chunk(len(chunks), start + 1, end + 1, words))
        if end == n - 1:
            return chunks
        start = max(end + 1 - overlap_pages, start + 1)


def outline(doc: PdfDoc) -> str:
    """Section headings of the whole policy with their page numbers, found by simple rules:
    short lines that are mostly capitals, or start with Section/Part/Coverage/Exclusions/..."""
    lines: list[str] = []
    seen: set[str] = set()
    for p in doc.pages:
        for raw in p.text.splitlines():
            line = " ".join(raw.split())
            words = line.split()
            if not 1 <= len(words) <= 10 or len(line) < 4:
                continue
            letters = [c for c in line if c.isalpha()]
            if len(letters) < 4:
                continue
            caps = sum(c.isupper() for c in letters) / len(letters)
            if caps < 0.8 and not _HEADING_WORD.match(line):
                continue
            norm = line.lower()
            if norm in seen:  # running headers repeat on every page
                continue
            seen.add(norm)
            lines.append(f"p{p.number}: {line}")
            if len(lines) >= OUTLINE_MAX_LINES:
                return "\n".join(lines)
    return "\n".join(lines)


def chunk_text(doc: PdfDoc, chunk: Chunk) -> str:
    """The same page tagging as PdfDoc.tagged_text(), for this chunk's pages only."""
    return "\n".join(
        f'<page number="{p.number}">\n{p.text.strip()}\n</page>'
        for p in doc.pages[chunk.first_page - 1 : chunk.last_page]
    )
