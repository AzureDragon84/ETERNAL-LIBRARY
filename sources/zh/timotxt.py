# -*- coding: utf-8 -*-
import logging
import re

from lncrawl.core import Chapter, Novel, PageSoup, SoupTemplate

logger = logging.getLogger(__name__)

CHAPTER_NUMBER = re.compile(r"/(\d+)\.html$")

# The site writes its most common characters as Hangul syllables and draws the real
# glyph at that codepoint with a private font, `bqg` (i1.timotxt.com/fonts/f24092.ttf).
# The two strings below are that font's cmap, in font order: the codepoint the page
# holds, then the character the reader sees. A different font needs a different map;
# this one was checked against the font whose SHA-256 starts b7cce7f0.
_BQG_HIDDEN = (
    "괗굛굜궝귷그극깇깊꺅꺆꺗꺘꺛꺱꺲꺳꺴꺵꺶껗께껙껚껛껜껡껣껥껦껧껩"
    "꼆꼇꼊꼋꼌꼍꼎꼐꽗꽬꽭꽮꽱꾉꾊꾦꾨꾩꾫꾬꾭꾮꾿꿀꿁꿂꿗꿛꿢꿤꿦꿧"
    "꿨꿩꿫꿭꿮꿯꿰꿵꿷꿸꿹꿻뀐뀑뀔뀖뀗뀘뀙뀞뀟뀧뀪뀫뀬냪냫냬냭녈녉"
    "녊녌녍녠녡녢녤녦녧녨녪녿놀놂놅놆놇놊놋놌놖놘놙놚놛뇽뇾눁눂눃누"
    "눑눒눓눕늀늁늂늄늅늉늌늳늵덿뎀뎃돗땡땢땣땤떘떚"
)

_BQG_VISIBLE = (
    "二十丁七八人入九了刀力又三干土工才寸丈大上小口山巾千亡之已弓己也"
    "乞川么久勺丸凡及叉夫天元扎五支犬尤匹巨牙屯互切止少日中手午升仁片"
    "化仇仍斤爪反介父今凶乏氏欠丹勾六文方火心尺巴以允予幻玉末未打巧正"
    "功扔甘世古本可丙左石右布平的是在不有和我由只要他叫用四失生到代作"
    "地出就分乎令成句外各包主市年它百同能而下子"
)

if len(_BQG_HIDDEN) != len(_BQG_VISIBLE):
    raise ValueError("bqg map length mismatch")

BQG_MAP = dict(zip(_BQG_HIDDEN, _BQG_VISIBLE))


def decode_bqg(text: str) -> str:
    """Replace the font's stand-in syllables with the characters it draws."""
    return "".join(BQG_MAP.get(char, char) for char in text)


def unmapped_bqg(text: str) -> set:
    """Hangul in *text* that the map does not know, which means the font has changed."""
    return {char for char in text if "\uac00" <= char <= "\ud7a3" and char not in BQG_MAP}


class Timotxt(SoupTemplate):
    """timotxt.com. Traditional Chinese; pages are plain HTML behind Cloudflare."""

    base_url = ["https://www.timotxt.com/"]
    language = "zh-tw"

    novel_title_selector = "div.info h1.title"
    novel_author_selector = "div.info p.meta span.author"
    novel_synopsis_selector = "div.info div.intro"
    novel_tags_selector = 'div.info p.meta a[href*="/bookstack/"]'

    chapter_body_selector = "div.chapter-content div.content"

    def initialize(self) -> None:
        self.cleaner.bad_tag_text_pairs["p"] = [r"^\s*溫馨提示[:：]"]

    def parse_toc(self, soup: PageSoup, novel: Novel) -> None:
        # Two lists hold the same chapters, one newest first and one oldest first, so the
        # order on the page says nothing; the number in the address is the chapter order.
        catalog = self.scraper.get_soup(self.build_catalog_url(novel))
        chapters = {}
        for link in catalog.select("div.chaplist ul li a[href]"):
            url = self.absolute_url(link["href"])
            number = CHAPTER_NUMBER.search(url)
            if number and number.group(1) not in chapters:
                chapters[number.group(1)] = (decode_bqg(link.text.strip()), url)
        for number in sorted(chapters, key=int):
            title, url = chapters[number]
            novel.add_chapter(title=title, url=url)

    def build_catalog_url(self, novel: Novel) -> str:
        return self.absolute_url(novel.url.rstrip("/") + "/dir")

    def download_chapter(self, chapter: Chapter) -> None:
        soup = self.scraper.get_soup(self.build_chapter_url(chapter))
        body = soup.select_one(self.chapter_body_selector)
        # The ad slots sit inside the text and their labels read as paragraphs.
        for tag in body.select("div.gadBlock, div.adBlock, div[id^='geniee']"):
            tag.decompose()
        self.parse_chapter_body(body, chapter)

        chapter.body = decode_bqg(chapter.body or "")
        unknown = unmapped_bqg(chapter.body)
        if unknown:
            logger.warning(
                "Unknown bqg characters in %s: %s", chapter.url, "".join(sorted(unknown))
            )
