"""End-to-end tests for the rclone wrapper.

Run from the project root:

    .venv/bin/python -m unittest discover -s tests -p "test_drive_sync.py" -v
"""

from __future__ import annotations

import base64
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
DATA_SCRIPT = ROOT / "scripts" / "data_bundle.py"
SYNC_SCRIPT = ROOT / "scripts" / "drive_sync.py"

RCLONE = shutil.which("rclone")
if not RCLONE:
    candidate = Path.home() / ".local" / "bin" / "rclone"
    RCLONE = str(candidate) if candidate.is_file() else ""


def run_script(script: Path, *args: object) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(script), *map(str, args)],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )


def make_data(root: Path) -> Path:
    data = root / "data"
    data.mkdir(parents=True)
    connection = sqlite3.connect(data / "sqlite.db")
    try:
        connection.executescript(
            """
            CREATE TABLE novels (id INTEGER PRIMARY KEY, title TEXT);
            CREATE TABLE chapters (id INTEGER PRIMARY KEY, novel_id INTEGER, title TEXT);
            """
        )
        connection.execute("INSERT INTO novels (title) VALUES ('Before')")
        connection.execute("INSERT INTO chapters (novel_id, title) VALUES (1, 'One')")
        connection.execute("INSERT INTO chapters (novel_id, title) VALUES (1, 'Two')")
        connection.commit()
    finally:
        connection.close()
    (data / "config.json").write_text("{}", encoding="utf-8")
    return data


def title_of(data: Path) -> str:
    connection = sqlite3.connect(data / "sqlite.db")
    try:
        return str(connection.execute("SELECT title FROM novels").fetchone()[0])
    finally:
        connection.close()


class DriveSyncConfigTest(unittest.TestCase):
    def test_base64_config_is_written_for_the_run(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            fake = root / "rclone"
            seen = root / "seen-config"
            fake.write_text(
                "#!/usr/bin/env python3\n"
                "import sys\n"
                "from pathlib import Path\n"
                "args = sys.argv[1:]\n"
                "index = args.index('--config')\n"
                "path = Path(args[index + 1])\n"
                "if path.read_text() != '[gdrive]\\ntype = drive\\n':\n"
                "    raise SystemExit('wrong config')\n"
                f"Path({str(seen)!r}).write_text(str(path))\n"
                "print('config ok')\n",
                encoding="utf-8",
            )
            fake.chmod(0o755)
            env = os.environ.copy()
            env["RCLONE_BIN"] = str(fake)
            env["RCLONE_CONFIG_B64"] = base64.b64encode(b"[gdrive]\ntype = drive\n").decode()
            env.pop("RCLONE_CONFIG", None)

            result = subprocess.run(
                [
                    sys.executable,
                    str(SYNC_SCRIPT),
                    "status",
                    "--remote",
                    f":local:{root / 'drive'}",
                    "--data",
                    str(root / "data"),
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                env=env,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("config ok", result.stdout)
            self.assertFalse(Path(seen.read_text(encoding="utf-8")).exists())


@unittest.skipUnless(RCLONE, "rclone is not installed")
class DriveSyncTest(unittest.TestCase):
    def test_pull_push_and_backup_with_a_local_remote(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = make_data(root / "source")
            remote = root / "remote" / "mystic-library"
            remote_data = remote / "data"
            remote_data.mkdir(parents=True)

            bundle = remote_data / "data-initial.zip"
            result = run_script(DATA_SCRIPT, "pack", "--data", source, "--out", bundle)
            self.assertEqual(result.returncode, 0, result.stderr)
            result = run_script(DATA_SCRIPT, "latest", "--dir", remote_data)
            self.assertEqual(result.returncode, 0, result.stderr)

            common = ("--remote", f":local:{remote}")
            pulled = root / "pulled"
            result = run_script(
                SYNC_SCRIPT,
                "pull",
                *common,
                "--incoming",
                root / "incoming",
                "--data",
                pulled,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(title_of(pulled), "Before")

            connection = sqlite3.connect(pulled / "sqlite.db")
            try:
                connection.execute("UPDATE novels SET title = 'Pushed'")
                connection.commit()
            finally:
                connection.close()

            result = run_script(SYNC_SCRIPT, "push", *common, "--data", pulled)
            self.assertEqual(result.returncode, 0, result.stderr)
            zips = sorted(remote_data.glob("data-*.zip"))
            self.assertGreaterEqual(len(zips), 2)
            latest = json.loads((remote_data / "data-latest.json").read_text(encoding="utf-8"))
            self.assertTrue(latest["name"].startswith("data-"))

            restored = root / "restored"
            result = run_script(
                SYNC_SCRIPT,
                "pull",
                *common,
                "--incoming",
                root / "incoming-2",
                "--data",
                restored,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(title_of(restored), "Pushed")

            result = run_script(SYNC_SCRIPT, "backup", *common, "--data", pulled)
            self.assertEqual(result.returncode, 0, result.stderr)
            backups = list((remote / "backups").glob("backup-*.zip"))
            self.assertEqual(len(backups), 1)

            result = run_script(SYNC_SCRIPT, "status", *common, "--data", pulled)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("remote files:", result.stdout)


if __name__ == "__main__":
    unittest.main()
