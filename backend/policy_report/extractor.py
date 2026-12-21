"""Step 3 — extract every coverage, exclusion, limit and condition (AI).

Why AI here: policy wording is written for lawyers; exclusions hide inside definitions, and
"we do not cover" is phrased a hundred ways. Mapping that to structured, plain-English items
needs language understanding. Everything around it (page tracking, quote checking, grouping)
stays deterministic. Most capable model (Opus 5.5) at high effort, because a missed exclusion
is the costliest error this product can make. Streamed, because the output is long.
"""

from __future__ import annotations

from . import config, llm
from .pdf_reader import PdfDoc
from .schemas import ExtractionOutput, RunStat


def extract(doc: PdfDoc, force: bool = False) -> tuple[ExtractionOutput, RunStat]:
    return llm.structured_call(
        step_name="extraction",
        step=config.EXTRACTION,
        output_model=ExtractionOutput,
        system=llm.prompt(config.EXTRACTION.prompt_version),
        content=[{"type": "text", "text": f"<policy>\n{doc.tagged_text()}\n</policy>"}],
        doc_sha=doc.sha256,
        stream=True,
        force=force,
    )


def has_saved_sha(sha256: str) -> bool:
    """A complete saved AI analysis exists (policy check + extraction)."""
    return llm.cached(sha256, config.POLICY_CHECK) and llm.cached(sha256, config.EXTRACTION)


def has_saved(doc: PdfDoc) -> bool:
    return has_saved_sha(doc.sha256)
