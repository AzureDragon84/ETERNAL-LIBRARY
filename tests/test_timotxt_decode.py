"""Checks for the timotxt `bqg` font decoder.

The site puts Hangul syllables in the page and draws the real Chinese glyphs at those
codepoints with a private font. The samples below are copied from live chapters.
"""

from types import SimpleNamespace
import unittest

from scraper import PageSoup

from lncrawl.core import Chapter
from lncrawl.core.cleaner import TextCleaner
from sources.zh.timotxt import BQG_MAP, Timotxt, decode_bqg, unmapped_bqg


class TimotxtDecodeTest(unittest.TestCase):
    def test_map_covers_the_whole_font(self) -> None:
        self.assertEqual(len(BQG_MAP), 149)

    def test_decodes_live_page_samples(self) -> None:
        cases = [
            ("全民飛行求눃", "全民飛行求生"),
            ("【腦떚寄存處】", "【腦子寄存處】"),
            ("武裝누牙齒", "武裝到牙齒"),
            ("兩個께時后", "兩個小時后"),
            ("開門놅人", "開門的人"),
            ("門後녡界未知", "門後世界未知"),
            ("一個꺗一個", "一個又一個"),
            ("尿尿分꽗", "尿尿分叉"),
        ]
        for raw, expected in cases:
            with self.subTest(raw=raw):
                self.assertEqual(decode_bqg(raw), expected)

    def test_keeps_text_it_does_not_know(self) -> None:
        # Not in the map, so it is left alone and reported as a font change.
        self.assertEqual(decode_bqg("求生 가"), "求生 가")
        self.assertEqual(unmapped_bqg("求生 가"), {"가"})
        self.assertEqual(unmapped_bqg(decode_bqg("求눃")), set())

    def test_chapter_body_arrives_decoded(self) -> None:
        html = (
            "<div class='chapter-content'><div class='content'>"
            "<div class='gadBlock narrow'>ad</div>"
            "<p>全民飛行求눃，開局一架灣流公務機！</p>"
            "<p>【腦떚寄存處】</p>"
            "</div></div>"
        )
        crawler = object.__new__(Timotxt)
        crawler.cleaner = TextCleaner()
        crawler.initialize()
        crawler.scraper = SimpleNamespace(
            parser="lxml",
            origin="https://www.timotxt.com",
            last_url="https://www.timotxt.com/0712602678/1.html",
            get_soup=lambda url: PageSoup.create(html, parser="html.parser"),
        )
        chapter = Chapter(id=1, url="https://www.timotxt.com/0712602678/1.html", title="第1章")

        crawler.download_chapter(chapter)

        self.assertIn("全民飛行求生", chapter.body)
        self.assertIn("腦子寄存處", chapter.body)
        self.assertEqual(unmapped_bqg(chapter.body), set())
        self.assertNotIn("gadBlock", chapter.body)


if __name__ == "__main__":
    unittest.main()
