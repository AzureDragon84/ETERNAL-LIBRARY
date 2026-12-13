"""Tests for the glossary candidate extractors.

`jieba` keeps the handoff's POS/suffix/compound gates. `ngram` adds token
n-grams (single nouns and 2-4 token spans), and `hybrid` unions both. The
extractor is a per-job flag; the normal AI build still runs after mining.

Run from the project root:

    .venv/bin/python -m unittest discover -s tests -p "test_*.py" -v
"""

from importlib.util import find_spec
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from pydantic import ValidationError

from lncrawl.context import ctx
from lncrawl.dao import JobType
from lncrawl.server.models import BuildGlossaryRequest, GlossaryPreviewRequest
from lncrawl.services.glossary import (
    GLOSSARY_EXTRACTORS,
    Candidate,
    bracket_candidates,
    decision_prompt,
    mine,
    ngram_candidates,
    order_for_batches,
    prune_contained,
    strip_headings,
)
from lncrawl.services.jobs.service import JobService

NOVEL_ID = "NOVEL1"
USER = SimpleNamespace(id="USER1")
HAVE_JIEBA = find_spec("jieba") is not None
_MISSING = object()


class TokenNgramTest(unittest.TestCase):
    def test_single_nouns_are_candidates(self) -> None:
        gates = ngram_candidates("", [("舰长", "n"), ("拿出", "v"), ("星币", "n")])

        self.assertEqual(gates["舰长"], {"ngram"})
        self.assertEqual(gates["星币"], {"ngram"})
        self.assertNotIn("舰长拿出", gates)

    def test_modifier_and_noun_spans(self) -> None:
        gates = ngram_candidates("", [("第九", "m"), ("舰队", "n"), ("出发", "v")])

        self.assertIn("第九舰队", gates)
        self.assertNotIn("舰队出发", gates)

    def test_noun_head_is_required(self) -> None:
        gates = ngram_candidates("", [("星舰", "n"), ("飞行", "v")])

        self.assertIn("星舰", gates)
        self.assertNotIn("星舰飞行", gates)

    def test_name_needs_an_entity_head(self) -> None:
        gates = ngram_candidates(
            "",
            [("赵辰", "nr"), ("脸", "n"), ("星耀", "nr"), ("帝国", "n")],
        )

        self.assertIn("赵辰", gates)
        self.assertNotIn("赵辰脸", gates)
        self.assertIn("星耀帝国", gates)

    def test_function_words_and_adverbs_break_spans(self) -> None:
        gates = ngram_candidates(
            "",
            [("星舰", "n"), ("的", "uj"), ("技术", "n"), ("非常", "d"), ("星舰", "n")],
        )

        self.assertIn("星舰", gates)
        self.assertIn("技术", gates)
        self.assertNotIn("星舰的技术", gates)
        self.assertNotIn("非常星舰", gates)

    def test_q_tagged_tokens_do_not_start_spans(self) -> None:
        gates = ngram_candidates("", [("几艘", "q"), ("星舰", "n")])

        self.assertIn("星舰", gates)
        self.assertNotIn("几艘星舰", gates)

    def test_stopwords_are_skipped(self) -> None:
        self.assertEqual(ngram_candidates("", [("我们", "r")]), {})


@unittest.skipUnless(HAVE_JIEBA, "glossary extra is not installed")
class RealJiebaNgramTest(unittest.TestCase):
    def test_token_boundaries_catch_the_handoff_misses(self) -> None:
        gates = ngram_candidates("舰长拿出星币，星舰技术领先，第九舰队")

        self.assertIn("舰长", gates)
        self.assertIn("星币", gates)
        self.assertIn("星舰技术", gates)
        self.assertIn("第九舰队", gates)

    def test_entity_head_rule_on_real_tokens(self) -> None:
        gates = ngram_candidates("赵辰脸，星耀帝国")

        self.assertIn("赵辰", gates)
        self.assertNotIn("赵辰脸", gates)
        self.assertIn("星耀帝国", gates)


