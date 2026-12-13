"""Focused checks for source metadata parsing.

The fixtures copy the live page structures that the old selectors missed:
freewebnovel-family author/genre links, NovelPhoenix/WuxiaSpot summaries, and
the SonicMTL Madara author block.
"""

from importlib import import_module
from types import SimpleNamespace
import unittest

from scraper import PageSoup

from lncrawl.core.cleaner import TextCleaner
from lncrawl.utils.bqg import clean_synopsis
from sources.en.allnovelfull import AllNovelFullCrawler
from sources.en.bednovel import BednovelCrawler
from sources.en.mvlempyr import MVLEmpyrCrawler
from sources.en.novelbuddy import NovelbuddyCrawler
from sources.en.novelfullin import NovelFullInCrawler
from sources.en.novelphoenix import NovelPhoenixCrawler
from sources.en.sonicmtl import SonicMTLCrawler
from sources.en.wuxiaspot import WuxiaSpotCrawler

sixnineshu = import_module("sources.zh.69shuba").sixnineshu


def _novel():
    return SimpleNamespace(title="", author="", tags=[], synopsis="")


def _soup(html: str):
    return PageSoup.create(html, parser="html.parser")


def _crawler(cls):
    crawler = object.__new__(cls)
    crawler.cleaner = TextCleaner()
    return crawler


