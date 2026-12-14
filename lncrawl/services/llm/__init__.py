"""LLM service facade: key store, quota pool, ledger, model catalog and the offline fake backend."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from functools import cached_property
import logging
import time
from typing import Any, Dict, Optional, Tuple

from ...context import ctx
from . import models
from .fake import generate as fake_generate
from .gemini import ChatResult, LLMError, RateLimitedError as RateLimitedError, generate
from .keys import KeyStore, mask
from .ledger import LEDGER_WINDOWS, Ledger
from .pool import KeyPool, TaskLimits, pacific_today
from .slots import RequestSlots
from .translate import ChunkCache, split_paragraphs  # noqa: F401  (re-exported for the smoke command)

logger = logging.getLogger(__name__)


def _empty_bucket(project: str, model: str, limits: Optional[TaskLimits]) -> Dict[str, Any]:
    return {
        "project": project,
        "model": model,
        "tasks": [],
        "requests": 0,
        "prompt_tokens": 0,
        "output_tokens": 0,
        "total_tokens": 0,
        "errors": 0,
        "p95_latency_ms": None,
        "rpm": {"used": 0, "cap": limits.rpm if limits else 0},
        "tpm": {"used": 0, "cap": limits.tpm if limits else 0},
        "rpd": {"used": 0, "cap": limits.rpd if limits else 0},
        "cooldown_seconds": 0,
    }


class LLMService:
    def __init__(self) -> None:
        # One slot queue per service; `ctx.llm` is one cached instance, so every
        # handler shares it. A soft restart builds a new one with clean counters.
        self._slots = RequestSlots()

    @cached_property
    def store(self) -> KeyStore:
        return KeyStore(ctx.config.app.app_dir / "llm" / "keys.json")

    @cached_property
    def cache(self) -> ChunkCache:
        return ChunkCache()

    @cached_property
    def ledger_store(self) -> Ledger:
        return Ledger()

    @cached_property
    def pool(self) -> KeyPool:
        return KeyPool(
            self.store,
            self.limits,
            ledger=self.ledger_store,
            model_limits_for=self.model_limits,
            slots=self._slots,
            capacity_for=self.workers,
        )

    # ------------------------------------------------------------------ #
    @property
    def is_fake(self) -> bool:
        return ctx.config.translator.provider == "fake"

    def workers(self, limit: Optional[int] = None) -> int:
        """Concurrent model requests: the setting, capped by the projects.

        Every project is one quota unit, so more workers than projects only
        makes requests queue inside the pool. `limit` caps the value further
        (for example, the number of batches a build has).
        """
        configured = max(1, int(ctx.config.translator.llm_workers))
        if self.is_fake:
            total = configured
        else:
            try:
                total = max(1, len(self.store.projects()))
            except Exception:
                total = configured
        value = min(configured, total)
        if limit is not None:
            value = min(value, max(1, int(limit)))
        return max(1, value)

    def limits(self, task: str) -> TaskLimits:
        """Per-project limits for the model selected for this task.

        A configured rpm/tpm/rpd of 0 means "use the catalog cap × the safe
        factor". TPM is deliberately per project: there is no pooled 2.25M
        bucket, and the pool reserves each request against one project.
        """
        cfg = ctx.config.translator
        summary = task == "summary"
        model = cfg.summary_model if summary else cfg.model
        spec = models.require(model)
        base = models.safe_caps(
            spec,
            cfg.quota_rpm_factor,
            cfg.quota_tpm_factor,
            cfg.quota_rpd_factor,
        )
        rpm = cfg.summary_rpm if summary else cfg.rpm
        tpm = cfg.summary_tpm if summary else cfg.tpm
        rpd = cfg.summary_rpd if summary else cfg.rpd
        output = cfg.summary_max_output_tokens if summary else cfg.max_output_tokens
        return TaskLimits(
            model=model,
            rpm=rpm or base["rpm"],
            tpm=tpm or base["tpm"],
            rpd=rpd or base["rpd"],
            max_output_tokens=max(256, min(output, spec.max_output)),
            temperature=cfg.temperature,
            timeout=cfg.request_timeout,
        )

    def model_limits(self, model: str) -> TaskLimits:
        """Catalog caps for a model chosen by a job or the calculator."""
        cfg = ctx.config.translator
        spec = models.require(model)
        caps = models.safe_caps(
            spec,
            cfg.quota_rpm_factor,
            cfg.quota_tpm_factor,
            cfg.quota_rpd_factor,
        )
        return TaskLimits(
            model=model,
            rpm=caps["rpm"],
            tpm=caps["tpm"],
            rpd=caps["rpd"],
            max_output_tokens=max(256, min(cfg.max_output_tokens, spec.max_output)),
            temperature=cfg.temperature,
            timeout=cfg.request_timeout,
        )

    def in_flight(self) -> Dict[str, Any]:
        """Read-only count of the model requests that are running now."""
        return self._slots.snapshot()

    def generate(
        self,
        task: str,
        system: str,
        prompt: str,
        *,
        max_tokens: Optional[int] = None,
        temperature: Optional[float] = None,
        signal=None,
        novel_id: str = "",
        chapter_serial: int = 0,
        job_id: str = "",
        reserve_tokens: Optional[int] = None,
        model: Optional[str] = None,
        max_wait: Optional[float] = None,
        timeout: Optional[float] = None,
    ) -> ChatResult:
        limits = self.limits(task)
        chosen_model = (model or "").strip() or limits.model
        if self.is_fake:
            return fake_generate(
                task,
                system,
                prompt,
                model=f"fake-{chosen_model}",
                max_tokens=max_tokens or limits.max_output_tokens,
            )
        # The pool takes one shared slot per send. Waiting for a quota window
        # happens without a slot, so a stalled request cannot block the queue.
        return self.pool.generate(
            task,
            system,
            prompt,
            max_tokens=max_tokens,
            temperature=temperature,
            signal=signal,
            novel_id=novel_id,
            chapter_serial=chapter_serial,
            job_id=job_id,
            reserve_tokens=reserve_tokens,
            model=model,
            max_wait=max_wait,
            timeout=timeout,
        )

    # ------------------------------------------------------------------ #
    def ledger_report(self, window: str = "day") -> Dict[str, Any]:
        """Live meters plus the requested history window, per `(project, model)`."""
        window = window if window in LEDGER_WINDOWS else "day"
        today = pacific_today()
        now = time.time()

        buckets: Dict[Tuple[str, str], Dict[str, Any]] = {}
        try:
            for row in self.pool.buckets():
                buckets[(row["project"], row["model"])] = _empty_bucket(
                    row["project"], row["model"], self.pool.caps(row["model"])
                ) | {
                    "tasks": row["tasks"],
                    "rpm": {
                        "used": row["requests_last_minute"],
                        "cap": row["rpm"],
                    },
                    "tpm": {"used": row["tokens_last_minute"], "cap": row["tpm"]},
                    "rpd": {"used": row["used_today"], "cap": row["rpd"]},
                    "cooldown_seconds": row["cooldown_seconds"],
                }
        except Exception:
            logger.debug("Could not read the live quota pool", exc_info=True)

        history: Dict[Tuple[str, str], Dict[str, Any]] = {}
        recent: list = []
        try:
            if window in ("minute", "hour"):
                span = 60 if window == "minute" else 3_600
                history = self.ledger_store.aggregate_since(int(now * 1000) - span * 1000)
            elif window == "week":
                start = pacific_today(datetime.now(timezone.utc) - timedelta(days=6))
                history = self.ledger_store.aggregate_days(start)
            else:
                history = self.ledger_store.aggregate_days(today)
            recent = self.ledger_store.recent(40)
        except Exception:
            logger.debug("Could not read the LLM ledger", exc_info=True)

        for key, values in history.items():
            bucket = buckets.get(key)
            if bucket is None:
                limits = None
                try:
                    limits = self.pool.caps(key[1])
                except Exception:
                    pass
                bucket = _empty_bucket(key[0], key[1], limits)
                buckets[key] = bucket
            for field in (
                "requests",
                "prompt_tokens",
                "output_tokens",
                "total_tokens",
                "errors",
            ):
                bucket[field] = values[field]
            if values.get("p95_latency_ms") is not None:
                bucket["p95_latency_ms"] = values["p95_latency_ms"]

        rows = list(buckets.values())
        projects = sorted({row["project"] for row in rows})
        return {
            "day": today,
            "window": window,
            "projects": projects,
            "buckets": rows,
            "aggregate": {
                "projects": len(projects),
                "models": sorted({row["model"] for row in rows}),
                "rpm": {
                    "used": sum(row["rpm"]["used"] for row in rows),
                    "cap": sum(row["rpm"]["cap"] for row in rows),
                    "note": "sum of per-project caps",
                },
                "tpm": {
                    "used": sum(row["tpm"]["used"] for row in rows),
                    "cap": sum(row["tpm"]["cap"] for row in rows),
                    "note": "sum of per-project ceilings; TPM is never pooled",
                },
                "rpd": {
                    "used": sum(row["rpd"]["used"] for row in rows),
                    "cap": sum(row["rpd"]["cap"] for row in rows),
                    "note": "sum of per-project caps",
                },
                "total_tokens": sum(row["total_tokens"] for row in rows),
                "errors": sum(row["errors"] for row in rows),
            },
            "recent": recent,
        }

    # ------------------------------------------------------------------ #
    def reload(self) -> None:
        self.pool.reload()

    def test(self, name: str) -> Dict[str, Any]:
        entry = self.store.find(name)
        if not entry:
            raise LLMError(f"No key named {name!r}")
        limits = self.limits("translate")
        if self.is_fake:
            result = fake_generate(
                "test",
                "You are a connectivity test.",
                "Reply with OK",
                model=f"fake-{limits.model}",
            )
            return {
                "ok": True,
                "fake": True,
                "key": entry["name"],
                "model": result.model,
                "text": "OK",
            }
        result = generate(
            entry["key"],
            limits.model,
            "You are a connectivity test. Reply with exactly: OK",
            "Reply with exactly: OK",
            max_tokens=8,
            temperature=0.0,
            timeout=min(60.0, limits.timeout),
        )
        return {
            "ok": True,
            "fake": False,
            "key": entry["name"],
            "model": result.model,
            "text": result.text[:40],
            "tokens": result.total_tokens,
        }

    def status(self) -> Dict[str, Any]:
        model_error = None
        units: list = []
        limits: Dict[str, Any] = {}
        try:
            limits = {
                task: {
                    "model": self.limits(task).model,
                    "rpm": self.limits(task).rpm,
                    "tpm": self.limits(task).tpm,
                    "rpd": self.limits(task).rpd,
                    "max_output_tokens": self.limits(task).max_output_tokens,
                }
                for task in ("translate", "summary")
            }
            if not self.is_fake:
                units = self.pool.snapshot()
        except ValueError as error:
            model_error = str(error)
        projects = self.store.projects()
        return {
            "provider": "fake" if self.is_fake else "gemini",
            "files": str(self.store.path),
            "keys": self.store.list(),
            "projects": projects,
            "workers": {
                "configured": int(ctx.config.translator.llm_workers),
                "active": self.workers(),
                "projects": len(projects),
            },
            "units": units,
            "limits": limits,
            "models": [row["id"] for row in models.catalog()],
            "selected": {
                "translate": ctx.config.translator.model,
                "summary": ctx.config.translator.summary_model,
            },
            "model_error": model_error,
        }

    def mask(self, key: str) -> str:
        return mask(key)

    def close(self) -> None:
        pass
