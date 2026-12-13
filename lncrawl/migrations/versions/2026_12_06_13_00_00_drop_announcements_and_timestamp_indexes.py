"""Drop announcements and add inherited timestamp indexes

The announcements feature no longer has a DAO model, but the migration graph
still creates its table. The newer summary and LLM tables also predate the
``created_at``/``updated_at`` indexes inherited from ``BaseTable``. Align both
the fresh migration schema and already-reconciled databases with the models.

Revision ID: e8b2d4f6a1c3
Revises: 9b7c1d4e2a60
Create Date: 2026-12-06 13:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "e8b2d4f6a1c3"
down_revision: Union[str, Sequence[str], None] = "9b7c1d4e2a60"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Index names used by the models' inherited BaseTable timestamp fields.
_INHERITED_TIMESTAMP_INDEXES = (
    ("chapter_summaries", "ix_chapter_summaries_created_at", ["created_at"]),
    ("chapter_summaries", "ix_chapter_summaries_updated_at", ["updated_at"]),
    ("narrations", "ix_narrations_created_at", ["created_at"]),
    ("narrations", "ix_narrations_updated_at", ["updated_at"]),
    ("llm_quota_daily", "ix_llm_quota_daily_created_at", ["created_at"]),
    ("llm_quota_daily", "ix_llm_quota_daily_updated_at", ["updated_at"]),
    ("llm_requests", "ix_llm_requests_created_at", ["created_at"]),
    ("llm_requests", "ix_llm_requests_updated_at", ["updated_at"]),
)


def upgrade() -> None:
    """Remove the stale table and add indexes the models already declare."""
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())

    if "announcements" in tables:
        # Its four indexes are dropped with the table.
        op.drop_table("announcements")

    for table, index, columns in _INHERITED_TIMESTAMP_INDEXES:
        if table not in tables:
            continue
        existing = {item["name"] for item in sa.inspect(bind).get_indexes(table)}
        if index not in existing:
            op.create_index(index, table, columns, unique=False)


def downgrade() -> None:
    """Do not recreate the removed announcements table.

    The indexes are schema alignment for models that predate this migration;
    dropping them on rollback would leave older schemas without the indexes
    they already had.
    """
    pass
