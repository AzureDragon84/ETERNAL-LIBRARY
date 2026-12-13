import gzip
import io
import logging
from pathlib import Path
import time

from ..context import ctx
from ..exceptions import ServerErrors
from ..server.models import CrawlerIndex
from ..utils.event_lock import EventLock
from ..utils.github import GithubClient

logger = logging.getLogger(__name__)


class GitHubService:
    def __init__(self) -> None:
        self._lock = EventLock()
        self._index: CrawlerIndex
        self._last_index_fetch = float("-inf")

    def close(self):
        self._lock.abort()

    def fetch_online_source(self, ignore_cache=False) -> CrawlerIndex:
        with self._lock:
            if ignore_cache or time.monotonic() - self._last_index_fetch > 60:
                index_url = GithubClient.get_remote_raw_link("sources/_index.zip")
                compressed = ctx.http.get(index_url)
                with gzip.GzipFile(fileobj=io.BytesIO(compressed), mode="rb") as fp:
                    json_str = fp.read().decode()
                    self._last_index_fetch = time.monotonic()
                    self._index = CrawlerIndex.model_validate_json(json_str)
            return self._index

    def download_online_source(self, file_path: str) -> None:
        with self._lock:
            user_sources = ctx.config.crawler.user_sources.parent
            dst_file = user_sources / file_path
            raw_url = GithubClient.get_remote_raw_link(file_path)
            ctx.http.download(raw_url, dst_file)

    def get_source_code(self, domain: str) -> str:
        crawler = ctx.sources.get_crawler(domain)
        crawler_file = getattr(crawler, "__file__", None)
        if not crawler_file:
            raise ServerErrors.no_such_file.with_extra("crawler.__file__")
        file = Path(crawler_file)
        if not file.exists():
            raise ServerErrors.no_such_file.with_extra(crawler_file)
        return file.read_text(encoding="utf-8")
