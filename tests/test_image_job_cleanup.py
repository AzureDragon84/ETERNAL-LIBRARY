"""Regression test for legacy image jobs on SQLite startup.

SQLite skips Alembic migrations. An old database can still contain job rows
with the removed image types (30 and 31), and those rows make Job validation
fail. This test forces the SQLite fast path and verifies that bootstrap removes
the rows, clears a dependency on them, and leaves job loading working.
"""

from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

from sqlmodel import Session, SQLModel, create_engine, select

from lncrawl.context import ctx
from lncrawl.dao import Job, JobType, User
from lncrawl.services.db import DB
from lncrawl.services.jobs.service import JobService

USER_ID = "USER01"
KEPT_JOB_ID = "JOB001"
IMAGE_JOB_IDS = ("IMG030", "IMG031")
_MISSING = object()


class ImageJobCleanupTest(unittest.TestCase):
    def setUp(self) -> None:
        self._restore = {}
        self._temp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._temp.name) / "sqlite.db"
        self.url = f"sqlite:///{self.db_path}"

        engine = create_engine(self.url)
        SQLModel.metadata.create_all(engine)
        with Session(engine) as session:
            session.add(User(id=USER_ID, email="user@example.test", password="unused"))
            session.add(
                Job(
                    id=KEPT_JOB_ID,
                    user_id=USER_ID,
                    type=JobType.NOVEL,
                    extra={"url": "https://example.test/novel"},
                )
            )
            session.commit()

        with engine.begin() as conn:
            for job_id, job_type in zip(IMAGE_JOB_IDS, (30, 31)):
                conn.exec_driver_sql(
                    "INSERT INTO jobs ("
                    "id, created_at, updated_at, extra, user_id, parent_job_id, "
                    "depends_on, type, domain, priority, status, is_done, error, "
                    "started_at, finished_at, done, failed, total"
                    ") VALUES (?, 1, 1, '{}', ?, NULL, NULL, ?, NULL, 0, 0, 0, "
                    "NULL, NULL, NULL, 0, 0, 1)",
                    (job_id, USER_ID, job_type),
                )
            conn.exec_driver_sql(
                "UPDATE jobs SET depends_on = ? WHERE id = ?",
                (IMAGE_JOB_IDS[0], KEPT_JOB_ID),
            )
        engine.dispose()

        config = SimpleNamespace(
            db=SimpleNamespace(
                url=self.url,
                pool_size=5,
                pool_timeout=30,
                pool_recycle=3600,
                connect_timeout=10,
            )
        )
        self._set_ctx("config", config)
        self._set_ctx("logger", SimpleNamespace(is_debug=False))
        self.db = DB()
        self._set_ctx("db", self.db)

        # Match the current schema so bootstrap takes its fast path. The job
        # cleanup must still run before that path returns.
        self.db._set_sqlite_user_version(self.db._schema_fingerprint())
        self.db.bootstrap()

    def tearDown(self) -> None:
        self.db.close()
        for name, value in self._restore.items():
            if value is _MISSING:
                ctx.__dict__.pop(name, None)
            else:
                ctx.__dict__[name] = value
        self._temp.cleanup()

    def _set_ctx(self, name: str, value) -> None:
        if name not in self._restore:
            self._restore[name] = ctx.__dict__.get(name, _MISSING)
        ctx.__dict__[name] = value

    def test_old_image_jobs_are_removed_and_jobs_still_load(self) -> None:
        with self.db.engine.connect() as conn:
            image_count = conn.exec_driver_sql(
                "SELECT count(*) FROM jobs WHERE type IN (30, 31)"
            ).scalar()
            kept = conn.exec_driver_sql(
                "SELECT depends_on FROM jobs WHERE id = ?", (KEPT_JOB_ID,)
            ).one()

        self.assertEqual(image_count, 0)
        self.assertIsNone(kept[0])

        # Loading every row exercises the JobType validation that used to fail.
        with self.db.session() as session:
            jobs = session.exec(select(Job)).all()
        self.assertEqual([job.id for job in jobs], [KEPT_JOB_ID])

        page = JobService().list(limit=10)
        self.assertEqual(page.total, 1)
        self.assertEqual(page.items[0].id, KEPT_JOB_ID)


if __name__ == "__main__":
    unittest.main()
