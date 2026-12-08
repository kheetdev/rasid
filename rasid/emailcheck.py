# Copyright (c) 2026 kheetdev. All rights reserved.
# Licensed under the PolyForm Strict License 1.0.0. See LICENSE.

"""Email module: syntax, mail records, Gravatar and an optional breach check.

The breach check talks to Have I Been Pwned only when the user supplies a key.
Without a key the module says so plainly and the rest still runs.
"""

import hashlib
import time
import urllib.parse

from .domaincheck import dns_query, parse_mx
from .util import is_valid_email

HIBP_URL = "https://haveibeenpwned.com/api/v3/breachedaccount/{email}?truncateResponse=false"
GRAVATAR_URL = "https://gravatar.com/{hash}.json"


def gravatar_lookup(http, email):
    """A public Gravatar profile exists for this address, if any."""
    digest = hashlib.md5(email.strip().lower().encode("utf-8")).hexdigest()
    url = GRAVATAR_URL.format(hash=digest)
    response = http.get(url, headers={"Accept": "application/json"})
    info = {"hash": digest, "url": "https://gravatar.com/%s" % digest, "exists": False, "error": ""}
    if response.status == 404:
        return info
    if not response.ok:
        info["error"] = response.error or "http %d" % response.status
        return info
    data = response.json() or {}
    entry = {}
    entries = data.get("entry")
    if isinstance(entries, list) and entries:
        entry = entries[0] if isinstance(entries[0], dict) else {}
    info["exists"] = True
    info["display_name"] = entry.get("displayName", "") or entry.get("name", {}).get("formatted", "")
    info["about"] = (entry.get("aboutMe") or "")[:300]
    info["profile_url"] = entry.get("profileUrl", "")
    info["location"] = entry.get("currentLocation", "")
    info["accounts"] = len(entry.get("accounts", []) or [])
    return info


def hibp_lookup(http, email, key):
    """Breach records for an address. Requires the user's own API key."""
    info = {"enabled": bool(key), "breaches": [], "count": 0, "error": "", "reason": ""}
    if not key:
        info["reason"] = "no_key"
        return info
    url = HIBP_URL.format(email=urllib.parse.quote(email))
    response = http.get(url, headers={
        "hibp-api-key": key,
        "Accept": "application/json",
        "User-Agent": "Rasid/1.0",
    })
    if response.status == 404:
        return info
    if response.status == 401:
        info["error"] = "the API key was rejected"
        return info
    if response.status == 429:
        info["error"] = "rate limited by the service, try again later"
        return info
    if not response.ok:
        info["error"] = response.error or "http %d" % response.status
        return info
    data = response.json()
    if not isinstance(data, list):
        info["error"] = "unreadable answer"
        return info
    breaches = []
    for item in data:
        if not isinstance(item, dict):
            continue
        breaches.append({
            "name": item.get("Name", ""),
            "title": item.get("Title", ""),
            "date": (item.get("BreachDate") or "")[:10],
            "accounts": item.get("PwnCount", 0),
            "classes": item.get("DataClasses", []) or [],
            "verified": bool(item.get("IsVerified", False)),
            "sensitive": bool(item.get("IsSensitive", False)),
        })
    breaches.sort(key=lambda row: row.get("date", ""), reverse=True)
    info["breaches"] = breaches
    info["count"] = len(breaches)
    return info


class EmailCheck:
    """Runs every public check for one address."""

    def __init__(self, http, hibp_key="", translator=None):
        self.http = http
        self.hibp_key = hibp_key or ""
        self.t = translator

    def run(self, email):
        started = time.monotonic()
        email = (email or "").strip()
        result = {
            "module": "email",
            "target": email,
            "valid": is_valid_email(email),
            "domain": email.split("@")[-1].lower() if "@" in email else "",
            "mx": {},
            "gravatar": {},
            "breach": {},
            "summary": {},
        }
        if not result["valid"]:
            result["error"] = "not a valid email address"
            return result

        mx = dns_query(self.http, result["domain"], "MX")
        result["mx"] = {"records": parse_mx(mx.get("records", [])),
                        "error": mx.get("error", ""), "status": mx.get("status")}
        if not result["mx"]["records"]:
            a = dns_query(self.http, result["domain"], "A")
            result["mx"]["fallback_a"] = a.get("records", [])

        result["gravatar"] = gravatar_lookup(self.http, email)
        result["breach"] = hibp_lookup(self.http, email, self.hibp_key)

        result["summary"] = {
            "mail_hosts": len(result["mx"]["records"]),
            "deliverable": bool(result["mx"]["records"]),
            "gravatar": bool(result["gravatar"].get("exists")),
            "breaches": result["breach"].get("count", 0),
            "breach_enabled": bool(result["breach"].get("enabled")),
            "duration": round(time.monotonic() - started, 2),
        }
        return result
