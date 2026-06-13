"""Agentic RAG as a LangGraph state machine.

    START -> retrieve -> grade_documents -+-> generate -> END
                ^                         |
                +------ rewrite_query <---+  (only when nothing relevant
                                              was retrieved and the rewrite
                                              budget is not exhausted)

The grading step is what makes this agentic rather than a fixed pipeline: the model
inspects its own retrieval results and decides whether to answer or to reformulate the
query and try again. Two guarantees are layered on top for a legal/compliance setting:

  * every answer is grounded in retrieved excerpts and carries page/clause citations, and
  * the assistant abstains ("I couldn't find …") when the documents don't support an
    answer — deterministically when nothing relevant was retrieved, and on the model's
    own judgement when the retrieved text is insufficient.
"""

from typing import Literal, TypedDict

from langchain_anthropic import ChatAnthropic
from langchain_core.documents import Document
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field

from policy_assistant.config import Settings, get_settings

# The single, standard refusal. Kept verbatim so the API, the streaming path, and the
# eval harness can all recognise an abstention.
ABSTENTION_MESSAGE = "I couldn't find an answer to that in the provided documents."


class Citation(BaseModel):
    """A pointer back into the source corpus for one cited excerpt."""

    document: str
    page: int
    section: str | None = None


class RAGState(TypedDict):
    question: str  # the user's original question, never mutated
    query: str  # current retrieval query, may be rewritten
    documents: list[Document]
    answer: str
    sources: list[Citation]
    rewrites: int
    abstained: bool


class RelevanceGrade(BaseModel):
    """Which of the numbered documents are relevant to the question."""

    relevant_indices: list[int] = Field(
        description="0-based indices of the excerpts that contain information useful for answering the question. Empty list if none are relevant."
    )


GENERATE_SYSTEM_PROMPT = """You are a meticulous assistant answering questions about a set of \
policy, contract, and regulatory documents, using only the excerpts provided.

Rules:
- Ground every statement in the excerpts. Cite them inline as [1], [2], ... matching the excerpt \
numbers. Any sentence stating a fact from the documents must carry a citation.
- Quote contractual and regulatory language precisely. Do not loosely paraphrase numbers, \
durations, thresholds, monetary caps, or defined terms.
- You are NOT a lawyer. Do not give legal advice or opinions, and do not draw legal conclusions \
about how the law applies to a situation — report only what the documents say.
- If the excerpts do not contain enough information to answer, do not guess or use outside \
knowledge. Respond with exactly this sentence and nothing else: "{abstention}\""""

GRADE_PROMPT = """Question: {question}

Below are {n} excerpts retrieved from policy/contract documents, numbered from 0.

{documents}

Identify which excerpts contain information that helps answer the question."""

REWRITE_PROMPT = """A search over a set of policy and contract documents for the query below \
returned no relevant results.

Original question: {question}
Failed query: {query}

Write one improved search query. Prefer precise legal/contractual terminology — defined terms, \
clause topics, article or section numbers — over conversational phrasing. Reply with the query only."""


def _is_abstention(answer: str) -> bool:
    """Did the model decline to answer? (prompted-abstention detection)."""
    head = answer.strip().lower()
    return head.startswith("i couldn't find") or head.startswith("i could not find")


def _citation(doc: Document) -> Citation:
    meta = doc.metadata
    page = meta.get("page", 0)
    return Citation(
        document=meta.get("title", meta.get("source", "unknown")),
        page=int(page) if isinstance(page, int) or str(page).isdigit() else 0,
        section=meta.get("section"),
    )


