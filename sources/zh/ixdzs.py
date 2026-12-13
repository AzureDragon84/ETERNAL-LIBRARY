# -*- coding: utf-8 -*-
import logging
import re
from typing import List, Tuple

from lncrawl.core import Chapter, LegacyCrawler, Volume

logger = logging.getLogger(__name__)
search_url = "https://ixdzs.tw/bsearch?q=%s"


class IxdzsCrawler(LegacyCrawler):
    base_url = [
        "https://ixdzs.tw/",  # current
        "https://ixdzs8.com/",  # simplified Chinese
    ]

    def initialize(self) -> None:
        self.cleaner.bad_css.add("p.abg")  # advertisement

    def search_novel(self, query):
        query = query.lower().replace(" ", "+")
        soup = self.get_soup(search_url % query)
        results = []

        for data in soup.select("main > div.panel > ul.u-list > li.burl"):
            title = data.select_one("h3 a").get_text().strip()
            url = self.absolute_url(data.select_one("h3 a")["href"])
            results.append(
                {
                    "title": title,
                    "url": url,
                }
            )
        return results

    def read_novel_info(self):
        """Get novel title, author, and metadata"""
        logger.debug("Visiting %s", self.novel_url)
        soup = self.get_soup(self.novel_url)
        content = soup.select_one("div.novel")
        metadata = content.select_one("div.n-text")

        possible_title = metadata.select_one("h1")
        assert possible_title, "No novel title"
        self.novel_title = possible_title.get_text()
        logger.info(f"Novel title: {self.novel_title}")

        self.novel_author = metadata.select_one("a.bauthor").get_text()
        logger.info(f"Novel Author: {self.novel_author}")

        possible_synopsis = soup.select_one("p#intro")
        if possible_synopsis:
            self.novel_synopsis = possible_synopsis.get_text()

        logger.info("Getting chapters...")

        entries = self._fetch_chapter_list()
        if entries:
            for index, (title, url) in enumerate(entries):
                chap_id = index + 1
                if len(self.chapters) % 100 == 0:
                    vol_id = chap_id // 100 + 1
                    self.volumes.append(Volume(vol_id, f"Volume {vol_id}"))
                self.chapters.append(Chapter(id=chap_id, title=title, url=url))
            logger.info("Found %d chapters", len(self.chapters))
            return

        # Fallback: the catalog endpoint did not answer, so number the chapters up to
        # the last one the page advertises. Their real titles arrive later, when each
        # chapter is downloaded (`download_chapter_body`).
        last_chap_a = soup.select_one("ul.u-chapter > li:nth-child(1) > a")
        last_chap_url = self.absolute_url(last_chap_a["href"])
        last_chap_id = int(last_chap_url.split("/")[-1][1:].replace(".html", "").strip())
        logger.info(f"URL: {last_chap_url}, {last_chap_id}")

        for chap_id in range(1, last_chap_id + 1):
            if len(self.chapters) % 100 == 0:
                vol_id = chap_id // 100 + 1
                vol_title = f"Volume {vol_id}"
                self.volumes.append(Volume(vol_id, vol_title))
            self.chapters.append(
                Chapter(
                    id=chap_id,
                    title=f"Chapter {chap_id}",
                    url=f"{self.novel_url}/p{chap_id}.html",
                )
            )

    def _fetch_chapter_list(self) -> List[Tuple[str, str]]:
        """Titles and URLs for every chapter of the book.

        The novel page prints only the latest 101 chapters; the site's own script fills
        the rest in from `POST /novel/html`, keyed on the book id in the URL. Without
        this the crawler had nothing to name chapters with and numbered them itself.
        """
        book_id = self.novel_url.rstrip("/").split("/")[-1]
        if not book_id.isdigit():
            return []
        try:
            response = self.post_response(
                f"{self.scraper.origin.rstrip('/')}/novel/html",
                data={"bid": book_id},
            )
        except Exception:
            logger.warning("Failed to fetch the full chapter list", exc_info=True)
            return []

        entries: List[Tuple[str, str]] = []
        for a in self.make_soup(response).select("li a[href]"):
            title = a.text.strip()
            url = self.absolute_url(a["href"])
            if title and url:
                entries.append((title, url))
        return entries

    def download_chapter_body(self, chapter):

        logger.info(f"Downloading {chapter['url']}")
        soup = self.get_soup(chapter["url"])

        # The chapter page prints the novel title and the chapter title in one `h1`
        # ("<novel> 第1章 ..."); the old `article.page-content > h3` is gone, which is
        # why every chapter kept the numbered fallback title.
        possible_chapter_title = soup.select_one("h1") or soup.select_one(
            "article.page-content > h3"
        )
        if possible_chapter_title:
            title = possible_chapter_title.get_text(" ", strip=True)
            # Match the chapter marker rather than the novel title: the page and the
            # stored title disagree on punctuation ("，" vs ","), so a prefix test
            # left the novel name glued to every chapter title.
            match = re.search(r"(第\s*[0-9零一二三四五六七八九十百千两]+\s*[章节][\s\S]*)$", title)
            if match:
                title = match.group(1).strip()
            elif self.novel_title and title.startswith(self.novel_title):
                title = title[len(self.novel_title) :].strip()
            if title:
                chapter.title = title

        content = soup.select("article.page-content section p")
        content = [p for p in content if p.get_text(strip=True) not in {"(本章完)", "（本章完）"}]
        content = self.cleaner.clean_contents(content)
        content = "\n".join(str(p) for p in content)

        return content
