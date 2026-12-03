"""documents written in Mentis: drafts, the authored flag and a category for every document

Revision ID: 0023
Revises: 0022
"""
import sqlalchemy as sa
from alembic import op

revision = "0023"
down_revision = "0022"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("documents", sa.Column("category", sa.String(length=80), nullable=True))
    op.add_column("documents", sa.Column("authored", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.create_table(
        "document_drafts",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("document_id", sa.Uuid(), sa.ForeignKey("documents.id", ondelete="CASCADE"), nullable=True),
        sa.Column("title", sa.String(length=150), nullable=False),
        sa.Column("category", sa.String(length=80), nullable=True),
        sa.Column("content", sa.Text(), nullable=False, server_default=""),
        sa.Column("form", sa.String(length=20), nullable=False, server_default="blank"),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("document_id", name="uq_document_drafts_document"),
    )
    op.create_index("ix_document_drafts_tenant_id", "document_drafts", ["tenant_id"])


def downgrade() -> None:
    op.drop_index("ix_document_drafts_tenant_id", table_name="document_drafts")
    op.drop_table("document_drafts")
    op.drop_column("documents", "authored")
    op.drop_column("documents", "category")
