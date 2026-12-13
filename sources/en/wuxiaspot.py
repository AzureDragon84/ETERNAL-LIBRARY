import re

from lncrawl.core import Novel, PageSoup
from lncrawl.templates.novelmtl import NovelMTLTemplate


class WuxiaSpotCrawler(NovelMTLTemplate):
    has_mtl = False
    has_manga = False
    base_url = "https://www.wuxiaspot.com/"

    novel_author_selector = ".author [itemprop='author']"
    novel_tags_selector = ".categories a"
    novel_synopsis_selector = ".summary .content"

    def parse_tags(self, soup: PageSoup, novel: Novel) -> None:
        super().parse_tags(soup, novel)
        content = soup.select_one(".summary .content")
        first_line = content.get_text("\n", strip=True).splitlines()[0] if content else ""
        match = re.match(r"Tags:\s*(.+)", first_line)
        if match:
            novel.tags.extend(tag.strip() for tag in match.group(1).split(",") if tag.strip())

    def parse_summary(self, soup: PageSoup, novel: Novel) -> None:
        content = soup.select_one(".summary .content")
        if not content:
            return
        lines = content.get_text("\n", strip=True).splitlines()
        if lines and lines[0].startswith("Tags:"):
            lines = lines[1:]
        if lines and lines[0].startswith("Summary:"):
            lines[0] = lines[0][len("Summary:") :].strip()
        novel.synopsis = "\n".join(line for line in lines if line.strip()).strip()
