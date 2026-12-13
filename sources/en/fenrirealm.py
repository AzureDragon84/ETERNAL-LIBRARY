# -*- coding: utf-8 -*-
import json
import logging
import re

from lncrawl.core import Chapter, LegacyCrawler, PageSoup, Volume
from lncrawl.exceptions import LNException

logger = logging.getLogger(__name__)


class FenriRealm(LegacyCrawler):
    base_url = [
        "https://fenrirealm.com/",
    ]

    def search_novel(self, query):
        search_url = (
            f"{self.scraper.origin.rstrip('/')}/api/novels/filter?page=1&per_page=10&search={query}"
        )
        response = self.get_response(search_url).text
        data = json.loads(response)

        results = []
        if data and "data" in data:
            for novel in data["data"]:
                results.append(
                    {
                        "title": novel["title"],
                        "url": f"{self.scraper.origin.rstrip('/')}/series/{novel['slug']}",
                        "info": f"Author: {novel['user']['name']}, Status: {novel['status']}",
                    }
                )

        return results

    def read_novel_info(self):
        soup = self.get_soup(self.novel_url)

        # fenrirealm.com migrated to SvelteKit; novel data is now embedded as a
        # JS object literal inside a <script> tag rather than `const data = ...`
        script_text = ""
        for script in soup.find_all("script"):
            if script.string and "seriesData" in script.string:
                script_text = script.string
                break

        if not script_text:
            raise Exception("Could not find seriesData in page scripts")

        title_match = re.search(r'seriesData:\{.*?title:"([^"]+)"', script_text)
        if title_match:
            self.novel_title = title_match.group(1)

        author_match = re.search(r'user:\{username:"[^"]+",name:"([^"]+)"\}', script_text)
        if author_match:
            self.novel_author = author_match.group(1)

        synopsis_match = re.search(r'description:"((?:[^"\\]|\\.)*)"', script_text)
        if synopsis_match:
            # The description is a JS string literal: decode its escapes without
            # reinterpreting real characters as latin-1.
            self.novel_synopsis = (
                synopsis_match.group(1)
                .encode("latin-1", "backslashreplace")
                .decode("unicode_escape")
            )

        tags_match = re.search(r"tags:\[([^\]]+)\]", script_text)
        if tags_match:
            self.novel_tags = re.findall(r'name:"([^"]+)"', tags_match.group(1))

        # Extract slug from URL; guard against URLs that include a chapter number
        url_parts = self.novel_url.rstrip("/").split("/")
        novel_slug = url_parts[-1]
        if novel_slug.isdigit():
            novel_slug = url_parts[-2]

        chapter_list_url = f"{self.scraper.origin.rstrip('/')}/api/novels/chapter-list/{novel_slug}"
        response = self.get_response(chapter_list_url).text
        chapters_data = json.loads(response)

        chapters_data.sort(key=lambda x: x["number"])

        for chapter in chapters_data:
            chap_id = len(self.chapters) + 1
            vol_id = 1 + len(self.chapters) // 100

            if chap_id % 100 == 1:
                self.volumes.append(Volume(id=vol_id))

            slug = chapter.get("slug", "")
            name = chapter.get("name", "")
            title = chapter.get("title", "")

            chapter_title = name
            if title and title.strip():
                chapter_title += f" - {title}"

            chapter_url = f"{self.scraper.origin.rstrip('/')}/series/{novel_slug}/{slug}"

            self.chapters.append(
                Chapter(
                    id=chap_id,
                    volume=vol_id,
                    title=chapter_title,
                    url=chapter_url,
                )
            )

    def download_chapter_body(self, chapter):
        # The rendered #reader-area contains the theme, TTS and comment widgets.
        # The chapter API returns the prose alone.
        parts = self.novel_url.rstrip("/").split("/")
        slug = parts[-2] if parts[-1].isdigit() and len(parts) > 1 else parts[-1]
        number = chapter.url.rstrip("/").split("/")[-1]
        url = f"{self.scraper.origin.rstrip('/')}/api/new/v2/series/{slug}/{number}"
        try:
            data = self.get_response(url).json()
        except ValueError as error:
            raise LNException("Chapter API did not return JSON") from error

        content = data.get("content") if isinstance(data, dict) else None
        if not content:
            raise LNException("Chapter API did not return chapter content")

        soup = PageSoup.create(content, parser="html.parser")
        for tag in soup.select("style, [aria-hidden='true']"):
            tag.decompose()
        return self.cleaner.extract_contents(soup)
