"""Pool-level total timeout and quota-reset messages."""

import threading
import time
import unittest

from lncrawl.services.llm.gemini import (
    ChatResult,
    LLMError,
    ProviderError,
    RateLimitedError,
)
from lncrawl.services.llm.pool import KeyPool, TaskLimits
from lncrawl.services.llm.slots import RequestSlots
from lncrawl.services.llm.translate import CHAPTER_MAX_WAIT

_MODEL = "test-model"
_LIMITS = TaskLimits(
    model=_MODEL,
    rpm=3,
    tpm=225_000,
    rpd=20,
    max_output_tokens=8192,
    temperature=0.2,
    timeout=300,
)


class _Store:
    def raw(self):
        return [{"name": "env1-key", "key": "key", "project": "env1"}]


def _pool(sender=None):
    return KeyPool(
        _Store(),
        lambda task: _LIMITS,
        model_limits_for=lambda model: _LIMITS,
        sender=sender or (lambda *args, **kwargs: ChatResult(text="ok", model=_MODEL)),
    )


class SlotGateTest(unittest.TestCase):
    def test_one_slot_allows_one_send_at_a_time(self):
        running = 0
        peak = 0
        lock = threading.Lock()
        release = threading.Event()

        def sender(*args, **kwargs):
            nonlocal running, peak
            with lock:
                running += 1
                peak = max(peak, running)
            release.wait(2.0)
            with lock:
                running -= 1
            return ChatResult(text="ok", model=_MODEL)

        pool = _pool(sender)
        pool.slots = RequestSlots()
        pool.capacity_for = lambda: 1
        threads = [
            threading.Thread(target=pool.generate, args=("translate", "system", "prompt"))
            for _ in range(2)
        ]
        for thread in threads:
            thread.start()
        time.sleep(0.3)
        self.assertEqual(peak, 1, "the second send must wait for the slot")
        release.set()
        for thread in threads:
            thread.join(5)
        self.assertEqual(peak, 1)
        self.assertEqual(pool.slots.snapshot()["in_flight"], 0)

    def test_the_slot_wait_ends_at_the_request_deadline(self):
        pool = _pool()
        pool.slots = RequestSlots()
        pool.capacity_for = lambda: 1
        pool.slots.acquire(1, "other")

        started = time.monotonic()
        try:
            with self.assertRaises(LLMError) as caught:
                pool.generate("translate", "system", "prompt", timeout=0.4)
        finally:
            pool.slots.release("other")

        self.assertLess(time.monotonic() - started, 1.5)
        self.assertIn("did not answer within 0.4s", str(caught.exception))
        self.assertEqual(pool.slots.snapshot()["in_flight"], 0)

    def test_a_failed_send_gives_the_slot_back(self):
        def broken(*args, **kwargs):
            raise ProviderError("boom")

        pool = _pool(broken)
        pool.slots = RequestSlots()
        pool.capacity_for = lambda: 1
        with self.assertRaises(LLMError):
            pool.generate("translate", "system", "prompt", max_wait=0)
        self.assertEqual(pool.slots.snapshot()["in_flight"], 0)


def _bucket(pool):
    with pool.lock:
        return pool._bucket(pool._load_units()[0], _MODEL)


class TimeoutTest(unittest.TestCase):
    def test_stalled_call_fails_with_clear_message(self):
        def stall(*args, **kwargs):
            time.sleep(0.4)
            raise ProviderError("Timed out after 300s")

        pool = _pool(stall)
        started = time.monotonic()
        with self.assertRaises(LLMError) as caught:
            pool.generate("summary", "system", "prompt", timeout=0.2)

        self.assertIn("did not answer within 0.2s", str(caught.exception))
        self.assertIn("request was cancelled", str(caught.exception))
        self.assertLess(time.monotonic() - started, 2.0)


class QuotaMessageTest(unittest.TestCase):
    def test_long_cooldown_reports_daily_quota_reset(self):
        pool = _pool()
        _bucket(pool).cool_down(46_788)

        with self.assertRaises(RateLimitedError) as caught:
            pool.generate("translate", "system", "prompt", max_wait=30)

        message = str(caught.exception)
        self.assertIn(f"Daily quota for {_MODEL} is exhausted", message)
        self.assertIn("resets in about", message)
        self.assertNotIn("next free slot", message)

    def test_daily_request_limit_reports_daily_quota_reset(self):
        pool = _pool()
        _bucket(pool).day_requests = _LIMITS.rpd

        with self.assertRaises(LLMError) as caught:
            pool.generate("translate", "system", "prompt", max_wait=30)

        self.assertIn(f"Daily quota for {_MODEL} is exhausted", str(caught.exception))

    def test_short_cap_waits_when_the_budget_covers_it(self):
        pool = _pool()
        _bucket(pool).cool_down(0.6)

        started = time.monotonic()
        result = pool.generate("translate", "system", "prompt", max_wait=CHAPTER_MAX_WAIT)

        self.assertEqual(result.text, "ok")
        self.assertGreaterEqual(time.monotonic() - started, 0.5)

    def test_a_planned_wait_is_logged_once(self):
        pool = _pool()
        _bucket(pool).cool_down(0.6)

        with self.assertLogs("lncrawl.services.llm.pool", level="INFO") as logs:
            pool.generate("translate", "system", "prompt", max_wait=CHAPTER_MAX_WAIT)

        waits = [line for line in logs.output if "waits for a free quota slot" in line]
        self.assertEqual(len(waits), 1)

    def test_cap_longer_than_the_budget_still_reports(self):
        pool = _pool()
        _bucket(pool).cool_down(100)

        with self.assertRaises(RateLimitedError) as caught:
            pool.generate("translate", "system", "prompt", max_wait=CHAPTER_MAX_WAIT)

        self.assertIn("next free slot is about", str(caught.exception))

    def test_short_minute_cap_keeps_next_slot_message(self):
        pool = _pool()
        _bucket(pool).cool_down(40)

        with self.assertRaises(RateLimitedError) as caught:
            pool.generate("translate", "system", "prompt", max_wait=5)

        message = str(caught.exception)
        self.assertIn("next free slot is about 40s away", message)
        self.assertNotIn("Daily quota", message)


if __name__ == "__main__":
    unittest.main()
