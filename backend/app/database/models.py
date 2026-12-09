from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from pgvector.sqlalchemy import VECTOR
from sqlalchemy import BigInteger, Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, Numeric, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database.connection import Base


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class Organization(Base, TimestampMixin):
    __tablename__ = "organizations"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)


class AppUser(Base, TimestampMixin):
    __tablename__ = "app_users"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)


class OrganizationMembership(Base, TimestampMixin):
    __tablename__ = "organization_memberships"
    __table_args__ = (
        CheckConstraint("role IN ('administrator', 'member', 'viewer')", name="ck_membership_role"),
        CheckConstraint("status IN ('active', 'inactive')", name="ck_membership_status"),
        Index("ix_memberships_org_status", "organization_id", "status"),
    )
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("app_users.id", ondelete="CASCADE"), primary_key=True)
    role: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="active")


class Document(Base, TimestampMixin):
    __tablename__ = "documents"
    __table_args__ = (
        CheckConstraint("visibility IN ('organization', 'restricted')", name="ck_document_visibility"),
        CheckConstraint(
            "processing_status IN ('uploaded', 'queued', 'parsing', 'extracting', 'embedding', 'indexing', 'ready', 'needs_review', 'failed', 'cancelled')",
            name="ck_document_processing_status",
        ),
        CheckConstraint("review_status IN ('verified', 'needs_review')", name="ck_document_review_status"),
        Index("ix_documents_org_created", "organization_id", "created_at"),
        Index("ix_documents_org_category", "organization_id", "category"),
        Index("ix_documents_org_status", "organization_id", "processing_status", "review_status"),
        Index(
            "documents_embedding_hnsw_idx",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )
    id: Mapped[str] = mapped_column(String(50), primary_key=True)
    organization_id: Mapped[str | None] = mapped_column(ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=True)
    owner_user_id: Mapped[str | None] = mapped_column(ForeignKey("app_users.id", ondelete="SET NULL"), nullable=True)
    title: Mapped[str] = mapped_column(String(255))
    category: Mapped[str] = mapped_column(String(100))
    content: Mapped[str] = mapped_column(Text)
    embedding_model: Mapped[str] = mapped_column(String(255))
    embedding: Mapped[list[float]] = mapped_column(VECTOR(384))
    visibility: Mapped[str] = mapped_column(String(20), nullable=False, server_default="restricted")
    processing_status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="ready")
    processing_revision: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    review_status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="needs_review")
    metadata_json: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default="{}")


class DocumentChunk(Base, TimestampMixin):
    __tablename__ = "document_chunks"
    __table_args__ = (UniqueConstraint("document_id", "chunk_index"), Index("ix_document_chunks_document", "document_id", "chunk_index"))
    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"))
    chunk_index: Mapped[int] = mapped_column(Integer)
    content: Mapped[str] = mapped_column(Text)
    embedding_model: Mapped[str] = mapped_column(String(255))
    embedding: Mapped[list[float]] = mapped_column(VECTOR(384))


class DocumentIntelligence(Base, TimestampMixin):
    __tablename__ = "document_intelligence"
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True)
    filename: Mapped[str] = mapped_column(String(255))
    document_type: Mapped[str] = mapped_column(String(50))
    extracted_data: Mapped[dict] = mapped_column(JSONB)
    evidence_verified: Mapped[bool] = mapped_column(Boolean, default=False)


