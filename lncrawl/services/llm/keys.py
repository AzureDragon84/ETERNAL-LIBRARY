"""API-key store for the Gemini pool (notebook step 4).

Keys are grouped by GCP project, because a project is what a quota belongs to:
`KEY,projectA`, `NAME=KEY,projectA`, or a bare `KEY`. Both key formats are
accepted: classic `AIza…` keys and the new `AQ.…` keys. A bare key gets its own
project (`p1`, `p2`, …), so several bare keys never collapse into one quota
unit. The file is JSON in the app data directory and is created with 0600
permissions. Nothing in this module logs a key.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import threading
from typing import Any, Dict, List, Optional

# `AIza` keys are alphanumeric; `AQ.` keys contain dots after the prefix.
# Anything else (URLs, prose) is rejected before it reaches the store.
KEY_RE = re.compile(r"^(?:AIza[0-9A-Za-z_\-]{20,}|AQ\.[0-9A-Za-z_.\-]{20,})$")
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


def parse_key_lines(text: str) -> Dict[str, Any]:
    """Read the step-4 formats. Returns added entries plus skip counters."""
    entries: List[Dict[str, str]] = []
    duplicates = 0
    invalid = 0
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
    return {"added": entries, "duplicates": duplicates, "invalid": invalid}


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
            if not key or key in seen:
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
                    }
                )
        return entries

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
        """Masked entries for the API and the dashboard."""
        with self._lock:
            env_names = {item["name"] for item in self._env()}
            entries = self._all()
        return [
            {
                "name": item["name"],
                "project": item["project"],
                "key": mask(item["key"]),
                "source": "env" if item["name"] in env_names else "file",
            }
            for item in entries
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
            "total": total,
        }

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
