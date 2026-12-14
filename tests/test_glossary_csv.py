"""CSV export and import for one novel glossary.

The file is the hand-review format: UTF-8 with a BOM, LF line endings, one row
per live term. Import reads the header, protects locked terms, checks the
revision before writing, and keeps an unchanged term at its version.

Run from the project root:

    .venv/bin/python -m unittest discover -s tests -p "test_*.py" -v
"""

from contextlib import contextmanager
import csv
import io
from types import SimpleNamespace
import unittest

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
from lncrawl.services.glossary import (
    export_glossary_csv,
    normalized_detail,
    parse_glossary_csv,
)
from lncrawl.services.novels import NovelService

NOVEL_ID = "NOVEL1"
LANGUAGE = LanguageCode("es")
_MISSING = object()


class GlossaryCsvFormatTest(unittest.TestCase):
    def test_export_has_a_bom_the_full_header_and_lf_endings(self) -> None:
        text = export_glossary_csv(
            {"Lantern": "linterna"},
            {"Lantern": {"type": "item", "aliases": ["lamp"]}},
            ["Lantern"],
            review={"Lantern": {"call": "keep", "reason": "main prop"}},
        )

        self.assertTrue(
            text.startswith(
                "\ufeffzh,en,type,subtype,render,gender,aliases,status,notes,"
                "pinyin_override,merged_into,locked,freebuff_verdict,"
                "freebuff_reason,confidence,pinyin,freq,first_serial,last_serial\n"
            )
        )
        self.assertNotIn("\r\n", text)
        rows = list(csv.reader(io.StringIO(text.lstrip("\ufeff"))))
        self.assertEqual(rows[1][0], "Lantern")
        self.assertEqual(rows[1][1], "linterna")
        self.assertEqual(rows[1][6], "lamp")
        self.assertEqual(rows[1][7], "approved")
        self.assertEqual(rows[1][11], "true")
        self.assertEqual(rows[1][12], "keep")
        self.assertEqual(rows[1][13], "main prop")

    def test_report_columns_are_exported_but_not_imported(self) -> None:
        text = export_glossary_csv(
            {"Lantern": "linterna"},
            {
                "Lantern": {
                    "confidence": "high",
                    "pinyin": "deng long",
                    "freq": 12,
                    "first_serial": 3,
                    "last_serial": 40,
                }
            },
        )

        rows = list(csv.reader(io.StringIO(text.lstrip("\ufeff"))))
        self.assertEqual(
            rows[0][-5:],
            ["confidence", "pinyin", "freq", "first_serial", "last_serial"],
        )
        self.assertEqual(rows[1][-5:], ["high", "deng long", "12", "3", "40"])

        table = parse_glossary_csv(text)
        self.assertEqual(table.rows[0]["zh"], "Lantern")
        self.assertIn("freq", table.columns)

    def test_awkward_notes_survive_a_round_trip(self) -> None:
        notes = 'He said "go", then left.\nSecond line, still here.'
        text = export_glossary_csv(
            {"Lantern": "linterna"},
            {"Lantern": {"notes": notes}},
        )

        table = parse_glossary_csv(text)
        self.assertEqual(len(table.rows), 1)
        self.assertEqual(table.rows[0]["notes"], notes)

    def test_a_review_file_loads_by_its_own_header(self) -> None:
        table = parse_glossary_csv(
            "source,translation,type,freq,freebuff_verdict,freebuff_reason,"
            "claude_verdict,claude_reason\n"
            "Lantern,linterna,item,12,keep,main prop,drop,too generic\n"
        )

        self.assertEqual(table.warnings, [])
        self.assertEqual(table.rows[0]["zh"], "Lantern")
        self.assertEqual(table.rows[0]["en"], "linterna")
        self.assertEqual(table.rows[0]["freebuff_verdict"], "keep")
        self.assertEqual(table.rows[0]["freebuff_reason"], "main prop")
        # Another reviewer's columns stay in the file and are not imported.
        self.assertEqual(table.rows[0]["claude_verdict"], "drop")

    def test_the_old_call_and_reason_headers_still_load(self) -> None:
        table = parse_glossary_csv("zh,en,call,reason\nLantern,linterna,keep,main prop\n")

        self.assertEqual(table.rows[0]["freebuff_verdict"], "keep")
        self.assertEqual(table.rows[0]["freebuff_reason"], "main prop")

    def test_parse_tolerates_bom_crlf_reordered_and_extra_columns(self) -> None:
        text = "\ufeffstatus,extra,en,zh\r\napproved,ignored,linterna,Lantern\r\n"

        table = parse_glossary_csv(text)
        self.assertEqual(table.rows[0]["zh"], "Lantern")
        self.assertEqual(table.rows[0]["en"], "linterna")
        self.assertEqual(table.rows[0]["status"], "approved")
        self.assertIn("extra", table.columns)

    def test_duplicate_source_terms_keep_the_last_row(self) -> None:
        table = parse_glossary_csv("zh,en\nLantern,linterna\nLantern,farol\n")

        self.assertEqual(len(table.rows), 1)
        self.assertEqual(table.rows[0]["en"], "farol")
        self.assertTrue(any("duplicate" in warning for warning in table.warnings))

    def test_a_header_needs_zh_and_en(self) -> None:
        with self.assertRaises(ValueError):
            parse_glossary_csv("zh,type\nLantern,item\n")
        with self.assertRaises(ValueError):
            parse_glossary_csv("")

    def test_normalized_detail_fills_blanks(self) -> None:
        detail = normalized_detail({"type": "item", "aliases": "lamp"})
        self.assertEqual(detail["type"], "item")
        self.assertEqual(detail["aliases"], ["lamp"])
        self.assertEqual(detail["notes"], "")


