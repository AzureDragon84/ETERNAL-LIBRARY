"""The truncation retries of one chapter share one time budget.

Before, each of the three tries got the full chapter timeout, so a capped
pool plus a short answer could hold one chapter for three full timeouts.
"""

import time
import unittest
from unittest.mock import patch

from lncrawl.services.llm import translate as translate_module
from lncrawl.services.llm.gemini import ChatResult, LLMError


class _ShortPool:
    """Answers with a too-short body and spends part of the budget each try."""

    def __init__(self, spend: float) -> None:
        self.spend = spend
        self.timeouts = []
        self.waits = []

    def generate(self, task, system, prompt, **kwargs):
        self.timeouts.append(kwargs["timeout"])
        self.waits.append(kwargs["max_wait"])
        time.sleep(min(self.spend, kwargs["timeout"]))
        return ChatResult(text="", model="test-model")


class ChapterBudgetTest(unittest.TestCase):
    def test_retries_share_one_budget(self) -> None:
        pool = _ShortPool(0.9)
        with patch.object(translate_module, "CHAPTER_TIMEOUT", 2.5), patch.object(
            translate_module, "CHAPTER_MAX_WAIT", 2.5
        ):
            started = time.monotonic()
            with self.assertRaises(LLMError) as caught:
                translate_module._generate(
                    pool, "sys", "prompt", 10, 1.2, None, "translate"
                )
            spent = time.monotonic() - started

        self.assertEqual(len(pool.timeouts), 2, "the budget must stop the loop early")
        self.assertGreater(pool.timeouts[0], pool.timeouts[1])
        self.assertEqual(pool.waits, pool.timeouts)
        self.assertIn("ran out of time", str(caught.exception))
        # Three full timeouts would take 7.5 s; one budget takes about two tries.
        self.assertLess(spent, 2.4)


if __name__ == "__main__":
    unittest.main()
