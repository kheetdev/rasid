# Copyright (c) 2026 kheetdev. All rights reserved.
# Licensed under the PolyForm Strict License 1.0.0. See LICENSE.

"""Domain module: registration data, DNS, TLS and the HTTP answer.

Everything here reads public records. DNS goes through a public DNS over
HTTPS resolver so the tool does not depend on the local resolver or on any
package outside the standard library.
"""

import json
import socket
import ssl
import time
import urllib.parse

from .util import normalize_domain

DOH_URL = "https://dns.google/resolve?name={name}&type={rtype}"
DOH_FALLBACK = "https://cloudflare-dns.com/dns-query?name={name}&type={rtype}"
RDAP_URL = "https://rdap.org/domain/{domain}"

RCODES = {
    0: "",
    1: "malformed query",
    2: "resolver failure",
    3: "no such domain",
    4: "not implemented",
    5: "query refused",
}


def dns_query(http, name, rtype="A"):
    """One DNS question over HTTPS. Returns records as plain strings."""
    result = {"type": rtype, "records": [], "status": None, "error": ""}
    for template in (DOH_URL, DOH_FALLBACK):
        url = template.format(name=urllib.parse.quote(name), rtype=rtype)
        response = http.get(url, headers={"Accept": "application/dns-json"})
        if not response.ok:
            result["error"] = response.error or "http %d" % response.status
            continue
        data = response.json() or {}
        code = data.get("Status", -1)
        result["status"] = code
        result["error"] = RCODES.get(code, "resolver answer %s" % code)
        answers = data.get("Answer") or []
        records = []
        for answer in answers:
            value = str(answer.get("data", "")).strip()
            if value:
                records.append(value)
        result["records"] = records
        return result
    return result


def parse_mx(records):
    """Turn '10 mail.example.com.' into (priority, host) pairs."""
    parsed = []
    for record in records:
        parts = record.split()
        if len(parts) == 2 and parts[0].isdigit():
            parsed.append({"priority": int(parts[0]), "host": parts[1].rstrip(".")})
        elif parts:
            parsed.append({"priority": 0, "host": parts[-1].rstrip(".")})
    parsed.sort(key=lambda item: item["priority"])
    return parsed


def clean_txt(records):
    return [record.strip('"').replace('" "', "") for record in records]


def rdap_lookup(http, domain):
    """Registration data from the public RDAP service."""
    url = RDAP_URL.format(domain=urllib.parse.quote(domain))
    response = http.get(url, headers={"Accept": "application/rdap+json"})
    info = {"url": url, "error": ""}
    if not response.ok:
        info["error"] = response.error or "http %d" % response.status
        return info
    data = response.json()
    if not isinstance(data, dict):
        info["error"] = "unreadable answer"
        return info

    info["handle"] = data.get("handle", "")
    info["name"] = data.get("ldhName", domain)
    info["status"] = data.get("status", []) or []

    events = {}
    for event in data.get("events", []) or []:
        action = event.get("eventAction", "")
        if action and action not in events:
            events[action] = event.get("eventDate", "")
    info["events"] = events
    info["created"] = events.get("registration", "")
    info["expires"] = events.get("expiration", "")
    info["changed"] = events.get("last changed", "") or events.get("last update of RDAP database", "")

    registrar = ""
    for entity in data.get("entities", []) or []:
        roles = entity.get("roles") or []
        if "registrar" not in roles:
            continue
        registrar = _vcard_name(entity) or registrar
    info["registrar"] = registrar

    nameservers = []
    for server in data.get("nameservers", []) or []:
        name = server.get("ldhName") or ""
        if name:
            nameservers.append(name.rstrip(".").lower())
    info["nameservers"] = nameservers
    return info


def _vcard_name(entity):
    for item in entity.get("vcardArray", [[], []])[1] if isinstance(entity.get("vcardArray"), list) else []:
        if isinstance(item, list) and item and item[0] == "fn":
            return str(item[3])
    return entity.get("handle", "")


