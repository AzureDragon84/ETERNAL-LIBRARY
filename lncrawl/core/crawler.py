from __future__ import annotations

from abc import ABC, abstractmethod
from html import unescape
import math
import re
from typing import TYPE_CHECKING, Any, Dict, Iterable, List, Optional, Union

from pydantic.networks import HttpUrl
from scraper import extract_base

from ..context import ctx
from ..exceptions import LNException
from ..utils.text_tools import format_title, normalize
from .models import Chapter, Novel, SearchResult, Volume
from .tiers import LEGACY

if TYPE_CHECKING:
    from requests import Response
    from scraper import Diagnosis, Scraper

# A volume titled "Volume 3" is a placeholder: either the crawler or
# `format_novel` numbered one volume per `chapters_per_volume`. The source did
# not publish it, so it is renamed after the chapters it holds.
PLACEHOLDER_VOLUME_TITLE = re.compile(r"^volume\s+\d+$", re.IGNORECASE)
BLOCK_END_TAG = re.compile(r"(?i)</(?:p|div|li|h[1-6]|blockquote|section)\s*>")
BREAK_TAG = re.compile(r"(?i)<br\s*/?>")
HTML_TAG = re.compile(r"<[^>]+>")


def format_synopsis(value: str) -> str:
    """Turn a parsed synopsis fragment into readable plain text."""
    if not value:
        return ""
    value = BREAK_TAG.sub("\n", value)
    value = BLOCK_END_TAG.sub("\n", value)
    value = unescape(HTML_TAG.sub("", value))
    value = re.sub(r"[ \t]+\n", "\n", value)
    value = re.sub(r"\n{3,}", "\n\n", value)
    return value.strip()


