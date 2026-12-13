"""Regression tests for read-only Gemini keys supplied by the environment."""

import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from lncrawl.services.llm.keys import KeyStore, env_entries

_ENV_KEY = "AIza" + ("A" * 28)
_FILE_KEY = "AIza" + ("B" * 28)


class EnvKeyTest(unittest.TestCase):
    def test_environment_entries_are_valid_deduplicated_and_never_persisted(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "keys.json"
            store = KeyStore(path)
            added = store.add_text(f"file-key={_FILE_KEY}")
            self.assertEqual(added["added"], ["file-key"])

            with patch.dict(
                os.environ,
                {"GEMINI_API_KEY": f"{_ENV_KEY},{_ENV_KEY},not-a-key"},
                clear=True,
            ):
                self.assertEqual([item["key"] for item in env_entries()], [_ENV_KEY])

                listed = store.list()
                self.assertEqual([item["name"] for item in listed], ["env1", "file-key"])
                self.assertEqual(listed[0]["source"], "env")
                self.assertEqual(listed[1]["source"], "file")

                # The env key is visible to the pool but is not written to keys.json.
                self.assertEqual([item["key"] for item in store.raw()], [_ENV_KEY, _FILE_KEY])
                on_disk = json.loads(path.read_text(encoding="utf-8"))
                self.assertEqual([item["key"] for item in on_disk["keys"]], [_FILE_KEY])

                # Deleting a deployment-provided key must not claim success.
                self.assertFalse(store.remove("env1"))
                self.assertTrue(store.remove("file-key"))
                self.assertFalse(path.exists() and _FILE_KEY in path.read_text(encoding="utf-8"))

    def test_genuine_environment_key_is_used_as_the_only_key(self) -> None:
        with patch.dict(os.environ, {"GEMINI_API_KEY": _ENV_KEY}, clear=True):
            entries = env_entries()
        self.assertEqual(entries, [{"name": "env1", "key": _ENV_KEY, "project": "env1"}])


if __name__ == "__main__":
    unittest.main()
