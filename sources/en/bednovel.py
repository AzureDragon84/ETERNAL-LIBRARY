# -*- coding: utf-8 -*-
from lncrawl.templates.freewebnovel import FreewebnovelTemplate


class BednovelCrawler(FreewebnovelTemplate):
    base_url = [
        "https://bednovel.com/",
    ]

    def initialize(self) -> None:
        super().initialize()
        self.cleaner.bad_tag_text_pairs["p"] = [
            r"^\s*Translator:.*Editor:",
        ]
