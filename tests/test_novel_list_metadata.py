"""The catalogue can show translated metadata without changing the stored row."""

from contextlib import contextmanager
from types import SimpleNamespace
import unittest

from sqlmodel import Session, SQLModel, create_engine

from lncrawl.context import ctx
from lncrawl.dao import Novel, NovelSort, NovelTag, NovelTranslation
from lncrawl.services.novels import NovelService

_MISSING = object()


class NovelListMetadataTest(unittest.TestCase):
    def setUp(self) -> None:
        self._restore = {
            name: ctx.__dict__.get(name, _MISSING) for name in ("db", "config")
        }
        self.engine = create_engine("sqlite://")
        SQLModel.metadata.create_all(
            self.engine,
            tables=[Novel.__table__, NovelTranslation.__table__, NovelTag.__table__],
        )

        @contextmanager
        def session():
            with Session(self.engine) as sess:
                yield sess

        ctx.__dict__["db"] = type("TestDB", (), {"session": staticmethod(session)})()
        ctx.__dict__["config"] = SimpleNamespace(
            translator=SimpleNamespace(target_language="en")
        )
        self.service = NovelService()

        with Session(self.engine) as sess:
            sess.add(
                Novel(
                    id="A",
                    domain="example.com",
                    url="https://example.com/a",
                    title="全球异能",
                    authors="今晚的风儿甚是喧嚣",
                    synopsis="紫霄神雷。",
                    tags=["快节奏"],
                    language="zh",
                )
            )
            sess.add(
                Novel(
                    id="B",
                    domain="example.com",
                    url="https://example.com/b",
                    title="没有翻译",
                    language="zh",
                )
            )
            sess.add(
                NovelTranslation(
                    novel_id="A",
                    language="en",
                    title="Global Superpower",
                    authors="The Wind Tonight",
                    synopsis="<p>Purple Heaven Divine Thunder.</p>",
                    extra={
                        "tags": ["Fast Paced"],
                        "tag_map": {"快节奏": "Fast Paced"},
                    },
                )
            )
            sess.add(NovelTag(novel_id="A", tag_name="快节奏"))
            sess.commit()

    def tearDown(self) -> None:
        self.engine.dispose()
        for name, value in self._restore.items():
            if value is _MISSING:
                ctx.__dict__.pop(name, None)
            else:
                ctx.__dict__[name] = value

    def test_english_metadata_replaces_the_title_in_the_list(self) -> None:
        page = self.service.list(display_language="en", limit=10)
        by_id = {novel.id: novel for novel in page.items}

        self.assertEqual(by_id["A"].title, "Global Superpower")
        self.assertEqual(by_id["A"].authors, "The Wind Tonight")
        self.assertEqual(by_id["A"].synopsis, "Purple Heaven Divine Thunder.")
        self.assertEqual(by_id["A"].tags, ["Fast Paced"])
        self.assertEqual(by_id["B"].title, "没有翻译")

        original = self.service.list(limit=10)
        self.assertEqual({novel.id: novel for novel in original.items}["A"].title, "全球异能")
        self.assertEqual({novel.id: novel for novel in original.items}["A"].tags, ["快节奏"])

    def test_a_translated_tag_filters_by_its_source_tag(self) -> None:
        page = self.service.list(display_language="en", tags=["Fast Paced"], limit=10)
        self.assertEqual([novel.id for novel in page.items], ["A"])
        self.assertEqual(page.items[0].tags, ["Fast Paced"])

    def test_search_also_matches_the_translated_title(self) -> None:
        page = self.service.list(search="Global", display_language="en", limit=10)
        self.assertEqual([novel.id for novel in page.items], ["A"])

        page = self.service.list(search="全球", display_language="en", limit=10)
        self.assertEqual([novel.id for novel in page.items], ["A"])

    def test_a_novel_without_a_translation_keeps_the_original_title(self) -> None:
        page = self.service.list(search="没有", display_language="en", limit=10)
        self.assertEqual([novel.id for novel in page.items], ["B"])
        self.assertEqual(page.items[0].title, "没有翻译")

    def test_title_sort_uses_the_displayed_translation(self) -> None:
        with Session(self.engine) as sess:
            sess.add(
                Novel(
                    id="C",
                    domain="example.com",
                    url="https://example.com/c",
                    title="终南捷径",
                    language="zh",
                )
            )
            sess.add(
                NovelTranslation(
                    novel_id="C",
                    language="en",
                    title="A Quiet Place",
                )
            )
            sess.commit()

        stored = self.service.list(sort=NovelSort.title_asc, limit=10)
        self.assertEqual([novel.id for novel in stored.items], ["A", "B", "C"])

        page = self.service.list(
            display_language="en", sort=NovelSort.title_asc, limit=10
        )
        self.assertEqual([novel.id for novel in page.items], ["C", "A", "B"])
        self.assertEqual(
            [novel.title for novel in page.items],
            ["A Quiet Place", "Global Superpower", "没有翻译"],
        )

        page = self.service.list(
            display_language="en", sort=NovelSort.title_desc, limit=10
        )
        self.assertEqual([novel.id for novel in page.items], ["B", "A", "C"])


if __name__ == "__main__":
    unittest.main()
