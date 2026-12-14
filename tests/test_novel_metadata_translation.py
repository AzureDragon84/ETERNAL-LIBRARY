"""A metadata translation refreshes when the novel metadata changes."""

from contextlib import contextmanager
from types import SimpleNamespace
import unittest

import sqlmodel as sq
from sqlmodel import Session, SQLModel, create_engine

from lncrawl.context import ctx
from lncrawl.dao import LanguageCode, Novel, NovelTranslation
from lncrawl.services.crawler import CrawlerService
from lncrawl.services.novels import NovelService
from lncrawl.services.translators import TranslationService

_MISSING = object()
NOVEL_ID = "META"


class NovelMetadataTranslationTest(unittest.TestCase):
    def setUp(self) -> None:
        self._restore = {
            name: ctx.__dict__.get(name, _MISSING) for name in ("db", "config", "novels")
        }
        self.engine = create_engine("sqlite://")
        SQLModel.metadata.create_all(
            self.engine,
            tables=[Novel.__table__, NovelTranslation.__table__],
        )

        @contextmanager
        def session():
            with Session(self.engine) as sess:
                yield sess

        ctx.__dict__["db"] = type("TestDB", (), {"session": staticmethod(session)})()
        ctx.__dict__["config"] = SimpleNamespace(
            translator=SimpleNamespace(target_language="en", model="test-model")
        )
        ctx.__dict__["novels"] = NovelService()
        self.service = TranslationService()
        self.calls = []

        def fake_text(value, signal, source, target, meta=None):
            self.calls.append(value)
            if "紫霄" in value or "新简介" in value:
                return f"<p>EN({value})</p>"
            return f"EN({value})"

        self.service._text = fake_text

        with Session(self.engine) as sess:
            sess.add(
                Novel(
                    id=NOVEL_ID,
                    domain="example.com",
                    url="https://example.com/meta",
                    title="全球异能",
                    authors="今晚的风儿甚是喧嚣",
                    synopsis="<p>紫霄神雷。</p>",
                    tags=["快节奏", "种田"],
                    language="zh",
                )
            )
            sess.commit()

    def tearDown(self) -> None:
        self.engine.dispose()
        for name, value in self._restore.items():
            if value is _MISSING:
                ctx.__dict__.pop(name, None)
            else:
                ctx.__dict__[name] = value

    def _novel(self) -> Novel:
        with Session(self.engine) as sess:
            return sess.get(Novel, NOVEL_ID)

    def _translation(self) -> NovelTranslation:
        with Session(self.engine) as sess:
            return sess.exec(sq.select(NovelTranslation)).first()

    def test_unchanged_metadata_keeps_the_stored_translation(self) -> None:
        self.service.translate_novel(self._novel(), LanguageCode("en"))
        first = self._translation()
        self.assertIsNotNone(first)
        self.assertEqual(first.title, "EN(全球异能)")
        self.assertEqual(first.synopsis, "EN(紫霄神雷。)")
        self.assertEqual(first.extra["tags"], ["EN(快节奏)", "EN(种田)"])
        self.assertEqual(first.extra["tag_map"], {"快节奏": "EN(快节奏)", "种田": "EN(种田)"})
        self.assertEqual(len(self.calls), 5)

        self.service.translate_novel(self._novel(), LanguageCode("en"))
        self.assertEqual(self._translation().id, first.id)
        self.assertEqual(len(self.calls), 5)

    def test_a_changed_title_refreshes_the_same_row(self) -> None:
        self.service.translate_novel(self._novel(), LanguageCode("en"))
        first = self._translation()

        with Session(self.engine) as sess:
            novel = sess.get(Novel, NOVEL_ID)
            novel.title = "新的标题"
            sess.add(novel)
            sess.commit()

        self.service.translate_novel(self._novel(), LanguageCode("en"))
        refreshed = self._translation()
        self.assertEqual(refreshed.id, first.id)
        self.assertEqual(refreshed.title, "EN(新的标题)")
        self.assertEqual(len(self.calls), 10)

    def test_a_changed_author_or_synopsis_refreshes_the_row(self) -> None:
        self.service.translate_novel(self._novel(), LanguageCode("en"))

        with Session(self.engine) as sess:
            novel = sess.get(Novel, NOVEL_ID)
            novel.authors = "新作者"
            sess.add(novel)
            sess.commit()
        self.service.translate_novel(self._novel(), LanguageCode("en"))
        self.assertEqual(self._translation().authors, "EN(新作者)")

        with Session(self.engine) as sess:
            novel = sess.get(Novel, NOVEL_ID)
            novel.synopsis = "<p>新简介。</p>"
            sess.add(novel)
            sess.commit()
        self.service.translate_novel(self._novel(), LanguageCode("en"))
        self.assertEqual(self._translation().synopsis, "EN(新简介。)")

    def test_a_changed_tag_refreshes_the_row(self) -> None:
        self.service.translate_novel(self._novel(), LanguageCode("en"))
        first = self._translation()

        with Session(self.engine) as sess:
            novel = sess.get(Novel, NOVEL_ID)
            novel.tags = ["快节奏", "重生"]
            sess.add(novel)
            sess.commit()

        self.service.translate_novel(self._novel(), LanguageCode("en"))
        refreshed = self._translation()
        self.assertEqual(refreshed.id, first.id)
        self.assertEqual(refreshed.extra["tags"], ["EN(快节奏)", "EN(重生)"])
        self.assertEqual(len(self.calls), 10)


class MetadataRefreshQueueTest(unittest.TestCase):
    def _queue(self, novel):
        names = ("users", "jobs")
        restore = {name: ctx.__dict__.get(name, _MISSING) for name in names}
        queued = []
        ctx.__dict__["users"] = SimpleNamespace(get=lambda user_id: SimpleNamespace(id=user_id))
        ctx.__dict__["jobs"] = SimpleNamespace(
            translate_novel=lambda user, novel_id, language: queued.append(
                (user.id, novel_id, language)
            )
        )
        try:
            CrawlerService()._queue_metadata_refresh("USER1", novel)
        finally:
            for name, value in restore.items():
                if value is _MISSING:
                    ctx.__dict__.pop(name, None)
                else:
                    ctx.__dict__[name] = value
        return queued

    def test_english_is_queued_for_a_chinese_novel(self) -> None:
        queued = self._queue(SimpleNamespace(id="NOVEL1", language="zh"))
        self.assertEqual(queued, [("USER1", "NOVEL1", "en")])

    def test_nothing_is_queued_for_an_english_novel(self) -> None:
        queued = self._queue(SimpleNamespace(id="NOVEL1", language="en"))
        self.assertEqual(queued, [])


if __name__ == "__main__":
    unittest.main()
