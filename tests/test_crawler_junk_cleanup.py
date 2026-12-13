"""Sample checks for source-specific crawler junk removal.

Each confirmed source gets a small HTML sample. The checks prove that the
source's exact boilerplate is removed and that ordinary prose survives.
"""

from importlib import import_module
from types import SimpleNamespace
import unittest

from scraper import PageSoup

from lncrawl.core import Chapter
from lncrawl.core.cleaner import TextCleaner
from sources.en.bednovel import BednovelCrawler
from sources.en.fanmtl import FanMTLCrawler
from sources.en.fenrirealm import FenriRealm
from sources.en.novelbuddy import NovelbuddyCrawler
from sources.en.novelfull import NovelFullCrawler
from sources.en.novelrare import NovelrareCrawler
from sources.en.wuxiabox import Wuxiabox
from sources.zh.ixdzs import IxdzsCrawler
from sources.zh.novel543 import Novel543

sixnineshu = import_module("sources.zh.69shuba").sixnineshu


class CrawlerJunkCleanupTest(unittest.TestCase):
    def _crawler(self, cls):
        crawler = object.__new__(cls)
        crawler.cleaner = TextCleaner()
        crawler.scraper = SimpleNamespace(parser="lxml", origin="https://example.test")
        crawler.initialize()
        return crawler

    def _clean(self, crawler, html: str) -> str:
        soup = PageSoup.create(html, parser="html.parser")
        return str(crawler.cleaner.extract_contents(soup.select_one("div")))

    def test_boilerplate_paragraphs(self) -> None:
        cases = [
            (
                "bednovel",
                BednovelCrawler,
                "<div>"
                "<p>Translator: EndlessFantasy Translation Editor: EndlessFantasy Translation</p>"
                "<p>The rain fell.</p>"
                "</div>",
                ["Translator:", "EndlessFantasy"],
                "The rain fell.",
            ),
            (
                "novelfull",
                NovelFullCrawler,
                "<div><p>Translator:  AMY</p><p>The rain fell.</p><p>😉</p></div>",
                ["Translator:", "😉"],
                "The rain fell.",
            ),
            (
                "wuxiabox",
                Wuxiabox,
                "<div>"
                "<p>Read this, please collect it: (ltnovel.com) Read this.</p>"
                "<p>The rain fell.</p>"
                "</div>",
                ["ltnovel.com", "please collect"],
                "The rain fell.",
            ),
            (
                "novelrare",
                NovelrareCrawler,
                "<div><p>Source: Webnovel.com, updated on  ƝοѵǤ0.ᴄο</p><p>The rain fell.</p></div>",
                ["Source: Webnovel.com", "ƝοѵǤ0"],
                "The rain fell.",
            ),
            (
                "novel543",
                Novel543,
                "<div>"
                "<p>應廣大讀者的要求, 現推出VIP會員免廣告功能</p>"
                "<p>VIP免廣告閱讀在  ttread.net  (稷下書院VIP站)生效</p>"
                "<p>故事。</p>"
                "</div>",
                ["VIP", "ttread.net"],
                "故事。",
            ),
            (
                "69shuba",
                sixnineshu,
                "<div>"
                "<p>(本章完)</p>"
                "<p>【PS：新人新书求点收藏支持！】</p>"
                "<p>新人新书求收藏支持！</p>"
                "<p>故事。</p>"
                "</div>",
                ["(本章完)", "求点收藏", "求收藏支持"],
                "故事。",
            ),
            (
                "novelbuddy",
                NovelbuddyCrawler,
                "<div><p>Translate to</p><p>Previous</p><p>Next</p><p>The rain fell.</p></div>",
                ["Translate to", "Previous", "Next"],
                "The rain fell.",
            ),
            (
                "fanmtl",
                FanMTLCrawler,
                "<div>"
                "<p>Special offer for reading books during the Dragon Boat Festival! "
                "Top up 100 and get 500 VIP points!</p>"
                "<p>Grab the top-up immediately (promotion period: June 22nd to June 24th).</p>"
                "<p>The rain fell.</p>"
                "</div>",
                ["Dragon Boat Festival", "Grab the top-up"],
                "The rain fell.",
            ),
        ]

        for name, cls, html, junk, prose in cases:
            with self.subTest(source=name):
                result = self._clean(self._crawler(cls), html)
                for text in junk:
                    self.assertNotIn(text, result)
                self.assertIn(prose, result)

    def test_fenrirealm_uses_the_chapter_api(self) -> None:
        requested = []
        content = (
            "<style>.hidden{display:none}</style>"
            '<div aria-hidden="true">decoy text</div>'
            "<p>Deep beneath the estate.</p>"
            "<p>The story continued.</p>"
        )

        class Response:
            def json(self):
                return {"content": content}

        crawler = object.__new__(FenriRealm)
        crawler.cleaner = TextCleaner()
        crawler.novel_url = "https://fenrirealm.com/series/demo/1"
        crawler.scraper = SimpleNamespace(origin="https://fenrirealm.com", parser="lxml")
        crawler.get_response = lambda url: requested.append(url) or Response()
        chapter = SimpleNamespace(url="https://fenrirealm.com/series/demo/1")

        result = crawler.download_chapter_body(chapter)

        self.assertEqual(
            requested,
            ["https://fenrirealm.com/api/new/v2/series/demo/1"],
        )
        self.assertIn("Deep beneath the estate.", result)
        self.assertIn("The story continued.", result)
        self.assertNotIn("decoy text", result)

    def test_ixdzs_filters_exact_chapter_end_markers(self) -> None:
        soup = PageSoup.create(
            "<article class='page-content'>"
            "<h1>Demo 第1章 测试</h1>"
            "<section>"
            "<p>(本章完)</p>"
            "<p>故事继续。</p>"
            "<p>（本章完）</p>"
            "</section>"
            "</article>",
            parser="html.parser",
        )

        crawler = object.__new__(IxdzsCrawler)
        crawler.cleaner = TextCleaner()
        crawler.novel_title = "Demo"
        crawler.get_soup = lambda url: soup

        result = crawler.download_chapter_body(
            Chapter(id=1, url="https://ixdzs.tw/read/demo/1", title="1")
        )

        self.assertIn("故事继续。", result)
        self.assertNotIn("本章完", result)


if __name__ == "__main__":
    unittest.main()
