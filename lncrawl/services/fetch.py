import logging
from pathlib import Path
from threading import Event
from typing import Any, Optional

import requests

from ..context import ctx

logger = logging.getLogger(__name__)


class FetchService:
    """Shared HTTP client for non-crawl traffic (translator service
    API, source index).

    One scraper for the process, from `ctx.scraper.plain()`. A job's abort signal is
    passed per request rather than assigned to the session, so nothing a caller sets
    can reach another thread's request.
    """

    def post(
        self,
        url: str,
        signal: Optional[Event] = None,
        **kwargs: Any,
    ) -> requests.Response:
        return ctx.scraper.plain().post(url, signal=signal, **kwargs)

    def get(
        self,
        url: str,
        signal: Optional[Event] = None,
    ) -> bytes:
        resp = ctx.scraper.plain().get(url, signal=signal)
        resp.raise_for_status()
        return resp.content

    def download(
        self,
        url: str,
        file: Path,
        signal: Optional[Event] = None,
    ) -> None:
        ctx.scraper.plain().get_file(url, output_file=file, signal=signal)
        logger.debug(f"Downloaded: {file}")
