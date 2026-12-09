"""Add organisation-aware authorization and document management.

Revision ID: 20261208_01
Revises: None
Create Date: 2026-12-08
"""
from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "20261208_01"
down_revision: str | None = "20261208_00"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "organizations",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )
    op.create_table(
        "app_users",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )
    op.create_table(
        "organization_memberships",
        sa.Column("organization_id", sa.String(length=64), sa.ForeignKey("organizations.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("user_id", sa.String(length=64), sa.ForeignKey("app_users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("role", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=16), server_default="active", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("role IN ('administrator', 'member', 'viewer')", name="ck_membership_role"),
        sa.CheckConstraint("status IN ('active', 'inactive')", name="ck_membership_status"),
    )
    op.create_index("ix_memberships_org_status", "organization_memberships", ["organization_id", "status"])

    op.add_column("documents", sa.Column("organization_id", sa.String(length=64), nullable=True))
    op.add_column("documents", sa.Column("owner_user_id", sa.String(length=64), nullable=True))
    op.add_column("documents", sa.Column("visibility", sa.String(length=20), server_default="restricted", nullable=False))
    op.add_column("documents", sa.Column("processing_status", sa.String(length=20), server_default="indexed", nullable=False))
    op.add_column("documents", sa.Column("review_status", sa.String(length=20), server_default="needs_review", nullable=False))
    op.add_column("documents", sa.Column("metadata_json", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False))
    op.add_column("documents", sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False))
    op.add_column("documents", sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False))
    op.create_foreign_key("fk_documents_organization", "documents", "organizations", ["organization_id"], ["id"], ondelete="RESTRICT")
    op.create_foreign_key("fk_documents_owner", "documents", "app_users", ["owner_user_id"], ["id"], ondelete="SET NULL")
    op.create_check_constraint("ck_document_visibility", "documents", "visibility IN ('organization', 'restricted')")
    op.create_check_constraint("ck_document_processing_status", "documents", "processing_status IN ('processing', 'indexed', 'failed')")
    op.create_check_constraint("ck_document_review_status", "documents", "review_status IN ('verified', 'needs_review')")
    op.create_index("ix_documents_org_created", "documents", ["organization_id", "created_at"])
    op.create_index("ix_documents_org_category", "documents", ["organization_id", "category"])
    op.create_index("ix_documents_org_status", "documents", ["organization_id", "processing_status", "review_status"])

    for table in ("document_chunks", "document_intelligence"):
        op.add_column(table, sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False))
        op.add_column(table, sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False))
    op.create_index("ix_document_chunks_document", "document_chunks", ["document_id", "chunk_index"])

    op.create_table(
        "collections",
        sa.Column("id", sa.String(length=50), primary_key=True),
        sa.Column("organization_id", sa.String(length=64), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_by_user_id", sa.String(length=64), sa.ForeignKey("app_users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.UniqueConstraint("organization_id", "name", name="uq_collection_org_name"),
    )
    op.create_index("ix_collections_org_created", "collections", ["organization_id", "created_at"])
    op.create_table(
        "collection_documents",
        sa.Column("collection_id", sa.String(length=50), sa.ForeignKey("collections.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("document_id", sa.String(length=50), sa.ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("added_by_user_id", sa.String(length=64), sa.ForeignKey("app_users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )
    op.create_index("ix_collection_documents_document", "collection_documents", ["document_id"])
    op.create_table(
        "document_access_grants",
        sa.Column("document_id", sa.String(length=50), sa.ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("user_id", sa.String(length=64), sa.ForeignKey("app_users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("permission", sa.String(length=16), server_default="view", nullable=False),
        sa.Column("granted_by_user_id", sa.String(length=64), sa.ForeignKey("app_users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("permission IN ('view', 'manage')", name="ck_document_grant_permission"),
    )
    op.create_index("ix_document_grants_user", "document_access_grants", ["user_id", "document_id"])
    op.create_table(
        "collection_access_grants",
        sa.Column("collection_id", sa.String(length=50), sa.ForeignKey("collections.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("user_id", sa.String(length=64), sa.ForeignKey("app_users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("permission", sa.String(length=16), server_default="view", nullable=False),
        sa.Column("granted_by_user_id", sa.String(length=64), sa.ForeignKey("app_users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("permission IN ('view', 'manage')", name="ck_collection_grant_permission"),
    )
    op.create_index("ix_collection_grants_user", "collection_access_grants", ["user_id", "collection_id"])
    op.create_table(
        "audit_records",
        sa.Column("id", sa.String(length=50), primary_key=True),
        sa.Column("organization_id", sa.String(length=64), sa.ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("actor_user_id", sa.String(length=64), sa.ForeignKey("app_users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("operation", sa.String(length=100), nullable=False),
        sa.Column("resource_type", sa.String(length=50), nullable=False),
        sa.Column("resource_id", sa.String(length=100), nullable=False),
        sa.Column("details", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )
    op.create_index("ix_audit_org_created", "audit_records", ["organization_id", "created_at"])
    op.create_index("ix_audit_resource", "audit_records", ["resource_type", "resource_id"])


def downgrade() -> None:
    op.drop_table("audit_records")
    op.drop_table("collection_access_grants")
    op.drop_table("document_access_grants")
    op.drop_table("collection_documents")
    op.drop_table("collections")
    op.drop_index("ix_document_chunks_document", table_name="document_chunks")
    for table in ("document_intelligence", "document_chunks"):
        op.drop_column(table, "updated_at")
        op.drop_column(table, "created_at")
    for name in ("ix_documents_org_status", "ix_documents_org_category", "ix_documents_org_created"):
        op.drop_index(name, table_name="documents")
    for name in ("ck_document_review_status", "ck_document_processing_status", "ck_document_visibility"):
        op.drop_constraint(name, "documents", type_="check")
    op.drop_constraint("fk_documents_owner", "documents", type_="foreignkey")
    op.drop_constraint("fk_documents_organization", "documents", type_="foreignkey")
    for column in ("updated_at", "created_at", "metadata_json", "review_status", "processing_status", "visibility", "owner_user_id", "organization_id"):
        op.drop_column("documents", column)
    op.drop_table("organization_memberships")
    op.drop_table("app_users")
    op.drop_table("organizations")
