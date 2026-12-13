"""Contract test for the glossary review save route.

The route only forwards the review rows and the revision, so the service is
stubbed here. The store behaviour lives in `test_glossary_csv.py`.
"""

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
USER = SimpleNamespace(id="USER1", role="admin")
_MISSING = object()


def _entry(review: Dict[str, Dict[str, str]]) -> Dict[str, Any]:
    return {
        "terms": {"Lantern": "linterna"},
        "details": {},
        "rejected": [],
        "rejections": {},
        "versions": {"Lantern": 1},
        "locked": [],
        "review": review,
        "revision": 8,
    }


class _StubNovels:
    def __init__(self) -> None:
        self.saved: Dict[str, Any] = {}

    def resolve_id(self, novel_id: str) -> str:
        return novel_id

    def set_glossary_review(
        self,
        novel_id: str,
        language: Any,
        review: Dict[str, Dict[str, str]],
        revision: int,
    ) -> Dict[str, Any]:
        self.saved = {
            "novel_id": novel_id,
            "language": getattr(language, "value", language),
            "review": review,
            "revision": revision,
        }
        return _entry(review)


class GlossaryReviewRouteTest(unittest.TestCase):
    def setUp(self) -> None:
        self._restore: Dict[str, Any] = {}
        self.novels = _StubNovels()
        for name, value in {
            "novels": self.novels,
            "tier": SimpleNamespace(translation_enabled=lambda _user: True),
        }.items():
            self._restore[name] = ctx.__dict__.get(name, _MISSING)
            ctx.__dict__[name] = value

        app = FastAPI(exception_handlers=get_exception_handlers())
        app.include_router(novels_router, prefix="/api/novel")
        app.dependency_overrides[ensure_user] = lambda: USER
        self.client = TestClient(app)

    def tearDown(self) -> None:
        self.client.close()
        for name, value in self._restore.items():
            if value is _MISSING:
                ctx.__dict__.pop(name, None)
            else:
                ctx.__dict__[name] = value

    def test_route_saves_the_review_rows(self) -> None:
        response = self.client.post(
            f"/api/novel/{NOVEL_ID}/glossary/review",
            params={"language": "es"},
            json={"review": {"Lantern": {"call": "keep", "reason": "main prop"}}, "revision": 7},
        )

        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(self.novels.saved["novel_id"], NOVEL_ID)
        self.assertEqual(self.novels.saved["language"], "es")
        self.assertEqual(self.novels.saved["revision"], 7)
        self.assertEqual(
            self.novels.saved["review"], {"Lantern": {"call": "keep", "reason": "main prop"}}
        )
        self.assertEqual(
            response.json()["review"], {"Lantern": {"call": "keep", "reason": "main prop"}}
        )

    def test_route_needs_a_revision(self) -> None:
        response = self.client.post(
            f"/api/novel/{NOVEL_ID}/glossary/review",
            params={"language": "es"},
            json={"review": {"Lantern": {"call": "keep"}}},
        )

        self.assertEqual(response.status_code, 422)

    def test_a_tier_without_translation_cannot_save(self) -> None:
        ctx.__dict__["tier"] = SimpleNamespace(translation_enabled=lambda _user: False)

        response = self.client.post(
            f"/api/novel/{NOVEL_ID}/glossary/review",
            params={"language": "es"},
            json={"review": {}, "revision": 7},
        )

        self.assertEqual(response.status_code, 403, response.text)
        self.assertEqual(self.novels.saved, {})


if __name__ == "__main__":
    unittest.main()
