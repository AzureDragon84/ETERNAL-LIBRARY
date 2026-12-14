"""The stale list comes from stored rows, not from a page-load scan.

Three translated chapters:

- 1 holds a new name whose rendering its translation misses, so it is listed;
- 2 holds the same name and already uses the rendering, so it is not;
- 3 holds only a general word, so it is not.

The scan runs once, on a write path. Reading the answer twice must open no
chapter file.
"""

from contextlib import contextmanager
from types import SimpleNamespace
import unittest

from sqlmodel import Session, SQLModel, create_engine, func, select

from lncrawl.context import ctx
from lncrawl.dao import (
    Chapter,
    ChapterGlossaryStale,
    ChapterTranslation,
    LanguageCode,
    Novel,
    NovelGlossary,
)
from lncrawl.services.novels import NovelService

NOVEL_ID = "NOVEL-CACHE-1"
LANGUAGE = LanguageCode("en")
_MISSING = object()

TEXTS = {
    "000001.zst": "<p>星舰起航。</p>",
    "000001.en.zst": "<p>The vessel sets out.</p>",
    "000002.zst": "<p>星舰起航。</p>",
    "000002.en.zst": "<p>The starship sets out.</p>",
    "000003.zst": "<p>力量很强。</p>",
    "000003.en.zst": "<p>Great strength.</p>",
}


class StoredImpactTest(unittest.TestCase):
    def setUp(self) -> None:
        self._restore = {
            name: ctx.__dict__.get(name, _MISSING) for name in ("db", "files", "config")
        }
        self.loads = 0
        self.engine = create_engine("sqlite://")
        # The delete paths touch every language-scoped table, so the test
        # builds the whole schema.
        SQLModel.metadata.create_all(self.engine)

        @contextmanager
        def session():
            with Session(self.engine) as sess:
                yield sess

        ctx.__dict__["db"] = type("TestDB", (), {"session": staticmethod(session)})()
        ctx.__dict__["config"] = SimpleNamespace(translator=SimpleNamespace(target_language="en"))

        def load_text(path: str) -> str:
            self.loads += 1
            return TEXTS[path.rsplit("/", 1)[-1]]

        ctx.__dict__["files"] = SimpleNamespace(
            exists=lambda _path: True,
            load_text=load_text,
            resolve=lambda _path: SimpleNamespace(unlink=lambda *_args: None),
        )

        with Session(self.engine) as sess:
            sess.add(
                Novel(
                    id=NOVEL_ID,
                    domain="example.com",
                    url="https://example.com/novel",
                    title="Stored scan",
                    language="zh",
                )
            )
            sess.add(
                NovelGlossary(
                    novel_id=NOVEL_ID,
                    language="en",
                    terms={"星舰": "starship", "力量": "power"},
                    extra={
                        "details": {
                            "星舰": {"type": "item"},
                            "力量": {"type": "concept"},
                        }
                    },
                )
            )
            for serial in (1, 2, 3):
                sess.add(
                    Chapter(
                        id=f"C{serial}",
                        novel_id=NOVEL_ID,
                        serial=serial,
                        url=f"https://example.com/{serial}",
                        title=f"Chapter {serial}",
                    )
                )
                sess.add(
                    ChapterTranslation(
                        novel_id=NOVEL_ID,
                        chapter_serial=serial,
                        language="en",
                        chapter_title=f"Chapter {serial}",
                        content_hash="hash",
                    )
                )
            sess.commit()

        self.service = NovelService()

    def tearDown(self) -> None:
        self.engine.dispose()
        for name, value in self._restore.items():
            if value is _MISSING:
                ctx.__dict__.pop(name, None)
            else:
                ctx.__dict__[name] = value

    def test_the_page_read_never_opens_a_chapter_file(self) -> None:
        self.assertEqual(self.service.refresh_glossary_stale(NOVEL_ID, LANGUAGE), 1)
        reads_after_scan = self.loads

        first = self.service.glossary_impact(NOVEL_ID, LANGUAGE)
        second = self.service.glossary_impact(NOVEL_ID, LANGUAGE)

        self.assertEqual(first["total"], 1)
        self.assertEqual(first["chapters"][0]["serial"], 1)
        self.assertEqual(first["terms"], ["星舰"])
        # Three source files and two translations: the concept-only chapter is
        # skipped before its translation is read.
        self.assertEqual(reads_after_scan, 5)
        # The page read opens nothing and answers the same both times.
        self.assertEqual(self.loads, reads_after_scan)
        self.assertEqual(second, first)

    def test_a_changed_source_drops_its_row(self) -> None:
        self.service.refresh_glossary_stale(NOVEL_ID, LANGUAGE)
        self.assertEqual(self.service.glossary_impact(NOVEL_ID, LANGUAGE)["total"], 1)

        # A chapter fetched again describes new text, so its old row must go.
        self.service.clear_stale_chapter(NOVEL_ID, 1)

        self.assertEqual(self.service.glossary_impact(NOVEL_ID, LANGUAGE)["total"], 0)

    def test_the_backfill_scans_a_glossary_once(self) -> None:
        self.assertEqual(self.service.backfill_glossary_stale(), 1)

        # A clean glossary has no term rows; the marker keeps it from being
        # scanned again at the next start.
        self.assertEqual(self.service.backfill_glossary_stale(), 0)
        self.assertEqual(self.service.glossary_impact(NOVEL_ID, LANGUAGE)["total"], 1)

    def test_deleting_a_language_clears_its_stale_rows(self) -> None:
        self.service.refresh_glossary_stale(NOVEL_ID, LANGUAGE)
        self.assertEqual(self.service.glossary_impact(NOVEL_ID, LANGUAGE)["total"], 1)

        self.service.delete_translation(NOVEL_ID, LANGUAGE)

        # SQLite enforces no foreign key, so the delete path clears the rows.
        self.assertEqual(self.service.glossary_impact(NOVEL_ID, LANGUAGE)["total"], 0)
        with Session(self.engine) as sess:
            left = sess.exec(select(func.count()).select_from(ChapterGlossaryStale)).one()
        self.assertEqual(left, 0)

    def test_a_glossary_save_keeps_the_stored_scan_in_step(self) -> None:
        self.service.refresh_glossary_stale(NOVEL_ID, LANGUAGE)
        self.assertEqual(self.service.glossary_impact(NOVEL_ID, LANGUAGE)["total"], 1)

        # "power" is a concept; save the word as an item instead.
        self.service.update_glossary(
            NOVEL_ID,
            LANGUAGE,
            {"星舰": "starship", "力量": "power"},
            details={"力量": {"type": "item"}},
        )

        after = self.service.glossary_impact(NOVEL_ID, LANGUAGE)
        self.assertEqual(after["total"], 2)
        self.assertEqual(after["chapters"][1]["serial"], 3)


if __name__ == "__main__":
    unittest.main()
