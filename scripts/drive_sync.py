#!/usr/bin/env python3
"""Copy Eternal Library data bundles to and from Google Drive with rclone.

The rclone config stays outside the repository. Set one of these project
secrets or environment variables before you run the script:

    RCLONE_CONFIG_B64   base64 text of rclone.conf
    RCLONE_CONFIG       path to rclone.conf

Optional settings:

    RCLONE_REMOTE       remote folder (default: gdrive:mystic-library)
    RCLONE_BIN          path to the rclone binary
    LNCRAWL_DATA_PATH   local data folder (default: .data)

Commands:

    python scripts/drive_sync.py status
    python scripts/drive_sync.py pull
    python scripts/drive_sync.py push
    python scripts/drive_sync.py backup

`pull` downloads the zip named by `data-latest.json`, checks its SHA-256, and
unpacks it with a backup. `push` packs the local data, uploads the zip, and
then updates `data-latest.json`. `backup` uploads a zip to `backups/` and does
not change the latest pointer.

There is no remote single-writer lock yet. Stop Freebuff before `pull`, and do
not push while a Colab worker is writing the same Drive folder.
"""

from __future__ import annotations

import argparse
import base64
import binascii
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from typing import Iterator

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import data_bundle  # noqa: E402

DEFAULT_REMOTE = "gdrive:mystic-library"
DATA_SUBDIR = "data"
BACKUP_SUBDIR = "backups"
DEFAULT_INCOMING = ROOT / "dist" / "rclone-incoming"
DEFAULT_STAGE = ROOT / "dist" / "rclone-data"
CHUNK = 1024 * 1024


class SyncError(RuntimeError):
    """The rclone sync cannot continue."""


@contextmanager
def _rclone_config() -> Iterator[Path | None]:
    encoded = os.getenv("RCLONE_CONFIG_B64", "").strip()
    if encoded:
        try:
            raw = base64.b64decode("".join(encoded.split()), validate=True)
        except (binascii.Error, ValueError):
            raise SyncError("RCLONE_CONFIG_B64 is not valid base64") from None
        if not raw.strip():
            raise SyncError("RCLONE_CONFIG_B64 is empty")
        handle = tempfile.NamedTemporaryFile("wb", prefix="rclone-", suffix=".conf", delete=False)
        try:
            handle.write(raw)
            handle.close()
            os.chmod(handle.name, 0o600)
            yield Path(handle.name)
        finally:
            Path(handle.name).unlink(missing_ok=True)
        return

    configured = os.getenv("RCLONE_CONFIG")
    if configured:
        path = Path(configured).expanduser()
        if not path.is_file():
            raise SyncError(f"RCLONE_CONFIG is not a file: {path}")
        yield path
        return

    yield None


def _rclone() -> str:
    explicit = os.getenv("RCLONE_BIN")
    if explicit:
        return explicit
    found = shutil.which("rclone")
    if found:
        return found
    fallback = Path.home() / ".local" / "bin" / "rclone"
    if fallback.is_file():
        return str(fallback)
    raise SyncError("rclone is not installed; put it in ~/.local/bin or set RCLONE_BIN")


def _run(args: list[str], config: Path | None) -> subprocess.CompletedProcess[str]:
    command = [_rclone()]
    if config:
        command.extend(["--config", str(config)])
    command.extend(args)
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode != 0:
        detail = (result.stderr or result.stdout).strip()
        raise SyncError(f"rclone {args[0]} failed: {detail}")
    return result


def _copy_to(source: str | Path, destination: str, config: Path | None) -> None:
    _run(["copyto", "--checksum", str(source), destination], config)


def _mkdir(path: str, config: Path | None) -> None:
    _run(["mkdir", path], config)


def _data_path(value: str | None) -> Path:
    return Path(value or os.getenv("LNCRAWL_DATA_PATH") or ROOT / ".data").expanduser()


def _remote_root(args: argparse.Namespace) -> str:
    root = (args.remote or os.getenv("RCLONE_REMOTE") or DEFAULT_REMOTE).strip()
    root = root.rstrip("/")
    if ":" not in root:
        raise SyncError("--remote must include a remote and folder, e.g. gdrive:mystic-library")
    return root


def _stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(CHUNK), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _read_latest(path: Path) -> tuple[str, str | None]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise SyncError(f"cannot read {path.name}: {error}") from None
    name = payload.get("name") if isinstance(payload, dict) else None
    if (
        not isinstance(name, str)
        or not name
        or name in (".", "..")
        or "/" in name
        or "\\" in name
        or not name.endswith(".zip")
    ):
        raise SyncError("data-latest.json must name a zip file, not a path")
    digest = payload.get("sha256")
    if digest is not None and not isinstance(digest, str):
        raise SyncError("data-latest.json has an invalid sha256")
    return name, digest


