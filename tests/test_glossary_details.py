"""Contract tests for the G5 glossary details.

`GET /novel/{id}/glossaries` keeps its flat `{language: {term: translation}}`
shape by default. With `?details=true` each language becomes
`{terms, details}` so the validator's rich records (type, aliases, gender,
status, notes) can be shown beside the terms. The PUT contract is untouched:
it still reads and returns the flat map.

Run from the project root:

    .venv/bin/python -m unittest discover -s tests -p "test_*.py" -v
"""

from types import SimpleNamespace
from typing import Any, Dict, List, Optional
import unittest

from fastapi import FastAPI
from fastapi.testclient import TestClient

from lncrawl.context import ctx
from lncrawl.exceptions import get_exception_handlers
from lncrawl.server.api.novels import router as novels_router
from lncrawl.server.models import BuildGlossaryRequest
from lncrawl.server.security import ensure_user
from lncrawl.services.glossary import Candidate, existing_candidates, merge_details, validate

NOVEL_ID = "NOVEL1"
TERMS = {"lantern": "lanterne", "ledger": "registre"}
DETAILS = {
    "lantern": {"type": "item", "aliases": ["lamp"], "status": "approved"},
    "ledger": {"type": "item", "gender": "m"},
}
ADMIN = SimpleNamespace(id="ADMIN1", role="admin")

_MISSING = object()


class _StubNovels:
    def __init__(self) -> None:
        self.saved: Optional[Dict[str, Any]] = None
        self.lock: Optional[Dict[str, Any]] = None
        self.allowed: Optional[Dict[str, Any]] = None
        self.merged: Optional[Dict[str, Any]] = None
        self.exported: Optional[Dict[str, Any]] = None
        self.imported: Optional[Dict[str, Any]] = None

    def resolve_id(self, novel_id: str) -> str:
        return novel_id

    def _entry(self, locked: Optional[List[str]] = None) -> Dict[str, Any]:
        return {
            "terms": dict(TERMS),
            "details": dict(DETAILS),
            "rejected": ["ghost"],
            "versions": {"lantern": 3, "ledger": 1},
            "locked": locked or [],
            "revision": 43,
        }

    def list_glossaries(
        self,
        novel_id: str,
        language: Any = None,
        include_details: bool = False,
    ) -> Dict[str, Any]:
        if include_details:
            return {
                "fr": {
                    "terms": dict(TERMS),
                    "details": dict(DETAILS),
                    "rejected": ["ghost"],
                    "versions": {"lantern": 3, "ledger": 1},
                    "locked": ["lantern"],
                    "revision": 42,
                }
            }
        return {"fr": dict(TERMS)}

    def update_glossary(
        self,
        novel_id: str,
        language: Any,
        terms: Dict[str, str],
        **kwargs: Any,
    ) -> Dict[str, str]:
        self.saved = {
            "novel_id": novel_id,
            "language": getattr(language, "value", language),
            "terms": dict(terms),
            "revision": kwargs.get("expected_revision"),
        }
        return dict(terms)

    def export_glossary(self, novel_id: str, language: Any = None):
        self.exported = {
            "novel_id": novel_id,
            "language": getattr(language, "value", language),
        }
        return "\ufeffzh,en\nlantern,lanterne\n", f"glossary-{novel_id}-fr.csv"

    def import_glossary(
        self,
        novel_id: str,
        language: Any,
        text: Any,
        expected_revision: Optional[int] = None,
    ) -> Dict[str, Any]:
        self.imported = {
            "novel_id": novel_id,
            "language": getattr(language, "value", language),
            "csv": bytes(text).decode("utf-8-sig"),
            "revision": expected_revision,
        }
        return {
            "added": 1,
            "updated": 0,
            "unchanged": 0,
            "skipped_locked": 1,
            "rejected": 0,
            "revision": 44,
            "warnings": ["lantern: skipped because the term is locked"],
        }

    def set_glossary_lock(
        self,
        novel_id: str,
        language: Any,
        source: str,
        locked: bool,
        revision: int,
    ) -> Dict[str, Any]:
        self.lock = {
            "novel_id": novel_id,
            "language": getattr(language, "value", language),
            "source": source,
            "locked": locked,
            "revision": revision,
        }
        return self._entry([source] if locked else [])

    def allow_rejected(
        self,
        novel_id: str,
        language: Any,
        term: str,
        revision: int,
    ) -> Dict[str, Any]:
        self.allowed = {
            "novel_id": novel_id,
            "language": getattr(language, "value", language),
            "term": term,
            "revision": revision,
        }
        return self._entry()

    def merge_glossary_terms(
        self,
        novel_id: str,
        language: Any,
        source: str,
        target: str,
        revision: int,
    ) -> Dict[str, Any]:
        self.merged = {
            "novel_id": novel_id,
            "language": getattr(language, "value", language),
            "source": source,
            "target": target,
            "revision": revision,
        }
        return {**self._entry(), "rejected": [source], "usage_moved": 2}


