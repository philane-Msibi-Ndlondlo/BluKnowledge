from decimal import Decimal

from app.conversations.observability import estimate_cost_usd
from app.conversations.workflow import ConversationWorkflow
from app.security.context import AppRole, AuthContext


class OfflineRAG:
    def __init__(self):
        self.queries = []

    def retrieve(self, question, context, k):
        self.queries.append(question)
        return [], {"latency_seconds": {"semantic": 0.001, "keyword": 0.001}}

    def select_context_with_diagnostics(self, documents):
        return documents, [], 2

    def generate(self, question, documents):
        return {
            "answer": "No relevant information found.", "citations": [], "retrieved_sources": [],
            "_metadata": {"generation_status": "insufficient", "model": "offline"},
        }


def state(question, history):
    return {
        "context": AuthContext(user_id="member", organization_id="org_a", role=AppRole.MEMBER),
        "conversation_id": "conversation", "user_message_id": "user", "assistant_message_id": "assistant",
        "question": question, "k": 5, "history": history, "stage_metrics": {}, "started_at": 0.0,
    }


def test_standalone_question_skips_rewrite_and_follow_up_uses_bounded_context():
    rag = OfflineRAG()
    persisted = []
    workflow = ConversationWorkflow(rag, lambda current: persisted.append(current["status"]))
    standalone = workflow.invoke(state("What are the termination terms in the supplier agreement?", []))
    assert standalone["rewrite_performed"] is False
    assert rag.queries[-1] == "What are the termination terms in the supplier agreement?"

    follow_up = workflow.invoke(state("What about the notice period?", [
        {"role": "user", "content": "What are the termination terms?"},
        {"role": "assistant", "content": "The agreement requires notice."},
    ]))
    assert follow_up["rewrite_performed"] is True
    assert "What are the termination terms?" in follow_up["retrieval_query"]
    assert "The agreement requires notice." not in follow_up["retrieval_query"]
    assert persisted == ["insufficient", "insufficient"]


def test_decimal_cost_is_null_for_unknown_and_exact_for_configured_model(monkeypatch):
    monkeypatch.delenv("MODEL_PRICING_USD_PER_MILLION_JSON", raising=False)
    assert estimate_cost_usd("unknown", 100, 100) is None
    monkeypatch.setenv("MODEL_PRICING_USD_PER_MILLION_JSON", '{"offline":{"input":"1.25","output":"5.00"}}')
    assert estimate_cost_usd("offline", 1_000_000, 500_000) == Decimal("3.75")
