"""Translation filters the glossary and records the versions it used."""

from contextlib import contextmanager
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from sqlmodel import Session, SQLModel, create_engine, select

from lncrawl.context import ctx
from lncrawl.dao import ChapterTranslation, LanguageCode, NovelGlossary
from lncrawl.services.llm.translate import filter_glossary, translate_chapter_html
from lncrawl.services.translators import TranslationService, should_translate

NOVEL_ID = "NOVEL1"
LANGUAGE = LanguageCode("en")
_MISSING = object()


class GlossaryFilterTest(unittest.TestCase):
    def test_only_terms_present_in_the_text_are_kept(self) -> None:
        glossary = filter_glossary(
            "The lantern lit the hall.",
            {"Lantern": "farol", "Ledger": "registro", "Ann": "Ana"},
        )
        self.assertEqual(glossary, {"Lantern": "farol"})

    def test_ascii_terms_use_word_boundaries(self) -> None:
        glossary = filter_glossary("Anna met Ann.", {"Ann": "Ana", "Anna": "Anna"})
        self.assertEqual(glossary, {"Ann": "Ana", "Anna": "Anna"})
        self.assertEqual(
            filter_glossary("Anna only", {"Ann": "Ana", "Anna": "Anna"}),
            {"Anna": "Anna"},
        )

    def test_longest_terms_come_first(self) -> None:
        glossary = filter_glossary("青云宗", {"青云": "Qing", "青云宗": "Azure Cloud"})
        self.assertEqual(list(glossary), ["青云宗", "青云"])


class ChapterPromptTest(unittest.TestCase):
    def test_chapter_prompt_gets_only_used_terms(self) -> None:
        result = {
            "title_en": None,
            "text": "Farol",
            "calls": 0,
            "cache_hits": 0,
            "models": [],
        }
        with patch(
            "lncrawl.services.llm.translate.translate_text",
            return_value=dict(result),
        ) as fake:
            output = translate_chapter_html(
                None,
                "<p>Lantern</p>",
                glossary={"Lantern": "farol", "Ledger": "registro"},
            )

        self.assertEqual(fake.call_args.kwargs["glossary"], {"Lantern": "farol"})
        self.assertEqual(output["glossary_used"], {"Lantern": "farol"})


class ShouldTranslateTest(unittest.TestCase):
    def _translation(self, used):
        return SimpleNamespace(
            content_hash="same",
            is_available=True,
            extra={"glossary_used": used} if used is not None else {},
        )

    def test_same_source_and_version_is_skipped(self) -> None:
        translation = self._translation({"Lantern": 2})
        self.assertFalse(should_translate(translation, "same", {"Lantern": 2}))

    def test_old_version_retranslates(self) -> None:
        translation = self._translation({"Lantern": 1})
        self.assertTrue(should_translate(translation, "same", {"Lantern": 2}))

    def test_removed_term_retranslates(self) -> None:
        translation = self._translation({"Lantern": 1})
        self.assertTrue(should_translate(translation, "same", {}))

    def test_legacy_translation_is_not_stale(self) -> None:
        translation = self._translation(None)
        self.assertFalse(should_translate(translation, "same", {"Lantern": 2}))

    def test_changed_source_retranslates(self) -> None:
        translation = self._translation({"Lantern": 1})
        self.assertTrue(should_translate(translation, "changed", {"Lantern": 1}))


class RecordUsedVersionsTest(unittest.TestCase):
    def setUp(self) -> None:
        self._restore = {
            name: ctx.__dict__.get(name, _MISSING)
            for name in ("db", "files", "config", "chapters", "novels", "llm")
        }
        self.engine = create_engine("sqlite://")
        SQLModel.metadata.create_all(
            self.engine,
            tables=[NovelGlossary.__table__, ChapterTranslation.__table__],
        )

        @contextmanager
        def session():
            with Session(self.engine) as sess:
                yield sess

        self.saved: dict = {}
        ctx.__dict__["db"] = type("TestDB", (), {"session": staticmethod(session)})()
        ctx.__dict__["files"] = SimpleNamespace(
            load_text=lambda _path: "<p>Lantern and Unused</p>",
            save_text=lambda path, text: self.saved.update({path: text}),
            exists=lambda _path: True,
        )
        ctx.__dict__["config"] = SimpleNamespace(
            translator=SimpleNamespace(
                censor=False,
                model="test-model",
                min_len_ratio=1.2,
                request_token_budget=10_000,
                max_output_tokens=1_000,
                target_language="en",
            ),
        )
        ctx.__dict__["llm"] = None
        ctx.__dict__["novels"] = SimpleNamespace(
            get=lambda _novel_id: SimpleNamespace(language="zh"),
        )
        ctx.__dict__["chapters"] = SimpleNamespace(
            get_chapter_translation=lambda _chapter, _target: self._read_translation()
        )
        with Session(self.engine) as sess:
            sess.add(
                NovelGlossary(
                    novel_id=NOVEL_ID,
                    language=LANGUAGE.value,
                    terms={"Lantern": "linterna", "Unused": "sin usar"},
                    extra={
                        "versions": {"Lantern": 4, "Unused": 1},
                    },
                )
            )
            sess.commit()

        self.chapter = SimpleNamespace(
            novel_id=NOVEL_ID,
            serial=1,
            title="Chapter One",
            content_file="chapters/1.zst",
        )

    def tearDown(self) -> None:
        self.engine.dispose()
        for name, value in self._restore.items():
            if value is _MISSING:
                ctx.__dict__.pop(name, None)
            else:
                ctx.__dict__[name] = value

    def _read_translation(self):
        with Session(self.engine) as sess:
            return sess.exec(select(ChapterTranslation)).first()

    def _set_version(self, version: int) -> None:
        with Session(self.engine) as sess:
            row = sess.exec(select(NovelGlossary)).one()
            row.extra = {"versions": {"Lantern": version, "Unused": 1}}
            sess.add(row)
            sess.commit()

    def test_records_only_used_terms_at_their_versions(self) -> None:
        calls = []

        def fake_translate(*_args, **kwargs):
            calls.append(kwargs)
            return {
                "title_en": "Uno",
                "html": "<p>Farol</p>",
                "parts": 1,
                "glossary_used": {"Lantern": "linterna"},
            }

        with patch("lncrawl.services.translators.translate_chapter_html", fake_translate):
            result = TranslationService().translate_chapter(self.chapter, LANGUAGE)
            self.assertFalse(result["skipped"])

            translation = self._read_translation()
            self.assertEqual(translation.extra["glossary_used"], {"Lantern": 4})
            self.assertEqual(
                calls[0]["glossary"],
                {"Lantern": "linterna", "Unused": "sin usar"},
            )
            self.assertTrue(self.saved)

            self._set_version(5)
            result = TranslationService().translate_chapter(self.chapter, LANGUAGE)
            self.assertFalse(result["skipped"])

        translation = self._read_translation()
        self.assertEqual(translation.extra["glossary_used"], {"Lantern": 5})
        self.assertEqual(len(calls), 2)


if __name__ == "__main__":
    unittest.main()
