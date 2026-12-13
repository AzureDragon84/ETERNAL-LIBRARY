"""Contract test for the stale-chapter impact route."""

from types import SimpleNamespace
from typing import Any, Dict
import unittest

from fastapi import FastAPI
from fastapi.testclient import TestClient

from lncrawl.context import ctx
from lncrawl.exceptions import get_exception_handlers
from lncrawl.server.api.novels import router as novels_router
from lncrawl.server.security import ensure_user

NOVEL_ID = "NOVEL1"
USER = SimpleNamespace(id="USER1", role="user")
_MISSING = object()


class _StubNovels:
    def __init__(self) -> None:
        self.calls: list[Dict[str, Any]] = []

    def resolve_id(self, novel_id: str) -> str:
        return novel_id

    def glossary_impact(self, novel_id: str, language: Any = None) -> Dict[str, Any]:
        self.calls.append({"novel_id": novel_id, "language": language})
        return {
            "language": getattr(language, "value", language) or "es",
            "total": 1,
            "terms": ["Lantern"],
            "chapters": [
                {
                    "id": "C1",
                    "serial": 1,
                    "title": "Uno",
                    "terms": [{"source": "Lantern", "used": 1, "current": 2}],
                }
            ],
        }


class GlossaryImpactRouteTest(unittest.TestCase):
    def setUp(self) -> None:
        self._restore = ctx.__dict__.get("novels", _MISSING)
        self.novels = _StubNovels()
        ctx.__dict__["novels"] = self.novels

        app = FastAPI(exception_handlers=get_exception_handlers())
        app.include_router(novels_router, prefix="/api/novel")
        app.dependency_overrides[ensure_user] = lambda: USER
        self.client = TestClient(app)

    def tearDown(self) -> None:
        self.client.close()
        if self._restore is _MISSING:
            ctx.__dict__.pop("novels", None)
        else:
            ctx.__dict__["novels"] = self._restore

    def test_impact_returns_chapters_and_forwards_language(self) -> None:
        response = self.client.get(
            f"/api/novel/{NOVEL_ID}/glossary/impact",
            params={"language": "es"},
        )

        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        self.assertEqual(payload["total"], 1)
        self.assertEqual(payload["chapters"][0]["serial"], 1)
        self.assertEqual(self.novels.calls[0]["novel_id"], NOVEL_ID)
        self.assertEqual(self.novels.calls[0]["language"].value, "es")


if __name__ == "__main__":
    unittest.main()
