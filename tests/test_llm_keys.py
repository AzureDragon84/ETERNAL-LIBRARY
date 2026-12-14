"""Regression tests for the Gemini key store and its accepted key form."""

import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from lncrawl.services.llm.keys import KeyStore, env_entries, parse_key_lines

_ENV_KEY = "AQ.Ab8" + ("A" * 30)
_FILE_KEY = "AQ.Ab8" + ("B" * 30)
_OLD_KEY = "AIza" + ("C" * 30)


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


class AcceptedKeyFormTest(unittest.TestCase):
    def test_old_aiza_keys_are_counted_as_retired_and_not_stored(self) -> None:
        parsed = parse_key_lines(f"{_OLD_KEY}\n{_FILE_KEY}\nnot-a-key")
        self.assertEqual([item["key"] for item in parsed["added"]], [_FILE_KEY])
        self.assertEqual(parsed["retired"], 1)
        self.assertEqual(parsed["invalid"], 1)

        with tempfile.TemporaryDirectory() as folder:
            store = KeyStore(Path(folder) / "keys.json")
            added = store.add_text(f"old={_OLD_KEY}")
            self.assertEqual(added["added"], [])
            self.assertEqual(added["retired"], 1)
            self.assertEqual(added["total"], 0)

    def test_stored_aiza_key_is_listed_as_retired_and_never_used(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "keys.json"
            path.write_text(
                json.dumps({"keys": [{"name": "old", "key": _OLD_KEY, "project": "p1"}]}),
                encoding="utf-8",
            )
            store = KeyStore(path)
            self.assertEqual(store.raw(), [])
            rows = store.list()
            self.assertEqual([(row["name"], row["retired"]) for row in rows], [("old", True)])

            added = store.add_text(_FILE_KEY)
            self.assertEqual(added["added"], ["key2"])
            self.assertEqual(added["total"], 1)
            self.assertEqual([row["retired"] for row in store.list()], [False, True])


if __name__ == "__main__":
    unittest.main()
