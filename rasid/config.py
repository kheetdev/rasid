# Copyright (c) 2026 kheetdev. All rights reserved.
# Licensed under the PolyForm Strict License 1.0.0. See LICENSE.

"""Settings, paths and defaults.

Settings live in a single JSON file under the user's home directory. Nothing
in this file is required for the tool to run: every value has a default.
"""

import copy
import json
import os

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)

DEFAULTS = {
    "lang": "ar",
    "accent": "green",
    "threads": 12,
    "timeout": 10.0,
    "retries": 1,
    "host_delay": 0.7,
    "user_agent": DEFAULT_USER_AGENT,
    "proxy": "",
    "variants": False,
    "max_variants": 40,
    "history": True,
    "hibp_key": "",
    "report_dir": "",
    "sites_file": "",
    "shaping": "auto",
}

APP_DIR_NAME = ".rasid"
CONFIG_NAME = "config.json"


def home_dir():
    """Directory holding settings, history and default reports."""
    return os.path.join(os.path.expanduser("~"), APP_DIR_NAME)


def config_path():
    return os.path.join(home_dir(), CONFIG_NAME)


def history_dir():
    return os.path.join(home_dir(), "history")


def default_report_dir():
    """Reports go next to the working directory when it is writable."""
    here = os.path.join(os.getcwd(), "reports")
    try:
        os.makedirs(here, exist_ok=True)
        probe = os.path.join(here, ".write-test")
        with open(probe, "w", encoding="utf-8") as fh:
            fh.write("ok")
        os.remove(probe)
        return here
    except OSError:
        fallback = os.path.join(home_dir(), "reports")
        os.makedirs(fallback, exist_ok=True)
        return fallback


def package_dir():
    return os.path.dirname(os.path.abspath(__file__))


def repo_root():
    return os.path.dirname(package_dir())


def default_sites_file():
    """Locate data/sites.json for a source checkout or an installed copy."""
    candidates = [
        os.path.join(repo_root(), "data", "sites.json"),
        os.path.join(package_dir(), "data", "sites.json"),
        os.path.join(os.getcwd(), "data", "sites.json"),
    ]
    for path in candidates:
        if os.path.isfile(path):
            return path
    return candidates[0]


class Config:
    """Settings loaded from disk, with defaults for anything missing."""

    def __init__(self, values=None):
        self.values = copy.deepcopy(DEFAULTS)
        if values:
            self.update(values)

    # -- mapping style access -------------------------------------------------
    def __getitem__(self, key):
        return self.values.get(key, DEFAULTS.get(key))

    def __setitem__(self, key, value):
        self.values[key] = value

    def get(self, key, default=None):
        value = self.values.get(key, DEFAULTS.get(key, default))
        return default if value is None else value

    def update(self, mapping):
        for key, value in dict(mapping).items():
            if key in DEFAULTS:
                self.values[key] = value

    def as_dict(self):
        return dict(self.values)

    # -- persistence ---------------------------------------------------------
    @classmethod
    def load(cls, path=None):
        path = path or config_path()
        values = {}
        try:
            with open(path, "r", encoding="utf-8") as fh:
                loaded = json.load(fh)
            if isinstance(loaded, dict):
                values = loaded
        except (OSError, ValueError):
            values = {}
        return cls(values)

    def save(self, path=None):
        path = path or config_path()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(self.values, fh, indent=2, ensure_ascii=False, sort_keys=True)
            fh.write("\n")
        os.replace(tmp, path)
        return path

    # -- typed helpers -------------------------------------------------------
    def report_dir(self):
        configured = self.get("report_dir")
        if configured:
            os.makedirs(configured, exist_ok=True)
            return configured
        return default_report_dir()

    def sites_file(self):
        configured = self.get("sites_file")
        if configured:
            return configured
        return default_sites_file()

    def hibp_key(self):
        """Key from the environment wins over the stored value."""
        return (os.environ.get("RASID_HIBP_KEY") or self.get("hibp_key") or "").strip()

    def proxy(self):
        return (os.environ.get("RASID_PROXY") or self.get("proxy") or "").strip()

    def workers(self):
        try:
            return max(1, min(64, int(self.get("threads"))))
        except (TypeError, ValueError):
            return DEFAULTS["threads"]

    def timeout(self):
        try:
            return max(2.0, min(120.0, float(self.get("timeout"))))
        except (TypeError, ValueError):
            return DEFAULTS["timeout"]

    def retries(self):
        try:
            return max(0, min(5, int(self.get("retries"))))
        except (TypeError, ValueError):
            return DEFAULTS["retries"]

    def host_delay(self):
        try:
            return max(0.0, min(10.0, float(self.get("host_delay"))))
        except (TypeError, ValueError):
            return DEFAULTS["host_delay"]

    def max_variants(self):
        try:
            return max(0, min(500, int(self.get("max_variants"))))
        except (TypeError, ValueError):
            return DEFAULTS["max_variants"]
