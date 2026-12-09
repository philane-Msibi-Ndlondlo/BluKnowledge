"""Add conversational RAG, feedback, and local AI telemetry.

Revision ID: 20261208_03
Revises: 20261208_02
Create Date: 2026-12-08
"""
from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "20261208_03"
down_revision: str | None = "20261208_02"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _timestamps() -> tuple[sa.Column, sa.Column]:
    return (
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )


def upgrade() -> None:
    op.create_table(
        "conversations",
        sa.Column("id", sa.String(length=50), primary_key=True),
        sa.Column("organization_id", sa.String(length=64), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("owner_user_id", sa.String(length=64), sa.ForeignKey("app_users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("title", sa.String(length=160), nullable=False),
        sa.Column("last_message_at", sa.DateTime(timezone=True), nullable=True),
        *_timestamps(),
    )
    op.create_index("ix_conversations_owner_updated", "conversations", ["organization_id", "owner_user_id", "updated_at"])

    op.create_table(
        "conversation_messages",
        sa.Column("id", sa.String(length=50), primary_key=True),
        sa.Column("conversation_id", sa.String(length=50), sa.ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("organization_id", sa.String(length=64), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("owner_user_id", sa.String(length=64), sa.ForeignKey("app_users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("role", sa.String(length=16), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("generation_status", sa.String(length=24), server_default="completed", nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=True),
        sa.Column("model", sa.String(length=160), nullable=True),
        sa.Column("prompt_version", sa.String(length=64), nullable=True),
        sa.Column("retrieval_query", sa.Text(), nullable=True),
        sa.Column("rewrite_performed", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("input_tokens", sa.Integer(), nullable=True),
        sa.Column("output_tokens", sa.Integer(), nullable=True),
        sa.Column("total_tokens", sa.Integer(), nullable=True),
        sa.Column("estimated_cost_usd", sa.Numeric(18, 8), nullable=True),
        sa.Column("duration_ms", sa.BigInteger(), nullable=True),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("metadata_json", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
        *_timestamps(),
        sa.CheckConstraint("role IN ('user', 'assistant')", name="ck_conversation_message_role"),
        sa.CheckConstraint("generation_status IN ('pending', 'completed', 'insufficient', 'citation_failed', 'failed', 'cancelled')", name="ck_conversation_message_status"),
        sa.UniqueConstraint("conversation_id", "sequence", name="uq_conversation_message_sequence"),
        sa.UniqueConstraint("conversation_id", "idempotency_key", name="uq_conversation_message_idempotency"),
    )
    op.create_index("ix_conversation_messages_order", "conversation_messages", ["conversation_id", "sequence"])
    op.create_index("ix_conversation_messages_created", "conversation_messages", ["organization_id", "created_at"])

    op.create_table(
        "conversation_citations",
        sa.Column("id", sa.String(length=50), primary_key=True),
        sa.Column("message_id", sa.String(length=50), sa.ForeignKey("conversation_messages.id", ondelete="CASCADE"), nullable=False),
        sa.Column("document_id", sa.String(length=50), sa.ForeignKey("documents.id", ondelete="SET NULL"), nullable=True),
        sa.Column("chunk_id", sa.String(length=100), sa.ForeignKey("document_chunks.id", ondelete="SET NULL"), nullable=True),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("source_id_snapshot", sa.String(length=100), nullable=False),
        sa.Column("document_title_snapshot", sa.String(length=255), nullable=False),
        sa.Column("chunk_index_snapshot", sa.Integer(), nullable=False),
        sa.Column("quote", sa.Text(), nullable=False),
        sa.Column("page_number", sa.Integer(), nullable=True),
        sa.Column("section", sa.String(length=255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )
    op.create_index("ix_conversation_citations_message", "conversation_citations", ["message_id", "position"])
    op.create_index("ix_conversation_citations_document", "conversation_citations", ["document_id"])

    op.create_table(
        "message_feedback",
        sa.Column("id", sa.String(length=50), primary_key=True),
        sa.Column("message_id", sa.String(length=50), sa.ForeignKey("conversation_messages.id", ondelete="CASCADE"), nullable=False),
        sa.Column("conversation_id", sa.String(length=50), sa.ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("organization_id", sa.String(length=64), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.String(length=64), sa.ForeignKey("app_users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("category", sa.String(length=32), nullable=False),
        sa.Column("comment", sa.Text(), nullable=True),
        *_timestamps(),
        sa.CheckConstraint("category IN ('helpful', 'unhelpful', 'incorrect_answer', 'missing_information', 'incorrect_citation')", name="ck_message_feedback_category"),
        sa.UniqueConstraint("message_id", "user_id", name="uq_message_feedback_user"),
    )
    op.create_index("ix_message_feedback_org_created", "message_feedback", ["organization_id", "created_at"])

    op.create_table(
        "ai_executions",
        sa.Column("id", sa.String(length=50), primary_key=True),
        sa.Column("organization_id", sa.String(length=64), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.String(length=64), sa.ForeignKey("app_users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("conversation_id", sa.String(length=50), sa.ForeignKey("conversations.id", ondelete="SET NULL"), nullable=True),
        sa.Column("user_message_id", sa.String(length=50), sa.ForeignKey("conversation_messages.id", ondelete="SET NULL"), nullable=True),
        sa.Column("assistant_message_id", sa.String(length=50), sa.ForeignKey("conversation_messages.id", ondelete="SET NULL"), nullable=True),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("model", sa.String(length=160), nullable=True),
        sa.Column("prompt_version", sa.String(length=64), nullable=False),
        sa.Column("rewrite_performed", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("retrieval_query", sa.Text(), nullable=True),
        sa.Column("stage_metrics", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("source_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("citation_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("input_tokens", sa.Integer(), nullable=True),
        sa.Column("output_tokens", sa.Integer(), nullable=True),
        sa.Column("total_tokens", sa.Integer(), nullable=True),
        sa.Column("estimated_cost_usd", sa.Numeric(18, 8), nullable=True),
        sa.Column("duration_ms", sa.BigInteger(), nullable=False),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("trace_reference", sa.String(length=100), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("status IN ('completed', 'insufficient', 'citation_failed', 'failed', 'cancelled')", name="ck_ai_execution_status"),
    )
    op.create_index("ix_ai_executions_org_created", "ai_executions", ["organization_id", "created_at"])
    op.create_index("ix_ai_executions_conversation", "ai_executions", ["conversation_id", "created_at"])


def downgrade() -> None:
    op.drop_table("message_feedback")
    op.drop_table("conversation_citations")
    op.drop_table("ai_executions")
    op.drop_table("conversation_messages")
    op.drop_table("conversations")
