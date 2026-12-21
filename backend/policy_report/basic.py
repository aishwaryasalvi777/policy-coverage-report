"""Basic mode: a rules-only engine that needs no AI at all (the offline backup).

Extraction: split each page into clauses, sort them with fixed phrase rules (exclusion /
limit / condition / coverage), and tag topics with a word list. Every quote is the policy's own
clause text, so it passes the same citation check as AI items and can be highlighted.

Q&A: map the question to topics with the same word list, collect every matching verified item,
and combine them: exclusions only → not covered; coverage + a limit, condition or exclusion →
partly; coverage only → covered; nothing → can't determine (+ a question for the agent).

Trade-offs (shown in the UI): misses clauses phrased in unusual ways, can't explain in plain
English, can't reason about a story. It exists so the product still works, honestly labelled,
when no AI is available, and as the measured baseline the AI has to beat.
"""

from __future__ import annotations

import re

from .pdf_reader import PdfDoc
from .report import GAP_CHECKLIST
from .schemas import ExtractedItem, ExtractionOutput, QAOutput, VerifiedItem

# --- topic lexicon: shared by clause tagging and question matching -------------------------
# Order matters: specific topics before general ones (theft_from_vehicle before theft).
TOPIC_WORDS: dict[str, list[str]] = {
    "flood": [r"flood", r"surface water", r"tidal water", r"overflow of a body of water"],
    "earthquake": [r"earthquake", r"earth movement", r"landslide", r"sinkhole", r"volcanic"],
    "sewer_backup": [r"sewer", r"drain", r"sump pump", r"back(?:s|ed)? ?up"],
    "water_gradual": [r"continuous or repeated", r"seepage", r"over a period of weeks", r"gradual"],
    "water_sudden": [
        r"sudden and accidental discharge",
        r"burst pipe",
        r"appliance leak",
        r"discharge of water",
        r"leak",
    ],
    "mold": [r"mou?ld", r"fungus", r"wet rot"],
    "theft_from_vehicle": [
        r"(?:unattended|locked) (?:motor )?vehicle",
        r"stolen from (?:a|an|your) (?:car|vehicle)",
        r"from (?:my|your|the) car",
    ],
    "high_value_items": [
        r"jewel(?:le)?ry",
        r"watch(?:es)?",
        r"furs?\b",
        r"precious",
        r"silverware",
        r"art\b",
        r"valuables?",
    ],
    "electronics": [
        r"laptops?",
        r"tablets?",
        r"cameras?",
        r"computers?",
        r"phones?",
        r"electronic",
        r"\btv\b",
        r"television",
    ],
    "business_property": [r"business", r"work equipment", r"used for work"],
    "roommate_property": [r"roommates?", r"room-?mate"],
    "pets_dog_bite": [r"\bdogs?\b", r"animal", r"\bpets?\b", r"\bbite"],
    "short_term_rental": [r"airbnb", r"short[- ]term", r"rent(?:ing)? (?:it|my home|the home|out)"],
    "loss_of_use": [r"loss of use", r"living expenses", r"unfit to live", r"unlivable", r"hotel"],
    "medical_payments": [r"medical (?:payments|expenses|bills)"],
    "liability": [
        r"liabilit",
        r"legally liable",
        r"bodily injury",
        r"sue[ds]?\b",
        r"lawsuit",
        r"injur",
    ],
    "fire_smoke": [r"\bfire\b", r"smoke", r"lightning"],
    "wind_hail": [r"windstorm", r"\bhail\b", r"\bwind\b", r"storm"],
    "theft": [r"theft", r"stolen", r"burglar", r"robbe"],
    "vehicles": [r"motor vehicle", r"\bcars?\b", r"automobile"],
    "intentional_acts": [r"intent(?:ional)?", r"on purpose"],
    "wear_and_tear": [r"wear and tear", r"deteriorat", r"mechanical breakdown"],
    "pests": [r"insects?", r"rodents?", r"vermin", r"termites?", r"bed ?bugs?"],
    "deductible": [r"deductible"],
    "who_is_insured": [r'"?insured"? means', r'"?you"? and "?your"? mean'],
    "claims_process": [
        r"notice",
        r"notify",
        r"proof of loss",
        r"inventory",
        r"within \d+ (?:hours|days)",
        r"suit against us",
    ],
    "cancellation": [r"cancel"],
    "personal_property": [r"personal property", r"belongings", r"your stuff"],
}
_TOPIC_RX = {t: re.compile("|".join(ws), re.IGNORECASE) for t, ws in TOPIC_WORDS.items()}

