"""Novel slug

Revision ID: b7c9e1a24f10
Revises: 064c024aa744
Create Date: 2026-11-25 12:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "b7c9e1a24f10"
down_revision: Union[str, Sequence[str], None] = "064c024aa744"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add the nullable slug; existing rows are filled by the startup backfill.

    Nullable on purpose: adding a NOT NULL column would need a value for every
    existing row inside the migration, and the generator lives in
    `services/slugs.py`. A unique index tolerates any number of NULLs, so rows
    stay valid until the background backfill gives each one a slug.
    """
    op.add_column("novels", sa.Column("slug", sa.String(length=80), nullable=True))
    op.create_index("ix_novels_slug", "novels", ["slug"], unique=True)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("ix_novels_slug", table_name="novels")
    op.drop_column("novels", "slug")
