"""Pool-level total timeout and quota-reset messages."""

import time
import unittest

from lncrawl.services.llm.gemini import (
    ChatResult,
    LLMError,
    ProviderError,
    RateLimitedError,
)
from lncrawl.services.llm.pool import KeyPool, TaskLimits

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
