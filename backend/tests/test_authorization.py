import numpy as np
import pytest
from fastapi import HTTPException
from sqlalchemy import select, text

from app.database.models import AuditRecord, Collection, Document, DocumentChunk, DocumentIntelligence
from app.documents.service import CollectionService, DocumentService
from app.rag.rag_service import RAGService
from app.rag.schemas import Citation, Claim, RAGOutput
from app.retrieval.chunk_search import ChunkSearchEngine
from app.retrieval.hybrid_search import HybridSearchEngine
from app.retrieval.vector_search import VectorSearchEngine
from app.security.context import AppRole, AuthContext
from app.security.policies import collection_access_clause, collection_manage_clause, document_access_clause, document_manage_clause


def context(user: str, role: AppRole, organization: str = "org_a") -> AuthContext:
    return AuthContext(user_id=user, organization_id=organization, role=role)


def ids(session_factory, clause) -> set[str]:
    with session_factory() as session:
        return set(session.execute(select(Document.id).where(clause)).scalars())


def test_role_document_visibility_and_cross_org_isolation(seeded_workspace):
    assert ids(seeded_workspace, document_access_clause(context("admin", AppRole.ADMINISTRATOR))) == {"org-wide", "member-owned", "viewer-grant", "collection-grant"}
    assert ids(seeded_workspace, document_access_clause(context("member", AppRole.MEMBER))) == {"org-wide", "member-owned"}
    assert ids(seeded_workspace, document_access_clause(context("viewer", AppRole.VIEWER))) == {"org-wide", "viewer-grant", "collection-grant"}
    assert ids(seeded_workspace, document_access_clause(context("plain", AppRole.MEMBER))) == {"org-wide"}
    assert ids(seeded_workspace, document_access_clause(context("other_admin", AppRole.ADMINISTRATOR, "org_b"))) == {"cross-org"}


def test_manage_permissions_are_admin_owner_or_explicit_manage(seeded_workspace):
    assert ids(seeded_workspace, document_manage_clause(context("admin", AppRole.ADMINISTRATOR))) == {"org-wide", "member-owned", "viewer-grant", "collection-grant"}
    assert ids(seeded_workspace, document_manage_clause(context("member", AppRole.MEMBER))) == {"member-owned"}
    assert ids(seeded_workspace, document_manage_clause(context("viewer", AppRole.VIEWER))) == set()


def test_collection_permissions(seeded_workspace):
    with seeded_workspace() as session:
        viewer_read = set(session.execute(select(Collection.id).where(collection_access_clause(context("viewer", AppRole.VIEWER)))).scalars())
        viewer_manage = set(session.execute(select(Collection.id).where(collection_manage_clause(context("viewer", AppRole.VIEWER)))).scalars())
        member_manage = set(session.execute(select(Collection.id).where(collection_manage_clause(context("member", AppRole.MEMBER)))).scalars())
    assert viewer_read == {"collection"}
    assert viewer_manage == set()
    assert member_manage == {"collection"}


def test_idor_is_concealed_as_not_found(seeded_workspace):
    service = DocumentService()
    with pytest.raises(HTTPException) as error:
        service.get_document(context("viewer", AppRole.VIEWER), "member-owned")
    assert error.value.status_code == 404


def test_viewer_cannot_create_or_modify(seeded_workspace):
    with pytest.raises(HTTPException) as collection_error:
        CollectionService().create_collection(context("viewer", AppRole.VIEWER), "Denied", None)
    assert collection_error.value.status_code == 403
    with pytest.raises(HTTPException) as document_error:
        DocumentService().update_document(context("viewer", AppRole.VIEWER), "org-wide", {"title": "Denied"})
    assert document_error.value.status_code == 404


def test_document_deletion_cascades_searchable_data_and_retains_audit(seeded_workspace):
    DocumentService().delete_document(context("member", AppRole.MEMBER), "member-owned")
    with seeded_workspace() as session:
        assert session.get(Document, "member-owned") is None
        assert session.scalar(select(DocumentChunk.id).where(DocumentChunk.document_id == "member-owned")) is None
        assert session.get(DocumentIntelligence, "member-owned") is None
        audit = session.scalar(select(AuditRecord).where(AuditRecord.resource_id == "member-owned", AuditRecord.operation == "document.deleted"))
        assert audit is not None
        assert audit.details == {"chunk_count": 1}


class Embeddings:
    model_name = "test-model"
    def embed(self, _query):
        return np.array([1.0] + [0.0] * 383)


class Reranker:
    def __init__(self):
        self.candidates = []
    def rerank(self, _query, documents, k):
        self.candidates = documents
        return [{**doc, "retrieval_score": doc["score"], "rerank_score": doc["score"]} for doc in documents[:k]]


def test_semantic_keyword_and_hybrid_candidates_are_authorised(seeded_workspace):
    viewer = context("viewer", AppRole.VIEWER)
    vector_results = VectorSearchEngine(Embeddings()).search("authorised", context=viewer, k=20)
    chunks = ChunkSearchEngine(Embeddings())
    semantic = chunks.semantic_search("authorised", context=viewer, k=20)
    keyword = chunks.keyword_search("authorised", context=viewer, k=20)
    reranker = Reranker()
    hybrid = HybridSearchEngine(chunks, reranker).search("authorised", context=viewer, k=20)
    allowed = {"org-wide", "viewer-grant", "collection-grant"}
    assert {result["id"] for result in vector_results} == allowed
    assert {result["document_id"] for result in semantic} == allowed
    assert {result["document_id"] for result in keyword} == allowed
    assert {result["document_id"] for result in hybrid} == allowed
    assert all("FORBIDDEN" not in result["content"] for result in reranker.candidates)


