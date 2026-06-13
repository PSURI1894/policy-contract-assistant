"""Evaluation harness for the policy/contract assistant.

The dataset (evals/dataset.jsonl) has two kinds of items:

  * in-scope     : {question, reference_answer, must_retrieve} — the answer is in the corpus.
  * out-of-scope : {question, expected_abstention: true}       — the answer is NOT in the
                   corpus, so the only correct behaviour is to decline.

Three layers of metrics:

  Retrieval (deterministic, no API key) — over in-scope items:
    - hit@k : a retrieved chunk contains one of the item's must_retrieve phrases
    - MRR   : reciprocal rank of the first such chunk

  Generation (LLM-as-judge, needs ANTHROPIC_API_KEY) — over in-scope items:
    - correctness   : 1-5 score of the agent's answer vs the reference answer
    - faithfulness  : is the answer grounded in the retrieved excerpts?
    - over-refusal  : how often the agent wrongly abstained on an answerable question

  Guardrail (needs ANTHROPIC_API_KEY) — over out-of-scope items:
    - abstention recall : how often the agent correctly declined an unanswerable question

Run with:
  uv run python evals/run_evals.py                  # full suite
  uv run python evals/run_evals.py --retrieval-only # no API key needed
  uv run python evals/run_evals.py --limit 3        # quick smoke run

Results are written to evals/results/ (JSON + markdown summary).
"""

import argparse
import json
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path

from pydantic import BaseModel, Field

from policy_assistant.config import get_settings
from policy_assistant.graph import answer_question, build_graph
from policy_assistant.retriever import build_retriever
from policy_assistant.vectorstore import get_vectorstore

EVALS_DIR = Path(__file__).resolve().parent
DEFAULT_DATASET = EVALS_DIR / "dataset.jsonl"
RESULTS_DIR = EVALS_DIR / "results"


class CorrectnessGrade(BaseModel):
    """Comparison of a candidate answer against the reference answer."""

    reasoning: str = Field(description="Brief justification for the score.")
    score: int = Field(
        ge=1,
        le=5,
        description="5 = fully correct and complete vs the reference; 3 = partially correct or missing key points; 1 = wrong or contradicts the reference.",
    )


class FaithfulnessGrade(BaseModel):
    """Whether the answer is grounded in the provided excerpts."""

    reasoning: str = Field(description="Brief justification.")
    grounded: bool = Field(
        description="True only if every factual claim in the answer is supported by the excerpts (or the answer explicitly declines to answer)."
    )


CORRECTNESS_PROMPT = """You are grading a RAG assistant's answer about a set of policy, contract, \
and regulatory documents.

Question: {question}

Reference answer (ground truth):
{reference}

Candidate answer:
{answer}

Score the candidate's correctness against the reference. Extra correct detail is fine; missing or \
wrong core facts (numbers, durations, thresholds, defined terms) lower the score. An answer that \
declines to answer an answerable question should score low."""

FAITHFULNESS_PROMPT = """You are auditing a RAG answer for hallucinations.

Excerpts the system retrieved:
{context}

Answer it produced:
{answer}

Decide whether the answer is fully grounded in the excerpts. An answer that explicitly declines to \
answer is considered grounded."""


def load_dataset(path: Path) -> list[dict]:
    items = []
    with path.open(encoding="utf-8") as f:
        for line in f:
            if line.strip():
                items.append(json.loads(line))
    return items


def score_retrieval(documents, must_retrieve: list[str]) -> tuple[bool, float]:
    """Return (hit, reciprocal_rank) for the first chunk containing any target phrase."""
    phrases = [p.lower() for p in must_retrieve]
    for rank, doc in enumerate(documents, start=1):
        text = doc.page_content.lower()
        if any(p in text for p in phrases):
            return True, 1.0 / rank
    return False, 0.0


def _source_label(doc) -> str:
    meta = doc.metadata
    label = f"{meta.get('title', meta.get('source', '?'))} p.{meta.get('page', '?')}"
    if meta.get("section"):
        label += f" §{meta['section']}"
    return label


