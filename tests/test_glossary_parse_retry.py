"""A glossary build retries a batch when the model returns broken JSON."""

from types import SimpleNamespace
import unittest
from unittest.mock import patch

from lncrawl.context import ctx
from lncrawl.services.glossary import Candidate, Validation
from lncrawl.services.scheduler.handlers.glossary import (
    DECISION_ATTEMPTS,
    GlossaryHandler,
)


class ParseRetryTest(unittest.TestCase):
    def _handler(self, replies):
        calls = []
        job = SimpleNamespace(
            id="JOB1",
            extra={
                "novel_id": "NOVEL1",
                "language": "es",
                "extractor": "jieba",
            },
            total=1,
            is_running=True,
        )
        handler = GlossaryHandler(job)
        handler._set_extra = lambda **values: job.extra.update(values)
        handler._load_chapters = lambda novel_id, limit: [(1, "星舰 星舰")]

        novels = SimpleNamespace(
            get=lambda novel_id: SimpleNamespace(id=novel_id, language="zh"),
            list_glossaries=lambda *args, **kwargs: {},
            update_glossary=lambda *args, **kwargs: {"星舰": "starship"},
        )
        candidate = Candidate(zh="星舰", freq=2, contexts=["星舰"], gates={"pos"})
        return handler, calls, novels, candidate

    def _run(self, replies, parsed):
        handler, calls, novels, candidate = self._handler(replies)

        def generate(*args, **kwargs):
            calls.append(kwargs)
            return SimpleNamespace(text=replies[len(calls) - 1])

        llm = SimpleNamespace(generate=generate)
        with (
            patch.object(ctx, "novels", novels),
            patch.object(ctx, "llm", llm),
            patch(
                "lncrawl.services.scheduler.handlers.glossary.mine",
                return_value=[candidate],
            ),
            patch(
                "lncrawl.services.scheduler.handlers.glossary.decision_prompt",
                return_value="prompt",
            ),
            patch(
                "lncrawl.services.scheduler.handlers.glossary.parse_decisions",
                side_effect=parsed,
            ),
            patch(
                "lncrawl.services.scheduler.handlers.glossary.validate",
                return_value=Validation(
                    terms={"星舰": "starship"},
                    details={"星舰": {"en": "starship", "type": "item"}},
                ),
            ),
        ):
            handler.run()
        return handler, calls

    def test_a_broken_reply_is_retried_and_the_batch_succeeds(self) -> None:
        handler, calls = self._run(
            ["not json", '{"星舰": {"en": "starship", "type": "item"}}'],
            [
                ValueError("Expecting value: line 1 column 1 (char 0)"),
                {"星舰": {"en": "starship", "type": "item"}},
            ],
        )

        self.assertEqual(len(calls), 2)
        self.assertEqual(handler.job.extra["glossary_added"], 1)
        self.assertEqual(handler.job.extra["glossary_resume"], {})

    def test_the_retry_count_is_bounded(self) -> None:
        with self.assertRaises(Exception) as caught:
            self._run(
                ["not json"] * DECISION_ATTEMPTS,
                [ValueError("bad json")] * DECISION_ATTEMPTS,
            )

        self.assertIn(f"invalid JSON after {DECISION_ATTEMPTS} attempts", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
