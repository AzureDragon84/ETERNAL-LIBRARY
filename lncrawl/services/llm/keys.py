"""API-key store for the Gemini pool (notebook step 4).

Keys are grouped by GCP project, because a project is what a quota belongs to:
`KEY,projectA`, `NAME=KEY,projectA`, or a bare `KEY`. Only the auth-key form
Google issues today is accepted: `AQ.Ab…`. The old `AIza…` traffic keys are
retired, so the store counts them and the pool never sends one. A bare key gets
its own project (`p1`, `p2`, …), so several bare keys never collapse into one
quota unit. The file is JSON in the app data directory and is created with 0600
permissions. Nothing in this module logs a key.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import threading
from typing import Any, Dict, List, Optional

# Google AI Studio issues auth keys only, in the `AQ.Ab…` form. The old
# `AIza…` traffic keys are retired: they are counted, listed as retired and
# never used. Anything else (URLs, prose) is rejected as invalid.
KEY_RE = re.compile(r"^AQ\.[0-9A-Za-z_.\-]{20,}$")
LEGACY_RE = re.compile(r"^AIza[0-9A-Za-z_\-]{20,}$")
_NAME_RE = re.compile(r"[^A-Za-z0-9_.-]+")

# Project settings inject the Gemini pool as one comma-separated value. Keep the
# env import read-only: values are never copied into keys.json or logged.
ENV_KEY_VARS = ("GEMINI_KEYS", "GEMINI_API_KEY")


def env_entries() -> List[Dict[str, str]]:
    """Read valid keys from the deployment environment, without persisting them."""
    raw = ""
    for name in ENV_KEY_VARS:
        value = (os.environ.get(name) or "").strip()
        if value:
            raw = value
            break
    entries: List[Dict[str, str]] = []
    seen = set()
    for index, part in enumerate(raw.split(","), start=1):
        key = part.strip()
        if not key or not KEY_RE.fullmatch(key) or key in seen:
            continue
        seen.add(key)
        name = f"env{index}"
        entries.append({"name": name, "key": key, "project": name})
    return entries


def mask(key: str) -> str:
    if len(key) <= 12:
        return "*" * len(key)
    return f"{key[:6]}…{key[-4:]}"


def parse_until(value: Any) -> Optional[datetime]:
    """Read a stored pause deadline, or None when it is unset or invalid."""
    text = str(value or "").strip()
    if not text:
        return None
    try:
        moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc)


def until_epoch(value: Any) -> float:
    """Epoch seconds of a stored pause deadline; 0 when the key is not paused."""
    moment = parse_until(value)
    return moment.timestamp() if moment else 0.0


def parse_key_lines(text: str) -> Dict[str, Any]:
    """Read the step-4 formats. Returns added entries plus skip counters."""
    entries: List[Dict[str, str]] = []
    duplicates = 0
    invalid = 0
    retired = 0
    seen = set()
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        name = ""
        if "=" in line:
            name, line = line.split("=", 1)
            name = name.strip()
        key, _, label = line.partition(",")
        key, label = key.strip(), label.strip()
        if LEGACY_RE.fullmatch(key):
            retired += 1
            continue
        if len(key) < 20 or not KEY_RE.fullmatch(key):
            invalid += 1
            continue
        if key in seen:
            duplicates += 1
            continue
        seen.add(key)
        # Name and project defaults are assigned in `add_text`, where the
        # existing store is known and uniqueness can be enforced.
        entries.append({"name": name, "key": key, "project": label})
    return {
        "added": entries,
        "duplicates": duplicates,
        "invalid": invalid,
        "retired": retired,
    }


def unique_name(name: str, taken: set) -> str:
    base = _NAME_RE.sub("_", name).strip("_") or "key"
    candidate, number = base, 2
    while candidate in taken:
        candidate = f"{base}{number}"
        number += 1
    return candidate


class KeyStore:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.RLock()

    # ------------------------------------------------------------------ #
    def _env(self) -> List[Dict[str, str]]:
        return env_entries()

    def _all(self) -> List[Dict[str, str]]:
        """Environment entries first, then file entries with duplicate keys skipped."""
        entries: List[Dict[str, str]] = []
        seen = set()
        for item in self._env() + self._load():
            key = item.get("key")
            if not key or key in seen or not KEY_RE.fullmatch(key):
                continue
            seen.add(key)
            entries.append(item)
        return entries

    def _load(self) -> List[Dict[str, str]]:
        if not self.path.is_file():
            return []
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            return []
        raw = data.get("keys", []) if isinstance(data, dict) else data
        entries = []
        for item in raw if isinstance(raw, list) else []:
            if isinstance(item, dict) and item.get("key"):
                name = str(item.get("name") or f"key{len(entries) + 1}")
                entries.append(
                    {
                        "name": name,
                        "key": str(item["key"]),
                        "project": str(item.get("project") or name),
                        "disabled_until": str(item.get("disabled_until") or ""),
                        "note": str(item.get("note") or ""),
                    }
                )
        return entries

    def _retired(self) -> List[Dict[str, str]]:
        """Stored entries in the old `AIza…` form; shown, never used."""
        return [
            item
            for item in self._load()
            if not KEY_RE.fullmatch(str(item.get("key") or ""))
        ]

    def _save(self, entries: List[Dict[str, str]]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps({"keys": entries}, indent=2), encoding="utf-8")
        os.chmod(tmp, 0o600)
        os.replace(tmp, self.path)
        try:
            os.chmod(self.path, 0o600)
        except OSError:
            pass

    # ------------------------------------------------------------------ #
    def raw(self) -> List[Dict[str, str]]:
        """Full entries, keys included. Only the pool should call this."""
        with self._lock:
            return self._all()

    def list(self) -> List[Dict[str, Any]]:
        """Masked entries for the API and the dashboard.

        A retired `AIza…` key stays in the list with `retired` set, so the
        dashboard shows why the pool ignores it.
        """
        with self._lock:
            env_names = {item["name"] for item in self._env()}
            entries = [(item, False) for item in self._all()]
            entries += [(item, True) for item in self._retired()]
        return [
            {
                "name": item["name"],
                "project": item["project"],
                "key": mask(item["key"]),
                "source": "env" if item["name"] in env_names else "file",
                "disabled_until": item.get("disabled_until") or "",
                "note": item.get("note") or "",
                "retired": retired,
            }
            for item, retired in entries
        ]

    def find(self, name: str) -> Optional[Dict[str, str]]:
        with self._lock:
            for item in self._all():
                if item["name"] == name:
                    return dict(item)
        return None

    def add_text(self, text: str) -> Dict[str, Any]:
        parsed = parse_key_lines(text)
        with self._lock:
            entries = self._load()
            known_keys = {item["key"] for item in self._all()}
            known_names = {item["name"] for item in self._all()}
            added: List[str] = []
            duplicates = int(parsed["duplicates"])
            taken_projects = {item.get("project") for item in entries if item.get("project")}
            next_project = 1

            def default_project() -> str:
                nonlocal next_project
                while f"p{next_project}" in taken_projects:
                    next_project += 1
                chosen = f"p{next_project}"
                taken_projects.add(chosen)
                next_project += 1
                return chosen

            for item in parsed["added"]:
                if item["key"] in known_keys:
                    duplicates += 1
                    continue
                item = dict(item)
                item["name"] = unique_name(
                    item.get("name") or f"key{len(entries) + 1}", known_names
                )
                item["project"] = (item.get("project") or "").strip() or default_project()
                known_names.add(item["name"])
                known_keys.add(item["key"])
                entries.append(item)
                added.append(item["name"])
            if added:
                self._save(entries)
            total = len(self._all())
        return {
            "added": added,
            "duplicates": duplicates,
            "invalid": parsed["invalid"],
            "retired": parsed["retired"],
            "total": total,
        }

    def disable_project(self, project: str, until: datetime, note: str = "") -> List[str]:
        """Pause every stored key of a project until `until`; returns the names.

        A project with a zero per-region quota refuses every request, so a pause
        saves the retries. The pause is kept in the file so a restart and the
        dashboard see it too.
        """
        stamp = until.astimezone(timezone.utc).isoformat(timespec="seconds")
        with self._lock:
            entries = self._load()
            paused: List[str] = []
            for item in entries:
                if item.get("project") != project:
                    continue
                item["disabled_until"] = stamp
                item["note"] = note
                paused.append(item["name"])
            if paused:
                self._save(entries)
            return paused

    def enable_due(self, now: Optional[datetime] = None) -> List[str]:
        """Clear the pause of every key whose deadline has passed."""
        moment = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
        with self._lock:
            entries = self._load()
            resumed: List[str] = []
            for item in entries:
                until = parse_until(item.get("disabled_until"))
                if until is None or until > moment:
                    continue
                item["disabled_until"] = ""
                item["note"] = ""
                resumed.append(item["name"])
            if resumed:
                self._save(entries)
            return resumed

    def remove(self, name: str) -> bool:
        with self._lock:
            entries = self._load()
            kept = [item for item in entries if item["name"] != name]
            if len(kept) == len(entries):
                return False
            self._save(kept)
            return True

    def projects(self) -> Dict[str, List[str]]:
        """Project -> key names, for the pool summary."""
        with self._lock:
            groups: Dict[str, List[str]] = {}
            for item in self._all():
                groups.setdefault(item["project"], []).append(item["name"])
            return groups
