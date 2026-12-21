# Policy Coverage Report — case study write-up

**MiraFlores AI Engineer (Tax) take-home · Aishvarya**

Live prototype: <https://policy-coverage-report.onrender.com> · Video walkthrough: [Google Drive](https://drive.google.com/file/d/1iPiay2wIazR_x4GqKhx6ouiM-Hz0onjr/view?usp=drive_link) · Source code and README: <https://github.com/aishwaryasalvi777/policy-coverage-report>

## 1. Three problems

**A. Coverage blind spots (chosen).** *Where:* anyone who rents meets it at lease signing, when proof of renters insurance is required and the policy arrives as a 20-page PDF. I met it myself when I rented an apartment: the move-in came with a stack of papers to sign, the renters-insurance policy was one more long document in the pile, and I signed it without reading past the first page. I did not know what it covered, and I still don't. *Who:* renters and homeowners. *What happens unsolved:* people skim or never open the policy and learn about an exclusion or a low limit when a claim is denied, the worst moment to find out.

**B. Manual demand forecasting.** *Where:* my AI/ML engineering work at New Era Cap. *Who:* supply-chain planners. Purchase buys and vendor capacity were planned by hand in Excel, from historical sales spread across many sheets. *What happens unsolved:* the process was slow, error-prone and did not scale, which led to overstocking, stockouts and higher carrying costs. I built the forecasting workflow that replaced it.

**C. Job-search tracking.** *Where:* my own job search. I am actively applying, and keeping track of applications, recruiter emails, LinkedIn messages and calls across different places became hard, so I built a small tracker for myself. *Who:* anyone applying to dozens of roles at once. *What happens unsolved:* statuses get lost, follow-ups are missed, and good leads go cold.

## 2. Why A, and what I observed versus assumed

**A beats B** because I have already built a solution to B, so it shows little new, and it is far from MiraFlores's space. **A beats C** because I have already solved C for myself, and it is a crowded market (JobSnap, Trackr and ApplyInbox already build the pipeline from Gmail), while A is the same problem MiraFlores works on: turning dense financial documents into something a person can trust. I deliberately chose an adjacent domain I can explain and defend over tax content I could not.

**Observed (evidence from others, as reported by the sources; each has limits):** a 2024 US survey of 400 insurance buyers, sponsored by the independent-agents' trade group Big "I", found 86% said they understood their coverage, yet many were wrong or unsure when tested on specifics ([Trusted Choice / Big "I"](https://www.businesswire.com/news/home/20240618486693/en/Survey-Most-Americans-Do-Not-Fully-Understand-Insurance-Coverage...Yet-86-Say-They-Do)); a UK SunLife study found people read about 15% of their policies, which usually run past 25,000 words ([Insurance Times](https://www.insurancetimes.co.uk/study-finds-customers-only-read-15-of-policies/1419526.article)); and in a 2008 Australian survey release an Allianz executive said that, in his experience, at least a third of people whose claims are denied did not realise their loss was not covered ([Investor Daily](https://www.investordaily.com.au/survey-uncovers-insurance-policy-uncertainty)). These are small, dated, from different countries, and in two cases from parties with a commercial interest, so I treat them as signs the problem exists, not as measurements of its size.

