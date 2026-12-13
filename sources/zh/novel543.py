# -*- coding: utf-8 -*-
import logging
import re

from lncrawl.core import Chapter, LegacyCrawler

# import urllib.parse

logger = logging.getLogger(__name__)


class Novel543(LegacyCrawler):
    base_url = ["https://www.novel543.com/"]
    has_manga = False
    has_mtl = False

    def initialize(self) -> None:
        self.cleaner.bad_tag_text_pairs["p"] = [
            r"現推出VIP會員免廣告功能",
            r"VIP免廣告閱讀在\s*ttread\.net",
        ]

    # For some reason, only the search page has a anti-bot protection
    # It times out, disabling it for now

    # def search_novel(self, query):
    #     encoded_query = urllib.parse.quote(query)
    #     search_url = f"{self.scraper.origin}search/{encoded_query}"
    #     print(f"Searching for: {query} at {search_url}")
    #     soup = self.get_soup(search_url)
    #     with open("test", "w", encoding="utf-8") as f:
    #         f.write(str(soup))

    #     results = []
    #     if not soup:
    #         logger.error("Failed to get soup from search page: %s", search_url)
    #         return results

    #     list_items = soup.select("ul.list")
    #     if not list_items:
    #         logger.info("No search results found for query: %s", query)
    #         return results

    #     for item in list_items:
    #         title_tag = item.select_one("h3 a[href]")
    #         if title_tag and title_tag.has_attr("href"):
    #             title = title_tag.text.strip()
    #             url = self.absolute_url(title_tag["href"])
    #             desc_tag = item.select_one("p.desc")
    #             if desc_tag:
    #                 desc = desc_tag.text.strip()
    #             else:
    #                 desc = ""

    #             results.append({
    #                 "title": title,
    #                 "url": url,
    #                 "info": desc,
    #             })
    #     logger.info("Found %d novels for query: %s", len(results), query)
    #     return results

    def read_novel_info(self):
        soup = self.get_soup(self.novel_url)
        if not soup:
            logger.error("Failed to get soup from novel page: %s", self.novel_url)
            return

        # Novel Title
        title_tag = soup.select_one("#detail .media-content h1.title")
        if title_tag:
            self.novel_title = title_tag.text.strip()
        else:
            logger.warning("Novel title not found on %s", self.novel_url)

        # Novel Author
        author_tag = soup.select_one("#detail .media-content p.meta span.author")
        if author_tag:
            self.novel_author = author_tag.text.strip()
        else:
            # Fallback for author if specific span not found
            author_meta_tag = soup.select_one(
                "#detail .media-content p.meta span:contains('作者：')"
            )
            if author_meta_tag:
                self.novel_author = author_meta_tag.text.replace("作者：", "").strip()
            else:
                logger.warning("Novel author not found on %s", self.novel_url)

        # Novel Synopsis
        synopsis_tag = soup.select_one("#detail .mod .intro")
        if synopsis_tag:
            self.novel_synopsis = self.cleaner.extract_contents(synopsis_tag)
        else:
            logger.warning("Novel synopsis not found on %s", self.novel_url)

        # Chapters
        chapter_list_url = self.absolute_url(self.novel_url.rstrip("/") + "/dir")
        chapter_soup = self.get_soup(chapter_list_url)

        chapter_links = chapter_soup.select("div.chaplist ul.all li a[href]")
        if not chapter_links:
            logger.warning(
                "No chapter links found on %s",
                chapter_list_url if chapter_soup != soup else self.novel_url,
            )
            return

        for idx, a_tag in enumerate(chapter_links):
            chap_title = a_tag.text.strip()
            chap_url = self.absolute_url(a_tag["href"])
            if chap_title and chap_url:
                self.chapters.append(Chapter(id=idx + 1, volume=1, url=chap_url, title=chap_title))

        logger.info("Found %d chapters for %s", len(self.chapters), self.novel_title)

    def download_chapter_body(self, chapter):
        """
        Downloads the body of a single chapter.
        """
        soup = self.get_soup(chapter["url"])
        if not soup:
            logger.error("Failed to get soup for chapter: %s", chapter["url"])
            return None

        content_div = soup.select_one("div.chapter-content div.content")
        if not content_div:
            logger.error("No content div found for chapter: %s", chapter["url"])
            return None

        # There's probably a better way to do this with the cleaner, but I forgot how

        # Remove known ad blocks and other unwanted elements
        for ad_block in content_div.select(
            'div.gadBlock, div.adBlock, script, div[style*="text-align: center"] > div[id*="tam-ad"]'
        ):
            ad_block.decompose()

        # Remove "溫馨提示" div
        tip_div = content_div.find("div", style=None, recursive=False)
        if tip_div and "溫馨提示" in tip_div.text:
            tip_div.decompose()

        extracted_content = self.cleaner.extract_contents(content_div)

        # a chapter may be multiple pages, we want to get the next ones too
        # We check if the next chapter link has an additional _number at the end
        # if it does we recursively download the next page

        next_ = soup.find("a", string="下一章")
        if next_ and next_.has_attr("href"):
            next_url = self.absolute_url(next_["href"])
            # Only follow another page of the same chapter (`8096_1` -> `8096_2`).
            # A normal next-chapter link (`8097_1`) also ends in `_1.html`; treating
            # it as a continuation walks the entire book recursively.
            current = re.search(r"/([^/]+)_(\d+)\.html?$", chapter["url"])
            following = re.search(r"/([^/]+)_(\d+)\.html?$", next_url)
            if (
                current
                and following
                and current.group(1) == following.group(1)
                and int(following.group(2)) == int(current.group(2)) + 1
            ):
                next_page = self.download_chapter_body({"url": next_url, "title": chapter["title"]})
                if next_page:
                    extracted_content += next_page

        return extracted_content
