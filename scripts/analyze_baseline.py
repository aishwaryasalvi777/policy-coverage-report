"""Grade the plain-chat baseline answers (docs/baseline_<doc>.json) with the product's own checks.

No AI calls. For every quoted passage in each saved chat answer:
  exact        found word for word in the PDF (whole words, normalised)
  near         found with a fuzzy score >= 90 and no number / negation change: formatting-level
  changed      found with a fuzzy score >= 90 BUT a number or a not/no/except-type word differs:
               a quote that says something the policy does not
  not_found    best match below 90: paraphrased, stitched together, or invented
Quotes containing "…" / "..." are split and each fragment is graded; the worst fragment counts.

It also checks, with word-boundary patterns, which common gap topics each answer mentions and
whether the answer ever says outright that the policy is silent on something.

usage: uv run python scripts/analyze_baseline.py samples/lemonade_renters_2.0.pdf
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from policy_report import config
from policy_report.pdf_reader import norm_tokens, read_pdf
from policy_report.report import GAP_CHECKLIST
from policy_report.verifier import _critical_difference, _find, _token_stream

ROOT = Path(__file__).resolve().parents[1]
RANK = {"exact": 0, "near": 1, "changed": 2, "not_found": 3}

GAP_PATTERNS = {
    "flood": r"\bflood",
    "earthquake": r"earthquake|earth movement",
    "sewer_backup": r"sewer|drain|back(?:s|ed)?[- ]?up",
    "mold": r"\bmou?ld\b",
    "roommate_property": r"roommate|room-mate",
    "business_property": r"\bbusiness\b",
    "high_value_items": r"jewel|valuable|watch(?:es)?\b",
    "pets_dog_bite": r"\bdogs?\b|\banimals?\b|\bpets?\b",
    "theft_from_vehicle": r"\bcars?\b|\bvehicles?\b|automobile",
    "short_term_rental": r"airbnb|short[- ]term|rent(?:ing)? (?:out|it out)",
}
SILENCE = re.compile(
    r"(?:does not|doesn['’]t|do not|don['’]t|did not) (?:mention|say|address|specif|cover[^.]{0,30}explicit)"
    r"|not (?:mentioned|addressed|specified|explicitly)|\bsilent\b|no mention|isn['’]t mentioned",
    re.IGNORECASE,
)
DOLLARS = re.compile(r"\$\s?\d[\d,]*")


def quotes_in(text: str) -> list[str]:
    """Quoted passages, paired within one line only (a stray quote mark must not pair with one
    several lines away) and only if they read like a sentence fragment: at least 6 words, and
    starting with a letter, digit or $ (not markup like "*)" caught between two quotes)."""
    found: list[str] = []
    for line in text.splitlines():
        for q in re.findall(r"\"([^\"\n]{20,500})\"|“([^”\n]{20,500})”", line):
            frag = (q[0] or q[1]).strip()
            if len(frag.split()) >= 6 and re.match(r"[A-Za-z0-9$]", frag):
                found.append(frag)
    return found


def grade(quote: str, toks: list[str]) -> str:
    worst = "exact"
    frags = [f for f in re.split(r"…|\.\.\.", quote) if len(norm_tokens(f)) >= 4]
    for frag in frags or [quote]:
        q = norm_tokens(frag)
        if len(q) < 4:
            continue
        found = _find(q, toks)
        if not found:
            g = "not_found"
        else:
            score, exact, s, e = found
            if exact:
                g = "exact"
            elif score < config.QUOTE_FUZZY_MIN:
                g = "not_found"
            elif _critical_difference(q, toks[s:e]):
                g = "changed"
            else:
                g = "near"
        if RANK[g] > RANK[worst]:
            worst = g
    return worst


def spans_of(quotes: list[str], toks: list[str]) -> list[tuple[int, int]]:
    """(start, end) token spans in the whole PDF for quotes found exactly."""
    out = []
    for q in quotes:
        for frag in (f for f in re.split(r"…|\.\.\.", q) if len(norm_tokens(f)) >= 4):
            qt = norm_tokens(frag)
            found = _find(qt, toks)
            if found and found[1]:
                out.append((found[2], found[3]))
    return out


def overlaps(a: tuple[int, int], b: tuple[int, int]) -> bool:
    return a[0] < b[1] and b[0] < a[1]


def main(pdf: Path) -> None:
    doc = read_pdf(pdf)
    toks, _, _ = _token_stream(doc, list(range(1, len(doc.pages) + 1)))
    path = ROOT / "docs" / f"baseline_{pdf.stem}.json"
    data = json.loads(path.read_text())
    policy_text = " ".join(p.text for p in doc.pages)
    policy_topics = {
        t for t, rx in GAP_PATTERNS.items() if re.search(rx, policy_text, re.IGNORECASE)
    }
    gaps = [t for t in GAP_CHECKLIST if t not in policy_topics]
    print(f"{pdf.name}: policy never mentions → {gaps}")

    # the product's verified items for this PDF (from the saved AI result), as token spans
    from policy_report import extractor
    from policy_report.verifier import verify_items

    product_items, _ = verify_items(extractor.extract(doc)[0].items, doc)
    product_spans = [sp for it in product_items for sp in spans_of([it.quote], toks)]
    rows = []
    run_spans = []
    for r in data["runs"]:
        qs = quotes_in(r["answer"])
        grades = [grade(q, toks) for q in qs]
        cnt = {k: grades.count(k) for k in RANK}
        sp = spans_of(qs, toks)
        run_spans.append(sp)
        covered = sum(any(overlaps(ps, c) for c in sp) for ps in product_spans)
        mentioned = {
            t for t, rx in GAP_PATTERNS.items() if re.search(rx, r["answer"], re.IGNORECASE)
        }
        silent = [m.group(0) for m in SILENCE.finditer(r["answer"])]
        amounts = {a.replace(" ", "") for a in DOLLARS.findall(r["answer"])}
        row = {
            "run": r["run"],
            "quotes": len(qs),
            **cnt,
            "product_items_quoted_by_chat": covered,
            "product_items_total": len(product_spans),
            "bad_quote_pct": round(100 * (cnt["changed"] + cnt["not_found"]) / max(1, len(qs))),
            "gaps_flagged_as_missing": sorted(set(gaps) & mentioned & set()),  # filled below
            "gap_topics_mentioned": sorted(mentioned),
            "gaps_never_mentioned": sorted(set(gaps) - mentioned),
            "says_policy_is_silent": len(silent),
            "dollar_amounts": sorted(amounts),
            "examples_not_found": [q for q, g in zip(qs, grades) if g == "not_found"][:3],
            "examples_changed": [q for q, g in zip(qs, grades) if g == "changed"][:3],
            "seconds": r.get("seconds"),
            "cost_usd": r.get("cost_usd"),
        }
        rows.append(row)
        print(
            f"run {r['run']}: {len(qs)} quotes → exact {cnt['exact']}, near {cnt['near']}, "
            f"CHANGED {cnt['changed']}, NOT FOUND {cnt['not_found']} ({row['bad_quote_pct']}% bad) | "
            f"policy gaps never mentioned: {row['gaps_never_mentioned']} | "
            f"'policy is silent' statements: {len(silent)}"
        )
    union = [any(overlaps(ps, c) for sp in run_spans for c in sp) for ps in product_spans]
    inter = [all(any(overlaps(ps, c) for c in sp) for sp in run_spans) for ps in product_spans]
    print(
        f"of the product's {len(product_spans)} verified clauses: chat run 1/2/3 quoted "
        f"{'/'.join(str(r['product_items_quoted_by_chat']) for r in rows)}; "
        f"any run: {sum(union)}; every run: {sum(inter)}"
    )
    key_recall = None
    if pdf.stem == "synthetic_renters":
        sys.path.insert(0, str(ROOT / "scripts"))
        from samples_content import SYNTHETIC_ANSWER_KEY

        near = 25  # a rule counts as covered if a chat quote sits within this many words of it
        key_recall = []
        for sp in run_spans:
            hit = 0
            for _kind, _topic, phrase in SYNTHETIC_ANSWER_KEY:
                f = _find(norm_tokens(phrase), toks)
                if f and any(c[0] < f[3] + near and f[2] < c[1] + near for c in sp):
                    hit += 1
            key_recall.append(hit)
        n = len(SYNTHETIC_ANSWER_KEY)
        print(
            f"hand-written answer key ({n} rules): chat run 1/2/3 quoted the clause for "
            f"{'/'.join(str(h) for h in key_recall)} (product: {n})"
        )
    amt_sets = [set(r["dollar_amounts"]) for r in rows]
    only_some = sorted(set.union(*amt_sets) - set.intersection(*amt_sets))
    print(
        f"dollar amounts in every run: {len(set.intersection(*amt_sets))}; in only some runs: {only_some}"
    )
    data["analysis"] = {
        "policy_never_mentions": gaps,
        "runs": rows,
        "dollar_amounts_in_only_some_runs": only_some,
        "answer_key_rules_covered_per_run": key_recall,
        "product_clauses_total": len(product_spans),
        "product_clauses_quoted_by_any_run": sum(union),
        "product_clauses_quoted_by_every_run": sum(inter),
        "grading": "exact / near (fuzzy>=90, no number or negation change) / changed / not_found",
    }
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False))
    print(f"analysis written into {path.relative_to(ROOT)}")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
