"""Step 5 — citation check (pure code, the key trust step).

An extracted item survives only if:
  1. its quote is at least QUOTE_MIN_WORDS words,
  2. the quote is found as whole words on the cited page (or a neighbouring page / across a
     page break) — exactly, or with a fuzzy score >= QUOTE_FUZZY_MIN after normalisation,
  3. a fuzzy match differs from the policy only on harmless words: any difference in a number
     or a negation / exception word ("not", "no", "except", "without", "un-"/"non-" …) rejects it,
  4. every number in its `amount` / `deductible` appears inside the matched text (an amount
     with no digits must appear word for word).

The quote that is stored and shown is ALWAYS the policy's own words at the matched location,
never the model's version of them. Anything that fails is dropped with a reason. The only
"repair" is a wrong page number when the quote is found on a neighbouring page, and that is
flagged (page_corrected).
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from difflib import SequenceMatcher

from rapidfuzz import fuzz

from . import config
from .pdf_reader import PdfDoc, norm_tokens
from .schemas import Box, DroppedItem, ExtractedItem, VerifiedItem

NEGATIONS = {
    "not", "no", "never", "nor", "neither", "none", "except", "excepting", "excluding",
    "exclude", "excluded", "excludes", "without", "unless", "only", "but", "cannot", "cant",
    "dont", "doesnt", "isnt", "arent", "wont",
}  # fmt: skip
NEG_PREFIXES = ("un", "non", "in", "im", "dis")


@dataclass
class _Match:
    page: int
    score: float
    exact: bool
    tokens: list[str]  # normalised policy tokens at the match
    text: str  # the policy's own words at the match
    boxes: list[Box]


def _token_stream(doc: PdfDoc, pages: list[int]) -> tuple[list[str], list[Box], list[str]]:
    """Normalised tokens for the given pages, with each token's box and original text."""
    toks: list[str] = []
    boxes: list[Box] = []
    texts: list[str] = []
    for n in pages:
        page = doc.page(n)
        if page is None:
            continue
        for w in page.words:
            if w.norm:
                toks.append(w.norm)
                boxes.append(Box(page=n, x0=w.x0, y0=w.y0, x1=w.x1, y1=w.y1))
                texts.append(w.text)
    return toks, boxes, texts


def _find(quote_toks: list[str], toks: list[str]) -> tuple[float, bool, int, int] | None:
    """Best whole-word match of quote_toks in toks: (score, exact, start, end) token indexes."""
    if not toks or not quote_toks:
        return None
    joined = " ".join(toks)
    q = " ".join(quote_toks)
    starts, pos = [], 0
    for t in toks:
        starts.append(pos)
        pos += len(t) + 1

    def tok_index(char_pos: int) -> int:
        lo, hi = 0, len(starts) - 1
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if starts[mid] <= char_pos:
                lo = mid
            else:
                hi = mid - 1
        return lo

    at = f" {joined} ".find(f" {q} ")  # padded: never matches inside a longer word
    if at >= 0:
        s = tok_index(at)
        return 100.0, True, s, s + len(quote_toks)
    al = fuzz.partial_ratio_alignment(q, joined)
    if al is None:
        return None
    s, e = tok_index(al.dest_start), tok_index(max(al.dest_start, al.dest_end - 1)) + 1
    return al.score, False, s, e


def _tighten(quote_toks: list[str], toks: list[str], s: int, e: int) -> tuple[int, int]:
    """Shrink/extend a rough fuzzy window to where the quote's words actually line up, so
    neighbouring words (a list number "6.", the next sentence) aren't counted as differences."""
    lo, hi = max(0, s - 8), min(len(toks), e + 8)
    region = toks[lo:hi]
    blocks = [
        b
        for b in SequenceMatcher(a=quote_toks, b=region, autojunk=False).get_matching_blocks()
        if b.size
    ]
    if not blocks:
        return s, e
    return lo + blocks[0].b, lo + blocks[-1].b + blocks[-1].size


def _critical(tok: str) -> bool:
    return any(c.isdigit() for c in tok) or tok in NEGATIONS


