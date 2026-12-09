"""Add durable background processing and private file metadata.

Revision ID: 20261208_02
Revises: 20261208_01
Create Date: 2026-12-08
"""
from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "20261208_02"
down_revision: str | None = "20261208_01"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint("ck_document_processing_status", "documents", type_="check")
    op.execute("UPDATE documents SET processing_status = 'ready' WHERE processing_status = 'indexed'")
    op.add_column("documents", sa.Column("processing_revision", sa.Integer(), server_default="1", nullable=False))
    op.alter_column("documents", "processing_status", server_default="ready")
    op.create_check_constraint(
        "ck_document_processing_status",
        "documents",
        "processing_status IN ('uploaded', 'queued', 'parsing', 'extracting', 'embedding', 'indexing', 'ready', 'needs_review', 'failed', 'cancelled')",
    )
    op.execute("CREATE INDEX IF NOT EXISTS documents_embedding_hnsw_idx ON documents USING hnsw (embedding vector_cosine_ops)")
    op.execute("UPDATE documents SET metadata_json = metadata_json || '{\"legacy_without_original\": true}'::jsonb")

    op.create_table(
        "document_files",
        sa.Column("document_id", sa.String(length=50), sa.ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("organization_id", sa.String(length=64), sa.ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("object_key", sa.String(length=512), nullable=False),
        sa.Column("original_filename", sa.String(length=255), nullable=False),
        sa.Column("media_type", sa.String(length=128), nullable=False),
        sa.Column("extension", sa.String(length=16), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("checksum_sha256", sa.String(length=64), nullable=False),
        sa.Column("storage_provider", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.UniqueConstraint("object_key", name="uq_document_file_object_key"),
    )
    op.create_index("ix_document_files_checksum", "document_files", ["organization_id", "checksum_sha256"])

    op.create_table(
        "processing_jobs",
        sa.Column("id", sa.String(length=50), primary_key=True),
        sa.Column("document_id", sa.String(length=50), sa.ForeignKey("documents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("organization_id", sa.String(length=64), sa.ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("uploader_user_id", sa.String(length=64), sa.ForeignKey("app_users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("visibility", sa.String(length=20), nullable=False),
        sa.Column("checksum_sha256", sa.String(length=64), nullable=False),
        sa.Column("upload_identity", sa.String(length=64), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=True),
        sa.Column("state", sa.String(length=20), server_default="uploaded", nullable=False),
        sa.Column("attempt_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("max_attempts", sa.Integer(), server_default="3", nullable=False),
        sa.Column("model_call_attempts", sa.Integer(), server_default="0", nullable=False),
        sa.Column("max_model_calls", sa.Integer(), server_default="1", nullable=False),
        sa.Column("model_input_tokens", sa.Integer(), nullable=True),
        sa.Column("model_output_tokens", sa.Integer(), nullable=True),
        sa.Column("processing_duration_ms", sa.BigInteger(), nullable=True),
        sa.Column("failure_code", sa.String(length=64), nullable=True),
        sa.Column("failure_message", sa.String(length=500), nullable=True),
        sa.Column("worker_execution_id", sa.String(length=100), nullable=True),
        sa.Column("celery_task_id", sa.String(length=100), nullable=True),
        sa.Column("processing_revision", sa.Integer(), server_default="1", nullable=False),
        sa.Column("cancel_requested", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("intermediate_json", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("enqueued_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "state IN ('uploaded', 'queued', 'parsing', 'extracting', 'embedding', 'indexing', 'ready', 'needs_review', 'failed', 'cancelled')",
            name="ck_processing_job_state",
        ),
        sa.UniqueConstraint("upload_identity", name="uq_processing_job_upload_identity"),
        sa.UniqueConstraint("organization_id", "uploader_user_id", "idempotency_key", name="uq_processing_job_idempotency"),
    )
    op.create_index("ix_processing_jobs_org_created", "processing_jobs", ["organization_id", "created_at"])
    op.create_index("ix_processing_jobs_org_state", "processing_jobs", ["organization_id", "state", "updated_at"])

    op.create_table(
        "processing_job_attempts",
        sa.Column("id", sa.String(length=50), primary_key=True),
        sa.Column("job_id", sa.String(length=50), sa.ForeignKey("processing_jobs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("attempt_number", sa.Integer(), nullable=False),
        sa.Column("worker_execution_id", sa.String(length=100), nullable=False),
        sa.Column("state", sa.String(length=20), nullable=False),
        sa.Column("failure_code", sa.String(length=64), nullable=True),
        sa.Column("failure_message", sa.String(length=500), nullable=True),
        sa.Column("duration_ms", sa.BigInteger(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("job_id", "attempt_number", name="uq_processing_job_attempt"),
    )
    op.create_index("ix_processing_job_attempts_job", "processing_job_attempts", ["job_id", "attempt_number"])

    op.create_table(
        "task_outbox",
        sa.Column("id", sa.String(length=50), primary_key=True),
        sa.Column("job_id", sa.String(length=50), sa.ForeignKey("processing_jobs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("event_type", sa.String(length=50), server_default="process_document", nullable=False),
        sa.Column("payload_json", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("publish_attempts", sa.Integer(), server_default="0", nullable=False),
        sa.Column("last_error", sa.String(length=500), nullable=True),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("event_type IN ('process_document')", name="ck_task_outbox_event_type"),
    )
    op.create_index("ix_task_outbox_pending", "task_outbox", ["published_at", "next_attempt_at", "created_at"])


def downgrade() -> None:
    op.drop_table("task_outbox")
    op.drop_table("processing_job_attempts")
    op.drop_table("processing_jobs")
    op.drop_table("document_files")
    op.drop_constraint("ck_document_processing_status", "documents", type_="check")
    op.execute("UPDATE documents SET processing_status = 'indexed' WHERE processing_status IN ('ready', 'needs_review')")
    op.execute("UPDATE documents SET processing_status = 'failed' WHERE processing_status NOT IN ('indexed', 'failed')")
    op.alter_column("documents", "processing_status", server_default="indexed")
    op.create_check_constraint(
        "ck_document_processing_status",
        "documents",
        "processing_status IN ('processing', 'indexed', 'failed')",
    )
    op.drop_column("documents", "processing_revision")
