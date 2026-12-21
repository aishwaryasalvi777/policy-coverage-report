# Decisions log

Each entry: **Decision / Why / Assumption**. Times are local (EST) and approximate: entries were written as the work progressed. This log feeds the README's
"time spent" and the writeup's AI-use disclosure.

## 2026-12-20 22:33 — Session start (time clock starts)

### Stack: FastAPI + React instead of Streamlit
- **Decision:** a FastAPI backend with a React + TypeScript UI, not Streamlit (Aishvarya's call).
- **Why:** the demo's strongest moment is clicking a report line and seeing the exact clause highlighted in the real PDF. That needs a proper PDF viewer and control over the layout. FastAPI also shows "backend services and APIs" from the JD.
- **Assumption:** reviewers won't want to install Node, so the built UI is committed and served by FastAPI. Reviewers need only `uv`.

### One model per job
- **Decision:**
  - Haiku 5.5 (low effort) for "is this a policy?"
  - Opus 5.5 (high effort) for extraction
  - Opus 5.5 (medium effort) for scenario Q&A
- **Why:** the policy check is a simple yes/no with a confidence score, so the cheapest model is enough. Extraction is the step where a miss is most costly (a missed exclusion is the whole problem), so it gets the most capable model. Q&A reasons over about 50 short, pre-verified items, so medium effort is enough.
- **Assumption:** about 5–15 cents per policy is fine for a prototype. For a business running thousands of policies, the Batch API (50% off) and an effort sweep would be the first cost levers.

### Deterministic before AI
- **Decision:** a free keyword pre-check runs before the Haiku check. PDF reading, quote verification, the amount check, report grouping and the Q&A citation check are all plain code.
- **Why:** these steps must give the same answer every time and be provable. The menu sample is refused without any AI call.

### PDF library: PyMuPDF
- **Decision:** PyMuPDF instead of pdfplumber.
- **Why:** it gives word coordinates in reading order, so the UI can highlight the exact clause, and it is fast.
- **Assumption:** its AGPL licence is acceptable for an open take-home repo. It is noted in the README; pdfplumber (MIT) would replace it in a commercial build.
- **Bug found and fixed:** sorting words by position (`sort=True`) interleaved the two columns of the Allstate policy, so real quotes scored 81/100 and were dropped. The reader now uses the PDF's natural reading order, and a test locks this in.

### Citation check rules
- **Decision:** a quote counts only if it is at least 4 words long and is found on the cited page (or a neighbouring page, or across a page break). An exact match is accepted; otherwise a fuzzy match must score at least 90/100 after normalisation. Normalisation handles case, curly quotes, ligatures like "ﬁ", line-break hyphens, and "$ 1,000" vs "$1,000". **Every number in an item's amount or deductible must appear inside the matched text.** A wrong page number is corrected and flagged, never silently.
- **Why:** this is what makes "every line is backed by a clause" true instead of hoped for. The amount check catches the most dangerous kind of error: a real clause paired with an invented limit.
- **Assumption:** 90/100 allows harmless differences such as a dropped "the" while rejecting paraphrases. This will be tuned against the real runs (see the phase 3 results).

### "Not mentioned" checklist
- **Decision:** a fixed list of 10 common renters gaps (flood, earthquake, sewer backup, mold, roommate's things, business property, valuables, dog bite, theft from car, short-term rental). Code checks it against the topics of verified items and lists each missing one with a question to ask the agent.
- **Why:** this is the "shows you what you didn't know to ask" claim, done in code so it is complete and repeatable.
- **Assumption:** these 10 are the gaps that most often surprise renters. This is based on the brief's research plus common insurer FAQs, not user research.

### Samples
- **Decision:** five samples:
  - Lemonade Policy 2.0 (GNU FDL, rendered to PDF), the easy case
  - Allstate AP5 "Sample Document" from the Nevada Division of Insurance, the dense real case; downloaded by script, not committed
  - a synthetic policy with an answer key, to measure recall
  - a menu, refused by the free keyword check
  - an insurance marketing flyer, which passes the keyword check and must be refused by the AI check
  - an image-only scan, refused for having no text layer
- **Why:** this covers the representative case, a hard real-world case, a measurable case, and three different refusal paths.
- **Assumption:** Allstate's copyright terms are unclear, so the repo links to the regulator's public copy instead of redistributing it.

## 2026-12-20 22:50 — Live backend, API and UI

### Temporary local backend: Claude Code CLI instead of an API key
- **Decision:** `llm.py` has two interchangeable backends. One is the Anthropic API (the permanent design). The other is the local Claude Code CLI in print mode (`claude -p --json-schema … --model … --effort …`), which uses the developer's Claude login. It's chosen automatically: an API key wins, otherwise the CLI is used. `POLICY_REPORT_BACKEND=api|claude_cli` forces one.
- **Why:** Aishvarya has no API key yet and wants a live localhost demo now. The CLI accepts the same JSON schema, so the prompts, models, cache and verifier are all unchanged.
- **Assumption:** this is **temporary and local only**. Reviewers run on the cache, and production uses the API path (streaming, server-side fallbacks, prompt caching). The CLI path has no fallbacks or prompt caching, and its token counts are approximate. Its cost figure comes from the CLI's own report.

### Offline mode as a backup
- **Decision:** a Live/Offline switch in the UI header, plus a per-request `offline` flag in the API and `POLICY_REPORT_OFFLINE=1` server-wide. Offline replays cached results only. Uploads and free-text questions then say they need Live mode, and the suggested questions still work.
- **Why:** a demo must not depend on the network or a login. Flip the switch and the same server keeps working.

### UI: server-rendered page images instead of react-pdf
- **Decision:** the API renders each PDF page to a PNG with PyMuPDF, and the UI draws highlight boxes over it using the word coordinates the verifier already found. No pdf.js and no shadcn.
- **Why:** fewer dependencies, it works on the installed Node 18 (Vite 5 + Tailwind 3, no Node upgrade), and the highlight boxes come straight from the same code that verified the quote. So what you see is exactly what was checked.

### First live results (Claude CLI backend)
- Flyer: refused by Haiku ("a marketing flyer… not the policy wording"). The keyword pre-check had passed it, so this proves the AI gate is needed.
- Synthetic policy: 43 items proposed, **43 verified, 0 dropped**. The gap checklist flagged exactly the two topics that were deliberately left out (dog bite, short-term rental). Extraction took 88 s and cost about $0.27; the policy check took 2 s and cost about $0.001.

## 2026-12-20 23:05 — Incidents, and the design that came out of them

### Incident: duplicate AI runs, and a broken page while cleaning them up
- **What happened:** a background job and the browser both started an Allstate extraction (8 minutes each). One more started after a page refresh. I stopped two duplicates by hand, and one of them was the run the open page was waiting on. The user saw "Claude CLI returned no JSON".
- **Root cause:** no protection against duplicate in-flight work. I also tidied up by stopping processes instead of fixing the design.
- **Fix:** a per-result file lock (`fcntl.flock`) around every live AI call. It works across threads *and* processes (server, CLI, scripts). A duplicate request waits, then reuses the first result. Results are written to a temp file and renamed into place, so no half-written file is ever read. A run that is stopped now gives a clear message ("stopped before it finished, nothing saved"). Tested in `test_dedupe.py` and `test_modes.py` (3 simultaneous requests → 1 call; 3 simultaneous Re-runs → 1 fresh call).
- **Rule since:** never stop a run someone may be watching. Fix the design so it can't recur.

### Incident: server unavailable during an auto-reload
- **What happened:** the demo server ran with `--reload`. Editing code while a user's 68-page upload was being read made the server wait for that request before restarting, and it accepted nothing for several minutes.
- **Fix:** the demo server (`make serve`) never auto-reloads. `/api/status` reports `active_runs`, and restarts happen only when it is 0. Auto-reload is for `make dev` only.
- **Next step (not built):** run AI work as background jobs a page can reconnect to, instead of tying it to one HTTP request.

### Product model: Live AI → Saved → Offline backup (Basic, no AI)
- **Decision:** (Aishvarya's framing)
  - An AI analysis, once run, is **saved** and shown instantly afterwards, with a **Re-run with AI** button that replaces it.
  - **Offline** is the backup mode and never calls AI. It shows saved AI results where they exist, and otherwise uses **Basic mode**: a rules-only engine (`basic.py`) that works on any PDF.
  - Every report and answer is labelled: AI · just ran / AI · saved result / Basic · no AI.
- **Why:** the product must still work, honestly labelled, with no API key, no login and no network. The rules engine is also the brief's "credible alternative", measured against the AI.
- **Details:**
  - Saved Q&A answers are keyed to a fingerprint of the exact verified items. A Re-run changes the items, so old answers citing old item IDs retire automatically.
  - Basic mode refuses a document when it finds fewer than 5 clauses or no exclusions, because without AI it cannot tell a flyer from a policy.

### Measured: Basic (rules) vs AI
- Reference = the AI's verified items. A Basic hit means a Basic item quotes the same clause.

| Policy | Basic finds the same clause | …and the same type |
|---|---|---|
| Synthetic (rules written against it, so flattering) | 98% | 88% |
| Lemonade (real) | 66% | 55% |
| Allstate (real) | 65% | 46% |

- Basic is strong on exclusion lists and dollar limits, and weak on conditions and definitions. The AI's measured value is about one-third more clauses found and much better classification, plus plain-English explanations and real reasoning in Q&A.
- **AI extraction on the synthetic answer key:** 23/23 rules found (100%), 23/23 with the right type. The first measurement said 87%, but the test was too strict: it required the key phrase inside the quote. Fixed to "the item points at the clause containing the phrase".
- **Citation check on all AI output so far:** 0 items dropped. Allstate: 176 exact and 2 near-exact matches (≥99.3/100).

### Observation: the same model gives different extractions run to run
- Two Opus extractions of the identical Allstate PDF produced **178 and 212 items**. This turns the brief's assumption ("a chat answer varies run to run") into an observation, and it is why the product saves one result and builds the report from it. The second run overwrote the first, so the saved Allstate result is now the 212-item one.

## 2026-12-20 ~23:25 — Background jobs, independent review, library

### Analyses run as background jobs (`jobs.py`)
- **Decision:** `POST /api/jobs` starts an analysis in a server thread and returns a job id. The page follows it by polling `GET /api/jobs/{id}?after=N`.
  - **Stop:** `POST /api/jobs/{id}/cancel` kills the `claude -p` process (or closes the API stream). The pipeline stops between steps, and nothing half-done is saved.
  - **Duplicate requests:** the same request while a job is running attaches to that job.
  - **Activity:** the header Activity panel and the home page's "Recent activity" list (the home-page list was later removed as cluttered; the header Activity panel stays) every job with its latest step and detail. A pop-up appears when a background job finishes.
- **Why:** Aishvarya asked to stop runs, go back home while a run continues, and see what's running with its latest update. Tying an 8-minute AI read to one HTTP request was the root cause of both incidents above.
- **Assumption:** jobs live in memory, so a restart forgets them (the page says so). Reports and saved AI results are on disk and survive. A persistent queue is a production step, not a prototype one.
- **Waiting is visible:** a job waiting on another run's lock shows "Another run is already reading this policy, waiting for it". The lock wait is a poll, so it can still be stopped.

### Large documents need an OK before a live AI read
- Above 12,000 words with no saved result, the job doesn't start the AI. It offers **Use Basic now** or **Read with AI anyway (~N min)**, estimated from measured speed (~1,400 words/min). Triggered by the 68-page upload that would have taken about 12 minutes.

### Independent code review (separate agent, no context from me): what it found and what changed
- **High:**
  - Near-match quotes kept the model's wording, so a quote with "not" removed or "$1,000" changed to "$5,000" could pass at 97–98/100 and be shown in quotation marks. **Fixed:** the stored quote is now always the policy's own words at the matched spot, and a near-match that differs on any number or negation / exception word ("not", "no", "except", "without", "un-"/"non-" …) is rejected. Window edges are aligned word by word, so a neighbouring list number isn't counted as a difference.
  - Exact matches could start inside a word ("scheduled" inside "unscheduled"). **Fixed:** whole-word matching only.
  - Amounts written in words skipped the number check. **Fixed:** they must appear word for word.
  - Unexpected errors ended the stream with no message. **Fixed:** a catch-all error event, and a 502 for Q&A.
- **Medium:**
  - The saved-answer key ignored amounts and wording. **Fixed:** the fingerprint covers exactly what the model was shown.
  - The Q&A guard checked only citation ids. **Fixed:** "covered" backed only by exclusions becomes "can't determine", and any $ amount not in the cited clauses (or a sum / difference of them, such as limit minus deductible) gets a visible warning.
  - Also fixed: clearer CLI errors (exit code + output), and the "saved" label now requires both AI steps to be saved. The engine reason now says "saved result" vs "reading now".
- **Low:**
  - Uploads are read in chunks against the 20 MB limit.
  - The database is read in one transaction, and items are ordered by insertion (fixes ordering past 99).
  - Old Q&A rows are deleted on re-analysis.
  - A cited page one past the end is still searched.
- **Check after the stricter verifier:** all 313 real AI items still verify (0 newly dropped). Every review finding has a test in `tests/test_verifier.py`, `tests/test_guards.py` or `tests/test_api.py`.

### Your reports + delete
- **Your reports** on the home page lists every analysed PDF (AI and/or Basic report, item counts, last analysed).
- **Delete** removes the reports and Q&A history, and an uploaded PDF file (never a bundled sample). It can optionally remove the PDF's saved AI results. It is refused while a job for that PDF is running.

### AI review of Basic reports
- **"✨ Review with AI"** on a Basic report runs the AI as a job. The Basic report then shows what the rules missed and what they grouped differently (`compare.py`).
- **"✨ Ask AI instead"** appears on rules-made answers when Live is available.

## 2026-12-21 — Finishing pass: a self-inflicted data hazard, and the baseline test

### Incident: rebuilding the sample PDFs orphaned their saved AI results (caught and repaired)
- **What happened:** while preparing the README I ran `make samples`. The script rebuilt every generated sample PDF. A rebuilt PDF has the same text but different bytes (PDF timestamps), and saved AI results are keyed by the SHA-256 of the file's bytes. So the synthetic, Lemonade and flyer samples silently lost their saved results: Offline would have fallen back to Basic with no warning. I noticed because I had just tested that two rebuilds of the same PDF differ.
- **Repair:** `scripts/rekey_saved.py` moves saved results to the new hash, but only after proving they still apply. All 43 (synthetic) and 58 (Lemonade) saved items still verified against the rebuilt PDFs, and each saved Q&A answer was made from exactly those items. I took a backup first. Final state: 3/3 AI samples serve saved results again, 5/5 saved answers each, 0 items dropped. Six stale Q&A files per policy, from my earlier fingerprint scheme, could not be re-keyed and were removed (they could never have been served).
- **Prevention:**
  - `make_samples.py` now builds only missing files, never overwrites, and needs `--force` to rebuild.
  - `fetch_samples.py` warns if the downloaded Allstate PDF differs from the one the saved result was made on.
  - `tests/test_samples.py` fails loudly if any AI sample has no saved result under its current bytes, and runs `make_samples.py` to prove it changes nothing.
- **Lesson (and a real design limit):** keying saved results by file bytes is correct (the result is only valid for that exact input) but brittle for generated files. A production version would key by the extracted text, or version the files.

### Plain-chat baseline (brief Section 8): measured, and it did not go the way the brief assumed
- **Setup:** same model (Opus 5.5, medium effort), same input text as the product, the prompt "give me a full coverage report with citations", 3 independent runs, nothing saved or reused. Graded with the product's own quote matcher (`scripts/analyze_baseline.py`). Results are in `docs/baseline_*.json`.
- **Grader bug found along the way:** my first quote extractor paired quotation marks across lines and reported 23–36% of the chat's quotes as "not in the PDF". Most were not quotes at all. Inspecting the examples caught it, and I fixed the extractor (pairing within a line only, and requiring sentence-like text). I report the corrected numbers only.
- **One false alarm also found:** a quote the matcher flagged as "changed" was a page footer ("Page 1 of 6") sitting in the middle of a sentence at a page break. The chat quote was right. It is also a real limit of the product's verifier: a true quote that spans a page break with a footer inside is dropped (safe direction; none of the 313 AI items hit it).
- Results are in the writeup (Section 4). The corrected headline: plain chat quoted accurately, so "chat misquotes" is **not** supported on a short plain-English policy. What the data does support is incompleteness, run-to-run variation, and silence about what the policy leaves out.
- **Numbers (corrected grader, 3 runs per policy):** quote accuracy 95–98% (synthetic), 97–98% (Lemonade), 96–99% (Allstate). A single run quoted 84–91% / 69–88% / **40–51%** of the product's verified clauses, and 12% / 31% / 28% of them appeared in only some runs. Across the 9 runs, none told the reader the policy was silent on a topic it never mentions. On the synthetic answer key (23 rules) chat found 23/23 in every run, the same as the product, so on a short policy there is no recall gap. Cost and time per run: $0.10–0.16 / ~45 s (short policies) and $0.24–0.45 / ~96 s (Allstate), against the product's extraction at $0.27–0.35 / 88–114 s and $1.17 / 424 s.
- **What this changes:** the brief's own kill test ("chat gives complete, correct, consistent reports") is half-failed: chat is *correct* but not complete on long policies, not consistent, and silent on gaps. Accuracy is therefore not the product's edge. The consumer case is narrower than assumed, and the value rises with policy length and volume, which points at the business (agent) version.
- **Limits of this evidence:** the reference for "clauses quoted" is the product's own non-deterministic extraction, not human labels; chat is told to quote every point, so an unquoted clause may be summarised rather than missed; one model, one phrasing of the prompt, three runs.

### Second independent review (jobs, delete, Stop): what it found and what changed
- **Medium, fixed:** "Read with AI anyway" dropped the re-run flag, so a Re-run of a large policy silently showed the old saved result. The flag now survives the confirmation step.
- **Medium, fixed:** deleting an uploaded copy of a sample's exact bytes with "also delete saved AI results" would have wiped that sample's shipped offline results. Saved results that belong to a bundled sample are now never deleted (the dialog hides the option too), and a delete only removes `.json` results, never live lock files.
- **Fixed:** Stop on a job still waiting for a worker now ends it at once, not minutes later; a missing PDF gives a clear 410 instead of a 500; uploads are written atomically and an identical re-upload does not rewrite a file a job is reading; a refused or failed upload no longer leaves an undeletable file behind; a job whose pipeline ends without a result is marked failed instead of "running" forever; a job trimmed from history gives a 404 instead of a 500; a job that starts and ends between two page polls still produces its "report ready" notice.
- **Left as is (low):** lock files accumulate in `saved_ai/` (harmless; `make clean` removes them); the upload handler reads the file's bytes on the event loop; the delete check and the delete are not one atomic step.
- Each fix has a regression test in `tests/test_api.py`.

## 2026-12-21 16:43 — After submission prep

### Temporary login + "use your own API key" on the hosted demo
- **Decision:** a single shared username and password (host secrets `APP_USER`, `APP_PASSWORD`; off when unset), and inside the app an **Own API key** switch. The key stays in the browser tab (`sessionStorage`) and is sent per request in a header. The server holds it in a ContextVar for that request and the job it starts, and never stores or logs it. Results made with it are saved as normal (Aishvarya's call: a single user, so sharing saved results is fine). **Log out** clears the key and is refused while anything is running (Aishvarya's rule: a running job may be using the key).
- **Why:** the public demo has Live AI switched off, so reviewers could only see saved results. This lets the team watch a real live run without the owner's key living on the server.
- **Considered and not chosen:** storing the key on the server encrypted with the password. Encryption would need a new library (`cryptography`), and the free host wipes its disk on every restart. Everyone with the shared password could decrypt the key anyway, so it adds little.
- **Assumptions and limits:** one trusted small group. The session is an HMAC-signed cookie (standard library only, 12 hours, HttpOnly, SameSite=Strict). Changing the password logs everyone out. A wrong password waits 1 second. The key is readable by scripts on the page while the tab is open, the usual browser-storage risk. A Re-run on a sample with a user's key replaces that sample's saved result on the host until the next deploy. `/api/status` stays open for the host's health check. Covered by `tests/test_auth.py` (9 tests), including that the key reaches the background job and does not leak into the next request.

## 2026-12-21 16:52 — Faster AI reads of long policies

### Parallel page chunks above 12,000 words
- **Decision:** a policy over 12,000 words (`CHUNK_MIN_WORDS`) is split into page chunks of about 8,000 words with one page of overlap (`chunker.py`). Up to 6 chunks are read at the same time by the same model at the same effort (Opus 5.5, high). Every chunk also gets a code-built outline of the whole policy's headings, for cross-references. The merge is pure code, and it drops an item only when it sits on the page it **shares** with the previous part, and that part has the same kind, page, numbers and quote there (≥95 fuzzy or containment). Each drop is logged and shown as a progress note. Items within one part, items off the overlap page, and quotes that differ in a number ($1,000 vs $5,000) are never merged.
- **Why:** one call over a 70-page policy runs about 1,400 words/min, so 15–20+ minutes. In parallel, the wait is about the slowest chunk (est. 6–8 min for ~30,000 words). Accuracy is still guarded by the verifier on every item.
- **Failure rules:** each part is retried once. If any part still fails, the whole extraction fails with a clear message: no partial report, because it could miss exclusions. Finished parts stay saved, so a retry only re-reads what failed, including a Re-run: a part saved after the last complete result is reused, not paid for again. All parts are left to finish before the error is raised (stopping siblings would waste paid work). Stop reaches every worker thread (each task runs in a copied context, so `CANCEL`, progress notes and the user's own key carry over). The per-key file lock means two jobs on one policy read each part once.
- **Assumptions and limits:** costs about 10–30% more tokens (instructions + outline + overlap per part), estimated and not yet measured. Short policies, including every bundled sample, keep the single call and their saved results. A long policy saved by a one-call read before this change still loads (both saved-result checks use one rule). The time estimate in the "large document" prompt now assumes parallel parts and needs recalibrating after the first real long run. `MAX_PAGES` is still 80, so a 90-page policy is still refused. Covered by `tests/test_chunker.py` and `tests/test_extract_merge.py` (no AI, no spend). A code review found 3 issues before commit (over-eager de-duplication, the two saved-result checks disagreeing, Re-run paying again for finished parts); all three were fixed, each with a test.
