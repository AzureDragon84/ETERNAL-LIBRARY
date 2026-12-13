"""Regression tests for the `/static` auth guard.

The guard used to let an invalid `?token=` escape as an unhandled `HTTPException`,
which reached clients as a 500. These tests keep it an auth error and verify that
a valid token still reaches the mounted static app.
"""

from typing import Any, Optional
import unittest

from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from lncrawl.context import ctx
from lncrawl.dao import User, UserRole
from lncrawl.exceptions import ServerErrors
from lncrawl.server.middleware.staticfiles import StaticFilesGuard

_MISSING = object()
_FILE_PATH = "novels/NOVEL1/chapters/0001.zst"


class _Users:
    def __init__(self, user: User) -> None:
        self.user = user

    def verify_token(self, token: str, required_scopes: Optional[list] = None) -> User:
        if token != "valid-token":
            raise ServerErrors.unauthorized
        return self.user


class _Files:
    def exists(self, path: str) -> bool:
        return path == _FILE_PATH


class _Artifacts:
    def verify_static_access(self, _user: User, _path: str) -> None:
        return None


class StaticFilesGuardTest(unittest.TestCase):
    def setUp(self) -> None:
        user = User(
            id="USER01",
            email="user@example.test",
            password="unused",
            role=UserRole.USER,
        )
        self._restore: dict[str, Any] = {}
        for name, value in {
            "users": _Users(user),
            "files": _Files(),
            "artifacts": _Artifacts(),
        }.items():
            self._restore[name] = ctx.__dict__.get(name, _MISSING)
            setattr(ctx, name, value)

        app = FastAPI()
        app.add_middleware(StaticFilesGuard, prefix="/static")

        @app.get("/static/{file_path:path}")
        def serve(file_path: str, request: Request) -> dict:
            return {"file": file_path, "user": request.scope["user"].id}

        self.client = TestClient(app, raise_server_exceptions=False)

    def tearDown(self) -> None:
        self.client.close()
        for name, value in self._restore.items():
            if value is _MISSING:
                ctx.__dict__.pop(name, None)
            else:
                setattr(ctx, name, value)

    def test_missing_token_is_forbidden(self) -> None:
        response = self.client.get(f"/static/{_FILE_PATH}")
        self.assertEqual(response.status_code, 403, response.text)

    def test_invalid_token_is_unauthorized_not_server_error(self) -> None:
        response = self.client.get(f"/static/{_FILE_PATH}?token=bad")
        self.assertEqual(response.status_code, 401, response.text)

    def test_valid_token_reaches_static_app(self) -> None:
        response = self.client.get(f"/static/{_FILE_PATH}?token=valid-token")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(
            response.json(),
            {"file": _FILE_PATH, "user": "USER01"},
        )


if __name__ == "__main__":
    unittest.main()