class GlossaryCsvStoreTest(unittest.TestCase):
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
                ChapterGlossaryStale.__table__,
                ChapterTranslation.__table__,
            ],
        )

        @contextmanager
        def session():
            with Session(self.engine) as sess:
                yield sess

        ctx.__dict__["db"] = type("TestDB", (), {"session": staticmethod(session)})()
        ctx.__dict__["files"] = SimpleNamespace(
            exists=lambda _path: True,
            load_text=lambda _path: "Lantern Ledger lamp in the hall",
        )
        ctx.__dict__["config"] = SimpleNamespace(translator=SimpleNamespace(target_language="en"))
        self.service = NovelService()
        with Session(self.engine) as sess:
            sess.add(
                Novel(
                    id=NOVEL_ID,
                    domain="example.com",
                    url="https://example.com/novel",
                    title="CSV test",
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

    def tearDown(self) -> None:
        self.engine.dispose()
        for name, value in self._restore.items():
            if value is _MISSING:
                ctx.__dict__.pop(name, None)
            else:
                ctx.__dict__[name] = value

    def _details(self):
        return self.service.list_glossaries(NOVEL_ID, LANGUAGE, include_details=True)["es"]

    def test_round_trip_moves_no_version(self) -> None:
        self.service.update_glossary(
            NOVEL_ID,
            LANGUAGE,
            {"Lantern": "linterna", "Ledger": "registro"},
            details={
                "Lantern": {
                    "type": "item",
                    "aliases": ["lamp"],
                    "freq": 12,
                    "first_serial": 1,
                    "last_serial": 3,
                },
                "Ledger": {"type": "item"},
            },
            rejected_terms=["Ghost"],
        )
        before = self._details()
        text = self.service.export_glossary(NOVEL_ID, LANGUAGE)[0]

        result = self.service.import_glossary(NOVEL_ID, LANGUAGE, text, before["revision"])

        self.assertEqual(result["added"], 0)
        self.assertEqual(result["updated"], 0)
        self.assertEqual(result["unchanged"], 2)
        self.assertEqual(result["rejected"], 1)
        self.assertEqual(result["skipped_locked"], 0)
        after = self._details()
        self.assertEqual(result["revision"], before["revision"])
        self.assertEqual(after["terms"], before["terms"])
        self.assertEqual(after["versions"], before["versions"])
        self.assertEqual(after["rejected"], ["Ghost"])
        # A CSV cannot set the report columns, so import must not erase them.
        self.assertEqual(after["details"]["Lantern"]["freq"], 12)
        self.assertEqual(after["details"]["Lantern"]["last_serial"], 3)
        self.assertEqual(
            normalized_detail(after["details"]["Lantern"]),
            normalized_detail(before["details"]["Lantern"]),
        )
        self.assertEqual(self.service.export_glossary(NOVEL_ID, LANGUAGE)[0], text)

    def test_import_adds_updates_and_skips_a_locked_term(self) -> None:
        self.service.update_glossary(
            NOVEL_ID,
            LANGUAGE,
            {"Lantern": "linterna", "Ledger": "registro"},
        )
        entry = self._details()
        self.service.set_glossary_lock(NOVEL_ID, LANGUAGE, "Lantern", True, entry["revision"])
        before = self._details()

        text = (
            "zh,en,status\n"
            "Lantern,farol,approved\n"
            "Ledger,registro nuevo,approved\n"
            "Star,estrella,approved\n"
        )
        result = self.service.import_glossary(NOVEL_ID, LANGUAGE, text, before["revision"])

        self.assertEqual(result["added"], 1)
        self.assertEqual(result["updated"], 1)
        self.assertEqual(result["skipped_locked"], 1)
        self.assertTrue(any("locked" in warning for warning in result["warnings"]))

        after = self._details()
        self.assertEqual(after["terms"]["Lantern"], "linterna")
        self.assertEqual(after["versions"]["Lantern"], before["versions"]["Lantern"])
        self.assertEqual(after["locked"], ["Lantern"])
        self.assertEqual(after["terms"]["Ledger"], "registro nuevo")
        self.assertEqual(after["versions"]["Ledger"], before["versions"]["Ledger"] + 1)
        self.assertEqual(after["terms"]["Star"], "estrella")
        self.assertEqual(after["versions"]["Star"], 1)

        exported = parse_glossary_csv(self.service.export_glossary(NOVEL_ID, LANGUAGE)[0])
        rows = {row["zh"]: row for row in exported.rows}
        self.assertEqual(rows["Lantern"]["locked"], "true")
        self.assertEqual(rows["Star"]["locked"], "false")

    def test_a_stale_revision_stops_the_import_before_writing(self) -> None:
        self.service.update_glossary(NOVEL_ID, LANGUAGE, {"Lantern": "linterna"})
        before = self._details()

        with self.assertRaises(ServerError) as conflict:
            self.service.import_glossary(
                NOVEL_ID,
                LANGUAGE,
                "zh,en\nGhost,fantasma\n",
                before["revision"] + 1,
            )

        self.assertEqual(conflict.exception.status_code, 409)
        self.assertEqual(self._details()["terms"], before["terms"])
        self.assertEqual(self._details()["versions"], before["versions"])

    def test_rejected_rows_are_stored_and_do_not_remove_a_live_term(self) -> None:
        self.service.update_glossary(NOVEL_ID, LANGUAGE, {"Lantern": "linterna"})
        before = self._details()

        result = self.service.import_glossary(
            NOVEL_ID,
            LANGUAGE,
            "zh,en,status\nGhost,,rejected\nLantern,,rejected\n",
            before["revision"],
        )

        self.assertEqual(result["rejected"], 1)
        after = self._details()
        self.assertEqual(after["rejected"], ["Ghost"])
        self.assertEqual(after["terms"], before["terms"])
        self.assertEqual(after["versions"], before["versions"])
        self.assertTrue(any("does not remove a live term" in w for w in result["warnings"]))

    def test_an_unknown_status_is_stored_as_approved_with_a_warning(self) -> None:
        result = self.service.import_glossary(
            NOVEL_ID,
            LANGUAGE,
            "zh,en,status\nLantern,linterna,proposed\n",
            0,
        )

        self.assertEqual(result["added"], 1)
        self.assertEqual(self._details()["terms"]["Lantern"], "linterna")
        self.assertTrue(any("not known" in warning for warning in result["warnings"]))

    def test_import_sets_and_clears_the_review(self) -> None:
        self.service.update_glossary(NOVEL_ID, LANGUAGE, {"Lantern": "linterna"})
        before = self._details()

        result = self.service.import_glossary(
            NOVEL_ID,
            LANGUAGE,
            "zh,en,freebuff_verdict,freebuff_reason\nLantern,linterna,Keep,main prop\n",
            before["revision"],
        )

        self.assertEqual(result["review_updated"], 1)
        after = self._details()
        self.assertEqual(after["review"], {"Lantern": {"call": "keep", "reason": "main prop"}})
        self.assertEqual(result["unchanged"], 1)

        cleared = self.service.import_glossary(
            NOVEL_ID,
            LANGUAGE,
            "zh,en,freebuff_verdict,freebuff_reason\nLantern,linterna,,\n",
            after["revision"],
        )

        self.assertEqual(cleared["review_updated"], 1)
        self.assertEqual(self._details()["review"], {})

    def test_import_without_review_columns_keeps_the_review(self) -> None:
        self.service.update_glossary(NOVEL_ID, LANGUAGE, {"Lantern": "linterna"})
        before = self._details()
        self.service.set_glossary_review(
            NOVEL_ID,
            LANGUAGE,
            {"Lantern": {"call": "keep", "reason": "main prop"}},
            before["revision"],
        )
        after = self._details()

        result = self.service.import_glossary(
            NOVEL_ID,
            LANGUAGE,
            "zh,en\nLantern,linterna\n",
            after["revision"],
        )

        self.assertEqual(result["review_updated"], 0)
        self.assertEqual(
            self._details()["review"],
            {"Lantern": {"call": "keep", "reason": "main prop"}},
        )

    def test_an_unknown_verdict_is_skipped_with_a_warning(self) -> None:
        self.service.update_glossary(NOVEL_ID, LANGUAGE, {"Lantern": "linterna"})
        before = self._details()

        result = self.service.import_glossary(
            NOVEL_ID,
            LANGUAGE,
            "zh,en,freebuff_verdict,freebuff_reason\nLantern,linterna,maybe,unsure\n",
            before["revision"],
        )

        self.assertTrue(any("verdict 'maybe' is not known" in w for w in result["warnings"]))
        self.assertEqual(self._details()["review"], {})

    def test_another_reviewers_columns_do_not_change_the_review(self) -> None:
        self.service.update_glossary(NOVEL_ID, LANGUAGE, {"Lantern": "linterna"})
        before = self._details()
        self.service.set_glossary_review(
            NOVEL_ID,
            LANGUAGE,
            {"Lantern": {"call": "keep", "reason": "main prop"}},
            before["revision"],
        )
        after = self._details()

        result = self.service.import_glossary(
            NOVEL_ID,
            LANGUAGE,
            "zh,en,claude_verdict,claude_reason\nLantern,linterna,drop,too generic\n",
            after["revision"],
        )

        self.assertEqual(result["review_updated"], 0)
        self.assertEqual(
            self._details()["review"],
            {"Lantern": {"call": "keep", "reason": "main prop"}},
        )

    def test_review_save_sets_clears_and_rejects_an_unknown_term(self) -> None:
        self.service.update_glossary(NOVEL_ID, LANGUAGE, {"Lantern": "linterna"})
        before = self._details()

        saved = self.service.set_glossary_review(
            NOVEL_ID,
            LANGUAGE,
            {"Lantern": {"call": "Keep", "reason": "  main   prop "}},
            before["revision"],
        )

        self.assertEqual(saved["review"], {"Lantern": {"call": "keep", "reason": "main prop"}})
        with self.assertRaises(ServerError):
            self.service.set_glossary_review(
                NOVEL_ID,
                LANGUAGE,
                {"Ghost": {"call": "drop"}},
                saved["revision"],
            )

        cleared = self.service.set_glossary_review(
            NOVEL_ID,
            LANGUAGE,
            {"Lantern": {"call": "", "reason": ""}},
            saved["revision"],
        )
        self.assertEqual(cleared["review"], {})

    def test_an_alias_missing_from_the_corpus_is_reported(self) -> None:
        result = self.service.import_glossary(
            NOVEL_ID,
            LANGUAGE,
            "zh,en,aliases\nLantern,linterna,lamp|ghost\n",
            0,
        )
        self.assertEqual(result["added"], 1)
        self.assertTrue(
            any("ghost: alias is not in the stored chapter text" in w for w in result["warnings"])
        )
        self.assertFalse(any("lamp" in w and "alias" in w for w in result["warnings"]))


if __name__ == "__main__":
    unittest.main()
