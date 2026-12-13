#!/usr/bin/env python3
"""Pack, verify and unpack a consistent snapshot of the app data folder.

The data folder holds the SQLite database, config, novels, and scraper pacing.
A bundle is a zip with `manifest.json`. The manifest records the SHA-256 of
every file, the row counts, and the app version. Unpack verifies all hashes and
runs SQLite's integrity check before it replaces anything.

Run from the project root:

    python scripts/data_bundle.py pack --data .data --out dist/data/data-initial.zip
    python scripts/data_bundle.py verify dist/data/data-initial.zip
    python scripts/data_bundle.py unpack dist/data/data-initial.zip --data .data

The Colab notebook uses `unpack-latest` against the mounted Drive folder.
Standard library only.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import sqlite3
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
FORMAT = "lncrawl-data"
FORMAT_VERSION = 1
MANIFEST_NAME = "manifest.json"
DB_NAME = "sqlite.db"
CONFIG_NAME = "config.json"
INCLUDE_DIRS = ("novels", "scraper", "llm")
EXCLUDED_DIRS = {"__pycache__", "logs", "tmp", "rate-probe"}
EXCLUDED_PREFIXES = ("sqlite.db.", "config.json.", "server-", "server.")
EXCLUDED_SUFFIXES = (".pid", ".tmp", ".part")
SECRET_PATHS = (
    ("app", "admin_password"),
    ("app", "openai_api_key"),
    ("database", "url"),
    ("server", "token_secret"),
    ("mail", "imap_password"),
    ("mail", "smtp_password"),
)
SECRET_KEYS = {
    "admin_password",
    "openai_api_key",
    "token_secret",
    "imap_password",
    "smtp_password",
}
CHUNK = 1024 * 1024


class BundleError(RuntimeError):
    """A bundle is invalid or cannot be applied."""


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")


def _app_version() -> str:
    version = ROOT / "lncrawl" / "VERSION"
    return version.read_text(encoding="utf-8").strip() if version.is_file() else "unknown"


def _default_data() -> Path:
    return Path(os.getenv("LNCRAWL_DATA_PATH") or ROOT / ".data").expanduser()


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(CHUNK), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _integrity_check(db_path: Path) -> None:
    connection = sqlite3.connect(str(db_path))
    try:
        rows = connection.execute("PRAGMA integrity_check").fetchall()
    finally:
        connection.close()
    if rows != [("ok",)]:
        detail = "; ".join(str(row[0]) for row in rows[:5])
        raise BundleError(f"SQLite integrity check failed: {detail}")


def _counts(db_path: Path) -> dict[str, int]:
    connection = sqlite3.connect(str(db_path))
    try:
        tables = [
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master "
                "WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
            )
        ]
        counts: dict[str, int] = {}
        for table in tables:
            escaped = table.replace('"', '""')
            row = connection.execute(f'SELECT COUNT(*) FROM "{escaped}"').fetchone()
            counts[table] = int(row[0]) if row else 0
        return counts
    finally:
        connection.close()


def _snapshot_db(source: Path, target: Path) -> None:
    """Copy a live SQLite database through the backup API, not a file copy."""
    src = sqlite3.connect(str(source), timeout=30)
    dst = sqlite3.connect(str(target))
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    _integrity_check(target)


def _safe_zip_path(name: str) -> Path:
    if not name or name.startswith(("/", "\\")) or "\\" in name or ":" in name:
        raise BundleError(f"unsafe bundle path: {name!r}")
    pure = PurePosixPath(name)
    if pure.is_absolute() or any(part in ("", ".", "..") for part in pure.parts):
        raise BundleError(f"unsafe bundle path: {name!r}")
    return Path(*pure.parts)


def _is_excluded(relative: Path) -> bool:
    if any(part in EXCLUDED_DIRS for part in relative.parts[:-1]):
        return True
    name = relative.name
    if relative.parts[0] == "llm" and name.startswith("keys.json"):
        return True
    if name.startswith(EXCLUDED_PREFIXES) or name.endswith(EXCLUDED_SUFFIXES):
        return True
    return False


def _iter_data_files(data_dir: Path) -> list[tuple[str, Path]]:
    files: list[tuple[str, Path]] = []
    for folder_name in INCLUDE_DIRS:
        folder = data_dir / folder_name
        if not folder.is_dir():
            continue
        for path in sorted(folder.rglob("*")):
            if not path.is_file() or path.is_symlink():
                continue
            relative = path.relative_to(data_dir)
            if _is_excluded(relative):
                continue
            files.append((relative.as_posix(), path))
    return files


def _load_config(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise BundleError(f"cannot read {path.name}: {error}") from None
    if not isinstance(data, dict):
        raise BundleError(f"{path.name} must contain a JSON object")
    return data


def _redact_config(value: object, parent: str | None = None) -> object:
    if isinstance(value, dict):
        result: dict = {}
        for key, item in value.items():
            if key in SECRET_KEYS or (key == "url" and parent == "database"):
                continue
            result[key] = _redact_config(item, key)
        return result
    if isinstance(value, list):
        return [_redact_config(item, parent) for item in value]
    return value


def _get_path(data: dict, path: tuple[str, ...]) -> object:
    current: object = data
    for key in path:
        if not isinstance(current, dict) or key not in current:
            return None
        current = current[key]
    return current


def _set_path(data: dict, path: tuple[str, ...], value: object) -> None:
    current = data
    for key in path[:-1]:
        child = current.get(key)
        if not isinstance(child, dict):
            child = {}
            current[key] = child
        current = child
    current[path[-1]] = value


def _preserve_local_secrets(incoming: dict, local_path: Path) -> None:
    if not local_path.is_file():
        return
    try:
        local = _load_config(local_path)
    except BundleError as error:
        print(
            f"warning: cannot read {local_path.name}: {error}; local secrets were not kept",
            file=sys.stderr,
        )
        return
    for path in SECRET_PATHS:
        value = _get_path(local, path)
        if value not in (None, ""):
            _set_path(incoming, path, value)


def _read_manifest(archive: zipfile.ZipFile) -> dict:
    try:
        raw = archive.read(MANIFEST_NAME)
    except KeyError:
        raise BundleError("manifest.json is missing from the bundle") from None
    try:
        manifest = json.loads(raw)
    except json.JSONDecodeError as error:
        raise BundleError(f"manifest.json is not valid JSON: {error}") from None
    if not isinstance(manifest, dict):
        raise BundleError("manifest.json must be an object")
    if manifest.get("format") != FORMAT:
        raise BundleError(f"unknown bundle format: {manifest.get('format')!r}")
    if manifest.get("format_version") != FORMAT_VERSION:
        raise BundleError(
            f"unsupported bundle version: {manifest.get('format_version')!r}"
        )
    return manifest


def _verify_files(archive: zipfile.ZipFile, manifest: dict) -> dict[str, dict]:
    entries = manifest.get("files")
    if not isinstance(entries, list) or not entries:
        raise BundleError("manifest.json has no file list")
    seen: set[str] = set()
    by_name: dict[str, dict] = {}
    for item in entries:
        if not isinstance(item, dict):
            raise BundleError("manifest file entries must be objects")
        name = item.get("path")
        size = item.get("size")
        digest = item.get("sha256")
        if not isinstance(name, str) or not isinstance(size, int) or not isinstance(digest, str):
            raise BundleError("manifest file entries need path, size and sha256")
        if name.startswith("llm/keys.json"):
            raise BundleError("a data bundle must not contain llm/keys.json")
        _safe_zip_path(name)
        if name in seen:
            raise BundleError(f"duplicate file in manifest: {name}")
        seen.add(name)
        by_name[name] = item

    names = set(archive.namelist())
    extra = names - seen - {MANIFEST_NAME}
    if extra:
        raise BundleError(f"unexpected files in bundle: {', '.join(sorted(extra)[:5])}")

    for name, item in by_name.items():
        try:
            info = archive.getinfo(name)
        except KeyError:
            raise BundleError(f"manifest file is missing from the zip: {name}") from None
        if info.file_size != item["size"]:
            raise BundleError(f"size mismatch for {name}")
        digest = hashlib.sha256()
        with archive.open(info) as handle:
            for chunk in iter(lambda: handle.read(CHUNK), b""):
                digest.update(chunk)
        if digest.hexdigest() != item["sha256"]:
            raise BundleError(f"SHA-256 mismatch for {name}")
    return by_name


def _verify_archive(zip_path: Path) -> dict:
    if not zip_path.is_file():
        raise BundleError(f"bundle not found: {zip_path}")
    with zipfile.ZipFile(zip_path) as archive:
        manifest = _read_manifest(archive)
        by_name = _verify_files(archive, manifest)
        db_item = by_name.get(DB_NAME)
        if db_item is None:
            raise BundleError("the bundle has no sqlite.db")
        if manifest.get("sqlite_sha256") != db_item["sha256"]:
            raise BundleError("sqlite.db hash does not match the manifest")
        with tempfile.TemporaryDirectory(prefix="lncrawl-verify-") as folder:
            db_path = Path(folder) / DB_NAME
            with archive.open(DB_NAME) as source, db_path.open("wb") as target:
                shutil.copyfileobj(source, target)
            _integrity_check(db_path)
            counts = _counts(db_path)
        if manifest.get("counts") != counts:
            raise BundleError("row counts do not match the database")
    return manifest


def pack(data_dir: Path, out_path: Path | None = None) -> tuple[Path, dict]:
    data_dir = data_dir.expanduser().resolve()
    db_path = data_dir / DB_NAME
    if not db_path.is_file():
        raise BundleError(f"no {DB_NAME} in {data_dir}")
    out_path = (out_path or ROOT / "dist" / "data" / f"data-{_stamp()}.zip").resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="lncrawl-pack-") as folder:
        snapshot = Path(folder) / DB_NAME
        _snapshot_db(db_path, snapshot)
        db_digest = _sha256(snapshot)
        counts = _counts(snapshot)
        entries: list[tuple[str, Path]] = [(DB_NAME, snapshot)]
        config_path = data_dir / CONFIG_NAME
        if config_path.is_file():
            clean_config = _redact_config(_load_config(config_path))
            if not isinstance(clean_config, dict):
                raise BundleError(f"{CONFIG_NAME} must contain a JSON object")
            sanitized = Path(folder) / CONFIG_NAME
            sanitized.write_text(
                json.dumps(clean_config, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
            entries.append((CONFIG_NAME, sanitized))
        entries.extend(_iter_data_files(data_dir))
        manifest_files = []
        for name, source in entries:
            manifest_files.append(
                {
                    "path": name,
                    "size": source.stat().st_size,
                    "sha256": db_digest if name == DB_NAME else _sha256(source),
                }
            )
        manifest = {
            "format": FORMAT,
            "format_version": FORMAT_VERSION,
            "app_version": _app_version(),
            "created_at": _now(),
            "sqlite_sha256": db_digest,
            "counts": counts,
            "files": manifest_files,
        }

        temporary = out_path.with_name(f"{out_path.name}.tmp")
        try:
            with zipfile.ZipFile(temporary, "w", zipfile.ZIP_DEFLATED) as archive:
                archive.writestr(
                    MANIFEST_NAME,
                    json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
                )
                for name, source in entries:
                    archive.write(source, name)
            os.replace(temporary, out_path)
        finally:
            temporary.unlink(missing_ok=True)

    return out_path, manifest


def verify(zip_path: Path) -> dict:
    manifest = _verify_archive(zip_path)
    print(f"verified: {zip_path}")
    print(f"sha256: {_sha256(zip_path)}")
    print(f"app: {manifest.get('app_version')}")
    print(f"created: {manifest.get('created_at')}")
    print(f"files: {len(manifest.get('files', []))}")
    print(f"counts: {_format_counts(manifest.get('counts', {}))}")
    return manifest


def _newest_zip(directory: Path) -> Path:
    zips = sorted(
        (path for path in directory.glob("data-*.zip") if path.is_file()),
        key=lambda path: (path.stat().st_mtime, path.name),
    )
    if not zips:
        raise BundleError(f"no data-*.zip in {directory}")
    return zips[-1]


def latest(directory: Path) -> Path:
    directory = directory.expanduser().resolve()
    zip_path = _newest_zip(directory)
    manifest = _verify_archive(zip_path)
    payload = {
        "name": zip_path.name,
        "sha256": _sha256(zip_path),
        "created_at": manifest.get("created_at"),
        "app_version": manifest.get("app_version"),
        "counts": manifest.get("counts", {}),
        "size": zip_path.stat().st_size,
    }
    target = directory / "data-latest.json"
    temporary = target.with_name(f"{target.name}.tmp")
    temporary.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(temporary, target)
    print(f"latest: {target}")
    print(f"zip: {zip_path.name}")
    return target


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def _running_server(data_dir: Path) -> tuple[int, Path] | None:
    for pid_file in sorted(data_dir.glob("server*.pid")):
        try:
            pid = int(pid_file.read_text(encoding="utf-8").strip())
        except (OSError, ValueError):
            continue
        if pid > 0 and _pid_alive(pid):
            return pid, pid_file
    return None


def _backup_current(data_dir: Path) -> Path | None:
    present = [name for name in (DB_NAME, CONFIG_NAME) if (data_dir / name).is_file()]
    if not present:
        return None
    backup = data_dir / f"backup-{_stamp()}"
    suffix = 1
    while backup.exists():
        suffix += 1
        backup = data_dir / f"backup-{_stamp()}-{suffix}"
    backup.mkdir(parents=True)
    for name in present:
        if name == DB_NAME:
            _snapshot_db(data_dir / name, backup / name)
        else:
            shutil.copy2(data_dir / name, backup / name)
    return backup


def _extract(zip_path: Path, manifest: dict, staging: Path) -> None:
    with zipfile.ZipFile(zip_path) as archive:
        for item in manifest["files"]:
            relative = _safe_zip_path(item["path"])
            target = staging / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(item["path"]) as source, target.open("wb") as sink:
                shutil.copyfileobj(source, sink)


def _merge_tree(source: Path, target: Path) -> tuple[int, int]:
    added = 0
    updated = 0
    for path in sorted(source.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(source)
        destination = target / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        existed = destination.exists()
        shutil.copy2(path, destination)
        if existed:
            updated += 1
        else:
            added += 1
    return added, updated


def unpack(
    zip_path: Path,
    data_dir: Path,
    force: bool = False,
    backup: bool = True,
) -> dict:
    manifest = _verify_archive(zip_path)
    data_dir = data_dir.expanduser().resolve()
    running = _running_server(data_dir)
    if running and not force:
        pid, pid_file = running
        raise BundleError(
            f"the app server is running (pid {pid}, {pid_file.name}); stop it or pass --force"
        )
    if running:
        print(f"warning: replacing data while the app server is running (pid {running[0]})")

    data_dir.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".data-unpack-", dir=data_dir.parent))
    backup_dir = None
    try:
        _extract(zip_path, manifest, staging)
        _integrity_check(staging / DB_NAME)
        incoming_config = staging / CONFIG_NAME
        if incoming_config.is_file():
            config = _redact_config(_load_config(incoming_config))
            if not isinstance(config, dict):
                raise BundleError(f"{CONFIG_NAME} must contain a JSON object")
            _preserve_local_secrets(config, data_dir / CONFIG_NAME)
            incoming_config.write_text(
                json.dumps(config, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
        if backup:
            backup_dir = _backup_current(data_dir)
            if backup_dir:
                print(f"backup: {backup_dir}")
        # A WAL left by the last session belongs to the old database. SQLite replays
        # it without a check, so it would add or change rows in the restored file.
        for suffix in ("-wal", "-shm"):
            (data_dir / f"{DB_NAME}{suffix}").unlink(missing_ok=True)
        os.replace(staging / DB_NAME, data_dir / DB_NAME)
        if incoming_config.is_file():
            os.replace(incoming_config, data_dir / CONFIG_NAME)
        for folder_name in INCLUDE_DIRS:
            source = staging / folder_name
            if source.is_dir():
                added, updated = _merge_tree(source, data_dir / folder_name)
                print(f"{folder_name}: {added} added, {updated} updated, local-only files kept")
        _integrity_check(data_dir / DB_NAME)
        counts = _counts(data_dir / DB_NAME)
    finally:
        shutil.rmtree(staging, ignore_errors=True)

    print(f"unpacked: {zip_path}")
    print(f"data: {data_dir}")
    print(f"counts: {_format_counts(counts)}")
    return manifest


def unpack_latest(drive_dir: Path, data_dir: Path, force: bool = False, backup: bool = True) -> dict:
    drive_dir = drive_dir.expanduser().resolve()
    metadata = drive_dir / "data-latest.json"
    if metadata.is_file():
        try:
            payload = json.loads(metadata.read_text(encoding="utf-8"))
        except json.JSONDecodeError as error:
            raise BundleError(f"data-latest.json is not valid JSON: {error}") from None
        name = payload.get("name")
        if (
            not isinstance(name, str)
            or not name
            or "/" in name
            or "\\" in name
            or name in (".", "..")
        ):
            raise BundleError("data-latest.json must name a zip file, not a path")
        zip_path = drive_dir / name
        if not zip_path.is_file():
            raise BundleError(f"latest zip is missing: {zip_path}")
        expected = payload.get("sha256")
        if isinstance(expected, str) and expected and _sha256(zip_path) != expected:
            raise BundleError("latest zip does not match the SHA-256 in data-latest.json")
        return unpack(zip_path, data_dir, force=force, backup=backup)

    zip_path = _newest_zip(drive_dir)
    print(f"warning: no data-latest.json; using {zip_path.name}")
    return unpack(zip_path, data_dir, force=force, backup=backup)


def _format_counts(counts: dict[str, int]) -> str:
    wanted = ("novels", "volumes", "chapters", "chapter_summaries", "novel_glossaries")
    parts = [f"{name}={counts[name]}" for name in wanted if name in counts]
    return ", ".join(parts) if parts else "no tables"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)

    pack_parser = sub.add_parser("pack", help="create a data zip from the data folder")
    pack_parser.add_argument("--data", type=Path, default=_default_data())
    pack_parser.add_argument("--out", type=Path)

    verify_parser = sub.add_parser("verify", help="check the manifest, hashes and database")
    verify_parser.add_argument("zip", type=Path)

    latest_parser = sub.add_parser("latest", help="write data-latest.json for the newest zip")
    latest_parser.add_argument("--dir", type=Path, required=True)

    unpack_parser = sub.add_parser("unpack", help="verify and apply a data zip")
    unpack_parser.add_argument("zip", type=Path)
    unpack_parser.add_argument("--data", type=Path, default=_default_data())
    unpack_parser.add_argument("--force", action="store_true")
    unpack_parser.add_argument("--backup", dest="backup", action="store_true", default=True)
    unpack_parser.add_argument("--no-backup", dest="backup", action="store_false")

    latest_unpack = sub.add_parser("unpack-latest", help="apply the zip named by data-latest.json")
    latest_unpack.add_argument("--drive", type=Path, required=True)
    latest_unpack.add_argument("--data", type=Path, default=_default_data())
    latest_unpack.add_argument("--force", action="store_true")
    latest_unpack.add_argument("--backup", dest="backup", action="store_true", default=True)
    latest_unpack.add_argument("--no-backup", dest="backup", action="store_false")

    args = parser.parse_args(argv)
    try:
        if args.command == "pack":
            out_path, manifest = pack(args.data, args.out)
            print(f"packed: {out_path}")
            print(f"size: {out_path.stat().st_size / (1024 * 1024):.2f} MiB")
            print(f"sha256: {_sha256(out_path)}")
            print(f"app: {manifest['app_version']}")
            print(f"files: {len(manifest['files'])}")
            print(f"counts: {_format_counts(manifest['counts'])}")
        elif args.command == "verify":
            verify(args.zip)
        elif args.command == "latest":
            latest(args.dir)
        elif args.command == "unpack":
            unpack(args.zip, args.data, force=args.force, backup=args.backup)
        elif args.command == "unpack-latest":
            unpack_latest(
                args.drive,
                args.data,
                force=args.force,
                backup=args.backup,
            )
        else:
            parser.error(f"unknown command: {args.command}")
    except (BundleError, OSError, zipfile.BadZipFile) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
