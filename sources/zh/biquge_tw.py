# -*- coding: utf-8 -*-
import re
from urllib.parse import urlencode

from lncrawl.core import Novel, PageSoup, SoupTemplate

CHAPTER_URL = re.compile(r"/book/\d+/\d+\.html$")


class BiqugeTw(SoupTemplate):
    """biquge.tw. Pages are plain HTML behind a Cloudflare challenge."""

    base_url = ["https://www.biquge.tw/"]
    language = "zh"

    search_item_list_selector = "div.result-card"
    search_item_title_selector = "a.book-title"
    search_item_url_selector = "a.book-title"
    search_item_info_selector = "span.author"

    chapter_body_selector = "div#chaptercontent"

    # The novel details are only in `og:` meta tags, and a meta tag carries text in its
    # `content` attribute rather than in its body, so the template's defaults miss them.
    def parse_title(self, soup: PageSoup, novel: Novel) -> None:
        novel.title = self._meta(soup, "og:novel:book_name") or self._meta(soup, "og:title")

    def parse_authors(self, soup: PageSoup, novel: Novel) -> None:
        novel.author = self._meta(soup, "og:novel:author")

    def parse_tags(self, soup: PageSoup, novel: Novel) -> None:
        novel.tags = [
            tag.strip() for tag in self._meta(soup, "og:novel:category").split(",") if tag
        ]

    def parse_summary(self, soup: PageSoup, novel: Novel) -> None:
        novel.synopsis = self._meta(soup, "og:description")

    @staticmethod
    def _meta(soup: PageSoup, name: str) -> str:
        tag = soup.select_one(f'meta[property="{name}"]')
        return str(tag.get("content") or "").strip() if tag else ""

    def build_search_url(self, query: str) -> str:
        return f"{self.scraper.origin.rstrip('/')}/search/?{urlencode({'searchkey': query})}"

    def parse_toc(self, soup: PageSoup, novel: Novel) -> None:
        # The book page holds only the first chapters; the full list is the Catalog.
        catalog = self.scraper.get_soup(self.build_catalog_url(novel))
        for link in catalog.select('a[href*="/book/"]'):
            url = self.absolute_url(link["href"])
            if CHAPTER_URL.search(url):
                novel.add_chapter(title=link.text.strip(), url=url)

    def build_catalog_url(self, novel: Novel) -> str:
        # `/book/8499901.html` -> `/book/8499901/`
        return re.sub(r"\.html?$", "/", self.absolute_url(novel.url))