class DocumentFile(Base, TimestampMixin):
    __tablename__ = "document_files"
    __table_args__ = (
        UniqueConstraint("object_key", name="uq_document_file_object_key"),
        Index("ix_document_files_checksum", "organization_id", "checksum_sha256"),
    )
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False)
    object_key: Mapped[str] = mapped_column(String(512), nullable=False)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    media_type: Mapped[str] = mapped_column(String(128), nullable=False)
    extension: Mapped[str] = mapped_column(String(16), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    checksum_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    storage_provider: Mapped[str] = mapped_column(String(32), nullable=False)


class ProcessingJob(Base, TimestampMixin):
    __tablename__ = "processing_jobs"
    __table_args__ = (
        CheckConstraint(
            "state IN ('uploaded', 'queued', 'parsing', 'extracting', 'embedding', 'indexing', 'ready', 'needs_review', 'failed', 'cancelled')",
            name="ck_processing_job_state",
        ),
        UniqueConstraint("upload_identity", name="uq_processing_job_upload_identity"),
        UniqueConstraint("organization_id", "uploader_user_id", "idempotency_key", name="uq_processing_job_idempotency"),
        Index("ix_processing_jobs_org_created", "organization_id", "created_at"),
        Index("ix_processing_jobs_org_state", "organization_id", "state", "updated_at"),
    )
    id: Mapped[str] = mapped_column(String(50), primary_key=True)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), nullable=False)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False)
    uploader_user_id: Mapped[str] = mapped_column(ForeignKey("app_users.id", ondelete="RESTRICT"), nullable=False)
    visibility: Mapped[str] = mapped_column(String(20), nullable=False)
    checksum_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    upload_identity: Mapped[str] = mapped_column(String(64), nullable=False)
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    state: Mapped[str] = mapped_column(String(20), nullable=False, server_default="uploaded")
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default="3")
    model_call_attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    max_model_calls: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    model_input_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    model_output_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    processing_duration_ms: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    failure_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    failure_message: Mapped[str | None] = mapped_column(String(500), nullable=True)
    worker_execution_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    celery_task_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    processing_revision: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    cancel_requested: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    intermediate_json: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default="{}")
    enqueued_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ProcessingJobAttempt(Base):
    __tablename__ = "processing_job_attempts"
    __table_args__ = (
        UniqueConstraint("job_id", "attempt_number", name="uq_processing_job_attempt"),
        Index("ix_processing_job_attempts_job", "job_id", "attempt_number"),
    )
    id: Mapped[str] = mapped_column(String(50), primary_key=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("processing_jobs.id", ondelete="CASCADE"), nullable=False)
    attempt_number: Mapped[int] = mapped_column(Integer, nullable=False)
    worker_execution_id: Mapped[str] = mapped_column(String(100), nullable=False)
    state: Mapped[str] = mapped_column(String(20), nullable=False)
    failure_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    failure_message: Mapped[str | None] = mapped_column(String(500), nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class TaskOutbox(Base, TimestampMixin):
    __tablename__ = "task_outbox"
    __table_args__ = (
        CheckConstraint("event_type IN ('process_document')", name="ck_task_outbox_event_type"),
        Index("ix_task_outbox_pending", "published_at", "next_attempt_at", "created_at"),
    )
    id: Mapped[str] = mapped_column(String(50), primary_key=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("processing_jobs.id", ondelete="CASCADE"), nullable=False)
    event_type: Mapped[str] = mapped_column(String(50), nullable=False, server_default="process_document")
    payload_json: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default="{}")
    publish_attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    last_error: Mapped[str | None] = mapped_column(String(500), nullable=True)
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Collection(Base, TimestampMixin):
    __tablename__ = "collections"
    __table_args__ = (UniqueConstraint("organization_id", "name", name="uq_collection_org_name"), Index("ix_collections_org_created", "organization_id", "created_at"))
    id: Mapped[str] = mapped_column(String(50), primary_key=True)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    created_by_user_id: Mapped[str] = mapped_column(ForeignKey("app_users.id", ondelete="RESTRICT"), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)


