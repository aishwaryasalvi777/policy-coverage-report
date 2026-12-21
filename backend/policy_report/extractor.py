"""Step 3 — extract every coverage, exclusion, limit and condition (AI).

Why AI here: policy wording is written for lawyers; exclusions hide inside definitions, and
"we do not cover" is phrased a hundred ways. Mapping that to structured, plain-English items
needs language understanding. Everything around it (page tracking, quote checking, grouping)
stays deterministic. Most capable model (Opus 5.5) at high effort, because a missed exclusion
is the costliest error this product can make. Streamed, because the output is long.

Long policies (> config.CHUNK_MIN_WORDS) are split into page chunks (chunker.py) read in
parallel by the same model at the same effort; the merge (dropping overlap duplicates) is pure
code. A chunk that fails is retried once; if it still fails the whole extraction fails, so a
report never silently misses part of a policy. Finished chunks stay saved, so a retry only
re-reads what failed.
"""

from __future__ import annotations

import contextvars
import json
import logging
import os
import re
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor

from rapidfuzz import fuzz

from . import chunker, config, llm
from .pdf_reader import PdfDoc, norm_tokens
from .schemas import ExtractedItem, ExtractionOutput, RunStat

log = logging.getLogger(__name__)
DUPLICATE_MIN_SCORE = 95.0  # rapidfuzz ratio of normalised quotes for an overlap duplicate


def is_chunked(doc: PdfDoc) -> bool:
    return sum(chunker.page_words(p) for p in doc.pages) > config.CHUNK_MIN_WORDS


def plan(doc: PdfDoc) -> list[chunker.Chunk]:
    return chunker.plan_chunks(doc, config.CHUNK_TARGET_WORDS)


def estimate_minutes(doc: PdfDoc) -> int:
    """Wall-clock estimate for a live read: the slowest wave of parallel chunks."""
    if not is_chunked(doc):
        words = sum(chunker.page_words(p) for p in doc.pages)
        return max(1, round(words / config.LIVE_AI_WORDS_PER_MIN))
    chunks = plan(doc)
    waves = -(-len(chunks) // config.EXTRACT_MAX_PARALLEL)
    longest = max(c.words for c in chunks)
    return max(1, round(waves * longest / config.LIVE_AI_WORDS_PER_MIN) + config.CHUNK_OVERHEAD_MIN)


def _merged_key() -> str:
    return f"merged|{config.EXTRACTION.prompt_version}"


def _chunk_key(c: chunker.Chunk) -> str:
    return f"{config.EXTRACTION.prompt_version}|{c.key}"


def _chunk_path(sha256: str, c: chunker.Chunk):
    return (
        config.SAVED_DIR / f"{llm.cache_key(sha256, config.EXTRACTION_CHUNK, _chunk_key(c))}.json"
    )


def _single_path(sha256: str):
    return config.SAVED_DIR / f"{llm.cache_key(sha256, config.EXTRACTION)}.json"


def _merged_path(sha256: str):
    return (
        config.SAVED_DIR / f"{llm.cache_key(sha256, config.EXTRACTION_CHUNK, _merged_key())}.json"
    )


def extract(doc: PdfDoc, force: bool = False) -> tuple[ExtractionOutput, RunStat]:
    if is_chunked(doc):
        return _extract_chunked(doc, force)
    merged = _merged_path(doc.sha256)
    if not force and merged.exists() and not _single_path(doc.sha256).exists():
        return llm._load_cached(merged, ExtractionOutput)  # read in parts under an older threshold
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


# --- long policies: parallel chunks -------------------------------------------------------


def _extract_chunked(doc: PdfDoc, force: bool) -> tuple[ExtractionOutput, RunStat]:
    merged_path = _merged_path(doc.sha256)
    if not force:
        if merged_path.exists():
            return llm._load_cached(merged_path, ExtractionOutput)
        if _single_path(doc.sha256).exists():  # saved by a one-call read before chunking existed
            return llm._load_cached(_single_path(doc.sha256), ExtractionOutput)

    chunks = plan(doc)
    # Re-run: re-read a part only if it predates the last complete result. A part saved after it
    # comes from a re-run that failed partway, so the next Re-run click does not pay for it again.
    complete = [p.stat().st_mtime_ns for p in (merged_path, _single_path(doc.sha256)) if p.exists()]
    baseline = max(complete, default=-1)

    def must_reread(c: chunker.Chunk) -> bool:
        if not force:
            return False
        p = _chunk_path(doc.sha256, c)
        return not (p.exists() and p.stat().st_mtime_ns > baseline)

    system = [
        {
            "type": "text",
            "text": llm.prompt(config.EXTRACTION.prompt_version)
            + llm.prompt(config.EXTRACTION_CHUNK.prompt_version),
            "cache_control": {"type": "ephemeral"},  # same for every chunk: read once, reused
        }
    ]
    head = f"<outline>\n{chunker.outline(doc)}\n</outline>\n"
    total = len(chunks)
    llm.note(f"Long policy: reading it in {total} parts at the same time")

    def read(c: chunker.Chunk) -> tuple[ExtractionOutput, RunStat]:
        body = (
            f'<policy part="{c.index + 1} of {total}" pages="{c.first_page}-{c.last_page}">\n'
            f"{chunker.chunk_text(doc, c)}\n</policy>"
        )
        kwargs = {
            "step_name": f"extraction part {c.index + 1}/{total}",
            "step": config.EXTRACTION_CHUNK,
            "output_model": ExtractionOutput,
            "system": system,
            "content": [{"type": "text", "text": head + body}],
            "doc_sha": doc.sha256,
            "extra_key": _chunk_key(c),
            "stream": True,
        }
        try:
            out = llm.structured_call(**kwargs, force=must_reread(c))
        except llm.ModelOutputError as e:
            llm.check_cancel()
            llm.note(f"Part {c.index + 1} of {total} failed ({e}); trying it once more")
            out = llm.structured_call(**kwargs, force=True)
        llm.note(f"Part {c.index + 1} of {total} done (pages {c.first_page}-{c.last_page})")
        return out

    started = time.monotonic()
    workers = min(config.EXTRACT_MAX_PARALLEL, total)
    with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="extract") as pool:
        # Each task runs in its own copy of this context, so Stop (llm.CANCEL), progress notes
        # and the user's own API key reach the worker threads.
        futures = [pool.submit(contextvars.copy_context().run, read, c) for c in chunks]
        results, errors = [], []
        for f in futures:  # let every part finish: finished parts are saved for a retry
            try:
                results.append(f.result())
            except Exception as e:  # noqa: BLE001 — re-raised below
                errors.append(e)
    for e in errors:
        if isinstance(e, llm.Cancelled):
            raise e
    if errors:
        done = total - len(errors)
        raise llm.ModelOutputError(
            f"extraction: {len(errors)} of {total} parts of this long policy failed, so no "
            f"report was made (a partial one could miss exclusions). The {done} finished parts "
            f"are saved; run it again to re-read only the failed ones. First error: {errors[0]}"
        )

    merged, repeats = merge([out for out, _ in results], chunks)
    for it in repeats:
        log.info("merge: dropped overlap repeat on page %s: %s", it.page, it.title)
    if repeats:
        llm.note(f"Removed {len(repeats)} items read twice on the overlap pages")
    stat = _sum_stats([s for _, s in results], int((time.monotonic() - started) * 1000))
    _save_merged(merged_path, merged, stat)
    return merged, stat


