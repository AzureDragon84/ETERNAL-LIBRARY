"""Phase 3: summary source fallback, glossary use and CJK word counts."""

from contextlib import contextmanager
from types import SimpleNamespace
import unittest

import sqlmodel as sq
from sqlmodel import Session, SQLModel, create_engine

from lncrawl.context import ctx
from lncrawl.dao import (
    Chapter,
    ChapterSummary,
    ChapterTranslation,
    Narration,
    Novel,
    NovelGlossary,
)
from lncrawl.services.coverage import (
    NotTranslated,
    novel_coverage,
    read_source,
    require_summary,
    require_translation,
)
from lncrawl.services.glossary import summary_is_stale
from lncrawl.services.llm.estimate import estimate_words
from lncrawl.services.llm.prompts import summary_prompt
from lncrawl.services.summarizer import (
    SummarizerService,
    SummaryProfile,
    list_summaries,
    select_glossary,
    source_text,
    summarize_group,
    words_for,
)

NOVEL_ID = "NOVEL1"
CHAPTER_ID = "CHAP01"
CHINESE = "青云宗的山门在晨雾里打开。" * 400
GLOSSARY = {"青云宗": "Qingyun Sect", "青云": "Qingyun", "未出现": "Unused"}


class _Files:
    def __init__(self) -> None:
        self.data = {}

    def exists(self, path: str) -> bool:
        return path in self.data

    def load_text(self, path: str) -> str:
        return self.data[path]

    def save_text(self, path: str, text: str) -> None:
        self.data[path] = text


class _LLM:
    def __init__(self) -> None:
        self.prompts = []
        self.calls = []

    def workers(self, limit=None):
        return 4

    def generate(self, kind, system, prompt, **kwargs):
        self.prompts.append(prompt)
        self.calls.append(kwargs)
        return SimpleNamespace(text="### FILE: chapter_0001.txt\nA short summary.")


class _Chapters:
    def __init__(self, chapter) -> None:
        self.chapter = chapter
        self.translation = None

    def get(self, _chapter_id):
        return self.chapter

    def get_chapter_translation(self, _chapter, _language):
        return self.translation

    def get_many(self, _ids):
        return [self.chapter]


