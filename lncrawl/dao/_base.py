from typing import Any, Dict, List, Sequence, Set

from sqlalchemy import event, inspect, select
from sqlalchemy.orm import Session
import sqlmodel as sa

from ..exceptions import LNException
from ..utils.id_tools import generate_id
from ..utils.time_utils import current_timestamp


class BaseTable(sa.SQLModel):
    id: str = sa.Field(
        default_factory=generate_id,
        primary_key=True,
        description="Short id (6 chars, Crockford base32)",
    )
    created_at: int = sa.Field(index=True, default_factory=current_timestamp, sa_type=sa.BigInteger)
    updated_at: int = sa.Field(index=True, default_factory=current_timestamp, sa_type=sa.BigInteger)
    extra: Dict[str, Any] = sa.Field(
        default_factory=dict,
        sa_type=sa.JSON,
        description="Additional metadata",
    )


@event.listens_for(BaseTable, "before_update", propagate=True)
def auto_update_timestamp(mapper, connection, target: BaseTable):
    target.updated_at = current_timestamp()


# A generated id is 6 Crockford base32 chars (~1e9 values) to keep it short.
# A collision is rare, but a long crawl adds enough rows to meet one, and a raw
# IntegrityError fails the whole job with an opaque 500. One indexed SELECT per
# batch finds the rows that collide; each is re-keyed with a bounded retry, and
# a generator that keeps repeating a taken id fails with one readable error.
# ORM inserts reach this through `before_flush`; bulk `insert()` statements
# bypass that event, so their callers pass the rows to `assign_ids` first.
_ID_TRIES = 8
# SQLite binds each IN member as a variable, and older builds stop at 999.
_ID_CHUNK = 500


def _fresh_id(session: Session, id_col: Any, taken: Set[str], seen: Set[str]) -> str:
    for _ in range(_ID_TRIES):
        candidate = generate_id()
        if candidate in taken or candidate in seen:
            continue
        # A re-key is rare, so one point lookup is cheaper than a second batch
        # scan and keeps the retry from choosing a row the first scan missed.
        exists = (
            session.connection().execute(select(id_col).where(id_col == candidate).limit(1)).first()
        )
        if exists is None:
            return candidate
    raise LNException(f"Could not allocate a unique 6-char id after {_ID_TRIES} attempts")


def assign_ids(session: Session, rows: Sequence[BaseTable]) -> None:
    """Give each row an id that is free in its table and in this batch.

    All rows must be the same model; the caller has already grouped them by table.
    """
    if not rows:
        return
    id_col = inspect(type(rows[0])).local_table.c["id"]
    ids = [row.id for row in rows]
    taken: Set[str] = set()
    for start in range(0, len(ids), _ID_CHUNK):
        chunk = ids[start : start + _ID_CHUNK]
        taken.update(
            session.connection().execute(select(id_col).where(id_col.in_(chunk))).scalars()
        )

    seen: Set[str] = set()
    for row in rows:
        if row.id in taken or row.id in seen:
            row.id = _fresh_id(session, id_col, taken, seen)
        seen.add(row.id)


@event.listens_for(Session, "before_flush")
def assign_unique_ids(session: Session, flush_context: Any, instances: Any) -> None:
    """Re-key new ORM rows whose generated id already exists in their table.

    Runs before the INSERT rather than on its IntegrityError, so no transaction
    has to be rolled back. A second row added in the same flush is caught too.
    Two processes inserting the same fresh id at once can still collide; that
    race is what the unique constraint is for and is not retried here.
    """
    pending: Dict[type, List[BaseTable]] = {}
    for obj in session.new:
        if isinstance(obj, BaseTable):
            pending.setdefault(type(obj), []).append(obj)
    for rows in pending.values():
        assign_ids(session, rows)
