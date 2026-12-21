# Plan — Policy Coverage Report (MiraFlores case study)

> **Superseded in places.** This is the plan as approved on 2026-12-20. What was actually built differs in a few
> ways (background jobs with polling instead of SSE, server-rendered page images instead of react-pdf, a rules-only
> Basic mode, `saved_ai/` instead of `cache/`). The reasons are in `docs/DECISIONS.md`.


## Context
Aishvarya's MiraFlores take-home (brief: Claude Doc "MiraFlores Case Study — Project Brief"). Build a working prototype: **one renters policy PDF in → one verified, plain-English coverage report out** (Covered / Not covered / Watch-outs), every line backed by an exact clause that code has checked against the PDF, plus "am I covered if…" scenario Q&A that refuses to guess. It must run with no API key (cached mode), and it must handle a bad or non-policy file. After the build comes the explanation: what was done, why, and which assumptions were made.

The folder `/Users/aishvarya/Desktop/MAC DESKTOP/Project/case study` is empty, so the repo starts from scratch here. Machine: Python 3.9 (system), **uv 0.13** (it will provide Python 3.12, with no system change), Node 18.

User decisions so far:
- No Streamlit; we are not limited to the brief's tool list.
- Interface: **React web app**.
- Models are **mixed by job** (table below).

## Tech stack (and why)
| Layer | Choice | Why |
|---|---|---|
| Python env | **uv** + Python 3.12, `pyproject.toml` | One-command setup for reviewers (`uv sync`); no system Python change |
| API | **FastAPI** + uvicorn, SSE (server-sent events) for live progress | Typed, fast; matches the JD's "backend services and APIs"; streams the pipeline steps to the UI |
| PDF | **PyMuPDF** | Text per page **plus word coordinates** → we can highlight the exact quote in the viewer; `search_for` finds a quote's location. Licence is AGPL: note it in the README |
| Quote check | **rapidfuzz** (`partial_ratio_alignment`) after normalising text | Confirms each quote exists on its cited page and gives the matched span |
| AI | **Anthropic Python SDK**, `messages.parse()` with Pydantic structured output, prompt caching on the policy text, streaming for long extraction | Output is schema-valid by construction; the second and later calls on the same policy are about 90% cheaper |
| Validation | **Pydantic v2** | Shared models for AI output, database rows and API responses |
| Storage | **SQLite** (stdlib `sqlite3`) | Zero setup; tables: documents, items, dropped_items, qa, runs |
| Frontend | **React + TypeScript + Vite + Tailwind + shadcn/ui**, **react-pdf** (pdf.js) viewer | Report beside the real PDF; click a line → jump to its page and highlight the clause |
| Tests | **pytest** (backend); one end-to-end smoke script | Deterministic parts fully tested; AI steps tested against cached outputs |
| Dev tooling | ruff (lint/format), Makefile | Short commands |

Node: building the UI needs Node ≥ 20 → one-time `brew install node@22` on Aishvarya's Mac. **The built UI is committed** (`web/dist`) and served by FastAPI, so reviewers need only `uv`.

## Which model does which job
Exact IDs only. Set in one place (`config.py`) so they are easy to swap.

| Step | Model | Effort | Notes |
|---|---|---|---|
| Is this a policy? | `claude-haiku-5-5` | low | Runs only after a cheap keyword pre-check; returns `{is_policy, confidence, doc_type, reason}`; confidence < 0.7 → refuse |
| Extraction | `claude-opus-5-5` | high | Streaming, `max_tokens` ~64k, policy text cached, server-side `fallbacks: "default"` on (beta `server-side-fallback-2026-07-01`) |
| Scenario Q&A | `claude-opus-5-5` | medium | Sees only stored, verified items; must cite item IDs |
| Baseline test (Section 8 of brief) | `claude-opus-5-5` | medium | Script only: the plain "give me a coverage report" prompt run 3×, to compare against our pipeline |