class GlossaryDetailsTest(unittest.TestCase):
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
        app.dependency_overrides[ensure_user] = lambda: ADMIN
        self.client = TestClient(app)

    def tearDown(self) -> None:
        self.client.close()
        for name, value in self._restore.items():
            if value is _MISSING:
                ctx.__dict__.pop(name, None)
            else:
                ctx.__dict__[name] = value

    def test_default_stays_flat(self) -> None:
        response = self.client.get(f"/api/novel/{NOVEL_ID}/glossaries")
        self.assertEqual(response.status_code, 200, response.text)

        payload = response.json()
        self.assertEqual(payload, {"fr": TERMS})
        self.assertNotIn("details", payload["fr"])

    def test_details_returns_terms_beside_details(self) -> None:
        response = self.client.get(
            f"/api/novel/{NOVEL_ID}/glossaries",
            params={"details": "true"},
        )
        self.assertEqual(response.status_code, 200, response.text)

        payload = response.json()
        self.assertEqual(
            set(payload["fr"]),
            {
                "terms",
                "details",
                "rejected",
                "rejections",
                "versions",
                "locked",
                "review",
                "revision",
            },
        )
        self.assertEqual(payload["fr"]["terms"], TERMS)
        self.assertEqual(payload["fr"]["details"], DETAILS)
        self.assertEqual(payload["fr"]["versions"], {"lantern": 3, "ledger": 1})
        self.assertEqual(payload["fr"]["revision"], 42)
        self.assertEqual(payload["fr"]["rejected"], ["ghost"])
        self.assertEqual(payload["fr"]["locked"], ["lantern"])

    def test_put_keeps_the_flat_contract(self) -> None:
        response = self.client.put(
            f"/api/novel/{NOVEL_ID}/glossary",
            params={"language": "fr"},
            json=TERMS,
        )
        self.assertEqual(response.status_code, 200, response.text)

        # The request body is the flat term map, not `{terms: ...}`.
        self.assertEqual(self.novels.saved["terms"], TERMS)
        self.assertEqual(self.novels.saved["language"], "fr")
        self.assertEqual(response.json(), TERMS)

    def test_put_forwards_the_revision_precondition(self) -> None:
        response = self.client.put(
            f"/api/novel/{NOVEL_ID}/glossary",
            params={"language": "fr", "revision": 42},
            json=TERMS,
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(self.novels.saved["revision"], 42)

    def test_lock_returns_the_full_entry_and_forwards_the_body(self) -> None:
        response = self.client.post(
            f"/api/novel/{NOVEL_ID}/glossary/lock",
            params={"language": "fr"},
            json={"source": "lantern", "locked": True, "revision": 42},
        )
        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        self.assertEqual(payload["locked"], ["lantern"])
        self.assertEqual(payload["revision"], 43)
        self.assertEqual(
            self.novels.lock,
            {
                "novel_id": NOVEL_ID,
                "language": "fr",
                "source": "lantern",
                "locked": True,
                "revision": 42,
            },
        )

    def test_merge_returns_the_entry_and_forwards_the_terms(self) -> None:
        response = self.client.post(
            f"/api/novel/{NOVEL_ID}/glossary/merge",
            params={"language": "fr"},
            json={"source": "lamp", "target": "lantern", "revision": 42},
        )
        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        self.assertEqual(payload["rejected"], ["lamp"])
        self.assertEqual(payload["usage_moved"], 2)
        self.assertEqual(
            self.novels.merged,
            {
                "novel_id": NOVEL_ID,
                "language": "fr",
                "source": "lamp",
                "target": "lantern",
                "revision": 42,
            },
        )

    def test_export_returns_a_csv_attachment(self) -> None:
        response = self.client.get(
            f"/api/novel/{NOVEL_ID}/glossary/export",
            params={"language": "fr"},
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIn("text/csv", response.headers["content-type"])
        self.assertIn("attachment", response.headers["content-disposition"])
        self.assertIn("glossary-NOVEL1-fr.csv", response.headers["content-disposition"])
        self.assertTrue(response.content.startswith(b"\xef\xbb\xbf"))
        self.assertEqual(self.novels.exported, {"novel_id": NOVEL_ID, "language": "fr"})

    def test_import_forwards_the_csv_body_language_and_revision(self) -> None:
        csv_text = "\ufeffzh,en\nlantern,lanterne\n"
        response = self.client.post(
            f"/api/novel/{NOVEL_ID}/glossary/import",
            params={"language": "fr", "revision": 42},
            content=csv_text.encode("utf-8"),
            headers={"Content-Type": "text/csv"},
        )
        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        self.assertEqual(payload["skipped_locked"], 1)
        self.assertEqual(payload["revision"], 44)
        self.assertEqual(
            self.novels.imported,
            {
                "novel_id": NOVEL_ID,
                "language": "fr",
                "csv": csv_text.lstrip("\ufeff"),
                "revision": 42,
            },
        )

    def test_restore_rejected_returns_the_full_entry_and_forwards_term(self) -> None:
        response = self.client.post(
            f"/api/novel/{NOVEL_ID}/glossary/rejected/allow",
            params={"language": "fr"},
            json={"term": "ghost", "revision": 42},
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["locked"], [])
        self.assertEqual(
            self.novels.allowed,
            {
                "novel_id": NOVEL_ID,
                "language": "fr",
                "term": "ghost",
                "revision": 42,
            },
        )


class GlossaryDetailsMaintenanceTest(unittest.TestCase):
    def test_merge_details_drops_removed_and_renamed_terms(self) -> None:
        merged = merge_details(
            {"lantern": "lanterne", "ledger": "registre"},
            {"lantern": {"type": "item"}, "old-name": {"type": "item"}},
            {"ledger": {"type": "item"}, "ghost": {"type": "item"}},
        )

        self.assertEqual(set(merged), {"lantern", "ledger"})
        self.assertEqual(merged["lantern"], {"type": "item"})
        self.assertEqual(merged["ledger"], {"type": "item"})

    def test_existing_candidates_read_the_corpus_without_remining(self) -> None:
        rows = existing_candidates(
            ["lantern", "ledger"],
            "a lantern in the hall, another lantern by the ledger",
        )

        self.assertEqual([row.zh for row in rows], ["lantern", "ledger"])
        self.assertEqual(rows[0].freq, 2)
        self.assertTrue(rows[0].contexts)
        self.assertEqual(rows[0].gates, {"existing"})

    def test_existing_candidates_read_serials_from_the_chapters(self) -> None:
        rows = existing_candidates(
            ["lantern", "ledger"],
            "lantern ledger",
            [(3, "a lantern"), (9, "lantern again"), (12, "a ledger")],
        )

        self.assertEqual(rows[0].freq, 2)
        self.assertEqual(rows[0].first_serial, 3)
        self.assertEqual(rows[0].last_serial, 9)
        self.assertEqual(rows[1].first_serial, 12)
        self.assertEqual(rows[1].last_serial, 12)

    def test_validate_records_rejected_terms_too(self) -> None:
        rows = [Candidate("lantern"), Candidate("ledger")]
        result = validate(
            {
                "lantern": {"en": "lantern", "type": "item"},
                "ledger": {"type": "junk"},
            },
            rows,
            "a lantern by the ledger",
            NOVEL_ID,
            details_for_all=True,
        )

        self.assertEqual(result.terms, {"lantern": "lantern"})
        self.assertEqual(result.details["lantern"]["type"], "item")
        self.assertEqual(result.details["ledger"]["status"], "rejected")
        self.assertEqual(result.details["ledger"]["type"], "junk")

    def test_validate_keeps_the_build_path_approved_only(self) -> None:
        result = validate(
            {
                "lantern": {"en": "lantern", "type": "item"},
                "ledger": {"type": "junk"},
            },
            [Candidate("lantern"), Candidate("ledger")],
            "a lantern by the ledger",
            NOVEL_ID,
        )

        self.assertEqual(result.terms, {"lantern": "lantern"})
        self.assertNotIn("ledger", result.details)

    def test_build_request_accepts_details_only(self) -> None:
        self.assertFalse(BuildGlossaryRequest(novel_id=NOVEL_ID).details_only)
        self.assertTrue(BuildGlossaryRequest(novel_id=NOVEL_ID, details_only=True).details_only)


if __name__ == "__main__":
    unittest.main()
