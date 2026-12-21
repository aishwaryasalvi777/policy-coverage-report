# Policy Coverage Report — build rules for Claude Code

Take-home prototype for the MiraFlores AI Engineer (Tax) role. Full brief: the Claude Doc
"MiraFlores Case Study — Project Brief". Approved build plan: `docs/PLAN.md`.

**What it does:** one renters-insurance policy PDF in → one plain-English coverage report out
(Covered / Not covered / Watch-outs / Not mentioned), every line backed by an exact clause that
**code** has verified against the PDF, plus "am I covered if…" scenario Q&A that refuses to guess.

## Non-negotiables
1. **No item reaches the report unless its quote is verified in the PDF** (`verifier.py`). Every `$` amount on an item must appear inside its quote. Failures are dropped *and logged*, never silently fixed.
2. **Refuse rather than guess.** Not a policy → refuse. No text layer → refuse. Q&A with no valid citation → `cant_determine` plus the question to ask the agent.
3. **Works with no AI at all.** Three tiers, always labelled: **Live AI** → **saved AI result** (`saved_ai/`, with "Re-run with AI") → **Offline backup = Basic mode** (`basic.py`, rules only, any PDF). Offline never calls Claude.
4. **Public or synthetic data only.** Synthetic files are labelled synthetic inside the document. No real personal policies.
5. **Scope is fixed.** Do NOT build: policy comparison, renewal diff, other policy types, the business/agent version, the claim-denial checker, or anything in Section 18 of the brief (bank categorisation, receipts, IRS notices, CPA chaser, invoices, medical EOB, health plans, credit reports, lease review, job tracker, plain chat-with-your-policy). These go in the writeup's "what's next" only.
6. **Ask before adding a new component** (library, service, database, framework) that isn't listed below.

## Stack
- Python 3.12 via **uv** (`pyproject.toml`); package at `backend/policy_report/`.
- **FastAPI** + uvicorn (background jobs, followed by polling); **PyMuPDF** (text + word boxes); **rapidfuzz** (quote matching); **Pydantic v2**; **SQLite** (stdlib `sqlite3`); **Anthropic Python SDK**.
- Frontend: `web/` — React + TypeScript + Vite + Tailwind. Pages are rendered to images by the API and highlight boxes drawn over them (no pdf.js). The built UI (`web/dist`) is committed and served by FastAPI, so reviewers need only `uv`.
- Tests: pytest. Lint/format: ruff.

## Models — one job each (IDs live ONLY in `config.py`)
| Step | Model | Effort | Why |
|---|---|---|---|
| Is this a policy? | `claude-haiku-5-5` | low | Simple yes/no + confidence; cheapest and fastest. Runs only after a keyword pre-check |
| Extraction | `claude-opus-5-5` | high | Hardest reading task; missing an exclusion is the costliest error |
| Scenario Q&A | `claude-opus-5-5` | medium | Reasoning over conditions/exclusions, but over a small set of stored items |
| Baseline chat test (script) | `claude-opus-5-5` | medium | Fair comparison: same model, plain prompt |

API rules (current Claude API):
- Opus 5.5 / Haiku 5.5 cannot disable thinking. Control depth with `output_config={"effort": ...}`, never `budget_tokens`.
- No assistant prefill. No forced `tool_choice` (`any` / `tool`). Use `messages.parse(output_format=PydanticModel)` for JSON.
- Always check `stop_reason` (`refusal`, `max_tokens`) before reading output.
- Stream long extraction calls. Cache the policy text with `cache_control`.
- Opus 5.5 calls send server-side fallbacks: `betas=["server-side-fallback-2026-07-01"]`, `fallbacks="default"`.
- Credentials: `ant auth login` or `ANTHROPIC_API_KEY`. Never hard-code keys; never commit `.env`.

Claude Code helpers: use the `Explore` subagent on **haiku** for code search. Do the main build work on **opus**. Run `/code-review` before calling a phase done.

