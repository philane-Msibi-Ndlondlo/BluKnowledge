import os

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker


TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")


@pytest.fixture(scope="session")
def test_engine():
    if not TEST_DATABASE_URL:
        pytest.skip("TEST_DATABASE_URL is required for PostgreSQL authorization tests")
    engine = create_engine(TEST_DATABASE_URL, pool_pre_ping=True)
    yield engine
    engine.dispose()


@pytest.fixture()
def session_factory(test_engine, monkeypatch):
    factory = sessionmaker(bind=test_engine, expire_on_commit=False)
    with test_engine.begin() as connection:
        connection.execute(text("TRUNCATE audit_records, ai_executions, message_feedback, conversation_citations, conversation_messages, conversations, task_outbox, processing_job_attempts, processing_jobs, document_files, collection_access_grants, document_access_grants, collection_documents, collections, document_intelligence, document_chunks, documents, organization_memberships, app_users, organizations RESTART IDENTITY CASCADE"))
    import app.documents.service as document_service
    import app.documents.processing as document_processing
    import app.retrieval.chunk_search as chunk_search
    import app.retrieval.vector_search as vector_search
    import app.security.auth as auth
    import app.conversations.service as conversation_service
    import app.conversations.analytics as conversation_analytics
    monkeypatch.setattr(document_service, "SessionLocal", factory)
    monkeypatch.setattr(document_processing, "SessionLocal", factory)
    monkeypatch.setattr(chunk_search, "SessionLocal", factory)
    monkeypatch.setattr(vector_search, "SessionLocal", factory)
    monkeypatch.setattr(auth, "SessionLocal", factory)
    monkeypatch.setattr(conversation_service, "SessionLocal", factory)
    monkeypatch.setattr(conversation_analytics, "SessionLocal", factory)
    return factory


@pytest.fixture()
def seeded_workspace(session_factory):
    from app.database.models import (
        AppUser, Collection, CollectionAccessGrant, CollectionDocument, Document,
        DocumentAccessGrant, DocumentChunk, DocumentIntelligence, Organization,
        OrganizationMembership,
    )

    zero = [0.0] * 384
    unit = [1.0] + [0.0] * 383
    with session_factory.begin() as session:
        session.add_all([Organization(id="org_a", name="Blu I Tech"), Organization(id="org_b", name="Other")])
        users = ["admin", "member", "viewer", "plain", "other_admin"]
        session.add_all(AppUser(id=user_id) for user_id in users)
        session.flush()
        session.add_all([
            OrganizationMembership(organization_id="org_a", user_id="admin", role="administrator", status="active"),
            OrganizationMembership(organization_id="org_a", user_id="member", role="member", status="active"),
            OrganizationMembership(organization_id="org_a", user_id="viewer", role="viewer", status="active"),
            OrganizationMembership(organization_id="org_a", user_id="plain", role="member", status="active"),
            OrganizationMembership(organization_id="org_b", user_id="other_admin", role="administrator", status="active"),
        ])
        session.flush()
        docs = [
            Document(id="org-wide", organization_id="org_a", owner_user_id="admin", title="Public policy", category="policy", content="authorised public alpha", embedding_model="test-model", embedding=unit, visibility="organization", processing_status="ready", review_status="verified", metadata_json={}),
            Document(id="member-owned", organization_id="org_a", owner_user_id="member", title="Member contract", category="contract", content="authorised owner beta", embedding_model="test-model", embedding=unit, visibility="restricted", processing_status="ready", review_status="verified", metadata_json={}),
            Document(id="viewer-grant", organization_id="org_a", owner_user_id="admin", title="Granted invoice", category="invoice", content="authorised explicit gamma", embedding_model="test-model", embedding=unit, visibility="restricted", processing_status="needs_review", review_status="needs_review", metadata_json={}),
            Document(id="collection-grant", organization_id="org_a", owner_user_id="admin", title="Collection memo", category="other", content="authorised collection delta", embedding_model="test-model", embedding=unit, visibility="restricted", processing_status="ready", review_status="verified", metadata_json={}),
            Document(id="cross-org", organization_id="org_b", owner_user_id="other_admin", title="Other secret", category="policy", content="FORBIDDEN CROSS ORGANISATION SECRET", embedding_model="test-model", embedding=unit, visibility="organization", processing_status="ready", review_status="verified", metadata_json={}),
            Document(id="legacy", organization_id=None, owner_user_id=None, title="Legacy quarantine", category="policy", content="FORBIDDEN LEGACY SECRET", embedding_model="test-model", embedding=zero, visibility="restricted", processing_status="ready", review_status="needs_review", metadata_json={}),
        ]
        session.add_all(docs)
        session.add(Collection(id="collection", organization_id="org_a", created_by_user_id="member", name="Restricted collection", description=None))
        session.flush()
        for doc in docs:
            session.add(DocumentChunk(id=f"{doc.id}:0", document_id=doc.id, chunk_index=0, content=doc.content, embedding_model="test-model", embedding=doc.embedding))
            session.add(DocumentIntelligence(document_id=doc.id, filename=f"{doc.id}.pdf", document_type=doc.category, extracted_data={"summary": doc.content, "fields": [], "classification_evidence": doc.content}, evidence_verified=True))
        session.add(DocumentAccessGrant(document_id="viewer-grant", user_id="viewer", permission="view", granted_by_user_id="admin"))
        session.add(CollectionDocument(collection_id="collection", document_id="collection-grant", added_by_user_id="member"))
        session.add(CollectionAccessGrant(collection_id="collection", user_id="viewer", permission="view", granted_by_user_id="admin"))
    return session_factory
