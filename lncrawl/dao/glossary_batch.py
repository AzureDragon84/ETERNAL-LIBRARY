from typing import Any, Dict

import sqlmodel as sa

from ..utils.time_utils import current_timestamp


class GlossaryBatchCache(sa.SQLModel, table=True):
    """One answered glossary batch of one job.

    A partial build keeps these rows so a replay pays only for the batches that
    never answered. They are paid work and can reach a megabyte, so they live
    here and never in the job row or its API replies. Each row belongs to its
    job: every path that deletes a job deletes them with it.
    """

    __tablename__ = "glossary_batch_cache"  # type: ignore

    job_id: str = sa.Field(
        foreign_key="jobs.id",
        ondelete="CASCADE",
        primary_key=True,
        description="The glossary job that paid for this batch",
    )
    cache_key: str = sa.Field(
        primary_key=True,
        max_length=64,
        description="sha256 of the prompt, so a replay finds the same batch",
    )
    payload: Dict[str, Any] = sa.Field(
        default_factory=dict,
        sa_type=sa.JSON,
        description="The parsed terms the model approved or rejected",
    )
    created_at: int = sa.Field(default_factory=current_timestamp, sa_type=sa.BigInteger)
