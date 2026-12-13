"""Contract tests for the free glossary candidate preview.

The preview route mines locally and must not create a job or call the model.
These tests use a stub service so the route's body, query, and response shape
are checked without a database or chapter files.
"""

from types import SimpleNamespace
from typing import Any, Dict
import unittest
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from lncrawl.context import ctx
from lncrawl.dao import LanguageCode
from lncrawl.exceptions import get_exception_handlers
from lncrawl.server.api.novels import router as novels_router
from lncrawl.server.security import ensure_user
from lncrawl.services.novels import NovelService

NOVEL_ID = "NOVEL1"
USER = SimpleNamespace(id="USER1", role="user")

_MISSING = object()


class _StubNovels:
    def __init__(self) -> None:
        self.calls: list[Dict[str, Any]] = []

    def resolve_id(self, novel_id: str) -> str:
        return novel_id

    def preview_glossary(
        self, novel_id: str, language: Any = None, **kwargs: Any
    ) -> Dict[str, Any]:
        self.calls.append({"novel_id": novel_id, "language": language, **kwargs})
        return {
            "extractor": kwargs["extractor"],
            "chapter_count": 2,
            "mined": 3,
            "selected": 2,
            "rejected": 1,
            "max_candidates": kwargs["max_candidates"] or 300,
            "batches": 1,
            "gates": {"suffix": 2},
            "terms": [
                {
                    "zh": "青云宗",
                    "freq": 4,
                    "first_serial": 1,
                    "last_serial": 2,
                    "contexts": ["青云宗外"],
                }
            ],
            "notes": [],
        }


class GlossaryPreviewRouteTest(unittest.TestCase):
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

    def test_preview_forwards_options_without_a_job_or_model(self) -> None:
        response = self.client.post(
            f"/api/novel/{NOVEL_ID}/glossary/preview",
            params={"language": "en"},
            json={
                "chapter_limit": 20,
                "extractor": "hybrid",
                "ngram_min_freq": 3,
                "max_candidates": 500,
                "min_frequency": 4,
            },
        )

        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        self.assertEqual(payload["selected"], 2)
        self.assertEqual(payload["terms"][0]["zh"], "青云宗")
        self.assertEqual(self.novels.calls[0]["chapter_limit"], 20)
        self.assertEqual(self.novels.calls[0]["extractor"], "hybrid")
        self.assertEqual(self.novels.calls[0]["ngram_min_freq"], 3)
        self.assertEqual(self.novels.calls[0]["max_candidates"], 500)
        self.assertEqual(self.novels.calls[0]["min_frequency"], 4)

    def test_preview_rejects_an_unknown_extractor(self) -> None:
        response = self.client.post(
            f"/api/novel/{NOVEL_ID}/glossary/preview",
            json={"extractor": "bogus"},
        )

        self.assertEqual(response.status_code, 422)
        self.assertFalse(self.novels.calls)


class GlossaryPreviewServiceTest(unittest.TestCase):
    def test_service_mines_without_a_model_or_write(self) -> None:
        service = NovelService()
        service.get = lambda *args, **kwargs: SimpleNamespace(
            id=NOVEL_ID,
            language="zh",
        )  # type: ignore[method-assign]
        service._load_glossary_chapters = lambda *args, **kwargs: [
            (1, "青云宗 青云宗 青云宗 赵辰 赵辰")
        ]  # type: ignore[method-assign]
        service.list_glossaries = lambda *args, **kwargs: {}  # type: ignore[method-assign]

        result = service.preview_glossary(
            NOVEL_ID,
            LanguageCode("en"),
            extractor="hybrid",
            min_frequency=1,
            max_candidates=10,
        )

        self.assertEqual(result["chapter_count"], 1)
        self.assertGreaterEqual(result["selected"], 1)
        self.assertTrue(result["terms"])
        self.assertGreaterEqual(result["terms"][0]["last_serial"], 1)
        self.assertNotIn("status", result["terms"][0])

    def test_preview_excludes_saved_and_rejected_terms(self) -> None:
        service = NovelService()
        service.get = lambda *args, **kwargs: SimpleNamespace(
            id=NOVEL_ID,
            language="zh",
        )  # type: ignore[method-assign]
        service._load_glossary_chapters = lambda *args, **kwargs: [(1, "Saved Bad New")]  # type: ignore[method-assign]
        service.list_glossaries = lambda *args, **kwargs: {  # type: ignore[method-assign]
            "es": {"terms": {"Saved": "guardado"}, "rejected": ["Bad"]}
        }
        seen: Dict[str, Any] = {}

        def fake_mine(*args: Any, **kwargs: Any) -> list:
            seen.update(kwargs)
            return []

        with patch("lncrawl.services.novels.glossary_service.mine", side_effect=fake_mine):
            service.preview_glossary(NOVEL_ID, LanguageCode("es"), max_candidates=10)

        self.assertEqual(set(seen["exclude"]), {"Saved", "Bad"})


if __name__ == "__main__":
    unittest.main()
