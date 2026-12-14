"""Keep the source terms of each chapter scan

A glossary save used to read every translated chapter file. This table now
keeps the terms each chapter's source text holds, so a save answers from the
database and only a chapter whose translation changed is read again.

Revision ID: e3c4d5f6a7b8
Revises: d2b3c4e5f6a7
Create Date: 2026-12-14 16:00:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "e3c4d5f6a7b8"
down_revision: Union[str, Sequence[str], None] = "d2b3c4e5f6a7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table("chapter_glossary_stale") as batch_op:
        batch_op.add_column(
            sa.Column("source_terms", sa.JSON(), nullable=False, server_default="[]")
        )
        batch_op.add_column(sa.Column("covered", sa.JSON(), nullable=False, server_default="{}"))
        batch_op.add_column(
            sa.Column("content_hash", sa.String(), nullable=False, server_default="")
        )


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table("chapter_glossary_stale") as batch_op:
        batch_op.drop_column("content_hash")
        batch_op.drop_column("covered")
        batch_op.drop_column("source_terms")