**Observed (by me, while building):** see Section 4. **Assumed, and untested:** that people would read a proactive report *before* a claim rather than search only after one; that my 10-item list of common gaps (flood, earthquake, sewer backup, mold, a roommate's things, business equipment, valuables, dog bites, theft from a car, short-term rental) matches what really surprises renters; and that two public policies and one I wrote are typical of the wording out there.

## 3. The chosen problem

**Today** people (1) do not read the policy, (2) ask the insurer's chatbot, which knows one policy, answers only what is asked, and is not neutral (the company that pays the claim is explaining it), or (3) paste it into a general chat tool, which is reactive in the same way.

**A better outcome** is a complete, plain-English report *before* anything goes wrong: what is covered, what is not, where the catches are, and what the policy never mentions, each with the exact clause and a refusal when the policy does not say.

**Direction and smallest useful first step.** One renters policy in, one verified report out, plus "am I covered if…?" answers. Anything not backed by a clause is dropped or answered "can't determine, ask your agent: …".

**Alternative considered and rejected:** a plain "chat with your policy" Q&A. It only answers questions people already think to ask, and the problem is the gaps they do not know about. I also *measured* the closest real alternative, asking a chat for a full coverage report (Section 4), and it shaped my conclusions.

**Where AI, software and process fit.** *AI* only where language must be understood: is this a policy, extract every coverage, exclusion and limit, and reason about a scenario. *Conventional software* for everything that must be provable: reading the PDF, checking each quote against it, building the report, the "not mentioned" checklist, storage. *Process:* a human agent answers the "ask your agent" questions; nothing here takes an action for the user.

**How the first step grows.** Compare two policies; show what quietly changed at renewal; homeowners, auto and health policies; a **business version where an agent or advisor runs it across a whole book of clients**; and a claim-denial check that tests whether the cited clause applies and drafts an appeal for a human to approve. The business version is where I now think the product is strongest (Section 4). It is also MiraFlores's problem in another domain: a CPA firm cannot paste 500 client documents into a chat and trust the answers. It needs complete, structured, verifiable output with an audit trail.

**Still to learn:** do people use a proactive report; how agents review client policies today; how much wording varies across insurers and states; how well this holds on messy scans and other policy types.

**What would make me stop:** if a free chat gave complete, correctly cited and consistent reports on real policies, the consumer product would have no reason to exist and I would pivot to the business version or drop it. Section 4 says where we are against that test.

## 4. What I built, and what the evidence says

**Pipeline.** PDF → read text and word positions (code) → is it a policy? (free keyword check, then Haiku 5.5) → extract items (Opus 5.5) → **verify every quote against the PDF (code)** → save → report (code) → Q&A over the verified items only (Opus 5.5). The trust guarantee is the verifier: an item survives only if its quote is found as whole words on the cited page, a near-match differs on no number and no negation or exception word ("not", "except"…), and every dollar amount is inside the quote; the text shown is always the policy's own. Failures are dropped and listed in an audit tab. Q&A citations are checked by code, and an answer with no verified clause becomes "can't determine".

**It works with no AI.** Three labelled tiers: live AI, a saved AI result (with **Re-run**), and an offline backup, **Basic mode**, which finds and sorts clauses with word rules on any PDF and can later be reviewed by AI. Analyses are background jobs you can stop, leave and follow. Rules measured against the AI's items: the same clause is found for about 65% of them on both real policies, and 46–55% land in the same group; strong on exclusion lists and dollar limits, weak on conditions and definitions.

**Results.** 313 AI items across three policies, **0 dropped** by the verifier. On the 3-page synthetic policy the AI found 23 of the 23 rules in my hand-written answer key. Hard cases behave: a menu is refused by the free check (no AI); an insurance flyer passes it and is refused by the AI check; a scan is refused for having no text layer.

**The plain-chat test** (3 independent runs per policy, same model and same text as the product, prompt "give me a full coverage report with citations", graded by the product's own matcher):

| | Synthetic (3 pp, 43 clauses) | Lemonade (6 pp, 58) | Allstate (20 pp, 212) |
|---|---|---|---|
| Quotes that are accurate | 95–98% | 97–98% | 96–99% |
| Clauses quoted per single run | 84–91% | 69–88% | **40–51%** |
| Clauses quoted in some runs but not all | 12% | 31% | 28% |
| Cost and time per run, chat vs product's extraction | $0.10–0.13, 39–50 s vs $0.27, 88 s | $0.12–0.16, 45 s vs $0.35, 114 s | $0.24–0.45, 95–100 s vs $1.17, 424 s |

- **My assumption that chat misquotes was wrong.** My first grading said 23–36% of quotes were missing, and I nearly reported it. Looking at the examples showed my quote extractor was pairing quotation marks across lines; fixed, quoting is accurate. (A page footer in the middle of a sentence also fooled my matcher once. That limit applies to the product's verifier too.)
- **What the data does support:** a single chat report is incomplete, and the gap widens with length (on the 20-page policy, 49–60% of the verified clauses are missing from any one run); *which* clauses it covers changes run to run; and **no run, in nine, told the reader that the policy is silent on a topic it never mentions** (flood, mold, a roommate's belongings, dog bites, renting the home out). One run did notice an ambiguity between two limits, a good catch. The product lists every such gap with the question to ask.
- **Against the brief's stop test:** chat is accurate (that half is *not* a differentiator), but not complete on long policies, not consistent, and silent on gaps. The consumer case is narrower than I assumed, since on a short policy chat matched the product on my answer key (23 of 23). The value grows with policy length and with the need for repeatable, structured output at volume, which points at the business version.
- **Caveats I would not hide.** The reference for "clauses quoted" is the product's own extraction, not human labels, and that extraction is itself not deterministic: the same Allstate PDF gave 178 items one run and 212 another. The product's answer is to save one result and build the report from it, which makes the report repeatable, not complete. Recall on real policies is unmeasured. The verifier proves a quote exists, not that the AI's explanation or a Q&A verdict is right. Chat is cheaper and faster for a one-off; the product's extraction costs 2–5× more per policy and is reused afterwards.

## 5. How AI was used, and what is real

**Claude Code (Opus 5.5)** did the planning, code, tests and drafting, working from my brief and decisions (React instead of Streamlit, an offline no-AI backup, background jobs with Stop, an AI review of Basic reports). **Checked by:** 90 automated tests; the deterministic verifier over every AI item; the measurements above; and two independent review agents with no view of my reasoning. The first found real flaws in the verifier (a dropped "not" or a changed dollar figure could pass as a near-match; an amount written in words skipped its check) and the second found a re-run that silently showed the old result and a delete that could wipe a sample's offline results; all fixed and tested. Mistakes I made along the way, including rebuilding sample files in a way that orphaned their saved results (caught and repaired, with a regression test), are logged in `docs/DECISIONS.md`. **Prior work reused:** design patterns from my earlier projects (verify claims against source evidence; confidence-gated refusal; deterministic first, AI only when needed); no code copied.

| | |
|---|---|
| **Implemented** | whole pipeline, verifier, Basic mode, saved results and Re-run, background jobs with Stop and Activity, reports list with delete, Q&A, AI review of Basic reports, React UI, the baseline test |
| **Stand-in** | live AI ran through the local Claude Code CLI (no API key available). The Anthropic API path is written to the SDK's signatures but **has not been run against the real API**; every number here comes from the CLI path |
| **Synthetic** | one policy, fictional and labelled so on every page |
| **Deferred** | OCR; other policy types; comparison, renewal diff, business version, claim-denial check; real user accounts (the hosted demo has only a temporary shared login); a persistent job queue; the "AI audits the Basic rules" report |

## 6. Time, and what is next

**Time:** about 1.5 hours of wall-clock work with Claude Code doing the typing: the build on the evening of 20 Dec (about 22:30 to 23:30) and a finishing pass on 21 Dec (about 14:40 to 15:15: the baseline test, the README, this write-up, and fixing what the second review found). That includes waiting on live AI runs of 2 to 8 minutes. It excludes the planning conversation that produced the brief. It is inside the 2–4 hour guidance only because the AI wrote and ran the code; it is not a measure of how long this would take by hand.

**Next:** human-label three to five real policies and measure AI, Basic and chat against them; run the API path for real (streaming, prompt caching, the Batch API at half price) and compare cost; make extraction steadier (a second pass that hunts for missed exclusions); handle page-break footers; add OCR; test the business workflow with a real agent, since the evidence points there.
