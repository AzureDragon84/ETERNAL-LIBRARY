# -*- coding: utf-8 -*-
import logging
import re

from lncrawl.core import Chapter, LegacyCrawler, Volume

logger = logging.getLogger(__name__)


class Uukanshu(LegacyCrawler):
    base_url = [
        "https://uukanshu.cc/",
    ]

    def read_novel_info(self):
        soup = self.get_soup(self.novel_url)

        title = soup.select_one("h1.booktitle")
        assert title, "No novel title"
        self.novel_title = title.get_text(strip=True)
        logger.info("Novel title: %s", self.novel_title)

        author = soup.select_one("meta[property='og:novel:author']")
        if author and author.get("content"):
            self.novel_author = author["content"].strip()
        else:
            author_tag = soup.select_one(".booktag a")
            if author_tag:
                self.novel_author = author_tag.get_text(strip=True)
        logger.info("Novel author: %s", self.novel_author)

        cover = soup.select_one("meta[property='og:image']")
        if cover and cover.get("content"):
            self.novel_cover = self.absolute_url(cover["content"])

        synopsis = soup.select_one(".bookintro")
        if synopsis:
            for image in synopsis.select("img"):
                image.decompose()
            self.novel_synopsis = synopsis.get_text("\n", strip=True)

        for link in soup.select("dl.book.chapterlist dd a"):
            href = link.get("href")
            if not href:
                continue
            chapter_id = len(self.chapters) + 1
            volume_id = 1 + len(self.chapters) // 100
            if chapter_id % 100 == 1:
                self.volumes.append(Volume(id=volume_id))
            self.chapters.append(
                Chapter(
                    id=chapter_id,
                    volume=volume_id,
                    title=link.get_text(strip=True),
                    url=self.absolute_url(href),
                )
            )

        logger.info("Found %d chapters", len(self.chapters))

    def download_chapter_body(self, chapter):
        soup = self.get_soup(chapter["url"])
        body = soup.select_one(".readcotent")
        assert body, "No chapter body"

        for element in body.select("script, style, iframe, ins"):
            element.decompose()

        text = self.cleaner.extract_contents(body)
        # The site leaves an inline ad call as plain text in some chapters.
        return re.sub(r"loadAdv\([^)]*\);?", "", text).strip()