# --- clause kind rules (first match wins) --------------------------------------------------
KIND_RULES: list[tuple[str, re.Pattern]] = [
    (
        "exclusion",
        re.compile(
            r"we do not (?:cover|pay)|we don['’]t (?:cover|pay)|not covered|is excluded|are excluded|exclusions?\b|does not apply|do not apply|not an? insured|is not covered",
            re.IGNORECASE,
        ),
    ),
    (
        "condition",
        re.compile(
            r"\bonly if\b|\byou must\b|\bmust (?:give|notify|report|file|prepare|show)|within \d+ (?:hours|days)|\bvoid\b|no action can be brought|we may cancel|duties after loss",
            re.IGNORECASE,
        ),
    ),
    (
        "coverage",
        re.compile(
            r"\bwe (?:will |do )?(?:cover|pay|protect)\b|\bis covered\b|\bare covered\b|\binsured against\b|perils insured",
            re.IGNORECASE,
        ),
    ),
    (
        "limit",
        re.compile(
            r"\$\s?\d[\d,]*|\blimit(?:s|ed)?\b|\bup to\b|\bmaximum\b|\bdeductible\b", re.IGNORECASE
        ),
    ),
    ("definition", re.compile(r'"[^"]+" means|\bmeans\b.*\binsured\b', re.IGNORECASE)),
]

KIND_TEXT = {
    "coverage": "The policy says this is covered.",
    "exclusion": "The policy says this is not covered.",
    "limit": "There is a cap, special limit or deductible here.",
    "condition": "You must do (or avoid) something here, or a claim can be refused or reduced.",
    "definition": "This definition changes who or what the policy covers.",
}

MIN_WORDS, MAX_WORDS = 6, 45
_AMOUNT = re.compile(r"\$\s?\d[\d,]*(?:\.\d+)?")


SECTION_KIND = [
    (
        "exclusion",
        re.compile(r"exclusion|do not cover|not covered|losses we do not", re.IGNORECASE),
    ),
    ("condition", re.compile(r"condition|duties|what you must do", re.IGNORECASE)),
    ("definition", re.compile(r"definition", re.IGNORECASE)),
]
_LIST_ITEM = re.compile(r"^(?:\d+\.|[a-z][.)])\s")


def section_kind(section: str) -> str | None:
    for kind, rx in SECTION_KIND:
        if rx.search(section):
            return kind
    return None


def topics_in(text: str) -> list[str]:
    return [t for t, rx in _TOPIC_RX.items() if rx.search(text)]


def kind_of(clause: str) -> str | None:
    for kind, rx in KIND_RULES:
        if rx.search(clause):
            return kind
    return None


def _is_heading(line: str) -> bool:
    words = line.split()
    return (
        1 <= len(words) <= 10
        and not line.endswith((".", ",", ";", ":"))
        and not _LIST_ITEM.match(line + " ")
        and (line[0].isupper() or line.lower().startswith("section"))
        and not _AMOUNT.search(line)
    )


_BARE_MARKER = re.compile(r"^(?:\d+\.|[a-z][.)])$")


def _clauses(page_text: str) -> list[tuple[str, str]]:
    """(section heading, clause) pairs. Clauses end at . ; : — list markers on their own line
    ("1.") are joined to the text that follows them."""
    section, out, buf = "", [], []
    marker = ""
    for raw in page_text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if _BARE_MARKER.match(line):
            marker = line + " "
            continue
        if not buf and not marker and _is_heading(line):
            section = line
            continue
        buf.append(marker + line)
        marker = ""
        if line.endswith((".", ";", ":")):
            out.extend((section, c) for c in _split(" ".join(buf)))
            buf = []
    if buf:
        out.extend((section, c) for c in _split(" ".join(buf)))
    return out


def _split(text: str) -> list[str]:
    parts = re.split(r"(?<=[.;])\s+(?=(?:\d+\.|[a-z]\)|[A-Z(\"“]))", text)
    clauses = []
    for p in parts:
        w = p.split()
        if len(w) < MIN_WORDS:
            continue
        clauses.append(
            " ".join(w[:MAX_WORDS])
        )  # long clauses: keep the start, still an exact quote
    return clauses


