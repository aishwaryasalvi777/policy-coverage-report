"""End-to-end through the HTTP API: background jobs, Stop, library, delete, compare, Q&A.

Offline (no AI calls, no cost) on an isolated database — except where a fake `claude` CLI
stands in for a live run, to prove Stop really ends the AI process.
"""

import os
import stat
import subprocess
import time

import pytest
from fastapi.testclient import TestClient
from policy_report import config
from policy_report.api import app
from policy_report.jobs import TERMINAL, manager


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "api.db")
    monkeypatch.setattr("policy_report.api.UPLOADS", tmp_path / "uploads")
    return TestClient(app)


def _wait(client, job_id, timeout=20):
    end = time.time() + timeout
    while time.time() < end:
        r = client.get(f"/api/jobs/{job_id}").json()
        if r["status"] in TERMINAL:
            return r
        time.sleep(0.05)
    raise AssertionError(f"job {job_id} did not finish")


def _run(client, **form):
    r = client.post("/api/jobs", data={"offline": "true", **form})
    assert r.status_code == 200, r.text
    return _wait(client, r.json()["job_id"])


def test_status_offline(client):
    assert client.get("/api/status?offline=true").json()["backend"] == "none"


def test_offline_job_saved_ai_then_basic_compare_and_questions(client):
    done = _run(client, sample="synthetic_renters.pdf")
    assert done["status"] == "done", done["events"][-1]
    report = done["events"][-1]["report"]
    if report["engine"] != "ai":
        pytest.skip("no saved AI result for the synthetic policy yet")
    assert report["source"] == "saved"

    # switch the same PDF to Basic (as a job on the analysed document)
    r = client.post(f"/api/docs/{report['doc_id']}/jobs", json={"engine": "basic", "offline": True})
    basic = _wait(client, r.json()["job_id"])["events"][-1]["report"]
    assert basic["engine"] == "basic" and basic["has_ai"] and basic["has_basic"]

    # AI review of the Basic report
    cmp = client.get(f"/api/docs/{basic['doc_id']}/compare").json()
    assert cmp["ai_items"] > 0 and 0 <= cmp["basic_coverage_pct"] <= 100

    # free-text question offline → Basic rules answer, with citations
    ans = client.post(
        "/api/qa",
        json={
            "doc_id": report["doc_id"],
            "question": "Is my jewelry covered if stolen?",
            "offline": True,
        },
    ).json()
    assert ans["source"] in ("basic", "saved") and ans["cited_item_ids"]

    png = client.get(f"/api/docs/{report['doc_id']}/page/1.png")
    assert png.status_code == 200 and png.content[:4] == b"\x89PNG"

    # library lists it once, with both reports
    lib = [x for x in client.get("/api/library").json() if x["doc_id"] == report["doc_id"]]
    assert len(lib) == 1 and lib[0]["ai"] and lib[0]["basic"] and lib[0]["is_sample"]


@pytest.mark.parametrize(
    ("sample", "code"),
    [("not_a_policy_menu.pdf", "not_a_policy"), ("invalid_scanned.pdf", "no_text_layer")],
)
def test_hard_cases_refused(client, sample, code):
    done = _run(client, sample=sample)
    assert done["status"] == "refused" and done["events"][-1]["code"] == code
    assert any(e["type"] == "step" and e["status"] == "failed" for e in done["events"])


def test_bad_inputs(client):
    assert client.post("/api/jobs", data={"sample": "nope.pdf"}).status_code == 404
    assert client.post("/api/jobs", data={"offline": "true"}).status_code == 400
    r = client.post("/api/jobs", data={"sample": "synthetic_renters.pdf", "engine": "magic"})
    assert r.status_code == 400
    assert (
        client.post("/api/qa", json={"doc_id": "missing", "question": "hello?"}).status_code == 404
    )
    assert client.get("/api/jobs/nope").status_code == 404
    assert client.delete("/api/library/nope").status_code == 404


