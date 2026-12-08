# Copyright (c) 2026 kheetdev. All rights reserved.
# Licensed under the PolyForm Strict License 1.0.0. See LICENSE.

"""Run orchestration.

One call takes whatever targets it is given, runs the matching modules in
order, keeps the user informed through a progress callback, and writes the
combined report. Both interfaces call this and nothing else.
"""

import platform
import threading
import time

from . import __version__
from .config import Config
from .domaincheck import DomainCheck
from .emailcheck import EmailCheck
from .history import History, entries_from_username_module
from .i18n import Translator
from .imageinfo import ImageInfo
from .report import ReportWriter
from .sites import SiteDatabase, SiteError
from .username import UsernameSearch
from .util import HttpClient, format_duration, now_human

MODULE_ORDER = ("username", "email", "domain", "image")  # order used by every run


class RunEngine:
    """Runs one or more modules and assembles the result."""

    def __init__(self, config=None, translator=None, progress=None):
        self.config = config or Config.load()
        self.t = translator or Translator(self.config.get("lang"))
        self.progress = progress
        self.stop_event = threading.Event()
        self.database = None
        self.database_error = ""
        self.http = None

    # -- lifecycle -----------------------------------------------------------
    def stop(self):
        self.stop_event.set()

    def _emit(self, event):
        if self.progress:
            try:
                self.progress(event)
            except Exception:
                pass

    def load_database(self):
        """Load the site database once per engine."""
        if self.database is not None or self.database_error:
            return self.database
        path = self.config.sites_file()
        try:
            self.database = SiteDatabase.load(path)
        except SiteError as exc:
            self.database_error = str(exc)
            self._emit({"type": "warning", "message": self.database_error})
        return self.database

    def _client(self):
        if self.http is None:
            self.http = HttpClient(
                timeout=self.config.timeout(),
                retries=self.config.retries(),
                user_agent=self.config.get("user_agent"),
                proxy=self.config.proxy(),
                host_delay=self.config.host_delay(),
                stop_event=self.stop_event,
            )
            self.http._workers = self.config.workers()
        return self.http

    # -- run -----------------------------------------------------------------
    def run(self, usernames=None, emails=None, domains=None, images=None,
            variants=None, categories=None, site_names=None, formats=("html", "json", "csv"),
            report_dir=None, save_history=None, geocode=True, tls=True, http_probe=True):
        started = time.monotonic()
        usernames = [item for item in (usernames or []) if item]
        emails = [item for item in (emails or []) if item]
        domains = [item for item in (domains or []) if item]
        images = [item for item in (images or []) if item]

        if not any((usernames, emails, domains, images)):
            return {"error": "no targets", "meta": {}, "modules": {}, "summary": {}}

        if variants is None:
            variants = bool(self.config.get("variants"))
        if save_history is None:
            save_history = bool(self.config.get("history"))

        client = self._client()
        history = History(enabled=save_history)
        run = {
            "meta": {
                "tool": "Rasid",
                "version": __version__,
                "started": now_human(),
                "finished": "",
                "duration": 0.0,
                "lang": self.t.lang,
                "targets": {
                    "username": usernames,
                    "email": emails,
                    "domain": domains,
                    "image": images,
                },
                "platform": platform.platform(terse=True),
                "python": platform.python_version(),
                "threads": self.config.workers(),
                "copyright": "Copyright (c) 2026 kheetdev",
                "license": "PolyForm Strict License 1.0.0",
            },
            "modules": {},
            "summary": {},
            "history": {"new": [], "gone": [], "changed": [], "previous_at": ""},
        }

        if usernames:
            self._run_username(run, usernames, variants, categories, site_names, history)
        if emails:
            self._run_email(run, emails)
        if domains:
            self._run_domain(run, domains, tls, http_probe)
        if images:
            self._run_image(run, images, geocode)

        run["meta"]["duration"] = round(time.monotonic() - started, 2)
        run["meta"]["finished"] = now_human()
        run["summary"] = self._summary(run)

        self._emit({"type": "writing_reports"})
        writer = ReportWriter(self.t, self.t.lang)
        directory = report_dir or self.config.report_dir()
        try:
            run["reports"] = writer.write_all(run, directory, formats)
        except OSError as exc:
            run["reports"] = {}
            run["report_error"] = str(exc)
            self._emit({"type": "warning", "message": "report not written: %s" % exc})

        self._emit({"type": "done", "run": run})
        return run

    # -- modules -------------------------------------------------------------
    def _run_username(self, run, usernames, variants, categories, site_names, history):
        database = self.load_database()
        if database is None:
            run["modules"]["username"] = {
                "module": "username",
                "targets": [{"value": name, "kind": "original"} for name in usernames],
                "results": [],
                "summary": {"checked": 0, "found": 0, "blocked": 0, "errors": 0,
                            "duration": 0.0, "by_category": {}},
                "error": self.database_error or "site database unavailable",
            }
            return

        self._emit({"type": "module_start", "module": "username",
                    "sites": len(database.select(categories=categories, names=site_names)),
                    "targets": usernames, "variants": bool(variants)})
        search = UsernameSearch(
            self._client(), database, self.t, progress=self._forward,
            stop_event=self.stop_event, workers=self.config.workers(),
            include_waf=not getattr(self, "skip_waf", False),
        )
        module = search.run(usernames, variants_enabled=bool(variants),
                            max_variants=self.config.max_variants(),
                            categories=categories, site_names=site_names)
        run["modules"]["username"] = module

        entries = entries_from_username_module(module)
        for username in usernames:
            diff = history.diff("username", username, entries)
            if diff["new"] or diff["gone"] or diff["changed"]:
                run["history"]["new"].extend(diff["new"])
                run["history"]["gone"].extend(diff["gone"])
                run["history"]["changed"].extend(diff["changed"])
                run["history"]["previous_at"] = diff["previous_at"] or run["history"]["previous_at"]
                run["history"]["first_run"] = False
            history.save("username", username, entries)
        self._emit({"type": "module_done", "module": "username",
                    "summary": module.get("summary", {})})

    def _run_email(self, run, emails):
        self._emit({"type": "module_start", "module": "email", "targets": emails})
        checker = EmailCheck(self._client(), self.config.hibp_key(), self.t)
        results = [checker.run(email) for email in emails]
        module = {
            "module": "email",
            "targets": [{"value": email, "kind": "original"} for email in emails],
            "results": results,
            "summary": {
                "breaches": sum(item.get("summary", {}).get("breaches", 0) for item in results),
                "breach_enabled": any(item.get("summary", {}).get("breach_enabled") for item in results),
                "deliverable": all(item.get("summary", {}).get("deliverable") for item in results),
            },
        }
        if len(results) == 1:
            first = dict(results[0])
            first.pop("summary", None)
            module.update(first)
        run["modules"]["email"] = module
        self._emit({"type": "module_done", "module": "email",
                    "summary": run["modules"]["email"]["summary"]})

    def _run_domain(self, run, domains, tls, http_probe):
        self._emit({"type": "module_start", "module": "domain", "targets": domains})
        checker = DomainCheck(self._client(), self.t)
        results = [checker.run(domain, want_tls=tls, want_http=http_probe)
                   for domain in domains]
        module = {
            "module": "domain",
            "targets": [{"value": domain, "kind": "original"} for domain in domains],
            "results": results,
            "summary": {
                "domain_records": sum(
                    len([value for key, value in item.get("dns", {}).items()
                         if isinstance(value, dict) and value.get("records")])
                    for item in results),
            },
        }
        if len(results) == 1:
            first = dict(results[0])
            first.pop("summary", None)
            module.update(first)
        run["modules"]["domain"] = module
        self._emit({"type": "module_done", "module": "domain",
                    "summary": run["modules"]["domain"]["summary"]})

    def _run_image(self, run, images, geocode):
        self._emit({"type": "module_start", "module": "image", "targets": images})
        module = ImageInfo(self._client(), self.t, geocode=geocode, lang=self.t.lang)
        results = [module.run(image) for image in images]
        entry = {
            "module": "image",
            "targets": [{"value": image, "kind": "original"} for image in images],
            "results": results,
            "summary": {"image_gps": any(item.get("summary", {}).get("has_gps") for item in results)},
        }
        if len(results) == 1:
            first = dict(results[0])
            first.pop("summary", None)
            entry.update(first)
        run["modules"]["image"] = entry
        self._emit({"type": "module_done", "module": "image",
                    "summary": run["modules"]["image"]["summary"]})

    def _forward(self, event):
        self._emit(event)

    # -- summary -------------------------------------------------------------
    def _summary(self, run):
        modules = run.get("modules", {})
        username = modules.get("username", {})
        summary = {
            "duration": run["meta"]["duration"],
            "new": len(run.get("history", {}).get("new", []) or []),
            "gone": len(run.get("history", {}).get("gone", []) or []),
        }
        if username:
            module_summary = username.get("summary", {})
            summary.update({
                "checked": module_summary.get("checked", 0),
                "found": module_summary.get("found", 0),
                "blocked": module_summary.get("blocked", 0),
                "errors": module_summary.get("errors", 0),
                "variants": max(0, len(username.get("targets", [])) - 1),
            })
        email = modules.get("email", {})
        if email:
            summary["breaches"] = email.get("summary", {}).get("breaches", 0)
        domain = modules.get("domain", {})
        if domain:
            summary["domain_records"] = domain.get("summary", {}).get("domain_records", 0)
        image = modules.get("image", {})
        if image:
            summary["image_gps"] = image.get("summary", {}).get("image_gps", False)
        return summary


def describe_run(run, t):
    """One line summary used by both interfaces after a run finishes."""
    summary = run.get("summary", {})
    if "checked" in summary:
        return "%s %d / %s %d / %s %d" % (
            t("sum.checked"), summary.get("checked", 0),
            t("sum.found"), summary.get("found", 0),
            t("sum.blocked"), summary.get("blocked", 0),
        )
    return "%s %s" % (t("sum.duration"), format_duration(summary.get("duration", 0)))
