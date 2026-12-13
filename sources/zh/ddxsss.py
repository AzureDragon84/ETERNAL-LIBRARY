# -*- coding: utf-8 -*-
import logging
import re
from urllib.parse import quote

from lncrawl.core import Chapter, LegacyCrawler, SearchResult
from lncrawl.exceptions import LNException
from lncrawl.utils.bqg import API_URL, clean_synopsis, format_chapter, token_url

logger = logging.getLogger(__name__)


class DdxSss(LegacyCrawler):
    base_url = [
        "https://www.ddtxt8.cc/",  # current
        # https://www.ddxss.cc/ is gone: connections are reset before the handshake.
    ]
    request_rate_limit = 20

    def search_novel(self, query):
        data = self.get_json(
            f"{self.scraper.origin}user/search.html?q={query}",
            # if this cookie "expires" it might return INT results again -> maybe remove search functionality
            cookies={"hm": "7c2cee175bfbf597f805ebc48957806e"},
        )
        if isinstance(data, int):
            logger.info("Failed to get any results, likely auth failure")
            return []

        results = []
        for book in data:
            results.append(
                SearchResult(
                    title=book["articlename"],
                    url=self.absolute_url(book["url_list"]),
                    info=f"Author: {book['author']} | Synopsis: {book['intro']}",
                )
            )
        return results

    def read_novel_info(self):
        logger.debug("Visiting %s", self.novel_url)
        if not re.search(r"/book/\d+", self.novel_url):
            raise LNException("No book id found")
        soup = self.get_soup(self.novel_url, encoding="utf-8")

        meta = soup.select_one(".book > .info")

        possible_title = meta.select_one("h1")
        assert possible_title, "No novel title"
        self.novel_title = possible_title.text.strip()
        logger.info("Novel title: %s", self.novel_title)

        possible_author = meta.find("span", string=re.compile(r"作者"))
        if possible_author:
            self.novel_author = possible_author.text.strip().replace("作者：", "")
        logger.info("Novel Author: %s", self.novel_author)

        possible_synopsis = meta.select_one(".intro")
        if possible_synopsis:
            self.novel_synopsis = clean_synopsis(possible_synopsis.text.strip())
        logger.info("Novel Synopsis: %s", self.novel_synopsis)

        # ddtxt8 chapter links now go through a domain-verification page. The
        # readable copy lives on bqg941, but the two sites use different book ids,
        # so match the book by title and author before loading its chapter list.
        bqg_book = self._find_bqg_book()
        if not bqg_book:
            raise LNException("No matching bqg941 book")
        self._load_bqg_chapters(bqg_book["id"])

    def _find_bqg_book(self):
        data = self.get_json(f"{API_URL}/api/search?q={quote(self.novel_title)}")
        results = data.get("data", []) if isinstance(data, dict) else []
        if not results:
            return None

        title = self.novel_title.strip()
        author = self.novel_author.strip()
        exact = [item for item in results if str(item.get("title") or "").strip() == title]
        for item in exact:
            if author and str(item.get("author") or "").strip() == author:
                return item
        if exact:
            return exact[0]
        return results[0]

    def _load_bqg_chapters(self, book_id):
        data = self.get_json(token_url("booklist", {"id": int(book_id)}))
        titles = data.get("list", []) if isinstance(data, dict) else []
        if not titles:
            raise LNException("No chapters returned by bqg941")

        # Replace the unreadable ddtxt8 links with the bqg941 chapter numbers.
        self.chapters = [
            Chapter(
                id=index,
                title=str(title).strip(),
                url=f"https://www.bqg941.xyz/#/book/{book_id}/{index}.html",
            )
            for index, title in enumerate(titles, start=1)
        ]
        logger.info("Loaded %d chapters from bqg941", len(self.chapters))

    def download_chapter_body(self, chapter):
        match = re.search(r"/book/(\d+)/(\d+)\.html", chapter["url"])
        if not match:
            raise LNException("No chapter id found")

        data = self.get_json(
            token_url(
                "chapter",
                {"id": int(match.group(1)), "chapterid": int(match.group(2))},
            )
        )
        text = data.get("txt") if isinstance(data, dict) else None
        if not text:
            raise LNException("Empty chapter returned by bqg941")
        return format_chapter(text)