def test_upload_then_delete_removes_reports_and_file(client, tmp_path):
    pdf = (config.SAMPLES_DIR / "synthetic_renters.pdf").read_bytes() + b"\n%copy"  # new bytes
    r = client.post(
        "/api/jobs",
        files={"file": ("mine.pdf", pdf, "application/pdf")},
        data={"offline": "true"},
    )
    done = _wait(client, r.json()["job_id"])
    rep = done["events"][-1]["report"]
    assert rep["engine"] == "basic"  # new PDF, offline → Basic
    uploads = list((tmp_path / "uploads").glob("*.pdf"))
    assert len(uploads) == 1
    d = client.delete(f"/api/library/{rep['doc_id']}").json()
    assert "uploaded PDF" in d["also_removed"] and not list((tmp_path / "uploads").glob("*.pdf"))
    assert client.get(f"/api/report/{rep['doc_id']}").status_code == 404
    assert (config.SAMPLES_DIR / "synthetic_renters.pdf").exists()


# --- live-like runs with a fake `claude` CLI ----------------------------------------------


@pytest.fixture
def slow_cli(tmp_path, monkeypatch):
    """A fake Claude CLI that hangs for 30 s, like a long Opus read, on a brand-new saved dir."""
    script = tmp_path / "claude"
    script.write_text("#!/bin/sh\nexec sleep 30\n")
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    saved = tmp_path / "saved_ai"
    saved.mkdir()
    monkeypatch.setattr(config, "SAVED_DIR", saved)
    monkeypatch.setattr(config, "claude_cli_path", lambda: str(script))
    monkeypatch.setattr(config, "backend", lambda: "claude_cli")
    monkeypatch.setattr(config, "live_mode", lambda: True)
    return script


def _sleepers() -> int:
    out = subprocess.run(
        ["pgrep", "-f", "sleep 30"], check=False, capture_output=True, text=True
    ).stdout
    return len([p for p in out.split() if p and int(p) != os.getpid()])


def test_stop_ends_the_ai_process_and_saves_nothing(client, slow_cli):
    before = _sleepers()
    job_id = client.post("/api/jobs", data={"sample": "synthetic_renters.pdf"}).json()["job_id"]
    # wait until the fake AI process is running
    for _ in range(100):
        if _sleepers() > before:
            break
        time.sleep(0.05)
    assert _sleepers() > before, "fake AI process never started"

    # the same request again attaches to the running job instead of starting another
    again = client.post("/api/jobs", data={"sample": "synthetic_renters.pdf"}).json()
    assert again == {"job_id": job_id, "attached": True}
    assert manager.active() >= 1

    assert client.post(f"/api/jobs/{job_id}/cancel").json()["cancelling"]
    done = _wait(client, job_id, timeout=10)
    assert done["status"] == "cancelled"
    time.sleep(0.2)
    assert _sleepers() == before, "Stop must end the AI process"
    assert not list(config.SAVED_DIR.glob("*.json")), "nothing half-done may be saved"


def test_large_document_needs_confirmation(client, slow_cli, monkeypatch):
    before = _sleepers()
    monkeypatch.setattr(config, "LIVE_AI_MAX_WORDS", 100)
    done = _run(client, sample="synthetic_renters.pdf", offline="false")
    ev = done["events"][-1]
    assert done["status"] == "refused" and ev["code"] == "large_document" and ev["minutes"] >= 1
    assert _sleepers() == before, "no AI process may start before the user confirms"


