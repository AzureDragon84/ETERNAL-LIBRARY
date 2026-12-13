import logging
import re

from lncrawl.core import Novel, PageSoup
from lncrawl.templates.novelmtl import NovelMTLTemplate

logger = logging.getLogger(__name__)


class Wuxiabox(NovelMTLTemplate):
    has_mtl = True
    has_manga = False
    base_url = ["https://www.wuxiabox.com/"]

    def initialize(self) -> None:
        super().initialize()
        self.cleaner.bad_tag_text_pairs["p"] = [
            r"please collect it:\s*\(ltnovel\.com\)",
        ]

    def parse_tags(self, soup: PageSoup, novel: Novel) -> None:
        super().parse_tags(soup, novel)
        # Wuxiabox prints compound labels such as "MagicFormations" and
        # "ArrogantCharacters". Split them before the normal tag normalizer runs.
        novel.tags = [
            re.sub(r"(?<=[a-z])(?=[A-Z])", " ", tag).replace("Jackof ", "Jack of ").strip()
            for tag in novel.tags
        ]
