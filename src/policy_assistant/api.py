"""FastAPI service wrapping the policy/contract RAG agent.

Run with:  uv run uvicorn policy_assistant.api:app --reload
"""

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from policy_assistant.config import get_settings
from policy_assistant.graph import Citation, build_graph, initial_state
from policy_assistant.vectorstore import get_vectorstore


class AskRequest(BaseModel):
    question: str = Field(
        min_length=3,
        max_length=2000,
        examples=["What is the limitation-of-liability cap in the Cloud Service Agreement?"],
    )


class AskResponse(BaseModel):
    answer: str
    sources: list[Citation]
    abstained: bool
    rewrites: int


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    app.state.vectorstore = get_vectorstore(settings)
    app.state.graph = build_graph(settings, vectorstore=app.state.vectorstore)
    yield


app = FastAPI(
    title="Policy / Contract Assistant",
    description="Agentic RAG over policy & contract PDFs — cited answers with an 'I don't know' guardrail.",
    version="1.0.0",
    lifespan=lifespan,
)


@app.get("/healthz")
async def healthz() -> dict:
    count = app.state.vectorstore._collection.count()
    return {"status": "ok", "indexed_chunks": count}


@app.post("/ask", response_model=AskResponse)
async def ask(request: AskRequest) -> AskResponse:
    if not get_settings().anthropic_api_key:
        raise HTTPException(status_code=503, detail="ANTHROPIC_API_KEY is not configured on the server.")
    state = await app.state.graph.ainvoke(initial_state(request.question))
    return AskResponse(
        answer=state["answer"],
        sources=state["sources"],
        abstained=state["abstained"],
        rewrites=state["rewrites"],
    )


def _sse(data: dict) -> str:
    """Format a Server-Sent Events data frame."""
    return f"data: {json.dumps(data)}\n\n"


async def event_stream(graph, question: str) -> AsyncIterator[str]:
    """Stream the final answer token-by-token, then a closing frame with citations.

    Uses LangGraph's multi-mode streaming: `messages` carries per-token LLM output
    (filtered to the `generate` node so grading/rewrite tokens aren't leaked), and
    `updates` carries node state deltas, from which we pick up the final citations,
    the abstention flag, and the answer text.

    A deterministic abstention never calls the LLM, so it emits no tokens — in that
    case we surface the standard refusal as a single token before the closing frame.
    """
    sources: list[dict] = []
    abstained = False
    answer = ""
    streamed_any = False
    async for mode, payload in graph.astream(initial_state(question), stream_mode=["updates", "messages"]):
        if mode == "messages":
            chunk, metadata = payload
            if metadata.get("langgraph_node") == "generate":
                text = getattr(chunk, "text", "") or ""
                if text:
                    streamed_any = True
                    yield _sse({"token": text})
        elif mode == "updates":
            update = payload.get("generate") or {}
            if "sources" in update:
                sources = [c.model_dump() for c in update["sources"]]
            if "abstained" in update:
                abstained = update["abstained"]
            if "answer" in update:
                answer = update["answer"]
    if not streamed_any and answer:
        yield _sse({"token": answer})
    yield _sse({"done": True, "sources": sources, "abstained": abstained})


@app.post("/ask/stream")
async def ask_stream(request: AskRequest) -> StreamingResponse:
    if not get_settings().anthropic_api_key:
        raise HTTPException(status_code=503, detail="ANTHROPIC_API_KEY is not configured on the server.")
    return StreamingResponse(
        event_stream(app.state.graph, request.question),
        media_type="text/event-stream",
    )
