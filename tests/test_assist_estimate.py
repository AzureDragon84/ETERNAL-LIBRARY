"""Contract tests for POST /assist/estimate.

The endpoint is a thin wrapper around `services.calculator.estimate`; these
tests pin the two things it adds: the typed `TranslationEstimate` response
model and the 400 conversion for the calculator's input errors.

Run from the project root:

    .venv/bin/python -m unittest discover -s tests -p "test_*.py" -v
"""

from types import SimpleNamespace
from typing import Any, Dict
import unittest

from fastapi import FastAPI
from fastapi.testclient import TestClient

from lncrawl.context import ctx
from lncrawl.dao import Novel
from lncrawl.exceptions import get_exception_handlers
from lncrawl.server.api import assist

NOVEL_ID = "NOVEL1"
CHAPTER_TEXT = "<p>" + ("The lantern flickered over the old ledger. " * 40) + "</p>"

ESTIMATE_KEYS = {
    "novel_id",
    "novel_title",
    "operation",
    "model",
    "profile",
    "language",
    "chapters",
    "chapter_serials",
    "per_chapter",
    "total_input",
    "total_output",
    "total_reserved",
    "requests",
    "chapters_per_request",
    "groups",
    "fits_rpd",
    "rpd_capacity",
    "eta_seconds",
    "warnings",
}

PER_CHAPTER_KEYS = {"input_tokens", "output_tokens", "reserve"}

TRANSLATOR = SimpleNamespace(
    model="gemini-3.1-flash-lite",
    summary_model="gemini-3.5-flash-lite",
    max_output_tokens=16_000,
    summary_max_output_tokens=32_000,
    request_token_budget=60_000,
    quota_rpm_factor=0.75,
    quota_tpm_factor=0.9,
    quota_rpd_factor=1.0,
    summary_chapters_per_request=25,
    censor=False,
    target_language="en",
)

_MISSING = object()


class _StubNovels:
    def get(self, novel_id: str, language: Any = None) -> Novel:
        return Novel(
            id=NOVEL_ID,
            domain="example.test",
            url="https://example.test/novel",
            title="Estimate Novel",
        )


class _StubChapters:
    def find(self, novel_id: str, serial: int) -> SimpleNamespace:
        return SimpleNamespace(
            serial=serial,
            is_available=True,
            content_file=f"novels/{novel_id}/{serial}.txt",
        )


class _StubFiles:
    def load_text(self, _path: str) -> str:
        return CHAPTER_TEXT


class _StubLLM:
    is_fake = True
    store = SimpleNamespace(projects=lambda: [])


class AssistEstimateTest(unittest.TestCase):
    def setUp(self) -> None:
        self._restore: Dict[str, Any] = {}
        for name, value in {
            "novels": _StubNovels(),
            "chapters": _StubChapters(),
            "files": _StubFiles(),
            "llm": _StubLLM(),
            "config": SimpleNamespace(translator=TRANSLATOR),
        }.items():
            self._restore[name] = ctx.__dict__.get(name, _MISSING)
            ctx.__dict__[name] = value

        app = FastAPI(exception_handlers=get_exception_handlers())
        # `lncrawl.server.api` re-exports the router itself as `assist`.
        app.include_router(assist, prefix="/api/assist")
        self.client = TestClient(app)

    def tearDown(self) -> None:
        self.client.close()
        for name, value in self._restore.items():
            if value is _MISSING:
                ctx.__dict__.pop(name, None)
            else:
                ctx.__dict__[name] = value

    def _estimate(self, serials: list) -> Any:
        return self.client.post(
            "/api/assist/estimate",
            json={
                "novel_id": NOVEL_ID,
                "chapter_serials": serials,
                "target_language": "fr",
            },
        )

    def test_returns_the_typed_estimate_payload(self) -> None:
        response = self._estimate([1, 2])
        self.assertEqual(response.status_code, 200, response.text)

        payload = response.json()
        # A response_model that drops or adds a field must fail here.
        self.assertEqual(set(payload), ESTIMATE_KEYS)
        self.assertEqual(payload["novel_id"], NOVEL_ID)
        self.assertEqual(payload["novel_title"], "Estimate Novel")
        self.assertEqual(payload["operation"], "translate")
        self.assertEqual(payload["language"], "fr")
        self.assertEqual(payload["model"], TRANSLATOR.model)
        self.assertEqual(payload["profile"], "")
        self.assertEqual(payload["chapter_serials"], [1, 2])
        self.assertEqual(payload["chapters"], 2)
        self.assertEqual(payload["requests"], 2)
        self.assertEqual(payload["groups"], [1, 1])
        self.assertEqual(payload["chapters_per_request"], 1)
        self.assertIsInstance(payload["fits_rpd"], bool)
        self.assertIsInstance(payload["eta_seconds"], int)
        self.assertIsInstance(payload["warnings"], list)

        self.assertEqual(set(payload["per_chapter"]), PER_CHAPTER_KEYS)
        for value in payload["per_chapter"].values():
            self.assertIsInstance(value, int)
        self.assertGreater(payload["total_input"], 0)
        self.assertGreater(payload["total_reserved"], payload["total_input"])

    def test_empty_serials_is_a_400_not_a_500(self) -> None:
        response = self._estimate([])
        self.assertEqual(response.status_code, 400, response.text)

        payload = response.json()
        self.assertEqual(payload["error"], "Invalid request")
        self.assertEqual(payload["detail"], "Pick at least one chapter")


if __name__ == "__main__":
    unittest.main()
