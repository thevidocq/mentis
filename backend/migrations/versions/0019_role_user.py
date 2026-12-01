"""the analyst role is called user

Revision ID: 0019
Revises: 0018
"""
from alembic import op

revision = "0019"
down_revision = "0018"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("UPDATE users SET role = 'user' WHERE role = 'analyst'")
    op.execute("UPDATE invitations SET role = 'user' WHERE role = 'analyst'")


def downgrade() -> None:
    op.execute("UPDATE users SET role = 'analyst' WHERE role = 'user'")
    op.execute("UPDATE invitations SET role = 'analyst' WHERE role = 'user'")
