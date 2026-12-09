from types import SimpleNamespace

import pytest

from app.rag.rag_service import RAGService
from app.rag.schemas import Citation, Claim, RAGOutput
from app.security.context import AppRole, AuthContext


SOURCES = [
    {
        "id": "agreement:2",
        "document_id": "agreement",
        "title": "Client Service Agreement",
        "category": "contract",
        "chunk_index": 2,
        "content": "The total fixed project fee is ZAR 38,000.00.\n\n## 4. Payment schedule",
        "score": 0.9,
        "retrieval_score": 0.03,
        "rerank_score": 0.9,
    },
    {
        "id": "agreement:3",
        "document_id": "agreement",
        "title": "Client Service Agreement",
        "category": "contract",
        "chunk_index": 3,
        "content": (
            "| Milestone             | Payment trigger                   | Amount (ZAR) |\n"
            "| 1. Deposit            | Before development begins         | 10,000.00    |\n"
            "| 2. Core development   | After delivery of tenant modules  | 9,000.00     |\n"
            "| 3. Acceptance testing | Test environment ready for review | 9,000.00     |"
        ),
        "score": 0.8,
        "retrieval_score": 0.02,
        "rerank_score": 0.8,
    },
    {
        "id": "agreement:4",
        "document_id": "agreement",
        "title": "Client Service Agreement",
        "category": "contract",
        "chunk_index": 4,
        "content": (
            "| 4. Final delivery | After written acceptance and before production handover | 10,000.00 |\n"
            "| Total             | Fixed project fee                                       | 38,000.00 |"
        ),
        "score": 0.7,
        "retrieval_score": 0.01,
        "rerank_score": 0.7,
    },
]


def financial_output() -> RAGOutput:
    return RAGOutput(claims=[
        Claim(
            text="The total agreement value is ZAR 38,000.",
            citations=[Citation(source_id="agreement:2", quote="The total fixed project fee is ZAR 38,000.00.")],
        ),
        Claim(
            text="The initial deposit is ZAR 10,000.",
            citations=[Citation(source_id="agreement:3", quote="1. Deposit Before development begins 10,000.00")],
        ),
        Claim(
            text="The second milestone is core development at ZAR 9,000.",
            citations=[Citation(source_id="agreement:3", quote="2. Core development After delivery of tenant modules 9,000.00")],
        ),
        Claim(
            text="The third milestone is acceptance testing at ZAR 9,000.",
            citations=[Citation(source_id="agreement:3", quote="3. Acceptance testing Test environment ready for review 9,000.00")],
        ),
        Claim(
            text="The final milestone is final delivery at ZAR 10,000.",
            citations=[Citation(source_id="agreement:4", quote="4. Final delivery After written acceptance and before production handover 10,000.00")],
        ),
    ])


class SearchEngine:
    def search_with_diagnostics(self, **_kwargs):
        return SOURCES, {
            "semantic_candidates": [{"id": source["id"], "rank": index} for index, source in enumerate(SOURCES, 1)],
            "keyword_candidates": [{"id": source["id"], "rank": index} for index, source in enumerate(SOURCES, 1)],
            "fused_candidates": [{"id": source["id"], "rank": index, "score": source["score"]} for index, source in enumerate(SOURCES, 1)],
            "reranked_candidates": [{"id": source["id"], "rank": index} for index, source in enumerate(SOURCES, 1)],
        }


class Responses:
    def __init__(self, output, status="completed", response_output=None, error=None):
        self.output = output
        self.status = status
        self.input = None
        self.response_output = response_output
        self.error = error

    def parse(self, **kwargs):
        self.input = kwargs["input"]
        if self.error:
            raise self.error
        return SimpleNamespace(status=self.status, output_parsed=self.output, usage=None, output=self.response_output)


class Client:
    def __init__(self, output, status="completed", response_output=None, error=None):
        self.responses = Responses(output, status=status, response_output=response_output, error=error)