def build_graph(settings: Settings | None = None, vectorstore=None, retriever=None):
    """Compile the RAG graph.

    Pass either a `retriever` (anything with `.search(query) -> list[Document]`)
    or a `vectorstore`; if neither is given, one is built from settings.
    """
    settings = settings or get_settings()
    if retriever is None:
        from policy_assistant.retriever import build_retriever

        retriever = build_retriever(settings, vectorstore)

    # Clients are built lazily so the graph (and the FastAPI app) can compile and
    # serve /healthz without an API key — only nodes that actually call Claude
    # require ANTHROPIC_API_KEY, and they fail at invocation time, not build time.
    clients: dict[str, object] = {}

    def get_llm() -> ChatAnthropic:
        if "llm" not in clients:
            clients["llm"] = ChatAnthropic(
                model=settings.generation_model,
                api_key=settings.api_key_or_none,
                max_tokens=settings.max_answer_tokens,
            )
        return clients["llm"]

    def get_grader():
        if "grader" not in clients:
            clients["grader"] = ChatAnthropic(
                model=settings.generation_model,
                api_key=settings.api_key_or_none,
                max_tokens=512,
            ).with_structured_output(RelevanceGrade)
        return clients["grader"]

    def retrieve(state: RAGState) -> dict:
        return {"documents": retriever.search(state["query"])}

    def grade_documents(state: RAGState) -> dict:
        if not state["documents"]:
            return {"documents": []}
        numbered = "\n\n".join(
            f"[{i}] {doc.page_content[:1500]}" for i, doc in enumerate(state["documents"])
        )
        grade: RelevanceGrade = get_grader().invoke(
            GRADE_PROMPT.format(question=state["question"], n=len(state["documents"]), documents=numbered)
        )
        keep = [state["documents"][i] for i in grade.relevant_indices if 0 <= i < len(state["documents"])]
        return {"documents": keep}

    def rewrite_query(state: RAGState) -> dict:
        response = get_llm().invoke(REWRITE_PROMPT.format(question=state["question"], query=state["query"]))
        return {"query": response.text.strip(), "rewrites": state["rewrites"] + 1}

    def generate(state: RAGState) -> dict:
        # Deterministic abstention: nothing relevant survived grading (and the rewrite
        # budget is spent), so refuse without spending a generation call.
        if not state["documents"]:
            return {"answer": ABSTENTION_MESSAGE, "sources": [], "abstained": True}

        context = "\n\n".join(
            f"[{i + 1}] ({doc.metadata.get('title', 'unknown')}, p.{doc.metadata.get('page', '?')}"
            + (f", §{doc.metadata['section']}" if doc.metadata.get("section") else "")
            + f")\n{doc.page_content}"
            for i, doc in enumerate(state["documents"])
        )
        response = get_llm().invoke(
            [
                ("system", GENERATE_SYSTEM_PROMPT.format(abstention=ABSTENTION_MESSAGE)),
                ("user", f"Excerpts:\n\n{context}\n\nQuestion: {state['question']}"),
            ]
        )
        answer = response.text
        abstained = _is_abstention(answer)
        # If the model declined despite having excerpts, it didn't use them — no citations.
        sources = [] if abstained else [_citation(doc) for doc in state["documents"]]
        return {"answer": answer, "sources": sources, "abstained": abstained}

    def route_after_grading(state: RAGState) -> Literal["generate", "rewrite_query"]:
        if state["documents"] or state["rewrites"] >= settings.max_query_rewrites:
            return "generate"
        return "rewrite_query"

    graph = StateGraph(RAGState)
    graph.add_node("retrieve", retrieve)
    graph.add_node("grade_documents", grade_documents)
    graph.add_node("rewrite_query", rewrite_query)
    graph.add_node("generate", generate)

    graph.add_edge(START, "retrieve")
    graph.add_edge("retrieve", "grade_documents")
    graph.add_conditional_edges("grade_documents", route_after_grading)
    graph.add_edge("rewrite_query", "retrieve")
    graph.add_edge("generate", END)

    return graph.compile()


def initial_state(question: str) -> RAGState:
    return {
        "question": question,
        "query": question,
        "documents": [],
        "answer": "",
        "sources": [],
        "rewrites": 0,
        "abstained": False,
    }


def answer_question(graph, question: str) -> dict:
    """Convenience wrapper: run the graph and return a serializable result."""
    state = graph.invoke(initial_state(question))
    return {
        "answer": state["answer"],
        "sources": state["sources"],
        "rewrites": state["rewrites"],
        "abstained": state["abstained"],
        "documents": state["documents"],
    }