def test_slow_successful_cli_call_completes(tmp_path, monkeypatch):
    """A live call that takes several 1-second wait slices must still return its result."""
    import json as _json

    from policy_report import llm
    from policy_report.schemas import PolicyCheckOutput

    out = {"is_insurance_policy": True, "policy_type": "renters", "confidence": 0.9, "reason": "r"}
    payload = _json.dumps(
        {
            "subtype": "success",
            "is_error": False,
            "structured_output": out,
            "usage": {"input_tokens": 1, "output_tokens": 1},
            "total_cost_usd": 0.001,
        }
    )
    script = tmp_path / "claude"
    script.write_text(f"#!/bin/sh\ncat > /dev/null\nsleep 2.5\necho '{payload}'\n")
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    saved = tmp_path / "saved_ai"
    saved.mkdir()
    monkeypatch.setattr(config, "SAVED_DIR", saved)
    monkeypatch.setattr(config, "claude_cli_path", lambda: str(script))
    monkeypatch.setattr(config, "backend", lambda: "claude_cli")
    got, run = llm.structured_call(
        step_name="policy_check",
        step=config.POLICY_CHECK,
        output_model=PolicyCheckOutput,
        system="s",
        content=[{"type": "text", "text": "x" * 200_000}],
        doc_sha="ab" * 32,
    )
    assert got.policy_type == "renters" and not run.cached and run.latency_ms >= 2400


# --- fixes from the second independent review -------------------------------------------


def test_deleting_with_saved_ai_never_wipes_a_bundled_samples_results(client, tmp_path):
    """Uploading a sample's exact bytes, then deleting that upload with 'also delete saved AI',
    must not remove the sample's shipped Offline results."""
    sample = config.SAMPLES_DIR / "synthetic_renters.pdf"
    before = sorted(p.name for p in config.SAVED_DIR.glob("*.json"))
    r = client.post(
        "/api/jobs",
        files={"file": ("copy.pdf", sample.read_bytes(), "application/pdf")},
        data={"offline": "true"},
    )
    done = _wait(client, r.json()["job_id"])
    doc_id = done["events"][-1]["report"]["doc_id"]
    row = next(x for x in client.get("/api/library").json() if x["doc_id"] == doc_id)
    assert row["protected_ai"]
    out = client.delete(f"/api/library/{doc_id}?saved_ai=true").json()
    assert any("kept" in x for x in out["also_removed"])
    assert sorted(p.name for p in config.SAVED_DIR.glob("*.json")) == before


def test_delete_only_touches_json_results_not_lock_files(client, tmp_path, monkeypatch):
    saved = tmp_path / "saved"
    saved.mkdir()
    monkeypatch.setattr(config, "SAVED_DIR", saved)
    pdf = (config.SAMPLES_DIR / "synthetic_renters.pdf").read_bytes() + b"\n%unique-bytes"
    r = client.post(
        "/api/jobs", files={"file": ("u.pdf", pdf, "application/pdf")}, data={"offline": "true"}
    )
    doc_id = _wait(client, r.json()["job_id"])["events"][-1]["report"]["doc_id"]
    sha12 = doc_id[:12]
    (saved / f"{sha12}_x.json").write_text("{}")
    (saved / f"{sha12}_x.lock").write_text("")  # a live lock must survive
    client.delete(f"/api/library/{doc_id}?saved_ai=true")
    assert not (saved / f"{sha12}_x.json").exists() and (saved / f"{sha12}_x.lock").exists()


def test_refused_upload_does_not_leave_an_undeletable_file(client, tmp_path):
    menu = (config.SAMPLES_DIR / "not_a_policy_menu.pdf").read_bytes() + b"\n%mine"
    r = client.post(
        "/api/jobs", files={"file": ("menu.pdf", menu, "application/pdf")}, data={"offline": "true"}
    )
    assert _wait(client, r.json()["job_id"])["status"] == "refused"
    time.sleep(0.3)  # the cleanup runs right after the job's last event
    assert not list((tmp_path / "uploads").glob("*.pdf"))