Rules:
- Opus 5.5 / Haiku 5.5 cannot turn thinking off; control depth with `output_config.effort`.
- Do not use prefill or forced `tool_choice`.
- Check `stop_reason` (refusal / max_tokens) before reading output.

Claude Code helpers while building (written into CLAUDE.md):
- `Explore` subagent on **haiku** for code search.
- Main build work on **opus**.
- Review with `/code-review` before each phase is called done.

## Pipeline (deterministic first, AI only where text must be understood)
1. **Read PDF** (code): text + word boxes per page. No text layer, encrypted, > 80 pages, or not a PDF → stop with a clear message (OCR is out of scope).
2. **Policy check**: keyword pre-check (code), then Haiku. Not a policy / low confidence → *"Can't read this as an insurance policy."*
3. **Extraction** (Opus): page-tagged text in → list of items, each with:
   - `kind` (coverage / exclusion / limit / condition / definition)
   - `topic` from a **fixed list** (see step 7)
   - title, plain-English explanation, amount, deductible
   - page, section, and an **exact quote** (≤ 300 characters)
4. **Schema check** (Pydantic) → drop malformed items.
5. **Citation check** (code, the key step):
   - Normalise both texts (whitespace, hyphen breaks, curly quotes).
   - Exact match first; otherwise fuzzy match ≥ 90 on the cited page or the next page.
   - **Every $ amount must appear inside the quote.**
   - If either check fails, drop the item and log the reason.
