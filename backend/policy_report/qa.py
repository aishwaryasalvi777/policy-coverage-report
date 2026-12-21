"""Step 8 — scenario Q&A grounded only on stored, verified items.

Why AI here: matching a real-life story ("the upstairs unit leaked and ruined my TV") to the
right mix of coverages, exclusions and limits is reasoning over language. The model never sees
the raw policy — only items whose quotes code already verified — and code then checks every id
it cites. An answer with no valid citation is downgraded to "can't determine".
"""

from __future__ import annotations

import hashlib
import json
import re

from . import config, llm
from .schemas import QAOutput, QAResult, RunStat, VerifiedItem

DEFAULT_ASK = "Does my policy cover this situation, and which limit or deductible would apply?"


def _items_block(items: list[VerifiedItem]) -> str:
    rows = [
        {
            "id": i.id,
            "kind": i.kind,
            "topic": i.topic,
            "title": i.title,
            "plain_english": i.plain_english,
            "amount": i.amount,
            "deductible": i.deductible,
            "page": i.page,
            "section": i.section,
            "quote": i.quote,
        }
        for i in items
    ]
    return "<items>\n" + "\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n</items>"


def normalise_question(q: str) -> str:
    return " ".join(q.lower().split()).rstrip("?")


_DOLLARS = re.compile(r"\$\s?\d[\d,]*(?:\.\d+)?")


def _amounts(text: str) -> set[int]:
    return {int(float(m.replace("$", "").replace(",", "").strip())) for m in _DOLLARS.findall(text)}


def guard(out: QAOutput, items: dict[str, VerifiedItem]) -> tuple[QAOutput, list[str]]:
    """Deterministic checks on an answer (AI or rules). Pure function — unit-tested.

    * citations must be real, verified items; an answer with none becomes "can't determine";
    * "covered" backed only by exclusions becomes "can't determine";
    * every $ amount in the explanation must come from the cited clauses (or be a sum or
      difference of two of them, e.g. limit minus deductible); otherwise a visible warning.
    """
    notes: list[str] = []
    cited = [c for c in out.cited_item_ids if c in items]
    bad = [c for c in out.cited_item_ids if c not in items]
    if bad:
        notes.append(f"Removed citations to unknown items: {', '.join(bad)}")
    verdict, explanation, ask = out.verdict, out.explanation, out.ask_agent
    if verdict != "cant_determine" and not cited:
        notes.append(
            f"Answer '{verdict}' had no verified clause behind it, so it was changed to can't determine."
        )
        verdict = "cant_determine"
        explanation = "No verified clause in this policy supports a clear answer. " + explanation
    if verdict == "covered" and cited and all(items[c].kind == "exclusion" for c in cited):
        notes.append(
            "Answer said 'covered' but cited only exclusions, so it was changed to can't determine."
        )
        verdict = "cant_determine"
    known: set[int] = set()
    for c in cited:
        i = items[c]
        known |= _amounts(" ".join(filter(None, [i.amount, i.deductible, i.quote])))
    known |= {a + b for a in known for b in known} | {abs(a - b) for a in known for b in known}
    unknown = sorted(_amounts(explanation) - known)
    if unknown:
        shown = ", ".join(f"${n:,}" for n in unknown)
        notes.append(
            f"The answer mentions {shown}, which is not in the cited clauses. Check before relying on it."
        )
    if verdict in ("cant_determine", "partial") and not ask:
        ask = DEFAULT_ASK
    return QAOutput(
        verdict=verdict, explanation=explanation, cited_item_ids=cited, ask_agent=ask
    ), notes


def items_fingerprint(items: list[VerifiedItem]) -> str:
    """Identifies exactly what the model was shown (ids, kinds, amounts, wording …). Any change —
    a Re-run, a corrected amount — changes it, so a saved answer is never served for other items."""
    return hashlib.sha256(_items_block(items).encode()).hexdigest()[:16]


def cache_extra(question: str, items: list[VerifiedItem]) -> str:
    q = hashlib.sha256(normalise_question(question).encode()).hexdigest()[:16]
    return f"q:{q}|items:{items_fingerprint(items)}"


def has_saved_answer(question: str, items: list[VerifiedItem], doc_sha: str) -> bool:
    return llm.cached(doc_sha, config.QA, cache_extra(question, items))


def answer(
    question: str, items: list[VerifiedItem], doc_sha: str, engine: str = "ai"
) -> tuple[QAResult, RunStat]:
    """engine="ai": saved answer, else a live AI answer, else (offline) the Basic rules answer.
    engine="basic": rules only. Every path goes through the same citation guard."""
    if engine == "ai" and (config.live_mode() or has_saved_answer(question, items, doc_sha)):
        out, stat = llm.structured_call(
            step_name="qa",
            step=config.QA,
            output_model=QAOutput,
            system=llm.prompt(config.QA.prompt_version),
            content=[
                # identical for every question about this policy → prompt-cache it (API backend)
                {
                    "type": "text",
                    "text": _items_block(items),
                    "cache_control": {"type": "ephemeral"},
                },
                {"type": "text", "text": f"<question>{question}</question>"},
            ],
            doc_sha=doc_sha,
            extra_key=cache_extra(question, items),
        )
        source = "saved" if stat.cached else "live"
        used = "ai"
    else:
        from .basic import answer_basic

        out = answer_basic(question, items)
        stat = RunStat(step="qa", model="rules (no AI)", backend="none", cached=False)
        source, used = "basic", "basic"
    checked, notes = guard(out, {i.id: i for i in items})
    if used == "basic" and engine == "ai":
        notes.insert(0, "Offline with no saved AI answer, so Basic rules answered (no AI).")
    return (
        QAResult(
            question=question, **checked.model_dump(), guard_notes=notes, engine=used, source=source
        ),
        stat,
    )
