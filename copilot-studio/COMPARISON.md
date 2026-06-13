# Code-first (LangGraph) vs. low-code (Copilot Studio)

Two builds of the **same** policy/contract assistant — same four PDFs, same "cite your sources /
say I don't know" contract — let us compare the approaches on the things that actually matter for a
legal/compliance deployment, rather than in the abstract.

- **Code-first** = this repo: LangGraph agent, Chroma + local embeddings, FastAPI, a versioned eval
  harness.
- **Low-code** = the Copilot Studio agent built per [`BUILD_GUIDE.md`](BUILD_GUIDE.md).

Cells marked _(measure on your tenant)_ depend on your Copilot Studio environment and licensing; run
[`eval-questions.md`](eval-questions.md) and drop the numbers in. Everything in the code-first column
is measured (see the README's *Latest results*).

## At a glance

| Dimension | Code-first (LangGraph) | Low-code (Copilot Studio) |
|---|---|---|
| **Retrieval control** | Full — chunk size/overlap, `k`, embedding model, dense vs hybrid BM25+rerank, all configurable and A/B-tested | None exposed — Microsoft chooses chunking, embeddings, and ranking |
| **Citation fidelity** | Structured `{document, page, section}`; deep-linkable | Document/section-level references; no page-precise structured payload |
| **"I don't know" guardrail** | Two-layer: **deterministic** refusal (no model call) + prompted refusal | Prompt/instruction-driven only; depends on the model obeying, plus the "knowledge-only" toggle |
| **Automated evaluation** | Versioned `dataset.jsonl` + `run_evals.py` in CI; correctness, faithfulness, abstention recall | Manual testing in the test pane / transcript review; no built-in scored eval suite |
| **Cost model** | Pay per token (Claude) + your own (cheap) hosting; local embeddings are free | Per-message consumption / Copilot Studio licensing; no token-level control |
| **Latency** | Tunable (model, `k`, rerank on/off); self-grade+rewrite adds hops | Managed; opaque, generally fast _(measure on your tenant)_ |
| **Data residency / governance** | You choose where it runs and where data lives (fully self-hostable, air-gappable) | Runs in Microsoft 365 / Power Platform; governed by your tenant's compliance boundary |
| **Time to first working agent** | Hours–days (write + wire + test the pipeline) | Minutes–hours (upload PDFs, toggle settings, write instructions) |
| **Maintenance & versioning** | Git, code review, CI, reproducible builds | Power Platform solutions / environments; less amenable to diff-based review |
| **Skill required** | Python + RAG/LLM engineering | Low-code / business-user friendly |
| **Integration surface** | Any system (it's an HTTP API) | First-class into Teams, M365, Power Platform |

## Where each one wins

**Copilot Studio is the right call when** the corpus and behaviour are standard, the audience lives
in Microsoft 365, and time-to-value and IT-managed governance beat fine control. A capable
non-engineer can stand up a grounded, cited document assistant in an afternoon and publish it to
Teams. You inherit Microsoft's security, compliance, and identity story for free.

**The code-first build is the right call when** any of these are non-negotiable — which, in
legal/compliance, they often are:

- **You must prove behaviour.** A regulated assistant needs a versioned, automated eval suite that
  runs in CI and produces metrics like faithfulness and abstention recall on every change. That is
  native here and absent in the low-code tool. (This build measures **100% faithfulness** and
  **100% abstention recall** on the eval set, and *re-checks them on every push*.)
- **You need a guardrail that doesn't depend on the model's goodwill.** The deterministic refusal
  returns "I couldn't find …" *without calling the model* when retrieval comes up empty — it cannot
  be prompt-injected or hallucinated around. A prompt-only instruction can be.
- **Citations must be verifiable to the page/clause.** Structured `{document, page, section}` lets a
  reviewer jump straight to the source line; document-level references make verification slower.
- **Retrieval quality is the bottleneck.** Being able to swap chunking, turn on a reranker, and
  *measure the effect* is what turned the one hard question in our eval set from a silent failure
  into a diagnosed, fixable retrieval gap. A black-box retriever gives you no such lever.
- **Cost, latency, model choice, or data residency** must be controlled (e.g. self-hosting, a
  specific model, or keeping documents off a third-party cloud).

## The honest synthesis

These aren't really competitors so much as different points on a control-vs-convenience curve. The
pragmatic pattern many teams land on: **prototype in Copilot Studio to validate the use case and win
stakeholders in days, then graduate the high-stakes path to a code-first system** once you need
provable behaviour, page-level citations, retrieval tuning, or deployment control. This repo is what
"graduating it" looks like — and the eval harness is the artefact that makes the graduation
defensible rather than a matter of taste.

## Filling in the live numbers

After building the Copilot Studio agent and running [`eval-questions.md`](eval-questions.md):

| Metric | Code-first (measured) | Copilot Studio _(yours)_ |
|---|---|---|
| In-scope answered correctly | 10 / 11 | __ / 11 |
| Faithfulness (no hallucination) | 100% | __ |
| Abstention recall (out-of-scope) | 100% (5/5) | __ / 5 |
| Citation granularity | document + page (+ clause) | document / section |
| Time to build | ~1 session | __ |
