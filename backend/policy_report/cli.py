"""Command line: `policy-report analyze <pdf>` and `policy-report ask <doc_id> "<question>"`."""

from __future__ import annotations

import argparse
import json
import sys

from . import config, pipeline, qa, store
from .llm import LiveModeRequired, ModelOutputError
from .schemas import Report

ICON = {
    "covered": "COVERED",
    "not_covered": "NOT COVERED",
    "partial": "PARTIAL",
    "cant_determine": "CAN'T DETERMINE",
}


def _print_report(r: Report) -> None:
    print(f"\nCOVERAGE REPORT — {r.policy_name}" + (f" ({r.insurer})" if r.insurer else ""))
    print(f"doc_id {r.doc_id} · {r.engine.upper()} · {r.source} · file: {r.filename}")
    for w in r.warnings:
        print(f"! {w}")
    for title, lines in [
        ("COVERED", r.covered),
        ("NOT COVERED", r.not_covered),
        ("WATCH-OUTS", r.watch_outs),
        ("KEY DEFINITIONS", r.definitions),
    ]:
        print(f"\n== {title} ({len(lines)})")
        for ln in lines:
            amt = f" [{ln.amount}]" if ln.amount else ""
            print(f"  [{ln.item_id}] {ln.title}{amt} — p.{ln.page}, {ln.section}")
            print(f"        {ln.detail}")
    print(f"\n== NOT MENTIONED IN THIS POLICY ({len(r.not_mentioned)})")
    for ln in r.not_mentioned:
        print(f"  {ln.title} → ask your agent: “{ln.ask_agent}”")
    print(f"\n== AUDIT: {len(r.dropped)} item(s) dropped by the citation check")
    for d in r.dropped:
        print(f"  - {d.item.get('title')}: {d.reason}")
    cost = sum(x.cost_usd for x in r.runs)
    print("\n== RUNS")
    for x in r.runs:
        src = "cache" if x.cached else f"{x.latency_ms / 1000:.1f}s"
        print(
            f"  {x.step:<13} {x.model:<18} in {x.input_tokens:>6} out {x.output_tokens:>6} ${x.cost_usd:.4f} ({src})"
        )
    print(f"  total cost of the original runs: ${cost:.4f}")


def cmd_analyze(args) -> int:
    for ev in pipeline.run(args.pdf, engine=args.engine, rerun=args.rerun):
        if ev["type"] == "engine":
            print(f"  engine: {ev['engine']} ({ev['reason']})", file=sys.stderr)
        elif ev["type"] == "step":
            mark = "…" if ev["status"] == "running" else "✓"
            if ev["status"] == "done" or args.verbose:
                print(f"{mark} {ev['step']:<13} {ev['detail']}", file=sys.stderr)
        elif ev["type"] == "refused":
            print(f"\n✗ REFUSED ({ev['code']}): {ev['message']}")
            return 2
        elif ev["type"] == "error":
            print(f"\n✗ ERROR: {ev['message']}")
            return 1
        elif ev["type"] == "done":
            report = Report.model_validate(ev["report"])
            if args.json:
                print(json.dumps(ev["report"], indent=2))
            else:
                _print_report(report)
    return 0


def cmd_ask(args) -> int:
    saved = store.load(args.doc_id)
    if saved is None:
        print(f"No analysed document with id {args.doc_id}. Run `analyze` first.")
        return 1
    try:
        engine = "basic" if args.doc_id.endswith("-basic") else "ai"
        result, run = qa.answer(
            args.question, saved["items"], saved["doc"]["sha256"], engine=engine
        )
    except (LiveModeRequired, ModelOutputError) as e:
        print(f"✗ {e}")
        return 2
    store.add_run(args.doc_id, run)
    store.save_qa(args.doc_id, result)
    print(f"\nQ: {result.question}")
    print(f"→ {ICON[result.verdict]}  ({result.engine}, {result.source})")
    print(f"  {result.explanation}")
    if result.cited_item_ids:
        by_id = {i.id: i for i in saved["items"]}
        for cid in result.cited_item_ids:
            i = by_id[cid]
            print(f"  [{cid}] p.{i.page} {i.section}: “{i.quote}”")
    if result.ask_agent:
        print(f"  Ask your agent: “{result.ask_agent}”")
    for n in result.guard_notes:
        print(f"  (guard) {n}")
    return 0


def main() -> int:
    p = argparse.ArgumentParser(
        prog="policy-report", description="Verified renters-insurance coverage report."
    )
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("analyze", help="Analyse a policy PDF")
    a.add_argument("pdf")
    a.add_argument("--json", action="store_true", help="Print the report as JSON")
    a.add_argument("-v", "--verbose", action="store_true")
    a.add_argument("--engine", choices=["auto", "ai", "basic"], default="auto")
    a.add_argument("--rerun", action="store_true", help="Ignore the saved AI result and re-run")
    q = sub.add_parser("ask", help="Ask a scenario question about an analysed policy")
    q.add_argument("doc_id")
    q.add_argument("question")
    sub.add_parser("docs", help="List analysed documents")
    args = p.parse_args()
    mode = (
        f"LIVE via {config.backend()}"
        if config.live_mode()
        else "OFFLINE (saved AI results + Basic rules)"
    )
    print(f"[{mode}]", file=sys.stderr)
    if args.cmd == "analyze":
        return cmd_analyze(args)
    if args.cmd == "ask":
        return cmd_ask(args)
    for d in store.list_documents():
        print(f"{d['doc_id']}  {d['filename']}  {d['policy_name']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
