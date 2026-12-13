"""Regression tests for per-user access to a novel's latest artifacts.

Run from the project root:

    .venv/bin/python -m unittest discover -s tests -p "test_*.py" -v
"""

from typing import Any, Dict, List, Optional
import unittest

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

from lncrawl.context import ctx
from lncrawl.dao import Artifact, LanguageCode, Novel, OutputFormat, User, UserRole
from lncrawl.exceptions import ServerError, ServerErrors
from lncrawl.server.api import novels
from lncrawl.services.artifacts import ArtifactService

ADMIN_ID = "ADMIN1"
SECOND_ID = "USER01"
NOVEL_ID = "NOVEL1"
ADMIN_EPUB_ID = "ARTA01"
ADMIN_LATEST_EPUB_ID = "ARTB02"
SECOND_EPUB_ID = "ARTC03"
SECOND_MP3_ID = "ARTD04"

_MISSING = object()


class _TestDB:
    def __init__(self, engine):
        self.engine = engine

    def session(self, **kwargs: Any) -> Session:
        return Session(self.engine, expire_on_commit=False, **kwargs)


class _TestNovels:
    def resolve_id(self, novel_id: str) -> str:
        return novel_id


class _TestFiles:
    def exists(self, _path: str) -> bool:
        return False


class _TestUsers:
    def __init__(self, tokens: Dict[str, User]) -> None:
        self.tokens = tokens

    def verify_token(self, token: str, required_scopes: Optional[List[str]] = None) -> User:
        user = self.tokens.get(token)
        if user is None:
            raise ServerErrors.unauthorized
        return user


class NovelArtifactsAccessTest(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        SQLModel.metadata.create_all(self.engine)

        admin = User(
            id=ADMIN_ID,
            email="admin@example.test",
            password="unused",
            role=UserRole.ADMIN,
        )
        second = User(
            id=SECOND_ID,
            email="second@example.test",
            password="unused",
        )
        with Session(self.engine, expire_on_commit=False) as session:
            session.add_all(
                [
                    admin,
                    second,
                    Novel(
                        id=NOVEL_ID,
                        domain="example.test",
                        url="https://example.test/novel",
                        title="Test Novel",
                    ),
                    # Both users have an EPUB at the same timestamp. The admin
                    # has a newer EPUB too, so the second user's query must
                    # scope both the latest-per-format subquery and the outer
                    # join to avoid returning either admin row.
                    Artifact(
                        id=ADMIN_EPUB_ID,
                        novel_id=NOVEL_ID,
                        user_id=ADMIN_ID,
                        language=LanguageCode.english.value,
                        format=OutputFormat.epub,
                        file_name="admin-old.epub",
                        created_at=100,
                        updated_at=100,
                    ),
                    Artifact(
                        id=ADMIN_LATEST_EPUB_ID,
                        novel_id=NOVEL_ID,
                        user_id=ADMIN_ID,
                        language=LanguageCode.english.value,
                        format=OutputFormat.epub,
                        file_name="admin-latest.epub",
                        created_at=200,
                        updated_at=200,
                    ),
                    Artifact(
                        id=SECOND_EPUB_ID,
                        novel_id=NOVEL_ID,
                        user_id=SECOND_ID,
                        language=LanguageCode.english.value,
                        format=OutputFormat.epub,
                        file_name="second.epub",
                        created_at=100,
                        updated_at=100,
                    ),
                    Artifact(
                        id=SECOND_MP3_ID,
                        novel_id=NOVEL_ID,
                        user_id=SECOND_ID,
                        language=LanguageCode.english.value,
                        format=OutputFormat.mp3,
                        file_name="second.mp3",
                        created_at=100,
                        updated_at=100,
                    ),
                ]
            )
            session.commit()

        self._restore: Dict[str, Any] = {}
        for name, value in {
            "db": _TestDB(self.engine),
            "files": _TestFiles(),
            "novels": _TestNovels(),
            "artifacts": ArtifactService(),
            "users": _TestUsers(
                {
                    "admin-token": admin,
                    "second-token": second,
                }
            ),
        }.items():
            self._restore[name] = ctx.__dict__.get(name, _MISSING)
            setattr(ctx, name, value)

        self.app = FastAPI()
        self.app.include_router(novels.router, prefix="/api/novel")
        self.client = TestClient(self.app)

    def tearDown(self) -> None:
        self.client.close()
        self.engine.dispose()
        for name, value in self._restore.items():
            if value is _MISSING:
                ctx.__dict__.pop(name, None)
            else:
                setattr(ctx, name, value)

    def _get_artifacts(self, token: Optional[str] = None) -> Any:
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        return self.client.get(
            f"/api/novel/{NOVEL_ID}/artifacts",
            params={"language": LanguageCode.english.value},
            headers=headers,
        )

    def test_unauthenticated_request_is_rejected(self) -> None:
        response = self._get_artifacts()
        self.assertEqual(response.status_code, 401)

    def test_admin_sees_latest_artifacts_for_all_users(self) -> None:
        response = self._get_artifacts("admin-token")
        self.assertEqual(response.status_code, 200, response.text)

        items = response.json()
        self.assertEqual(
            {item["id"] for item in items},
            {ADMIN_LATEST_EPUB_ID, SECOND_MP3_ID},
        )
        self.assertEqual(
            {item["user_id"] for item in items},
            {ADMIN_ID, SECOND_ID},
        )

    def test_second_user_sees_only_their_own_artifacts(self) -> None:
        response = self._get_artifacts("second-token")
        self.assertEqual(response.status_code, 200, response.text)

        items = response.json()
        self.assertEqual(
            {item["id"] for item in items},
            {SECOND_EPUB_ID, SECOND_MP3_ID},
        )
        self.assertNotIn(ADMIN_EPUB_ID, {item["id"] for item in items})
        self.assertNotIn(ADMIN_LATEST_EPUB_ID, {item["id"] for item in items})

    def test_static_access_accepts_every_owner_of_a_shared_output_path(self) -> None:
        # Two users can build the same deterministic artifact path. The auth
        # lookup must not stop at the first matching row and deny the other
        # owner.
        with Session(self.engine, expire_on_commit=False) as session:
            session.add(
                Artifact(
                    id="ARTE05",
                    novel_id=NOVEL_ID,
                    user_id=SECOND_ID,
                    language=LanguageCode.english.value,
                    format=OutputFormat.epub,
                    file_name="admin-latest.epub",
                )
            )
            session.commit()

        path = "novels/NOVEL1/artifacts/admin-latest.epub"
        for token in ("admin-token", "second-token"):
            user = ctx.users.verify_token(token, [])
            ctx.artifacts.verify_static_access(user, path)

        outsider = User(
            id="USER03",
            email="outsider@example.test",
            password="unused",
        )
        with self.assertRaises(ServerError):
            ctx.artifacts.verify_static_access(outsider, path)
        with self.assertRaises(ServerError):
            ctx.artifacts.verify_static_access(outsider, "novels/NOVEL1/artifacts/missing.epub")


if __name__ == "__main__":
    unittest.main()
