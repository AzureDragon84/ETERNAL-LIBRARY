"""Per-source rate limits: config, service, restart and permission checks.

Run from the project root:

    .venv/bin/python -m unittest discover -s tests -p "test_source_rate_limits.py" -v
"""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
from typing import Any
import unittest

from fastapi import FastAPI, Security
from fastapi.testclient import TestClient

from lncrawl._server_errors import get_exception_handlers
from lncrawl.config import Config
from lncrawl.context import ctx
from lncrawl.core.crawler import Crawler
from lncrawl.enums import UserRole
from lncrawl.server.api import admin as admin_router
from lncrawl.server.models import SourceItem
from lncrawl.server.security import ensure_admin
from lncrawl.services.sources.service import Sources

_MISSING = object()


class _FakeScraper:
    def __init__(self) -> None:
        self.opened: list[float] = []
        self.limits: list[tuple[str, float]] = []

    def open(
        self,
        origin: str = "",
        *,
        parser: str | None = None,
        rate_limit: float = 0.0,
        timeout: float | None = None,
        **_kwargs: Any,
    ) -> object:
        self.opened.append(rate_limit)
        return SimpleNamespace()

    def probe(self, origin: str = "", **kwargs: Any) -> object:
        return self.open(origin, **kwargs)

    def set_rate_limit(self, url: str, requests_per_second: float) -> None:
        self.limits.append((url, requests_per_second))


class _FakeCrawler(Crawler):
    base_url = "https://novelbuddy.me/"
    request_rate_limit = 4.0
    language = "en"

    def __init__(
        self,
        origin: str = "",
        parser: str | None = None,
        scraper: object | None = None,
    ) -> None:
        self.origin = origin
        self.scraper = scraper or SimpleNamespace()
        self.parser = parser

    def initialize(self) -> None:
        pass

    def read_novel(self, novel: object) -> None:
        pass

    def download_chapter(self, chapter: object) -> None:
        pass


def _source() -> SourceItem:
    return SourceItem(
        version=1,
        md5="test",
        file_path="sources/en/novelbuddy.py",
        language="en",
        request_rate_limit=4.0,
        url="https://novelbuddy.me/",
        domain="novelbuddy.me",
        crawler_id="novelbuddy",
    )


class _FakeUsers:
    def verify_token(self, token: str, _scopes: list[str]) -> SimpleNamespace:
        role = UserRole.ADMIN if token == "admin-token" else UserRole.USER
        return SimpleNamespace(role=role, is_active=True)


