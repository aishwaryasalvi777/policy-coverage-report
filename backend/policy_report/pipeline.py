"""Runs the analysis and yields progress events (used by the CLI and the API's NDJSON stream).

Engines
  ai     Haiku policy check + Opus extraction (live, or the saved result if one exists)
  basic  rules only, no AI at all (the offline backup) — see basic.py
  auto   ai if a Claude backend is available or a saved AI result exists, else basic

Event shapes:
  {"type": "engine", "engine": "ai" | "basic", "reason": str}
  {"type": "step", "step": <name>, "status": "running" | "done" | "failed", "detail": str}
  {"type": "refused", "code": str, "message": str}
  {"type": "error", "message": str}
  {"type": "cancelled", "message": str}
  {"type": "done", "doc_id": str, "report": <Report as dict>}
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

from . import basic, config, extractor, store
from .llm import Cancelled, LiveModeRequired, ModelOutputError, check_cancel
from .pdf_reader import PdfDoc, PdfRefusal, read_pdf
from .policy_check import NotAPolicy, check_policy, keyword_hits
from .report import build_report
from .schemas import Report
from .verifier import verify_items

STEPS = ["read_pdf", "policy_check", "extraction", "verify", "store", "report"]
BASIC_MIN_ITEMS = 5  # fewer rule hits than this (or no exclusions) → not policy wording


def basic_id(doc_id: str) -> str:
    return f"{doc_id}-basic"


def _step(name: str, status: str, detail: str = "") -> dict:
    return {"type": "step", "step": name, "status": status, "detail": detail}


def choose_engine(doc: PdfDoc, requested: str, rerun: bool = False) -> tuple[str, str]:
    if requested == "basic":
        return "basic", "You chose Basic mode (rules, no AI)."
    if config.live_mode():
        if rerun:
            return "ai", "Re-running with AI: the saved result will be replaced."
        if extractor.has_saved(doc):
            return "ai", "Showing the saved AI result (use Re-run to refresh it)."
        return "ai", "Reading the policy with AI now."
    if extractor.has_saved(doc):
        return "ai", "Offline: showing the saved AI result for this policy."
    if requested == "ai":
        raise LiveModeRequired("No saved AI result for this file and Claude is not available.")
    return (
        "basic",
        "Offline and no saved AI result for this file, so using Basic mode (rules, no AI).",
    )


def run(
    pdf_path: str | Path,
    filename: str | None = None,
    db_path: Path | None = None,
    engine: str = "auto",
    rerun: bool = False,
    confirm_large: bool = False,
) -> Iterator[dict]:
    current = "read_pdf"
    try:
        yield _step("read_pdf", "running")
        doc = read_pdf(pdf_path, filename)
        words = sum(len(p.words) for p in doc.pages)
        yield _step("read_pdf", "done", f"{len(doc.pages)} pages, {words:,} words")

        chosen, reason = choose_engine(doc, engine, rerun)
        if rerun and chosen == "ai" and not config.live_mode():
            raise LiveModeRequired("Re-run needs Claude (Live mode).")
        needs_live_read = chosen == "ai" and (rerun or not extractor.has_saved(doc))
        if needs_live_read and words > config.LIVE_AI_MAX_WORDS and not confirm_large:
            minutes = max(1, round(words / config.LIVE_AI_WORDS_PER_MIN))
            yield {
                "type": "refused",
                "code": "large_document",
                "message": (
                    f"This PDF is large ({len(doc.pages)} pages, {words:,} words). A live AI read "
                    f"would take about {minutes} minutes. Use Basic mode now (instant, no AI), or "
                    "confirm to read it with AI."
                ),
                "minutes": minutes,
            }
            return
        yield {"type": "engine", "engine": chosen, "reason": reason}
        steps = _run_ai(doc, rerun) if chosen == "ai" else _run_basic(doc)
        for ev in steps:
            check_cancel()
            if ev["type"] == "step" and ev["status"] == "running":
                current = ev["step"]
            if ev["type"] != "_save":
                yield ev
                continue
            current = "store"
            yield _step("store", "running")
            pdf = str(Path(pdf_path).resolve())
            store.save_analysis(**ev["data"], pdf_path=pdf, db_path=db_path)
            yield _step("store", "done")
            current = "report"
            yield _step("report", "running")
            report = report_for(ev["data"]["doc_id"], db_path)
            yield _step("report", "done")
            yield {"type": "done", "doc_id": report.doc_id, "report": report.model_dump()}

    except Cancelled:
        yield _step(current, "failed", "stopped by you")
        yield {
            "type": "cancelled",
            "message": "Stopped by you. An AI step that had not finished was not saved.",
        }
    except PdfRefusal as e:
        yield _step(current, "failed", "stopped by code, no AI used")
        yield {"type": "refused", "code": e.code, "message": e.message}
    except NotAPolicy as e:
        if e.check is None:
            detail = "stopped by code (no AI used)"
        else:
            kind = e.check.policy_type.replace("_", " ")
            detail = f"AI says: {kind} ({e.check.confidence:.0%} confident)"
        yield _step(current, "failed", detail)
        yield {"type": "refused", "code": "not_a_policy", "message": e.message}
    except LiveModeRequired as e:
        yield _step(current, "failed", "needs Claude, and Live mode is off")
        yield {"type": "refused", "code": "live_mode_required", "message": str(e)}
    except ModelOutputError as e:
        yield _step(current, "failed", "the AI step did not finish")
        yield {"type": "error", "message": str(e)}
    except Exception as e:  # noqa: BLE001 — auth/network/CLI-path/corrupt-file errors
        yield _step(current, "failed", "unexpected error")
        yield {"type": "error", "message": f"{e.__class__.__name__}: {e}"}


def _run_ai(doc: PdfDoc, rerun: bool) -> Iterator[dict]:
    yield _step("policy_check", "running")
    check, check_run = check_policy(doc)
    warnings = []
    if check.policy_type != "renters":
        warnings.append(
            f"This looks like a {check.policy_type.replace('_', ' ')} policy. The prototype is "
            "built and tested for renters policies, so treat the report with extra care."
        )
    conf = f"{check.policy_type} policy ({check.confidence:.0%} confident)"
    yield _step("policy_check", "done", conf)

    if rerun:
        msg = "Re-reading the whole policy with AI…"
    else:
        msg = "Reading every coverage, exclusion and limit…"
    yield _step("extraction", "running", msg)
    extraction, extract_run = extractor.extract(doc, force=rerun)
    src = "saved result" if extract_run.cached else f"{extract_run.latency_ms / 1000:.0f}s"
    yield _step("extraction", "done", f"{len(extraction.items)} items proposed ({src})")

    yield _step("verify", "running")
    verified, dropped = verify_items(extraction.items, doc)
    yield _step("verify", "done", f"{len(verified)} verified, {len(dropped)} dropped")
    yield {
        "type": "_save",
        "data": {
            "doc_id": doc.doc_id, "sha256": doc.sha256, "filename": doc.filename, "pages": len(doc.pages),
            "policy_name": extraction.policy_name, "insurer": extraction.insurer,
            "policy_type": check.policy_type, "items": verified, "dropped": dropped,
            "runs": [r for r in (check_run, extract_run) if r is not None], "warnings": warnings,
        },
    }  # fmt: skip


def _run_basic(doc: PdfDoc) -> Iterator[dict]:
    yield _step("policy_check", "running")
    hits = keyword_hits(" ".join(p.text for p in doc.pages))
    if len(hits) < config.POLICY_KEYWORD_MIN_HITS:
        raise NotAPolicy(
            "Can't read this as an insurance policy: it has almost none of the wording a policy "
            f"contains (found {len(hits)} insurance terms)."
        )
    yield _step("policy_check", "done", f"keyword check only: {len(hits)} insurance terms")

    yield _step("extraction", "running", "Sorting clauses with rules…")
    extraction = basic.extract_basic(doc)
    yield _step("extraction", "done", f"{len(extraction.items)} clauses matched by rules")

    yield _step("verify", "running")
    verified, dropped = verify_items(extraction.items, doc)
    yield _step("verify", "done", f"{len(verified)} verified, {len(dropped)} dropped")
    if len(verified) < BASIC_MIN_ITEMS or not any(i.kind == "exclusion" for i in verified):
        raise NotAPolicy(
            "Can't read this as an insurance policy: Basic mode found too few coverage or "
            "exclusion clauses. (Without AI it can't tell a flyer or letter from policy wording.)"
        )
    yield {
        "type": "_save",
        "data": {
            "doc_id": basic_id(doc.doc_id), "sha256": doc.sha256, "filename": doc.filename,
            "pages": len(doc.pages), "policy_name": extraction.policy_name, "insurer": None,
            "policy_type": "renters (not AI-checked)", "items": verified, "dropped": dropped, "runs": [],
            "warnings": [
                ("Basic mode (no AI): clauses were found and sorted by word rules. Every quote is "
                "the policy's own text, but explanations are generic and unusual wording can be "
                "missed or put in the wrong group. Use Live mode for the full report.")
            ],
        },
    }  # fmt: skip


def report_for(doc_id: str, db_path: Path | None = None) -> Report | None:
    saved = store.load(doc_id, db_path)
    if saved is None:
        return None
    d = saved["doc"]
    base = doc_id.removesuffix("-basic")
    return build_report(
        doc_id=doc_id,
        filename=d["filename"],
        policy_name=d["policy_name"] or d["filename"],
        insurer=d["insurer"],
        policy_type=d["policy_type"],
        items=saved["items"],
        dropped=saved["dropped"],
        runs=saved["runs"],
        warnings=d["warnings"],
        engine="basic" if doc_id.endswith("-basic") else "ai",
        analysed_at=d["created_at"],
        has_ai=store.exists(base, db_path),
        has_basic=store.exists(basic_id(base), db_path),
    )


def run_to_end(
    pdf_path: str | Path, filename: str | None = None, db_path: Path | None = None, **kw
) -> dict:
    """Run the pipeline and return the last event (done / refused / error)."""
    last: dict = {}
    for ev in run(pdf_path, filename, db_path, **kw):
        last = ev
    return last
