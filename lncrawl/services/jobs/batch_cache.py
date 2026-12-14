"""The answered batches of one glossary job, stored one row per batch.

A partial run keeps them so a replay pays only for the batches that never
answered. They are paid work, so they stay out of `Job.extra`: a job reply, a
job list or a page refresh never carries them.
"""

from typing import Any, Dict

import sqlmodel as sq

from ...context import ctx
from ...dao import GlossaryBatchCache


def load(job_id: str) -> Dict[str, Dict[str, Any]]:
    """Every cached batch of a job, by prompt hash. Nothing else to bound it:
    a job can only ever cache the prompts it sent itself."""
    with ctx.db.session() as sess:
        rows = sess.exec(
            sq.select(GlossaryBatchCache).where(sq.col(GlossaryBatchCache.job_id) == job_id)
        ).all()
    return {row.cache_key: dict(row.payload or {}) for row in rows}


def save(job_id: str, cache_key: str, payload: Dict[str, Any]) -> None:
    """Store one answered batch. A repeat of the same prompt replaces its row."""
    with ctx.db.session() as sess:
        row = sess.exec(
            sq.select(GlossaryBatchCache).where(
                sq.col(GlossaryBatchCache.job_id) == job_id,
                sq.col(GlossaryBatchCache.cache_key) == cache_key,
            )
        ).first()
        if row is None:
            sess.add(GlossaryBatchCache(job_id=job_id, cache_key=cache_key, payload=payload))
        else:
            row.payload = payload
            sess.add(row)
        sess.commit()


def import_batches(job_id: str, batches: Dict[str, Any]) -> None:
    """Move batches that an older job kept in its extra into the table."""
    for key, parsed in (batches or {}).items():
        if isinstance(parsed, dict):
            save(job_id, str(key), parsed)


def copy(source_id: str, target_id: str) -> None:
    """Give a replayed job the paid batches of the job it repeats."""
    for key, payload in load(source_id).items():
        save(target_id, key, payload)


def clear(job_id: str) -> None:
    """Forget every batch of a job, after a run that needs no replay."""
    with ctx.db.session() as sess:
        sess.exec(sq.delete(GlossaryBatchCache).where(sq.col(GlossaryBatchCache.job_id) == job_id))
        sess.commit()