6. **Store** verified items, dropped items and run stats (model, tokens, cost, time) in SQLite.
7. **Report** (code, same output every run): group into Covered / Not covered / Watch-outs, plus **"Not mentioned"**. A fixed checklist of common gaps (flood, earthquake, sewer backup, mold, roommate's things, business property, high-value items, dog-bite liability, theft from car, short-term rental) is checked against item topics; anything missing becomes *"Policy doesn't say — ask your agent: …"*. This is the "what you didn't know to ask" feature.
8. **Scenario Q&A** (Opus): answers using stored items only.
   - Returns `{verdict: covered|not_covered|partial|cant_determine, explanation, cited_item_ids, ask_agent}`.
   - Code checks that the cited IDs exist.
   - No valid citations → the verdict is forced to `cant_determine`.

**Offline / cached mode:**
- AI results are cached under `cache/` as JSON, keyed by `sha256(pdf) + step + model + prompt_version`.
- Cached results ship for all sample policies, plus about 5 preset scenario questions each.
- With no key, the samples work fully. An unknown upload says live mode needs a key.
- The UI badge shows *Cached* or *Live*.

## Sample data
- `samples/lemonade_renters_2.0.pdf`: Lemonade Policy 2.0 (GNU Free Documentation License). It is published as text/HTML, so render it to PDF with a script. The easy case.
- **Dense traditional policy**: the Allstate AP5 renters "Sample Document" PDF hosted by the Nevada Division of Insurance. Copyright is unclear, so `scripts/fetch_samples.py` downloads it from the public regulator URL and it is **not committed**.
- `samples/synthetic_renters.pdf`: a renters policy we write ourselves, **labelled synthetic**, with a known answer key, so we can measure extraction recall and precision.
- Hard cases:
  - `samples/invalid_scanned.pdf` (image only, no text)
  - `samples/not_a_policy.pdf` (e.g. a restaurant menu or invoice)

## Repo layout (adapted from the brief's Section 12)
```
case study/
  CLAUDE.md  README.md  Makefile  pyproject.toml  .env.example
  backend/policy_report/
    config.py        # model IDs, effort, thresholds, prompt versions
    llm.py           # Anthropic client, caching wrapper, cost tracking
    pdf_reader.py    policy_check.py   extractor.py   verifier.py
    schemas.py       store.py          report.py      qa.py
    pipeline.py      # runs steps 1–7, yields progress events
    api.py           # FastAPI: /analyze (SSE), /report/{id}, /qa, /pdf/{id}, /samples
    cli.py           # `policy-report analyze <pdf>` / `ask <id> "<q>"`
    prompts/         # versioned prompt text files
  web/               # React app (src/…, dist/ committed)
  samples/  cache/  scripts/ (fetch_samples.py, make_samples.py, chat_baseline.py)
  tests/             # test_verifier, test_pdf_reader, test_report, test_qa_guard, test_pipeline_cached, golden/
  docs/DECISIONS.md  # running log: what we did, why, assumptions
  docs/WRITEUP.md    # the ≤4-page explanation
```

## Build phases (rapid core first)
1. **CLAUDE.md + scaffold**: uv project, config, Makefile, `.env.example`, `docs/DECISIONS.md`.
2. **Rapid core, CLI only** (the quick working prototype): pdf_reader → policy_check → extractor → verifier → store → report → qa, runnable as `uv run policy-report analyze samples/…`. Make samples and the synthetic answer key. Tests for the verifier, report and Q&A guard.
3. **Live run + cache**: run live once on each sample (needs the API key; costs a few cents each), save the cache, run `chat_baseline.py`, record the results in DECISIONS.md.
4. **API**: FastAPI endpoints + SSE progress, serve PDFs and the built UI.
5. **React UI**:
   - Upload or pick a sample, then a live progress stepper.
   - Report panel and PDF viewer with clause highlight.
   - Q&A box, an audit tab (dropped items + run stats), and the Cached / Live badge.
6. **Hard cases + polish**: invalid file paths and an end-to-end smoke test.
7. **README + explanation**: README (everything the brief requires, including time spent), a `WRITEUP.md` draft, and a final explanation to Aishvarya of what was built, why, and which assumptions were made.

## CLAUDE.md contents (first file written)
- **Purpose and scope:** one policy → one verified report + Q&A. Do not build the brief's expansions (compare, renewal diff, other policy types, business version, claim-denial check) or anything in its Section 18.
- **Non-negotiables:**
  - No item reaches the report unless its quote is verified in the PDF.
  - Refuse rather than guess.
  - The app runs with no API key from the cache.
  - Public or synthetic sample data only; synthetic data is labelled.
- **Stack** and the **model-per-job table** above; IDs live only in `config.py`. Ask before adding new components.
- **Commands:** `uv sync`, `make dev`, `make test`, `make build-web`, `make serve`, `uv run policy-report analyze …`.
- **Conventions:**
  - Deterministic code first, with a reason written down for each AI call.
  - Prompts are versioned files; bump the version when a prompt changes, which invalidates its cache.
  - Log every run's tokens and cost.
- **Logging decisions:** every notable choice goes in `docs/DECISIONS.md` as *decision / why / assumption*.
- **Claude Code helpers:** `Explore` on haiku; run `/code-review` before closing a phase.
- **Time log:** keep `docs/DECISIONS.md` time stamps for the README's "time spent".

## Verification
- `make test`: verifier unit tests (real quote passes; altered quote and invented $ amount are dropped), report grouping, Q&A guard (bad IDs → `cant_determine`), cached end-to-end on every sample.
- Recall and precision on `synthetic_renters.pdf` against its answer key, printed by a test and recorded in DECISIONS.md.
- CLI: Lemonade → full report; `not_a_policy.pdf` → refusal message; `invalid_scanned.pdf` → "no text layer" message; an off-topic question → `cant_determine` + the question to ask the agent.
- With **no** `ANTHROPIC_API_KEY`: `make serve` → open the UI → each sample works from the cache, clicking a line highlights its clause in the PDF, and the badge shows *Cached*.
- Run `/code-review` on the finished repo before the writeup.

## Needs from Aishvarya along the way
- One-time `brew install node@22`, for building the UI only.
- Claude API access for phase 3: `ant auth login` or set `ANTHROPIC_API_KEY`. Costs well under $2 total for all samples and the baseline test.
