# -*- coding: utf-8 -*-
import logging
import re
from urllib.parse import quote

from lncrawl.core import Chapter, LegacyCrawler, SearchResult
from lncrawl.exceptions import LNException
from lncrawl.utils.bqg import API_URL, clean_synopsis, format_chapter, token_url

logger = logging.getLogger(__name__)

BOOK_PATH = re.compile(r"/book/(\d+)")
CHAPTER_PATH = re.compile(r"/book/(\d+)/(\d+)\.html")


class Bqg941(LegacyCrawler):
    base_url = ["https://www.bqg941.xyz/"]
    request_rate_limit = 20

    def search_novel(self, query):
        data = self.get_json(f"{API_URL}/api/search?q={quote(query)}")
        results = data.get("data", []) if isinstance(data, dict) else []
        return [
            SearchResult(
                title=str(item.get("title") or ""),
                url=f"https://www.bqg941.xyz/#/book/{item['id']}/",
                info="Author: %s | Synopsis: %s"
                % (item.get("author") or "", item.get("intro") or ""),
            )
            for item in results
            if item.get("id") and item.get("title")
        ]

    def read_novel_info(self):
        logger.debug("Visiting %s", self.novel_url)
        match = BOOK_PATH.search(self.novel_url)
        if not match:
            raise LNException("No book id found")
        book_id = int(match.group(1))

        book = self.get_json(f"{API_URL}/api/book?id={book_id}")
        if not isinstance(book, dict) or not book.get("title"):
            raise LNException("No book data returned by bqg941")

        self.novel_title = str(book["title"]).strip()
        self.novel_author = str(book.get("author") or "").strip()
        category = str(book.get("sortname") or "").strip()
        self.novel_tags = [category] if category else []
        self.novel_synopsis = clean_synopsis(str(book.get("intro") or "").strip())
        logger.info("Novel title: %s", self.novel_title)

        data = self.get_json(token_url("booklist", {"id": book_id}))
        titles = data.get("list", []) if isinstance(data, dict) else []
        if not titles:
            raise LNException("No chapters returned by bqg941")

        for index, title in enumerate(titles, start=1):
            self.chapters.append(
                Chapter(
                    id=index,
                    title=str(title).strip(),
                    url=f"https://www.bqg941.xyz/#/book/{book_id}/{index}.html",
                )
            )

        logger.info("Found %d chapters", len(self.chapters))

    def download_chapter_body(self, chapter):
        match = CHAPTER_PATH.search(chapter["url"])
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
