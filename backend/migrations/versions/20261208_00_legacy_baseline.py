"""Establish the legacy document schema as the Alembic baseline.

Existing installations keep their three tables unchanged. Fresh databases
receive the same pre-Phase-4.2 schema before the organisation migration runs.
"""
from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from pgvector.sqlalchemy import VECTOR
from sqlalchemy.dialects import postgresql

revision: str = "20261208_00"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    existing = set(sa.inspect(op.get_bind()).get_table_names())

    if "documents" not in existing:
        op.create_table(
            "documents",
            sa.Column("id", sa.String(length=50), primary_key=True),
            sa.Column("title", sa.String(length=255), nullable=False),
            sa.Column("category", sa.String(length=100), nullable=False),
            sa.Column("content", sa.Text(), nullable=False),
            sa.Column("embedding_model", sa.String(length=255), nullable=False),
            sa.Column("embedding", VECTOR(384), nullable=False),
        )
    if "document_chunks" not in existing:
        op.create_table(
            "document_chunks",
            sa.Column("id", sa.String(length=100), primary_key=True),
            sa.Column("document_id", sa.String(length=50), sa.ForeignKey("documents.id", ondelete="CASCADE"), nullable=False),
            sa.Column("chunk_index", sa.Integer(), nullable=False),
            sa.Column("content", sa.Text(), nullable=False),
            sa.Column("embedding_model", sa.String(length=255), nullable=False),
            sa.Column("embedding", VECTOR(384), nullable=False),
            sa.UniqueConstraint("document_id", "chunk_index"),
        )
    if "document_intelligence" not in existing:
        op.create_table(
            "document_intelligence",
            sa.Column("document_id", sa.String(length=50), sa.ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True),
            sa.Column("filename", sa.String(length=255), nullable=False),
            sa.Column("document_type", sa.String(length=50), nullable=False),
            sa.Column("extracted_data", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
            sa.Column("evidence_verified", sa.Boolean(), nullable=False, server_default=sa.false()),
        )


def downgrade() -> None:
    # The baseline intentionally never deletes legacy data.
    pass
