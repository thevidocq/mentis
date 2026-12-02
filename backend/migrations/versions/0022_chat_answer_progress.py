"""answers written in the background: the step an answer being written is at

Revision ID: 0022
Revises: 0021
"""
import sqlalchemy as sa
from alembic import op

revision = "0022"
down_revision = "0021"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("chat_messages", sa.Column("progress", sa.String(length=20), nullable=True))


def downgrade() -> None:
    op.drop_column("chat_messages", "progress")