class SourceMetadataTest(unittest.TestCase):
    def test_freewebnovel_family_reads_links_and_body_summary(self) -> None:
        soup = _soup(
            "<div class='m-desc'><h1 class='tit'>Demo</h1>"
            "<div class='inner'><p>Real synopsis.</p></div></div>"
            "<div class='m-imgtxt'><div class='txt'>"
            "<div class='item'><span title='Author'></span>"
            "<div class='right'><a href='/author/Writer'>Writer</a></div></div>"
            "<div class='item'><span title='Genre'></span><div class='right'>"
            "<a href='/genre/Fantasy'>Fantasy</a>"
            "<a href='/genre/Action'>Action</a></div></div>"
            "</div></div>"
        )
        novel = _novel()
        crawler = _crawler(BednovelCrawler)
        crawler.parse_authors(soup, novel)
        crawler.parse_tags(soup, novel)
        crawler.parse_summary(soup, novel)

        self.assertEqual(novel.author, "Writer")
        self.assertEqual(novel.tags, ["Fantasy", "Action"])
        self.assertIn("Real synopsis.", novel.synopsis)

    def test_novgo_metadata_uses_the_common_theme(self) -> None:
        soup = _soup(
            "<div class='m-desc'><h1 class='tit'>Demo</h1>"
            "<div class='inner'><p>Real synopsis.</p></div></div>"
            "<div class='m-imgtxt'><div class='txt'>"
            "<div class='item'><a href='/author/Writer'>Writer</a></div>"
            "<div class='item'><a href='/genre/Fantasy'>Fantasy</a></div>"
            "</div></div>"
        )
        novel = _novel()
        crawler = _crawler(AllNovelFullCrawler)
        crawler.parse_authors(soup, novel)
        crawler.parse_tags(soup, novel)
        crawler.parse_summary(soup, novel)

        self.assertEqual(novel.author, "Writer")
        self.assertEqual(novel.tags, ["Fantasy"])
        self.assertIn("Real synopsis.", novel.synopsis)

    def test_novelfull_in_reads_author_and_description(self) -> None:
        soup = _soup(
            "<div class='meta-row'><span>Author:</span> Writer</div>"
            "<div class='novel-desc'><div id='descBox'><p>Real synopsis.</p></div></div>"
        )
        novel = _novel()
        crawler = _crawler(NovelFullInCrawler)
        crawler.parse_authors(soup, novel)
        crawler.parse_summary(soup, novel)

        self.assertEqual(novel.author, "Writer")
        self.assertIn("Real synopsis.", novel.synopsis)

    def test_mvlempyr_strips_hash_tags(self) -> None:
        soup = _soup(
            "<div class='mobileauthorname'>Writer</div>"
            "<a class='g-t-link'>Action</a>"
            "<a class='g-t-link'># Slow Burn</a>"
        )
        novel = _novel()
        crawler = _crawler(MVLEmpyrCrawler)
        crawler.parse_authors(soup, novel)
        crawler.parse_tags(soup, novel)

        self.assertEqual(novel.author, "Writer")
        self.assertEqual(novel.tags, ["Action", "Slow Burn"])

    def test_novelphoenix_reads_real_author_tags_and_summary(self) -> None:
        soup = _soup(
            "<h1>Demo</h1>"
            "<div class='author'><span>Author:</span> "
            "<span itemprop='author'>Writer</span></div>"
            "<div class='tags'><a class='tag'>Fantasy</a></div>"
            "<div class='summary'><h4>Summary</h4>"
            "<div class='content'><p>Real synopsis.</p></div></div>"
        )
        novel = _novel()
        crawler = _crawler(NovelPhoenixCrawler)
        crawler.parse_authors(soup, novel)
        crawler.parse_tags(soup, novel)
        crawler.parse_summary(soup, novel)

        self.assertEqual(novel.author, "Writer")
        self.assertEqual(novel.tags, ["Fantasy"])
        self.assertIn("Real synopsis.", novel.synopsis)
        self.assertNotIn("Summary", novel.synopsis)

    def test_wuxiaspot_removes_summary_labels_and_adds_tags(self) -> None:
        soup = _soup(
            "<div class='author'><span itemprop='author'>Writer</span></div>"
            "<div class='categories'><a>Fan-Fiction</a></div>"
            "<div class='summary'><div class='content'>"
            "<p>Tags: Slow Burn, Time Travel<br>Summary:<br>Real synopsis.</p>"
            "</div></div>"
        )
        novel = _novel()
        crawler = _crawler(WuxiaSpotCrawler)
        crawler.parse_tags(soup, novel)
        crawler.parse_summary(soup, novel)

        self.assertEqual(novel.tags, ["Fan-Fiction", "Slow Burn", "Time Travel"])
        self.assertIn("Real synopsis.", novel.synopsis)
        self.assertNotIn("Tags:", novel.synopsis)
        self.assertNotIn("Summary:", novel.synopsis)

    def test_sonicmtl_reads_author_and_strips_synopsis_label(self) -> None:
        soup = _soup(
            "<div class='author-content'>Writer</div>"
            "<div class='description-summary'>Synopsis: Real synopsis.</div>"
        )
        novel = _novel()
        crawler = _crawler(SonicMTLCrawler)
        crawler.parse_authors(soup, novel)
        crawler.parse_summary(soup, novel)

        self.assertEqual(novel.author, "Writer")
        self.assertEqual(novel.synopsis, "Real synopsis.")

    def test_69shuba_removes_keyword_tail(self) -> None:
        soup = _soup(
            "<div class='navtxt'><p>Real synopsis.</p>"
            "<p>小说关键词：Demo无弹窗,Demo最新章节阅读</p></div>"
        )
        novel = _novel()
        crawler = _crawler(sixnineshu)
        crawler.parse_summary(soup, novel)

        self.assertIn("Real synopsis.", novel.synopsis)
        self.assertNotIn("小说关键词", novel.synopsis)

    def test_novelbuddy_strips_document_wrappers(self) -> None:
        crawler = _crawler(NovelbuddyCrawler)
        crawler.title_data = {"summary": "<html><body><p>Real synopsis.</p></body></html>"}
        novel = _novel()
        crawler.parse_summary(_soup("<div></div>"), novel)

        self.assertIn("Real synopsis.", novel.synopsis)
        self.assertNotIn("<html>", novel.synopsis)

    def test_bqg_synopsis_removes_page_artifacts(self) -> None:
        text = clean_synopsis("内容简介：A real story.1w0-8982展开全部>>")
        self.assertEqual(text, "A real story.")


if __name__ == "__main__":
    unittest.main()
