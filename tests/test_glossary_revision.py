"""Regression tests for the glossary revision token.

The token is `NovelGlossary.updated_at`, so the two writes that can invalidate
an editor's copy are a successful flat save and a details-only backfill. Both
must advance it, and a second attempt with the old token must still be rejected
(not just the first one).
"""

from contextlib import contextmanager
import unittest
from unittest.mock import patch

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
from lncrawl.services.novels import NovelService
from lncrawl.utils.time_utils import current_timestamp

NOVEL_ID = "NOVEL1"
LANGUAGE = LanguageCode("es")
_MISSING = object()


class GlossaryRevisionTest(unittest.TestCase):
    def setUp(self) -> None:
        self._restore = ctx.__dict__.get("db", _MISSING)
        self._now = current_timestamp() + 1_000
        self._clock = patch(
            "lncrawl.dao._base.current_timestamp",
            side_effect=self._next_timestamp,
        )
        self._clock.start()
        self.addCleanup(self._clock.stop)
        self.engine = create_engine("sqlite://")
        SQLModel.metadata.create_all(
            self.engine,
            tables=[
                Novel.__table__,
                NovelGlossary.__table__,
                ChapterGlossaryStale.__table__,
                ChapterTranslation.__table__,
                Chapter.__table__,
            ],
        )

        @contextmanager
        def session():
            with Session(self.engine) as sess:
                yield sess

        ctx.__dict__["db"] = type("TestDB", (), {"session": staticmethod(session)})()
        self.service = NovelService()
        with Session(self.engine) as sess:
            sess.add(
                Novel(
                    id=NOVEL_ID,
                    domain="example.com",
                    url="https://example.com/novel",
                    title="Revision test",
                    language="zh",
                )
            )
            sess.commit()

    def tearDown(self) -> None:
        self.engine.dispose()
        if self._restore is _MISSING:
            ctx.__dict__.pop("db", None)
        else:
            ctx.__dict__["db"] = self._restore

    def _next_timestamp(self) -> int:
        self._now += 1
        return self._now

    def _revision(self) -> int:
        return self.service.list_glossaries(NOVEL_ID, include_details=True)["es"]["revision"]

    def _seed(self) -> None:
        self.service.update_glossary(
            NOVEL_ID,
            LANGUAGE,
            {"Lantern": "linterna"},
            details={},
        )

    @staticmethod
    def _save(service: NovelService, revision: int) -> None:
        service.update_glossary(
            NOVEL_ID,
            LANGUAGE,
            {"Lantern": "linterna"},
            expected_revision=revision,
        )

    def test_successful_save_advances_revision_then_two_stale_saves_fail(self) -> None:
        self._seed()
        first = self._revision()

        self._save(self.service, first)
        second = self._revision()
        self.assertGreater(second, first)

        # A tab that loaded `first` before the save must not succeed on either
        # attempt; the conflict is not consumed by the first rejection.
        for _ in range(2):
            with self.assertRaises(ServerError) as raised:
                self._save(self.service, first)
            self.assertEqual(raised.exception.status_code, 409)
        self.assertEqual(self._revision(), second)

    def test_details_backfill_advances_revision_and_old_token_is_stale(self) -> None:
        self._seed()
        before_backfill = self._revision()

        filled = self.service.update_glossary_details(
            NOVEL_ID,
            LANGUAGE,
            {"Lantern": {"type": "item", "status": "approved"}},
            expected_revision=before_backfill,
        )
        self.assertEqual(filled, 1)
        after_backfill = self._revision()
        self.assertGreater(after_backfill, before_backfill)

        with self.assertRaises(ServerError) as first_stale:
            self._save(self.service, before_backfill)
        self.assertEqual(first_stale.exception.status_code, 409)

        with self.assertRaises(ServerError) as second_stale:
            self._save(self.service, before_backfill)
        self.assertEqual(second_stale.exception.status_code, 409)
        self.assertEqual(self._revision(), after_backfill)

    def test_stale_details_backfill_is_rejected(self) -> None:
        self._seed()
        before_save = self._revision()
        self._save(self.service, before_save)

        with self.assertRaises(ServerError) as stale:
            self.service.update_glossary_details(
                NOVEL_ID,
                LANGUAGE,
                {"Lantern": {"type": "item"}},
                expected_revision=before_save,
            )
        self.assertEqual(stale.exception.status_code, 409)


if __name__ == "__main__":
    unittest.main()
