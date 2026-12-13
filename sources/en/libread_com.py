# -*- coding: utf-8 -*-
import re

from lncrawl.core import Novel, PageSoup
from lncrawl.templates.freewebnovel import FreewebnovelTemplate


class LibreadComCrawler(FreewebnovelTemplate):
    base_url = [
        "https://libread.com/",
    ]

    def parse_summary(self, soup: PageSoup, novel: Novel) -> None:
        super().parse_summary(soup, novel)
        # The template also includes the page's trailing tag block.
        novel.synopsis = re.sub(r"<p>\s*Tags:\s*</p>[\s\S]*$", "", novel.synopsis or "").strip()
