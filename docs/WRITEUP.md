# Policy Coverage Report — case study write-up

**MiraFlores AI Engineer (Tax) take-home · Aishvarya**

Live prototype: <https://policy-coverage-report.onrender.com> · Video walkthrough: [Google Drive](https://drive.google.com/drive/folders/1TMxTwKnU-3tH2DVbpiPgXSOd_ZgdinsJ?usp=drive_link) · Source code and README: <https://github.com/aishwaryasalvi777/policy-coverage-report>

> **In one line:** upload a renters-insurance policy PDF and get a plain-English report of what is covered, what is not, the catches, and what the policy never mentions. Every line is backed by a clause that code has verified in the PDF, and the tool refuses rather than guesses.

## 1. Three problems

| | Where I met it | Who has it | What happens if it stays unsolved |
|---|---|---|---|
| **A. Coverage blind spots (chosen)** | Renting my apartment: the move-in came with a stack of papers, the insurance policy was one more long document in the pile, and I signed it without reading past the first page. I did not know what it covered, and I still don't. | Renters and homeowners | People learn about an exclusion or a low limit when a claim is denied, the worst moment to find out |
| **B. Manual demand forecasting** | My AI/ML engineering work at New Era Cap: purchase buys and vendor capacity were planned by hand in Excel, from sales history spread across many sheets. I built the forecasting workflow that replaced it. | Supply-chain planners | Slow, error-prone planning that does not scale, leading to overstocking, stockouts and higher carrying costs |
| **C. Job-search tracking** | My own job search: tracking applications, recruiter emails, LinkedIn messages and calls across different places became hard, so I built a small tracker for myself. | Anyone applying to dozens of roles | Statuses get lost, follow-ups are missed, and good leads go cold |

## 2. Why A, and what I observed versus assumed

**Why A over the others**

- **Over B:** I have already built a solution to B, so it shows little new, and it is far from MiraFlores's space.
- **Over C:** I have already solved C for myself, and it is a crowded market (JobSnap, Trackr and ApplyInbox already build the pipeline from Gmail).
- **Why A fits:** it is the same problem MiraFlores works on, turning dense financial documents into something a person can trust. I chose an adjacent domain I can explain and defend over tax content I could not.

**Observed by me**

