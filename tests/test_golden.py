"""Extraction quality on the synthetic policy, measured against its hand-written answer key.

Runs on the cached extraction (no API call). Skips until the live run has created the cache.
"""

import sys

import pytest
from conftest import ROOT, SAMPLES
from policy_report import extractor
from policy_report.llm import LiveModeRequired
from policy_report.pdf_reader import norm_tokens, read_pdf
from policy_report.report import build_report
from policy_report.verifier import verify_items

sys.path.insert(0, str(ROOT / "scripts"))
from samples_content import SYNTHETIC_ANSWER_KEY, SYNTHETIC_EXPECTED_GAPS

MIN_RECALL = 0.95


NEAR_WORDS = 25  # the key phrase must sit in the same clause the item quotes


def _points_at(item, phrase: str, doc) -> bool:
    """True if the item's quote is, or sits right next to, the key phrase on its page.

    The model may quote a different part of the same sentence ("we pay the necessary increase in
    living expenses" instead of "unfit to live in"), which is still the right clause.
    """
    page = doc.page(item.page)
    toks = [w.norm for w in page.words if w.norm]
    q, ph = norm_tokens(item.quote), norm_tokens(phrase)

    def find(seq):
        return [i for i in range(len(toks) - len(seq) + 1) if toks[i : i + len(seq)] == seq]

    qs, ps = find(q), find(ph)
    return any(
        p0 <= q0 + len(q) + NEAR_WORDS and q0 <= p0 + len(ph) + NEAR_WORDS for q0 in qs for p0 in ps
    )


def test_synthetic_recall_and_gaps():
    doc = read_pdf(SAMPLES / "synthetic_renters.pdf")
    try:
        out, _ = extractor.extract(doc)
    except LiveModeRequired:
        pytest.skip("no cached extraction yet — run the live analysis once")
    verified, dropped = verify_items(out.items, doc)

    # an answer-key rule is "found" if a verified item points at the clause holding its key phrase
    # (kind is reported, not required: e.g. a deductible can fairly be a limit or a condition)
    found = [k for k in SYNTHETIC_ANSWER_KEY if any(_points_at(v, k[2], doc) for v in verified)]
    missed = [k for k in SYNTHETIC_ANSWER_KEY if k not in found]
    same_kind = sum(
        1 for k in found if any(_points_at(v, k[2], doc) and v.kind == k[0] for v in verified)
    )
    recall = len(found) / len(SYNTHETIC_ANSWER_KEY)
    print(
        f"\nrecall {recall:.0%} ({len(found)}/{len(SYNTHETIC_ANSWER_KEY)}), "
        f"same kind {same_kind}/{len(found)}, verified {len(verified)}, dropped {len(dropped)}"
    )
    for k in missed:
        print("  missed:", k)
    assert recall >= MIN_RECALL

    report = build_report(
        doc_id=doc.doc_id,
        filename=doc.filename,
        policy_name=out.policy_name,
        insurer=out.insurer,
        policy_type="renters",
        items=verified,
        dropped=dropped,
        runs=[],
    )
    gap_titles = {ln.title for ln in report.not_mentioned}
    from policy_report.report import GAP_CHECKLIST

    for topic in SYNTHETIC_EXPECTED_GAPS:
        assert GAP_CHECKLIST[topic][0] in gap_titles, f"{topic} should be listed as not mentioned"
