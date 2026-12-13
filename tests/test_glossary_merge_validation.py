"""A merge keeps a clear target, in this batch or in the saved glossary."""

import unittest

from lncrawl.services.glossary import (
    Candidate,
    Validation,
    decision_prompt,
    validate,
    with_merged_aliases,
)


class MergeValidationTest(unittest.TestCase):
    def _validate(self, decisions, rows, **kwargs) -> Validation:
        return validate(decisions, rows, "青云宗 青云 星舰", "NOVEL1", **kwargs)

    def test_missing_alias_is_added_to_the_approved_target(self) -> None:
        rows = [Candidate("青云宗"), Candidate("青云")]
        decisions = {
            "青云宗": {
                "en": "Qingyun Sect",
                "type": "organization",
                "render": "translate",
                "status": "approved",
            },
            "青云": {"status": "merged", "merged_into_zh": "青云宗"},
        }

        result = self._validate(decisions, rows)

        self.assertEqual(result.terms, {"青云宗": "Qingyun Sect"})
        self.assertEqual(result.details["青云宗"]["aliases"], ["青云"])
        self.assertFalse(result.errors)

    def test_a_target_on_a_rejected_row_is_ignored(self) -> None:
        rows = [Candidate("青云宗"), Candidate("青云")]
        decisions = {
            "青云宗": {
                "en": "Qingyun Sect",
                "type": "organization",
                "render": "translate",
                "status": "approved",
            },
            "青云": {
                "status": "rejected",
                "merged_into_zh": "青云宗",
                "notes": "common word",
            },
        }

        result = self._validate(decisions, rows)

        self.assertEqual(result.terms, {"青云宗": "Qingyun Sect"})
        self.assertEqual(rows[1].merged_into_zh, "")
        self.assertFalse(any("merged_into set but status" in error for error in result.errors))

    def test_a_merge_into_a_saved_approved_term_adds_the_alias(self) -> None:
        decisions = {"青云": {"status": "merged", "merged_into_zh": "青云宗"}}

        result = self._validate(
            decisions,
            [Candidate("青云")],
            stored_terms={"青云宗": "Qingyun Sect"},
            stored_details={"青云宗": {"type": "organization", "aliases": ["青云山"]}},
        )

        self.assertFalse(result.errors)
        self.assertEqual(result.terms, {})
        self.assertEqual(result.merged_aliases, {"青云宗": ["青云"]})

    def test_a_saved_target_keeps_its_other_detail_fields(self) -> None:
        merged = with_merged_aliases(
            {},
            {"青云宗": ["青云"]},
            {"青云宗": {"type": "organization", "aliases": ["青云山"]}},
        )

        self.assertEqual(merged["青云宗"]["aliases"], ["青云山", "青云"])
        self.assertEqual(merged["青云宗"]["type"], "organization")

    def test_an_unknown_target_is_still_an_error(self) -> None:
        decisions = {"青云": {"status": "merged", "merged_into_zh": "不存在"}}

        result = self._validate(decisions, [Candidate("青云")])

        self.assertTrue(any("merged into unknown term" in error for error in result.errors))

    def test_harmless_normalizations_are_notes_not_errors(self) -> None:
        decisions = {"青云": {"en": "Qingyun", "type": "item", "gender": "f"}}

        result = self._validate(decisions, [Candidate("青云")])

        self.assertFalse(result.errors)
        self.assertTrue(any("gender cleared" in note for note in result.notes))

    def test_the_prompt_names_both_merge_targets(self) -> None:
        prompt = decision_prompt([Candidate("青云")], "en")

        self.assertIn("a TERM in this batch or a KNOWN approved term", prompt)
        self.assertIn("adds this term as that term's alias", prompt)


if __name__ == "__main__":
    unittest.main()