def tls_info(domain, timeout=8.0):
    """Read the certificate the site presents."""
    info = {"error": ""}
    context = ssl.create_default_context()
    try:
        with socket.create_connection((domain, 443), timeout=timeout) as raw:
            with context.wrap_socket(raw, server_hostname=domain) as secure:
                certificate = secure.getpeercert() or {}
                info["version"] = secure.version()
                info["cipher"] = (secure.cipher() or ("", "", 0))[0]
    except ssl.SSLCertVerificationError as exc:
        info["error"] = "certificate not trusted: %s" % (exc.verify_message or exc.reason)
        return info
    except (socket.timeout, TimeoutError):
        info["error"] = "timeout"
        return info
    except OSError as exc:
        info["error"] = "cannot connect: %s" % exc
        return info

    subject = {}
    for part in certificate.get("subject", ()):  # ((('commonName', 'x'),),)
        for key, value in part:
            subject[key] = value
    issuer = {}
    for part in certificate.get("issuer", ()):
        for key, value in part:
            issuer[key] = value

    info["subject"] = subject
    info["issuer"] = issuer
    info["not_before"] = certificate.get("notBefore", "")
    info["not_after"] = certificate.get("notAfter", "")
    info["san"] = [value for kind, value in certificate.get("subjectAltName", ()) if kind == "DNS"]
    info["days_left"] = _days_left(certificate.get("notAfter", ""))
    return info


def _days_left(not_after):
    if not not_after:
        return None
    try:
        stamp = ssl.cert_time_to_seconds(not_after)
    except ValueError:
        return None
    return int((stamp - time.time()) // 86400)


def reverse_dns(address, timeout=4.0):
    previous = socket.getdefaulttimeout()
    socket.setdefaulttimeout(timeout)
    try:
        return socket.gethostbyaddr(address)[0]
    except (OSError, socket.error):
        return ""
    finally:
        socket.setdefaulttimeout(previous)


def page_title(html):
    import re
    match = re.search(r"(?is)<title[^>]*>(.*?)</title>", html or "")
    if not match:
        return ""
    import html as html_module
    return re.sub(r"\s+", " ", html_module.unescape(match.group(1))).strip()[:160]


class DomainCheck:
    """Runs every public check for one domain."""

    def __init__(self, http, translator=None):
        self.http = http
        self.t = translator

    def run(self, value, want_tls=True, want_http=True):
        started = time.monotonic()
        domain = normalize_domain(value)
        result = {
            "module": "domain",
            "target": value,
            "domain": domain,
            "valid": bool(domain),
            "dns": {},
            "rdap": {},
            "tls": {},
            "http": {},
            "summary": {},
        }
        if not domain:
            result["error"] = "not a valid domain"
            return result

        for rtype in ("A", "AAAA", "MX", "TXT", "NS"):
            result["dns"][rtype] = dns_query(self.http, domain, rtype)

        result["dns"]["MX_parsed"] = parse_mx(result["dns"]["MX"].get("records", []))
        result["dns"]["TXT"] = {
            "records": clean_txt(result["dns"]["TXT"].get("records", [])),
            "status": result["dns"]["TXT"].get("status"),
            "error": result["dns"]["TXT"].get("error", ""),
            "type": "TXT",
        }

        result["rdap"] = rdap_lookup(self.http, domain)

        if want_tls:
            result["tls"] = tls_info(domain)

        if want_http:
            response = self.http.get("https://%s/" % domain)
            if not response.status:
                response = self.http.get("http://%s/" % domain)
            result["http"] = {
                "status": response.status,
                "url": response.final_url,
                "server": response.header("server"),
                "content_type": response.header("content-type"),
                "title": page_title(response.body),
                "redirects": response.redirects,
                "error": response.error,
                "blocked": response.blocked,
            }

        addresses = result["dns"]["A"].get("records", [])
        result["reverse_dns"] = reverse_dns(addresses[0]) if addresses else ""

        result["summary"] = {
            "addresses": len(addresses),
            "mail_hosts": len(result["dns"]["MX_parsed"]),
            "registrar": result["rdap"].get("registrar", ""),
            "created": result["rdap"].get("created", ""),
            "expires": result["rdap"].get("expires", ""),
            "tls_days_left": result["tls"].get("days_left"),
            "http_status": result["http"].get("status"),
            "duration": round(time.monotonic() - started, 2),
        }
        return result
