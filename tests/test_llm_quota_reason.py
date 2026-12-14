"""A zero per-region quota parks the project instead of retrying it."""

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import tempfile
import unittest

import httpx

from lncrawl.services.llm.gemini import (
    QuotaError,
    RateLimitedError,
    _quota_reason,
)
from lncrawl.services.llm.keys import KeyStore, until_epoch
from lncrawl.services.llm.pool import KeyPool, TaskLimits

_MODEL = "test-model"
_LIMITS = TaskLimits(
    model=_MODEL,
    rpm=3,
    tpm=225_000,
    rpd=500,
    max_output_tokens=8192,
    temperature=0.2,
    timeout=300,
)


def _response(limit: str, value: str, location: str) -> httpx.Response:
    return httpx.Response(
        429,
        json={
            "error": {
                "code": 429,
                "status": "RESOURCE_EXHAUSTED",
                "message": "Quota exceeded",
                "details": [
                    {
                        "@type": "type.googleapis.com/google.rpc.ErrorInfo",
                        "reason": "RATE_LIMIT_EXCEEDED",
                        "metadata": {
                            "quota_limit": limit,
                            "quota_limit_value": value,
                            "quota_location": location,
                        },
                    }
                ],
            }
        },
    )


class QuotaReasonTest(unittest.TestCase):
    def test_zero_limit_is_reported_as_permanent(self) -> None:
        reason, permanent = _quota_reason(
            _response("GenerateContentRequestsPerMinutePerProjectPerRegion", "0", "asia-southeast1")
        )
        self.assertTrue(permanent)
        self.assertIn("GenerateContentRequestsPerMinutePerProjectPerRegion", reason)
        self.assertIn("asia-southeast1", reason)

    def test_a_real_minute_limit_is_not_permanent(self) -> None:
        reason, permanent = _quota_reason(
            _response("GenerateContentRequestsPerMinutePerProjectPerRegion", "15", "global")
        )
        self.assertFalse(permanent)
        self.assertIn("15", reason)

    def test_unknown_body_is_not_permanent(self) -> None:
        self.assertEqual(_quota_reason(httpx.Response(429, text="busy")), ("", False))


class _Store:
    def __init__(self) -> None:
        self.paused = {}

    def raw(self):
        return [{"name": "k", "key": "secret", "project": "p1"}]

    def disable_project(self, project, until, note=""):
        self.paused[project] = (until, note)
        return ["k"]

    def enable_due(self):
        return []


class ZeroQuotaProjectTest(unittest.TestCase):
    def test_project_with_no_quota_is_asked_once(self) -> None:
        calls = []
        store = _Store()

        def sender(*_args, **_kwargs):
            calls.append(1)
            raise QuotaError("Quota exhausted (limit = 0, asia-southeast1)", 60, True)

        pool = KeyPool(
            store,
            lambda _task: _LIMITS,
            model_limits_for=lambda _model: _LIMITS,
            sender=sender,
        )
        for _ in range(2):
            with self.assertRaises(RateLimitedError):
                pool.generate("translate", "system", "prompt", max_wait=0)

        self.assertEqual(len(calls), 1)
        # The pause is saved, so a restart does not ask the dead project again.
        until, note = store.paused["p1"]
        self.assertGreater(until, datetime.now(timezone.utc))
        self.assertIn("asia-southeast1", note)


class PausedKeyTest(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = tempfile.TemporaryDirectory()
        self.path = Path(self.folder.name) / "keys.json"
        self.path.write_text(
            json.dumps(
                {
                    "keys": [
                        {"name": "k1", "key": "AQ.Ab8" + "1" * 30, "project": "p1"},
                        {"name": "k2", "key": "AQ.Ab8" + "2" * 30, "project": "p2"},
                    ]
                }
            ),
            encoding="utf-8",
        )
        self.store = KeyStore(self.path)

    def tearDown(self) -> None:
        self.folder.cleanup()

    def test_a_paused_project_is_saved_and_resumed_at_reset(self) -> None:
        until = datetime.now(timezone.utc) + timedelta(hours=2)
        self.assertEqual(self.store.disable_project("p1", until, "limit 0"), ["k1"])

        stored = {item["name"]: item for item in self.store.list()}
        self.assertGreater(until_epoch(stored["k1"]["disabled_until"]), 0)
        self.assertEqual(stored["k1"]["note"], "limit 0")
        self.assertEqual(stored["k2"]["disabled_until"], "")

        # Not due yet: nothing resumes.
        self.assertEqual(self.store.enable_due(), [])
        # Due: the pause clears and the key works again.
        later = until + timedelta(seconds=1)
        self.assertEqual(self.store.enable_due(later), ["k1"])
        stored = {item["name"]: item for item in self.store.list()}
        self.assertEqual(stored["k1"]["disabled_until"], "")


if __name__ == "__main__":
    unittest.main()
