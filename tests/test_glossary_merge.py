"""Manual merge for one novel glossary.

The merge is an explicit user action. It keeps the survivor and records the
dropped term in `rejected` and `extra.merges`. The dropped term becomes an
alias of the survivor, the survivor takes any missing detail, and no other term
keeps the dropped term as an alias. A saved translation moves to the survivor
only when both terms had the same rendering; otherwise it stays stale.

Run from the project root:

    .venv/bin/python -m unittest discover -s tests -p "test_*.py" -v
"""

from contextlib import contextmanager
from types import SimpleNamespace
import unittest

import sqlmodel as sq
from sqlmodel import Session, SQLModel, create_engine

from lncrawl.context import ctx
from lncrawl.dao import (
    Chapter,
    ChapterGlossaryStale,
    ChapterTranslation,
    LanguageCode,
    Novel,
    NovelGlossary,
)
from lncrawl.exceptions import ServerError
from lncrawl.services.glossary import translation_is_stale
from lncrawl.services.novels import NovelService

NOVEL_ID = "NOVEL1"
LANGUAGE = LanguageCode("es")
_MISSING = object()


class GlossaryMergeTest(unittest.TestCase):
    def setUp(self) -> None:
        self._restore = {
            name: ctx.__dict__.get(name, _MISSING) for name in ("db", "files", "config")
        }
        self.engine = create_engine("sqlite://")
        SQLModel.metadata.create_all(
            self.engine,
            tables=[
                Novel.__table__,
                NovelGlossary.__table__,
                Chapter.__table__,
                ChapterTranslation.__table__,
                ChapterGlossaryStale.__table__,
            ],
        )

        @contextmanager
        def session():
            with Session(self.engine) as sess:
                yield sess

        ctx.__dict__["db"] = type("TestDB", (), {"session": staticmethod(session)})()
        ctx.__dict__["files"] = SimpleNamespace(
            exists=lambda _path: True,
            load_text=lambda _path: "Lantern Lamp in the hall",
        )
        ctx.__dict__["config"] = SimpleNamespace(translator=SimpleNamespace(target_language="en"))
        self.service = NovelService()

        with Session(self.engine) as sess:
            sess.add(
                Novel(
                    id=NOVEL_ID,
                    domain="example.com",
                    url="https://example.com/novel",
                    title="Merge test",
                    language="zh",
                )
            )
            sess.add(
                Chapter(
                    novel_id=NOVEL_ID,
                    serial=1,
                    url="https://example.com/1",
                    title="One",
                )
            )
            sess.add(
                ChapterTranslation(
                    novel_id=NOVEL_ID,
                    chapter_serial=1,
                    language="es",
                    chapter_title="Uno",
                    content_hash="hash",
                    extra={"glossary_used": {"Lamp": 1}},
                )
            )
            sess.commit()

        self.service.update_glossary(
            NOVEL_ID,
            LANGUAGE,
            {"Lantern": "linterna", "Lamp": "lámpara", "Torch": "antorcha"},
            details={
                "Lantern": {"type": "item", "aliases": ["lamp"], "notes": "held"},
                "Lamp": {"type": "item", "aliases": ["lamp"], "confidence": "high"},
                "Torch": {"type": "item", "aliases": ["Lamp", "hand lamp"]},
            },
        )

    def tearDown(self) -> None:
        self.engine.dispose()
        for name, value in self._restore.items():
            if value is _MISSING:
                ctx.__dict__.pop(name, None)
            else:
                ctx.__dict__[name] = value

    def _entry(self):
        return self.service.list_glossaries(NOVEL_ID, LANGUAGE, include_details=True)["es"]

    def test_merge_keeps_usage_stale_when_the_rendering_differs(self) -> None:
        before = self._entry()

        merged = self.service.merge_glossary_terms(
            NOVEL_ID,
            LANGUAGE,
            "Lamp",
            "Lantern",
            before["revision"],
        )

        self.assertEqual(merged["terms"], {"Lantern": "linterna", "Torch": "antorcha"})
        self.assertEqual(merged["usage_moved"], 0)
        self.assertEqual(merged["rejected"], ["Lamp"])
        self.assertEqual(merged["rejections"]["Lamp"], "merged into Lantern")
        self.assertEqual(merged["versions"]["Lantern"], before["versions"]["Lantern"])
        self.assertNotIn("Lamp", merged["versions"])
        detail = merged["details"]["Lantern"]
        self.assertEqual(detail["en"], "linterna")
        self.assertIn("Lamp", detail["aliases"])
        self.assertEqual(detail["notes"], "held")
        self.assertEqual(detail["confidence"], "high")
        torch_aliases = merged["details"]["Torch"]["aliases"]
        self.assertNotIn("Lamp", torch_aliases)
        self.assertIn("hand lamp", torch_aliases)
        self.assertGreater(merged["revision"], before["revision"])

        with Session(self.engine) as sess:
            translation = sess.exec(sq.select(ChapterTranslation)).first()
            row = sess.exec(sq.select(NovelGlossary)).first()
        self.assertIsNotNone(translation)
        self.assertIsNotNone(row)
        self.assertEqual(translation.extra["glossary_used"], {"Lamp": 1})
        self.assertTrue(
            translation_is_stale(
                {"glossary_used": translation.extra["glossary_used"]},
                merged["versions"],
            )
        )
        self.assertEqual(row.extra["merges"], {"Lamp": "Lantern"})

    def test_merge_moves_usage_when_the_rendering_matches(self) -> None:
        entry = self._entry()
        self.service.update_glossary(
            NOVEL_ID,
            LANGUAGE,
            {"Lantern": "linterna", "Lamp": "linterna", "Torch": "antorcha"},
            expected_revision=entry["revision"],
        )
        entry = self._entry()
        with Session(self.engine) as sess:
            translation = sess.exec(sq.select(ChapterTranslation)).first()
            translation.extra = {"glossary_used": {"Lamp": 2}}
            sess.add(translation)
            sess.commit()

        merged = self.service.merge_glossary_terms(
            NOVEL_ID,
            LANGUAGE,
            "Lamp",
            "Lantern",
            entry["revision"],
        )

        self.assertEqual(merged["usage_moved"], 1)
        with Session(self.engine) as sess:
            translation = sess.exec(sq.select(ChapterTranslation)).first()
        self.assertEqual(translation.extra["glossary_used"], {"Lantern": 1})
        self.assertFalse(translation_is_stale(translation.extra, merged["versions"]))

    def test_merge_keeps_an_older_survivor_version_used_with_the_dropped_term(self) -> None:
        entry = self._entry()
        # Give the survivor a newer rendering, so its version moves past the
        # version the chapter used. Then make both renderings equal.
        self.service.update_glossary(
            NOVEL_ID,
            LANGUAGE,
            {"Lantern": "farol", "Lamp": "linterna", "Torch": "antorcha"},
            expected_revision=entry["revision"],
        )
        entry = self._entry()
        self.service.update_glossary(
            NOVEL_ID,
            LANGUAGE,
            {"Lantern": "linterna", "Lamp": "linterna", "Torch": "antorcha"},
            expected_revision=entry["revision"],
        )
        entry = self._entry()
        self.assertEqual(entry["versions"]["Lamp"], 2)
        self.assertEqual(entry["versions"]["Lantern"], 3)
        with Session(self.engine) as sess:
            translation = sess.exec(sq.select(ChapterTranslation)).first()
            translation.extra = {"glossary_used": {"Lamp": 2, "Lantern": 1}}
            sess.add(translation)
            sess.commit()

        merged = self.service.merge_glossary_terms(
            NOVEL_ID,
            LANGUAGE,
            "Lamp",
            "Lantern",
            entry["revision"],
        )

        self.assertEqual(merged["usage_moved"], 1)
        with Session(self.engine) as sess:
            translation = sess.exec(sq.select(ChapterTranslation)).first()
        self.assertEqual(translation.extra["glossary_used"], {"Lantern": 1})
        self.assertTrue(translation_is_stale(translation.extra, merged["versions"]))

    def test_a_lock_moves_off_the_dropped_term_and_stays_on_the_survivor(self) -> None:
        before = self._entry()
        self.service.set_glossary_lock(NOVEL_ID, LANGUAGE, "Lamp", True, before["revision"])
        entry = self._entry()
        self.service.set_glossary_lock(NOVEL_ID, LANGUAGE, "Lantern", True, entry["revision"])
        entry = self._entry()
        self.assertEqual(entry["locked"], ["Lamp", "Lantern"])

        merged = self.service.merge_glossary_terms(
            NOVEL_ID,
            LANGUAGE,
            "Lamp",
            "Lantern",
            entry["revision"],
        )

        self.assertEqual(merged["locked"], ["Lantern"])

    def test_merge_rejects_itself_an_unknown_term_and_a_stale_revision(self) -> None:
        entry = self._entry()

        with self.assertRaises(ServerError) as same:
            self.service.merge_glossary_terms(
                NOVEL_ID, LANGUAGE, "Lantern", "Lantern", entry["revision"]
            )
        self.assertEqual(same.exception.status_code, 400)

        with self.assertRaises(ServerError) as unknown:
            self.service.merge_glossary_terms(
                NOVEL_ID, LANGUAGE, "Ghost", "Lantern", entry["revision"]
            )
        self.assertEqual(unknown.exception.status_code, 404)

        with self.assertRaises(ServerError) as stale:
            self.service.merge_glossary_terms(
                NOVEL_ID, LANGUAGE, "Lamp", "Lantern", entry["revision"] + 1
            )
        self.assertEqual(stale.exception.status_code, 409)
        self.assertEqual(self._entry()["terms"], entry["terms"])


if __name__ == "__main__":
    unittest.main()
