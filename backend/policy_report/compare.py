"""AI review of a Basic report: what the AI found that the rules missed or put in the wrong group.

Pure code over two sets of verified items for the same PDF. Two items "match" when their
quotes cover overlapping words at the same place in the policy.
"""

from __future__ import annotations

from .pdf_reader import PdfDoc, norm_tokens
from .schemas import VerifiedItem

KIND_LABEL = {
    "coverage": "Covered",
    "exclusion": "Not covered",
    "limit": "Watch-out (limit)",
    "condition": "Watch-out (condition)",
    "definition": "Definition",
}


def _span(doc: PdfDoc, item: VerifiedItem) -> tuple[int, int, int] | None:
    page = doc.page(item.page)
    if page is None:
        return None
    toks = [w.norm for w in page.words if w.norm]
    q = norm_tokens(item.quote)
    n = len(q)
    for i in range(len(toks) - n + 1):
        if toks[i : i + n] == q:
            return item.page, i, i + n
    return None


def _overlap(a, b) -> bool:
    return bool(a and b and a[0] == b[0] and a[1] < b[2] and b[1] < a[2])


def compare(doc: PdfDoc, ai: list[VerifiedItem], basic: list[VerifiedItem]) -> dict:
    a_spans = [(i, _span(doc, i)) for i in ai]
    b_spans = [(i, _span(doc, i)) for i in basic]
    missed, regrouped, agreed = [], [], 0
    for a, sa in a_spans:
        hits = [b for b, sb in b_spans if _overlap(sa, sb)]
        if not hits:
            missed.append(a)
        elif any(b.kind == a.kind for b in hits):
            agreed += 1
        else:
            regrouped.append((a, hits[0]))
    extra = sum(1 for b, sb in b_spans if not any(_overlap(sa, sb) for _, sa in a_spans))

    def line(i: VerifiedItem, **kw) -> dict:
        return {"item_id": i.id, "title": i.title, "kind": KIND_LABEL[i.kind], "page": i.page} | kw

    return {
        "ai_items": len(ai),
        "basic_items": len(basic),
        "agreed": agreed,
        "missed_by_basic": [line(a) for a in missed],
        "regrouped": [line(a, basic_kind=KIND_LABEL[b.kind]) for a, b in regrouped],
        "basic_only": extra,
        "basic_coverage_pct": round(100 * (len(ai) - len(missed)) / len(ai)) if ai else 0,
    }
