"""Store the per-chapter stale-term scan

The stale list used to read every translated chapter on each glossary page
load. The scan now runs when a translation or a glossary is saved, and this
table keeps one row per chapter. The page reads rows only.

Revision ID: d2b3c4e5f6a7
Revises: c1a2b3d4e5f6
Create Date: 2026-12-14 13:00:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlmodel.sql.sqltypes import AutoString

# revision identifiers, used by Alembic.
revision: str = "d2b3c4e5f6a7"
down_revision: Union[str, Sequence[str], None] = "c1a2b3d4e5f6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "chapter_glossary_stale",
        sa.Column("novel_id", AutoString(), nullable=False),
        sa.Column("chapter_serial", sa.Integer(), nullable=False),
        sa.Column("language", AutoString(), nullable=False),
        sa.Column("chapter_id", AutoString(), nullable=False),
        sa.Column("title", AutoString(), nullable=False),
        sa.Column("terms", sa.JSON(), nullable=False),
        sa.Column("updated_at", sa.BigInteger(), nullable=False),
        sa.PrimaryKeyConstraint(
            "novel_id",
            "chapter_serial",
            "language",
            name=op.f("chapter_glossary_stale_pkey"),
        ),
        sa.ForeignKeyConstraint(
            ["novel_id"],
            ["novels.id"],
            ondelete="CASCADE",
            name="chapter_glossary_stale_novel_id_fkey",
        ),
    )
    op.create_index(
        "ix_chapter_glossary_stale_lookup",
        "chapter_glossary_stale",
        ["novel_id", "language"],
        unique=False,
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("ix_chapter_glossary_stale_lookup", table_name="chapter_glossary_stale")
    op.drop_table("chapter_glossary_stale")