class MineExtractorTest(unittest.TestCase):
    TEXT = "技术标准技术标准"
    TOKENS = [("技术", "n"), ("标准", "n"), ("技术", "n"), ("标准", "n")]

    def _mine(self, extractor: str, **kwargs):
        with patch("lncrawl.services.glossary._tokenize", return_value=self.TOKENS):
            return mine([(1, self.TEXT)], extractor=extractor, **kwargs)

    def test_jieba_is_the_default_and_does_not_use_ngrams(self) -> None:
        rows = self._mine("jieba")

        self.assertNotIn("技术标准", {row.zh for row in rows})

    def test_ngram_adds_the_token_span(self) -> None:
        rows = {row.zh: row for row in self._mine("ngram")}

        self.assertEqual(rows["技术标准"].freq, 2)
        self.assertEqual(rows["技术标准"].gates, {"ngram"})
        self.assertIn("技术", rows)
        self.assertIn("标准", rows)

    def test_hybrid_unions_both_gates(self) -> None:
        tokens = [("舰队", "n"), ("出发", "v")]
        text = "舰队出发舰队出发"
        with patch("lncrawl.services.glossary._tokenize", return_value=tokens):
            rows = {row.zh: row for row in mine([(1, text)], extractor="hybrid")}

        self.assertEqual(rows["舰队"].gates, {"suffix", "ngram"})

    def test_ngram_only_terms_need_the_frequency_floor(self) -> None:
        with patch("lncrawl.services.glossary._tokenize", return_value=[("舰长", "n")]):
            self.assertEqual(mine([(1, "舰长")], extractor="ngram"), [])
            rows = mine([(1, "舰长")], extractor="ngram", ngram_min_freq=1)

        self.assertEqual([row.zh for row in rows], ["舰长"])

    def test_unknown_extractor_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            mine([], extractor="bogus")

    def test_english_uses_capitalisation_and_frequency_not_jieba(self) -> None:
        text = "The Star Fleet met Captain Vega. Star Fleet returned, Captain Vega."
        with patch("lncrawl.services.glossary._tokenize", side_effect=AssertionError):
            rows = {row.zh: row for row in mine([(1, text)], source="en")}

        self.assertEqual(rows["Star Fleet"].freq, 2)
        self.assertEqual(rows["Captain Vega"].freq, 2)
        self.assertNotIn("The Star", rows)
        self.assertEqual(rows["Star Fleet"].gates, {"english"})

    def test_english_terms_need_a_second_occurrence(self) -> None:
        rows = mine([(1, "Aurora appeared once.")], source="en")
        self.assertEqual(rows, [])

    def test_excluded_rejected_terms_do_not_remine(self) -> None:
        rows = self._mine("ngram", exclude={"技术标准"})
        self.assertNotIn("技术标准", {row.zh for row in rows})


