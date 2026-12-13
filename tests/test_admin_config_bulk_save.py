"""Regression tests for the admin configuration bulk-save path.

Run from the project root:

    .venv/bin/python -m unittest discover -s tests -p "test_*.py" -v
"""

import os
from pathlib import Path
import stat
import tempfile
from typing import Any
import unittest

from lncrawl.config import Config, TranslatorConfig
from lncrawl.context import ctx
from lncrawl.exceptions import ServerError
from lncrawl.server.models import ConfigUpdateRequest
from lncrawl.services.admin.service import AdminService

_MISSING = object()


class _FakeConfig:
    """Small config root that records writes and exposes one validated section."""

    def __init__(self) -> None:
        self._data = {"translator": {"max_output_tokens": 16000}}
        self.writes: list[tuple[str, str, Any]] = []
        self.translator = TranslatorConfig(self)

    def get(self, section: str, key: str, default: Any = None) -> Any:
        values = self._data.setdefault(section, {})
        if key not in values:
            if callable(default):
                values[key] = default()
            elif default is not None:
                values[key] = default
            else:
                raise ValueError(f"{section}.{key} is not set")
        return values[key]

    def set(self, section: str, key: str, value: Any) -> None:
        self.writes.append((section, key, value))
        self._data.setdefault(section, {})[key] = value


class AdminConfigBulkSaveTest(unittest.TestCase):
    def setUp(self) -> None:
        self.config = _FakeConfig()
        self.original_config = ctx.__dict__.get("config", _MISSING)
        ctx.__dict__["config"] = self.config

    def tearDown(self) -> None:
        if self.original_config is _MISSING:
            ctx.__dict__.pop("config", None)
        else:
            ctx.__dict__["config"] = self.original_config

    def test_mixed_valid_invalid_update_does_not_partially_apply(self) -> None:
        """The invalid second item must stop the first item from being saved."""
        changes = [
            # Valid value above the setter's minimum (256).
            ConfigUpdateRequest(section="translator", key="max_output_tokens", value=20000),
            # Invalid value: TranslatorConfig.max_output_tokens rejects it.
            ConfigUpdateRequest(section="translator", key="max_output_tokens", value=100),
        ]

        with self.assertRaises(ServerError):
            AdminService().update_config(changes)

        self.assertEqual(self.config._data["translator"]["max_output_tokens"], 16000)
        self.assertEqual(self.config.writes, [])

    def test_config_file_is_private(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "config.json"
            config = Config()
            config.config_file = path
            config.save()

            self.assertTrue(path.is_file())
            self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)


if __name__ == "__main__":
    unittest.main()
