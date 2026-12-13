"""Regression tests for user-scoped secrets.

This test starts from the pre-F-035 SQLite schema (``PRIMARY KEY (name)``)
and exercises the same startup reconciliation path used by desktop/CLI
installs. It also verifies that two users can use the same secret name after
the upgrade.
"""

from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from sqlalchemy import inspect
from sqlmodel import Session, SQLModel, create_engine, select

from lncrawl.context import ctx
from lncrawl.dao import Secret, User
from lncrawl.exceptions import ServerError
from lncrawl.services.db import DB
from lncrawl.services.secrets import SecretService

USER_ONE = "USER01"
USER_TWO = "USER02"
OLD_SECRET_NAME = "legacy.example"
SHARED_SECRET_NAME = "shared.example"
_MISSING = object()


class SecretsUpgradeTest(unittest.TestCase):
    def setUp(self) -> None:
        self._restore = {}
        self._temp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._temp.name) / "sqlite.db"
        self.url = f"sqlite:///{self.db_path}"

        # Build the current schema, then replace only the secrets table with
        # the old global-name key so the test starts from a real legacy DB.
        pre_engine = create_engine(self.url)
        SQLModel.metadata.create_all(pre_engine)
        with pre_engine.begin() as conn:
            conn.exec_driver_sql("DROP TABLE secrets")
            conn.exec_driver_sql(
                """
                CREATE TABLE secrets (
                    user_id VARCHAR NOT NULL,
                    name VARCHAR(255) NOT NULL,
                    value BLOB NOT NULL,
                    created_at BIGINT NOT NULL,
                    PRIMARY KEY (name),
                    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
                )
                """
            )
            conn.exec_driver_sql("CREATE INDEX ix_secrets_created_at ON secrets (created_at)")
            conn.exec_driver_sql("CREATE INDEX ix_secrets_name ON secrets (name)")
            conn.exec_driver_sql("CREATE INDEX ix_secrets_user_id ON secrets (user_id)")

        with Session(pre_engine) as session:
            session.add_all(
                [
                    User(id=USER_ONE, email="one@example.test", password="unused"),
                    User(id=USER_TWO, email="two@example.test", password="unused"),
                ]
            )
            session.commit()

        with pre_engine.begin() as conn:
            conn.exec_driver_sql(
                "INSERT INTO secrets (user_id, name, value, created_at) VALUES (?, ?, ?, ?)",
                (USER_ONE, OLD_SECRET_NAME, b"legacy-value", 1),
            )
        pre_engine.dispose()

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

    def test_legacy_table_is_rebuilt_and_two_users_can_share_a_name(self) -> None:
        with self.db.engine.connect() as conn:
            inspector = inspect(conn)
            primary_key = inspector.get_pk_constraint("secrets")
            indexes = {index["name"] for index in inspector.get_indexes("secrets")}
        self.assertEqual(tuple(primary_key["constrained_columns"]), ("user_id", "name"))
        self.assertEqual(
            indexes,
            {"ix_secrets_created_at", "ix_secrets_name", "ix_secrets_user_id"},
        )
        self.assertFalse(self.db_path.with_name("sqlite.db.bak").exists())

        with self.db.session() as session:
            legacy = session.exec(
                select(Secret).where(
                    Secret.user_id == USER_ONE,
                    Secret.name == OLD_SECRET_NAME,
                )
            ).one()
        self.assertEqual(legacy.value, b"legacy-value")

        service = SecretService()
        with patch.object(service, "encrypt", side_effect=lambda value: b"enc:" + value):
            service.add(USER_ONE, SHARED_SECRET_NAME, "one")
            service.add(USER_TWO, SHARED_SECRET_NAME, "two")

            self.assertEqual(
                service.get(USER_ONE, SHARED_SECRET_NAME).value,
                b"enc:one",
            )
            self.assertEqual(
                service.get(USER_TWO, SHARED_SECRET_NAME).value,
                b"enc:two",
            )

            # Deleting one user's secret must not remove the other user's row.
            service.delete(USER_ONE, SHARED_SECRET_NAME)
            with self.assertRaises(ServerError):
                service.get(USER_ONE, SHARED_SECRET_NAME)
            self.assertEqual(
                service.get(USER_TWO, SHARED_SECRET_NAME).value,
                b"enc:two",
            )

        with self.db.session() as session:
            rows = session.exec(select(Secret).where(Secret.name == SHARED_SECRET_NAME)).all()
        self.assertEqual(
            {(row.user_id, row.value) for row in rows},
            {(USER_TWO, b"enc:two")},
        )


if __name__ == "__main__":
    unittest.main()
