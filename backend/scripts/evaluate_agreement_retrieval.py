import json
import os
from pathlib import Path
from time import perf_counter

import numpy as np
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

from app.database.models import AppUser, Document, DocumentChunk, DocumentIntelligence, Organization, OrganizationMembership
from app.documents.docling_extractor import DoclingExtractor
from app.documents.recursive_chunker import RecursiveDocumentChunker
from app.embeddings.local_embeddings import LocalEmbeddingService
from app.evaluation.retrieval_metrics import hit_rate_at_k, precision_at_k, recall_at_k, reciprocal_rank, required_evidence_coverage
from app.retrieval.chunk_search import ChunkSearchEngine
from app.retrieval.hybrid_search import HybridSearchEngine
from app.retrieval.reranker import DocumentReranker
from app.security.context import AppRole, AuthContext
from app.security.policies import document_access_clause

import app.retrieval.chunk_search as chunk_search_module


class BaselineChunkSearch(ChunkSearchEngine):
    def keyword_search(self, query, context, k=10):
        search_vector = func.to_tsvector("english", Document.title + " " + DocumentChunk.content)
        search_query = func.plainto_tsquery("english", query)
        rank = func.ts_rank_cd(search_vector, search_query)
        statement = (
            select(DocumentChunk, Document, rank)
            .join(Document, Document.id == DocumentChunk.document_id)
            .where(
                search_vector.op("@@")(search_query),
                DocumentChunk.embedding_model == self.embedding_service.model_name,
                document_access_clause(context),
            )
            .order_by(rank.desc(), DocumentChunk.id)
            .limit(k)
        )
        with chunk_search_module.SessionLocal() as session:
            return [self.format_result(chunk, document, score) for chunk, document, score in session.execute(statement).all()]


root = Path(__file__).resolve().parents[1] if "scripts" in Path(__file__).parts else Path("/Users/philane/PycharmProjects/bluknowledge/backend")
test_database_url = os.environ.get("TEST_DATABASE_URL")
if not test_database_url:
    raise SystemExit("TEST_DATABASE_URL is required")
database_url = make_url(test_database_url)
if not (database_url.database or "").endswith("_test"):
    raise SystemExit("Refusing to evaluate against a non-test database")
engine = create_engine(database_url)
factory = sessionmaker(bind=engine, expire_on_commit=False)
chunk_search_module.SessionLocal = factory

with engine.begin() as connection:
    connection.execute(text("TRUNCATE audit_records, collection_access_grants, document_access_grants, collection_documents, collections, document_intelligence, document_chunks, documents, organization_memberships, app_users, organizations RESTART IDENTITY CASCADE"))

embedding_service = LocalEmbeddingService()
reranker = DocumentReranker()
content = DoclingExtractor().extract(root / "data/sample_documents/agreement.pdf")
chunks = RecursiveDocumentChunker().split(content)
title = "Client Service Agreement"
embeddings = embedding_service.embed_batch([f"{title}\n{chunk}" for chunk in chunks])
document_embedding = np.mean(embeddings, axis=0)
document_embedding = document_embedding / np.linalg.norm(document_embedding)

with factory.begin() as session:
    session.add(Organization(id="org_eval", name="Evaluation"))
    session.add_all([AppUser(id="admin_eval"), AppUser(id="viewer_eval")])
    session.flush()
    session.add_all([
        OrganizationMembership(organization_id="org_eval", user_id="admin_eval", role="administrator", status="active"),
        OrganizationMembership(organization_id="org_eval", user_id="viewer_eval", role="viewer", status="active"),
    ])
    session.add(Document(
        id="agreement", organization_id="org_eval", owner_user_id="admin_eval", title=title,
        category="contract", content=content, embedding_model=embedding_service.model_name,
        embedding=document_embedding.tolist(), visibility="restricted", processing_status="ready",
        review_status="verified", metadata_json={},
    ))
    session.flush()
    session.add(DocumentIntelligence(
        document_id="agreement", filename="agreement.pdf", document_type="contract",
        extracted_data={}, evidence_verified=True,
    ))
    for index, (chunk, embedding) in enumerate(zip(chunks, embeddings, strict=True)):
        session.add(DocumentChunk(
            id=f"agreement:{index}", document_id="agreement", chunk_index=index, content=chunk,
            embedding_model=embedding_service.model_name, embedding=embedding.tolist(),
        ))

