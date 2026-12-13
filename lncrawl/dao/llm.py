"""LLM quota ledger tables.

`LLMQuotaDaily` is the persistent per-day counter (the RPD source of truth);
`LLMRequest` is the append-only request log that also rebuilds the rolling
RPM/TPM windows after a restart. Both are keyed by `(project, model)`, because
Gemini quota is per GCP project per model.
"""

import sqlmodel as sa

from ._base import BaseTable


class LLMQuotaDaily(BaseTable, table=True):
    __tablename__ = "llm_quota_daily"  # type: ignore
    __table_args__ = (sa.UniqueConstraint("day", "project", "model", name="uq_llm_quota_daily"),)

    day: str = sa.Field(description="Pacific calendar day, YYYY-MM-DD")
    project: str = sa.Field(description="GCP project label from the key store")
    model: str = sa.Field(description="Model id, e.g. gemini-3.1-flash-lite")
    requests: int = sa.Field(default=0, description="Requests sent, including failures")
    prompt_tokens: int = sa.Field(default=0)
    output_tokens: int = sa.Field(default=0, description="Candidates plus thinking tokens")
    total_tokens: int = sa.Field(default=0)
    errors: int = sa.Field(default=0, description="Requests that ended in an error")


class LLMRequest(BaseTable, table=True):
    __tablename__ = "llm_requests"  # type: ignore
    __table_args__ = (
        sa.Index("ix_llm_requests_ts", "ts"),
        sa.Index("ix_llm_requests_bucket", "day", "project", "model"),
    )

    ts: int = sa.Field(
        default=0,
        sa_type=sa.BigInteger,
        description="Dispatch time, epoch milliseconds",
    )
    day: str = sa.Field(description="Pacific calendar day, YYYY-MM-DD")
    project: str = sa.Field()
    model: str = sa.Field()
    task: str = sa.Field(default="", description="'translate', 'summary', 'test', ...")
    novel_id: str = sa.Field(default="")
    chapter_serial: int = sa.Field(default=0)
    job_id: str = sa.Field(default="")
    status: str = sa.Field(
        default="pending",
        description="pending until reconciled: ok, error, abandoned",
    )
    latency_ms: int = sa.Field(default=0)
    prompt_tokens: int = sa.Field(default=0)
    output_tokens: int = sa.Field(default=0)
    thought_tokens: int = sa.Field(default=0)
    total_tokens: int = sa.Field(default=0)
    reserved_tokens: int = sa.Field(default=0, description="Booked against TPM before the call")
    error_class: str = sa.Field(default="")
    provider_request_id: str = sa.Field(default="")
