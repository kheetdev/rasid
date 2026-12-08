# Copyright (c) 2026 kheetdev. All rights reserved.
# Licensed under the PolyForm Strict License 1.0.0. See LICENSE.

"""HTTP client, rate limiting and small shared helpers.

One client instance is shared by a run. It keeps a per-host delay so a run
never fires several requests at the same host at once, retries a failed
request a limited number of times, and reports a blocked page as blocked
instead of guessing.
"""

import errno
import gzip
import json
import os
import random
import re
import socket
import ssl
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib

DEFAULT_MAX_BYTES = 800_000

BLOCK_MARKERS = (
    "just a moment",
    "attention required",
    "checking your browser",
    "cf-challenge",
    "cf_chl_opt",
    "access denied",
    "captcha",
    "unusual traffic",
    "are you a robot",
    "ddos protection",
    "request blocked",
    "temporarily blocked",
)

BLOCK_STATUSES = (401, 403, 406, 429, 451, 503, 999)

# Pages large enough to be a real site are never judged by a keyword: the word
# captcha, for instance, appears in feature flags on perfectly normal pages.
MARKER_BODY_LIMIT = 60_000

LOGIN_MARKERS = ("/login", "/signin", "/sign-in", "/auth", "/accounts/login", "/session")

# A profile URL that lands on one of these was replaced by a sign in screen.
LOGIN_PATH_MARKERS = ("/login", "/signin", "/sign-in", "/signup", "/sign-up",
                      "/register", "/auth", "/accounts/login", "/session")


class RateLimiter:
    """Per-host minimum interval between requests, thread safe.

    A slot is reserved before sleeping, so threads waiting on the same host
    queue up instead of waking together.
    """

    def __init__(self, delay):
        self.delay = max(0.0, float(delay))
        self._lock = threading.Lock()
        self._next = {}

    def wait(self, host):
        if self.delay <= 0:
            return 0.0
        with self._lock:
            now = time.monotonic()
            slot = max(now, self._next.get(host, 0.0))
            self._next[host] = slot + self.delay
            sleep_for = slot - now
        if sleep_for > 0:
            time.sleep(sleep_for)
        return sleep_for


class Response:
    """Result of a single request."""

    __slots__ = ("url", "status", "headers", "body", "elapsed", "error",
                 "final_url", "redirects", "blocked", "login_wall")

    def __init__(self, url):
        self.url = url
        self.status = 0
        self.headers = {}
        self.body = ""
        self.elapsed = 0.0
        self.error = ""
        self.final_url = url
        self.redirects = 0
        self.blocked = False
        self.login_wall = False

    @property
    def ok(self):
        return 200 <= self.status < 300

    def header(self, name, default=""):
        for key, value in self.headers.items():
            if key.lower() == name.lower():
                return value
        return default

    def json(self):
        try:
            return json.loads(self.body)
        except (ValueError, TypeError):
            return None

    def __repr__(self):
        return "<Response %s %s>" % (self.status or self.error, self.url)


class _Redirects(urllib.request.HTTPRedirectHandler):
    """Follow redirects including 308, and count them per thread."""

    max_repeats = 4

    def __init__(self):
        super().__init__()
        self._local = threading.local()

    def reset(self):
        self._local.count = 0

    def count(self):
        return getattr(self._local, "count", 0)

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if code in (301, 302, 303, 307, 308):
            self._local.count = self.count() + 1
            new = urllib.request.Request(
                newurl, headers=dict(req.headers), origin_req_host=req.origin_req_host,
                unverifiable=True,
            )
            new.headers.pop("Host", None)
            return new
        return None


