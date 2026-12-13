"""The failed-job glossary resume cache must stay bounded.

Successful jobs clear the cache; a long failing run keeps at most
`RESUME_LIMIT` parsed batches so `Job.extra` cannot grow without bound.
"""

from types import SimpleNamespace
import unittest
from unittest.mock import patch

from lncrawl.context import ctx
from lncrawl.services.glossary import Candidate, Validation
from lncrawl.services.scheduler.handlers.glossary import (
    RESUME_LIMIT,
    GlossaryHandler,
    _remember_resume,
    _trim_resume,
)


class ResumeCacheTest(unittest.TestCase):
    def test_cache_keeps_the_newest_batches_only(self) -> None:
        cache = {}
        for index in range(RESUME_LIMIT + 5):
            _remember_resume(cache, f"batch-{index}", {"term": str(index)})

        self.assertEqual(len(cache), RESUME_LIMIT)
        self.assertNotIn("batch-0", cache)
        self.assertIn(f"batch-{RESUME_LIMIT + 4}", cache)
        self.assertEqual(cache[f"batch-{RESUME_LIMIT + 4}"], {"term": str(RESUME_LIMIT + 4)})

    def test_an_oversized_cache_is_trimmed_on_reuse(self) -> None:
        cache = {f"old-{index}": {} for index in range(RESUME_LIMIT + 10)}
        _trim_resume(cache)

        self.assertEqual(len(cache), RESUME_LIMIT)
        self.assertNotIn("old-0", cache)


class SuccessClearsResumeTest(unittest.TestCase):
    def test_successful_build_clears_the_resume_cache(self) -> None:
        calls = []
        job = SimpleNamespace(
            id="JOB1",
            extra={
                "novel_id": "NOVEL1",
                "language": "es",
                "glossary_resume": {"old": {"星舰": {"en": "old"}}},
            },
            total=1,
            is_running=True,
        )
        handler = GlossaryHandler(job)
        handler._set_extra = lambda **values: (calls.append(values), job.extra.update(values))
        handler._load_chapters = lambda novel_id, limit: [(1, "星舰 星舰")]

        novels = SimpleNamespace(
            get=lambda novel_id: SimpleNamespace(id=novel_id, language="zh"),
            list_glossaries=lambda *args, **kwargs: {},
            update_glossary=lambda *args, **kwargs: {"星舰": "starship"},
        )
        llm = SimpleNamespace(generate=lambda *args, **kwargs: SimpleNamespace(text="ok"))
        candidate = Candidate(zh="星舰", freq=2, contexts=["星舰"], gates={"pos"})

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
            handler.run()

        self.assertTrue(calls)
        self.assertIn("old", calls[0]["glossary_resume"])
        self.assertEqual(job.extra["glossary_resume"], {})
        self.assertEqual(calls[-1]["glossary_resume"], {})


if __name__ == "__main__":
    unittest.main()