class CollectionDocument(Base):
    __tablename__ = "collection_documents"
    __table_args__ = (Index("ix_collection_documents_document", "document_id"),)
    collection_id: Mapped[str] = mapped_column(ForeignKey("collections.id", ondelete="CASCADE"), primary_key=True)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True)
    added_by_user_id: Mapped[str] = mapped_column(ForeignKey("app_users.id", ondelete="RESTRICT"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class DocumentAccessGrant(Base):
    __tablename__ = "document_access_grants"
    __table_args__ = (CheckConstraint("permission IN ('view', 'manage')", name="ck_document_grant_permission"), Index("ix_document_grants_user", "user_id", "document_id"))
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("app_users.id", ondelete="CASCADE"), primary_key=True)
    permission: Mapped[str] = mapped_column(String(16), nullable=False, server_default="view")
    granted_by_user_id: Mapped[str] = mapped_column(ForeignKey("app_users.id", ondelete="RESTRICT"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class CollectionAccessGrant(Base):
    __tablename__ = "collection_access_grants"
    __table_args__ = (CheckConstraint("permission IN ('view', 'manage')", name="ck_collection_grant_permission"), Index("ix_collection_grants_user", "user_id", "collection_id"))
    collection_id: Mapped[str] = mapped_column(ForeignKey("collections.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("app_users.id", ondelete="CASCADE"), primary_key=True)
    permission: Mapped[str] = mapped_column(String(16), nullable=False, server_default="view")
    granted_by_user_id: Mapped[str] = mapped_column(ForeignKey("app_users.id", ondelete="RESTRICT"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class AuditRecord(Base):
    __tablename__ = "audit_records"
    __table_args__ = (Index("ix_audit_org_created", "organization_id", "created_at"), Index("ix_audit_resource", "resource_type", "resource_id"))
    id: Mapped[str] = mapped_column(String(50), primary_key=True)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False)
    actor_user_id: Mapped[str] = mapped_column(ForeignKey("app_users.id", ondelete="RESTRICT"), nullable=False)
    operation: Mapped[str] = mapped_column(String(100), nullable=False)
    resource_type: Mapped[str] = mapped_column(String(50), nullable=False)
    resource_id: Mapped[str] = mapped_column(String(100), nullable=False)
    details: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class Conversation(Base, TimestampMixin):
    __tablename__ = "conversations"
    __table_args__ = (
        Index("ix_conversations_owner_updated", "organization_id", "owner_user_id", "updated_at"),
    )
    id: Mapped[str] = mapped_column(String(50), primary_key=True)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    owner_user_id: Mapped[str] = mapped_column(ForeignKey("app_users.id", ondelete="CASCADE"), nullable=False)
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    last_message_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ConversationMessage(Base, TimestampMixin):
    __tablename__ = "conversation_messages"
    __table_args__ = (
        CheckConstraint("role IN ('user', 'assistant')", name="ck_conversation_message_role"),
        CheckConstraint(
            "generation_status IN ('pending', 'completed', 'insufficient', 'citation_failed', 'failed', 'cancelled')",
            name="ck_conversation_message_status",
        ),
        UniqueConstraint("conversation_id", "sequence", name="uq_conversation_message_sequence"),
        UniqueConstraint("conversation_id", "idempotency_key", name="uq_conversation_message_idempotency"),
        Index("ix_conversation_messages_order", "conversation_id", "sequence"),
        Index("ix_conversation_messages_created", "organization_id", "created_at"),
    )
    id: Mapped[str] = mapped_column(String(50), primary_key=True)
    conversation_id: Mapped[str] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    owner_user_id: Mapped[str] = mapped_column(ForeignKey("app_users.id", ondelete="CASCADE"), nullable=False)
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    role: Mapped[str] = mapped_column(String(16), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    generation_status: Mapped[str] = mapped_column(String(24), nullable=False, server_default="completed")
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    model: Mapped[str | None] = mapped_column(String(160), nullable=True)
    prompt_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    retrieval_query: Mapped[str | None] = mapped_column(Text, nullable=True)
    rewrite_performed: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    input_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    output_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    total_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    estimated_cost_usd: Mapped[Decimal | None] = mapped_column(Numeric(18, 8), nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    metadata_json: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default="{}")


class ConversationCitation(Base):
    __tablename__ = "conversation_citations"
    __table_args__ = (
        Index("ix_conversation_citations_message", "message_id", "position"),
        Index("ix_conversation_citations_document", "document_id"),
    )
    id: Mapped[str] = mapped_column(String(50), primary_key=True)
    message_id: Mapped[str] = mapped_column(ForeignKey("conversation_messages.id", ondelete="CASCADE"), nullable=False)
    document_id: Mapped[str | None] = mapped_column(ForeignKey("documents.id", ondelete="SET NULL"), nullable=True)
    chunk_id: Mapped[str | None] = mapped_column(ForeignKey("document_chunks.id", ondelete="SET NULL"), nullable=True)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    source_id_snapshot: Mapped[str] = mapped_column(String(100), nullable=False)
    document_title_snapshot: Mapped[str] = mapped_column(String(255), nullable=False)
    chunk_index_snapshot: Mapped[int] = mapped_column(Integer, nullable=False)
    quote: Mapped[str] = mapped_column(Text, nullable=False)
    page_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    section: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class MessageFeedback(Base, TimestampMixin):
    __tablename__ = "message_feedback"
    __table_args__ = (
        CheckConstraint(
            "category IN ('helpful', 'unhelpful', 'incorrect_answer', 'missing_information', 'incorrect_citation')",
            name="ck_message_feedback_category",
        ),
        UniqueConstraint("message_id", "user_id", name="uq_message_feedback_user"),
        Index("ix_message_feedback_org_created", "organization_id", "created_at"),
    )
    id: Mapped[str] = mapped_column(String(50), primary_key=True)
    message_id: Mapped[str] = mapped_column(ForeignKey("conversation_messages.id", ondelete="CASCADE"), nullable=False)
    conversation_id: Mapped[str] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[str] = mapped_column(ForeignKey("app_users.id", ondelete="CASCADE"), nullable=False)
    category: Mapped[str] = mapped_column(String(32), nullable=False)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)


class AIExecution(Base):
    __tablename__ = "ai_executions"
    __table_args__ = (
        CheckConstraint(
            "status IN ('completed', 'insufficient', 'citation_failed', 'failed', 'cancelled')",
            name="ck_ai_execution_status",
        ),
        Index("ix_ai_executions_org_created", "organization_id", "created_at"),
        Index("ix_ai_executions_conversation", "conversation_id", "created_at"),
    )
    id: Mapped[str] = mapped_column(String(50), primary_key=True)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[str] = mapped_column(ForeignKey("app_users.id", ondelete="CASCADE"), nullable=False)
    conversation_id: Mapped[str | None] = mapped_column(ForeignKey("conversations.id", ondelete="SET NULL"), nullable=True)
    user_message_id: Mapped[str | None] = mapped_column(ForeignKey("conversation_messages.id", ondelete="SET NULL"), nullable=True)
    assistant_message_id: Mapped[str | None] = mapped_column(ForeignKey("conversation_messages.id", ondelete="SET NULL"), nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    model: Mapped[str | None] = mapped_column(String(160), nullable=True)
    prompt_version: Mapped[str] = mapped_column(String(64), nullable=False)
    rewrite_performed: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    retrieval_query: Mapped[str | None] = mapped_column(Text, nullable=True)
    stage_metrics: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default="{}")
    source_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    citation_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    input_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    output_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    total_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    estimated_cost_usd: Mapped[Decimal | None] = mapped_column(Numeric(18, 8), nullable=True)
    duration_ms: Mapped[int] = mapped_column(BigInteger, nullable=False)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    trace_reference: Mapped[str | None] = mapped_column(String(100), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
