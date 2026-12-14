"""The paid batches of a glossary job live in their own table.

A partial run keeps them so a replay pays only for the batches that never
answered. They stay out of `Job.extra`, so no job reply carries them, and they
leave when the job is deleted.
"""

from contextlib import contextmanager
import unittest

import sqlmodel as sq
from sqlmodel import Session, SQLModel, create_engine

from lncrawl.context import ctx
from lncrawl.dao import GlossaryBatchCache, Job, JobType
from lncrawl.services.jobs import batch_cache
from lncrawl.services.jobs.service import JobService

JOB = "JOB1"
OTHER = "JOB2"
_MISSING = object()


class BatchCacheTest(unittest.TestCase):
    def setUp(self) -> None:
        self._restore = ctx.__dict__.get("db", _MISSING)
        self.engine = create_engine("sqlite://")
        SQLModel.metadata.create_all(
            self.engine,
            tables=[Job.__table__, GlossaryBatchCache.__table__],
        )

        @contextmanager
        def session():
            with Session(self.engine) as sess:
                yield sess

        ctx.__dict__["db"] = type("TestDB", (), {"session": staticmethod(session)})()

    def tearDown(self) -> None:
        self.engine.dispose()
        if self._restore is _MISSING:
            ctx.__dict__.pop("db", None)
        else:
            ctx.__dict__["db"] = self._restore

    def _stored(self, job_id: str = JOB) -> int:
        with Session(self.engine) as sess:
            return len(
                sess.exec(
                    sq.select(GlossaryBatchCache).where(sq.col(GlossaryBatchCache.job_id) == job_id)
                ).all()
            )

    def test_a_saved_batch_comes_back_in_order(self) -> None:
        for index in range(3):
            batch_cache.save(JOB, f"key-{index}", {"term": str(index)})

        self.assertEqual(
            batch_cache.load(JOB),
            {"key-0": {"term": "0"}, "key-1": {"term": "1"}, "key-2": {"term": "2"}},
        )

    def test_the_same_prompt_replaces_its_row(self) -> None:
        batch_cache.save(JOB, "key", {"term": "old"})
        batch_cache.save(JOB, "key", {"term": "new"})

        self.assertEqual(self._stored(), 1)
        self.assertEqual(batch_cache.load(JOB), {"key": {"term": "new"}})

    def test_a_copy_gives_a_replayed_job_the_same_batches(self) -> None:
        batch_cache.save(JOB, "key", {"term": "ship"})

        batch_cache.copy(JOB, OTHER)

        self.assertEqual(batch_cache.load(OTHER), {"key": {"term": "ship"}})
        self.assertEqual(batch_cache.load(JOB), {"key": {"term": "ship"}})

    def test_a_legacy_cache_moves_out_of_the_job_extra(self) -> None:
        batch_cache.import_batches(JOB, {"key": {"term": "ship"}, "bad": "skip"})

        self.assertEqual(batch_cache.load(JOB), {"key": {"term": "ship"}})

    def test_clear_forgets_one_job_only(self) -> None:
        batch_cache.save(JOB, "key", {"term": "ship"})
        batch_cache.save(OTHER, "key", {"term": "ship"})

        batch_cache.clear(JOB)

        self.assertEqual(batch_cache.load(JOB), {})
        self.assertEqual(self._stored(OTHER), 1)

    def test_a_deleted_job_takes_its_batches_with_it(self) -> None:
        with Session(self.engine) as sess:
            sess.add(Job(id=JOB, user_id="USER1", type=JobType.GLOSSARY))
            sess.commit()
        batch_cache.save(JOB, "key", {"term": "ship"})

        JobService().delete(JOB)

        self.assertEqual(self._stored(), 0)


if __name__ == "__main__":
    unittest.main()
