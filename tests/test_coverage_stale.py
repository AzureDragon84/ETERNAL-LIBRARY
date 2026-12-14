"""Coverage flags only translated chapters that use an old or removed term."""

from contextlib import contextmanager
from types import SimpleNamespace
import unittest

from sqlmodel import Session, SQLModel, create_engine

from lncrawl.context import ctx
from lncrawl.dao import (
    Chapter,
    ChapterGlossaryStale,
    ChapterSummary,
    ChapterTranslation,
    LanguageCode,
    Narration,
    Novel,
    NovelGlossary,
)
from lncrawl.services.coverage import novel_coverage
from lncrawl.services.novels import NovelService

NOVEL_ID = "NOVEL1"
LANGUAGE = LanguageCode("en")
_MISSING = object()


class CoverageStaleTest(unittest.TestCase):
    def setUp(self) -> None:
        self._restore = {
            name: ctx.__dict__.get(name, _MISSING)
            for name in ("db", "files", "config", "novels", "summarizer", "volumes")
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
                ChapterSummary.__table__,
                Narration.__table__,
            ],
        )

        @contextmanager
        def session():
            with Session(self.engine) as sess:
                yield sess

        ctx.__dict__["db"] = type("TestDB", (), {"session": staticmethod(session)})()
        ctx.__dict__["files"] = SimpleNamespace(exists=lambda _path: True)
        ctx.__dict__["config"] = SimpleNamespace(translator=SimpleNamespace(target_language="en"))
        ctx.__dict__["novels"] = SimpleNamespace(
            get=lambda _novel_id: SimpleNamespace(
                id=NOVEL_ID,
                title="Stale coverage",
                language="zh",
            )
        )
        ctx.__dict__["summarizer"] = SimpleNamespace(profiles=lambda: [])
        ctx.__dict__["volumes"] = SimpleNamespace(list=lambda *_args, **_kwargs: [])

        with Session(self.engine) as sess:
            sess.add(
                Novel(
                    id=NOVEL_ID,
                    domain="example.com",
                    url="https://example.com/novel",
                    title="Stale coverage",
                    language="zh",
                )
            )
            for serial in range(1, 6):
                sess.add(
                    Chapter(
                        novel_id=NOVEL_ID,
                        serial=serial,
                        url=f"https://example.com/{serial}",
                        title=f"Chapter {serial}",
                    )
                )
            sess.add(
                NovelGlossary(
                    novel_id=NOVEL_ID,
                    language=LANGUAGE.value,
                    terms={"Lantern": "farol", "Ledger": "registro"},
                    extra={
                        "versions": {
                            "Lantern": 2,
                            "Ledger": 1,
                            "Old": 3,
                        }
                    },
                )
            )
            used_by_serial = {
                1: {"Lantern": 1},
                2: {"Lantern": 2},
                3: {"Ledger": 1},
                4: {"Old": 3},
                5: {},
            }
            for serial, used in used_by_serial.items():
                sess.add(
                    ChapterTranslation(
                        novel_id=NOVEL_ID,
                        chapter_serial=serial,
                        language=LANGUAGE.value,
                        chapter_title=f"Chapter {serial}",
                        content_hash=f"hash{serial}",
                        extra={"glossary_used": used} if used else {},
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

    def test_only_old_or_removed_terms_mark_a_chapter_stale(self) -> None:
        coverage = novel_coverage(NOVEL_ID, LANGUAGE.value, profiles=[])
        chapters = {item["serial"]: item for item in coverage["chapters"]}

        # Chapter 1 used Lantern v1 after it moved to v2.
        # Chapter 4 used Old, which is no longer a live term.
        self.assertEqual([serial for serial, item in chapters.items() if item["stale"]], [1, 4])
        self.assertEqual(coverage["totals"]["stale"], 2)

        # A current version and an unused changed term leave the chapter clean.
        self.assertFalse(chapters[2]["stale"])
        self.assertFalse(chapters[3]["stale"])

        # A legacy translation has no used-version map. It stays clean.
        self.assertFalse(chapters[5]["stale"])

    def test_impact_and_coverage_agree_on_affected_chapters(self) -> None:
        coverage = novel_coverage(NOVEL_ID, LANGUAGE.value, profiles=[])
        # The page reads stored rows, so run the scan a job would run.
        self.service.refresh_glossary_stale(NOVEL_ID, LANGUAGE)
        impact = self.service.glossary_impact(NOVEL_ID, LANGUAGE)

        coverage_stale = [item["serial"] for item in coverage["chapters"] if item["stale"]]
        impact_stale = [item["serial"] for item in impact["chapters"]]
        self.assertEqual(coverage_stale, impact_stale)
        self.assertEqual(impact["total"], 2)
        self.assertEqual(impact["terms"], ["Lantern", "Old"])

    def test_base_language_glossary_is_used_for_a_region_target(self) -> None:
        with Session(self.engine) as sess:
            sess.add(
                NovelGlossary(
                    novel_id=NOVEL_ID,
                    language="zh",
                    terms={"Lantern": "farol"},
                    extra={"versions": {"Lantern": 2}},
                )
            )
            for language, content_hash in (("zh-cn", "zh-cn-hash1"), ("zh", "zh-hash1")):
                sess.add(
                    ChapterTranslation(
                        novel_id=NOVEL_ID,
                        chapter_serial=1,
                        language=language,
                        chapter_title="Chapter 1",
                        content_hash=content_hash,
                        extra={"glossary_used": {"Lantern": 1}},
                    )
                )
            sess.commit()

        coverage = novel_coverage(NOVEL_ID, "zh-cn", profiles=[])
        self.service.refresh_glossary_stale(NOVEL_ID, "zh-cn")
        impact = self.service.glossary_impact(NOVEL_ID, LanguageCode("zh-cn"))

        self.assertEqual(coverage["totals"]["stale"], 1)
        self.assertEqual(impact["total"], 1)
        self.assertEqual(impact["chapters"][0]["serial"], 1)
        self.assertEqual(impact["chapters"][0]["terms"][0]["current"], 2)


if __name__ == "__main__":
    unittest.main()
