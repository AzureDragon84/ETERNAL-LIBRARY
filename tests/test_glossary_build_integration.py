"""A real glossary build keeps a locked term and its version.

This test runs the whole local build path: chapter loading, jieba mining,
prompt building, response parsing, validation, the handler, and the glossary
save service. Only the external LLM call is replaced. The build proposes a new
rendering for the locked term and one new term, so the test checks both the
write and the lock protection.
"""

from contextlib import contextmanager
from importlib.util import find_spec
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from sqlmodel import Session, SQLModel, create_engine

from lncrawl.context import ctx
from lncrawl.dao import (
    Chapter,
    ChapterGlossaryStale,
    ChapterTranslation,
    GlossaryBatchCache,
    LanguageCode,
    Novel,
    NovelGlossary,
)
from lncrawl.services.file import FileService
from lncrawl.services.glossary import Candidate
from lncrawl.services.novels import NovelService
from lncrawl.services.scheduler.handlers.glossary import (
    GlossaryHandler,
    rejected_candidates,
)

NOVEL_ID = "NOVEL1"
LANGUAGE = LanguageCode("es")
HAVE_GLOSSARY_EXTRA = find_spec("jieba") is not None and find_spec("pypinyin") is not None
_MISSING = object()


@unittest.skipUnless(HAVE_GLOSSARY_EXTRA, "glossary extra is not installed")
class GlossaryBuildIntegrationTest(unittest.TestCase):
    def setUp(self) -> None:
        self._restore = {
            name: ctx.__dict__.get(name, _MISSING)
            for name in ("db", "files", "config", "novels", "llm")
        }
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.engine = create_engine("sqlite://")
        SQLModel.metadata.create_all(
            self.engine,
            tables=[
                Novel.__table__,
                NovelGlossary.__table__,
                Chapter.__table__,
                GlossaryBatchCache.__table__,
                ChapterGlossaryStale.__table__,
                ChapterTranslation.__table__,
            ],
        )

        @contextmanager
        def session():
            with Session(self.engine) as sess:
                yield sess

        ctx.__dict__["db"] = type("TestDB", (), {"session": staticmethod(session)})()
        ctx.__dict__["config"] = SimpleNamespace(
            app=SimpleNamespace(app_dir=Path(self.temp.name)),
            translator=SimpleNamespace(target_language="en"),
        )
        ctx.__dict__["files"] = FileService()
        self.service = NovelService()
        ctx.__dict__["novels"] = self.service

        with Session(self.engine) as sess:
            sess.add(
                Novel(
                    id=NOVEL_ID,
                    domain="example.com",
                    url="https://example.com/novel",
                    title="Build integration",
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
            sess.commit()

        chapter_path = Path(self.temp.name) / Chapter.content_path(NOVEL_ID, 1)
        chapter_path.parent.mkdir(parents=True)
        chapter_path.write_text("<p>星舰 星舰。星耀 星耀。青云宗 青云宗。</p>", encoding="utf-8")

        self.service.update_glossary(NOVEL_ID, LANGUAGE, {"星舰": "nave"})
        self.service.update_glossary(NOVEL_ID, LANGUAGE, {"星舰": "starship"})
        entry = self.service.list_glossaries(NOVEL_ID, LANGUAGE, include_details=True)["es"]
        entry = self.service.set_glossary_lock(NOVEL_ID, LANGUAGE, "星舰", True, entry["revision"])
        self.version = entry["versions"]["星舰"]
        self.assertEqual(self.version, 2)

    def tearDown(self) -> None:
        self.engine.dispose()
        for name, value in self._restore.items():
            if value is _MISSING:
                ctx.__dict__.pop(name, None)
            else:
                ctx.__dict__[name] = value

    def test_real_build_keeps_the_lock_and_version(self) -> None:
        prompts = []

        def generate(_kind, _system, prompt, **_kwargs):
            prompts.append(prompt)
            return SimpleNamespace(
                text=json.dumps(
                    {
                        "星耀": {
                            "en": "Xingyao",
                            "type": "person",
                            "render": "transliterate",
                        },
                        "青云": {"type": "junk", "notes": "common word"},
                    }
                )
            )

        ctx.__dict__["llm"] = SimpleNamespace(generate=generate, workers=lambda limit=None: 1)
        job = SimpleNamespace(
            id="JOB1",
            extra={"novel_id": NOVEL_ID, "language": LANGUAGE.value},
            total=1,
            is_running=True,
        )
        handler = GlossaryHandler(job)
        handler._set_extra = lambda **values: job.extra.update(values)

        handler.run()

        self.assertTrue(prompts)
        # A saved term no longer spends a candidate slot; it only guides the
        # renderings through the KNOWN list.
        self.assertNotIn("TERM: 星舰", prompts[0])
        self.assertIn("KNOWN: 星舰 => starship", prompts[0])
        self.assertIn("TERM: 星耀", prompts[0])
        after = self.service.list_glossaries(NOVEL_ID, LANGUAGE, include_details=True)["es"]
        self.assertEqual(after["terms"]["星舰"], "starship")
        self.assertEqual(after["terms"]["星耀"], "Xingyao")
        self.assertEqual(after["locked"], ["星舰"])
        self.assertEqual(after["versions"]["星舰"], self.version)
        self.assertEqual(after["rejected"], ["青云"])
        # The model rejected this term; its reason must survive the store.
        self.assertEqual(after["rejections"]["青云"], "common word")
        self.assertEqual(job.extra["glossary_added"], 1)
        self.assertEqual(job.extra["glossary_rejected"], 1)
        self.assertEqual(job.extra["glossary_remaining"], 0)
        self.assertEqual(job.extra["glossary_error_count"], 0)


class RejectedCandidateTest(unittest.TestCase):
    def test_miner_model_and_merge_drops_keep_their_reason(self) -> None:
        rows = [
            Candidate("Kept"),
            Candidate("Miner", status="rejected", dropped_reason="contained"),
            Candidate("Model", status="rejected", dropped_reason="common noun"),
            Candidate("Merged", status="merged", dropped_reason="merged into Kept"),
        ]

        self.assertEqual(
            rejected_candidates(rows),
            {
                "Miner": "contained in a longer term",
                "Model": "common noun",
                "Merged": "merged into Kept",
            },
        )


if __name__ == "__main__":
    unittest.main()