class HttpClient:
    """Small blocking HTTP client used by every module."""

    def __init__(self, timeout=10.0, retries=1, user_agent="", proxy="",
                 max_bytes=DEFAULT_MAX_BYTES, host_delay=0.0, stop_event=None):
        self.timeout = float(timeout)
        self.retries = int(retries)
        self.user_agent = user_agent or "Rasid/1.0"
        self.proxy = proxy or ""
        self.max_bytes = int(max_bytes)
        self.limiter = RateLimiter(host_delay)
        self.stop_event = stop_event
        self._ssl = ssl.create_default_context()
        self._opener = self._build_opener()

    # -- setup ---------------------------------------------------------------
    def _build_opener(self):
        self._redirects = _Redirects()
        handlers = [self._redirects]
        if self.proxy:
            handlers.append(urllib.request.ProxyHandler({
                "http": self.proxy, "https": self.proxy,
            }))
        else:
            # Respect proxy environment variables when no explicit proxy is set.
            handlers.append(urllib.request.ProxyHandler())
        return urllib.request.build_opener(*handlers)

    def _stopped(self):
        return self.stop_event is not None and self.stop_event.is_set()

    # -- request -------------------------------------------------------------
    def get(self, url, headers=None, allow_redirects=True):
        response = Response(url)
        started = time.monotonic()
        attempt = 0
        while True:
            if self._stopped():
                response.error = "stopped"
                response.elapsed = time.monotonic() - started
                return response
            host = urllib.parse.urlsplit(url).hostname or ""
            self.limiter.wait(host)
            try:
                raw = self._single(url, headers, allow_redirects)
            except _Retry as exc:
                if attempt < self.retries:
                    time.sleep(min(8.0, 0.6 * (2 ** attempt)) + random.uniform(0, 0.4))
                    attempt += 1
                    continue
                response.status = exc.status
                response.error = exc.reason
                response.blocked = exc.blocked
                break
            except _Fail as exc:
                response.status = exc.status
                response.error = exc.reason
                response.blocked = exc.blocked
                break
            response.status = raw[0]
            response.headers = raw[1]
            response.body = raw[2]
            response.final_url = raw[3]
            response.redirects = raw[4]
            break

        response.elapsed = time.monotonic() - started
        if response.status:
            self._classify(response)
        return response

    def _single(self, url, headers, allow_redirects):
        request_headers = {
            "User-Agent": self.user_agent,
            "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9,ar;q=0.8",
            "Accept-Encoding": "gzip, deflate",
            "Connection": "close",
        }
        if headers:
            request_headers.update(headers)
        request = urllib.request.Request(url, headers=request_headers)
        self._redirects.reset()

        try:
            with self._opener.open(request, timeout=self.timeout) as handle:
                body = handle.read(self.max_bytes)
                body = _decompress(body, handle.headers.get("Content-Encoding", ""))
                text = _decode(body, handle.headers.get("Content-Type", ""))
                return (handle.status, dict(handle.headers.items()), text,
                        handle.geturl(), self._redirects.count())
        except urllib.error.HTTPError as exc:
            body = b""
            try:
                body = exc.read(self.max_bytes)
            except Exception:
                pass
            body = _decompress(body, exc.headers.get("Content-Encoding", "") if exc.headers else "")
            text = _decode(body, exc.headers.get("Content-Type", "") if exc.headers else "")
            if exc.code in (429, 500, 502, 503, 504, 520, 521, 522, 524):
                retry_after = 0.0
                try:
                    retry_after = float(exc.headers.get("Retry-After", "0"))
                except (TypeError, ValueError):
                    retry_after = 0.0
                if 0 < retry_after <= 8:
                    time.sleep(retry_after)
                raise _Retry(exc.code, "http %d" % exc.code, _is_blocked(exc.code, text))
            raise _Fail(exc.code, "http %d" % exc.code, _is_blocked(exc.code, text))
        except urllib.error.URLError as exc:
            reason = exc.reason
            if isinstance(reason, socket.timeout):
                raise _Retry(0, "timeout", False)
            if isinstance(reason, ssl.SSLError):
                raise _Fail(0, "tls error", False)
            raise _Retry(0, _net_reason(reason), False)
        except socket.timeout:
            raise _Retry(0, "timeout", False)
        except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError):
            raise _Retry(0, "connection reset", False)
        except ssl.SSLError:
            raise _Fail(0, "tls error", False)
        except ValueError as exc:
            raise _Fail(0, "bad url: %s" % exc, False)

    # -- interpretation ------------------------------------------------------
    def _classify(self, response):
        body = (response.body or "")[:4000].lower()
        if _is_blocked(response.status, body):
            response.blocked = True
        final = urllib.parse.urlsplit(response.final_url or "")
        requested = urllib.parse.urlsplit(response.url)
        path = (final.path or "").lower()
        if final.netloc != requested.netloc and any(m in path for m in LOGIN_MARKERS):
            response.login_wall = True
        elif any(marker in path for marker in LOGIN_PATH_MARKERS):
            response.login_wall = True


class _Retry(Exception):
    def __init__(self, status, reason, blocked):
        self.status = status
        self.reason = reason
        self.blocked = blocked


class _Fail(Exception):
    def __init__(self, status, reason, blocked):
        self.status = status
        self.reason = reason
        self.blocked = blocked


def _is_blocked(status, body):
    """True when the site refused to serve the page rather than answering."""
    if status in BLOCK_STATUSES:
        return True
    if status and 200 <= status < 300 and len(body or "") <= MARKER_BODY_LIMIT:
        lowered = (body or "").lower()
        return any(marker in lowered for marker in BLOCK_MARKERS)
    return False