def _critical_difference(quote_toks: list[str], policy_toks: list[str]) -> str | None:
    """The first difference between quote and policy that could change the meaning, if any."""
    sm = SequenceMatcher(a=quote_toks, b=policy_toks, autojunk=False)
    for op, a0, a1, b0, b1 in sm.get_opcodes():
        if op == "equal":
            continue
        qa, pb = quote_toks[a0:a1], policy_toks[b0:b1]
        for t in qa + pb:
            if _critical(t):
                return f"“{' '.join(qa) or '…'}” vs the policy's “{' '.join(pb) or '…'}”"
        for x in qa:
            for y in pb:
                if any(x == p + y or y == p + x for p in NEG_PREFIXES):
                    return f"“{x}” vs the policy's “{y}”"
    return None


def _locate(item: ExtractedItem, doc: PdfDoc, quote_toks: list[str]) -> _Match | None:
    last = len(doc.pages)
    if not 1 <= item.page <= last + 1:
        return None
    p = min(item.page, last)  # a cited page just past the end still searches the last pages
    candidates = [[p], [p - 1], [p + 1], [p, p + 1], [p - 1, p]]
    best: _Match | None = None
    for pages in candidates:
        toks, boxes, texts = _token_stream(doc, pages)
        found = _find(quote_toks, toks)
        if not found:
            continue
        score, exact, s, e = found
        if not exact:
            s, e = _tighten(quote_toks, toks, s, e)
        if best is None or score > best.score:
            text = unicodedata.normalize("NFKC", " ".join(texts[s:e]))
            best = _Match(boxes[s].page, score, exact, toks[s:e], text, boxes[s:e])
        if exact:
            break
    return best


_NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")


def _digits(s: str) -> str:
    return re.sub(r"\D", "", s)


def _numbers(*fields: str | None) -> set[str]:
    """Digit strings in amount/deductible, e.g. "$1,500.00" -> "150000", "10%" -> "10"."""
    return {_digits(m) for f in fields for m in _NUM.findall(f or "") if _digits(m)}


def _amount_problem(item: ExtractedItem, m: _Match) -> str | None:
    in_match = {_digits(t) for t in m.tokens}
    missing = sorted(n for n in _numbers(item.amount, item.deductible) if n not in in_match)
    if missing:
        return f"amount {', '.join(missing)} is not in the quoted clause"
    for f in (item.amount, item.deductible):
        if f and not _digits(f):  # e.g. "five thousand dollars": must appear word for word
            words = norm_tokens(f)
            window = " ".join(m.tokens)
            if not words or f" {' '.join(words)} " not in f" {window} ":
                return f"amount “{f}” has no number and is not in the quoted clause"
    return None


def verify_items(
    items: list[ExtractedItem], doc: PdfDoc
) -> tuple[list[VerifiedItem], list[DroppedItem]]:
    verified: list[VerifiedItem] = []
    dropped: list[DroppedItem] = []
    for item in items:
        raw = item.model_dump()
        quote_toks = norm_tokens(item.quote)
        if len(quote_toks) < config.QUOTE_MIN_WORDS:
            dropped.append(DroppedItem(item=raw, reason="quote too short to count as evidence"))
            continue
        m = _locate(item, doc, quote_toks)
        if m is None or m.score < config.QUOTE_FUZZY_MIN:
            if not 1 <= item.page <= len(doc.pages) + 1:
                reason = f"cited page {item.page} does not exist"
            else:
                reason = f"quote not found in the policy (best match {m.score if m else 0:.0f}/100)"
            dropped.append(DroppedItem(item=raw, reason=reason))
            continue
        if not m.exact:
            diff = _critical_difference(quote_toks, m.tokens)
            if diff:
                dropped.append(DroppedItem(item=raw, reason=f"quote changes a key word: {diff}"))
                continue
        problem = _amount_problem(item, m)
        if problem:
            dropped.append(DroppedItem(item=raw, reason=problem))
            continue
        data = raw | {"page": m.page, "quote": m.text}  # show the policy's words, not the model's
        verified.append(
            VerifiedItem(
                **data,
                id=f"i{len(verified) + 1:02d}",
                match_type="exact" if m.exact else "fuzzy",
                match_score=round(m.score, 1),
                page_corrected=m.page != item.page,
                boxes=m.boxes,
            )
        )
    return verified, dropped