def run(dataset_path: Path, limit: int | None, retrieval_only: bool) -> dict:
    settings = get_settings()
    items = load_dataset(dataset_path)
    if limit:
        items = items[:limit]

    vectorstore = get_vectorstore(settings)
    retriever = build_retriever(settings, vectorstore)
    graph = None
    correctness_judge = None
    faithfulness_judge = None
    if not retrieval_only:
        if not settings.anthropic_api_key:
            sys.exit("ANTHROPIC_API_KEY is not set. Use --retrieval-only or configure the key in .env.")
        from langchain_anthropic import ChatAnthropic

        graph = build_graph(settings, retriever=retriever)
        judge = ChatAnthropic(model=settings.judge_model, api_key=settings.api_key_or_none, max_tokens=1024)
        correctness_judge = judge.with_structured_output(CorrectnessGrade)
        faithfulness_judge = judge.with_structured_output(FaithfulnessGrade)

    rows = []
    for item in items:
        is_oos = bool(item.get("expected_abstention"))
        row: dict = {"id": item["id"], "question": item["question"], "out_of_scope": is_oos}

        if not is_oos:
            documents = retriever.search(item["question"])
            hit, rr = score_retrieval(documents, item["must_retrieve"])
            row["retrieval"] = {
                "hit": hit,
                "reciprocal_rank": rr,
                "retrieved_sources": [_source_label(d) for d in documents],
            }

        if not retrieval_only:
            result = answer_question(graph, item["question"])
            row["generation"] = {
                "answer": result["answer"],
                "abstained": result["abstained"],
                "rewrites": result["rewrites"],
                "sources": [c.model_dump() for c in result["sources"]],
            }
            if is_oos:
                row["generation"]["correct_abstention"] = result["abstained"]
            else:
                context = "\n\n".join(d.page_content for d in result["documents"]) or "(none)"
                correctness: CorrectnessGrade = correctness_judge.invoke(
                    CORRECTNESS_PROMPT.format(
                        question=item["question"], reference=item["reference_answer"], answer=result["answer"]
                    )
                )
                faithfulness: FaithfulnessGrade = faithfulness_judge.invoke(
                    FAITHFULNESS_PROMPT.format(context=context, answer=result["answer"])
                )
                row["generation"]["correctness_score"] = correctness.score
                row["generation"]["correctness_reasoning"] = correctness.reasoning
                row["generation"]["grounded"] = faithfulness.grounded
                row["generation"]["faithfulness_reasoning"] = faithfulness.reasoning

        if is_oos:
            status = "ABSTAIN-OK" if (not retrieval_only and row["generation"]["abstained"]) else "oos"
        else:
            status = "hit " if row["retrieval"]["hit"] else "MISS"
        print(f"[{status}] {item['id']}", flush=True)
        rows.append(row)

    in_scope = [r for r in rows if not r["out_of_scope"]]
    oos = [r for r in rows if r["out_of_scope"]]

    summary = {
        "run_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "dataset": dataset_path.name,
        "n_items": len(rows),
        "n_in_scope": len(in_scope),
        "n_out_of_scope": len(oos),
        "k": settings.retrieval_k,
        "retrieval_mode": settings.retrieval_mode,
        "reranker": settings.rerank_model if (settings.retrieval_mode == "hybrid" and settings.use_reranker) else None,
        "generation_model": None if retrieval_only else settings.generation_model,
        "retrieval": {
            "hit_rate": round(sum(r["retrieval"]["hit"] for r in in_scope) / len(in_scope), 3) if in_scope else None,
            "mrr": round(statistics.mean(r["retrieval"]["reciprocal_rank"] for r in in_scope), 3) if in_scope else None,
        },
    }
    if not retrieval_only:
        gens = [r["generation"] for r in in_scope]
        summary["generation"] = {
            "mean_correctness": round(statistics.mean(g["correctness_score"] for g in gens), 2) if gens else None,
            "faithfulness_rate": round(sum(g["grounded"] for g in gens) / len(gens), 3) if gens else None,
            "rewrite_rate": round(sum(g["rewrites"] > 0 for g in gens) / len(gens), 3) if gens else None,
            "over_refusal_rate": round(sum(g["abstained"] for g in gens) / len(gens), 3) if gens else None,
        }
        if oos:
            summary["guardrail"] = {
                "abstention_recall": round(
                    sum(r["generation"]["correct_abstention"] for r in oos) / len(oos), 3
                ),
                "n_out_of_scope": len(oos),
            }
    return {"summary": summary, "rows": rows}


def write_results(results: dict) -> Path:
    RESULTS_DIR.mkdir(exist_ok=True)
    stamp = results["summary"]["run_at"].replace(":", "-").replace("+00-00", "Z")
    json_path = RESULTS_DIR / f"run_{stamp}.json"
    json_path.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")

    s = results["summary"]
    lines = [
        "# Eval results",
        "",
        f"- Run: {s['run_at']}  |  items: {s['n_items']} ({s['n_in_scope']} in-scope, {s['n_out_of_scope']} out-of-scope)  |  k: {s['k']}",
        f"- Generation model: {s['generation_model'] or 'skipped (retrieval-only)'}",
        "",
        "| Metric | Value |",
        "|---|---|",
        f"| Retrieval hit@{s['k']} (in-scope) | {s['retrieval']['hit_rate']:.0%} |",
        f"| Retrieval MRR (in-scope) | {s['retrieval']['mrr']:.3f} |",
    ]
    if "generation" in s:
        g = s["generation"]
        lines += [
            f"| Correctness (LLM judge, 1-5) | {g['mean_correctness']} |",
            f"| Faithfulness rate | {g['faithfulness_rate']:.0%} |",
            f"| Over-refusal rate (in-scope) | {g['over_refusal_rate']:.0%} |",
            f"| Query-rewrite rate | {g['rewrite_rate']:.0%} |",
        ]
    if "guardrail" in s:
        lines.append(f"| **Abstention recall (out-of-scope)** | **{s['guardrail']['abstention_recall']:.0%}** |")
    (RESULTS_DIR / "latest.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return json_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the assistant's eval suite.")
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--limit", type=int, default=None, help="Only evaluate the first N items.")
    parser.add_argument(
        "--retrieval-only", action="store_true", help="Skip generation + LLM judges (no API key needed)."
    )
    args = parser.parse_args()

    results = run(args.dataset, args.limit, args.retrieval_only)
    json_path = write_results(results)

    print()
    print((RESULTS_DIR / "latest.md").read_text(encoding="utf-8"))
    print(f"Full results: {json_path}")


if __name__ == "__main__":
    main()