class HeadingBracketContextTest(unittest.TestCase):
    def test_heading_markers_are_removed(self) -> None:
        self.assertEqual(strip_headings("第3章 初入青云宗").strip(), "初入青云宗")
        self.assertEqual(strip_headings("第 十二 节 归来").strip(), "归来")
        self.assertEqual(strip_headings("第100回 大结局").strip(), "大结局")

    def test_bracketed_system_text_is_not_a_candidate(self) -> None:
        gates = bracket_candidates(
            "【系统提示】他走进「青云宗」，又见【任务完成】、【储物袋】和【等级】"
        )

        self.assertNotIn("系统提示", gates)
        self.assertNotIn("任务完成", gates)
        self.assertNotIn("等级", gates)
        self.assertEqual(gates["青云宗"], {"bracket"})
        self.assertEqual(gates["储物袋"], {"bracket"})

    def test_only_cjk_terms_in_brackets_are_candidates(self) -> None:
        gates = bracket_candidates("他走进「青云宗」，看见《星舰》与（一个很长的名字超过八个字）")

        self.assertEqual(gates["青云宗"], {"bracket"})
        self.assertEqual(gates["星舰"], {"bracket"})
        self.assertNotIn("一个很长的名字超过八个字", gates)

    def test_bracket_term_is_kept_at_one_occurrence_despite_the_floor(self) -> None:
        # jieba also tags the name, so the floor must not hide the bracket signal.
        with patch(
            "lncrawl.services.glossary._tokenize",
            return_value=[("他", "r"), ("青云宗", "nr")],
        ):
            rows = {
                row.zh: row
                for row in mine([(1, "他走进「青云宗」")], min_freq=2, extractor="jieba")
            }

        self.assertEqual(rows["青云宗"].gates, {"bracket", "pos", "suffix"})
        self.assertEqual(rows["青云宗"].freq, 1)

    def test_bracket_weight_ranks_a_one_off_name_above_a_two_time_term(self) -> None:
        with patch(
            "lncrawl.services.glossary._tokenize",
            return_value=[("星舰", "n"), ("星舰", "n")],
        ):
            rows = mine([(1, "星舰 星舰 「青云宗」")], min_freq=1)

        self.assertEqual(rows[0].zh, "青云宗")

    def test_two_contexts_of_about_24_characters(self) -> None:
        first = "甲" * 40 + "青云宗" + "乙" * 40
        second = "丙" * 40 + "青云宗" + "丁" * 40
        with patch("lncrawl.services.glossary._tokenize", return_value=[("青云宗", "nr")]):
            rows = mine([(1, first), (2, second)])

        contexts = rows[0].contexts
        self.assertEqual(len(contexts), 2)
        self.assertEqual(len(contexts[0]), 24 + len("青云宗") + 24)
        self.assertNotEqual(contexts[0], contexts[1])

    def test_batches_start_with_the_earliest_term(self) -> None:
        rows = [
            Candidate("Later", freq=9, first_serial=2),
            Candidate("Early", freq=1, first_serial=1),
            Candidate("SameTime", freq=4, first_serial=2),
        ]

        self.assertEqual(
            [row.zh for row in order_for_batches(rows)],
            ["Early", "Later", "SameTime"],
        )


class ContainmentAndPromptTest(unittest.TestCase):
    def test_prefix_fragment_is_pruned_only_under_the_ratio(self) -> None:
        rows = [
            Candidate("星", freq=1),
            Candidate("星舰", freq=2),
            Candidate("星舰队", freq=20),
            Candidate("舰", freq=20),
            Candidate("舰长", freq=30),
        ]
        rejected = prune_contained(rows)

        self.assertIn("星舰", rejected)
        self.assertEqual(rows[1].dropped_reason, "contained")
        self.assertNotIn("舰长", rejected)

    def test_known_terms_are_injected_when_they_appear_in_context(self) -> None:
        prompt = decision_prompt(
            [Candidate("星舰", contexts=["星舰起飞"])],
            "en",
            known={"星舰": "Starship", "无关": "Unrelated"},
        )

        self.assertIn("KNOWN: 星舰 => Starship", prompt)
        self.assertNotIn("无关", prompt)
        self.assertIn("use these exact renderings", prompt)