class SourceRateLimitConfigTest(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = tempfile.TemporaryDirectory()
        self.path = Path(self.folder.name) / "config.json"
        self.config = Config()
        self.config.config_file = self.path
        self.config.save()

    def tearDown(self) -> None:
        self.folder.cleanup()

    def test_override_round_trips_through_the_file(self) -> None:
        self.config.crawler.source_rate_limits = {"novelbuddy.me": 1.5}
        self.config.save()

        reloaded = Config()
        reloaded.load(self.path)
        self.assertEqual(reloaded.crawler.source_rate_limits, {"novelbuddy.me": 1.5})

    def test_keys_are_normalised(self) -> None:
        self.config.crawler.source_rate_limits = {
            "WWW.NovelBuddy.ME/": 1.5,
            "https://www.69shuba.com/": 8,
        }
        self.assertEqual(
            self.config.crawler.source_rate_limits,
            {"novelbuddy.me": 1.5, "69shuba.com": 8.0},
        )

    def test_out_of_range_values_are_rejected(self) -> None:
        for value in (0, -1, 50.1):
            with self.assertRaises(ValueError):
                self.config.crawler.source_rate_limits = {"novelbuddy.me": value}

    def test_invalid_hand_edited_entry_is_ignored(self) -> None:
        self.config.config_file.write_text(
            json.dumps({"crawler": {"source_rate_limits": {"novelbuddy.me": 0}}}),
            encoding="utf-8",
        )
        self.config.load(self.path)
        self.assertEqual(self.config.crawler.source_rate_limits, {})


class SourceRateLimitServiceTest(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = tempfile.TemporaryDirectory()
        self.path = Path(self.folder.name) / "config.json"
        self._restore = {
            name: ctx.__dict__.get(name, _MISSING) for name in ("config", "scraper")
        }

    def tearDown(self) -> None:
        self.folder.cleanup()
        for name, value in self._restore.items():
            if value is _MISSING:
                ctx.__dict__.pop(name, None)
            else:
                ctx.__dict__[name] = value

    def _boot(self) -> tuple[Config, Sources, _FakeScraper]:
        config = Config()
        config.load(self.path)
        scraper = _FakeScraper()
        ctx.__dict__["config"] = config
        ctx.__dict__["scraper"] = scraper

        sources = Sources()
        sources.sources = {"novelbuddy.me": _source()}
        sources.crawlers = {"novelbuddy": _FakeCrawler}
        return config, sources, scraper

    def test_override_wins_and_reset_restores_the_declared_value(self) -> None:
        config, sources, scraper = self._boot()
        self.assertEqual(sources.rate_limit("novelbuddy.me"), 4.0)

        self.assertEqual(sources.set_rate_limit("www.novelbuddy.me", 1.5), 1.5)
        self.assertEqual(config.crawler.source_rate_limits, {"novelbuddy.me": 1.5})
        self.assertEqual(sources.rate_limit("novelbuddy.me"), 1.5)
        self.assertEqual(scraper.limits[-1], ("https://novelbuddy.me/", 1.5))

        self.assertEqual(sources.reset_rate_limit("novelbuddy.me"), 4.0)
        self.assertEqual(config.crawler.source_rate_limits, {})
        self.assertEqual(scraper.limits[-1], ("https://novelbuddy.me/", 4.0))

    def test_reset_all_clears_every_override(self) -> None:
        config, sources, scraper = self._boot()
        sources.set_rate_limit("novelbuddy.me", 1.5)
        self.assertEqual(sources.reset_all_rate_limits(), 1)
        self.assertEqual(config.crawler.source_rate_limits, {})
        self.assertEqual(scraper.limits[-1], ("https://novelbuddy.me/", 4.0))

    def test_job_cap_uses_the_effective_override(self) -> None:
        _config, sources, _scraper = self._boot()
        self.assertEqual(sources.max_jobs("novelbuddy.me"), 4)

        sources.set_rate_limit("novelbuddy.me", 1.0)
        self.assertEqual(sources.max_jobs("novelbuddy.me"), 1)

        sources.set_rate_limit("novelbuddy.me", 1.5)
        self.assertEqual(sources.max_jobs("novelbuddy.me"), 2)

        sources.reset_rate_limit("novelbuddy.me")
        self.assertEqual(sources.max_jobs("novelbuddy.me"), 4)

    def test_override_is_reapplied_after_a_restart(self) -> None:
        _config, sources, _scraper = self._boot()
        sources.set_rate_limit("novelbuddy.me", 1.5)

        # New process, same config file and a fresh scraper.
        config, sources, scraper = self._boot()
        self.assertEqual(config.crawler.source_rate_limits, {"novelbuddy.me": 1.5})

        sources.init_crawler("https://novelbuddy.me/novel/demo")
        self.assertEqual(scraper.opened, [1.5])
        self.assertEqual(scraper.limits, [("https://novelbuddy.me/", 1.5)])


class SourceRateLimitPermissionTest(unittest.TestCase):
    def setUp(self) -> None:
        self._restore = ctx.__dict__.get("users", _MISSING)
        ctx.__dict__["users"] = _FakeUsers()
        app = FastAPI(exception_handlers=get_exception_handlers())
        app.include_router(
            admin_router,
            prefix="/api/admin",
            dependencies=[Security(ensure_admin)],
        )
        self.client = TestClient(app)

    def tearDown(self) -> None:
        self.client.close()
        if self._restore is _MISSING:
            ctx.__dict__.pop("users", None)
        else:
            ctx.__dict__["users"] = self._restore

    def test_non_admin_cannot_read_limits(self) -> None:
        response = self.client.get(
            "/api/admin/source-limits",
            headers={"Authorization": "Bearer user-token"},
        )
        self.assertEqual(response.status_code, 403, response.text)

    def test_out_of_range_is_rejected_at_the_api(self) -> None:
        for value in (0.0, 50.1):
            response = self.client.put(
                "/api/admin/source-limits/novelbuddy.me",
                headers={"Authorization": "Bearer admin-token"},
                json={"requests_per_second": value},
            )
            self.assertEqual(response.status_code, 422, response.text)


if __name__ == "__main__":
    unittest.main()
