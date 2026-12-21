"""Deterministic guards: PDF refusals, keyword pre-check, Q&A citation guard, report grouping."""

from pathlib import Path

import pytest
from conftest import SAMPLES
from policy_report import pipeline
from policy_report.pdf_reader import PdfRefusal, read_pdf
from policy_report.policy_check import NotAPolicy, check_policy
from policy_report.qa import guard
from policy_report.report import GAP_CHECKLIST, build_report
from policy_report.schemas import QAOutput, VerifiedItem


def test_scanned_pdf_refused():
    with pytest.raises(PdfRefusal) as e:
        read_pdf(SAMPLES / "invalid_scanned.pdf")
    assert e.value.code == "no_text_layer"


def test_non_pdf_refused(tmp_path: Path):
    f = tmp_path / "x.pdf"
    f.write_text("hello, I am not a pdf")
    with pytest.raises(PdfRefusal) as e:
        read_pdf(f)
    assert e.value.code == "not_pdf"


def test_menu_refused_without_any_ai_call():
    doc = read_pdf(SAMPLES / "not_a_policy_menu.pdf")
    with pytest.raises(NotAPolicy):
        check_policy(doc)  # offline + no cache would raise LiveModeRequired if it reached the AI


def test_pipeline_reports_refusal_event(tmp_path):
    ev = pipeline.run_to_end(SAMPLES / "invalid_scanned.pdf", db_path=tmp_path / "t.db")
    assert ev["type"] == "refused" and ev["code"] == "no_text_layer"


def _vi(i, kind, topic):
    return VerifiedItem(
        id=i,
        kind=kind,
        topic=topic,
        title=i,
        plain_english="p",
        amount=None,
        deductible=None,
        page=1,
        section="s",
        quote="q q q q",
        match_type="exact",
        match_score=100,
    )


def test_qa_guard_forces_cant_determine_without_valid_citations():
    out = QAOutput(verdict="covered", explanation="Yes.", cited_item_ids=["i99"], ask_agent=None)
    checked, notes = guard(out, {"i01": _vi("i01", "coverage", "theft")})
    assert checked.verdict == "cant_determine" and checked.cited_item_ids == []
    assert checked.ask_agent and len(notes) == 2


def test_qa_guard_keeps_supported_answer():
    out = QAOutput(
        verdict="not_covered",
        explanation="Flood is excluded.",
        cited_item_ids=["i01"],
        ask_agent=None,
    )
    checked, notes = guard(out, {"i01": _vi("i01", "exclusion", "flood")})
    assert checked.verdict == "not_covered" and checked.cited_item_ids == ["i01"] and not notes


def test_report_groups_and_lists_gaps():
    items = [
        _vi("i01", "coverage", "personal_property"),
        _vi("i02", "exclusion", "flood"),
        _vi("i03", "limit", "high_value_items"),
        _vi("i04", "definition", "roommate_property"),
    ]
    r = build_report(
        doc_id="d",
        filename="f",
        policy_name="P",
        insurer=None,
        policy_type="renters",
        items=items,
        dropped=[],
        runs=[],
    )
    assert [x.item_id for x in r.covered] == ["i01"]
    assert [x.item_id for x in r.not_covered] == ["i02"]
    assert [x.item_id for x in r.watch_outs] == ["i03"]
    gaps = {x.title for x in r.not_mentioned}
    assert GAP_CHECKLIST["flood"][0] not in gaps and GAP_CHECKLIST["earthquake"][0] in gaps
    assert (
        len(r.not_mentioned) == len(GAP_CHECKLIST) - 3
    )  # flood, high_value_items, roommate mentioned


def test_qa_guard_rejects_covered_backed_only_by_exclusions():
    out = QAOutput(verdict="covered", explanation="Yes.", cited_item_ids=["i01"], ask_agent=None)
    checked, _ = guard(out, {"i01": _vi("i01", "exclusion", "flood")})
    assert checked.verdict == "cant_determine"


def test_qa_guard_flags_invented_amounts_but_allows_limit_minus_deductible():
    lim = _vi("i01", "limit", "electronics").model_copy(update={"amount": "$3,000"})
    ded = _vi("i02", "limit", "deductible").model_copy(update={"amount": "$500"})
    items = {"i01": lim, "i02": ded}
    ok = QAOutput(
        verdict="partial",
        explanation="Up to $3,000, minus $500, so $2,500.",
        cited_item_ids=["i01", "i02"],
        ask_agent=None,
    )
    assert not guard(ok, items)[1]
    bad = QAOutput(
        verdict="partial",
        explanation="Covered up to $10,000.",
        cited_item_ids=["i01"],
        ask_agent=None,
    )
    assert "$10,000" in guard(bad, items)[1][0]
