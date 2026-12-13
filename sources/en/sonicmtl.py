import logging
import re

from lncrawl.core import Novel, PageSoup
from lncrawl.templates.madara import MadaraTemplate

logger = logging.getLogger(__name__)


class SonicMTLCrawler(MadaraTemplate):
    has_mtl = True
    base_url = [
        "https://www.sonicmtl.com/",
        "https://sonicmtl.com",
    ]

    novel_author_selector = ".author-content"
    novel_synopsis_selector = ".description-summary"

    def initialize(self):
        super().initialize()
        self.cleaner.bad_css.update(
            {
                ".ad",
                ".c-ads",
                ".custom-code",
                ".body-top-ads",
                ".before-content-ad",
                ".autors-widget",
            }
        )

    def parse_summary(self, soup: PageSoup, novel: Novel) -> None:
        tag = soup.select_one(self.novel_synopsis_selector)
        if tag:
            novel.synopsis = re.sub(r"^Synopsis:\s*", "", tag.get_text(" ", strip=True))

    def select_chapter_body(self, soup: PageSoup) -> PageSoup:
        return soup.select_one(".reading-content .text-left")
