"""Parallel chunked extraction: merge, failure, cancel and lock behaviour (no AI, no spend)."""

import json
import threading
import time

import pytest
from conftest import item
from policy_report import chunker, config, extractor, llm
from policy_report.pdf_reader import Page, PdfDoc, Word
from policy_report.schemas import ExtractionOutput


def _doc(pages: int = 20, words: int = 1000, sha: str = "cd" * 32) -> PdfDoc:
    ps = [
        Page(i + 1, f"page {i + 1} text", 600, 800, [Word("w", "w", 0, 0, 1, 1)] * words)
        for i in range(pages)
    ]
    return PdfDoc(sha, "long.pdf", ps)


@pytest.fixture
def live(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "SAVED_DIR", tmp_path)
    monkeypatch.setattr(config, "backend", lambda: "claude_cli")
    return tmp_path


def _fake(monkeypatch, calls, fail_part=None, delay=0.0):
    def fake_cli(step, output_model, system, content, step_name):
        calls.append(step_name)
        time.sleep(delay)
        llm.check_cancel()
        part = int(step_name.split()[-1].split("/")[0])
        if part == fail_part:
            raise llm.ModelOutputError("boom")
        out = ExtractionOutput(
            policy_name="Long Policy" if part == 1 else "",
            insurer=None,
            items=[item(quote=f"unique rule number {part} applies here", page=part)],
        )
        return out, {"input_tokens": 10, "output_tokens": 5}, 0.01, step.model

    monkeypatch.setattr(llm, "_call_cli", fake_cli)


def test_short_policy_uses_the_single_call_key():
    assert not extractor.is_chunked(_doc(pages=5, words=1000))
    assert extractor.is_chunked(_doc(pages=20, words=1000))


def test_parallel_parts_merge_and_save(live, monkeypatch):
    calls: list[str] = []
    _fake(monkeypatch, calls)
    doc = _doc()
    n = len(extractor.plan(doc))
    out, stat = extractor.extract(doc)
    assert len(calls) == n and n > 1
    assert out.policy_name == "Long Policy"
    assert len(out.items) == n
    assert stat.cost_usd == pytest.approx(0.01 * n) and stat.input_tokens == 10 * n
    assert extractor.has_saved_sha(doc.sha256) is False  # no policy check saved yet
    assert extractor._merged_path(doc.sha256).exists()
    again, stat2 = extractor.extract(doc)  # served from the saved merged result
    assert len(calls) == n and stat2.cached and again == out


CHUNKS = [chunker.Chunk(0, 1, 8, 8000), chunker.Chunk(1, 8, 15, 8000)]  # page 8 shared


def test_merge_drops_overlap_duplicates_only_across_parts():
    q = "we do not cover loss caused by flood surface water or waves"
    a = ExtractionOutput(policy_name="P", insurer=None, items=[
        item(quote=q, page=8), item(quote=q + " of any kind", page=8),
    ])  # fmt: skip
    b = ExtractionOutput(policy_name="", insurer="X", items=[
        item(quote=q, page=8), item(quote="a different rule about mold and fungus damage", page=9),
    ])  # fmt: skip
    m, repeats = extractor.merge([a, b], CHUNKS)
    assert len(m.items) == 3  # both of part 1 kept; part 2's repeat dropped
    assert [r.page for r in repeats] == [8]
    assert m.insurer == "X"


def test_merge_never_drops_off_the_overlap_page():
    long_q = "we do not cover loss caused by flood surface water or waves of any kind"
    a = ExtractionOutput(policy_name="P", insurer=None, items=[item(quote=long_q, page=8)])
    b = ExtractionOutput(policy_name="", insurer=None, items=[
        item(quote="flood surface water or waves", page=9),  # inside a's quote, but page 9
    ])  # fmt: skip
    m, repeats = extractor.merge([a, b], CHUNKS)
    assert len(m.items) == 2 and repeats == []


def test_one_failing_part_fails_everything_but_keeps_the_rest(live, monkeypatch):
    calls: list[str] = []
    _fake(monkeypatch, calls, fail_part=2)
    doc = _doc()
    n = len(extractor.plan(doc))
    with pytest.raises(llm.ModelOutputError, match="1 of"):
        extractor.extract(doc)
    assert sum("part 2/" in c for c in calls) == 2  # retried once
    assert not extractor._merged_path(doc.sha256).exists()
    calls.clear()
    _fake(monkeypatch, calls)  # the failure goes away
    out, _ = extractor.extract(doc)
    assert calls == [f"extraction part 2/{n}"]  # only the failed part is re-read
    assert len(out.items) == n


def test_stop_reaches_worker_threads(live, monkeypatch):
    calls: list[str] = []
    _fake(monkeypatch, calls, delay=0.3)
    ev = threading.Event()
    llm.CANCEL.set(ev)
    try:
        threading.Timer(0.1, ev.set).start()
        with pytest.raises(llm.Cancelled):
            extractor.extract(_doc())
    finally:
        llm.CANCEL.set(None)
    assert not extractor._merged_path(_doc().sha256).exists()


def test_two_jobs_on_one_policy_read_each_part_once(live, monkeypatch):
    calls: list[str] = []
    _fake(monkeypatch, calls, delay=0.2)
    doc = _doc()
    results = []
    ts = [threading.Thread(target=lambda: results.append(extractor.extract(doc))) for _ in range(2)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert len(calls) == len(extractor.plan(doc))
    assert results[0][0] == results[1][0]


def test_estimate_is_parallel():
    doc = _doc(pages=80, words=400)  # 32,000 words
    single = round(32_000 / config.LIVE_AI_WORDS_PER_MIN)
    assert extractor.estimate_minutes(doc) < single / 2


def test_merge_keeps_quotes_that_differ_only_in_a_number():
    a = ExtractionOutput(policy_name="P", insurer=None, items=[
        item(kind="limit", quote="we pay no more than $1,000 for theft of jewelry", page=8),
    ])  # fmt: skip
    b = ExtractionOutput(policy_name="", insurer=None, items=[
        item(kind="limit", quote="we pay no more than $5,000 for theft of jewelry", page=8),
    ])  # fmt: skip
    assert len(extractor.merge([a, b], CHUNKS)[0].items) == 2


def test_rerun_after_partial_failure_rereads_only_the_failed_part(live, monkeypatch):
    calls: list[str] = []
    _fake(monkeypatch, calls)
    doc = _doc()
    n = len(extractor.plan(doc))
    extractor.extract(doc)  # a complete saved result
    time.sleep(0.01)
    calls.clear()
    _fake(monkeypatch, calls, fail_part=2)
    with pytest.raises(llm.ModelOutputError):
        extractor.extract(doc, force=True)  # Re-run: every part re-read, part 2 fails
    assert len([c for c in calls if "part 2/" not in c]) == n - 1
    calls.clear()
    _fake(monkeypatch, calls)
    extractor.extract(doc, force=True)  # Re-run again: only part 2 is read
    assert calls == [f"extraction part 2/{n}"]


def test_long_policy_saved_by_one_call_still_counts_and_loads(live, monkeypatch):
    doc = _doc()
    out = ExtractionOutput(policy_name="Old", insurer=None, items=[])
    rec = {"run": {"step": "extraction", "model": "m", "cached": False}, "output": out.model_dump()}
    extractor._single_path(doc.sha256).write_text(json.dumps(rec))
    monkeypatch.setattr(llm, "cached", lambda sha, step, extra="": True)  # policy check saved
    assert extractor.has_saved_sha(doc.sha256) and extractor.has_saved(doc)
    assert extractor.extract(doc)[0].policy_name == "Old"
