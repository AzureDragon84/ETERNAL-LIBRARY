"""A glossary build retries a batch when the model returns broken JSON.

One batch that keeps failing must not throw away the batches that finished: the
build saves them, reports the dead batch, and a re-run pays only for the rest.
"""

from threading import Event
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from lncrawl.context import ctx
from lncrawl.exceptions import AbortedException
from lncrawl.services.glossary import Candidate, Validation
from lncrawl.services.scheduler.handlers.glossary import (
    DECISION_ATTEMPTS,
    GlossaryHandler,
    HandlerException,
)


class _Cache:
    """Stands in for the batch cache table, which these tests do not build."""

    def __init__(self) -> None:
        self.saved = {}
        self.cleared = 0

    def load(self, *_args, **_kwargs):
        return {}

    def save(self, _job_id, key, payload):
        self.saved[key] = payload

    def clear(self, *_args, **_kwargs):
        self.cleared += 1

    def import_batches(self, *_args, **_kwargs):
        return 0


def _novels(saved):
    def update_glossary(_novel_id, _target, terms, **_kwargs):
        saved.append(terms)
        return terms

    return SimpleNamespace(
        get=lambda novel_id: SimpleNamespace(id=novel_id, language="zh"),
        list_glossaries=lambda *args, **kwargs: {},
        update_glossary=update_glossary,
    )


class ParseRetryTest(unittest.TestCase):
    def setUp(self) -> None:
        self.cache = _Cache()
        patcher = patch("lncrawl.services.scheduler.handlers.glossary.batch_cache", self.cache)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _handler(self):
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
        handler._increment = lambda: True
        handler._load_chapters = lambda novel_id, limit: [(1, "星舰 星舰")]

        candidate = Candidate(zh="星舰", freq=2, contexts=["星舰"], gates={"pos"})
        return handler, calls, _novels([]), candidate

    def _run(self, replies, parsed):
        handler, calls, novels, candidate = self._handler()

        def generate(*args, **kwargs):
            calls.append(kwargs)
            return SimpleNamespace(text=replies[len(calls) - 1])

        llm = SimpleNamespace(generate=generate, workers=lambda limit=None: 2)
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
        # A complete run drops its paid batches.
        self.assertEqual(len(self.cache.saved), 1)
        self.assertEqual(self.cache.cleared, 1)

    def test_every_attempt_failing_ends_the_build(self) -> None:
        handler, calls, novels, candidate = self._handler()

        def generate(*args, **kwargs):
            calls.append(kwargs)
            return SimpleNamespace(text="not json")

        llm = SimpleNamespace(generate=generate, workers=lambda limit=None: 2)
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
                side_effect=ValueError("bad json"),
            ),
            patch(
                "lncrawl.services.scheduler.handlers.glossary.validate",
                return_value=Validation(
                    terms={"星舰": "starship"},
                    details={"星舰": {"en": "starship", "type": "item"}},
                ),
            ),
        ):
            with self.assertRaises(HandlerException) as caught:
                handler.run()

        # Bounded: one batch is tried DECISION_ATTEMPTS times, no more.
        self.assertEqual(len(calls), DECISION_ATTEMPTS)
        self.assertIn("1 of 1 glossary batches failed", str(caught.exception))