def test_missing_pdf_gives_410_not_500(client):
    from policy_report import store

    store.save_analysis(
        doc_id="gone", sha256="0" * 64, filename="x.pdf", pdf_path="/nonexistent/x.pdf", pages=1,
        policy_name="x", insurer=None, policy_type="renters", items=[], dropped=[], runs=[],
        warnings=[],
    )  # fmt: skip
    r = client.post("/api/docs/gone/jobs", json={"engine": "basic", "offline": True})
    assert r.status_code == 410


def test_stopping_a_queued_job_ends_it_immediately(client, slow_cli, monkeypatch):
    import threading

    from policy_report.jobs import JobManager

    mgr = JobManager(workers=1)
    monkeypatch.setattr("policy_report.api.manager", mgr)
    gate = threading.Event()
    real_run = mgr._run

    def blocked(job, *a, **k):
        gate.wait(10)  # keep the only worker busy so the next job stays queued
        return real_run(job, *a, **k)

    monkeypatch.setattr(mgr, "_run", blocked)
    first = client.post("/api/jobs", data={"sample": "synthetic_renters.pdf"}).json()["job_id"]
    second = client.post("/api/jobs", data={"sample": "lemonade_renters_2.0.pdf"}).json()["job_id"]
    assert mgr.get(second).status == "queued"
    assert client.post(f"/api/jobs/{second}/cancel").json()["cancelling"]
    assert mgr.get(second).status == "cancelled", (
        "a queued job must end at once, not wait for a worker"
    )
    mgr.cancel(first)
    gate.set()
    assert _wait(client, first, timeout=15)["status"] == "cancelled"


def test_a_pipeline_that_ends_without_a_result_is_marked_failed(client, monkeypatch):
    monkeypatch.setattr("policy_report.jobs.pipeline.run", lambda *a, **k: iter([]))
    done = _run(client, sample="synthetic_renters.pdf")
    assert done["status"] == "error" and "without a result" in done["events"][-1]["message"]


def test_public_demo_mode_never_allows_live_ai(client, monkeypatch):
    """On the public host a visitor must never be able to spend the owner's Claude login."""
    monkeypatch.setenv("POLICY_REPORT_PUBLIC", "1")
    monkeypatch.setenv("POLICY_REPORT_OFFLINE", "0")
    monkeypatch.setattr(config, "claude_cli_path", lambda: "/bin/echo")  # pretend a CLI exists
    monkeypatch.setattr(config, "has_api_credentials", lambda: True)  # ...and an API key
    st = client.get("/api/status?offline=false").json()
    assert st["public_demo"] and st["backend"] == "none" and not st["live_available"]
    # a re-run (which needs live AI) is refused, and so is a brand-new engine="ai" request
    done = _run(client, sample="synthetic_renters.pdf", offline="false", rerun="true")
    assert done["status"] == "refused" and done["events"][-1]["code"] == "live_mode_required"


def test_sample_library_lists_details_and_previews_only_listed_files(client):
    samples = {s["name"]: s for s in client.get("/api/samples").json()}
    syn = samples["synthetic_renters.pdf"]
    assert syn["group"] == "policy" and syn["pages"] == 3 and len(syn["sha256"]) == 64
    assert samples["not_a_policy_menu.pdf"]["group"] == "refusal"
    r = client.get("/api/samples/synthetic_renters.pdf/pdf")
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf"
    assert client.get("/api/samples/pyproject.toml/pdf").status_code == 404
    assert client.get("/api/samples/..%2Fpyproject.toml/pdf").status_code == 404


def test_a_sample_already_analysed_has_the_same_sha_as_its_library_entry(client):
    """The UI opens the existing report instead of starting a new job: it matches by sha256."""
    done = _run(client, sample="synthetic_renters.pdf")
    doc_id = done["events"][-1]["doc_id"]
    sha = next(
        s["sha256"]
        for s in client.get("/api/samples").json()
        if s["name"] == "synthetic_renters.pdf"
    )
    entry = next(e for e in client.get("/api/library").json() if e["sha256"] == sha)
    assert entry["ai"]["doc_id"] == doc_id
