"""log events keep the customer's name

Revision ID: 0017
Revises: 0016
"""
import sqlalchemy as sa
from alembic import op

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("log_events", sa.Column("tenant_name", sa.String(200), nullable=True))
    op.execute("UPDATE log_events SET tenant_name = (SELECT name FROM tenants WHERE tenants.id = log_events.tenant_id) "
               "WHERE tenant_id IS NOT NULL")


def downgrade() -> None:
    op.drop_column("log_events", "tenant_name")
