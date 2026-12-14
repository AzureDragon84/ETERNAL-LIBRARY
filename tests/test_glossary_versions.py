"""Per-term versions and stale chapter impact.

A version moves only when the saved rendering moves. A translation records the
versions it used, so editing an unused term leaves every chapter alone.
"""

from contextlib import contextmanager
from types import SimpleNamespace
import unittest
from unittest.mock import patch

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
from lncrawl.exceptions import ServerError
from lncrawl.services.glossary import (
    Candidate,
    Validation,
    live_locks,
    next_versions,
    stale_used,
    translation_is_stale,
    used_versions,
)
from lncrawl.services.novels import NovelService
from lncrawl.services.scheduler.handlers.glossary import GlossaryHandler

NOVEL_ID = "NOVEL1"
LANGUAGE = LanguageCode("es")
_MISSING = object()


class VersionRulesTest(unittest.TestCase):
    def test_unchanged_rendering_does_not_move_the_version(self) -> None:
        versions = next_versions({"Lantern": "linterna"}, {"Lantern": "linterna"}, {"Lantern": 4})
        self.assertEqual(versions["Lantern"], 4)

    def test_changed_rendering_moves_the_version(self) -> None:
        versions = next_versions({"Lantern": "linterna"}, {"Lantern": "farol"}, {"Lantern": 4})
        self.assertEqual(versions["Lantern"], 5)

    def test_legacy_term_starts_at_one_and_a_first_change_moves_to_two(self) -> None:
        versions = next_versions({"Lantern": "linterna"}, {"Lantern": "farol"}, None)
        self.assertEqual(versions["Lantern"], 2)

    def test_new_term_starts_at_one(self) -> None:
        versions = next_versions({}, {"Ledger": "registro"}, None)
        self.assertEqual(versions["Ledger"], 1)

    def test_removed_term_keeps_a_tombstone_and_readd_moves_past_it(self) -> None:
        versions = next_versions({"Lantern": "linterna", "Ledger": "registro"}, {}, {"Lantern": 4})
        self.assertEqual(versions["Lantern"], 4)
        versions = next_versions({}, {"Lantern": "farol"}, versions)
        self.assertEqual(versions["Lantern"], 5)

    def test_stale_compares_only_used_terms(self) -> None:
        used = {"Lantern": 1}
        versions = {"Lantern": 1, "Ledger": 3}
        self.assertEqual(stale_used(used, versions), [])
        self.assertFalse(translation_is_stale({"glossary_used": used}, versions))
        self.assertTrue(translation_is_stale({"glossary_used": {"Lantern": 2}}, versions))

    def test_removed_used_term_is_stale_and_legacy_is_not(self) -> None:
        stale = stale_used({"Lantern": 1}, {"Ledger": 1})
        self.assertEqual(stale[0]["current"], None)
        self.assertTrue(translation_is_stale({"glossary_used": {"Lantern": 1}}, {"Ledger": 1}))
        self.assertFalse(translation_is_stale({}, {"Lantern": 1}))
        self.assertEqual(used_versions(None), {})

    def test_locks_are_limited_to_live_terms(self) -> None:
        self.assertEqual(
            live_locks({"Lantern": "linterna"}, {"locked": ["Lantern", "Old"]}), ["Lantern"]
        )
        self.assertEqual(live_locks({"Lantern": "linterna"}, {"locked": "Lantern"}), [])


