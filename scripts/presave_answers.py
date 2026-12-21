"""Save AI answers to the suggested questions for each AI-analysed sample (so Offline shows them).

Sequential, one call at a time, through the same per-result lock as the server — safe to run
while the server is up. Skips answers that are already saved. Needs a live Claude backend.

usage: uv run python scripts/presave_answers.py
"""

from __future__ import annotations

import sys

from policy_report import config, pipeline, qa, store
from policy_report.api import QUESTIONS, SAMPLES

POLICIES = [n for n in SAMPLES if n.endswith("renters.pdf") or n.startswith("lemonade")]


def main() -> int:
    if not config.live_mode():
        print("Needs a live Claude backend (API key or Claude CLI).")
        return 1
    for name in POLICIES:
        path = config.SAMPLES_DIR / name
        if not path.exists():
            print(f"skip {name}: not downloaded")
            continue
        ev = pipeline.run_to_end(path, engine="ai")  # uses the saved extraction; refreshes the DB
        if ev.get("type") != "done":
            print(f"skip {name}: {ev.get('message')}")
            continue
        doc_id = ev["doc_id"]
        saved = store.load(doc_id)
        for q in QUESTIONS:
            if qa.has_saved_answer(q, saved["items"], saved["doc"]["sha256"]):
                print(f"have  {name:<28} {q[:50]}")
                continue
            result, run = qa.answer(q, saved["items"], saved["doc"]["sha256"], engine="ai")
            store.add_run(doc_id, run)
            print(
                f"saved {name:<28} {q[:50]:<50} → {result.verdict} ({run.latency_ms / 1000:.0f}s)"
            )
    return 0


if __name__ == "__main__":
    sys.exit(main())
