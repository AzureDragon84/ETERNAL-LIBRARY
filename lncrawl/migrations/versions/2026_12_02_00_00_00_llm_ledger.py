"""LLM quota ledger

Revision ID: a1c4d8e2f9b7
Revises: f3b7c9d21a80
Create Date: 2026-12-02 00:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "a1c4d8e2f9b7"
down_revision: Union[str, Sequence[str], None] = "f3b7c9d21a80"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

try:
    dialect = op.get_context().dialect.name
except Exception:
    dialect = ""


def _string_type() -> sa.String:
    return sa.String(255) if dialect == "mysql" else sa.String()


def upgrade() -> None:
    op.create_table(
        "llm_quota_daily",
        sa.Column("id", _string_type(), primary_key=True),
        sa.Column("created_at", sa.BigInteger(), nullable=False),
        sa.Column("updated_at", sa.BigInteger(), nullable=False),
        sa.Column("extra", sa.JSON(), nullable=False),
        sa.Column("day", _string_type(), nullable=False),
        sa.Column("project", _string_type(), nullable=False),
        sa.Column("model", _string_type(), nullable=False),
        sa.Column("requests", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("prompt_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("output_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("total_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("errors", sa.Integer(), nullable=False, server_default="0"),
        sa.UniqueConstraint("day", "project", "model", name="uq_llm_quota_daily"),
    )

    op.create_table(
        "llm_requests",
        sa.Column("id", _string_type(), primary_key=True),
        sa.Column("created_at", sa.BigInteger(), nullable=False),
        sa.Column("updated_at", sa.BigInteger(), nullable=False),
        sa.Column("extra", sa.JSON(), nullable=False),
        sa.Column("ts", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("day", _string_type(), nullable=False),
        sa.Column("project", _string_type(), nullable=False),
        sa.Column("model", _string_type(), nullable=False),
        sa.Column("task", _string_type(), nullable=False, server_default=""),
        sa.Column("novel_id", _string_type(), nullable=False, server_default=""),
        sa.Column("chapter_serial", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("job_id", _string_type(), nullable=False, server_default=""),
        sa.Column("status", _string_type(), nullable=False, server_default="pending"),
        sa.Column("latency_ms", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("prompt_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("output_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("thought_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("total_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("reserved_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error_class", _string_type(), nullable=False, server_default=""),
        sa.Column("provider_request_id", _string_type(), nullable=False, server_default=""),
    )
    op.create_index("ix_llm_requests_ts", "llm_requests", ["ts"])
    op.create_index("ix_llm_requests_bucket", "llm_requests", ["day", "project", "model"])


def downgrade() -> None:
    op.drop_index("ix_llm_requests_bucket", table_name="llm_requests")
    op.drop_index("ix_llm_requests_ts", table_name="llm_requests")
    op.drop_table("llm_requests")
    op.drop_table("llm_quota_daily")