class GlossaryVersionStoreTest(unittest.TestCase):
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
                GlossaryBatchCache.__table__,
            ],
        )

        @contextmanager
        def session():
            with Session(self.engine) as sess:
                yield sess

        ctx.__dict__["db"] = type("TestDB", (), {"session": staticmethod(session)})()
        ctx.__dict__["files"] = SimpleNamespace(exists=lambda _path: True)
        ctx.__dict__["config"] = SimpleNamespace(translator=SimpleNamespace(target_language="en"))
        self.service = NovelService()
        with Session(self.engine) as sess:
            sess.add(
                Novel(
                    id=NOVEL_ID,
                    domain="example.com",
                    url="https://example.com/novel",
                    title="Version test",
                    language="zh",
                )
            )
            for serial, title in ((1, "One"), (2, "Two"), (3, "Three")):
                sess.add(
                    Chapter(
                        novel_id=NOVEL_ID,
                        serial=serial,
                        url=f"https://example.com/{serial}",
                        title=title,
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

    def _details(self):
        return self.service.list_glossaries(NOVEL_ID, LANGUAGE, include_details=True)["es"]

    def test_save_moves_only_changed_renderings(self) -> None:
        self.service.update_glossary(NOVEL_ID, LANGUAGE, {"Lantern": "linterna"})
        self.assertEqual(self._details()["versions"], {"Lantern": 1})

        self.service.update_glossary(NOVEL_ID, LANGUAGE, {"Lantern": "linterna"})
        self.assertEqual(self._details()["versions"], {"Lantern": 1})

        self.service.update_glossary(NOVEL_ID, LANGUAGE, {"Lantern": "farol"})
        self.assertEqual(self._details()["versions"], {"Lantern": 2})

        self.service.update_glossary(NOVEL_ID, LANGUAGE, {"Lantern": "farol", "Ledger": "registro"})
        self.assertEqual(self._details()["versions"], {"Lantern": 2, "Ledger": 1})

        self.service.update_glossary_details(
            NOVEL_ID,
            LANGUAGE,
            {"Lantern": {"type": "item"}},
        )
        self.assertEqual(self._details()["versions"], {"Lantern": 2, "Ledger": 1})

        self.service.update_glossary(NOVEL_ID, LANGUAGE, {"Ledger": "registro"})
        self.assertEqual(self._details()["versions"], {"Ledger": 1})

        self.service.update_glossary(NOVEL_ID, LANGUAGE, {"Ledger": "registro", "Lantern": "farol"})
        self.assertEqual(self._details()["versions"], {"Lantern": 3, "Ledger": 1})

    def test_lock_survives_a_build_and_is_dropped_with_the_term(self) -> None:
        self.service.update_glossary(
            NOVEL_ID,
            LANGUAGE,
            {"Lantern": "linterna"},
            details={"Lantern": {"type": "item"}},
        )
        entry = self._details()
        entry = self.service.set_glossary_lock(
            NOVEL_ID, LANGUAGE, "Lantern", True, entry["revision"]
        )
        self.assertEqual(entry["locked"], ["Lantern"])
        self.assertEqual(entry["details"]["Lantern"], {"type": "item"})
        version = entry["versions"]["Lantern"]

        self.service.update_glossary(
            NOVEL_ID,
            LANGUAGE,
            {"Lantern": "linterna", "Ledger": "registro"},
        )
        after_build = self._details()
        self.assertEqual(after_build["locked"], ["Lantern"])
        self.assertEqual(after_build["versions"]["Lantern"], version)

        self.service.update_glossary(NOVEL_ID, LANGUAGE, {"Ledger": "registro"})
        self.assertEqual(self._details()["locked"], [])

        self.service.update_glossary(
            NOVEL_ID, LANGUAGE, {"Lantern": "linterna", "Ledger": "registro"}
        )
        self.assertEqual(self._details()["locked"], [])
        self.assertEqual(self._details()["versions"]["Lantern"], version + 1)

    def test_build_handler_keeps_a_lock_and_the_term_version(self) -> None:
        self.service.update_glossary(
            NOVEL_ID,
            LANGUAGE,
            {"Lantern": "linterna"},
            details={"Lantern": {"type": "item"}},
            rejected_terms=["Ghost"],
        )
        entry = self._details()
        entry = self.service.set_glossary_lock(
            NOVEL_ID, LANGUAGE, "Lantern", True, entry["revision"]
        )
        version = entry["versions"]["Lantern"]

        job = SimpleNamespace(
            id="JOB1",
            extra={"novel_id": NOVEL_ID, "language": LANGUAGE.value},
            total=1,
            is_running=True,
        )
        handler = GlossaryHandler(job)
        handler._set_extra = lambda **values: job.extra.update(values)
        handler._load_chapters = lambda novel_id, limit: [(1, "Lantern Ledger")]
        candidates = [
            Candidate(zh="Lantern", freq=1, contexts=["Lantern"], gates={"pos"}),
            Candidate(zh="Ledger", freq=1, contexts=["Ledger"], gates={"pos"}),
        ]
        llm = SimpleNamespace(
            generate=lambda *args, **kwargs: SimpleNamespace(text="ok"),
            workers=lambda limit=None: 2,
        )

        with (
            patch.object(ctx, "novels", self.service),
            patch.object(ctx, "llm", llm),
            patch(
                "lncrawl.services.scheduler.handlers.glossary.mine",
                return_value=candidates,
            ) as mine_mock,
            patch(
                "lncrawl.services.scheduler.handlers.glossary.mark",
                return_value=[],
            ),
            patch(
                "lncrawl.services.scheduler.handlers.glossary.decision_prompt",
                return_value="prompt",
            ),
            patch(
                "lncrawl.services.scheduler.handlers.glossary.parse_decisions",
                return_value={
                    "Lantern": {"en": "linterna", "type": "item"},
                    "Ledger": {"en": "registro", "type": "item"},
                },
            ),
            patch(
                "lncrawl.services.scheduler.handlers.glossary.validate",
                return_value=Validation(
                    terms={"Lantern": "linterna", "Ledger": "registro"},
                    details={"Lantern": {"type": "item"}, "Ledger": {"type": "item"}},
                ),
            ),
        ):
            handler.run()

        after = self._details()
        self.assertEqual(after["locked"], ["Lantern"])
        self.assertEqual(after["versions"]["Lantern"], version)
        # The build also fills the report columns of a saved term.
        self.assertEqual(
            after["details"]["Lantern"],
            {"type": "item", "freq": 1, "first_serial": 1, "last_serial": 1},
        )
        self.assertEqual(after["terms"]["Ledger"], "registro")
        self.assertEqual(
            set(mine_mock.call_args.kwargs["exclude"]),
            {"Lantern", "Ghost"},
        )
        self.assertEqual(job.extra["glossary_added"], 1)
        self.assertEqual(job.extra["glossary_remaining"], 0)
        self.assertEqual(job.extra["glossary_error_count"], 0)

    def test_allow_rejected_removes_only_the_chosen_term(self) -> None:
        self.service.update_glossary(
            NOVEL_ID,
            LANGUAGE,
            {"Lantern": "linterna"},
            rejected_terms=["Ghost", "Old", "Keep"],
        )
        entry = self._details()
        entry = self.service.allow_rejected(NOVEL_ID, LANGUAGE, "Ghost", entry["revision"])
        self.assertEqual(entry["rejected"], ["Keep", "Old"])
        self.assertEqual(entry["versions"]["Lantern"], 1)

    def test_lock_and_restore_reject_bad_terms_and_stale_revisions(self) -> None:
        self.service.update_glossary(
            NOVEL_ID,
            LANGUAGE,
            {"Lantern": "linterna"},
            rejected_terms=["Ghost"],
        )
        entry = self._details()

        with self.assertRaises(ServerError) as unknown:
            self.service.set_glossary_lock(NOVEL_ID, LANGUAGE, "Missing", True, entry["revision"])
        self.assertEqual(unknown.exception.status_code, 404)

        with self.assertRaises(ServerError) as conflict:
            self.service.set_glossary_lock(
                NOVEL_ID, LANGUAGE, "Lantern", True, entry["revision"] + 1
            )
        self.assertEqual(conflict.exception.status_code, 409)

        with self.assertRaises(ServerError) as not_rejected:
            self.service.allow_rejected(NOVEL_ID, LANGUAGE, "Lantern", entry["revision"])
        self.assertEqual(not_rejected.exception.status_code, 404)

        with self.assertRaises(ServerError) as stale_restore:
            self.service.allow_rejected(NOVEL_ID, LANGUAGE, "Ghost", entry["revision"] + 1)
        self.assertEqual(stale_restore.exception.status_code, 409)

    def test_impact_marks_only_chapters_that_used_the_changed_term(self) -> None:
        self.service.update_glossary(
            NOVEL_ID,
            LANGUAGE,
            {"Lantern": "farol", "Ledger": "registro"},
        )
        versions = self._details()["versions"]
        with Session(self.engine) as sess:
            sess.add(
                ChapterTranslation(
                    novel_id=NOVEL_ID,
                    chapter_serial=1,
                    language=LANGUAGE.value,
                    chapter_title="Uno",
                    content_hash="hash1",
                    extra={"glossary_used": {"Lantern": versions["Lantern"]}},
                )
            )
            sess.add(
                ChapterTranslation(
                    novel_id=NOVEL_ID,
                    chapter_serial=2,
                    language=LANGUAGE.value,
                    chapter_title="Dos",
                    content_hash="hash2",
                    extra={"glossary_used": {"Ledger": versions["Ledger"]}},
                )
            )
            sess.add(
                ChapterTranslation(
                    novel_id=NOVEL_ID,
                    chapter_serial=3,
                    language=LANGUAGE.value,
                    chapter_title="Tres",
                    content_hash="hash3",
                    extra={},
                )
            )
            sess.commit()

        self.service.update_glossary(
            NOVEL_ID,
            LANGUAGE,
            {"Lantern": "linterna", "Ledger": "registro"},
        )
        impact = self.service.glossary_impact(NOVEL_ID, LANGUAGE)

        self.assertEqual(impact["total"], 1)
        self.assertEqual(impact["terms"], ["Lantern"])
        self.assertEqual(impact["chapters"][0]["serial"], 1)
        self.assertEqual(impact["chapters"][0]["title"], "Uno")
        self.assertEqual(impact["chapters"][0]["terms"][0]["used"], 1)
        self.assertEqual(impact["chapters"][0]["terms"][0]["current"], 2)

        self.service.update_glossary(NOVEL_ID, LANGUAGE, {"Ledger": "registro"})
        removed = self.service.glossary_impact(NOVEL_ID, LANGUAGE)
        self.assertEqual(removed["total"], 1)
        self.assertIsNone(removed["chapters"][0]["terms"][0]["current"])


if __name__ == "__main__":
    unittest.main()
