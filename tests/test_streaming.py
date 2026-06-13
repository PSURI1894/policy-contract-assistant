"""SSE streaming logic — exercised with fake graphs, no API calls."""

import asyncio
import json

from policy_assistant.api import _sse, event_stream
from policy_assistant.graph import ABSTENTION_MESSAGE, Citation


class _Chunk:
    def __init__(self, text: str) -> None:
        self.text = text


class _AnswerGraph:
    """Mimics LangGraph's multi-mode astream output for a normal, cited answer."""

    async def astream(self, state, stream_mode=None):
        yield ("messages", (_Chunk("The cap "), {"langgraph_node": "generate"}))
        yield ("messages", (_Chunk("is 12 months of fees [1]."), {"langgraph_node": "generate"}))
        # Tokens from other nodes must NOT be streamed to the client.
        yield ("messages", (_Chunk("internal grading"), {"langgraph_node": "grade_documents"}))
        yield (
            "updates",
            {
                "generate": {
                    "answer": "The cap is 12 months of fees [1].",
                    "sources": [Citation(document="Cloud Service Agreement", page=4, section="8.4")],
                    "abstained": False,
                }
            },
        )


class _AbstainGraph:
    """Deterministic abstention emits no LLM tokens — only a generate-node update."""

    async def astream(self, state, stream_mode=None):
        yield ("updates", {"generate": {"answer": ABSTENTION_MESSAGE, "sources": [], "abstained": True}})


def _collect(graph, question: str) -> list[dict]:
    async def run() -> list[str]:
        return [frame async for frame in event_stream(graph, question)]

    frames = asyncio.run(run())
    return [json.loads(f.removeprefix("data: ").strip()) for f in frames]


def test_sse_framing():
    assert _sse({"token": "hi"}) == 'data: {"token": "hi"}\n\n'


def test_stream_emits_answer_tokens_then_done_with_citations():
    payloads = _collect(_AnswerGraph(), "what is the liability cap?")
    tokens = [p["token"] for p in payloads if "token" in p]
    assert "".join(tokens) == "The cap is 12 months of fees [1]."  # only generate-node tokens

    final = payloads[-1]
    assert final["done"] is True
    assert final["abstained"] is False
    assert final["sources"] == [{"document": "Cloud Service Agreement", "page": 4, "section": "8.4"}]


def test_grading_tokens_are_not_leaked():
    payloads = _collect(_AnswerGraph(), "q")
    assert not any(p.get("token") == "internal grading" for p in payloads)


def test_stream_surfaces_deterministic_abstention_with_no_tokens():
    payloads = _collect(_AbstainGraph(), "something out of scope?")
    tokens = [p["token"] for p in payloads if "token" in p]
    # The refusal is surfaced as a single token even though no LLM tokens streamed.
    assert "".join(tokens) == ABSTENTION_MESSAGE
    final = payloads[-1]
    assert final["done"] is True and final["abstained"] is True and final["sources"] == []
