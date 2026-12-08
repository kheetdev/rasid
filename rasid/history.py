# Copyright (c) 2026 kheetdev. All rights reserved.
# Licensed under the PolyForm Strict License 1.0.0. See LICENSE.

"""Saved runs and change detection.

A run records which profiles existed, so the next run for the same handle can
say what appeared or disappeared in between. Files are small JSON documents
under ~/.rasid/history, one per module and target.
"""

import json
import os
import time

from .config import history_dir
from .util import safe_filename


class History:
    """Reads and writes the per-target record used for comparisons."""

    def __init__(self, directory=None, enabled=True):
        self.directory = directory or history_dir()
        self.enabled = bool(enabled)

    def _path(self, module, target):
        name = safe_filename("%s_%s" % (module, target), fallback="record")
        return os.path.join(self.directory, name + ".json")

    def load(self, module, target):
        if not self.enabled:
            return None
        try:
            with open(self._path(module, target), "r", encoding="utf-8") as handle:
                data = json.load(handle)
        except (OSError, ValueError):
            return None
        return data if isinstance(data, dict) else None

    def save(self, module, target, entries, extra=None):
        if not self.enabled:
            return None
        os.makedirs(self.directory, exist_ok=True)
        payload = {
            "module": module,
            "target": target,
            "saved_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "entries": entries,
        }
        if extra:
            payload.update(extra)
        path = self._path(module, target)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2, ensure_ascii=False)
            handle.write("\n")
        os.replace(tmp, path)
        return path

    def diff(self, module, target, entries):
        """Compare this run with the stored one.

        Returns dict with new, gone, changed site names and the previous time.
        """
        result = {"previous_at": "", "new": [], "gone": [], "changed": [], "first_run": True}
        previous = self.load(module, target)
        if not previous:
            return result
        result["first_run"] = False
        result["previous_at"] = previous.get("saved_at", "")
        before = previous.get("entries") or {}
        if not isinstance(before, dict):
            before = {}

        for name, item in entries.items():
            if name not in before:
                result["new"].append(name)
                continue
            old = before.get(name) or {}
            for field in ("display_name", "followers", "state", "url"):
                if old.get(field) != (item or {}).get(field):
                    result["changed"].append(name)
                    break
        for name in before:
            if name not in entries:
                result["gone"].append(name)
        return result


def entries_from_username_module(module):
    """Flatten found profiles into the map stored in history."""
    entries = {}
    for row in module.get("results", []):
        if row.get("status") != "found":
            continue
        profile = row.get("profile") or {}
        entries[row["site"]] = {
            "url": row.get("url", ""),
            "display_name": profile.get("display_name", ""),
            "followers": profile.get("followers"),
            "state": profile.get("state", ""),
        }
    return entries