class SummaryPhaseThreeTest(unittest.TestCase):
    def setUp(self) -> None:
        self._missing = object()
        self._restore = {
            name: ctx.__dict__.get(name, self._missing)
            for name in (
                "db",
                "files",
                "config",
                "novels",
                "chapters",
                "summarizer",
                "volumes",
                "llm",
            )
        }
        self.engine = create_engine("sqlite://")
        SQLModel.metadata.create_all(
            self.engine,
            tables=[
                Novel.__table__,
                NovelGlossary.__table__,
                Chapter.__table__,
                ChapterTranslation.__table__,
                ChapterSummary.__table__,
                Narration.__table__,
            ],
        )

        @contextmanager
        def session():
            with Session(self.engine) as sess:
                yield sess

        self.files = _Files()
        self.llm = _LLM()
        self.terms = dict(GLOSSARY)
        self.versions = {"青云宗": 1, "青云": 1, "未出现": 1}
        self.translator = SimpleNamespace(
            target_language="en",
            summary_source="auto",
            summary_model="fake-summary-model",
            summary_profiles=[{"name": "detailed", "min_pct": 40, "max_pct": 45, "min_words": 120}],
            summary_max_output_tokens=32000,
            request_token_budget=60000,
        )
        ctx.__dict__["db"] = type("TestDB", (), {"session": staticmethod(session)})()
        ctx.__dict__["files"] = self.files
        ctx.__dict__["config"] = SimpleNamespace(translator=self.translator)

        def list_glossaries(_novel_id, include_details=False):
            if include_details:
                return {
                    "en": {
                        "terms": dict(self.terms),
                        "versions": dict(self.versions),
                    }
                }
            return {"en": dict(self.terms)}

        ctx.__dict__["novels"] = SimpleNamespace(
            get=lambda _novel_id: SimpleNamespace(
                id=NOVEL_ID, title="Fallback novel", language="zh"
            ),
            resolve_id=lambda value: value,
            list_glossaries=list_glossaries,
        )
        ctx.__dict__["chapters"] = None
        ctx.__dict__["summarizer"] = SimpleNamespace(profiles=lambda: [])
        ctx.__dict__["volumes"] = SimpleNamespace(list=lambda *_args, **_kwargs: [])
        ctx.__dict__["llm"] = self.llm

        with Session(self.engine, expire_on_commit=False) as sess:
            sess.add(
                Novel(
                    id=NOVEL_ID,
                    domain="example.test",
                    url="https://example.test/novel",
                    title="Fallback novel",
                    language="zh",
                )
            )
            self.chapter = Chapter(
                id=CHAPTER_ID,
                novel_id=NOVEL_ID,
                serial=1,
                url="https://example.test/1",
                title="第一章 山门",
            )
            sess.add(self.chapter)
            sess.commit()
        self.files.data[self.chapter.content_file] = f"<p>{CHINESE}</p>"
        self.chapters = _Chapters(self.chapter)
        ctx.__dict__["chapters"] = self.chapters

    def tearDown(self) -> None:
        self.engine.dispose()
        for name, value in self._restore.items():
            if value is self._missing:
                ctx.__dict__.pop(name, None)
            else:
                ctx.__dict__[name] = value

    def test_auto_reads_chinese_when_no_translation(self) -> None:
        source = source_text(self.chapter, "en")
        self.assertEqual(source["language"], "zh")
        self.assertFalse(source["translated"])
        self.assertIn("青云宗", source["text"])

        raw = read_source(self.chapter, "en", allow_source=True)
        self.assertEqual(raw["language"], "zh")
        with self.assertRaises(NotTranslated):
            read_source(self.chapter, "en")

    def test_translation_setting_still_wins_in_auto_and_source_prefers_raw(self) -> None:
        self.translator.summary_source = "translation"
        with self.assertRaises(NotTranslated):
            source_text(self.chapter, "en")

        self.translator.summary_source = "auto"
        self.chapters.translation = SimpleNamespace(
            is_available=True,
            content_file="translated.en.zst",
            chapter_title="Chapter 1",
            language="en",
        )
        self.files.data["translated.en.zst"] = (
            "<p>The Qingyun Sect gate opens in the morning mist.</p>"
        )
        # `read_source` uses the translator lookup result from the service stub.
        ctx.chapters.get_chapter_translation = lambda _chapter, _language: self.chapters.translation
        auto = source_text(self.chapter, "en")
        self.assertTrue(auto["translated"])
        self.assertEqual(auto["text"][:9], "The Qingy")

        self.translator.summary_source = "source"
        raw = source_text(self.chapter, "en")
        self.assertFalse(raw["translated"])
        self.assertEqual(raw["language"], "zh")

    def test_preflight_accepts_auto_summary_but_narration_stays_strict(self) -> None:
        self.assertEqual(require_summary([CHAPTER_ID], "en"), "en")
        with self.assertRaises(NotTranslated):
            require_translation([CHAPTER_ID], "en")

        coverage = novel_coverage(NOVEL_ID, "en", profiles=[])
        chapter = coverage["chapters"][0]
        self.assertEqual(coverage["summary_source"], "auto")
        self.assertTrue(chapter["summary_ready"])
        self.assertFalse(chapter["ready"])

        self.translator.summary_source = "translation"
        coverage = novel_coverage(NOVEL_ID, "en", profiles=[])
        self.assertFalse(coverage["chapters"][0]["summary_ready"])

    def test_cjk_word_estimate_keeps_the_band_above_the_floor(self) -> None:
        self.assertEqual(estimate_words("word " * 400), 400)
        self.assertEqual(estimate_words("中" * 170), 100)

        profile = SummaryProfile(name="detailed", min_pct=40, max_pct=45)
        low, _high = words_for(estimate_words(CHINESE), profile)
        self.assertGreater(low, 120)
        self.assertGreater(low, 1000)

    def test_glossary_is_filtered_ordered_deduplicated_and_capped(self) -> None:
        terms = {f"Term{i:03d}": f"Name{i:03d}" for i in range(130)}
        text = " ".join(reversed(list(terms)))
        selected = select_glossary([(text, False)], terms)
        self.assertEqual(len(selected), 120)
        self.assertEqual(list(selected.values()), [f"Name{i:03d}" for i in range(129, 9, -1)])

        translated = {"甲": "Qing Yun", "乙": "Qing Yun", "丙": "Sect"}
        selected = select_glossary([("Qing Yun and Sect", True)], translated)
        self.assertEqual(list(selected), ["甲", "丙"])
        self.assertEqual(list(selected.values()), ["Qing Yun", "Sect"])

    def test_prompt_receives_glossary_and_source_language(self) -> None:
        prompt = summary_prompt(
            [("chapter_0001.txt", "第一章", CHINESE, 700, 800, "zh")],
            glossary={"青云宗": "Qingyun Sect"},
            language="en",
        )
        self.assertIn("The chapter text is in Chinese. Write the summary in English.", prompt)
        self.assertIn("Qingyun Sect", prompt)
        self.assertIn("Original length: about", prompt)
        self.assertNotIn("Original length: about 1 words", prompt)
        # The old five-field payload still works for smoke tests and callers.
        self.assertIn("Original length", summary_prompt([("a.txt", "T", "word " * 10, 4, 5)]))

    def test_summary_stores_source_metadata_and_target_language(self) -> None:
        result = summarize_group([CHAPTER_ID], "detailed", "en", job_id=None)
        self.assertEqual(result["stored"], 1)

        with Session(self.engine) as sess:
            row = sess.exec(sq.select(ChapterSummary)).one()
            self.assertEqual(row.language, "en")
            self.assertEqual(row.profile, "detailed")
            self.assertEqual(row.extra["source_language"], "zh")
            self.assertFalse(row.extra["translated"])
            self.assertGreater(row.extra["target_words"][0], 120)
            self.assertGreater(row.word_count, 1000)

        prompt = self.llm.prompts[0]
        self.assertIn("Qingyun Sect", prompt)
        self.assertNotIn("Unused", prompt)
        self.assertIn("The chapter text is in Chinese. Write the summary in English.", prompt)
        self.assertTrue(self.files.exists(row.content_file))

    def test_summary_request_names_its_job_novel_and_chapter(self) -> None:
        summarize_group([CHAPTER_ID], "detailed", "en", job_id="JOB9")
        self.assertTrue(self.llm.calls)
        for call in self.llm.calls:
            self.assertEqual(
                (call.get("novel_id"), call.get("chapter_serial"), call.get("job_id")),
                (NOVEL_ID, 1, "JOB9"),
            )

    def test_summary_goes_stale_when_a_used_glossary_term_changes(self) -> None:
        result = summarize_group([CHAPTER_ID], "detailed", "en", job_id=None)
        self.assertEqual(result["stored"], 1)

        page = list_summaries(novel_id=NOVEL_ID, language="en")
        row = page["items"][0]
        self.assertFalse(row["stale"])
        used = row["extra"]["glossary_used"]
        self.assertEqual(used["青云宗"], 1)
        self.assertNotIn("未出现", used)

        chapter_rows = SummarizerService().list_for_chapter(self.chapter, "en")
        self.assertFalse(chapter_rows[0]["stale"])
        self.assertTrue(chapter_rows[0]["is_available"])

        self.versions["青云宗"] = 2
        page = list_summaries(novel_id=NOVEL_ID, language="en")
        self.assertTrue(page["items"][0]["stale"])
        chapter_rows = SummarizerService().list_for_chapter(self.chapter, "en")
        self.assertTrue(chapter_rows[0]["stale"])

        # A removed or merged source term leaves the live term map. Its version
        # tombstone stays behind, as `next_versions` keeps one after a merge.
        self.terms.pop("青云宗")
        page = list_summaries(novel_id=NOVEL_ID, language="en")
        self.assertTrue(page["items"][0]["stale"])

    def test_legacy_summary_without_used_terms_is_not_stale(self) -> None:
        result = summarize_group([CHAPTER_ID], "detailed", "en", job_id=None)
        self.assertEqual(result["stored"], 1)

        with Session(self.engine) as sess:
            row = sess.exec(sq.select(ChapterSummary)).one()
            extra = dict(row.extra or {})
            extra.pop("glossary_used", None)
            row.extra = extra
            sess.add(row)
            sess.commit()

        self.versions["青云宗"] = 2
        page = list_summaries(novel_id=NOVEL_ID, language="en")
        self.assertFalse(page["items"][0]["stale"])

    def test_summary_staleness_rules(self) -> None:
        self.assertFalse(summary_is_stale({}, {"青云宗": 2}))
        self.assertFalse(summary_is_stale({"glossary_used": {}}, {"青云宗": 2}))
        self.assertTrue(summary_is_stale({"glossary_used": {"青云宗": 1}}, {"青云宗": 2}))
        # A summary that used only the merge survivor stays fresh.
        self.assertFalse(summary_is_stale({"glossary_used": {"青云": 1}}, {"青云": 1}))
        self.assertTrue(summary_is_stale({"glossary_used": {"青云宗": 1}}, {}))
        self.assertTrue(
            summary_is_stale(
                {"glossary_used": {"青云宗": 1}},
                {"青云": 1},
            )
        )


if __name__ == "__main__":
    unittest.main()
