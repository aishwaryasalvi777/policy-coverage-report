"""Step 2 — is this an insurance policy?

Deterministic keyword pre-check first (free, catches menus/invoices instantly). Only documents
that pass it reach the AI check. Why AI here: telling a policy from, say, an insurance
*marketing brochure* or a *claim letter* — which share the vocabulary — needs reading
comprehension that a keyword list can't give. Cheapest model (Haiku), low effort.
"""

from __future__ import annotations

import re

from . import config, llm
from .pdf_reader import PdfDoc
from .schemas import PolicyCheckOutput, RunStat

KEYWORDS = [
    "policy",
    "insured",
    "coverage",
    "exclusion",
    "deductible",
    "premium",
    "claim",
    "loss",
    "peril",
    "liability",
    "insurer",
    "declarations",
    "endorsement",
    "we will pay",
    "we do not cover",
]


class NotAPolicy(Exception):
    def __init__(self, message: str, check: PolicyCheckOutput | None = None):
        super().__init__(message)
        self.message = message
        self.check = check


def keyword_hits(text: str) -> list[str]:
    low = text.lower()
    return [k for k in KEYWORDS if re.search(rf"\b{re.escape(k)}", low)]


def check_policy(doc: PdfDoc) -> tuple[PolicyCheckOutput, RunStat | None]:
    full = " ".join(p.text for p in doc.pages)
    hits = keyword_hits(full)
    if len(hits) < config.POLICY_KEYWORD_MIN_HITS:
        raise NotAPolicy(
            "Can't read this as an insurance policy: it has almost none of the wording a policy "
            f"contains (found {len(hits)} of {len(KEYWORDS)} insurance terms)."
        )

    sample = "\n".join(f"[page {p.number}]\n{p.text}" for p in doc.pages[:4])[:12_000]
    out, stat = llm.structured_call(
        step_name="policy_check",
        step=config.POLICY_CHECK,
        output_model=PolicyCheckOutput,
        system=llm.prompt(config.POLICY_CHECK.prompt_version),
        content=[{"type": "text", "text": f"<document>\n{sample}\n</document>"}],
        doc_sha=doc.sha256,
    )
    if not out.is_insurance_policy or out.confidence < config.POLICY_CONFIDENCE_MIN:
        raise NotAPolicy(f"Can't read this as an insurance policy: {out.reason}", out)
    return out, stat
