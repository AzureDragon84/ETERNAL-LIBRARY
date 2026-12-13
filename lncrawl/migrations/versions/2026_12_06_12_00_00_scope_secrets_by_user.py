"""Scope secrets by user

Revision ID: 9b7c1d4e2a60
Revises: a1c4d8e2f9b7
Create Date: 2026-12-06 12:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "9b7c1d4e2a60"
down_revision: Union[str, Sequence[str], None] = "a1c4d8e2f9b7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

try:
    dialect = op.get_context().dialect.name
except Exception:
    dialect = ""


def _secrets_table(primary_key: list[str]) -> sa.Table:
    """A target table for SQLite's batch copy, including indexes and FK."""
    metadata = sa.MetaData()
    sa.Table("users", metadata, sa.Column("id", sa.String(), primary_key=True))
    return sa.Table(
        "secrets",
        metadata,
        sa.Column(
            "user_id",
            sa.String(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
            primary_key="user_id" in primary_key,
        ),
        sa.Column(
            "name",
            sa.String(255),
            nullable=False,
            primary_key="name" in primary_key,
        ),
        sa.Column("value", sa.LargeBinary(), nullable=False),
        sa.Column("created_at", sa.BigInteger(), nullable=False),
        sa.Index("ix_secrets_created_at", "created_at"),
        sa.Index("ix_secrets_name", "name"),
        sa.Index("ix_secrets_user_id", "user_id"),
    )


def upgrade() -> None:
    """Make the secret name unique within a user instead of globally."""
    if dialect == "sqlite":
        # SQLite reflects the old primary key without a name, so give batch
        # mode the target schema instead of trying to name the old key.
        with op.batch_alter_table(
            "secrets", copy_from=_secrets_table(["user_id", "name"]), recreate="always"
        ):
            pass
    else:
        op.drop_constraint("secrets_pkey", "secrets", type_="primary")
        op.create_primary_key("secrets_pkey", "secrets", ["user_id", "name"])


def downgrade() -> None:
    """Restore the global secret-name key.

    This can fail if two users already share a name, which is the expected
    consequence of reverting the feature.
    """
    if dialect == "sqlite":
        with op.batch_alter_table("secrets", copy_from=_secrets_table(["name"]), recreate="always"):
            pass
    else:
        op.drop_constraint("secrets_pkey", "secrets", type_="primary")
        op.create_primary_key("secrets_pkey", "secrets", ["name"])
