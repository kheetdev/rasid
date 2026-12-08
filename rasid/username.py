# Copyright (c) 2026 kheetdev. All rights reserved.
# Licensed under the PolyForm Strict License 1.0.0. See LICENSE.

"""Username search: check a handle across the site database.

Each site is asked once per handle with a single plain GET. The answer is
classified as found, missing, blocked or error, and for a found profile the
public fields are read from the page itself: display name, bio, avatar and
follower counts when the page exposes them.
"""

import re
import threading
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed
from html.parser import HTMLParser

from . import variants as variants_module

FOLLOWER_PATTERNS = (
    r"([\d][\d.,]{0,9}[KkMmBb]?)\s+[Ff]ollowers?\b",
    r"\b([\d][\d.,]{0,9}[KkMmBb]?)\s*(?<![\u0621-\u064a])متابع(?:ة|ون|ين)?(?![\u0621-\u064a])",
    r"([\d][\d.,]{0,9}[KkMmBb]?)\s+[Ss]ubscribers?\b",
    r"\b([\d][\d.,]{0,9}[KkMmBb]?)\s*(?<![\u0621-\u064a])مشترك(?:ين)?(?![\u0621-\u064a])",
)

FOLLOWING_PATTERNS = (
    r"([\d][\d.,]{0,9}[KkMmBb]?)\s+[Ff]ollowing\b",
    r"\b([\d][\d.,]{0,9}[KkMmBb]?)\s*(?<![\u0621-\u064a])يتابع(?![\u0621-\u064a])",
)

POST_PATTERNS = (
    r"([\d][\d.,]{0,9}[KkMmBb]?)\s+(?:[Pp]osts|publications|repositories|repos)\b",
    r"\b([\d][\d.,]{0,9}[KkMmBb]?)\s*(?<![\u0621-\u064a])(?:منشور|منشورات|مستودع)(?![\u0621-\u064a])",
)

NAME_PREFIXES = ("profile:", "user:", "profil:", "account:", "الملف الشخصي:", "حساب:")

# Page titles that describe the interface rather than a person.
GENERIC_NAMES = {
    "sign up", "signup", "log in", "login", "sign in", "signin", "home",
    "profile", "error", "404", "not found", "page not found", "untitled",
    "index", "welcome", "loading", "just a moment",
}

PRIVATE_MARKERS = (
    "this account is private",
    "account is private",
    "private profile",
    "حساب خاص",
    "هذا الحساب خاص",
    "حساب مغلق",
)

SUSPENDED_MARKERS = (
    "account suspended",
    "account has been suspended",
    "this account doesn't exist",
    "this account does not exist",
    "user not found",
    "تم إيقاف الحساب",
    "حساب موقوف",
    "الحساب غير متاح",
)

_TITLE_SPLIT = re.compile(r"\s+[|\u00b7\u2022\-\u2013\u2014]\s+|\s+::\s+|\s+/\s+|(?<=[^\s])/(?=[A-Za-z])")


