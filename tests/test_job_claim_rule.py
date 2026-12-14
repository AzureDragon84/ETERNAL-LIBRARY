"""Translation holds its ceiling while another type has work waiting.

When a summary waits for its own ceiling, the free thread goes to that summary
instead of starting one more translation. A type that is not translation takes
the free thread over its own ceiling, so no worker sits idle.
"""

from contextlib import contextmanager
from threading import Event
from types import SimpleNamespace
import unittest

from sqlmodel import Session, SQLModel, create_engine

from lncrawl.context import ctx
from lncrawl.dao import Job, JobStatus, JobType, User
from lncrawl.services.jobs.service import JobService
from lncrawl.services.scheduler import runner as runner_module

_MISSING = object()
USER_ID = "USER1"


class JobClaimRuleTest(unittest.TestCase):
    def setUp(self) -> None:
        self._restore = {
            name: ctx.__dict__.get(name, _MISSING)
            for name in ("db", "jobs", "config", "sources")
        }
        self.engine = create_engine("sqlite://")
        SQLModel.metadata.create_all(self.engine, tables=[User.__table__, Job.__table__])

        @contextmanager
        def session():
            with Session(self.engine) as sess:
                yield sess

        ctx.__dict__["db"] = type("TestDB", (), {"session": staticmethod(session)})()
        ctx.__dict__["jobs"] = JobService()
        ctx.__dict__["config"] = SimpleNamespace(
            crawler=SimpleNamespace(
                translation_jobs=8,
                summary_jobs=2,
                crawl_jobs=4,
                artifact_jobs=1,
            )
        )
        ctx.__dict__["sources"] = SimpleNamespace(max_jobs=lambda _domain: 4)
        runner_module._queue.clear()

        with Session(self.engine) as sess:
            sess.add(User(id=USER_ID, password="x", email="user@example.test"))
            sess.add_all(
                [
                    Job(
                        id=f"TRANSL{index}",
                        user_id=USER_ID,
                        type=JobType.CHAPTER_TRANSLATION,
                        status=JobStatus.PENDING,
                        extra={},
                    )
                    for index in range(1, 10)
                ]
                + [
                    Job(
                        id=f"SUMMARY{index}",
                        user_id=USER_ID,
                        type=JobType.SUMMARY,
                        status=JobStatus.PENDING,
                        extra={},
                    )
                    for index in range(1, 4)
                ]
            )
            sess.commit()

    def tearDown(self) -> None:
        runner_module._queue.clear()
        self.engine.dispose()
        for name, value in self._restore.items():
            if value is _MISSING:
                ctx.__dict__.pop(name, None)
            else:
                ctx.__dict__[name] = value

    def _claim(self, job_id: str, job_type: JobType) -> None:
        runner_module._queue[job_id] = runner_module._Claim(
            Event(), USER_ID, None, 0, job_type
        )

    def _claim_to_ceilings(self) -> None:
        for index in range(1, 9):
            self._claim(f"TRANSL{index}", JobType.CHAPTER_TRANSLATION)
        for index in range(1, 3):
            self._claim(f"SUMMARY{index}", JobType.SUMMARY)

    def test_free_thread_goes_to_the_waiting_type(self) -> None:
        self._claim_to_ceilings()

        # The old elastic pass would find the ninth translation here.
        elastic = ctx.jobs._pending(False, skip_job_ids=runner_module._queue.keys())
        self.assertEqual(elastic.id, "TRANSL9")

        claimed = runner_module.JobRunner._claim_next(Event(), False)

        self.assertIsNotNone(claimed)
        self.assertEqual(claimed[0].id, "SUMMARY3")
        self.assertEqual(claimed[0].type, JobType.SUMMARY)

    def test_other_type_takes_the_thread_over_its_own_ceiling(self) -> None:
        with Session(self.engine) as sess:
            for index in range(1, 4):
                sess.delete(sess.get(Job, f"SUMMARY{index}"))
            sess.add_all(
                [
                    Job(
                        id=f"CRAWL{index}",
                        user_id=USER_ID,
                        type=JobType.CHAPTER,
                        status=JobStatus.PENDING,
                        updated_at=1,
                        extra={},
                    )
                    for index in range(1, 6)
                ]
            )
            sess.commit()
        self._claim_to_ceilings()
        for index in range(1, 5):
            self._claim(f"CRAWL{index}", JobType.CHAPTER)

        claimed = runner_module.JobRunner._claim_next(Event(), False)

        self.assertIsNotNone(claimed)
        self.assertEqual(claimed[0].id, "CRAWL5")

    def test_free_thread_takes_translation_when_nothing_else_waits(self) -> None:
        with Session(self.engine) as sess:
            for index in range(1, 4):
                sess.delete(sess.get(Job, f"SUMMARY{index}"))
            sess.commit()
        self._claim_to_ceilings()

        claimed = runner_module.JobRunner._claim_next(Event(), False)
        self.assertIsNotNone(claimed)
        self.assertEqual(claimed[0].id, "TRANSL9")


if __name__ == "__main__":
    unittest.main()
