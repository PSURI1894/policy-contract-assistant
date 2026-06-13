# Rebuilding the assistant in Microsoft Copilot Studio

This guide rebuilds the **same** policy/contract assistant — same four PDFs, same "answer with
citations / say I don't know" behaviour — as a **low-code** agent in
[Microsoft Copilot Studio](https://copilotstudio.microsoft.com). The point is a fair, apples-to-apples
counterpart to the code-first LangGraph version so the trade-offs in
[`COMPARISON.md`](COMPARISON.md) are concrete.

> Copilot Studio's UI labels change between releases; the **concepts** (knowledge sources, grounding
> to knowledge only, instructions, citations) are stable even when the exact menu names drift. Where
> a step is version-sensitive it's flagged.

## Prerequisites

- A Microsoft 365 account with access to Copilot Studio (a Copilot Studio **trial** works), and
  permission to create agents in a Power Platform environment.
- The four corpus PDFs from [`../data/raw/policies/`](../data/raw/policies/): `gdpr.pdf`,
  `common_paper_mutual_nda.pdf`, `common_paper_cloud_service_agreement.pdf`,
  `common_paper_data_processing_agreement.pdf`.

## Steps

### 1. Create the agent
1. Go to **copilotstudio.microsoft.com** and pick your environment (top-right).
2. **Create → New agent.** Skip the conversational setup ("Skip to configure").
3. Name it `Policy & Contract Assistant`. Description: *"Answers questions about a set of policy,
   contract, and regulatory documents, with citations, and declines when the documents don't cover
   the question."*

### 2. Add the PDFs as knowledge
1. Open the agent's **Knowledge** tab → **Add knowledge → Files** (upload), or **SharePoint** if you
   prefer to host them there.
2. Upload all four PDFs. Wait for indexing to complete (status turns to *Ready*).
   - *Note:* Copilot Studio does its own chunking/embedding behind the scenes — you don't control
     chunk size, overlap, or the embedding model. This is the central difference from the code-first
     version (see the comparison).

### 3. Ground answers to knowledge ONLY (the key step)
1. Go to **Settings → Generative AI** (or **Agent → Generative AI**).
2. Set the response behaviour so the agent uses **only its knowledge sources** — turn **off** the
   option that lets the model answer from its own general/world knowledge (often labelled
   *"Allow the AI to use its own general knowledge"* or *"Use general knowledge"*).
3. Set **content moderation** to **High** (favours precision/grounding over coverage).

Without this step the agent will happily answer CCPA/HIPAA questions from the model's training data —
defeating the whole "only answer from the documents" guarantee.

### 4. Enforce citations + the abstention behaviour via Instructions
In **Instructions** (the agent's system prompt), paste:

```
You answer questions about a set of policy, contract, and regulatory documents using ONLY the
uploaded knowledge sources.

- Always cite the source document for every fact you state.
- Quote contractual and regulatory language precisely; do not paraphrase numbers, durations,
  thresholds, monetary caps, or defined terms loosely.
- You are not a lawyer. Do not give legal advice or draw legal conclusions; report only what the
  documents say.
- If the answer is not contained in the knowledge sources, do not guess and do not use outside
  knowledge. Reply with exactly: "I couldn't find an answer to that in the provided documents."
```

### 5. Confirm in-text citations
Copilot Studio surfaces citations for generative answers grounded on knowledge by default. Verify in
the test pane that answers show a numbered/source reference back to the originating PDF. (Granularity
is document/section-level — it does not expose a page number the way the code-first API does.)

### 6. Test
Open the **Test** pane and run every question in [`eval-questions.md`](eval-questions.md). Record, for
each: did it answer or abstain, was the answer correct, and did it cite the right document. Fill the
results table in that file.

### 7. (Optional) Publish
**Publish** the agent and add a channel (e.g. a **Teams** app or a **demo website**) if you want a
shareable live version for the portfolio.

## What you can't do here (by design of the platform)
- Tune chunking, the embedding model, `k`, or add a reranker.
- Run an automated, versioned eval suite in CI (testing is manual in the test pane / via transcripts).
- Get page/clause-precise citations or a structured `{document, page, section}` payload.
- Implement a *deterministic* refusal — abstention depends on the model following the instruction.

These are exactly the axes quantified in [`COMPARISON.md`](COMPARISON.md).
