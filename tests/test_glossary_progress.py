"""A glossary build reports its progress on the job row after every batch.

The panel reads these counts while the build runs, so one finished batch must
show one batch and its own term count, and the next batch must raise both.
"""

from threading import Event, Thread
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from lncrawl.context import ctx
from lncrawl.services.glossary import Candidate, Validation
from lncrawl.services.scheduler.handlers.glossary import GlossaryHandler


def _novels():
    return SimpleNamespace(
        get=lambda novel_id: SimpleNamespace(id=novel_id, language="zh"),
        list_glossaries=lambda *args, **kwargs: {},
        update_glossary=lambda *_args, **_kwargs: None,
    )


def _wait_for(make_extra, condition, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if condition(make_extra()):
            return True
        time.sleep(0.01)
    return False


class ProgressCountsTest(unittest.TestCase):
    """The first batch is released at once; the second waits for the test."""

    def test_each_finished_batch_moves_the_counts(self) -> None:
        release = Event()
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
            # Hold the second batch until the test has checked the first.
            if "星耀" in prompt:
                release.wait(5)
            return SimpleNamespace(text="starship" if "星舰" in prompt else "starlight")

        def parse(text):
            if text == "starship":
                return {
                    "星舰": {"en": "starship", "type": "item"},
                    "星云": {"en": "nebula", "type": "concept"},
                    "星域": {"en": "star region", "type": "place"},
                }
            return {
                "星耀": {"en": "starlight", "type": "organization"},
                "星辉": {"en": "shine", "type": "concept"},
            }

        llm = SimpleNamespace(generate=generate, workers=lambda limit=None: 2)
        candidates = [
            Candidate(zh="星舰", freq=2, contexts=["星舰"], gates={"pos"}),
            Candidate(zh="星耀", freq=2, contexts=["星耀"], gates={"pos"}),
        ]

        # The batch cache lives in its own table; this test only watches the
        # running counts.
        cache = SimpleNamespace(
            load=lambda *args, **kwargs: {},
            save=lambda *args, **kwargs: None,
            clear=lambda *args, **kwargs: None,
            import_batches=lambda *args, **kwargs: 0,
        )
        with (
            patch.object(ctx, "novels", _novels()),
            patch.object(ctx, "llm", llm),
            patch(
                "lncrawl.services.scheduler.handlers.glossary.batch_cache",
                cache,
            ),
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
                side_effect=parse,
            ),
            patch(
                "lncrawl.services.scheduler.handlers.glossary.validate",
                return_value=Validation(
                    terms={"星舰": "starship"},
                    details={"星舰": {"en": "starship", "type": "item"}},
                ),
            ),
        ):
            worker = Thread(target=handler.run)
            worker.start()
            try:
                # One batch is done: one batch and its three rows.
                self.assertTrue(
                    _wait_for(
                        lambda: job.extra,
                        lambda extra: extra.get("glossary_progress_batches") == 1,
                    )
                )
                self.assertEqual(job.extra["glossary_progress_terms"], 3)

                # The second batch lands and raises both numbers.
                release.set()
                self.assertTrue(
                    _wait_for(
                        lambda: job.extra,
                        lambda extra: extra.get("glossary_progress_batches") == 2,
                    )
                )
                self.assertEqual(job.extra["glossary_progress_terms"], 5)
            finally:
                release.set()
                worker.join(10)
        self.assertFalse(worker.is_alive())


if __name__ == "__main__":
    unittest.main()
