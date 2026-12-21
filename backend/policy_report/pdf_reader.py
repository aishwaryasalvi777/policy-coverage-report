"""Step 1 — read the PDF (pure code, no AI).

Extracts text and word boxes per page, keeping 1-based page numbers. Refuses files we cannot
read honestly: not a PDF, encrypted, too long, or no text layer (scans — OCR is out of scope).
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

import pymupdf

from . import config


class PdfRefusal(Exception):
    """The file can't be processed; `code` is machine-readable, the message is for people."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass
class Word:
    text: str
    norm: str  # normalised token used for matching ("" for pure punctuation)
    x0: float
    y0: float
    x1: float
    y1: float


@dataclass
class Page:
    number: int  # 1-based
    text: str
    width: float
    height: float
    words: list[Word] = field(default_factory=list)


@dataclass
class PdfDoc:
    sha256: str
    filename: str
    pages: list[Page]

    @property
    def doc_id(self) -> str:
        return self.sha256[:12]

    def page(self, number: int) -> Page | None:
        if 1 <= number <= len(self.pages):
            return self.pages[number - 1]
        return None

    def tagged_text(self) -> str:
        """Page-tagged text for the extraction prompt, so the model can cite page numbers."""
        return "\n".join(
            f'<page number="{p.number}">\n{p.text.strip()}\n</page>' for p in self.pages
        )


_QUOTES = str.maketrans(
    {"\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"', "\u2013": "-", "\u2014": "-"}
)


def norm_token(tok: str) -> str:
    """Lowercase, unify quotes/dashes, keep only letters, digits and %.

    `$` and thousands separators are dropped so "$ 1,000", "$1,000" and "1000" all match.
    """
    tok = unicodedata.normalize("NFKC", tok).translate(_QUOTES).lower()
    return re.sub(r"[^a-z0-9%]", "", tok)


def norm_tokens(text: str) -> list[str]:
    text = re.sub(r"(\w)-\s*\n\s*(\w)", r"\1\2", text)  # re-join words hyphenated across lines
    return [t for t in (norm_token(x) for x in text.split()) if t]


def _page_words(page: pymupdf.Page) -> list[Word]:
    raw = page.get_text(
        "words"
    )  # reading order, NOT sort=True (that interleaves 2-column layouts). (x0, y0, x1, y1, word, block, line, word_no)
    words: list[Word] = []
    i = 0
    while i < len(raw):
        x0, y0, x1, y1, w, b, ln, _ = raw[i]
        # merge "cover-" at the end of a line with "age" at the start of the next one
        if w.endswith("-") and i + 1 < len(raw) and (raw[i + 1][5], raw[i + 1][6]) != (b, ln):
            nxt = raw[i + 1]
            words.append(Word(w + nxt[4], norm_token(w[:-1] + nxt[4]), x0, y0, x1, y1))
            words.append(Word("", "", *nxt[:4]))  # keep its box, contributes no token
            i += 2
            continue
        words.append(Word(w, norm_token(w), x0, y0, x1, y1))
        i += 1
    return words


def read_pdf(path: str | Path, filename: str | None = None) -> PdfDoc:
    path = Path(path)
    data = path.read_bytes()
    if not data.startswith(b"%PDF"):
        raise PdfRefusal("not_pdf", "This file isn't a PDF. Upload the policy as a PDF.")
    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception as exc:  # corrupted file
        raise PdfRefusal(
            "unreadable", f"This PDF can't be opened ({exc.__class__.__name__})."
        ) from exc
    if doc.needs_pass:
        raise PdfRefusal(
            "encrypted", "This PDF is password-protected. Remove the password and try again."
        )
    if doc.page_count == 0:
        raise PdfRefusal("empty", "This PDF has no pages.")
    if doc.page_count > config.MAX_PAGES:
        raise PdfRefusal(
            "too_long", f"This PDF has {doc.page_count} pages; the limit is {config.MAX_PAGES}."
        )

    pages = [
        Page(i + 1, p.get_text("text"), p.rect.width, p.rect.height, _page_words(p))
        for i, p in enumerate(doc)
    ]
    texty = sum(1 for p in pages if len(p.text.strip()) >= config.MIN_TEXT_CHARS_PER_PAGE)
    if texty < max(1, len(pages) // 2):
        raise PdfRefusal(
            "no_text_layer",
            "Can't read this file: it looks like a scanned image with no text layer. "
            "Reading scans (OCR) is out of scope for this prototype.",
        )
    return PdfDoc(hashlib.sha256(data).hexdigest(), filename or path.name, pages)
