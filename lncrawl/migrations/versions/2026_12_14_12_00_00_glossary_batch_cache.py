"""Move the glossary batch cache out of the job row

A partial glossary build kept every parsed batch in `jobs.extra`. That cache
reaches a megabyte, and every job reply had to strip it. This table keeps one
row per batch instead. Each row belongs to its job and goes with it.

Revision ID: c1a2b3d4e5f6
Revises: a7c9e1b3d5f8
Create Date: 2026-12-14 12:00:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlmodel.sql.sqltypes import AutoString

# revision identifiers, used by Alembic.
revision: str = "c1a2b3d4e5f6"
down_revision: Union[str, Sequence[str], None] = "a7c9e1b3d5f8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "glossary_batch_cache",
        sa.Column("job_id", AutoString(), nullable=False),
        sa.Column("cache_key", AutoString(length=64), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.BigInteger(), nullable=False),
        sa.PrimaryKeyConstraint("job_id", "cache_key", name=op.f("glossary_batch_cache_pkey")),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["jobs.id"],
            ondelete="CASCADE",
            name="glossary_batch_cache_job_id_fkey",
        ),
    )
    op.create_index(
        "ix_glossary_batch_cache_job",
        "glossary_batch_cache",
        ["job_id"],
        unique=False,
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("ix_glossary_batch_cache_job", table_name="glossary_batch_cache")
    op.drop_table("glossary_batch_cache")