def _download_latest(root: str, incoming: Path, config: Path | None) -> Path:
    incoming.mkdir(parents=True, exist_ok=True)
    pointer = incoming / "data-latest.json"
    _copy_to(f"{root}/{DATA_SUBDIR}/data-latest.json", str(pointer), config)
    name, digest = _read_latest(pointer)
    target = incoming / name
    _copy_to(f"{root}/{DATA_SUBDIR}/{name}", str(target), config)
    if digest and _sha256(target) != digest:
        raise SyncError(f"SHA-256 mismatch for {name}")
    return target


def pull(args: argparse.Namespace) -> None:
    data = _data_path(args.data)
    incoming = Path(args.incoming or os.getenv("RCLONE_INCOMING") or DEFAULT_INCOMING).expanduser()
    root = _remote_root(args)
    with _rclone_config() as config:
        zip_path = _download_latest(root, incoming, config)
    print(f"downloaded: {zip_path}")
    if args.download_only:
        return
    data_bundle.unpack(zip_path, data, force=args.force, backup=args.backup)


def _stage_path() -> Path:
    stage = DEFAULT_STAGE
    stage.mkdir(parents=True, exist_ok=True)
    return stage


def push(args: argparse.Namespace) -> None:
    data = _data_path(args.data)
    root = _remote_root(args)
    stage = _stage_path()
    out = stage / f"data-{_stamp()}.zip"
    _, manifest = data_bundle.pack(data, out)
    data_bundle.latest(stage)
    pointer = stage / "data-latest.json"
    remote_data = f"{root}/{DATA_SUBDIR}"
    with _rclone_config() as config:
        _mkdir(remote_data, config)
        _copy_to(out, f"{remote_data}/{out.name}", config)
        _copy_to(pointer, f"{remote_data}/data-latest.json", config)
    print(f"pushed: {root}/{DATA_SUBDIR}/{out.name}")
    print(f"files: {len(manifest['files'])}")
    print("warning: no remote lock; do not push while Colab is writing")


def backup(args: argparse.Namespace) -> None:
    data = _data_path(args.data)
    root = _remote_root(args)
    stage = _stage_path()
    out = stage / f"backup-{_stamp()}.zip"
    _, manifest = data_bundle.pack(data, out)
    remote_backups = f"{root}/{BACKUP_SUBDIR}"
    with _rclone_config() as config:
        _mkdir(remote_backups, config)
        _copy_to(out, f"{remote_backups}/{out.name}", config)
    print(f"backup: {root}/{BACKUP_SUBDIR}/{out.name}")
    print(f"files: {len(manifest['files'])}")


def status(args: argparse.Namespace) -> None:
    data = _data_path(args.data)
    root = _remote_root(args)
    print(f"rclone: {_rclone()}")
    print(f"remote: {root}/{DATA_SUBDIR}")
    print(f"data: {data}")
    print(f"database: {'present' if (data / 'sqlite.db').is_file() else 'missing'}")
    with _rclone_config() as config:
        result = _run(["lsf", f"{root}/{DATA_SUBDIR}"], config)
    names = [line for line in result.stdout.splitlines() if line]
    print(f"remote files: {len(names)}")
    for name in names[-5:]:
        print(f"  {name}")


def _common(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--remote", help="remote folder (default: gdrive:mystic-library)")
    parser.add_argument("--data", help="local data folder (default: LNCRAWL_DATA_PATH or .data)")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)

    status_parser = sub.add_parser("status", help="show the remote and data state")
    _common(status_parser)
    status_parser.set_defaults(func=status)

    pull_parser = sub.add_parser("pull", help="download and apply the latest zip")
    _common(pull_parser)
    pull_parser.add_argument(
        "--incoming",
        help="download folder (default: dist/rclone-incoming)",
    )
    pull_parser.add_argument("--download-only", action="store_true")
    pull_parser.add_argument("--force", action="store_true")
    pull_parser.add_argument("--backup", action=argparse.BooleanOptionalAction, default=True)
    pull_parser.set_defaults(func=pull)

    push_parser = sub.add_parser("push", help="pack data and upload the latest zip")
    _common(push_parser)
    push_parser.set_defaults(func=push)

    backup_parser = sub.add_parser("backup", help="pack data and upload a backup")
    _common(backup_parser)
    backup_parser.set_defaults(func=backup)

    args = parser.parse_args(argv)
    try:
        args.func(args)
    except (SyncError, data_bundle.BundleError, OSError, json.JSONDecodeError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