def extract_basic(doc: PdfDoc) -> ExtractionOutput:
    items: list[ExtractedItem] = []
    seen: set[str] = set()
    lead_in: str | None = None  # kind of a clause ending in ":" that introduces a numbered list
    for page in doc.pages:
        for section, clause in _clauses(page.text):
            kind = kind_of(clause)
            inherited = lead_in if _LIST_ITEM.match(clause) else None
            sec = section_kind(section)
            # a list item / clause in an Exclusions or Conditions section takes that kind unless
            # it carries its own amount (then it's a limit inside that section, e.g. "mold up to ,000")
            if (
                (inherited or sec)
                and kind in (None, "coverage", "limit")
                and not _AMOUNT.search(clause)
            ):
                kind = inherited or sec
            if clause.rstrip().endswith(":"):
                lead_in = kind
            elif not _LIST_ITEM.match(clause):
                lead_in = None  # a normal sentence ends the list
            if kind is None:
                continue
            key = clause.lower()
            if key in seen:
                continue
            seen.add(key)
            ts = topics_in(clause) or ["other"]
            topic = ts[0]
            amounts = _AMOUNT.findall(clause) if kind == "limit" else []
            label = topic.replace("_", " ").capitalize()
            items.append(
                ExtractedItem(
                    kind=kind,
                    topic=topic,
                    title=f"{label}: {kind}",
                    plain_english=KIND_TEXT[kind],
                    amount=amounts[0] if amounts else None,
                    deductible=amounts[0] if amounts and topic == "deductible" else None,
                    page=page.number,
                    section=section or "(no heading found)",
                    quote=clause,
                )
            )
    first_line = next(
        (ln.strip() for ln in doc.pages[0].text.splitlines() if len(ln.strip()) > 8), doc.filename
    )
    return ExtractionOutput(policy_name=first_line[:80], insurer=None, items=items)


# --- Q&A -----------------------------------------------------------------------------------


def answer_basic(question: str, items: list[VerifiedItem]) -> QAOutput:
    q_topics = [t for t in topics_in(question) if t not in ("personal_property", "other")]
    if not q_topics:
        return QAOutput(
            verdict="cant_determine",
            explanation="Basic mode couldn't match your question to a topic it knows. Try naming the item and what happened (e.g. 'laptop stolen from car').",
            cited_item_ids=[],
            ask_agent=None,
        )
    rel = [i for i in items if i.topic in q_topics or set(q_topics) & set(topics_in(i.quote))]
    matched = {i.topic for i in rel} | {t for i in rel for t in topics_in(i.quote)}
    gaps = [GAP_CHECKLIST[t][1] for t in q_topics if t in GAP_CHECKLIST and t not in matched]
    if not rel:
        return QAOutput(
            verdict="cant_determine",
            explanation=(
                "The policy doesn't mention: "
                + ", ".join(t.replace("_", " ") for t in q_topics)
                + ". Don't assume either way."
            ),
            cited_item_ids=[],
            ask_agent=gaps[0] if gaps else None,
        )
    by = {
        k: [i for i in rel if i.kind == k] for k in ("coverage", "exclusion", "limit", "condition")
    }
    if by["exclusion"] and not by["coverage"]:
        verdict = "not_covered"
    elif by["coverage"] and (by["exclusion"] or by["limit"] or by["condition"]):
        verdict = "partial"
    elif by["coverage"]:
        verdict = "covered"
    else:
        verdict = "partial" if (by["limit"] or by["condition"]) else "cant_determine"

    def names(xs):
        return "; ".join(f"{i.title} (p.{i.page})" for i in xs[:4])

    parts = [f"Matched topics: {', '.join(t.replace('_', ' ') for t in q_topics)}."]
    if by["coverage"]:
        parts.append(f"Covered by: {names(by['coverage'])}.")
    if by["limit"]:
        parts.append(f"Limits: {names(by['limit'])}.")
    if by["condition"]:
        parts.append(f"Conditions: {names(by['condition'])}.")
    if by["exclusion"]:
        parts.append(f"Exclusions that may apply: {names(by['exclusion'])}.")
    if gaps:
        missing = [t.replace("_", " ") for t in q_topics if t in GAP_CHECKLIST and t not in matched]
        parts.append(f"The policy doesn't mention: {', '.join(missing)}.")
        if verdict == "covered":
            verdict = "partial"
    parts.append("Basic mode matches words, so read the cited clauses to confirm.")
    cited = [i.id for k in ("coverage", "limit", "condition", "exclusion") for i in by[k]][:10]
    return QAOutput(
        verdict=verdict, explanation=" ".join(parts), cited_item_ids=cited,
        ask_agent=gaps[0] if gaps else None,
    )  # fmt: skip