- **In the news:** stories of insurance claims being denied come up again and again, and often the person only learned at that moment that their loss was not covered.
- **A US survey I found:** in a 2024 survey of 400 insurance buyers, 86% said they understood their coverage, yet many were wrong or unsure when asked about specifics ([Trusted Choice / Big "I"](https://www.businesswire.com/news/home/20240618486693/en/Survey-Most-Americans-Do-Not-Fully-Understand-Insurance-Coverage...Yet-86-Say-They-Do)). It is one small survey, sponsored by an insurance agents' group, so I treat it as a sign the problem exists, not a measure of its size.
- **My own experience:** past the first two or three pages, a policy PDF stops being readable for me. The wording is dense and legal, and the important limits and exclusions are spread across many sections.
- **While building:** the measured results are in Section 4.

**Assumed, and untested**

- People would read a proactive report *before* a claim, rather than search only after one.
- My 10-item list of common gaps (flood, earthquake, sewer backup, mold, a roommate's things, business equipment, valuables, dog bites, theft from a car, short-term rental) matches what really surprises renters.
- Two public policies and one I wrote are typical of the wording out there.

## 3. The chosen problem and my approach

**Today versus a better outcome**

| What people do today | Why it falls short |
|---|---|
| Don't read the policy | They find the catches only when a claim is denied |
| Ask the insurer's chatbot | It answers only what you ask, and it speaks for the company that pays the claim |
| Paste it into a general AI chat | It answers only what you ask, misses parts of long policies, and doesn't say what the policy leaves out |

**A better outcome:** before anything goes wrong, a plain-English report shows what is covered, what is not, the catches, and what the policy never mentions. Every point links to the exact clause, so you can check it yourself.

**My first step (what I built)**

- **In:** one renters-insurance policy PDF.
- **Out:** a verified report, plus answers to "am I covered if…?" questions.
- **The rule:** if no clause in the policy backs a point, it is left out. For a question, the answer becomes "can't tell, ask your agent", with the exact question to ask.

**Alternative I considered:** a simple "chat with your policy" box. I didn't choose it because people only ask about what they already think of. The real risk is the gaps they don't know to ask about.

**Who does what**

| Part | Handled by | Why |
|---|---|---|
| Is this file a policy? Find every coverage, exclusion and limit. Answer a "what if" question. | AI | These need language understanding |
| Read the PDF, check every quote against it, build the report, list what is missing | Regular code | These must be exact and repeatable |
| Answer the "ask your agent" questions | A person (the insurance agent) | The tool explains; it never acts for the user |

**Where it could go next**

1. **Now:** one renters policy, one report.
2. **Next:** compare two policies; show what changed at renewal; cover home, auto and health policies.
3. **Bigger:** a business version, where an insurance agent or advisor runs it for all their clients at once. I now think this is the strongest use (Section 4). It is also MiraFlores's kind of problem: a firm with 500 client documents can't paste them into a chat and trust the answers. It needs complete, checkable results.

**What I still need to learn**

- Would people read a report like this *before* a claim?
- How do agents review their clients' policies today?
- How much does policy wording vary between insurers?

**When I would stop:** if a free AI chat already gave complete, correctly quoted and consistent reports, there would be no need for this tool. Section 4 tests exactly that.

## 4. What I built, and what the evidence says

**How it works**

| Step | What happens | Done by |
|---|---|---|
| 1. Read | Get the text out of the PDF | Code |
| 2. Check | Is this a policy? | Code, then AI |
| 3. Extract | Find every coverage, exclusion and limit, with its quote | AI |
| 4. **Verify** | **Confirm each quote is really in the PDF; drop any that fail** | Code |
| 5. Report | Sort into Covered, Not covered, Watch-outs, Not mentioned | Code |
| 6. Answer | Answer "am I covered if…?" from verified clauses only | AI, checked by code |

**Works without AI:** a rules-only Basic mode runs on any PDF, and saved AI results can be reused.

**Results**

- 313 clauses across three policies, **0 failed** the verify step.
- Found **23 of 23** rules in my synthetic policy's answer key.
- Correctly refused a menu, an insurance flyer and a scanned page.

**Is a normal AI chat good enough?** I asked a general AI chat for a full report, 3 times per policy.

| | Short policy (3 pages) | Long policy (20 pages) |
|---|---|---|
| Quotes accurate | 95–98% | 96–99% |
| Clauses covered in one run | 84–91% | **40–51%** |

- **Chat quotes accurately**, so accuracy is not the difference.
- **It misses half of a long policy**, changes from run to run, and **never said what the policy leaves out**.
- **So:** the value grows with long policies and repeat use, which points to a business version for agents.
- **Limit:** the verify step proves a quote exists, not that the explanation is right.

## 5. How AI was used, and how I tested it

**How I used AI**

- **Claude Code** wrote the plan, code, tests and drafts, from my brief.
- **I made the key decisions:** a React UI, an offline no-AI mode, stoppable background jobs, and refusing rather than guessing.
- **Reused from my earlier work:** design ideas only (check claims against the source; refuse when unsure). No code copied.

**How I tested it**

- **Real AI runs:** every sample policy was read by AI through the Claude Code CLI.
- **Two ways to run the AI:** the Claude Code CLI or the Claude API with your own key. Both use the same models and prompts.
- **Bad and unusual files:** a menu, an insurance flyer, a scanned page, and a non-sample PDF I uploaded myself.
- **90 automated tests**, run without any AI or cost.
- **Two independent AI code reviews.** They found real bugs (for example, a dropped "not" could pass the verify step), all fixed and tested.
- **My own mistakes** are logged in `docs/DECISIONS.md`.

**What is real, and what is not**

| Status | Details |
|---|---|
| **Built and working** | The full pipeline, verify step, Basic mode, saved results, Q&A, background jobs, React UI with PDF preview, and a login on the live demo |
| **Synthetic** | One policy, fictional and labelled so on every page |
| **Not built yet** | OCR for scans; other policy types; policy comparison; the business version; real user accounts |

## 6. Engineering extras (beyond the brief)

- **Deployed:** live on Render with Docker; it redeploys on every push to GitHub.
- **Secure login:** the password is kept as a host secret, never in code; sessions use a signed, expiring cookie.
- **API keys never stored:** your key stays in your browser tab and is never saved or logged by the server.
- **Reliable jobs:** runs continue if you close the tab, can be stopped, and never run twice for the same file.
- **Cost control:** AI results are saved and reused, and the cost of every AI call is tracked.

## 7. What is next

**Done so far:** the full build, the UI, the live deployment, the login and the API-key option.

**What I would do next**

1. **Smarter offline mode:** use past AI results to suggest better rules for Basic mode, so it improves without AI.
2. **More policy types:** go beyond renters insurance to health, home, auto and other policies.
3. **A plug-in:** offer it as a connector that Claude, or any website, can use in its own tab.
4. **Cost at scale:** measure and lower the cost per policy for high volumes.