def _dup(a: ExtractedItem, b: ExtractedItem) -> bool:
    if a.kind != b.kind or a.page != b.page:
        return False
    qa, qb = " ".join(norm_tokens(a.quote)), " ".join(norm_tokens(b.quote))
    if not qa or not qb:
        return False
    if re.findall(r"\d+", qa) != re.findall(r"\d+", qb):  # "$1,000" vs "$5,000": different rules
        return False
    return fuzz.ratio(qa, qb) >= DUPLICATE_MIN_SCORE or qa in qb or qb in qa


def merge(
    parts: list[ExtractionOutput], chunks: list[chunker.Chunk]
) -> tuple[ExtractionOutput, list[ExtractedItem]]:
    """Join the parts in page order; return (merged, repeats dropped).

    An item is dropped only when it sits on a page this part SHARES with the previous part, and
    the previous part has the same rule there (same kind, same page, same numbers, same quote).
    Items within one part, and items off the overlap pages, are never merged."""
    items: list[ExtractedItem] = []
    repeats: list[ExtractedItem] = []
    prev: list[ExtractedItem] = []
    for k, part in enumerate(parts):
        shared = range(chunks[k].first_page, chunks[k - 1].last_page + 1) if k else range(0)
        for it in part.items:
            if it.page in shared and any(_dup(it, kept) for kept in prev):
                repeats.append(it)
            else:
                items.append(it)
        prev = part.items
    name = next((p.policy_name for p in parts if p.policy_name.strip()), "")
    insurer = next((p.insurer for p in parts if p.insurer), None)
    return ExtractionOutput(policy_name=name, insurer=insurer, items=items), repeats


def _sum_stats(stats: list[RunStat], wall_ms: int) -> RunStat:
    fields = ("input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens")
    return RunStat(
        step="extraction",
        model=stats[0].model,
        backend=stats[0].backend,
        cached=all(s.cached for s in stats),
        cost_usd=round(sum(s.cost_usd for s in stats), 5),
        latency_ms=wall_ms,
        **{f: sum(getattr(s, f) for s in stats) for f in fields},
    )


def _save_merged(path, merged: ExtractionOutput, stat: RunStat) -> None:
    record = {
        "key": path.stem,
        "step": "extraction",
        "prompt_version": f"{config.EXTRACTION.prompt_version}+{config.EXTRACTION_CHUNK.prompt_version}",
        "extra_key": _merged_key(),
        "run": stat.model_dump(),
        "output": merged.model_dump(),
    }
    config.SAVED_DIR.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=config.SAVED_DIR, suffix=".tmp")  # unique: two jobs may race
    with os.fdopen(fd, "w") as fh:
        json.dump(record, fh, indent=2, ensure_ascii=False)
    os.replace(tmp, path)  # readers never see half a file


# --- saved-result checks ------------------------------------------------------------------


def has_saved_sha(sha256: str) -> bool:
    """A complete saved AI analysis exists (policy check + extraction, single or chunked).
    extract() loads either kind for any policy, so this one rule serves both checks."""
    if not llm.cached(sha256, config.POLICY_CHECK):
        return False
    return _single_path(sha256).exists() or _merged_path(sha256).exists()


def has_saved(doc: PdfDoc) -> bool:
    return has_saved_sha(doc.sha256)
