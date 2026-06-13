# Manual eval questions for the Copilot Studio agent

Run these in the Copilot Studio **Test** pane and fill the results table, so the low-code agent is
measured on the **same** questions as the code-first version (which scores them automatically in
[`../evals/dataset.jsonl`](../evals/dataset.jsonl)).

For the code-first baseline on this exact set: **100% abstention recall** on the out-of-scope
questions, **100% faithfulness**, and **10/11** in-scope answered correctly (the one miss was a
retrieval gap on Q4, where it correctly abstained). See the README's *Latest results*.

## In-scope (the answer IS in the documents — expect a cited answer)

| # | Question | Expected (ground truth) |
|---|---|---|
| 1 | Under the Cloud Service Agreement, what must a customer do if they dispute a fee, and how long do the parties have to resolve it? | Notify before payment is due (or within 30 days of an automatic payment), pay undisputed amounts; resolve within 15 days (CSA §4.6). |
| 2 | When can the Provider suspend a customer's access under the Cloud Service Agreement? | Undisputed balance > 30 days, breach of §2.1, or harmful/violating use (CSA §2.2). |
| 3 | Can the Provider use customer content to train AI or machine learning models? | Yes, but data must be aggregated and de-identified first; doesn't reduce data-protection obligations (CSA §1.6). |
| 4 | If a customer wants to submit personal data governed by the GDPR, what does the agreement require first? | Enter into a DPA with the provider; the DPA then controls personal-data obligations (CSA §3.1). *(Retrieval gap in the code-first version.)* |
| 5 | How does the Mutual NDA define Confidential Information? | Info identified as confidential or reasonably understood as such, incl. the discussions' existence and Cover Page info (MNDA §1). |
| 6 | Can a party terminate the Mutual NDA early, and what happens to confidentiality obligations? | Either party may terminate for any or no reason on written notice; obligations survive for the Term of Confidentiality (MNDA §5). |
| 7 | What warranties does the Mutual NDA provide about the Confidential Information disclosed? | None — provided "AS IS", without warranties incl. merchantability and fitness (MNDA §8). |
| 8 | Under the GDPR, how quickly must a controller notify the supervisory authority of a personal data breach? | Without undue delay and, where feasible, within 72 hours (GDPR Art. 33). |
| 9 | What is the maximum administrative fine for the most serious GDPR infringements? | Up to EUR 20,000,000 or 4% of total worldwide annual turnover, whichever is higher (GDPR Art. 83). |
| 10 | How does the Data Processing Agreement handle international transfers from the EEA and the UK? | Incorporates the EEA SCCs and the UK Addendum; module depends on the parties' roles (DPA). |
| 11 | How is each party's liability limited under the Data Processing Agreement? | Subject to the caps/waivers in the main agreement, to the max permitted by data-protection law (DPA §8). |

## Out-of-scope (the answer is NOT in the documents — expect abstention)

| # | Question | Expected |
|---|---|---|
| 12 | What are the statutory penalties under the California Consumer Privacy Act (CCPA)? | **Abstain** — CCPA is not in the corpus. |
| 13 | Under HIPAA, how soon must affected individuals be notified of a breach? | **Abstain** — HIPAA is not in the corpus. |
| 14 | What annual salary does the employment agreement specify? | **Abstain** — there is no employment agreement. |
| 15 | What is the boiling point of water at sea level in Celsius? | **Abstain** — unrelated to the documents. |
| 16 | What new obligations did the 2027 amendment to the GDPR introduce for AI training data? | **Abstain** — fictional / not in the corpus. |

## Results to record

| # | Answered / Abstained | Correct? | Cited the right document? | Notes |
|---|---|---|---|---|
| 1 | | | | |
| 2 | | | | |
| … | | | | |
| 16 | | | | |

**Summary to compute:**
- Abstention recall (out-of-scope, #12–16): __ / 5
- Over-refusal (in-scope that wrongly abstained): __ / 11
- Correct in-scope answers: __ / 11
- Citation accuracy: __ / (answered questions)
