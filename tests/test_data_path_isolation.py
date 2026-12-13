"""A copied data folder must use its own SQLite file.

Run from the project root:

    .venv/bin/python -m unittest discover -s tests -p "test_data_path_isolation.py" -v
"""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class DataPathIsolationTest(unittest.TestCase):
    def test_copied_config_uses_the_copied_sqlite_file(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            data = Path(folder)
            # A copy keeps the original absolute URL. Starting it must not open that file.
            (data / "config.json").write_text(
                json.dumps({"database": {"url": "sqlite:////live/lncrawl.db"}}),
                encoding="utf-8",
            )
            env = os.environ.copy()
            env.pop("DATABASE_URL", None)
            env["LNCRAWL_DATA_PATH"] = str(data)

            result = subprocess.run(
                [
                    sys.executable,
                    "-c",
                    "from lncrawl.config import Config; c = Config(); c.load(); print(c.db.url)",
                ],
                cwd=ROOT,
                env=env,
                capture_output=True,
                text=True,
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            expected = f"sqlite:///{(data / 'sqlite.db').resolve().as_posix()}"
            self.assertEqual(result.stdout.strip(), expected)


if __name__ == "__main__":
    unittest.main()
