"""Step 7 — assemble the report from stored, verified items (pure code).

Same input rows → same report, every run. This is also where the "what you didn't know to ask"
feature lives: a fixed checklist of common renters-insurance gaps is checked against the topics
of the verified items, and anything the policy never mentions is listed with a question to ask.
"""

from __future__ import annotations

from .schemas import DroppedItem, Report, ReportLine, RunStat, VerifiedItem

# topic -> (what people assume, question to ask the agent)
GAP_CHECKLIST: dict[str, tuple[str, str]] = {
    "flood": ("Flood damage", "Is flood damage covered, or do I need a separate flood policy?"),
    "earthquake": ("Earthquake damage", "Is earthquake damage covered, or is it an add-on?"),
    "sewer_backup": (
        "Sewer or drain backup",
        "Is water that backs up from a sewer or drain covered?",
    ),
    "mold": ("Mold", "Is mold damage covered, and is there a limit?"),
    "roommate_property": (
        "A roommate's belongings",
        "Are my roommate's belongings covered under my policy?",
    ),
    "business_property": (
        "Work or business equipment at home",
        "Is equipment I use for work covered, and up to how much?",
    ),
    "high_value_items": (
        "Jewelry, art and other valuables",
        "Is there a special limit on jewelry or other valuables?",
    ),
    "pets_dog_bite": (
        "Liability if your dog bites someone",
        "Does my liability coverage include dog bites?",
    ),
    "theft_from_vehicle": (
        "Belongings stolen from your car",
        "Are my belongings covered if they're stolen from my car?",
    ),
    "short_term_rental": (
        "Renting your place out (e.g. Airbnb)",
        "Am I covered if I rent my home out short-term?",
    ),
}

ORDER = {"coverage": 0, "limit": 1, "condition": 2, "exclusion": 3, "definition": 4}


def _line(i: VerifiedItem) -> ReportLine:
    detail = i.plain_english
    if i.deductible:
        detail += f" Deductible: {i.deductible}."
    return ReportLine(
        item_id=i.id,
        title=i.title,
        detail=detail,
        amount=i.amount,
        page=i.page,
        section=i.section,
        quote=i.quote,
        match_type=i.match_type,
        page_corrected=i.page_corrected,
        boxes=i.boxes,
    )


def build_report(
    *,
    doc_id: str,
    filename: str,
    policy_name: str,
    insurer: str | None,
    policy_type: str,
    items: list[VerifiedItem],
    dropped: list[DroppedItem],
    runs: list[RunStat],
    warnings: list[str] | None = None,
    engine: str = "ai",
    analysed_at: str = "",
    has_ai: bool = False,
    has_basic: bool = False,
) -> Report:
    items = sorted(items, key=lambda i: (ORDER[i.kind], i.page, i.id))
    covered = [_line(i) for i in items if i.kind == "coverage"]
    not_covered = [_line(i) for i in items if i.kind == "exclusion"]
    watch = [_line(i) for i in items if i.kind in ("limit", "condition")]
    definitions = [_line(i) for i in items if i.kind == "definition"]

    topics = {i.topic for i in items}
    if engine == "basic":
        # rules tag one topic per clause, but a clause like "fire; smoke; theft; …" covers several
        from .basic import topics_in

        topics |= {t for i in items for t in topics_in(i.quote)}
    not_mentioned = [
        ReportLine(
            item_id=None,
            title=label,
            detail="This policy doesn't say. Don't assume either way.",
            ask_agent=question,
        )
        for topic, (label, question) in GAP_CHECKLIST.items()
        if topic not in topics
    ]
    if engine == "basic":
        source = "basic"
    else:
        source = "live" if any(not r.cached for r in runs) else "saved"
    return Report(
        doc_id=doc_id,
        filename=filename,
        policy_name=policy_name,
        insurer=insurer,
        policy_type=policy_type,
        engine=engine,
        source=source,
        analysed_at=analysed_at,
        has_ai=has_ai or engine == "ai",
        has_basic=has_basic or engine == "basic",
        covered=covered,
        not_covered=not_covered,
        watch_outs=watch,
        not_mentioned=not_mentioned,
        definitions=definitions,
        dropped=dropped,
        runs=runs,
        warnings=warnings or [],
    )