class BuildRequestExtractorTest(unittest.TestCase):
    def test_default_is_jieba(self) -> None:
        request = BuildGlossaryRequest(novel_id=NOVEL_ID)

        self.assertEqual(request.extractor, "jieba")
        self.assertEqual(request.ngram_min_freq, 2)
        self.assertEqual(request.min_frequency, 1)
        self.assertIsNone(request.max_candidates)

    def test_all_three_extractors_are_accepted(self) -> None:
        for extractor in GLOSSARY_EXTRACTORS:
            request = BuildGlossaryRequest(novel_id=NOVEL_ID, extractor=extractor)
            self.assertEqual(request.extractor, extractor)

    def test_unknown_extractor_is_a_validation_error(self) -> None:
        with self.assertRaises(ValidationError):
            BuildGlossaryRequest(novel_id=NOVEL_ID, extractor="bogus")

    def test_ngram_thresholds_are_validated(self) -> None:
        request = BuildGlossaryRequest(
            novel_id=NOVEL_ID, extractor="ngram", ngram_min_freq=3, max_candidates=1200
        )

        self.assertEqual(request.ngram_min_freq, 3)
        self.assertEqual(request.max_candidates, 1200)
        for bad in ({"ngram_min_freq": 0}, {"ngram_min_freq": 21}, {"max_candidates": 0}):
            with self.assertRaises(ValidationError):
                BuildGlossaryRequest(novel_id=NOVEL_ID, **bad)

    def test_preview_request_has_no_model_or_write_options(self) -> None:
        request = GlossaryPreviewRequest(
            extractor="hybrid",
            chapter_limit=20,
            ngram_min_freq=3,
            max_candidates=500,
            min_frequency=4,
        )

        self.assertEqual(request.extractor, "hybrid")
        self.assertEqual(request.chapter_limit, 20)
        self.assertEqual(request.ngram_min_freq, 3)
        self.assertEqual(request.max_candidates, 500)
        self.assertEqual(request.min_frequency, 4)
        self.assertNotIn("model", GlossaryPreviewRequest.model_fields)
        self.assertNotIn("details_only", GlossaryPreviewRequest.model_fields)


class GlossaryJobExtractorTest(unittest.TestCase):
    def setUp(self) -> None:
        self._restore = ctx.__dict__.get("novels", _MISSING)
        ctx.__dict__["novels"] = SimpleNamespace(
            get=lambda novel_id: SimpleNamespace(id=novel_id, title="Test Novel")
        )
        self.service = JobService()
        self.service.get_active_glossary = lambda *args, **kwargs: None  # type: ignore
        self.created = {}

        def create(**kwargs):
            self.created = kwargs
            return kwargs

        self.service._create = create  # type: ignore

    def tearDown(self) -> None:
        if self._restore is _MISSING:
            ctx.__dict__.pop("novels", None)
        else:
            ctx.__dict__["novels"] = self._restore

    def test_extractor_and_details_flag_are_recorded_on_the_job(self) -> None:
        self.service.build_glossary(USER, NOVEL_ID, "en", extractor="hybrid")

        self.assertEqual(self.created["type"], JobType.GLOSSARY)
        self.assertEqual(self.created["data"]["extractor"], "hybrid")
        self.assertEqual(self.created["data"]["ngram_min_freq"], 2)
        self.assertEqual(self.created["data"]["max_candidates"], 1000)
        self.assertEqual(self.created["data"]["min_frequency"], 1)
        self.assertFalse(self.created["data"]["details_only"])

    def test_job_defaults_to_jieba(self) -> None:
        self.service.build_glossary(USER, NOVEL_ID, "en")

        self.assertEqual(self.created["data"]["extractor"], "jieba")
        self.assertEqual(self.created["data"]["max_candidates"], 300)

    def test_ngram_thresholds_and_explicit_cap_are_recorded(self) -> None:
        self.service.build_glossary(
            USER,
            NOVEL_ID,
            "en",
            extractor="ngram",
            ngram_min_freq=3,
            max_candidates=1200,
        )

        self.assertEqual(self.created["data"]["ngram_min_freq"], 3)
        self.assertEqual(self.created["data"]["max_candidates"], 1200)

    def test_min_frequency_is_recorded_and_clamped(self) -> None:
        self.service.build_glossary(USER, NOVEL_ID, "en", min_frequency=7)
        self.assertEqual(self.created["data"]["min_frequency"], 7)

        self.service.build_glossary(USER, NOVEL_ID, "en", min_frequency=0)
        self.assertEqual(self.created["data"]["min_frequency"], 1)


if __name__ == "__main__":
    unittest.main()
