"""A request row names its job, novel and chapter, even on error."""

from contextlib import contextmanager
from types import SimpleNamespace
import unittest

from sqlmodel import Session, SQLModel, create_engine, select

from lncrawl.context import ctx
from lncrawl.dao import Novel, NovelTranslation
from lncrawl.dao.llm import LLMQuotaDaily, LLMRequest
from lncrawl.services.llm.gemini import ChatResult, ProviderError
from lncrawl.services.llm.ledger import Ledger
from lncrawl.services.llm.pool import KeyPool, TaskLimits
from lncrawl.services.translators import TranslationService

MISSING = object()
LIMITS = TaskLimits(
    model="test-model", rpm=100, tpm=1_000_000, rpd=100_000,
    max_output_tokens=1024, temperature=0.0, timeout=30.0,
)


class Store:
    def raw(self):
        return [{"name": "k1", "key": "secret", "project": "p1"}]


class LLMRequestLoggingTest(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://")
        SQLModel.metadata.create_all(
            self.engine,
            tables=[LLMQuotaDaily.__table__, LLMRequest.__table__, NovelTranslation.__table__],
        )

    def tearDown(self):
        self.engine.dispose()

    def pool(self, sender):
        ledger = Ledger(session_factory=lambda: Session(self.engine))
        return KeyPool(
            Store(), lambda _task: LIMITS, ledger=ledger,
            sender=sender, model_limits_for=lambda _m: LIMITS,
        )

    def rows(self):
        with Session(self.engine) as sess:
            return list(sess.exec(select(LLMRequest)).all())

    def test_error_row_carries_job_novel_and_chapter(self):
        def fail(*_a, **_k):
            raise ProviderError("provider down")

        with self.assertRaises(Exception):
            self.pool(fail).generate(
                "translate", "sys", "prompt", retries=0,
                novel_id="NOVEL9", chapter_serial=42, job_id="JOB9",
            )
        rows = self.rows()
        self.assertTrue(rows)
        for row in rows:
            self.assertEqual(
                (row.job_id, row.novel_id, row.chapter_serial, row.status),
                ("JOB9", "NOVEL9", 42, "error"),
            )

    def test_novel_translation_passes_job_and_novel_ids(self):
        seen = []

        class FakeLLM:
            def generate(self, _task, _system, _prompt, **kwargs):
                seen.append(kwargs)
                return ChatResult(
                    text="done", model="test-model",
                    prompt_tokens=3, completion_tokens=2, total_tokens=5,
                )

        @contextmanager
        def session():
            with Session(self.engine) as sess:
                yield sess

        restore = {n: ctx.__dict__.get(n, MISSING) for n in ("llm", "config", "novels", "db")}
        ctx.__dict__["llm"] = FakeLLM()
        ctx.__dict__["config"] = SimpleNamespace(translator=SimpleNamespace(
            censor=False, target_language="en", model="test-model",
        ))
        ctx.__dict__["novels"] = SimpleNamespace(get_novel_translation=lambda *_a: None)
        ctx.__dict__["db"] = SimpleNamespace(session=session)
        try:
            novel = Novel(id="NOVEL9", domain="example.com", url="https://example.com/n",
                          title="标题", tags=[], language="zh")
            TranslationService().translate_novel(novel, "en", job_id="JOB9")
        finally:
            for name, value in restore.items():
                if value is MISSING:
                    ctx.__dict__.pop(name, None)
                else:
                    ctx.__dict__[name] = value

        self.assertTrue(seen)
        for kwargs in seen:
            self.assertEqual(
                (kwargs.get("job_id"), kwargs.get("novel_id"), kwargs.get("chapter_serial")),
                ("JOB9", "NOVEL9", 0),
            )


if __name__ == "__main__":
    unittest.main()
