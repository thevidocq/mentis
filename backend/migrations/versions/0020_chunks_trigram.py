"""trigram index on passage text, for the exact-term search

Revision ID: 0020
Revises: 0019
"""
import logging

from alembic import op

revision = "0020"
down_revision = "0019"
branch_labels = None
depends_on = None

_log = logging.getLogger("alembic.runtime.migration")


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    # pg_trgm ships with PostgreSQL; creating it needs the owner role of the bundled database. Without
    # it the exact-term search still works (services/exact_search), only without an index.
    try:
        with bind.begin_nested():
            op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    except Exception as e:  # noqa: BLE001 - an upgrade never fails for an optional index
        _log.warning("pg_trgm not available (%s): the exact-term search runs without an index", e)
        return
    op.execute("CREATE INDEX IF NOT EXISTS ix_chunks_text_trgm ON chunks USING gin (text gin_trgm_ops)")


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute("DROP INDEX IF EXISTS ix_chunks_text_trgm")