def test_keyword_search_uses_ranked_or_terms_without_weakening_authorisation(seeded_workspace):
    chunks = ChunkSearchEngine(Embeddings())
    viewer = context("viewer", AppRole.VIEWER)
    results = chunks.keyword_search(
        "authorised phrase-that-does-not-exist",
        context=viewer,
        k=20,
    )
    assert {result["document_id"] for result in results} == {
        "org-wide", "viewer-grant", "collection-grant"
    }
    assert all("FORBIDDEN" not in result["content"] for result in results)


def test_hybrid_diagnostics_contain_identifiers_scores_and_latencies_only(seeded_workspace):
    chunks = ChunkSearchEngine(Embeddings())
    reranker = Reranker()
    results, diagnostics = HybridSearchEngine(chunks, reranker).search_with_diagnostics(
        "authorised",
        context=context("viewer", AppRole.VIEWER),
        k=3,
    )
    assert results
    assert diagnostics["semantic_candidates"]
    assert diagnostics["keyword_candidates"]
    assert diagnostics["fused_candidates"]
    assert diagnostics["reranked_candidates"]
    assert "duplicate_candidates" in diagnostics
    assert diagnostics["deduplicated_candidate_count"] >= len(results)
    assert set(diagnostics["latency_seconds"]) == {
        "semantic", "keyword", "fusion", "reranking"
    }
    assert "content" not in str(diagnostics)


def test_hybrid_search_deduplicates_identical_chunks_before_reranking():
    def result(identifier, document_id, chunk_index, content, score):
        return {
            "id": identifier,
            "document_id": document_id,
            "title": "Agreement",
            "category": "contract",
            "chunk_index": chunk_index,
            "content": content,
            "score": score,
        }

    class DuplicateChunks:
        def semantic_search(self, *_args, **_kwargs):
            return [
                result("a:2", "a", 2, "total value", 0.9),
                result("b:2", "b", 2, "total value", 0.9),
                result("a:3", "a", 3, "milestones one to three", 0.8),
                result("b:3", "b", 3, "milestones one to three", 0.8),
                result("a:4", "a", 4, "final milestone", 0.7),
                result("b:4", "b", 4, "final milestone", 0.7),
            ]

        def keyword_search(self, *_args, **_kwargs):
            return self.semantic_search()

    reranker = Reranker()
    results, diagnostics = HybridSearchEngine(DuplicateChunks(), reranker).search_with_diagnostics(
        "payment milestones",
        context=context("admin", AppRole.ADMINISTRATOR),
        k=3,
    )
    assert [item["content"] for item in results] == [
        "total value", "milestones one to three", "final milestone"
    ]
    assert len(reranker.candidates) == 3
    assert len(diagnostics["duplicate_candidates"]) == 3


def test_hybrid_search_adds_bounded_authorised_neighbour_context():
    class NeighbourChunks:
        def semantic_search(self, *_args, **_kwargs):
            return [
                {"id": "agreement:3", "document_id": "agreement", "title": "Agreement", "category": "contract", "chunk_index": 3, "content": "milestones one to three", "score": 0.9},
                {"id": "other:0", "document_id": "other", "title": "Other", "category": "policy", "chunk_index": 0, "content": "unrelated high rank", "score": 0.8},
                {"id": "agreement:4", "document_id": "agreement", "title": "Agreement", "category": "contract", "chunk_index": 4, "content": "final milestone", "score": 0.7},
            ]

        def keyword_search(self, *_args, **_kwargs):
            return []

    reranker = Reranker()
    results, diagnostics = HybridSearchEngine(NeighbourChunks(), reranker).search_with_diagnostics(
        "payment milestones",
        context=context("admin", AppRole.ADMINISTRATOR),
        k=2,
    )
    assert [item["id"] for item in results] == ["agreement:3", "other:0", "agreement:4"]
    assert diagnostics["expanded_neighbour_ids"] == ["agreement:4"]


class Responses:
    def __init__(self):
        self.input = None
    def parse(self, **kwargs):
        self.input = kwargs["input"]
        return type("Response", (), {"status": "completed", "output_parsed": RAGOutput(claims=[Claim(text="The policy is authorised.", citations=[Citation(source_id="org-wide:0", quote="authorised public alpha")])])})()


class Client:
    def __init__(self):
        self.responses = Responses()


def test_unauthorised_content_never_reaches_llm_or_citations(seeded_workspace):
    chunks = ChunkSearchEngine(Embeddings())
    reranker = Reranker()
    client = Client()
    service = RAGService(HybridSearchEngine(chunks, reranker), client=client, model="offline-test")
    result = service.ask("authorised", context=context("viewer", AppRole.VIEWER), k=3)
    assert "FORBIDDEN" not in client.responses.input
    assert {citation["source_id"] for citation in result["citations"]} <= {source["id"] for source in result["retrieved_sources"]}
    assert all(source["document_id"] in {"org-wide", "viewer-grant", "collection-grant"} for source in result["retrieved_sources"])


def test_database_migration_revision_and_legacy_quarantine(seeded_workspace):
    with seeded_workspace() as session:
        assert session.scalar(text("SELECT version_num FROM alembic_version")) == "20261208_03"
        legacy = session.get(Document, "legacy")
        assert legacy is not None and legacy.organization_id is None
