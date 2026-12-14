"""A replayed glossary job keeps its options and its paid batches.

The new job must not start with the old traceback, failure list or progress
counts. The paid batches are copied in the cache table, so they never enter the
job row: a legacy `glossary_resume` in the old extra is moved out first.
"""

from types import SimpleNamespace
from typing import Any, Dict, List
import unittest
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from lncrawl.context import ctx
from lncrawl.dao import Job, JobType
from lncrawl.exceptions import get_exception_handlers
from lncrawl.server.api.jobs import router as jobs_router
from lncrawl.server.security import ensure_user

USER = SimpleNamespace(id="USER1", role="user")
_MISSING = object()

LEGACY_BATCHES = {"cache-key": {"星舰": {"en": "starship", "type": "item"}}}
REPORT_KEYS = (
    "traceback",
    "glossary_failed",
    "glossary_failed_count",
    "glossary_progress_batches",
    "glossary_progress_terms",
    "glossary_complete",
)


class _StubJobs:
    def __init__(self, extra: Dict[str, Any], job_type: JobType = JobType.GLOSSARY) -> None:
        self.job = Job(id="JOB1", user_id=USER.id, type=job_type, extra=extra)
        self.created: List[Dict[str, Any]] = []

    def verify_access(self, _user, _job_id) -> str:
        return USER.id

    def get(self, _job_id) -> Job:
        return self.job

    def _create(self, user, data, type, depends_on=None) -> Job:
        self.created.append({"data": dict(data), "type": type, "depends_on": depends_on})
        # The real create stores the data on the new job.
        return Job(id="JOB2", user_id=USER.id, type=type, extra=dict(data))


class ReplayCleanupTest(unittest.TestCase):
    def setUp(self) -> None:
        self._restore = ctx.__dict__.get("jobs", _MISSING)
        app = FastAPI(exception_handlers=get_exception_handlers())
        app.include_router(jobs_router, prefix="/api/job")
        app.dependency_overrides[ensure_user] = lambda: USER
        self.client = TestClient(app)

    def tearDown(self) -> None:
        self.client.close()
        if self._restore is _MISSING:
            ctx.__dict__.pop("jobs", None)
        else:
            ctx.__dict__["jobs"] = self._restore

    def _replay(self, stub: _StubJobs):
        with patch("lncrawl.server.api.jobs.batch_cache") as cache:
            ctx.__dict__["jobs"] = stub
            response = self.client.post("/api/job/JOB1/replay")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(len(stub.created), 1)
        return stub.created[0]["data"], cache

    def test_a_glossary_replay_keeps_the_options_and_moves_the_paid_batches(self) -> None:
        data, cache = self._replay(
            _StubJobs(
                {
                    "novel_id": "NOVEL1",
                    "language": "en",
                    "batch_size": 30,
                    "extractor": "jieba",
                    "glossary_resume": LEGACY_BATCHES,
                    "traceback": "Traceback (most recent call last): ...",
                    "glossary_failed": ["batch 2/3: timeout"],
                    "glossary_failed_count": 1,
                    "glossary_progress_batches": 2,
                    "glossary_progress_terms": 60,
                    "glossary_complete": False,
                }
            )
        )

        self.assertEqual(data["novel_id"], "NOVEL1")
        self.assertEqual(data["language"], "en")
        self.assertEqual(data["batch_size"], 30)
        self.assertEqual(data["extractor"], "jieba")
        for key in REPORT_KEYS + ("glossary_resume",):
            self.assertNotIn(key, data)
        # The old row copy goes to the table. The new job points at its source,
        # and its handler does the copy before the first prompt.
        cache.import_batches.assert_called_once_with("JOB1", LEGACY_BATCHES)
        self.assertEqual(data["glossary_cache_from"], "JOB1")
        cache.copy.assert_not_called()

    def test_a_job_with_no_paid_batches_imports_nothing(self) -> None:
        data, cache = self._replay(_StubJobs({"novel_id": "NOVEL1", "language": "en"}))

        self.assertEqual(
            data,
            {
                "novel_id": "NOVEL1",
                "language": "en",
                "glossary_cache_from": "JOB1",
            },
        )
        cache.import_batches.assert_not_called()
        cache.copy.assert_not_called()

    def test_another_job_type_keeps_its_extra_whole(self) -> None:
        data, cache = self._replay(
            _StubJobs(
                {"url": "https://example.test/novel", "traceback": "kept for a crawl"},
                JobType.NOVEL,
            )
        )

        self.assertEqual(
            data, {"url": "https://example.test/novel", "traceback": "kept for a crawl"}
        )
        cache.copy.assert_not_called()


if __name__ == "__main__":
    unittest.main()