## Pipeline (deterministic first — AI only where text must be understood)
`pdf_reader` → `policy_check` → `extractor` → `verifier` → `store` → `report` → `qa`, run by `pipeline.py`.
- AI calls go through `llm.py`. It owns both backends (Anthropic API, permanent; local `claude -p` CLI, **temporary local stand-in** until there is an API key), the saved results (key = `sha256(pdf)` + step + model + prompt version, plus a question + items fingerprint for Q&A), a per-result file lock (one live call per result, across processes), token/cost logging, and stop-reason checks.
- Prompts are versioned text files in `backend/policy_report/prompts/`. **Bump the version in `config.py` when a prompt changes** (this invalidates its cache).
- Report assembly is pure code over stored rows, so it is identical on every run.
- **Long policies (> `CHUNK_MIN_WORDS` = 12,000 words) are read in parallel parts.** `chunker.py` (pure code) splits them into ~8,000-word page chunks that share 1 page with the next. Each chunk also gets an outline of the whole policy's headings. `extractor.py` reads up to `EXTRACT_MAX_PARALLEL` (6) at once, with the same model and effort, prompt `extract.v1` + `extract_chunk.v1`. Code merges the results.
  - The merge drops an item only when it repeats the previous part's item on their shared page (same kind, page, numbers and quote), and every drop is logged. Never widen this: a wrongly merged item is a lost exclusion.
  - Any part that still fails after one retry fails the whole extraction (never a partial report). Finished parts stay saved, and Re-run reuses parts saved after the last complete result.
  - Worker threads run in `contextvars.copy_context()` so Stop, progress notes and the user's key reach them. Keep that for any new threaded AI work.
  - Saved results: per-chunk keys plus a merged file. `has_saved` and `has_saved_sha` share one rule (single or merged), and a long policy saved by an older one-call read still loads.
  - Short policies (every bundled sample) use the single call, unchanged. `MAX_PAGES` is still 80.
  - Tests: `tests/test_chunker.py`, `tests/test_extract_merge.py`. Rationale: `docs/DECISIONS.md` (2026-12-21 16:52).

## Commands
```
uv sync                                   # install
make test                                 # pytest
make serve                                # API + built UI on http://localhost:8000 (no auto-reload: demo-safe)
make dev                                  # auto-reload + Vite. A reload WAITS for in-flight AI runs (minutes)
make build-web                            # rebuild web/dist (needs Node >= 20)
uv run policy-report analyze samples/<file>.pdf
uv run policy-report ask <doc_id> "Is my laptop covered if stolen from my car?"
uv run python scripts/make_samples.py     # regenerate sample PDFs
```

## AI review of Basic mode (planned, not built yet)
When "✨ Review with AI" runs (AI reads a policy that Basic already analysed), it should produce **two** things, not one:
1. The existing item-by-item comparison (`compare.py`): what Basic missed or grouped differently, **for that one PDF**.
2. A **separate, side report** on `basic.py` itself: does its topic lexicon (`TOPIC_WORDS`), kind rules (`KIND_RULES`) or gap checklist (`report.GAP_CHECKLIST`) look out of date against current insurance terms and research — new exclusion wording insurers now use, a topic Basic has no pattern for, a regex that's clearly too narrow? This is a review of the **rules file**, not of the one policy.
- This side report is informational only: list findings with a reason and a suggested rule change. **Never auto-apply a change to `basic.py` from this.** A person decides whether to take a suggestion.
- It must not run automatically on every "Review with AI" — call it out as its own step/button, since it reads outside this one PDF (general research) and costs more.
- Not implemented yet — this is the spec for whoever builds it next.

## Working conventions
- Every AI call has a written reason (a docstring in its module) for why code can't do that step.
- Every notable choice goes in `docs/DECISIONS.md` as **Decision / Why / Assumption**, with a timestamp. These feed the README's "time spent" and the writeup's AI-use disclosure.
- Keep modules small and typed. Pydantic models in `schemas.py` are shared by the AI output, the DB layer and the API.
- Tests cover every deterministic step. AI steps are tested against cached outputs, so `make test` never needs a key or spends money.
- Don't spend API money (live runs, baseline script) without the user's OK.
- **Never stop a run someone may be watching, and never restart the server while `GET /api/status` shows `active_runs > 0`.** Fix duplicates and failures in the design (lock, labels, tests), not by killing processes.
- Before exposing a feature, think through concurrency, retries, disconnects and partial failure, and what the user sees in each case. Ship it with a test.