dataset = json.loads((root / "data/evaluation/agreement_questions.json").read_text())["questions"]
admin = AuthContext(user_id="admin_eval", organization_id="org_eval", role=AppRole.ADMINISTRATOR)
viewer = AuthContext(user_id="viewer_eval", organization_id="org_eval", role=AppRole.VIEWER)


def evaluate(search_engine):
    rows = []
    for item in dataset:
        expected = item["expected_chunks"]
        if not expected:
            continue
        started = perf_counter()
        results = search_engine.search(item["question"], context=admin, k=5)
        latency = perf_counter() - started
        retrieved = [result["chunk_index"] for result in results]
        keyword_results = search_engine.chunk_search.keyword_search(item["question"], context=admin, k=10)
        keyword_retrieved = [result["chunk_index"] for result in keyword_results]
        rows.append({
            "question": item["question"],
            "retrieved": retrieved,
            "hit_rate_at_5": hit_rate_at_k(expected, retrieved, 5),
            "precision_at_5": precision_at_k(expected, retrieved, 5),
            "recall_at_5": recall_at_k(expected, retrieved, 5),
            "mrr": reciprocal_rank(expected, retrieved),
            "evidence_coverage": required_evidence_coverage(expected, retrieved),
            "keyword_hit_rate_at_10": hit_rate_at_k(expected, keyword_retrieved, 10),
            "keyword_evidence_coverage": required_evidence_coverage(expected, keyword_retrieved),
            "latency_seconds": latency,
        })
    return {
        "questions": len(rows),
        "hit_rate_at_5": sum(row["hit_rate_at_5"] for row in rows) / len(rows),
        "precision_at_5": sum(row["precision_at_5"] for row in rows) / len(rows),
        "recall_at_5": sum(row["recall_at_5"] for row in rows) / len(rows),
        "mrr": sum(row["mrr"] for row in rows) / len(rows),
        "required_evidence_coverage": sum(row["evidence_coverage"] for row in rows) / len(rows),
        "keyword_hit_rate_at_10": sum(row["keyword_hit_rate_at_10"] for row in rows) / len(rows),
        "keyword_evidence_coverage": sum(row["keyword_evidence_coverage"] for row in rows) / len(rows),
        "mean_latency_seconds": sum(row["latency_seconds"] for row in rows) / len(rows),
        "rankings": [{"question": row["question"], "retrieved": row["retrieved"]} for row in rows],
    }


try:
    baseline = evaluate(HybridSearchEngine(BaselineChunkSearch(embedding_service), reranker))
    corrected_engine = HybridSearchEngine(ChunkSearchEngine(embedding_service), reranker)
    corrected = evaluate(corrected_engine)
    admin_results = corrected_engine.search(dataset[1]["question"], context=admin, k=5)
    viewer_results = corrected_engine.search(dataset[1]["question"], context=viewer, k=5)
    print(json.dumps({
        "baseline": baseline,
        "corrected": corrected,
        "restricted_access": {
            "administrator_result_count": len(admin_results),
            "viewer_result_count": len(viewer_results),
        },
    }, indent=2))
finally:
    with engine.begin() as connection:
        connection.execute(text("TRUNCATE audit_records, collection_access_grants, document_access_grants, collection_documents, collections, document_intelligence, document_chunks, documents, organization_memberships, app_users, organizations RESTART IDENTITY CASCADE"))
    engine.dispose()