def _net_reason(reason):
    if isinstance(reason, socket.gaierror):
        return "dns lookup failed"
    if isinstance(reason, OSError):
        if reason.errno in (errno.ECONNREFUSED, errno.EHOSTUNREACH, errno.ENETUNREACH):
            return "network unreachable"
        return "network error"
    text = str(reason)
    return "network error" if len(text) > 60 else text


def _decompress(body, encoding):
    encoding = (encoding or "").lower()
    if "gzip" in encoding:
        try:
            return gzip.decompress(body)
        except OSError:
            return body
    if "deflate" in encoding:
        try:
            return zlib.decompress(body, -zlib.MAX_WBITS)
        except zlib.error:
            try:
                return zlib.decompress(body)
            except zlib.error:
                return body
    return body


def _decode(body, content_type):
    charset = "utf-8"
    match = re.search(r"charset=([\w\-]+)", content_type or "", re.I)
    if match:
        charset = match.group(1).strip().lower()
    try:
        return body.decode(charset, "replace")
    except (LookupError, UnicodeDecodeError):
        return body.decode("utf-8", "replace")


# ------------------------------------------------------------- formatting ---

_ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")
_COUNT_RE = re.compile(r"([\d][\d.,\s]*)\s*([kKmMbB])?")


def parse_count(text):
    """Read a follower style count out of text. Returns None when absent."""
    if not text:
        return None
    cleaned = text.translate(_ARABIC_DIGITS)
    cleaned = cleaned.replace("\u066c", "").replace(",", "").replace("\u00a0", " ")
    match = _COUNT_RE.search(cleaned)
    if not match:
        return None
    number, suffix = match.group(1).strip(), (match.group(2) or "").lower()
    try:
        value = float(number.replace(" ", ""))
    except ValueError:
        return None
    multiplier = {"k": 1_000, "m": 1_000_000, "b": 1_000_000_000}.get(suffix, 1)
    return int(round(value * multiplier))


def humanize_count(value):
    """Compact form for a count: 940, 12.3k, 1.2M."""
    try:
        number = int(value)
    except (TypeError, ValueError):
        return ""
    if number < 1000:
        return str(number)
    for limit, suffix in ((1_000_000_000, "B"), (1_000_000, "M"), (1_000, "k")):
        if number >= limit:
            scaled = number / float(limit)
            text = ("%.1f" % scaled).rstrip("0").rstrip(".")
            return text + suffix
    return str(number)


def format_duration(seconds):
    seconds = float(seconds or 0)
    if seconds < 60:
        return "%.1fs" % seconds
    minutes, rest = divmod(int(seconds), 60)
    if minutes < 60:
        return "%dm %02ds" % (minutes, rest)
    hours, minutes = divmod(minutes, 60)
    return "%dh %02dm" % (hours, minutes)


def safe_filename(text, fallback="run"):
    """Filesystem safe name for a target."""
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", (text or "").strip())
    cleaned = cleaned.strip("._-")
    return cleaned[:60] or fallback


def now_iso():
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def now_human():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def truncate(text, limit=160):
    text = re.sub(r"\s+", " ", (text or "").strip())
    if len(text) <= limit:
        return text
    return text[: max(0, limit - 1)].rstrip() + "\u2026"


def write_json(path, data):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2, ensure_ascii=False)
        handle.write("\n")
    os.replace(tmp, path)
    return path


def read_json(path, default=None):
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return default


def open_in_browser(path_or_url):
    """Open a file or URL with the desktop default handler."""
    try:
        if sys.platform.startswith("win"):
            os.startfile(path_or_url)  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", path_or_url])
        else:
            subprocess.Popen(["xdg-open", path_or_url],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except Exception:
        return False


def open_folder(path):
    return open_in_browser(os.path.abspath(path))


def is_valid_username(name):
    """A username we are willing to send to a site."""
    if not name:
        return False
    if not (3 <= len(name) <= 30):
        return False
    if name[0] in "._-":
        return False
    return re.match(r"^[A-Za-z0-9._-]+$", name) is not None


def is_valid_email(value):
    if not value or len(value) > 254:
        return False
    return re.match(r"^[^@\s]+@[^@\s.]+(\.[^@\s.]+)+$", value) is not None


def normalize_domain(value):
    """Strip scheme, path, www and trailing dot. Returns '' when unusable."""
    if not value:
        return ""
    text = value.strip().lower()
    if "//" in text:
        text = urllib.parse.urlsplit(text).netloc or text
    text = text.split("/")[0].split(":")[0].strip(".")
    if text.startswith("www."):
        text = text[4:]
    if not re.match(r"^[a-z0-9]([a-z0-9\-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9\-]*[a-z0-9])?)+$", text):
        return ""
    return text
