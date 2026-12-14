"""Multi-key quota pool, bucketed per `(project, model)`.

One GCP project is one quota unit per model: every key in a project shares that
project's RPM/TPM/RPD, and translation plus summaries on the same model share
one bucket. TPM is never pooled across projects — a request reserves tokens
against exactly one project, then reconciles the reservation with the
provider's `usageMetadata` after the call.

Reservation happens under one lock, so eight workers cannot jointly overspend a
project's minute; a 429 cools only the offending `(project, model)` and the
work moves to another project. Waiting happens inside the pool and honours the
job's stop signal. The durable ledger (daily RPD + request log) lives in
`ledger.py`.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import logging
import math
import threading
import time
from typing import Any, Callable, Deque, Dict, List, Optional, Set, Tuple

try:
    from zoneinfo import ZoneInfo

    _PACIFIC = ZoneInfo("America/Los_Angeles")
except Exception:  # pragma: no cover - old Python / missing tzdata
    _PACIFIC = timezone(timedelta(hours=-8))

from ...exceptions import AbortedException
from .gemini import (
    AuthError,
    ChatResult,
    LLMError,
    ModelError,
    ProviderError,
    QuotaError,
    RateLimitedError,
    RequestError,
    estimate_tokens,
    generate as gemini_generate,
)
from .keys import KeyStore, mask, until_epoch
from .ledger import Ledger
from .slots import SlotTimeout

logger = logging.getLogger(__name__)

_WINDOW = 60.0
_POLL = 1.0
_MAX_WAIT = 900.0
# A wait this long is an exhausted daily quota, not a minute window: report it
# with the reset time instead of pretending the next slot is imminent.
_LONG_WAIT = 600.0
# Give up only after many rounds of refusals. With 12 projects, 60 refusals is
# five rounds over every key, each one after the wait Google asked for. A slower
# cap is already stopped by the wait budget below.
_MAX_QUOTA_HITS = 60
# Reserve above the estimate so a bad token count cannot overshoot the minute.
_RESERVE_FACTOR = 1.15
_MODEL_TASKS = ("translate", "summary")


def _human_wait(seconds: float) -> str:
    if seconds >= 3600:
        hours = int(seconds // 3600)
        minutes = int((seconds % 3600) // 60)
        return f"{hours}h {minutes}m" if minutes else f"{hours}h"
    if seconds >= 90:
        return f"{seconds / 60:.0f}m"
    return f"{seconds:.0f}s"


def _next_reset(now: Optional[datetime] = None) -> datetime:
    """The Pacific midnight when the daily quotas reset."""
    moment = now or datetime.now(_PACIFIC)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    local = moment.astimezone(_PACIFIC)
    return (local + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)


def _quota_reset_seconds(now: Optional[datetime] = None) -> float:
    """Seconds until the Pacific day rolls over, when daily quotas reset."""
    moment = now or datetime.now(_PACIFIC)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    local = moment.astimezone(_PACIFIC)
    return max(0.0, (_next_reset(local) - local).total_seconds())


def _quota_message(model: str) -> str:
    return (
        f"Daily quota for {model} is exhausted; it resets in about "
        f"{_human_wait(_quota_reset_seconds())}."
    )


def _timeout_message(seconds: float) -> str:
    return f"The LLM provider did not answer within {seconds:g}s; the request was cancelled."


def pacific_today(now: Optional[datetime] = None) -> str:
    """The Pacific calendar day a request belongs to."""
    moment = now or datetime.now(_PACIFIC)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(_PACIFIC).strftime("%Y-%m-%d")


@dataclass(frozen=True)
class TaskLimits:
    model: str
    rpm: int
    tpm: int
    rpd: int
    max_output_tokens: int
    temperature: float
    timeout: float

    @property
    def safe(self) -> "TaskLimits":
        return TaskLimits(
            model=self.model,
            rpm=max(1, int(self.rpm)),
            tpm=max(1000, int(self.tpm)),
            rpd=max(1, int(self.rpd)),
            max_output_tokens=max(256, int(self.max_output_tokens)),
            temperature=float(self.temperature),
            timeout=float(self.timeout),
        )


@dataclass
class _Booking:
    """One in-flight reservation; `tokens` is replaced by the actual usage."""

    ts: float
    tokens: int


class _Bucket:
    """Rolling RPM/TPM window and daily count for one `(project, model)`."""

    def __init__(self, project: str, model: str, ledger: Optional[Ledger]) -> None:
        self.project = project
        self.model = model
        self.ledger = ledger
        self.day = pacific_today()
        self.day_requests = self._load_day()
        self.requests: Deque[float] = deque()
        self.tokens: Deque[_Booking] = deque()
        self.cooldown_until = 0.0

    # ------------------------------------------------------------------ #
    def _load_day(self) -> int:
        if self.ledger is None:
            return 0
        try:
            return self.ledger.day_requests(self.day, self.project, self.model)
        except Exception:
            logger.debug("Could not read the LLM daily ledger", exc_info=True)
            return 0

    def restore(self, rows: List[Tuple[int, int, int, str]], current_ms: int) -> None:
        """Rebuild the rolling minute from `llm_requests` after a restart."""
        now = time.monotonic()
        for ts_ms, reserved, total, status in rows:
            age = max(0.0, (current_ms - int(ts_ms)) / 1000.0)
            if age >= _WINDOW:
                continue
            stamp = now - age
            self.requests.append(stamp)
            if status == "ok":
                size = int(total or reserved)
            elif status == "pending":
                size = int(reserved)
            else:
                size = 0
            if size > 0:
                self.tokens.append(_Booking(stamp, size))

    def _roll_day(self) -> None:
        today = pacific_today()
        if today != self.day:
            self.day = today
            self.day_requests = self._load_day()

    def _prune(self, now: float) -> None:
        while self.requests and now - self.requests[0] >= _WINDOW:
            self.requests.popleft()
        while self.tokens and now - self.tokens[0].ts >= _WINDOW:
            self.tokens.popleft()

    def day_count(self) -> int:
        self._roll_day()
        return self.day_requests

    # ------------------------------------------------------------------ #
    def wait_seconds(self, limits: TaskLimits, tokens: int, now: float) -> float:
        self._roll_day()
        self._prune(now)
        if self.cooldown_until > now:
            return self.cooldown_until - now
        if self.day_requests >= limits.rpd:
            return math.inf
        if tokens > limits.tpm:
            # This request can never fit one project's minute.
            return math.inf

        wait = 0.0
        if len(self.requests) >= limits.rpm:
            wait = max(wait, _WINDOW - (now - self.requests[0]))

        used = sum(booking.tokens for booking in self.tokens)
        if used + tokens > limits.tpm:
            freed = 0
            for booking in self.tokens:
                freed += booking.tokens
                wait = max(wait, _WINDOW - (now - booking.ts))
                if used - freed + tokens <= limits.tpm:
                    break
        return max(0.0, wait)

    def reserve(self, tokens: int, now: float) -> _Booking:
        self._roll_day()
        self.requests.append(now)
        booking = _Booking(now, max(0, int(tokens)))
        self.tokens.append(booking)
        self.day_requests += 1
        return booking

    def reconcile(self, booking: _Booking, actual_tokens: int) -> None:
        booking.tokens = max(0, int(actual_tokens))

    def refund(self, booking: _Booking) -> None:
        booking.tokens = 0

    def cool_down(self, seconds: float) -> None:
        self.cooldown_until = max(self.cooldown_until, time.monotonic() + max(1.0, seconds))


class _Unit:
    """One GCP project and the keys that belong to it."""

    def __init__(self, project: str, keys: List[Dict[str, str]]) -> None:
        self.project = project
        self.keys = keys
        self.buckets: Dict[str, _Bucket] = {}
        self.cursor = 0
        self.disable_at = {key["name"]: until_epoch(key.get("disabled_until")) for key in keys}

    def usable(
        self, bad: Set[str], paused: Dict[str, float], now: Optional[float] = None
    ) -> bool:
        moment = time.time() if now is None else now
        return any(
            key["name"] not in bad
            and self.disable_at.get(key["name"], 0.0) <= moment
            and paused.get(key["name"], 0.0) <= moment
            for key in self.keys
        )

    def next_key(self) -> Dict[str, str]:
        key = self.keys[self.cursor % len(self.keys)]
        self.cursor += 1
        return key


class KeyPool:
    def __init__(
        self,
        store: KeyStore,
        limits_for: Callable[[str], TaskLimits],
        ledger: Optional[Ledger] = None,
        sender: Optional[Callable[..., ChatResult]] = None,
        model_limits_for: Optional[Callable[[str], TaskLimits]] = None,
        slots: Optional[Any] = None,
        capacity_for: Optional[Callable[[], int]] = None,
    ) -> None:
        self.store = store
        # Shared request slots. A send holds one slot and nothing else does, so
        # waiting for a quota window never keeps a slot.
        self.slots = slots
        self.capacity_for = capacity_for
        self.limits_for = limits_for
        self.ledger = ledger
        self.sender = sender or gemini_generate
        self.model_limits_for = model_limits_for
        self.lock = threading.RLock()
        self._units: Optional[List[_Unit]] = None
        self._bad: Set[str] = set()
        # Keys of a project with no quota, with the time their pause ends.
        self._paused: Dict[str, float] = {}
        self._maintained = False
        # When to read the key file again for a project whose pause has ended.
        self._resume_at = 0.0
        # Round-robin position over the projects, so back-to-back requests do
        # not all land on the first project's quota.
        self._cursor = 0

    # ------------------------------------------------------------------ #
    def reload(self) -> None:
        with self.lock:
            self._units = None
    def _load_units(self) -> List[_Unit]:
        # Build under the lock: two workers racing here would each get their own
        # `_Unit`/`_Bucket` objects and jointly overspend the project's minute.
        with self.lock:
            if self._units is not None:
                return self._units
            groups: Dict[str, List[Dict[str, str]]] = {}
            for entry in self.store.raw():
                groups.setdefault(entry["project"], []).append(entry)
            self._units = [_Unit(project, keys) for project, keys in groups.items()]
            if not self._maintained and self.ledger is not None:
                self._maintained = True
                try:
                    self.ledger.recover()
                    self.ledger.prune()
                except Exception:
                    logger.debug("Could not maintain the LLM ledger", exc_info=True)
            return self._units

    def caps(self, model: str) -> TaskLimits:
        """Caps for one `(project, model)` bucket.

        Translation and summaries share a bucket when they share a model, so the
        effective limits are the tighter of the tasks' configured caps.
        """
        chosen: Optional[TaskLimits] = None
        for task in _MODEL_TASKS:
            limits = self.limits_for(task).safe
            if limits.model != model:
                continue
            if chosen is None:
                chosen = limits
            else:
                chosen = TaskLimits(
                    model=model,
                    rpm=min(chosen.rpm, limits.rpm),
                    tpm=min(chosen.tpm, limits.tpm),
                    rpd=min(chosen.rpd, limits.rpd),
                    max_output_tokens=chosen.max_output_tokens,
                    temperature=chosen.temperature,
                    timeout=chosen.timeout,
                )
        if chosen is not None:
            return chosen
        # A job may select a catalog model that neither task is configured for.
        if self.model_limits_for is not None:
            try:
                return self.model_limits_for(model).safe
            except Exception:
                logger.debug("Could not resolve caps for model %s", model, exc_info=True)
        return self.limits_for("translate").safe

    def _bucket(self, unit: _Unit, model: str) -> _Bucket:
        bucket = unit.buckets.get(model)
        if bucket is not None:
            return bucket
        bucket = _Bucket(unit.project, model, self.ledger)
        if self.ledger is not None:
            current = int(time.time() * 1000)
            try:
                rows = self.ledger.window_rows(unit.project, model, current - int(_WINDOW * 1000))
                bucket.restore(rows, current)
            except Exception:
                logger.debug("Could not restore the LLM rolling window", exc_info=True)
        unit.buckets[model] = bucket
        return bucket

    def _resume_due_projects(self) -> None:
        """Take back the keys whose quota pause has ended.

        A paused project answered with a zero per-region quota. The pause ends
        at the Pacific daily reset; the check runs at most once a minute so a
        request never pays for a key-file read it does not need.
        """
        now = time.time()
        if now < self._resume_at:
            return
        self._resume_at = now + 60.0
        with self.lock:
            self._paused = {name: at for name, at in self._paused.items() if at > now}
        try:
            resumed = self.store.enable_due()
        except Exception:
            logger.debug("Could not resume paused keys", exc_info=True)
            return
        if resumed:
            logger.info("llm keys resumed after the daily reset: %s", ", ".join(resumed))
            self.reload()

    def _pause_project(self, unit: _Unit, error: Exception) -> None:
        """Stop asking a project that answered with a zero quota.

        The pause is held here and saved in the key file, so neither the retry
        loop nor a restart asks the project again before the daily reset.
        """
        until = _next_reset()
        with self.lock:
            for key in unit.keys:
                self._paused[key["name"]] = until.timestamp()
        try:
            paused = self.store.disable_project(unit.project, until, str(error)[:160])
        except Exception:
            logger.debug("Could not save the pause of %s", unit.project, exc_info=True)
            return
        if paused:
            logger.warning(
                "llm project %s has no quota; %d key(s) paused until the Pacific reset: %s",
                unit.project,
                len(paused),
                error,
            )

    # ------------------------------------------------------------------ #
    def _slot_capacity(self) -> int:
        """How many requests may run at once, read at each send."""
        if self.capacity_for is None:
            return 1
        try:
            return max(1, int(self.capacity_for()))
        except Exception:
            logger.debug("Could not read the request slot capacity", exc_info=True)
            return 1

    def generate(
        self,
        task: str,
        system: str,
        prompt: str,
        *,
        max_tokens: Optional[int] = None,
        temperature: Optional[float] = None,
        signal=None,
        retries: int = 2,
        novel_id: str = "",
        chapter_serial: int = 0,
        job_id: str = "",
        reserve_tokens: Optional[int] = None,
        model: Optional[str] = None,
        max_wait: Optional[float] = None,
        timeout: Optional[float] = None,
    ) -> ChatResult:
        task_limits = self.limits_for(task).safe
        chosen_model = (model or "").strip() or task_limits.model
        caps = self.caps(chosen_model)
        limits = TaskLimits(
            model=chosen_model,
            rpm=caps.rpm,
            tpm=caps.tpm,
            rpd=caps.rpd,
            max_output_tokens=task_limits.max_output_tokens,
            temperature=task_limits.temperature,
            timeout=task_limits.timeout,
        )
        estimate = (
            estimate_tokens(system)
            + estimate_tokens(prompt)
            + int(max_tokens or limits.max_output_tokens)
        )
        if reserve_tokens:
            # The caller (the chapter estimator) already applied the safety factor
            # and the output ceiling, so its reservation is what the bucket books.
            reserve = max(1, int(reserve_tokens))
        else:
            reserve = max(1, int(math.ceil(estimate * _RESERVE_FACTOR)))
        attempts = 0
        # Quota refusals are counted apart: they are waited out, not given up on.
        quota_hits = 0
        waited = 0.0
        # The planned wait is logged once per request, so a job with no progress
        # for up to the wait budget can be told from a stuck one.
        wait_logged = False
        last_error: Optional[Exception] = None
        wait_budget = _MAX_WAIT if max_wait is None else max(0.0, float(max_wait))
        deadline = None if timeout is None else time.monotonic() + max(0.0, float(timeout))
        # Projects already answered with a provider error in this pass. They are
        # skipped until every usable project has been asked once, so one sick
        # project cannot absorb every retry while the other keys sit idle.
        tried: Set[str] = set()

        while True:
            if signal is not None and signal.is_set():
                raise AbortedException("Stopped while waiting for quota")
            if deadline is not None and time.monotonic() >= deadline:
                raise LLMError(_timeout_message(float(timeout or 0)))

            self._resume_due_projects()
            units = self._load_units()
            if not units:
                raise LLMError(
                    "No API keys configured. Add keys in the translator dashboard, or set "
                    "translator.provider to 'fake' for offline testing."
                )

            picked: Optional[Tuple[_Unit, _Bucket, _Booking, Dict[str, str]]] = None
            wait = math.inf
            oversize = False

            with self.lock:
                now = time.monotonic()
                usable = [unit for unit in units if unit.usable(self._bad, self._paused, now)]
                # Start at the project after the last one used. Requests on
                # different workers then land on different projects, which
                # spreads the load over every key instead of filling p1.
                if usable:
                    shift = self._cursor % len(usable)
                    usable = usable[shift:] + usable[:shift]
                candidates = [unit for unit in usable if unit.project not in tried]
                if usable and not candidates:
                    # Every project has been tried once this pass; start over
                    # rather than waiting on projects we already know answer.
                    tried.clear()
                    candidates = usable
                for unit in candidates:
                    bucket = self._bucket(unit, limits.model)
                    seconds = bucket.wait_seconds(limits, reserve, now)
                    if seconds <= 0:
                        booking = bucket.reserve(reserve, now)
                        picked = (unit, bucket, booking, unit.next_key())
                        self._cursor = (units.index(unit) + 1) % len(units)
                        break
                    if seconds == math.inf:
                        if bucket.day_requests < limits.rpd:
                            oversize = True
                        continue
                    wait = min(wait, seconds)

            if picked is None:
                if not usable:
                    moment = time.time()
                    parked = any(at > moment for at in self._paused.values()) or any(
                        at > moment for unit in units for at in unit.disable_at.values()
                    )
                    if parked:
                        raise RateLimitedError(_quota_message(limits.model))
                    raise LLMError("Every API key was rejected; add a working key")
                if wait == math.inf:
                    if oversize:
                        raise LLMError(
                            f"A request reserving {reserve} tokens exceeds the per-project "
                            f"TPM cap ({limits.tpm}) for {limits.model}; split the chapter "
                            "or raise the cap."
                        )
                    raise LLMError(_quota_message(limits.model))
                # Waiting only pays off when the slot opens inside the budget;
                # a cap hours away is reported now rather than slept through.
                left = wait_budget - waited
                if deadline is not None:
                    left = min(left, deadline - time.monotonic())
                if wait > left or left <= 0:
                    if wait >= _LONG_WAIT:
                        raise RateLimitedError(_quota_message(limits.model))
                    raise RateLimitedError(
                        f"Rate limited: every project is capped for {limits.model}; "
                        f"the next free slot is about {_human_wait(wait)} away."
                    )
                if not wait_logged:
                    wait_logged = True
                    logger.info(
                        "llm %s waits for a free quota slot on %s: about %s away (job %s)",
                        task,
                        limits.model,
                        _human_wait(wait),
                        job_id or "-",
                    )
                nap = min(max(wait, 0.05), _POLL, left)
                time.sleep(max(0.01, nap))
                waited += nap
                continue

            unit, bucket, booking, entry = picked
            day = bucket.day
            request_id = ""
            if self.ledger is not None:
                try:
                    request_id = self.ledger.start(
                        day=day,
                        project=unit.project,
                        model=limits.model,
                        task=task,
                        reserved_tokens=reserve,
                        novel_id=novel_id,
                        chapter_serial=chapter_serial,
                        job_id=job_id,
                    )
                except Exception:
                    logger.debug("Could not record the LLM request", exc_info=True)

            started = time.monotonic()

            def fail(error_class: str) -> None:
                with self.lock:
                    bucket.refund(booking)
                if self.ledger is not None:
                    try:
                        self.ledger.fail(
                            request_id,
                            day=day,
                            project=unit.project,
                            model=limits.model,
                            error_class=error_class,
                            latency_ms=int((time.monotonic() - started) * 1000),
                        )
                    except Exception:
                        logger.debug("Could not close the LLM request", exc_info=True)

            attempt_timeout = limits.timeout
            if deadline is not None:
                attempt_timeout = max(1.0, min(limits.timeout, deadline - time.monotonic()))
            # The slot queue must not outlive the request deadline: waiting for
            # quota and then for a slot count against the same clock.
            slot_wait = None if deadline is None else max(0.0, deadline - time.monotonic())
            try:
                gate = self.slots
                if gate is not None:
                    gate.acquire(self._slot_capacity(), task, signal, slot_wait)
                try:
                    result = self.sender(
                        entry["key"],
                        limits.model,
                        system,
                        prompt,
                        max_tokens=int(max_tokens or limits.max_output_tokens),
                        temperature=float(
                            temperature if temperature is not None else limits.temperature
                        ),
                        timeout=attempt_timeout,
                    )
                finally:
                    if gate is not None:
                        gate.release(task)
            except SlotTimeout as error:
                fail("SlotTimeout")
                logger.warning("llm %s waited for a slot too long: %s", task, error)
                raise LLMError(_timeout_message(float(timeout or 0)))
            except QuotaError as error:
                last_error = error
                fail("QuotaError")
                # A zero limit for this project and region cannot open again
                # before the daily reset. Park the project for the rest of the
                # day instead of asking it again every minute.
                cooldown = _quota_reset_seconds() if error.permanent else error.retry_after
                with self.lock:
                    bucket.cool_down(cooldown)
                # The retry line below already announces this wait.
                wait_logged = True
                if error.permanent:
                    self._pause_project(unit, error)
                else:
                    logger.info(
                        "llm quota on %s (%s); retry after %.0fs",
                        entry["name"],
                        limits.model,
                        error.retry_after,
                    )
                # A 429 is not a broken key: Google is only asking us to wait.
                # It must not spend the attempt budget, or a batch dies in the
                # cooldown instead of waiting for the reset.
                quota_hits += 1
            except AuthError as error:
                last_error = error
                fail("AuthError")
                self._bad.add(entry["name"])
                logger.warning("llm key %s rejected: %s", entry["name"], error)
                attempts += 1
            except (RequestError, ModelError) as error:
                fail(type(error).__name__)
                raise
            except ProviderError as error:
                last_error = error
                fail("ProviderError")
                logger.warning("llm provider error via %s: %s", entry["name"], error)
                attempts += 1
                tried.add(unit.project)
                if deadline is not None and time.monotonic() >= deadline:
                    raise LLMError(_timeout_message(float(timeout or 0)))
                if all(unit.project in tried for unit in usable):
                    # Every project answered with the same provider error: this
                    # is the model being unavailable, not one bad key.
                    raise LLMError(f"{limits.model} is unavailable from every project: {error}")
            except Exception:
                fail("Exception")
                raise
            else:
                actual = int(result.total_tokens or 0)
                if not actual:
                    actual = int(result.prompt_tokens or 0) + int(result.completion_tokens or 0)
                with self.lock:
                    bucket.reconcile(booking, actual)
                if self.ledger is not None:
                    try:
                        self.ledger.finish(
                            request_id,
                            day=day,
                            project=unit.project,
                            model=limits.model,
                            prompt_tokens=result.prompt_tokens,
                            output_tokens=result.completion_tokens + result.thought_tokens,
                            total_tokens=actual,
                            latency_ms=int((time.monotonic() - started) * 1000),
                        )
                    except Exception:
                        logger.debug("Could not reconcile the LLM request", exc_info=True)
                logger.debug(
                    "llm %s via %s (%s): %s+%s tokens",
                    task,
                    entry["name"],
                    result.model,
                    result.prompt_tokens,
                    result.completion_tokens,
                )
                return result

            if attempts >= max(3, retries + len(units)):
                raise LLMError(f"All keys failed: {last_error}")
            if quota_hits >= _MAX_QUOTA_HITS:
                # The keys keep refusing after the waits Google asked for. This
                # is an exhausted day, not a slow minute.
                raise RateLimitedError(f"All keys are still capped: {last_error}")

    # ------------------------------------------------------------------ #
    def buckets(self) -> List[Dict[str, Any]]:
        """Live meters, one row per `(project, model)` bucket."""
        rows: List[Dict[str, Any]] = []
        with self.lock:
            now = time.monotonic()
            for unit in self._load_units():
                models: List[str] = []
                for task in _MODEL_TASKS:
                    model = self.limits_for(task).safe.model
                    if model not in models:
                        models.append(model)
                for model in models:
                    limits = self.caps(model)
                    bucket = self._bucket(unit, model)
                    bucket._prune(now)
                    rows.append(
                        {
                            "project": unit.project,
                            "model": model,
                            "tasks": [
                                task
                                for task in _MODEL_TASKS
                                if self.limits_for(task).safe.model == model
                            ],
                            "keys": [
                                {
                                    "name": item["name"],
                                    "key": mask(item["key"]),
                                    "disabled": item["name"] in self._bad
                                    or until_epoch(item.get("disabled_until")) > time.time()
                                    or self._paused.get(item["name"], 0.0) > time.time(),
                                    "disabled_until": item.get("disabled_until") or "",
                                    "note": item.get("note") or "",
                                }
                                for item in unit.keys
                            ],
                            "rpm": limits.rpm,
                            "tpm": limits.tpm,
                            "rpd": limits.rpd,
                            "used_today": bucket.day_count(),
                            "requests_last_minute": len(bucket.requests),
                            "tokens_last_minute": sum(booking.tokens for booking in bucket.tokens),
                            "cooldown_seconds": max(
                                0, round(bucket.cooldown_until - time.monotonic())
                            ),
                        }
                    )
        return rows

    def snapshot(self) -> List[Dict[str, Any]]:
        """Per-project view; `tasks` keeps the dashboard's original shape."""
        grouped: Dict[str, Dict[str, Any]] = {}
        meters = (
            "model",
            "rpm",
            "tpm",
            "rpd",
            "used_today",
            "requests_last_minute",
            "tokens_last_minute",
            "cooldown_seconds",
        )
        for row in self.buckets():
            entry = grouped.setdefault(
                row["project"],
                {
                    "project": row["project"],
                    "keys": row["keys"],
                    "tasks": {},
                    "buckets": [],
                },
            )
            entry["buckets"].append({key: row[key] for key in meters})
            for task in row["tasks"]:
                entry["tasks"][task] = {key: row[key] for key in meters}
        return list(grouped.values())
