from __future__ import annotations

import re
from time import perf_counter
from typing import Callable, TypedDict

from langgraph.graph import END, START, StateGraph

from app.security.context import AuthContext


PROMPT_VERSION = "conversation-rag-v1"
_FOLLOW_UP = re.compile(
    r"^(and|also|but|so|then|what about|how about|why|when|where|which one|does it|do they|can it)\b|\b(it|its|that|those|they|them|this|these|former|latter)\b",
    re.IGNORECASE,
)


class ConversationState(TypedDict, total=False):
    context: AuthContext
    conversation_id: str
    user_message_id: str
    assistant_message_id: str
    question: str
    k: int
    history: list[dict]
    needs_rewrite: bool
    rewrite_performed: bool
    retrieval_query: str
    retrieved_documents: list[dict]
    selected_documents: list[dict]
    result: dict
    status: str
    stage_metrics: dict
    started_at: float


class ConversationWorkflow:
    """Bounded single-agent RAG graph; PostgreSQL persistence is supplied by the service."""

    def __init__(self, rag_service, persist_callback: Callable[[ConversationState], None]):
        self.rag_service = rag_service
        self.persist_callback = persist_callback
        graph = StateGraph(ConversationState)
        graph.add_node("validate_request", self._validate_request)
        graph.add_node("select_history", self._select_history)
        graph.add_node("decide_rewrite", self._decide_rewrite)
        graph.add_node("rewrite_query", self._rewrite_query)
        graph.add_node("retrieve", self._retrieve)
        graph.add_node("select_context", self._select_context)
        graph.add_node("generate", self._generate)
        graph.add_node("validate_citations", self._validate_citations)
        graph.add_node("persist", self._persist)
        graph.add_edge(START, "validate_request")
        graph.add_edge("validate_request", "select_history")
        graph.add_edge("select_history", "decide_rewrite")
        graph.add_conditional_edges(
            "decide_rewrite",
            lambda state: "rewrite" if state["needs_rewrite"] else "retrieve",
            {"rewrite": "rewrite_query", "retrieve": "retrieve"},
        )
        graph.add_edge("rewrite_query", "retrieve")
        graph.add_edge("retrieve", "select_context")
        graph.add_edge("select_context", "generate")
        graph.add_edge("generate", "validate_citations")
        graph.add_edge("validate_citations", "persist")
        graph.add_edge("persist", END)
        self.graph = graph.compile()

    @staticmethod
    def _timed(state: ConversationState, name: str, operation: Callable[[], dict]) -> dict:
        started = perf_counter()
        try:
            update = operation()
        except Exception:
            raise
        metrics = dict(update.get("stage_metrics", state.get("stage_metrics", {})))
        metrics[name] = {"duration_ms": round((perf_counter() - started) * 1000, 3), "status": "completed"}
        update["stage_metrics"] = metrics
        return update

    def _validate_request(self, state: ConversationState) -> dict:
        def run() -> dict:
            question = state["question"].strip()
            if not question:
                raise ValueError("Question cannot be empty")
            if len(question) > 4000:
                raise ValueError("Question exceeds 4000 characters")
            if not 1 <= state["k"] <= 10:
                raise ValueError("Invalid source limit")
            return {"question": question, "retrieval_query": question, "rewrite_performed": False}
        return self._timed(state, "validate_request", run)

    def _select_history(self, state: ConversationState) -> dict:
        return self._timed(state, "select_history", lambda: {"history": state.get("history", [])[-8:]})

    def _decide_rewrite(self, state: ConversationState) -> dict:
        def run() -> dict:
            words = state["question"].split()
            needs = bool(state.get("history")) and (
                bool(_FOLLOW_UP.search(state["question"]))
                or (len(words) <= 6 and words[0].lower() in {"what", "which", "when", "where", "how", "why"})
            )
            return {"needs_rewrite": needs}
        return self._timed(state, "decide_rewrite", run)

    def _rewrite_query(self, state: ConversationState) -> dict:
        def run() -> dict:
            prior_user = [item["content"] for item in state["history"] if item["role"] == "user"][-2:]
            context = " | ".join(prior_user)
            query = f"Conversation context: {context}\nCurrent follow-up: {state['question']}"
            return {"retrieval_query": query[:2000], "rewrite_performed": True}
        return self._timed(state, "rewrite_query", run)

    def _retrieve(self, state: ConversationState) -> dict:
        def run() -> dict:
            documents, diagnostics = self.rag_service.retrieve(
                state["retrieval_query"], context=state["context"], k=state["k"]
            )
            metrics = dict(state.get("stage_metrics", {}))
            for name, seconds in diagnostics.get("latency_seconds", {}).items():
                metrics[f"retrieval_{name}"] = {"duration_ms": round(float(seconds) * 1000, 3), "status": "completed"}
            return {"retrieved_documents": documents, "stage_metrics": metrics}
        return self._timed(state, "retrieve", run)

    def _select_context(self, state: ConversationState) -> dict:
        def run() -> dict:
            selected, excluded, characters = self.rag_service.select_context_with_diagnostics(state["retrieved_documents"])
            return {
                "selected_documents": selected,
                "context_diagnostics": {"excluded_source_ids": excluded, "characters": characters},
            }
        return self._timed(state, "select_context", run)

    def _generate(self, state: ConversationState) -> dict:
        return self._timed(
            state,
            "generate",
            lambda: {"result": self.rag_service.generate(
                state["retrieval_query"] if state.get("rewrite_performed") else state["question"],
                state["selected_documents"],
            )},
        )

    def _validate_citations(self, state: ConversationState) -> dict:
        def run() -> dict:
            result = state["result"]
            sources = {item["id"]: item for item in result.get("retrieved_sources", [])}
            valid = all(
                citation["source_id"] in sources
                and " ".join(citation["quote"].split()) in " ".join(sources[citation["source_id"]]["content"].split())
                for citation in result.get("citations", [])
            )
            status = result.get("_metadata", {}).get("generation_status", "failed")
            if result.get("citations") and not valid:
                result = {**result, "answer": "Unable to verify the source references.", "citations": []}
                status = "citation_failed"
            return {"result": result, "status": status}
        return self._timed(state, "validate_citations", run)

    def _persist(self, state: ConversationState) -> dict:
        def run() -> dict:
            self.persist_callback(state)
            return {}
        return self._timed(state, "persist", run)

    def invoke(self, state: ConversationState) -> ConversationState:
        return self.graph.invoke(state)