def service(output, status="completed", response_output=None, error=None) -> RAGService:
    return RAGService(
        SearchEngine(),
        client=Client(output, status=status, response_output=response_output, error=error),
        model="offline-test",
    )


def auth_context() -> AuthContext:
    return AuthContext(user_id="admin", organization_id="org_a", role=AppRole.ADMINISTRATOR)


def test_original_agreement_workflow_accepts_normalised_markdown_table_quotes(caplog):
    caplog.set_level("INFO")
    rag = service(financial_output())
    result = rag.ask(
        "What is the total agreement value, and what are the four payment milestones?",
        context=auth_context(),
        k=5,
    )
    assert all(amount in result["answer"] for amount in ("38,000", "10,000", "9,000"))
    assert len(result["citations"]) == 5
    assert {citation["source_id"] for citation in result["citations"]} == {
        "agreement:2", "agreement:3", "agreement:4"
    }
    assert "accepted_citation_count" in caplog.text
    assert "Before development begins" not in caplog.text


@pytest.mark.parametrize(
    "claim,reason",
    [
        (Claim(text="The deposit is ZAR 10,000.", citations=[]), "missing_citations"),
        (Claim(text="The deposit is ZAR 10,000.", citations=[Citation(source_id="missing", quote="Deposit 10,000.00")]), "unknown_source_id"),
        (Claim(text="The deposit is ZAR 10,000.", citations=[Citation(source_id="agreement:3", quote="fabricated wording")]), "quote_not_in_source"),
        (Claim(text="The deposit is ZAR 11,000.", citations=[Citation(source_id="agreement:3", quote="1. Deposit Before development begins 10,000.00")]), "claim_number_not_in_evidence"),
    ],
)
def test_invalid_citations_and_unsupported_amounts_are_rejected(claim, reason):
    accepted, diagnostics = service(RAGOutput(claims=[])).validate_claims(RAGOutput(claims=[claim]), SOURCES)
    assert accepted == []
    assert reason in diagnostics["rejection_reasons"]


def test_valid_claims_survive_an_invalid_sibling_claim():
    output = financial_output()
    output.claims.append(Claim(
        text="The agreement includes an unsupported ZAR 99,000 charge.",
        citations=[Citation(source_id="agreement:2", quote="The total fixed project fee is ZAR 38,000.00.")],
    ))
    result = service(output).ask("payment milestones", context=auth_context(), k=5)
    assert "99,000" not in result["answer"]
    assert "38,000" in result["answer"]
    assert len(result["citations"]) == 5


def test_empty_claims_are_an_explicit_insufficient_information_result():
    result = service(RAGOutput(claims=[])).ask("unknown information", context=auth_context())
    assert result["answer"] == "I don't have sufficient information."
    assert result["citations"] == []


def test_incomplete_and_unparsed_responses_are_distinguishable():
    with pytest.raises(RuntimeError, match="ended with status: incomplete"):
        service(None, status="incomplete").ask("payment", context=auth_context())
    with pytest.raises(RuntimeError, match="returned no parsed output"):
        service(None).ask("payment", context=auth_context())


def test_refusal_and_parser_failure_are_distinguishable():
    refusal = [SimpleNamespace(content=[SimpleNamespace(type="refusal")])]
    with pytest.raises(RuntimeError, match="was refused"):
        service(None, response_output=refusal).ask("payment", context=auth_context())
    with pytest.raises(RuntimeError, match="parsing failed"):
        service(None, error=ValueError("bad structured output")).ask("payment", context=auth_context())


def test_context_budget_reports_excluded_sources_without_content():
    rag = service(RAGOutput(claims=[]))
    selected, excluded, characters = rag.select_context_with_diagnostics(SOURCES, max_characters=500)
    assert characters <= 500
    assert set(excluded).isdisjoint({source["id"] for source in selected})
    assert len(selected) < len(SOURCES)
