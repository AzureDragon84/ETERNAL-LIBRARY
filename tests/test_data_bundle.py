"""Round-trip tests for the data bundle script.

Run from the project root:

    .venv/bin/python -m unittest discover -s tests -p "test_data_bundle.py" -v
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]
DATA_SCRIPT = ROOT / "scripts" / "data_bundle.py"


def run_script(script: Path, *args: object) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(script), *map(str, args)],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )


def make_db(path: Path, title: str, chapters: int) -> None:
    connection = sqlite3.connect(path)
    try:
        connection.executescript(
            """
            CREATE TABLE novels (id INTEGER PRIMARY KEY, title TEXT);
            CREATE TABLE chapters (id INTEGER PRIMARY KEY, novel_id INTEGER, title TEXT);
            """
        )
        connection.execute("INSERT INTO novels (title) VALUES (?)", (title,))
        for number in range(chapters):
            connection.execute(
                "INSERT INTO chapters (novel_id, title) VALUES (1, ?)",
                (f"Chapter {number + 1}",),
            )
        connection.commit()
    finally:
        connection.close()


def make_source_data(folder: Path) -> Path:
    data = folder / "data"
    (data / "novels" / "N1").mkdir(parents=True)
    (data / "scraper").mkdir()
    (data / "llm").mkdir()
    (data / "rate-probe").mkdir()
    (data / "tmp").mkdir()
    make_db(data / "sqlite.db", "Bundled", 2)
    (data / "config.json").write_text(
        json.dumps(
            {
                "app": {
                    "admin_password": "secret",
                    "admin_email": "admin",
                    "openai_api_key": "secret-key",
                },
                "database": {"url": "sqlite:////live/lncrawl.db"},
                "server": {"token_secret": "secret-token"},
                "mail": {"smtp_password": "secret-mail"},
                "crawler": {"source_rate_limits": {"example.com": 2.0}},
            }
        ),
        encoding="utf-8",
    )
    (data / "config.json.bak-1").write_text("old config", encoding="utf-8")
    (data / "sqlite.db.before-test").write_text("old db", encoding="utf-8")
    (data / "server-3000.pid").write_text("999999", encoding="utf-8")
    (data / "novels" / "N1" / "0001.txt").write_text("bundle one", encoding="utf-8")
    (data / "novels" / "N1" / "0002.txt").write_text("bundle two", encoding="utf-8")
    (data / "scraper" / "origins.json").write_text("{}", encoding="utf-8")
    (data / "llm" / "keys.json").write_text("secret", encoding="utf-8")
    (data / "llm" / "quota.json").write_text("quota", encoding="utf-8")
    (data / "rate-probe" / "result.csv").write_text("junk", encoding="utf-8")
    (data / "tmp" / "junk").write_text("junk", encoding="utf-8")
    return data


class DataBundleTest(unittest.TestCase):
    def test_pack_verify_and_unpack_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            data = make_source_data(root)
            out = root / "dist" / "data-test.zip"

            result = run_script(DATA_SCRIPT, "pack", "--data", data, "--out", out)
            self.assertEqual(result.returncode, 0, result.stderr)

            with zipfile.ZipFile(out) as archive:
                names = set(archive.namelist())
                manifest = json.loads(archive.read("manifest.json"))
                bundled_config = json.loads(archive.read("config.json"))
            self.assertIn("sqlite.db", names)
            self.assertIn("config.json", names)
            self.assertIn("novels/N1/0001.txt", names)
            self.assertIn("scraper/origins.json", names)
            self.assertIn("llm/quota.json", names)
            self.assertNotIn("llm/keys.json", names)
            self.assertFalse(any(name.startswith("rate-probe/") for name in names))
            self.assertFalse(any(name.startswith("tmp/") for name in names))
            self.assertNotIn("sqlite.db.before-test", names)
            self.assertNotIn("server-3000.pid", names)
            self.assertNotIn("admin_password", bundled_config["app"])
            self.assertNotIn("openai_api_key", bundled_config["app"])
            self.assertNotIn("url", bundled_config["database"])
            self.assertNotIn("token_secret", bundled_config["server"])
            self.assertNotIn("smtp_password", bundled_config["mail"])
            self.assertEqual(bundled_config["app"]["admin_email"], "admin")
            self.assertEqual(
                bundled_config["crawler"]["source_rate_limits"]["example.com"],
                2.0,
            )
            self.assertEqual(manifest["counts"]["novels"], 1)
            self.assertEqual(manifest["counts"]["chapters"], 2)

            result = run_script(DATA_SCRIPT, "verify", out)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("verified", result.stdout)

            tampered = root / "tampered.zip"
            with zipfile.ZipFile(out) as source, zipfile.ZipFile(
                tampered, "w", zipfile.ZIP_DEFLATED
            ) as target:
                for info in source.infolist():
                    content = source.read(info.filename)
                    if info.filename == "config.json":
                        content = b"{}"
                    target.writestr(info, content)
            result = run_script(DATA_SCRIPT, "verify", tampered)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("config.json", result.stderr)

            result = run_script(DATA_SCRIPT, "latest", "--dir", out.parent)
            self.assertEqual(result.returncode, 0, result.stderr)
            latest = json.loads((out.parent / "data-latest.json").read_text(encoding="utf-8"))
            self.assertEqual(latest["name"], "data-test.zip")
            self.assertEqual(latest["counts"]["chapters"], 2)
            self.assertEqual(
                latest["sha256"], hashlib.sha256(out.read_bytes()).hexdigest()
            )

            target = root / "target"
            (target / "novels" / "N1").mkdir(parents=True)
            (target / "llm").mkdir()
            make_db(target / "sqlite.db", "Local", 0)
            (target / "config.json").write_text(
                json.dumps(
                    {
                        "app": {
                            "admin_password": "local",
                            "admin_email": "old",
                            "openai_api_key": "local-key",
                        },
                        "database": {"url": "sqlite:////target/sqlite.db"},
                        "server": {"token_secret": "local-token"},
                        "mail": {"smtp_password": "local-mail"},
                    }
                ),
                encoding="utf-8",
            )
            (target / "novels" / "N1" / "0001.txt").write_text("local one", encoding="utf-8")
            (target / "novels" / "N1" / "9999-local.txt").write_text("keep", encoding="utf-8")
            (target / "llm" / "keys.json").write_text("local key", encoding="utf-8")
            (target / "server-3000.pid").write_text(str(os.getpid()), encoding="utf-8")

            result = run_script(DATA_SCRIPT, "unpack", out, "--data", target)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("server is running", result.stderr)
            with sqlite3.connect(target / "sqlite.db") as connection:
                self.assertEqual(
                    connection.execute("SELECT title FROM novels").fetchone()[0], "Local"
                )

            forced = root / "forced"
            forced.mkdir()
            make_db(forced / "sqlite.db", "Forced", 0)
            (forced / "server-3000.pid").write_text(str(os.getpid()), encoding="utf-8")
            result = run_script(
                DATA_SCRIPT,
                "unpack",
                out,
                "--data",
                forced,
                "--force",
                "--no-backup",
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            with sqlite3.connect(forced / "sqlite.db") as connection:
                self.assertEqual(
                    connection.execute("SELECT title FROM novels").fetchone()[0],
                    "Bundled",
                )
            self.assertFalse(list(forced.glob("backup-*")))

            (target / "server-3000.pid").unlink()
            result = run_script(DATA_SCRIPT, "unpack", out, "--data", target, "--backup")
            self.assertEqual(result.returncode, 0, result.stderr)
            with sqlite3.connect(target / "sqlite.db") as connection:
                self.assertEqual(
                    connection.execute("SELECT title FROM novels").fetchone()[0], "Bundled"
                )
                self.assertEqual(
                    connection.execute("SELECT COUNT(*) FROM chapters").fetchone()[0], 2
                )
            config = json.loads((target / "config.json").read_text(encoding="utf-8"))
            self.assertEqual(config["app"]["admin_password"], "local")
            self.assertEqual(config["app"]["openai_api_key"], "local-key")
            self.assertEqual(config["app"]["admin_email"], "admin")
            self.assertEqual(config["database"]["url"], "sqlite:////target/sqlite.db")
            self.assertEqual(config["server"]["token_secret"], "local-token")
            self.assertEqual(config["mail"]["smtp_password"], "local-mail")
            self.assertEqual(
                config["crawler"]["source_rate_limits"]["example.com"], 2.0
            )
            self.assertEqual(
                (target / "novels" / "N1" / "0001.txt").read_text(encoding="utf-8"),
                "bundle one",
            )
            self.assertEqual(
                (target / "novels" / "N1" / "0002.txt").read_text(encoding="utf-8"),
                "bundle two",
            )
            self.assertTrue((target / "scraper" / "origins.json").is_file())
            self.assertEqual(
                (target / "novels" / "N1" / "9999-local.txt").read_text(encoding="utf-8"),
                "keep",
            )
            self.assertEqual(
                (target / "llm" / "keys.json").read_text(encoding="utf-8"), "local key"
            )
            self.assertTrue((target / "llm" / "quota.json").is_file())
            self.assertFalse((target / "rate-probe").exists())
            backups = list(target.glob("backup-*"))
            self.assertEqual(len(backups), 1)
            self.assertTrue((backups[0] / "sqlite.db").is_file())
            self.assertTrue((backups[0] / "config.json").is_file())
            backup_config = json.loads(
                (backups[0] / "config.json").read_text(encoding="utf-8")
            )
            self.assertEqual(backup_config["app"]["admin_password"], "local")

            restored = root / "restored"
            result = run_script(
                DATA_SCRIPT,
                "unpack-latest",
                "--drive",
                out.parent,
                "--data",
                restored,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            with sqlite3.connect(restored / "sqlite.db") as connection:
                self.assertEqual(
                    connection.execute("SELECT COUNT(*) FROM chapters").fetchone()[0], 2
                )
            restored_config = json.loads(
                (restored / "config.json").read_text(encoding="utf-8")
            )
            self.assertNotIn("admin_password", restored_config["app"])
            self.assertNotIn("token_secret", restored_config["server"])

class StaleWalTest(unittest.TestCase):
    """A WAL left by the last session must not reach the restored database."""

    def test_unpack_removes_the_old_wal(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / "source"
            source.mkdir()
            make_db(source / "sqlite.db", "Book", 2)
            bundle = root / "bundle.zip"
            result = run_script(DATA_SCRIPT, "pack", "--data", source, "--out", bundle)
            self.assertEqual(result.returncode, 0, result.stderr)

            target = root / "target"
            target.mkdir()
            make_db(target / "sqlite.db", "Old", 0)
            # A killed session leaves these behind, and SQLite replays a WAL
            # without checking which database it belongs to.
            (target / "sqlite.db-wal").write_bytes(b"leftover")
            (target / "sqlite.db-shm").write_bytes(b"leftover")

            result = run_script(
                DATA_SCRIPT, "unpack", bundle, "--data", target, "--no-backup", "--force"
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertFalse((target / "sqlite.db-wal").exists())
            self.assertFalse((target / "sqlite.db-shm").exists())
            with sqlite3.connect(target / "sqlite.db") as connection:
                self.assertEqual(
                    connection.execute("SELECT COUNT(*) FROM chapters").fetchone()[0], 2
                )


if __name__ == "__main__":
    unittest.main()
