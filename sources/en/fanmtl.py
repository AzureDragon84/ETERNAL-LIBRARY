# -*- coding: utf-8 -*-
from lncrawl.templates.novelmtl import NovelMTLTemplate


class FanMTLCrawler(NovelMTLTemplate):
    has_mtl = True
    base_url = [
        "https://www.fanmtl.com/",
    ]

    def initialize(self):
        super().initialize()
        self.cleaner.bad_css.update(
            {
                'div[align="center"]',
            }
        )
        self.cleaner.bad_tag_text_pairs["p"] = [
            r"[Dd]ragon Boat Festival.*500 VIP points",
            r"^[Gg]rab the top-up (?:immediately|now)",
        ]
