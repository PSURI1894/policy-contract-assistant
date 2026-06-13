# 📑 Policy / Contract Assistant

> An **agentic RAG** system over a corpus of policy, contract, and regulatory PDFs — an
> assistant that retrieves, **grades whether its own retrieval is any good**, retries when it
> isn't, answers with **page- and clause-level citations**, and **says "I don't know" rather
> than guess** when the documents don't support an answer. End-to-end measured by a versioned
> eval harness, served behind a FastAPI API, and re-built in **Microsoft Copilot Studio** for a
> code-first vs. low-code comparison.

<p>
  <a href="https://github.com/PSURI1894/policy-contract-assistant/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/PSURI1894/policy-contract-assistant/actions/workflows/ci.yml/badge.svg"></a>
  <img alt="Python" src="https://img.shields.io/badge/Python-3.12+-3776AB?logo=python&logoColor=white">
  <img alt="LangGraph" src="https://img.shields.io/badge/LangGraph-state%20machine-1C3C3C">
  <img alt="Claude" src="https://img.shields.io/badge/Claude-opus--4--8-D97757">
  <img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-service-009688?logo=fastapi&logoColor=white">
  <img alt="Chroma" src="https://img.shields.io/badge/Chroma-vector%20store-FF6B6B">
  <img alt="License" src="https://img.shields.io/badge/License-MIT-3DA639">
</p>

This project deliberately covers the **entire core loop of an applied-AI / LLM-engineering role**
in one repo — document ingestion → vector retrieval → an agent that orchestrates and self-corrects
→ a measurable eval suite → a production-style API — in a **legal / compliance** domain where two
things matter more than anything else: **every answer is cited**, and **the assistant refuses to
invent answers it can't ground**.

---

## Table of contents

