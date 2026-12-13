# -*- coding: utf-8 -*-
import logging
from typing import Iterable, Optional

from lncrawl.core import Chapter, Novel, PageSoup, Volume
from lncrawl.templates.novelfull import NovelFullTemplate

logger = logging.getLogger(__name__)


class AllNovelFullCrawler(NovelFullTemplate):
    base_url = [
        "https://novgo.net/",
    ]

    novel_title_selector = ".m-desc h1.tit"
    novel_author_selector = ".m-imgtxt a[href*='/author']"
    novel_synopsis_selector = ".m-desc .inner"

    def parse_tags(self, soup: PageSoup, novel: Novel) -> None:
        novel.tags = [
            a.text.strip() for a in soup.select(".m-imgtxt a[href*='/genre/']") if a.text.strip()
        ]

    def select_chapter_tags(
        self,
        tag: PageSoup,
        novel: Novel,
        volume: Optional[Volume] = None,
    ) -> Iterable[PageSoup]:
        """Page through the chapter list the novel page loads itself.

        The theme prints 50 chapters and a pager, and answers the rest from
        `ajax-chapter-list` keyed on the novel id it carries in `#list-chapter`.
        The template's own routes (`#rating[data-novel-id]`, `ajax/chapter-archive`)
        do not exist on this theme, so the list came back empty.
        """
        holder = tag.select_one("#list-chapter[data-novel-id]")
        if not holder:
            return super().select_chapter_tags(tag, novel, volume)

        novel_id = holder.get_attr("data-novel-id")
        list_url = holder.get_attr("data-list-url") or "/ajax-chapter-list"
        total_pages = int(holder.get_attr("data-total-page") or 1)

        anchors = list(holder.select("ul#idData li a[href]"))
        for page in range(2, total_pages + 1):
            url = f"{self.scraper.origin.rstrip('/')}{list_url}?novelId={novel_id}&page={page}"
            # Answers `{"code": 200, "html": "<li>…</li>", …}`; the html is plain, not escaped.
            payload = self.scraper.get_json(url)
            soup = self.scraper.make_soup(payload["html"])
            anchors.extend(soup.select("a[href]"))
        return anchors

    def parse_chapter_url(self, soup: PageSoup, chapter: Chapter) -> None:
        # The ajax pages hand back hrefs still wrapped in JSON quotes and escapes.
        href = soup.get_attr("href") or soup.get_attr("value") or ""
        href = href.replace("\\", "").strip('"').strip()
        chapter.url = self.absolute_url(href)
