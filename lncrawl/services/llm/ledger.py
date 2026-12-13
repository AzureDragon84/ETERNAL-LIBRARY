"""Persistent quota ledger for the LLM pool.

The pool keeps the rolling 60 s windows in memory; this module is the durable
half of `PLAN_LLM.md`'s ledger. `LLMQuotaDaily` survives restarts and is the
RPD source of truth; `LLMRequest` is appended at dispatch and reconciled with
the provider's `usageMetadata`, so a crash mid-request loses at most the
in-flight reservation, and a restart rebuilds RPM/TPM from the last minute of
rows.

`day` is always `America/Los_Angeles`: nothing resets on a timer, the key is
derived per request.
"""

from __future__ import annotations

from collections import defaultdict
import math
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

import sqlmodel as sq

from ...dao.llm import LLMQuotaDaily, LLMRequest

Bucket = Tuple[str, str]

LEDGER_WINDOWS: Tuple[str, ...] = ("minute", "hour", "day", "week")


def now_ms() -> int:
    return int(time.time() * 1000)


def p95(values: List[int]) -> Optional[int]:
    if not values:
        return None
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, math.ceil(0.95 * len(ordered)) - 1))
    return int(ordered[index])


class Ledger:
    """Database-backed daily counters and request log.

    `session_factory` exists so the offline smoke test can point at a temporary
    SQLite file; production uses `ctx.db.session()`.
    """

    def __init__(self, session_factory: Optional[Callable[[], Any]] = None) -> None:
        self._session_factory = session_factory
        # SQLite has one writer; serialising writes here avoids "database is
        # locked" under parallel chapter translation.
        self._write_lock = threading.Lock()

    def _session(self):
        if self._session_factory is not None:
            return self._session_factory()
        from ...context import ctx

        return ctx.db.session()

    # ------------------------------------------------------------------ #
    #                            Daily counters                          #
    # ------------------------------------------------------------------ #
    def day_requests(self, day: str, project: str, model: str) -> int:
        with self._session() as sess:
            value = sess.exec(
                sq.select(LLMQuotaDaily.requests).where(
                    LLMQuotaDaily.day == day,
                    LLMQuotaDaily.project == project,
                    LLMQuotaDaily.model == model,
                )
            ).first()
        return int(value or 0)

    def daily_rows(self, since_day: str) -> List[LLMQuotaDaily]:
        with self._session() as sess:
            return list(
                sess.exec(
                    sq.select(LLMQuotaDaily)
                    .where(LLMQuotaDaily.day >= since_day)
                    .order_by(LLMQuotaDaily.day)
                ).all()
            )

    @staticmethod
    def _daily(sess, day: str, project: str, model: str) -> LLMQuotaDaily:
        row = sess.exec(
            sq.select(LLMQuotaDaily).where(
                LLMQuotaDaily.day == day,
                LLMQuotaDaily.project == project,
                LLMQuotaDaily.model == model,
            )
        ).first()
        if row is None:
            row = LLMQuotaDaily(day=day, project=project, model=model)
            sess.add(row)
        return row

    # ------------------------------------------------------------------ #
    #                            Request log                             #
    # ------------------------------------------------------------------ #
    def start(
        self,
        *,
        day: str,
        project: str,
        model: str,
        task: str,
        reserved_tokens: int,
        novel_id: str = "",
        chapter_serial: int = 0,
        job_id: str = "",
    ) -> str:
        """Append a pending row and count the request before it is sent."""
        with self._write_lock, self._session() as sess:
            row = LLMRequest(
                ts=now_ms(),
                day=day,
                project=project,
                model=model,
                task=task,
                status="pending",
                reserved_tokens=max(0, int(reserved_tokens)),
                novel_id=novel_id or "",
                chapter_serial=int(chapter_serial or 0),
                job_id=job_id or "",
            )
            sess.add(row)
            self._daily(sess, day, project, model).requests += 1
            sess.commit()
            return row.id

    def finish(
        self,
        request_id: str,
        *,
        day: str,
        project: str,
        model: str,
        prompt_tokens: int,
        output_tokens: int,
        total_tokens: int,
        latency_ms: int,
        thought_tokens: int = 0,
        provider_request_id: str = "",
    ) -> None:
        """Replace the reservation with the provider's actual usage."""
        if not request_id:
            return
        with self._write_lock, self._session() as sess:
            row = sess.get(LLMRequest, request_id)
            if row is not None:
                row.status = "ok"
                row.prompt_tokens = max(0, int(prompt_tokens))
                row.output_tokens = max(0, int(output_tokens))
                row.thought_tokens = max(0, int(thought_tokens))
                row.total_tokens = max(0, int(total_tokens))
                row.latency_ms = max(0, int(latency_ms))
                row.provider_request_id = provider_request_id or ""
            daily = self._daily(sess, day, project, model)
            daily.prompt_tokens += max(0, int(prompt_tokens))
            daily.output_tokens += max(0, int(output_tokens))
            daily.total_tokens += max(0, int(total_tokens))
            sess.commit()

    def fail(
        self,
        request_id: str,
        *,
        day: str,
        project: str,
        model: str,
        error_class: str,
        latency_ms: int = 0,
    ) -> None:
        """Close a request without recording tokens; the reservation is refunded."""
        if not request_id:
            return
        with self._write_lock, self._session() as sess:
            row = sess.get(LLMRequest, request_id)
            if row is not None:
                row.status = "error"
                row.error_class = error_class or ""
                row.latency_ms = max(0, int(latency_ms))
                row.total_tokens = 0
            self._daily(sess, day, project, model).errors += 1
            sess.commit()

    # ------------------------------------------------------------------ #
    #                              Reads                                 #
    # ------------------------------------------------------------------ #
    def window_rows(
        self, project: str, model: str, since_ms: int
    ) -> List[Tuple[int, int, int, str]]:
        """`(ts, reserved, total, status)` rows for the rolling-minute rebuild."""
        with self._session() as sess:
            rows = sess.exec(
                sq.select(
                    LLMRequest.ts,
                    LLMRequest.reserved_tokens,
                    LLMRequest.total_tokens,
                    LLMRequest.status,
                ).where(
                    LLMRequest.project == project,
                    LLMRequest.model == model,
                    LLMRequest.ts >= since_ms,
                )
            ).all()
        return [
            (int(row[0] or 0), int(row[1] or 0), int(row[2] or 0), str(row[3] or ""))
            for row in rows
        ]

    def aggregate_since(self, since_ms: int) -> Dict[Bucket, Dict[str, Any]]:
        with self._session() as sess:
            rows = sess.exec(
                # sqlmodel's stubs type `select` only up to two entities, but
                # this is a plain seven-column SQLAlchemy select.
                sq.select(  # type: ignore[call-overload]
                    LLMRequest.project,
                    LLMRequest.model,
                    LLMRequest.prompt_tokens,
                    LLMRequest.output_tokens,
                    LLMRequest.total_tokens,
                    LLMRequest.latency_ms,
                    LLMRequest.status,
                ).where(LLMRequest.ts >= since_ms)
            ).all()

        totals: Dict[Bucket, Dict[str, Any]] = {}
        latencies: Dict[Bucket, List[int]] = defaultdict(list)
        for project, model, prompt, output, total, latency, status in rows:
            item = totals.setdefault(
                (project, model),
                {
                    "requests": 0,
                    "prompt_tokens": 0,
                    "output_tokens": 0,
                    "total_tokens": 0,
                    "errors": 0,
                    "p95_latency_ms": None,
                },
            )
            item["requests"] += 1
            if status == "ok":
                item["prompt_tokens"] += int(prompt or 0)
                item["output_tokens"] += int(output or 0)
                item["total_tokens"] += int(total or 0)
            elif status == "error":
                item["errors"] += 1
            if latency:
                latencies[(project, model)].append(int(latency))
        for bucket, values in latencies.items():
            totals[bucket]["p95_latency_ms"] = p95(values)
        return totals

    def aggregate_days(self, since_day: str) -> Dict[Bucket, Dict[str, Any]]:
        totals: Dict[Bucket, Dict[str, Any]] = {}
        for row in self.daily_rows(since_day):
            item = totals.setdefault(
                (row.project, row.model),
                {
                    "requests": 0,
                    "prompt_tokens": 0,
                    "output_tokens": 0,
                    "total_tokens": 0,
                    "errors": 0,
                    "p95_latency_ms": None,
                },
            )
            item["requests"] += int(row.requests or 0)
            item["prompt_tokens"] += int(row.prompt_tokens or 0)
            item["output_tokens"] += int(row.output_tokens or 0)
            item["total_tokens"] += int(row.total_tokens or 0)
            item["errors"] += int(row.errors or 0)
        return totals

    def recent(self, limit: int = 40) -> List[Dict[str, Any]]:
        with self._session() as sess:
            rows = sess.exec(
                sq.select(LLMRequest).order_by(sq.desc(sq.col(LLMRequest.ts))).limit(max(1, limit))
            ).all()
        return [
            {
                "ts": row.ts,
                "day": row.day,
                "project": row.project,
                "model": row.model,
                "task": row.task,
                "novel_id": row.novel_id,
                "chapter_serial": row.chapter_serial,
                "job_id": row.job_id,
                "status": row.status,
                "latency_ms": row.latency_ms,
                "prompt_tokens": row.prompt_tokens,
                "output_tokens": row.output_tokens,
                "thought_tokens": row.thought_tokens,
                "total_tokens": row.total_tokens,
                "reserved_tokens": row.reserved_tokens,
                "error_class": row.error_class,
            }
            for row in rows
        ]

    # ------------------------------------------------------------------ #
    #                            Maintenance                             #
    # ------------------------------------------------------------------ #
    def recover(self, stale_ms: int = 600_000) -> int:
        """Close pending rows left behind by a process that died mid-request."""
        cutoff = now_ms() - max(1_000, stale_ms)
        with self._write_lock, self._session() as sess:
            rows = sess.exec(
                sq.select(LLMRequest).where(
                    LLMRequest.status == "pending",
                    LLMRequest.ts < cutoff,
                )
            ).all()
            for row in rows:
                row.status = "error"
                row.error_class = "abandoned"
                row.total_tokens = 0
            sess.commit()
            return len(rows)

    def prune(self, days: int = 90) -> int:
        """Request rows are append-only for 90 days; daily rows are kept."""
        cutoff = now_ms() - max(1, days) * 86_400_000
        with self._write_lock, self._session() as sess:
            result = sess.exec(sq.delete(LLMRequest).where(sq.col(LLMRequest.ts) < cutoff))
            sess.commit()
            return int(getattr(result, "rowcount", 0) or 0)