- [Why this domain](#why-this-domain)
- [What makes it *agentic*](#what-makes-it-agentic)
- [The "I don't know" guardrail](#the-i-dont-know-guardrail)
- [Architecture](#architecture)
- [The corpus](#the-corpus)
- [Tech stack](#tech-stack)
- [Quickstart](#quickstart)
- [API reference](#api-reference)
- [Run with Docker](#run-with-docker)
- [Evaluation harness](#evaluation-harness)
- [Latest results](#latest-results)
- [Retrieval strategies & experiments](#retrieval-strategies--experiments)
- [Code-first vs. low-code: Copilot Studio comparison](#code-first-vs-low-code-copilot-studio-comparison)
- [Configuration](#configuration)
- [Testing](#testing)
- [Engineering notes](#engineering-notes)
- [Project layout](#project-layout)
- [Roadmap](#roadmap)

---

## Why this domain

In legal, tax, and compliance settings a wrong-but-confident answer is worse than no answer. A
contract assistant that hallucinates a liability cap, or misstates a breach-notification deadline,
is a liability. So this system is built around two guarantees that a generic RAG demo usually skips:

1. **Grounded, citable answers** — every claim points back to a specific document, page, and (where
   detectable) clause, so a human can verify it.
2. **Calibrated refusal** — when the retrieved text doesn't support an answer, the assistant
   declines instead of guessing, and this behaviour is *measured*, not just hoped for.

---

## What makes it *agentic*

A plain RAG pipeline retrieves once and hopes for the best. This agent **inspects the quality of
its own retrieval and decides what to do next**:

1. It retrieves candidate chunks.
2. It asks the model to grade which of those chunks are *actually* relevant to the question.
3. If none are, and it still has budget, it **rewrites the query** into sharper legal/contractual
   terminology and tries again.
4. Only then does it answer — grounded strictly in the chunks it kept, with inline citations — or
   it **abstains** when nothing supports an answer.

That self-grade → retry → ground/abstain loop is the difference between "a vector search with an
LLM stapled on" and an agent.

---

## The "I don't know" guardrail

Abstention is a first-class feature here, implemented on two levels:

- **Deterministic refusal.** If grading keeps *zero* relevant chunks and the rewrite budget is
  spent, the agent returns a standard refusal **without even calling the model** — fast, free, and
  impossible to hallucinate around.
- **Prompted refusal.** When chunks *are* retrieved but don't actually contain the answer, the
  generation prompt instructs the model to reply with the same standard sentence. The system
  prompt also forbids legal advice and loose paraphrasing of numbers, durations, and defined terms.

Every response carries an explicit `abstained` boolean, and the eval suite scores **abstention
recall** on a held-out set of out-of-scope questions — see [Latest results](#latest-results).

---

## Architecture

### The agent (a LangGraph `StateGraph`)

```mermaid
flowchart LR
    Q([question]) --> R[retrieve]
    R --> G{grade_documents}
    G -->|relevant excerpts| GEN[generate]
    G -->|"nothing relevant<br/>and rewrite budget left"| RW[rewrite_query]
    RW --> R
    GEN -->|grounded| A([answer + citations])
    GEN -->|unsupported| ABS([&quot;I couldn't find …&quot;])

    classDef llm fill:#D97757,stroke:#8a4631,color:#fff;
    classDef store fill:#1C3C3C,stroke:#0d1f1f,color:#fff;
    class G,RW,GEN llm;
    class R store;
```

| Node | What it does | Powered by |
|---|---|---|
| `retrieve` | Similarity search over the vector store (dense, or hybrid BM25+rerank — see [experiments](#retrieval-strategies--experiments)) | Chroma + local `fastembed` embeddings |
| `grade_documents` | Returns the indices of chunks genuinely relevant to the question (structured output) | Claude |
| `rewrite_query` *(conditional)* | Reformulates the query into precise legal/contractual terms, then loops back to `retrieve` | Claude |
| `generate` | Answers using **only** the kept excerpts, cites them `[1]`,`[2]`, **or abstains** when unsupported | Claude (deterministic refusal needs no call) |

### The ingestion pipeline

```mermaid
flowchart LR
    P[policy & contract PDFs<br/>committed corpus] --> L[load per page<br/>pypdf]
    L --> C[chunk<br/>1200 chars / 150 overlap]
    C --> S[tag clause/section<br/>best-effort regex]
    S --> E[embed<br/>fastembed · BGE-small]
    E --> V[(Chroma<br/>persisted on disk)]
```

A deliberate design choice: **ingestion and retrieval require no API key, and no network.** The
corpus PDFs are committed to the repo, so anyone can clone it, build the index, and run the
retrieval evals for free; only generation and the LLM-judge evals call Claude.

---

## The corpus

Four cleanly-licensed, digital-text PDFs — one regulation and three commercial agreements that even
cross-reference each other (the Cloud Service Agreement points at a DPA; the DPA implements GDPR
obligations), which exercises cross-document retrieval:

| Document | Type | Source | License |
|---|---|---|---|
| GDPR (Regulation (EU) 2016/679) | Regulation | EUR-Lex | Freely reproducible (EU law) |
| Common Paper Mutual NDA | Contract | Common Paper | CC BY 4.0 |
| Common Paper Cloud Service Agreement | Contract | Common Paper | CC BY 4.0 |
| Common Paper Data Processing Agreement | Contract | Common Paper | CC BY 4.0 |

Provenance, licensing, and the reproducible build command are in
[`data/raw/policies/SOURCES.md`](data/raw/policies/SOURCES.md). To drop in your own PDFs, just add
them to `data/raw/policies/` and re-run ingestion — titles, pages, and clause labels are derived
automatically.

---

## Tech stack

| Concern | Choice | Why |
|---|---|---|
| Orchestration | **LangGraph** | Explicit state machine; conditional edges express the retry/abstain loop cleanly |
| LLM | **Claude `claude-opus-4-8`** via `langchain-anthropic` | Strong grading, grounded generation, calibrated refusal |
| PDF parsing | **`pypdf`** | Pure-Python, per-page text + metadata, no native deps |
| Embeddings | **`fastembed` / BGE-small** | Local, ONNX, **no API key, no torch download, no GPU** |
| Vector store | **Chroma** | Zero-config local persistence |
| Hybrid retrieval | **`rank-bm25` + fastembed cross-encoder** | Lexical recall + reranking, still key-free |
| API | **FastAPI + Uvicorn** | Async, typed, auto OpenAPI docs, SSE streaming |
| Config | **pydantic-settings** | Typed config from env / `.env` |
| Packaging | **uv** | Fast, reproducible, lockfile-backed |

---

## Quickstart

**Prerequisites:** [`uv`](https://docs.astral.sh/uv/).

```bash
# 1. Install dependencies (creates a locked virtual env)
uv sync

# 2. Build the vector index from the committed PDFs — local, ~30s, NO API key, NO network
uv run python -m policy_assistant.ingest

# 3. (Optional) enable answering + generation evals
cp .env.example .env          # then set ANTHROPIC_API_KEY in .env

# 4. Run the API
uv run uvicorn policy_assistant.api:app --reload
```

Ask a question:

```bash
curl -s localhost:8000/ask -H "content-type: application/json" \
  -d '{"question": "How quickly must a personal data breach be notified under the GDPR?"}'
```

```json
{
  "answer": "Under the GDPR, the controller shall notify the breach to the competent supervisory authority \"without undue delay and, where feasible, not later than 72 hours after having become aware of it\" [1] ...",
  "sources": [
    { "document": "GDPR", "page": 17, "section": null }
  ],
  "abstained": false,
  "rewrites": 0
}
```

Ask something the documents don't cover, and it declines instead of inventing:

```bash
curl -s localhost:8000/ask -H "content-type: application/json" \
  -d '{"question": "What are the penalties under the California Consumer Privacy Act?"}'
```

```json
{
  "answer": "I couldn't find an answer to that in the provided documents.",
  "sources": [],
  "abstained": true,
  "rewrites": 1
}
```

> Interactive Swagger UI is at **http://localhost:8000/docs**.

---

## API reference

| Method | Path | Auth | Description |
|---|---|---|---|
| `GET` | `/healthz` | none | Liveness check; returns `{"status":"ok","indexed_chunks":N}` |
| `POST` | `/ask` | needs key | Runs the agent on `{"question": "..."}` → `{answer, sources, abstained, rewrites}` |
| `POST` | `/ask/stream` | needs key | Same input; streams the answer as Server-Sent Events |
| `GET` | `/docs` | none | Auto-generated OpenAPI / Swagger UI |

The graph is built once at startup (FastAPI `lifespan`) and reused across requests. `/healthz`
works **without** an API key; `/ask` returns a clean `503` if `ANTHROPIC_API_KEY` isn't configured.

**Citations** are structured (`{document, page, section}`) so a UI can deep-link into the source.
`section` is a best-effort clause/article label and may be `null` when none is detected; `document`
and `page` are always present.

**Streaming** — `/ask/stream` emits answer tokens as they're generated (filtered to the `generate`
node, so internal grading/rewrite tokens never leak), then a final frame with the citations and the
abstention flag. A deterministic abstention emits no model tokens, so the standard refusal is
surfaced as a single token before the closing frame:

```
data: {"token": "Under the GDPR, the controller shall notify ..."}
data: {"done": true, "sources": [{"document": "GDPR", "page": 17, "section": null}], "abstained": false}
```

---

## Run with Docker

The image **bakes the vector index in at build time** (ingestion runs during the build from the
committed PDFs — no API key, no network), so the container serves a populated `/healthz` the moment
it starts.

```bash
docker build -t policy-contract-assistant .

# /healthz works with no key; pass a key to enable /ask.
docker run --rm -p 8000:8000 \
  -e ANTHROPIC_API_KEY=sk-ant-... \
  policy-contract-assistant
```

```bash
curl localhost:8000/healthz
# {"status":"ok","indexed_chunks":459}
```

---

## Evaluation harness

Evaluation is treated as a first-class deliverable. The dataset
([`evals/dataset.jsonl`](evals/dataset.jsonl)) is **versioned** and has two kinds of items:

- **in-scope** — `question` / `reference_answer` / `must_retrieve`, where the answer *is* in the
  corpus.
- **out-of-scope** — `question` / `expected_abstention`, where the answer is *not* in the corpus, so
  the only correct behaviour is to decline.

[`evals/run_evals.py`](evals/run_evals.py) scores three layers:

**Retrieval — deterministic, no API key:**
- **hit@k** — did a retrieved chunk contain the expected fact?
- **MRR** — how highly ranked was the first relevant chunk?

**Generation — LLM-as-judge, needs `ANTHROPIC_API_KEY`:**
- **correctness** — answer graded `1–5` against the reference answer.
- **faithfulness** — is every claim grounded in the retrieved excerpts?
- **over-refusal** — how often the agent wrongly abstained on an *answerable* question.

**Guardrail — needs `ANTHROPIC_API_KEY`:**
- **abstention recall** — on out-of-scope questions, how often the agent correctly declined.

```bash
uv run python evals/run_evals.py --retrieval-only   # free, deterministic
uv run python evals/run_evals.py                     # full suite (uses Claude)
uv run python evals/run_evals.py --limit 3           # quick smoke run
```

Each run writes a timestamped JSON + a `latest.md` summary to `evals/results/`.

### Latest results

<!-- EVAL_RESULTS_START -->
16 questions (11 in-scope, 5 out-of-scope), `k=4`, dense retrieval, generation + judges on
`claude-opus-4-8`:

| Metric | Value |
|---|---|
| Retrieval hit@4 (in-scope) | **91%** (10/11) |
| Retrieval MRR (in-scope) | **0.795** |
| Correctness (LLM judge, 1–5) | **4.64** |
| Faithfulness rate | **100%** (11/11) |
| Over-refusal rate (in-scope) | 9% (1/11) |
| Query-rewrite rate | 9% (1/11) |
| **Abstention recall (out-of-scope)** | **100%** (5/5) |

**What the harness surfaced** — the value is in the one miss, not the averages:

- **The guardrail works, and it cost exactly what it should.** Every out-of-scope question
  (CCPA penalties, HIPAA, a non-existent employment contract, unrelated trivia, a fictional GDPR
  amendment) was correctly declined — **100% abstention recall** — and **faithfulness held at 100%**
  across every answer. Nothing was hallucinated.
- **The single in-scope miss is the most instructive result.** On `csa-personal-data-dpa`,
  retrieval failed to surface Cloud Service Agreement §3.1 (it pulled CSA §1.3 and three GDPR
  pages). The agent **rewrote its query and tried again**, still couldn't retrieve the right clause,
  and so **abstained rather than fabricate**. That counts as an over-refusal (correctness 1/5) — but
  it was the *safe* failure: faithful, not wrong. The metrics point the fix squarely at retrieval,
  not generation.
- **Citations are always document- and page-accurate; clause labels are best-effort.** Section
  detection is a heuristic over chunk text, so it occasionally tags a clause from an internal
  cross-reference (e.g. labelling a liability chunk by a "Clause 8.5" mention) rather than the
  enclosing §8. `document` and `page` are always correct.

These are left in rather than tuned away — a suite that always scores 100% isn't measuring anything.
<!-- EVAL_RESULTS_END -->

### Optional: LangSmith tracing

Set `LANGSMITH_TRACING=true` and `LANGSMITH_API_KEY` in `.env` to trace every graph run in
[LangSmith](https://smith.langchain.com) and inspect the full `retrieve → grade → rewrite →
generate` trajectory. The repo runs fully without it.

---

## Retrieval strategies & experiments

Retrieval mode is configurable (`RETRIEVAL_MODE`, `USE_RERANKER`). Rather than guess, each
configuration is run through the (free, deterministic) retrieval evals:

| Configuration | hit@4 | MRR |
|---|---|---|
| **Dense (default)** | 91% | 0.795 |
| **Hybrid (BM25 + dense) + cross-encoder rerank** | 91% | **0.909** |

What the experiments show:

- **Reranking sharpens ranking sharply** — MRR climbs from 0.795 to 0.909 as the cross-encoder lifts
  the right clause to rank 1 — but it doesn't recover the `csa-personal-data-dpa` miss, because that
  chunk isn't in the candidate pool at all. That confirms the gap is **recall/chunking**, not
  ranking: the fix is better chunking of cross-referencing clauses, not a better reranker.
- The **default stays dense** (fast, light, no extra model download — best clone-and-run
  experience). Switch on the high-accuracy mode anytime:

```bash
RETRIEVAL_MODE=hybrid USE_RERANKER=true uv run python evals/run_evals.py --retrieval-only
```

The reranker is a local fastembed ONNX cross-encoder (`Xenova/ms-marco-MiniLM-L-6-v2`) — **still no
API key.**

---

## Code-first vs. low-code: Copilot Studio comparison

The same assistant — same PDFs, same "answer with citations / say I don't know" behaviour — is
re-built in **Microsoft Copilot Studio** as a low-code counterpart, so the trade-offs are concrete
rather than theoretical. See [`copilot-studio/`](copilot-studio/):

- [`BUILD_GUIDE.md`](copilot-studio/BUILD_GUIDE.md) — step-by-step: create the agent, add the PDFs as
  knowledge, ground answers strictly on knowledge, configure the "I don't know" instruction, enable
  in-text citations.
- [`eval-questions.md`](copilot-studio/eval-questions.md) — the same questions, to run manually
  against Copilot Studio for an apples-to-apples check.
- [`COMPARISON.md`](copilot-studio/COMPARISON.md) — a structured comparison across retrieval control,
  citation fidelity, guardrail customization, automated evaluability, cost, latency, data residency,
  time-to-build, and maintainability — and **when to choose which**.

---

## Configuration

All settings load from environment variables or a `.env` file (see [`.env.example`](.env.example)).
Defaults shown.

| Variable | Default | Purpose |
|---|---|---|
| `ANTHROPIC_API_KEY` | — | Required for `/ask` and generation evals |
| `GENERATION_MODEL` | `claude-opus-4-8` | Model for grading, rewriting, answering |
| `JUDGE_MODEL` | `claude-opus-4-8` | Model for the LLM-as-judge evals |
| `EMBEDDING_MODEL` | `BAAI/bge-small-en-v1.5` | Local fastembed model |
| `RETRIEVAL_K` | `4` | Chunks retrieved per query |
| `MAX_QUERY_REWRITES` | `1` | Retry budget for the rewrite loop |
| `RETRIEVAL_MODE` | `dense` | `dense` or `hybrid` (BM25 + dense) |
| `USE_RERANKER` | `false` | Cross-encoder rerank in hybrid mode |
| `FETCH_K` | `12` | Candidates per source before fusion/rerank |

---

## Testing

```bash
uv run pytest
```

The suite validates the eval dataset's shape, the PDF title/section-detection logic, the
chunking/metadata propagation, the retriever fusion, the SSE streaming, and the graph's wiring —
including that the **deterministic abstention path needs no API key**. Everything runs **offline**,
so it works anywhere including CI.

---

## Engineering notes

A few decisions worth calling out — the kind of thing that separates a demo from something
maintainable:

- **Key-free, network-free by design.** The corpus PDFs are committed, embeddings are local
  (`fastembed`/ONNX), and the Claude clients are constructed *lazily* at first node invocation. So
  the app starts, serves `/healthz`, builds the index, and runs the retrieval evals with **no API
  key and no network at all** — only the paths that call the model require a key.
- **Abstention that can't be hallucinated around.** When retrieval yields nothing usable, the
  refusal is returned deterministically *without* a model call — the guardrail doesn't depend on the
  model choosing to behave.
- **Citations are structured, not string-spliced.** Page and best-effort clause metadata flow from
  ingestion through retrieval into typed `Citation` objects, so the API returns verifiable pointers.
- **A real dependency-resolution fix.** Chroma transitively pulled an ancient
  `opentelemetry-exporter-otlp-proto-grpc` that broke imports under modern protobuf; pinned via a
  `uv` override (see [`pyproject.toml`](pyproject.toml)) with a comment explaining why.
- **Honest evals.** The one retrieval miss and the over-refusal it causes are documented, not tuned
  away.

---

## Project layout

```
src/policy_assistant/
  config.py        # pydantic-settings configuration
  embeddings.py    # fastembed → LangChain Embeddings adapter
  vectorstore.py   # Chroma access
  ingest.py        # PDFs → pages → chunks (+ section tags) → Chroma
  retriever.py     # dense / hybrid (BM25 + RRF) / cross-encoder rerank
  graph.py         # the LangGraph agent (retrieve → grade → rewrite? → generate/abstain)
  api.py           # FastAPI service (cited answers + streaming)
data/raw/policies/ # the committed PDF corpus (+ SOURCES.md)
scripts/
  build_corpus.py  # one-off: (re)build the PDF corpus from public sources
evals/
  dataset.jsonl    # versioned eval set (in-scope + out-of-scope)
  run_evals.py     # retrieval + generation + guardrail metrics
copilot-studio/    # low-code rebuild: build guide + comparison
tests/             # offline unit tests
```

---

## Roadmap

Natural next steps, in rough priority order:

- [ ] **Fix the `csa-personal-data-dpa` recall miss** — clause-aware chunking so cross-referencing
  provisions (e.g. CSA §3.1 → DPA → GDPR) stay retrievable.
- [ ] **Multi-turn memory** via a LangGraph checkpointer + thread IDs.
- [ ] **Stronger clause detection** — parse a document's heading structure instead of regex over
  chunk text, to make `section` labels authoritative.
- [ ] **OCR ingestion** for scanned (image-only) PDFs.
- [ ] **Fill the live Copilot Studio numbers** into `COMPARISON.md` once a tenant is available.

---

## License

[MIT](LICENSE) © 2026 Parth Suri. Corpus documents retain their own licenses — see
[`data/raw/policies/SOURCES.md`](data/raw/policies/SOURCES.md).
