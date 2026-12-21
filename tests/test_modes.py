"""How the product behaves in each mode: Live, saved AI result, Offline backup (Basic), Re-run."""

import hashlib
import threading
import time

import pytest
from conftest import SAMPLES
from policy_report import config, llm, pipeline, qa
from policy_report.schemas import VerifiedItem

SYNTH = SAMPLES / "synthetic_renters.pdf"


@pytest.fixture
def empty_saved(tmp_path, monkeypatch):
    """A saved-results folder with nothing in it (a brand-new PDF, as far as the app knows)."""
    d = tmp_path / "saved_ai"
    d.mkdir()
    monkeypatch.setattr(config, "SAVED_DIR", d)
    return d


def test_offline_uses_saved_ai_result(tmp_path):
    ev = pipeline.run_to_end(SYNTH, db_path=tmp_path / "t.db")
    if ev["type"] != "done":
        pytest.skip("no saved AI result for the synthetic policy yet")
    r = ev["report"]
    assert r["engine"] == "ai" and r["source"] == "saved"
    assert r["doc_id"] == hashlib.sha256(SYNTH.read_bytes()).hexdigest()[:12]


def test_offline_without_saved_result_falls_back_to_basic(tmp_path, empty_saved):
    ev = pipeline.run_to_end(SYNTH, db_path=tmp_path / "t.db")
    r = ev["report"]
    assert r["engine"] == "basic" and r["source"] == "basic" and r["doc_id"].endswith("-basic")
    assert r["warnings"] and "Basic mode" in r["warnings"][0]


def test_explicit_ai_offline_without_saved_result_is_refused(tmp_path, empty_saved):
    ev = pipeline.run_to_end(SYNTH, db_path=tmp_path / "t.db", engine="ai")
    assert ev["type"] == "refused" and ev["code"] == "live_mode_required"


def test_rerun_needs_live_mode(tmp_path):
    ev = pipeline.run_to_end(SYNTH, db_path=tmp_path / "t.db", rerun=True)
    assert ev["type"] == "refused" and ev["code"] == "live_mode_required"


def test_ai_and_basic_reports_coexist(tmp_path):
    db = tmp_path / "t.db"
    pipeline.run_to_end(SYNTH, db_path=db, engine="basic")
    ev = pipeline.run_to_end(SYNTH, db_path=db)
    if ev["report"]["engine"] != "ai":
        pytest.skip("no saved AI result for the synthetic policy yet")
    assert ev["report"]["has_basic"] and ev["report"]["has_ai"]


# --- re-run: one fresh call even when several people click at once --------------------


def _fake_backend(monkeypatch, d, calls):
    monkeypatch.setattr(config, "SAVED_DIR", d)
    monkeypatch.setattr(config, "backend", lambda: "claude_cli")

    def fake_cli(step, output_model, system, content, step_name):
        calls.append(1)
        time.sleep(0.3)
        out = output_model(
            is_insurance_policy=True, policy_type="renters", confidence=len(calls) / 10, reason="r"
        )
        return out, {}, 0.0, step.model

    monkeypatch.setattr(llm, "_call_cli", fake_cli)


def _call(force):
    from policy_report.schemas import PolicyCheckOutput

    return llm.structured_call(
        step_name="policy_check", step=config.POLICY_CHECK, output_model=PolicyCheckOutput,
        system="s", content=[{"type": "text", "text": "t"}], doc_sha="cd" * 32, force=force,
    )  # fmt: skip


def test_rerun_replaces_saved_result(tmp_path, monkeypatch):
    calls: list = []
    _fake_backend(monkeypatch, tmp_path, calls)
    first, _ = _call(force=False)
    again, stat = _call(force=False)
    assert len(calls) == 1 and stat.cached and again == first
    fresh, stat = _call(force=True)
    assert len(calls) == 2 and not stat.cached and fresh.confidence == 0.2


def test_concurrent_reruns_make_one_call(tmp_path, monkeypatch):
    calls: list = []
    _fake_backend(monkeypatch, tmp_path, calls)
    _call(force=False)  # an existing saved result
    threads = [threading.Thread(target=_call, args=(True,)) for _ in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(calls) == 2, "3 simultaneous Re-run clicks must cause exactly one fresh call"


# --- Q&A -------------------------------------------------------------------------------


def _item(i, quote, kind="coverage", topic="theft"):
    return VerifiedItem(
        id=i, kind=kind, topic=topic, title=i, plain_english="p", amount=None, deductible=None,
        page=1, section="s", quote=quote, match_type="exact", match_score=100,
    )  # fmt: skip


def test_saved_answer_is_retired_when_items_change():
    q = "Is my laptop covered if it's stolen from my car?"
    a = [_item("i01", "we cover theft of your property anywhere")]
    b = [
        _item("i01", "we cover theft of your property anywhere"),
        _item("i02", "a new clause here"),
    ]
    assert qa.cache_extra(q, a) != qa.cache_extra(q, b)
    assert qa.cache_extra(q, a) == qa.cache_extra(q.upper() + "  ", a)  # same question, same key


def test_offline_question_without_saved_answer_uses_basic_rules(empty_saved):
    items = [_item("i01", "We cover theft of personal property owned by an insured.")]
    result, run = qa.answer("Is my bike covered if it's stolen?", items, "ef" * 32, engine="ai")
    assert result.engine == "basic" and result.source == "basic" and run.model == "rules (no AI)"
    assert result.verdict == "covered" and result.cited_item_ids == ["i01"]
    assert "Basic rules answered" in result.guard_notes[0]
