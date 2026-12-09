from pathlib import Path
from types import SimpleNamespace

import pytest

from app.documents.docling_extractor import DoclingExtractor
from app.documents.recursive_chunker import RecursiveDocumentChunker
from app.rag.rag_service import RAGService
from app.rag.schemas import Citation, Claim, RAGOutput
from app.security.context import AppRole, AuthContext


@pytest.fixture(scope="module")
def agreement_content() -> str:
    return DoclingExtractor().extract(
        Path(__file__).parents[1] / "data" / "sample_documents" / "agreement.pdf"
    )


def test_agreement_extraction_preserves_payment_table_and_values(agreement_content):
    assert "The total fixed project fee is ZAR 38,000.00" in agreement_content
    expected_rows = {
        "1. Deposit": "10,000.00",
        "2. Core development": "9,000.00",
        "3. Acceptance testing": "9,000.00",
        "4. Final delivery": "10,000.00",
    }
    for milestone, amount in expected_rows.items():
        row = next(line for line in agreement_content.splitlines() if milestone in line)
        assert amount in row


def test_chunking_keeps_each_milestone_related_to_its_amount(agreement_content):
    chunks = RecursiveDocumentChunker().split(agreement_content)
    expected = {
        "1. Deposit": "10,000.00",
        "2. Core development": "9,000.00",
        "3. Acceptance testing": "9,000.00",
        "4. Final delivery": "10,000.00",
    }
    for milestone, amount in expected.items():
        assert any(milestone in chunk and amount in chunk for chunk in chunks)
    payment_chunk_indexes = [
        index for index, chunk in enumerate(chunks)
        if any(milestone in chunk for milestone in expected)
    ]
    assert payment_chunk_indexes == list(range(min(payment_chunk_indexes), max(payment_chunk_indexes) + 1))
    assert len(chunks) == len(set(chunks))


def test_original_failed_workflow_passes_offline_with_actual_extracted_chunks(agreement_content):
    chunks = RecursiveDocumentChunker().split(agreement_content)
    sources = [
        {
            "id": f"agreement:{index}",
            "document_id": "agreement",
            "title": "Client Service Agreement",
            "category": "contract",
            "chunk_index": index,
            "content": chunks[index],
            "score": 1.0,
            "retrieval_score": 1.0,
            "rerank_score": 1.0,
        }
        for index in (2, 3, 4)
    ]
    output = RAGOutput(claims=[
        Claim(text="The total agreement value is ZAR 38,000.", citations=[Citation(source_id="agreement:2", quote="The total fixed project fee is ZAR 38,000.00.")]),
        Claim(text="The initial deposit is ZAR 10,000.", citations=[Citation(source_id="agreement:3", quote="1. Deposit Before development begins 10,000.00")]),
        Claim(text="The second milestone is core development at ZAR 9,000.", citations=[Citation(source_id="agreement:3", quote="2. Core development After delivery of property and tenant modules 9,000.00")]),
        Claim(text="The third milestone is acceptance testing at ZAR 9,000.", citations=[Citation(source_id="agreement:3", quote="3. Acceptance testing When the test environment is ready for client review 9,000.00")]),
        Claim(text="The final milestone is final delivery at ZAR 10,000.", citations=[Citation(source_id="agreement:4", quote="4. Final delivery After written acceptance and before production handover 10,000.00")]),
    ])

    class Search:
        def search(self, **_kwargs):
            return sources

    class Responses:
        def parse(self, **_kwargs):
            return SimpleNamespace(status="completed", output_parsed=output, usage=None, output=[])

    rag = RAGService(Search(), client=SimpleNamespace(responses=Responses()), model="offline-test")
    result = rag.ask(
        "What is the total agreement value, and what are the four payment milestones?",
        context=AuthContext(user_id="admin", organization_id="org", role=AppRole.ADMINISTRATOR),
        k=5,
    )
    assert all(amount in result["answer"] for amount in ("38,000", "10,000", "9,000"))
    assert len(result["citations"]) == 5
