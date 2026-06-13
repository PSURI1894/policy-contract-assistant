"""Graph wiring tests: structure, routing, and the abstention guardrail. No API calls."""

from langchain_core.documents import Document

from policy_assistant.config import Settings
from policy_assistant.graph import ABSTENTION_MESSAGE, build_graph, initial_state


class StubVectorStore:
    def similarity_search(self, query: str, k: int = 4):
        return [Document(page_content=f"stub result for {query}", metadata={"title": "Stub", "page": 1})]


class EmptyRetriever:
    def search(self, query: str, k: int | None = None):
        return []


def make_settings(**overrides) -> Settings:
    return Settings(anthropic_api_key="test-key-not-real", _env_file=None, **overrides)


def test_graph_compiles_with_expected_nodes():
    graph = build_graph(make_settings(), vectorstore=StubVectorStore())
    nodes = set(graph.get_graph().nodes)
    assert {"retrieve", "grade_documents", "rewrite_query", "generate"} <= nodes


def test_initial_state_shape():
    state = initial_state("What is the liability cap?")
    assert state["question"] == state["query"] == "What is the liability cap?"
    assert state["documents"] == [] and state["rewrites"] == 0
    assert state["abstained"] is False


def test_deterministic_abstention_needs_no_api_key():
    # With no retrieval results and the rewrite budget at 0, the graph routes straight
    # to `generate`, which short-circuits to the standard refusal without calling Claude.
    graph = build_graph(make_settings(max_query_rewrites=0), retriever=EmptyRetriever())
    state = graph.invoke(initial_state("Something not in the corpus?"))
    assert state["abstained"] is True
    assert state["sources"] == []
    assert state["answer"] == ABSTENTION_MESSAGE
