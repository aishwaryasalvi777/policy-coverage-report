"""Basic mode (rules, no AI): quality floors, refusals and combined-topic Q&A."""

import sys

from conftest import ROOT, SAMPLES
from policy_report import pipeline
from policy_report.basic import answer_basic, extract_basic, topics_in
from policy_report.pdf_reader import read_pdf
from policy_report.verifier import verify_items

sys.path.insert(0, str(ROOT / "scripts"))
from samples_content import SYNTHETIC_ANSWER_KEY
from test_golden import _points_at


def _basic(name):
    doc = read_pdf(SAMPLES / name)
    verified, dropped = verify_items(extract_basic(doc).items, doc)
    return doc, verified, dropped


def test_every_basic_quote_is_real_policy_text():
    for name in ("synthetic_renters.pdf", "lemonade_renters_2.0.pdf"):
        _, verified, dropped = _basic(name)
        assert verified and not dropped, f"{name}: rules quote the policy itself, nothing may drop"


def test_synthetic_answer_key():
    doc, verified, _ = _basic("synthetic_renters.pdf")
    found = [k for k in SYNTHETIC_ANSWER_KEY if any(_points_at(v, k[2], doc) for v in verified)]
    # rules were written while looking at this policy, so this is a floor, not a quality claim;
    # the honest comparison against AI on real policies is in docs/DECISIONS.md
    assert len(found) / len(SYNTHETIC_ANSWER_KEY) >= 0.95


def test_numbered_exclusion_list_inherits_kind():
    _, verified, _ = _basic("synthetic_renters.pdf")
    by_topic = {v.topic: v.kind for v in verified}
    for topic in ("flood", "earthquake", "sewer_backup", "pests", "wear_and_tear"):
        assert by_topic.get(topic) == "exclusion", topic


def test_basic_refuses_marketing_flyer(tmp_path):
    ev = pipeline.run_to_end(
        SAMPLES / "not_a_policy_flyer.pdf", db_path=tmp_path / "t.db", engine="basic"
    )
    assert ev["type"] == "refused" and ev["code"] == "not_a_policy"


def test_question_topics_combine():
    assert {"electronics", "theft", "theft_from_vehicle"} <= set(
        topics_in("Is my laptop covered if it's stolen from my car?")
    )


def test_combined_question_cites_coverage_and_its_catches():
    _, verified, _ = _basic("synthetic_renters.pdf")
    out = answer_basic("Is my laptop covered if it's stolen from my car?", verified)
    kinds = {v.kind for v in verified if v.id in out.cited_item_ids}
    assert out.verdict == "partial" and {"coverage", "condition"} <= kinds


def test_unmentioned_topic_points_to_agent():
    _, verified, _ = _basic("synthetic_renters.pdf")
    out = answer_basic("My dog bit a neighbour. Will the policy pay?", verified)
    assert out.ask_agent and "dog" in out.ask_agent.lower()
    assert "doesn't mention" in out.explanation


def test_unrecognised_question_cant_determine():
    _, verified, _ = _basic("synthetic_renters.pdf")
    assert answer_basic("What colour is the sky?", verified).verdict == "cant_determine"
