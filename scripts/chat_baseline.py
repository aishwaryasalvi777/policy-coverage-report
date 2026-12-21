"""Brief Section 8: turn the assumption "a plain chat misses or misquotes things" into an observation.

Sends the policy text to Claude with a plain "give me a full coverage report with citations"
prompt, N times (default 3), exactly like a person would in a chat app. Then, with code:
  * extracts every quoted passage from each answer and checks it against the PDF (same verifier
    normalisation as the product), and
  * checks which common gap topics each run mentions at all,
and writes results to docs/baseline_<doc>.json. Costs real money; needs credentials.

usage: uv run python scripts/chat_baseline.py samples/lemonade_renters_2.0.pdf [-n 3]
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from policy_report import config, llm
from policy_report.pdf_reader import norm_tokens, read_pdf

ROOT = Path(__file__).resolve().parents[1]
GAP_WORDS = {
    "flood": ["flood"],
    "earthquake": ["earthquake"],
    "sewer_backup": ["sewer", "backup", "back up", "backs up"],
    "mold": ["mold", "mould"],
    "roommate_property": ["roommate"],
    "business_property": ["business"],
    "high_value_items": ["jewelry", "jewellery", "valuable"],
    "pets_dog_bite": ["dog", "animal"],
    "theft_from_vehicle": ["car", "vehicle"],
    "short_term_rental": ["airbnb", "short-term", "rent out", "renting out"],
}


def quotes_in(text: str) -> list[str]:
    found = re.findall(r"[\"“]([^\"”]{25,400})[\"”]", text)
    return [q.strip() for q in found]


def quote_in_pdf(q: str, all_text: str) -> bool:
    return " ".join(norm_tokens(q)) in all_text


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("pdf")
    ap.add_argument("-n", type=int, default=3)
    args = ap.parse_args()
    if not config.live_mode():
        raise SystemExit("Needs a Claude backend (ANTHROPIC_API_KEY, or the Claude CLI signed in).")

    pdf = Path(args.pdf)
    doc = read_pdf(pdf)
    all_text = " ".join(" ".join(norm_tokens(p.text)) for p in doc.pages)
    step = config.BASELINE
    # Same input the product's own extraction gets (page-tagged text), asked the way a person
    # would ask in a chat app. Each call is fresh: nothing is saved or reused between runs.
    user_text = f"<policy>\n{doc.tagged_text()}\n</policy>\n\n{llm.prompt(step.prompt_version)}"
    system = "You are a helpful assistant."
    print(f"backend: {config.backend()} · model: {step.model} · {args.n} runs on {pdf.name}")
    runs = []
    for i in range(args.n):
        text, stat = llm.text_call(
            step_name=f"baseline_{i + 1}", step=step, system=system, user_text=user_text
        )
        qs = quotes_in(text)
        bad = [q for q in qs if not quote_in_pdf(q, all_text)]
        low = text.lower()
        gaps = {t: any(w in low for w in ws) for t, ws in GAP_WORDS.items()}
        runs.append(
            {
                "run": i + 1,
                "seconds": round(stat.latency_ms / 1000, 1),
                "cost_usd": stat.cost_usd,
                "output_tokens": stat.output_tokens,
                "quotes": len(qs),
                "quotes_not_in_pdf": bad,
                "gap_topics_mentioned": gaps,
                "answer": text,
            }
        )
        print(
            f"run {i + 1}: {len(qs)} quotes, {len(bad)} not found in PDF, "
            f"{sum(gaps.values())}/{len(gaps)} gap topics mentioned, "
            f"{stat.latency_ms / 1000:.0f}s, ${stat.cost_usd:.3f}"
        )

    mentioned = [{t for t, v in r["gap_topics_mentioned"].items() if v} for r in runs]
    inconsistent = sorted(set.union(*mentioned) - set.intersection(*mentioned))
    never = sorted(set(GAP_WORDS) - set.union(*mentioned))
    summary = {
        "pdf": pdf.name,
        "model": step.model,
        "backend": config.backend(),
        "runs": runs,
        "topics_mentioned_in_some_runs_but_not_others": inconsistent,
        "topics_never_mentioned": never,
    }
    out = ROOT / "docs" / f"baseline_{pdf.stem}.json"
    out.write_text(json.dumps(summary, indent=2, ensure_ascii=False))
    print(f"mentioned in some runs but not others: {inconsistent or 'none'}")
    print(f"never mentioned in any run: {never or 'none'}")
    print(f"wrote {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