class Crawler(ABC):
    base_url: Union[str, List[str]]

    language = ""
    has_mtl = False
    has_manga = False

    can_login = False
    can_search = False

    request_rate_limit: float = 3.0

    chapters_per_volume = 100

    is_disabled = False
    disable_reason = ""
    version = 0

    # Which tier this crawler came from. A spec-backed crawler sets `spec`, and that decides
    # precedence when both tiers claim a host. See core/tiers.py.
    tier = LEGACY

    # The novel being crawled, set before any stage runs. `download_chapter` receives only a
    # chapter, so without this a source needing the novel's address has to re-fetch its page.
    novel_url: str = ""

    @classmethod
    def max_jobs(cls, requests_per_second: Optional[float] = None) -> int:
        """Jobs allowed to run against this source at once.

        A fairness bound rather than a throughput one. Measured, throughput keeps
        rising as this grows — a job is far more than its requests, and only the HTTP
        is capped by the scraper's per-address gate, so parsing, cleaning and storing
        overlap freely. What the cap protects is every *other* domain, because one
        source is otherwise free to occupy the whole runner pool.

        The scheduler passes the source's effective rate, including an admin override.
        A direct call falls back to the rate declared in the crawler class.
        """
        rate_limit = cls.request_rate_limit if requests_per_second is None else requests_per_second
        if not rate_limit:
            return 1
        rate = math.ceil(rate_limit)
        return max(1, min(rate, ctx.config.crawler.runner_concurrency))

    @classmethod
    def max_workers(cls) -> int:
        """Threads this crawler's task manager runs.

        One more than the scraper's per-address gate admits, which is not arbitrary:
        measured against a live source, throughput rises to gate+1 and is flat above
        it. The extra thread parses and stores a finished chapter while the others
        hold the permits, so the gate stays fed instead of idling through every parse.

        Deliberately not derived from `request_rate_limit`, which is an interval and
        says nothing about how many threads can be busy at once. Reading it as both is
        what left ten sources single-threaded for declaring no rate limit.
        """
        return max(1, ctx.config.crawler.max_sessions_per_exit) + 1

    @classmethod
    def max_concurrency(cls) -> int:
        """Deprecated alias for `max_workers`.

        Kept because sources are downloaded to disk at runtime, so a user's copy may
        still call it; removing it would make that source fail rather than age.
        """
        return cls.max_workers()

    # ------------------------------------------------------------------------- #
    # Constructor & Destructors
    # ------------------------------------------------------------------------- #
    def __init__(
        self,
        parser: Optional[str] = None,
        origin: Optional[str] = None,
        *,
        scraper: Optional["Scraper"] = None,
    ) -> None:
        """
        Creates a standalone Crawler instance.

        Args:
        - origin (str): The origin URL of the source.
        - parser (Optional[str], optional): Desirable features of the parser. This can be the name of a specific parser
            ("lxml", "lxml-xml", "html.parser", or "html5lib") or it may be the type of markup to be used ("html", "html5", "xml").
        - scraper (Optional[Scraper]): The session to crawl with. Supplied by
            `SourceService`; omitted, one is opened here. Either way it shares the
            process-wide state, so the pacing clock, the held address, the identity and
            what has been learned describe the site rather than this object.
        """
        if isinstance(self.base_url, str):
            self.base_url = [self.base_url]
        if not origin or origin not in self.base_url:
            origin = self.base_url[0]

        from .cleaner import TextCleaner
        from .taskman import TaskManager

        self.cleaner = TextCleaner()
        self.taskman = TaskManager(workers=self.max_workers())

        self.scraper = scraper or ctx.scraper.open(
            origin,
            parser=parser,
            rate_limit=self.request_rate_limit,
        )
        # Attached here rather than passed to `open`, because the session is often
        # opened by `SourceService` and handed in already built.
        self.scraper.check_response = self.check_response

    @property
    def parser(self) -> str:
        """Which parser this crawler's soups are built with.

        A property so a source assigning `self.parser` in `initialize()` reaches the
        session that builds the soup, which is where the choice is read.
        """
        return self.scraper.parser

    @parser.setter
    def parser(self, value: str) -> None:
        self.scraper.parser = value

    def close(self) -> None:
        self.scraper.close()
        self.taskman.close()

    # ------------------------------------------------------------------------- #
    # Methods to implement in crawler
    # ------------------------------------------------------------------------- #

    def initialize(self) -> None:
        pass

    def check_response(self, response: "Response", body: str) -> Optional["Diagnosis"]:
        """Read a response the scraper accepted, and overrule it if it is a refusal.

        Override where a source answers `200` to something it is actually refusing —
        a JSON API returning `{"success": false, "message": ...}`, a page that renders
        an apology at the right status. Nothing can detect that generically: on the
        wire it is indistinguishable from content, and the difference lives in a schema
        only this source knows.

        Worth overriding even though the source could simply raise, because raising
        happens after the retrieval is over. Returning a `Diagnosis` puts the refusal
        *inside* the loop, where the layer is attributed, the address is blamed, and
        the scraper rotates or escalates on its own — so a per-address quota moves to
        the next exit instead of spending every one of them unrecorded.

        Return `None` to accept the response. Called only for responses the scraper
        found nothing wrong with, so there is no need to re-check for a block.
        """
        return None

    def login(self, username_or_email: str, password_or_token: str) -> None:
        pass

    def search(self, query: str) -> Iterable[SearchResult]:
        """Search the source with the given query and yield SearchResult objects"""
        raise NotImplementedError()

    @abstractmethod
    def read_novel(self, novel: Novel) -> None:
        """Scrape the novel details from the source using novel.url"""
        raise NotImplementedError()

    @abstractmethod
    def download_chapter(self, chapter: Chapter) -> None:
        """Download the chapter from the source and set the body of chapter object."""
        raise NotImplementedError()

    # ------------------------------------------------------------------------- #
    # Utility methods that can be overriden
    # ------------------------------------------------------------------------- #

    def absolute_url(self, any_url: Any, page_url: Optional[str] = None) -> str:
        url = str(any_url or "").strip().rstrip("/")
        if not url:
            return url

        scheme = url.split(":")[0]
        if scheme in ("http", "https"):
            return url

        base_url = extract_base(self.scraper.last_url).strip("/")
        if url.startswith("//"):
            scheme = base_url.split(":")[0]
            return f"{scheme}:{url}"

        if url.startswith("/"):
            return base_url + url

        if not page_url:
            page_url = self.scraper.last_url

        page_url = page_url.rstrip("/")

        if url.startswith("."):
            paths = page_url.split("/")
            parts = url.split("/")
            while parts and (parts[0] == ".." or parts[0] == "."):
                parts = parts[1:]
                if parts[0] == "..":
                    paths = paths[:-1]
            return "/".join(paths + parts)

        return f"{page_url}/{url}"

    def format_novel(self, novel: Novel) -> None:
        if not novel.title:
            raise LNException("Novel title is missing")

        crawler_version = getattr(self, "version", None)
        novel.crawler_version = crawler_version

        novel.title = format_title(novel.title)
        novel.author = ", ".join(filter(None, map(format_title, novel.author.split(","))))
        novel.tags = list(filter(None, map(normalize, set(novel.tags or []))))
        novel.synopsis = format_synopsis(novel.synopsis or "")

        total_volumes = len(novel.volumes)
        total_chapters = len(novel.chapters)

        novel.volumes.sort(key=lambda x: x.id)
        novel.chapters.sort(key=lambda x: x.id)

        if total_volumes == 0 and total_chapters > 0:
            total_volumes = math.ceil(total_chapters / self.chapters_per_volume)
            novel.volumes = [Volume(id=i + 1) for i in range(total_volumes)]

        vol_id_map: Dict[int, int] = {}
        for index, volume in enumerate(novel.volumes):
            volume.crawler_version = crawler_version
            vol_id_map[volume.id] = index
            volume.id = index + 1
            volume.chapters = 0
            volume.title = format_title(volume.title) or f"Volume {volume.id}"

        unknown_volume = Volume(
            id=total_volumes + 1,
            title="Unknown",
            crawler_version=crawler_version,
            chapters=0,
        )

        for index, chapter in enumerate(novel.chapters):
            chapter.crawler_version = crawler_version
            chapter.id = index + 1
            chapter.url = HttpUrl(chapter.url).encoded_string()
            chapter.title = format_title(chapter.title) or f"Chapter {chapter.id}"

            if chapter.volume not in vol_id_map:
                chapter.volume = 1 + (index // self.chapters_per_volume)

            vol_index = vol_id_map.get(chapter.volume, -1)
            if vol_index == -1 and novel.volumes[-1] != unknown_volume:
                novel.volumes.append(unknown_volume)

            volume = novel.volumes[vol_index]
            chapter.volume = volume.id
            volume.chapters += 1

        for volume in novel.volumes:
            if not PLACEHOLDER_VOLUME_TITLE.match(volume.title or ""):
                continue
            serials = [chapter.id for chapter in novel.chapters if chapter.volume == volume.id]
            if serials:
                volume.title = (
                    f"Chapters {serials[0]}–{serials[-1]}"
                    if serials[-1] > serials[0]
                    else f"Chapter {serials[0]}"
                )

    def format_chapter(self, chapter: Chapter) -> None:
        if not chapter.title:
            raise LNException("Chapter title is missing")

        crawler_version = getattr(self, "version", None)
        chapter.crawler_version = crawler_version

        chapter.title = format_title(chapter.title)
        chapter.body = (chapter.body or "").strip()
        chapter.success = bool(chapter.body)
        self._strip_images(chapter)

    def _strip_images(self, chapter: Chapter) -> None:
        """Remove every chapter image before it reaches storage.

        Images are not part of the reading output and some sources place ads in
        them. The app stores text only.
        """
        if not chapter.body or not any(
            token in chapter.body.lower()
            for token in (
                "img",
                "picture",
                "source",
                "image",
                "svg",
                "video",
                "audio",
                "background",
                "iframe",
                "object",
                "embed",
                "srcset",
                "poster",
                "url(",
            )
        ):
            return

        soup = self.scraper.make_soup(chapter.body)
        for node in soup.select(
            "img, picture, source, image, svg, video, audio, iframe, object, embed"
        ):
            node.decompose()
        for tag in soup.find_all(True):
            for attr in ("srcset", "imagesrcset", "poster", "background"):
                if tag.has_attr(attr):
                    tag.attrs.pop(attr, None)
            style = tag.get("style")
            if isinstance(style, str) and "url(" in style.lower():
                tag.attrs.pop("style", None)
        chapter.body = soup.body.inner_html if soup.body else str(soup)
        soup.decompose()
