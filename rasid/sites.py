# Copyright (c) 2026 kheetdev. All rights reserved.
# Licensed under the PolyForm Strict License 1.0.0. See LICENSE.

"""The site database: loading, validation and updates.

The list of sites lives in data/sites.json so it can be edited or replaced
without touching code. Every entry says how to recognise a missing profile:

    check = "status"   a 2xx answer means the profile exists
    check = "text"     the page is always 200, so a marker decides

An entry may set `not_found_body` (text that means "no such user") or
`expect_body` (text that only exists for a real profile).
"""

import json
import os
import urllib.parse

DEFAULT_UPDATE_URL = "https://raw.githubusercontent.com/kheetdev/rasid/main/data/sites.json"

CATEGORIES = (
    "developer", "social", "creative", "gaming", "music", "video",
    "writing", "community", "education", "business", "shopping", "other",
)

CHECKS = ("status", "text")


class SiteError(Exception):
    """Raised when the database is missing or unusable."""


class Site:
    """One site entry."""

    __slots__ = ("name", "category", "url", "check", "not_found_body",
                 "expect_body", "profile", "waf", "note", "enabled")

    def __init__(self, data):
        self.name = str(data.get("name", "")).strip()
        self.category = str(data.get("category", "other")).strip().lower()
        self.url = str(data.get("url", "")).strip()
        self.check = str(data.get("check", "status")).strip().lower()
        self.not_found_body = str(data.get("not_found_body", "") or "")
        self.expect_body = str(data.get("expect_body", "") or "")
        self.profile = str(data.get("profile", "") or "")
        self.waf = bool(data.get("waf", False))
        self.note = str(data.get("note", "") or "")
        self.enabled = bool(data.get("enabled", True))

    def link(self, username):
        """The page a person should open."""
        template = self.profile or self.url
        return _fill(template, username)

    def check_link(self, username):
        """The URL actually requested during a run."""
        return _fill(self.url, username)

    def to_dict(self):
        data = {
            "name": self.name,
            "category": self.category,
            "url": self.url,
            "check": self.check,
        }
        if self.not_found_body:
            data["not_found_body"] = self.not_found_body
        if self.expect_body:
            data["expect_body"] = self.expect_body
        if self.profile:
            data["profile"] = self.profile
        if self.waf:
            data["waf"] = True
        if self.note:
            data["note"] = self.note
        if not self.enabled:
            data["enabled"] = False
        return data

    def __repr__(self):
        return "<Site %s>" % self.name


def _fill(template, username):
    if "{username}" in template:
        return template.replace("{username}", username)
    if "{u}" in template:
        return template.replace("{u}", username)
    return template


class SiteDatabase:
    """An ordered collection of sites plus its metadata."""

    def __init__(self, sites, version=1, updated="", source=""):
        self.sites = list(sites)
        self.version = version
        self.updated = updated
        self.source = source

    # -- loading -------------------------------------------------------------
    @classmethod
    def load(cls, path):
        if not path or not os.path.isfile(path):
            raise SiteError("site database not found: %s" % path)
        try:
            with open(path, "r", encoding="utf-8") as handle:
                data = json.load(handle)
        except (OSError, ValueError) as exc:
            raise SiteError("cannot read site database: %s" % exc)
        return cls.from_data(data, source=path)

    @classmethod
    def from_data(cls, data, source=""):
        if not isinstance(data, dict):
            raise SiteError("site database must be a JSON object")
        raw_sites = data.get("sites")
        if not isinstance(raw_sites, list) or not raw_sites:
            raise SiteError("site database has no sites")
        sites = []
        for item in raw_sites:
            if isinstance(item, dict) and item.get("name"):
                sites.append(Site(item))
        if not sites:
            raise SiteError("site database has no usable entries")
        return cls(sites, int(data.get("version", 1) or 1),
                   str(data.get("updated", "") or ""), source)

    # -- inspection ----------------------------------------------------------
    def __len__(self):
        return len(self.sites)

    def __iter__(self):
        return iter(self.sites)

    def categories(self):
        present = {site.category for site in self.sites}
        return [name for name in CATEGORIES if name in present]

    def select(self, categories=None, names=None, include_waf=True):
        """Filter by category and by name, preserving database order."""
        wanted_categories = {c.lower() for c in categories or ()}
        wanted_names = {n.lower() for n in names or ()}
        chosen = []
        for site in self.sites:
            if not site.enabled:
                continue
            if not include_waf and site.waf:
                continue
            if wanted_categories and site.category not in wanted_categories:
                continue
            if wanted_names and site.name.lower() not in wanted_names:
                continue
            chosen.append(site)
        return chosen

    def get(self, name):
        for site in self.sites:
            if site.name.lower() == str(name).lower():
                return site
        return None

    # -- validation ----------------------------------------------------------
    def validate(self):
        """Return a list of problems. An empty list means the file is usable."""
        problems = []
        seen = set()
        for site in self.sites:
            label = site.name or "<unnamed>"
            if not site.name:
                problems.append("entry without a name")
                continue
            if site.name.lower() in seen:
                problems.append("duplicate name: %s" % label)
            seen.add(site.name.lower())
            parsed = urllib.parse.urlsplit(_fill(site.url, "probe"))
            if parsed.scheme not in ("http", "https"):
                problems.append("%s: url must be http or https" % label)
            if "{username}" not in site.url and "{u}" not in site.url:
                problems.append("%s: url has no {username} placeholder" % label)
            if site.check not in CHECKS:
                problems.append("%s: unknown check type %r" % (label, site.check))
            if site.check == "text" and not (site.not_found_body or site.expect_body):
                problems.append("%s: text check needs a marker" % label)
            if site.category not in CATEGORIES:
                problems.append("%s: unknown category %r" % (label, site.category))
        return problems

    # -- writing -------------------------------------------------------------
    def to_data(self):
        return {
            "version": self.version,
            "updated": self.updated,
            "sites": [site.to_dict() for site in self.sites],
        }

    def save(self, path):
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as handle:
            json.dump(self.to_data(), handle, indent=2, ensure_ascii=False)
            handle.write("\n")
        os.replace(tmp, path)
        return path


def update_database(http, source, target_path, minimum=5):
    """Replace the local database from a URL or a local file.

    Returns (database, backup_path). Raises SiteError when the incoming data
    is unusable, in which case the local file is left untouched.
    """
    source = (source or DEFAULT_UPDATE_URL).strip()
    if source.startswith("http://") or source.startswith("https://"):
        response = http.get(source)
        if not response.ok:
            raise SiteError("download failed: %s" % (response.error or response.status))
        try:
            data = json.loads(response.body)
        except ValueError as exc:
            raise SiteError("downloaded file is not JSON: %s" % exc)
    else:
        path = os.path.expanduser(source)
        if not os.path.isfile(path):
            raise SiteError("file not found: %s" % path)
        try:
            with open(path, "r", encoding="utf-8") as handle:
                data = json.load(handle)
        except (OSError, ValueError) as exc:
            raise SiteError("cannot read file: %s" % exc)

    database = SiteDatabase.from_data(data, source=source)
    if len(database) < minimum:
        raise SiteError("incoming database has only %d sites" % len(database))
    problems = database.validate()
    if problems:
        raise SiteError("incoming database is invalid: %s" % problems[0])

    backup = ""
    if os.path.isfile(target_path):
        backup = target_path + ".bak"
        try:
            with open(target_path, "r", encoding="utf-8") as src:
                payload = src.read()
            with open(backup, "w", encoding="utf-8") as dst:
                dst.write(payload)
        except OSError:
            backup = ""
    database.save(target_path)
    return database, backup
