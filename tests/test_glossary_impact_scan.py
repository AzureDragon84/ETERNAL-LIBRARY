"""The stale-chapter scan keeps its list short enough to act on.

A chapter is listed for a term only when the chapter holds it, the translation
never recorded it, and it names something. A term whose rendering the
translation already uses needs no work, so it is dropped.
"""

import unittest

from lncrawl.services.novels import missing_renderings, new_terms_in_text


class NewTermsInTextTest(unittest.TestCase):
    def test_finds_a_term_the_text_holds_and_the_translation_never_recorded(self) -> None:
        versions = {"星舰": 1, "星耀": 1, "城墙": 1}
        used = {"星舰": 1}

        self.assertEqual(new_terms_in_text("星舰飞过星耀。", versions, used), ["星耀"])

    def test_ignores_recorded_terms_and_terms_that_are_not_in_the_text(self) -> None:
        versions = {"星舰": 2, "星耀": 1, "城墙": 1}
        used = {"星舰": 2}

        self.assertEqual(new_terms_in_text("星舰停在城墙边。", versions, used), ["城墙"])

    def test_a_chapter_with_every_term_recorded_reports_nothing(self) -> None:
        versions = {"星舰": 1}
        used = {"星舰": 1}

        self.assertEqual(new_terms_in_text("星舰", versions, used), [])

    def test_a_general_word_that_arrived_later_is_not_listed(self) -> None:
        versions = {"星舰": 1, "力量": 1}
        types = {"星舰": "item", "力量": "concept"}

        self.assertEqual(new_terms_in_text("星舰有力量。", versions, {}, types), ["星舰"])

    def test_a_term_without_a_recorded_type_is_still_listed(self) -> None:
        versions = {"星舰": 1}

        self.assertEqual(new_terms_in_text("星舰", versions, {}, {}), ["星舰"])

    def test_the_result_follows_the_term_order(self) -> None:
        versions = {"乙": 1, "甲": 1}
        used = {}

        self.assertEqual(new_terms_in_text("甲乙", versions, used), ["乙", "甲"])


class MissingRenderingsTest(unittest.TestCase):
    def test_a_term_the_translation_already_uses_is_dropped(self) -> None:
        self.assertEqual(
            missing_renderings(["星舰"], {"星舰": "starship"}, "The Starship sets out."),
            [],
        )

    def test_a_term_the_translation_misses_is_kept(self) -> None:
        self.assertEqual(
            missing_renderings(["星舰"], {"星舰": "starship"}, "The vessel sets out."),
            ["星舰"],
        )

    def test_a_term_without_a_rendering_is_kept(self) -> None:
        self.assertEqual(missing_renderings(["星舰"], {}, "The vessel sets out."), ["星舰"])


if __name__ == "__main__":
    unittest.main()