class PageScan(HTMLParser):
    """Collect the parts of a page worth reading: meta tags, title, headings."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.meta = {}
        self.title = ""
        self.headings = []
        self.jsonld = []
        self.text_parts = []
        self._in_title = False
        self._in_ld = False
        self._ld_buffer = []
        self._skip = 0
        self._heading = None

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag == "meta":
            key = (attributes.get("property") or attributes.get("name") or "").lower()
            content = attributes.get("content")
            if key and content and key not in self.meta:
                self.meta[key] = content
        elif tag == "title":
            self._in_title = True
        elif tag in ("script", "style"):
            if tag == "script" and attributes.get("type", "").lower() == "application/ld+json":
                self._in_ld = True
                self._ld_buffer = []
            self._skip += 1
        elif tag in ("h1", "h2") and len(self.headings) < 3:
            self._heading = tag
        elif tag in ("br", "p", "div", "li"):
            self.text_parts.append(" ")

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False
        elif tag in ("script", "style"):
            if self._in_ld:
                self.jsonld.append("".join(self._ld_buffer))
                self._in_ld = False
            self._skip = max(0, self._skip - 1)
        elif tag in ("h1", "h2"):
            self._heading = None

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        if self._in_ld:
            self._ld_buffer.append(data)
            return
        if self._skip:
            return
        if self._heading and data.strip():
            self.headings.append(data.strip())
        self.text_parts.append(data)


def clean_name(raw, site_name=""):
    """Turn a page title into a person or brand name."""
    text = (raw or "").strip()
    if not text:
        return ""
    parts = [part.strip() for part in _TITLE_SPLIT.split(text) if part.strip()]
    if not parts:
        return text
    chosen = parts[0]
    if site_name:
        lowered = site_name.lower()
        filtered = [part for part in parts if lowered not in part.lower()]
        if filtered:
            chosen = filtered[0]
        elif len(parts) == 1:
            # The title is only the site name, so it says nothing about a person.
            return ""
    chosen = re.sub(r"\s*\(@[\w.\-]+\)\s*$", "", chosen).strip()
    lowered = chosen.lower()
    for prefix in NAME_PREFIXES:
        if lowered.startswith(prefix):
            chosen = chosen[len(prefix):].strip()
            break
    return chosen


def find_count(text, patterns):
    for pattern in patterns:
        match = re.search(pattern, text, re.I)
        if match:
            value = _to_int(match.group(1))
            if value is not None:
                return value
    return None


def _to_int(raw):
    cleaned = re.sub(r"[\s,]", "", raw or "").replace("\u066c", "")
    match = re.match(r"^([\d.]+)([kKmMbB]?)$", cleaned)
    if not match:
        return None
    try:
        value = float(match.group(1))
    except ValueError:
        return None
    multiplier = {"k": 1_000, "m": 1_000_000, "b": 1_000_000_000}.get(
        (match.group(2) or "").lower(), 1)
    return int(value * multiplier)


def _absolute(url, base):
    if not url:
        return ""
    return urllib.parse.urljoin(base, url)


def detect_state(text, meta):
    """Look for wording that says the account is private or suspended."""
    haystack = (text or "").lower()
    for marker in SUSPENDED_MARKERS:
        if marker in haystack:
            return "suspended"
    for marker in PRIVATE_MARKERS:
        if marker in haystack:
            return "private"
    description = (meta.get("og:description") or "").lower()
    for marker in SUSPENDED_MARKERS:
        if marker in description:
            return "suspended"
    return "public"


def extract_profile(html, page_url, site_name="", username=""):
    """Read the public fields a profile page exposes. Cheap and forgiving."""
    scan = PageScan()
    try:
        scan.feed(html or "")
    except Exception:
        pass
    text = re.sub(r"\s+", " ", " ".join(scan.text_parts))[:30000]
    meta = scan.meta

    display_name = clean_name(
        meta.get("og:title") or scan.title or (scan.headings[0] if scan.headings else ""),
        site_name,
    )
    if display_name.strip().lower() in (username.lower(), "@" + username.lower()):
        display_name = ""
    if display_name.strip().lower() in GENERIC_NAMES:
        display_name = ""

    bio = (meta.get("og:description") or meta.get("description") or "").strip()
    if len(bio) > 400:
        bio = bio[:397].rstrip() + "..."

    profile = {
        "display_name": display_name[:120],
        "bio": bio,
        "avatar": _absolute(meta.get("og:image") or meta.get("twitter:image") or "", page_url),
        "followers": find_count(text, FOLLOWER_PATTERNS),
        "following": find_count(text, FOLLOWING_PATTERNS),
        "posts": find_count(text, POST_PATTERNS),
        "state": detect_state(text, meta),
    }
    if profile["state"] != "public":
        # A private or suspended page shows interface wording, not a name.
        profile["display_name"] = ""
        profile["bio"] = ""
    return profile


class UsernameSearch:
    """Runs one handle (or a set of variants) across a set of sites."""

    def __init__(self, http, database, translator=None, progress=None,
                 stop_event=None, include_waf=True, workers=12):
        self.http = http
        self.database = database
        self.t = translator
        self.progress = progress
        self.stop_event = stop_event or threading.Event()
        self.include_waf = include_waf
        self.workers = max(1, int(workers))

    # -- planning ------------------------------------------------------------
    def plan(self, usernames, variants_enabled=False, max_variants=40,
             categories=None, site_names=None):
        """Build the list of (site, handle, rule) checks to run."""
        sites = self.database.select(categories=categories, names=site_names,
                                     include_waf=self.include_waf)
        handles = []
        seen = set()
        for username in usernames:
            username = (username or "").strip().lstrip("@")
            if not username:
                continue
            candidates = (variants_module.generate(username, max_variants)
                          if variants_enabled else
                          [variants_module.Variant(username, "original")])
            for variant in candidates:
                if variant.value in seen:
                    continue
                seen.add(variant.value)
                handles.append(variant)
        tasks = [(site, handle.value, handle.kind) for handle in handles for site in sites]
        return tasks, handles

    # -- execution -----------------------------------------------------------
    def run(self, usernames, variants_enabled=False, max_variants=40,
            categories=None, site_names=None):
        started = time.monotonic()
        tasks, handles = self.plan(usernames, variants_enabled, max_variants,
                                   categories, site_names)
        total = len(tasks)
        rows = []
        done = 0
        if self.progress:
            self.progress({"type": "start", "module": "username", "total": total,
                           "handles": [h.as_dict() for h in handles]})

        if not tasks:
            return self._module_result(handles, rows, started)

        workers = min(self.workers, max(1, total))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = {pool.submit(self._check, site, handle, kind): (site, handle)
                       for site, handle, kind in tasks}
            for future in as_completed(futures):
                row = future.result()
                done += 1
                rows.append(row)
                if self.progress:
                    self.progress({"type": "result", "module": "username",
                                   "row": row, "done": done, "total": total})
        rows.sort(key=lambda item: (item["category"], item["site"], item["username"]))
        return self._module_result(handles, rows, started)

    def _check(self, site, username, kind):
        row = {
            "module": "username",
            "site": site.name,
            "category": site.category,
            "username": username,
            "variant": kind,
            "url": site.link(username),
            "status": "pending",
            "http": 0,
            "elapsed": 0.0,
            "waf": site.waf,
            "error": "",
            "profile": {},
        }
        if self.stop_event.is_set():
            row["status"] = "skipped"
            return row

        response = self.http.get(site.check_link(username))
        row["http"] = response.status
        row["elapsed"] = round(response.elapsed, 2)
        row["final_url"] = response.final_url

        if response.error == "stopped":
            row["status"] = "skipped"
            return row
        if response.blocked:
            row["status"] = "blocked"
            row["error"] = response.error or "blocked by the site"
            return row
        if response.login_wall:
            row["status"] = "blocked"
            row["error"] = "redirected to a sign in page"
            return row
        if not response.status:
            row["status"] = "error"
            row["error"] = response.error or "no response"
            return row

        found = self._interpret(site, response)
        if found is None:
            row["status"] = "error"
            row["error"] = "unexpected answer: http %d" % response.status
            return row
        if not found:
            row["status"] = "not_found"
            return row

        row["status"] = "found"
        row["profile"] = extract_profile(response.body, response.final_url or response.url,
                                        site.name, username)
        if row["profile"].get("state") == "private":
            row["status"] = "found"
        return row

    def _interpret(self, site, response):
        """True when the page is a real profile, False when it is missing."""
        if site.check == "text":
            body = response.body or ""
            if site.not_found_body and site.not_found_body.lower() in body.lower():
                return False
            if site.expect_body and site.expect_body.lower() not in body.lower():
                return False
            return True
        if 200 <= response.status < 300:
            return True
        if response.status in (404, 410):
            return False
        if response.status in (301, 302, 303, 307, 308):
            return False
        return None

    # -- result --------------------------------------------------------------
    def _module_result(self, handles, rows, started):
        found = [row for row in rows if row["status"] == "found"]
        blocked = [row for row in rows if row["status"] == "blocked"]
        errors = [row for row in rows if row["status"] == "error"]
        by_category = {}
        for row in found:
            by_category.setdefault(row["category"], []).append(row)
        return {
            "module": "username",
            "targets": [handle.as_dict() for handle in handles],
            "results": rows,
            "summary": {
                "checked": len(rows),
                "found": len(found),
                "blocked": len(blocked),
                "errors": len(errors),
                "duration": round(time.monotonic() - started, 2),
                "by_category": {name: len(items) for name, items in by_category.items()},
            },
        }
