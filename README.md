# Policy Coverage Report

Upload a renters insurance policy (PDF) and get a plain-English report: **what's covered, what isn't, the catches, and what the policy never mentions**. Every line is backed by an exact clause that code has verified against the PDF, and you can click it to see it highlighted in the policy. Ask "am I covered if…?" and get covered / not covered / partly / **can't determine**. The tool refuses rather than guesses.

> **Video walkthrough: [watch on Google Drive](https://drive.google.com/file/d/1iPiay2wIazR_x4GqKhx6ouiM-Hz0onjr/view?usp=drive_link)**

> **Live demo: <https://policy-coverage-report.onrender.com>** (public demo: the saved AI reports for the three sample policies, plus the no-AI Basic mode for anything you upload; Live AI is switched off there. The free host sleeps when idle, so the first load can take up to a minute.)

> Prototype for the MiraFlores AI Engineer case study. The 4-page explanation is [docs/WRITEUP.md](docs/WRITEUP.md). Every decision, with its reason and assumption, is in [docs/DECISIONS.md](docs/DECISIONS.md).

## Run it (about 1 minute, no API key, no paid service)

```bash
uv sync                  # installs Python 3.12 + dependencies (needs uv: https://docs.astral.sh/uv/)
make samples             # downloads the missing public samples (the Allstate PDF); never overwrites one you have
make serve               # http://localhost:8000
```

Open <http://localhost:8000>. Preview a sample and choose Generate report, or drop in a PDF. A file already in Your reports opens its existing report instead of being analysed again. `make test` runs the 90 tests; they never call an AI and never need a key.

The built web UI is committed (`web/dist`). **Node is only needed to change the UI**: `make build-web` (Node 18+).

## Login and "use your own API key" (hosted demo only)

The hosted demo can be put behind a **temporary single-user login**: set `APP_USER` and `APP_PASSWORD` as secrets on the host. With them unset (and always when you run it locally) there is no login and nothing changes.

After logging in, switch on **Own API key** in the header and paste an Anthropic API key. Live AI then runs on that key, and its results are saved like any other AI result.
- The key is kept in the browser tab only (`sessionStorage`). It goes to this app's server with each AI request (`X-Anthropic-Key` header, over HTTPS), is used for that request and the job it starts, and is never written to disk or logged.
- **Log out** removes the key from the tab and ends the session. It is refused while an analysis is running, because that run may be using the key.
- On a public host, a pasted key is accepted only when the login is on.
- This is a stopgap for sharing a demo with a small team: one shared login, no per-person accounts, no password reset. Use a key with a spending limit.

## Three tiers, always labelled

Every report and every answer says which tier produced it.

| Tier | When | What you get |
|---|---|---|
| **Live AI** | `ANTHROPIC_API_KEY` is set (or, for local development only, a signed-in Claude Code CLI) | Haiku 5.5 checks it's a policy, Opus 5.5 extracts every coverage, exclusion and limit, and code verifies each quote against the PDF |
| **Saved AI result** | the PDF was analysed before (`saved_ai/`) | that result, instantly; **↻ Re-run with AI** refreshes it |
| **Offline backup: Basic** | the **Offline** switch, or no Claude available | a rules-only report and Q&A for **any** PDF, no AI at all; **✨ Review with AI** later shows what the rules missed |

The three AI-analysed samples ship with their saved results, so a reviewer sees the full AI report and answers offline. A new PDF with no Claude available gets the Basic report.

Analyses run as **background jobs**. You can **■ Stop** one, go **← Back to home** while it keeps running, and follow everything in **Activity** (header). **Your reports** lists every analysed PDF, and any of them can be deleted (including an uploaded file and its saved AI results).

## Example inputs and expected outputs

These are the real saved results (not mock-ups). Reproduce with `uv run policy-report analyze samples/<file>.pdf`.

| Input | Expected output |
|---|---|
| `synthetic_renters.pdf` (3 pages, fictional policy with an answer key) | 43 verified items (9 covered, 12 not covered, 19 watch-outs, 3 definitions), **0 dropped**. "Not mentioned": dog-bite liability, short-term rental. The AI found 23 of the 23 rules in the hand-written answer key |
| `lemonade_renters_2.0.pdf` (6 pages, plain English) | 58 verified items (13 / 21 / 23 / 1), 0 dropped. "Not mentioned": flood, mold, a roommate's belongings, theft from a car, short-term rental |
| `allstate_ap5_renters.pdf` (20 pages, dense real policy) | 212 verified items (52 / 73 / 79 / 8), 0 dropped (210 exact matches, 2 near-exact at ≥99/100). "Not mentioned": mold |
| `not_a_policy_menu.pdf` | **Refused** by the free keyword check: "found 0 of 15 insurance terms". No AI used |
| `not_a_policy_flyer.pdf` (insurance marketing) | Passes the keyword check. **Live: refused by the AI check** ("a marketing flyer…, not the policy wording"). **Offline: refused by Basic mode**, which finds too few coverage clauses |
| `invalid_scanned.pdf` (image only) | **Refused**: "looks like a scanned image with no text layer" (OCR is out of scope). No AI used |

A scenario question, on the synthetic policy: *"Is my laptop covered if it's stolen from my car?"* →

> **Partly covered.** Your policy covers theft of your belongings anywhere, but things stolen from a car are covered only if the car was locked and there are visible signs of a break-in. … laptops and other portable electronics are capped at $3,000 in total, you pay the first $500 yourself, and you have to report the theft to the police within 72 hours. If you use the laptop mainly for paid work… the most you'd get while it's away from your apartment is $250.
> *Ask your agent:* "If my laptop is stolen from my locked car, what proof of forced entry do you need, and would the $250 business limit apply…?"

…with 8 clickable citations. A question the policy doesn't address returns **can't determine** plus the question to ask an agent.

## How it works

```
PDF ─► read (code) ─► is it a policy? (code keywords, then Haiku) ─► extract items (Opus)
   ─► VERIFY every quote against the PDF (code) ─► save (SQLite) ─► report (code) ─► Q&A (Opus, verified items only)
```

AI is used only where language must be understood (is it a policy; extract; reason about a scenario). Everything that must be provable is code:

- **The citation check** (`verifier.py`) is the trust guarantee. An item survives only if its quote is found as whole words on the cited page (exact, or a ≥90/100 near-match that differs on no number and no negation or exception word such as "not", "no", "except"), and every dollar amount on the item is inside the quote. The text shown is always the policy's own words, never the model's version of them. Failures are dropped and listed in the **Audit trail** tab.
- **"Not mentioned"** comes from a fixed checklist of 10 common renters-insurance gaps compared against the verified items, so it is complete and repeatable.
- **Q&A** sees only the stored, verified items, and code then checks its citations (an answer with no verified clause becomes "can't determine"; a "covered" backed only by exclusions is rejected; any dollar figure not in the cited clauses is flagged).
- **One live AI call per result**, even with several clicks, tabs or processes (file lock), and a Stop that ends the AI process.

Model per job (set in one place, `backend/policy_report/config.py`):

| Step | Model | Effort |
|---|---|---|
| Is it a policy? | `claude-haiku-5-5` | low |
| Extraction | `claude-opus-5-5` | high |
| Scenario Q&A | `claude-opus-5-5` | medium |

## What is implemented, what is a stand-in, what is deferred

| | |
|---|---|
| **Implemented and tested** | the whole pipeline; the verifier; Basic mode; saved results with Re-run; background jobs with Stop; Activity; the reports list with delete; Q&A; the AI review of a Basic report; the React UI; the plain-chat baseline test; 90 tests |
| **Stand-in** | **Live AI runs through the local Claude Code CLI** (`claude -p`), because no API key was available. The code path for the Anthropic API (streaming, server-side fallbacks, prompt caching) is written against the SDK's signatures but **has not been run against the real API**. Every number in this repo came from the CLI path |
| **Synthetic data** | `synthetic_renters.pdf` is fictional and labelled so on every page. The other samples are public documents |
| **Deferred** | OCR for scans; other policy types; policy comparison, renewal diff, the agent/business version, claim-denial checks; sign-in and multiple users; a persistent job queue (jobs are forgotten on restart; reports and saved AI results are kept); the "AI reviews the Basic rules" side report (specified in `CLAUDE.md`) |

## Known limits (read before trusting a report)

- The verifier proves a **quote exists** (and its numbers and negations are right). It cannot prove the AI's *explanation*, its choice of group, or a Q&A *verdict* is right. That is why every line carries its clause: a person can check.
- AI extraction is **not deterministic**: the same PDF gave 178 items one run and 212 another. The product saves one result and builds the report from it, so the report is repeatable, but a different run could list different items.
- Recall on real policies is **unmeasured** (no human-labelled ground truth). The 23/23 figure is on a policy written for this project and is flattering. The AI-vs-Basic comparison uses the AI's items as the reference, not a human's.
- A true quote that spans a page break with a footer inside it is dropped (the safe direction; none of the 313 AI items hit it).
- Basic mode finds the same clause as the AI for about 65% of the AI's items on the two real policies, and puts 46–55% of them in the same group (see the writeup). It exists so the product works with no AI, honestly labelled.
- Renters policies only. Homeowners/auto/health policies get a warning.

## Tests

`make test` (90 tests, ~10 s, free): the verifier (including the attacks a separate review found: a dropped "not", a changed dollar figure, a match starting inside a word, an amount written in words), the Q&A guard, Basic mode, the three tiers and the Offline backup, one-call-per-result under concurrent requests (3 simultaneous Re-runs → 1 call), Stop really ending a process, the whole HTTP API end to end (offline), delete, and **sample integrity** (every AI sample still has a saved result under its current bytes; `make samples` never changes a sample).

## Dependencies

Python 3.12 (via uv): `anthropic`, `pydantic`, `pymupdf` (PDF text and word positions; **AGPL**, so a commercial build would swap in `pdfplumber`), `rapidfuzz`, `fastapi`, `uvicorn`, `python-multipart`; dev: `pytest`, `ruff`, `httpx`. UI (only to rebuild it): React, TypeScript, Vite, Tailwind.

## Where the sample files come from

| File | Source | In repo? |
|---|---|---|
| `lemonade_renters_2.0.pdf` | Lemonade Policy 2.0 renters text, [github.com/lemonade-hq/policy-2.0](https://github.com/lemonade-hq/policy-2.0), GNU Free Documentation License (`samples/source/`); rendered to PDF by `scripts/make_samples.py` | yes |
| `allstate_ap5_renters.pdf` | Allstate AP5 renters policy "Sample Document", published by the [Nevada Division of Insurance](https://doi.nv.gov/uploadedfiles/doinvgov/_public-documents/Consumers/Home/Allstate/Allstate_AP5.pdf) | no: `make samples` downloads it (its copyright terms are unclear, so it is not redistributed) |
| `synthetic_renters.pdf` | written for this project (fictional, labelled on every page) with an answer key (`scripts/samples_content.py`) | yes |
| `not_a_policy_flyer.pdf`, `not_a_policy_menu.pdf`, `invalid_scanned.pdf` | generated hard cases | yes |

The Allstate PDF itself is not redistributed, but the saved results and baseline outputs for it contain short verbatim excerpts (the cited clauses). They are quoted for citation from a public regulator document and are easy to delete (`saved_ai/ba61839898a2_*`, `docs/baseline_allstate_ap5_renters.json`) if that is a concern.

Saved AI results are keyed by the SHA-256 of a PDF's bytes, so the three AI-analysed samples must stay byte-identical (that is why `make samples` never rebuilds one). If the regulator updates the Allstate PDF, it is analysed fresh instead.

Uploaded files are stored locally in `data/uploads/` and never leave the machine in Offline mode. Live mode sends the policy text to Claude. Deleting a report from **Your reports** also deletes the uploaded file.

## How AI was used (disclosure)

- **Claude Code (Opus 5.5)** did the planning, code, tests and drafting of these docs, working from Aishvarya's project brief and her decisions (React instead of Streamlit, a no-AI offline backup, background jobs with Stop, an AI review of Basic reports).
- **How its output was checked:** 62 automated tests; the deterministic citation verifier over every AI-produced item (0 of 313 dropped); a measured AI-vs-Basic comparison and a plain-chat baseline; two separate review agents with no knowledge of my reasoning, which found real flaws in the verifier, the Q&A guard, re-run and delete (all fixed and tested); and the live app run end to end. Mistakes made along the way, and how they were caught, are in `docs/DECISIONS.md`.
- **Prior work reused:** design patterns from Aishvarya's earlier projects (verify every claim against source evidence; confidence-gated refusal; deterministic first, AI only when needed). No code was copied from them. The Lemonade policy text is used under its GNU FDL.
- **The product's own AI use:** Haiku 5.5 (policy check), Opus 5.5 (extraction and Q&A), as above.

## Time spent

About 1.5 hours of wall-clock work with Claude Code doing the typing: the build on the evening of 20 Dec (about 22:30 to 23:30) and a finishing pass on 21 Dec (about 14:40 to 15:15: the baseline test, README, write-up, and the fixes from a second code review). That includes waiting on live AI runs of 2 to 8 minutes and excludes the planning conversation that produced the brief. It reflects AI-assisted speed, not how long this would take by hand.

## What to investigate next

1. **Real-world evidence.** Do people use a proactive report before a claim, or only search after one? (An assumption; no user evidence yet.) How do insurance agents review client policies today?
2. **Measure recall properly**: human-label 3–5 real policies, then compare AI, Basic and plain chat against that.
3. **Run the Anthropic API path for real** (streaming, fallbacks, prompt caching, the Batch API at half price) and compare cost and speed with the CLI numbers here.
4. **Make extraction steadier**: union of two runs, or a second pass that hunts for missed exclusions, since one run can miss clauses another finds.
5. **Page-break footers** in the verifier; **OCR** for scans; more insurers and states to see how much wording varies.
6. **The AI review of the Basic rules** (specified in `CLAUDE.md`): a side report on whether Basic's word lists are out of date.
7. **Production shape**: a persistent job queue, sign-in, a Postgres store, and `pdfplumber` instead of PyMuPDF for licensing.