class PartialSaveTest(unittest.TestCase):
    """A dead batch keeps its finished neighbours."""

    def setUp(self) -> None:
        self.cache = _Cache()
        patcher = patch("lncrawl.services.scheduler.handlers.glossary.batch_cache", self.cache)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _run(self, dead: str):
        saved = []
        prompts = []
        job = SimpleNamespace(
            id="JOB1",
            extra={
                "novel_id": "NOVEL1",
                "language": "es",
                "extractor": "jieba",
                "batch_size": 1,
            },
            total=2,
            is_running=True,
        )
        handler = GlossaryHandler(job)
        handler._set_extra = lambda **values: job.extra.update(values)
        handler._increment = lambda: True
        handler._load_chapters = lambda novel_id, limit: [(1, "星舰 星舰 星耀 星耀")]

        def generate(_kind, _system, prompt, **_kwargs):
            prompts.append(prompt)
            if dead in prompt:
                raise RuntimeError("provider died")
            return SimpleNamespace(text="ok")

        llm = SimpleNamespace(generate=generate, workers=lambda limit=None: 2)
        candidates = [
            Candidate(zh="星舰", freq=2, contexts=["星舰"], gates={"pos"}),
            Candidate(zh="星耀", freq=2, contexts=["星耀"], gates={"pos"}),
        ]
        with (
            patch.object(ctx, "novels", _novels(saved)),
            patch.object(ctx, "llm", llm),
            patch(
                "lncrawl.services.scheduler.handlers.glossary.mine",
                return_value=candidates,
            ),
            patch(
                "lncrawl.services.scheduler.handlers.glossary.mark",
                return_value=[],
            ),
            patch(
                "lncrawl.services.scheduler.handlers.glossary.decision_prompt",
                side_effect=lambda batch, *args, **kwargs: f"prompt {batch[0].zh}",
            ),
            patch(
                "lncrawl.services.scheduler.handlers.glossary.parse_decisions",
                return_value={"星舰": {"en": "starship", "type": "item"}},
            ),
            patch(
                "lncrawl.services.scheduler.handlers.glossary.validate",
                return_value=Validation(
                    terms={"星舰": "starship"},
                    details={"星舰": {"en": "starship", "type": "item"}},
                ),
            ),
        ):
            with self.assertRaises(HandlerException) as caught:
                handler.run()
        return job, saved, prompts, str(caught.exception)

    def test_one_dead_batch_keeps_the_finished_batches(self) -> None:
        job, saved, prompts, message = self._run("星耀")

        # The build saved the batch that worked and said what is missing.
        self.assertEqual(saved, [{"星舰": "starship"}])
        self.assertEqual(job.extra["glossary_complete"], False)
        self.assertEqual(job.extra["glossary_failed_count"], 1)
        self.assertIn("1 of 2 glossary batches failed", message)
        # The finished batch stays cached, so a re-run is nearly free.
        self.assertEqual(len(self.cache.saved), 1)
        # The dead batch is tried once; a re-run finishes it from the cache.
        self.assertEqual(sum(1 for prompt in prompts if "星耀" in prompt), 1)


class CancelTest(unittest.TestCase):
    """A cancel near the end keeps the glossary unchanged."""

    def setUp(self) -> None:
        self.cache = _Cache()
        patcher = patch("lncrawl.services.scheduler.handlers.glossary.batch_cache", self.cache)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_a_cancel_during_the_last_batch_saves_nothing(self) -> None:
        saved = []
        signal = Event()
        job = SimpleNamespace(
            id="JOB1",
            extra={"novel_id": "NOVEL1", "language": "es", "extractor": "jieba"},
            total=1,
            is_running=True,
        )
        handler = GlossaryHandler(job, signal)
        handler._set_extra = lambda **values: job.extra.update(values)
        handler._increment = lambda: True
        handler._load_chapters = lambda novel_id, limit: [(1, "星舰 星舰")]
        candidate = Candidate(zh="星舰", freq=2, contexts=["星舰"], gates={"pos"})

        def generate(*_args, **_kwargs):
            # The reader cancels while this batch is in flight.
            signal.set()
            return SimpleNamespace(text="ok")

        llm = SimpleNamespace(generate=generate, workers=lambda limit=None: 2)
        with (
            patch.object(ctx, "novels", _novels(saved)),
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
                return_value={"星舰": {"en": "starship", "type": "item"}},
            ),
            patch(
                "lncrawl.services.scheduler.handlers.glossary.validate",
                return_value=Validation(
                    terms={"星舰": "starship"},
                    details={"星舰": {"en": "starship", "type": "item"}},
                ),
            ),
        ):
            with self.assertRaises(AbortedException):
                handler.run()

        # Nothing was written, and the answered batch stays cached.
        self.assertEqual(saved, [])
        self.assertEqual(len(self.cache.saved), 1)
        self.assertEqual(self.cache.cleared, 0)


if __name__ == "__main__":
    unittest.main()
