"""A batch failed on restart cancels the children that never ran.

`fail_interrupted` marks a running parent failed after a server restart. Its
pending grandchildren pointed at that parent as their root, so the runner
could neither run them nor cancel them as dangling: they stayed pending
forever. Now the whole not-done subtree is canceled with the parent.
"""

from contextlib import contextmanager
from types import SimpleNamespace
import unittest

from sqlmodel import Session, SQLModel, create_engine

from lncrawl.context import ctx
from lncrawl.dao import Job, JobStatus, JobType, User
from lncrawl.services.jobs.service import JobService

_MISSING = object()
USER_ID = "USER1"
NOW = 1_700_000_000_000


class JobRestartCleanupTest(unittest.TestCase):
    def setUp(self) -> None:
        self._restore = {name: ctx.__dict__.get(name, _MISSING) for name in ("db", "logger")}
        self.engine = create_engine("sqlite://")
        SQLModel.metadata.create_all(self.engine, tables=[User.__table__, Job.__table__])

        @contextmanager
        def session():
            with Session(self.engine) as sess:
                yield sess

        ctx.__dict__["db"] = type("TestDB", (), {"session": staticmethod(session)})()
        ctx.__dict__["logger"] = SimpleNamespace(warn=lambda *_a, **_k: None)

        with Session(self.engine) as sess:
            sess.add(User(id=USER_ID, password="x", email="user@example.test"))
            # Root batch, interrupted mid-run: 2 of 3 units done, 1 failed.
            sess.add(
                Job(
                    id="ROOT1",
                    user_id=USER_ID,
                    type=JobType.CHAPTER_BATCH,
                    status=JobStatus.RUNNING,
                    started_at=NOW - 60_000,
                    done=2,
                    failed=1,
                    total=3,
                    extra={},
                )
            )
            sess.add_all([
                # Finished before the restart: untouched.
                Job(id="DONE1", user_id=USER_ID, parent_job_id="ROOT1", type=JobType.CHAPTER,
                    status=JobStatus.SUCCESS, is_done=True, started_at=NOW - 50_000,
                    finished_at=NOW - 40_000, done=1, total=1, extra={}),
                # Never ran. Canceled with the parent.
                Job(id="CHILD1", user_id=USER_ID, parent_job_id="ROOT1", type=JobType.CHAPTER,
                    status=JobStatus.PENDING, extra={}),
                Job(id="GRAND1", user_id=USER_ID, parent_job_id="CHILD1", type=JobType.NOVEL,
                    status=JobStatus.PENDING, extra={}),
                # Unrelated pending root: untouched.
                Job(id="OTHER1", user_id=USER_ID, type=JobType.NOVEL,
                    status=JobStatus.PENDING, extra={}),
                # Claimed after this process started: not an orphan.
                Job(id="FRESH1", user_id=USER_ID, type=JobType.NOVEL,
                    status=JobStatus.RUNNING, started_at=NOW, extra={}),
            ])
            sess.commit()

        self.service = JobService()

    def tearDown(self) -> None:
        self.engine.dispose()
        for name, value in self._restore.items():
            if value is _MISSING:
                ctx.__dict__.pop(name, None)
            else:
                ctx.__dict__[name] = value

    def _job(self, job_id: str) -> Job:
        with Session(self.engine) as sess:
            return sess.get(Job, job_id)

    def test_children_of_a_failed_batch_are_canceled_with_the_parent(self) -> None:
        self.assertEqual(self.service.fail_interrupted(NOW), 1)

        parent = self._job("ROOT1")
        self.assertEqual(parent.status, JobStatus.FAILED)
        self.assertTrue(parent.is_done)
        self.assertIn("restarted", parent.error)

        for job_id in ("CHILD1", "GRAND1"):
            child = self._job(job_id)
            self.assertEqual(child.status, JobStatus.CANCELED, job_id)
            self.assertTrue(child.is_done, job_id)
            self.assertEqual(child.error, "Canceled by one of the parent", job_id)
            self.assertIsNotNone(child.finished_at, job_id)

        self.assertEqual(self._job("DONE1").status, JobStatus.SUCCESS)
        self.assertEqual(self._job("OTHER1").status, JobStatus.PENDING)
        self.assertFalse(self._job("OTHER1").is_done)
        self.assertEqual(self._job("FRESH1").status, JobStatus.RUNNING)


if __name__ == "__main__":
    unittest.main()
