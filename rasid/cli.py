# Copyright (c) 2026 kheetdev. All rights reserved.
# Licensed under the PolyForm Strict License 1.0.0. See LICENSE.

"""Terminal interface.

Used on Linux, macOS without a display and on Termux. Prints a boot sequence,
one status line per checked site, a progress bar that redraws in place, and a
summary at the end. Colour is dropped automatically when output is piped.
"""

import os
import shutil
import sys
import time

from . import __version__, REPO_URL
from .config import Config
from .core import RunEngine
from .i18n import Translator, category as category_label
from .sites import DEFAULT_UPDATE_URL, SiteDatabase, SiteError, update_database
from .theme import Ansi, banner_lines, status_tag, supports_color
from .util import (HttpClient, format_duration, humanize_count, open_in_browser,
                   open_folder, truncate)

TAG_COLOURS = {
    "found": "ok",
    "not_found": "dim",
    "blocked": "warn",
    "error": "bad",
    "skipped": "dim",
}


class TerminalUI:
    """Everything the console does."""

    def __init__(self, config=None, translator=None, color=None, stream=None):
        self.config = config or Config.load()
        self.t = translator or Translator(self.config.get("lang"))
        self.stream = stream or sys.stdout
        if color is None:
            color = supports_color(self.stream)
        self.ansi = Ansi(color)
        self.color = color
        self.engine = None
        self.last_run = None
        self.bar_visible = False

    # -- output helpers ------------------------------------------------------
    def width(self):
        try:
            return max(60, min(120, shutil.get_terminal_size((100, 24)).columns))
        except OSError:
            return 100

    def write(self, text=""):
        self.stream.write(text + "\n")
        self.stream.flush()

    def rule(self, char="-"):
        self.write(self.ansi.dim(char * self.width()))

    def clear_bar(self):
        if self.bar_visible and self.color:
            self.stream.write("\r\033[K")
            self.stream.flush()
            self.bar_visible = False

    def status_line(self, kind, left, middle="", right=""):
        """[ ok ] left  middle  right, columns padded to the terminal width."""
        tag = status_tag(kind)
        colour = TAG_COLOURS.get(kind, "dim")
        painted = getattr(self.ansi, colour)(tag)
        body = " %s %s" % (painted, left)
        room = self.width() - len(tag) - len(left) - 3
        if middle and room > 12:
            body += " " * max(1, room - len(middle) - len(right))
            body += self.ansi.dim(middle)
        if right:
            body += "  " + right
        self.clear_bar()
        self.write(body)

    def progress(self, done, total, started):
        if not self.color or total <= 0:
            return
        width = max(20, min(40, self.width() - 46))
        filled = int(width * done / total)
        bar = "#" * filled + "-" * (width - filled)
        percent = int(100 * done / total)
        elapsed = format_duration(time.monotonic() - started)
        line = "%s [%s] %d/%d %3d%% %s" % (
            self.ansi.ok("::"), bar, done, total, percent, self.ansi.dim(elapsed))
        self.stream.write("\r\033[K" + line)
        self.stream.flush()
        self.bar_visible = True

    # -- boot ----------------------------------------------------------------
    def boot(self, mode="cli", sites=0):
        self.write()
        for line in banner_lines():
            self.write(self.ansi.ok(line))
        self.write(self.ansi.dim(" %s %s  %s" % (self.t("app.name"), __version__,
                                                 self.t("app.tagline"))))
        self.write()
        lines = [
            (self.t("boot.config"), os.path.expanduser("~/.rasid/config.json")),
            (self.t("boot.sites", count=sites), self.config.sites_file()),
            (self.t("boot.net", threads=self.config.workers()), ""),
            (self.t("boot.ui", mode=self.t("boot." + mode)), ""),
        ]
        for label, detail in lines:
            self.write(" %s %s %s" % (self.ansi.ok(status_tag("ok")), label,
                                      self.ansi.dim(truncate(detail, 52)) if detail else ""))
            time.sleep(0.05)
        self.write(" %s %s" % (self.ansi.ok(status_tag("ok")), self.t("boot.ready")))
        self.write(" %s %s" % (self.ansi.dim(status_tag("info")),
                               self.ansi.dim(self.t("boot.scope"))))
        self.write()

    # -- run -----------------------------------------------------------------
    def run_targets(self, usernames=None, emails=None, domains=None, images=None,
                    variants=None, categories=None, sites=None, geocode=True):
        """Run the engine with console progress, then print the summary."""
        started = time.monotonic()
        total = 0

        def on_event(event):
            nonlocal total
            kind = event.get("type")
            if kind == "module_start":
                module = event.get("module")
                if module == "username":
                    total = event.get("total", 0) or self._plan_total(event)
                    self.write()
                    self.write(" %s %s %s" % (
                        self.ansi.ok(status_tag("run")),
                        self.t("msg.running"),
                        self.ansi.dim("%s (%d)" % (self.t("nav.search"),
                                                   event.get("sites", 0)))))
                    self.rule()
                else:
                    self.write(" %s %s" % (self.ansi.ok(status_tag("run")),
                                           self._module_name(module)))
            elif kind == "result" and event.get("module") == "username":
                self._print_row(event["row"])
                self.progress(event.get("done", 0), event.get("total", total), started)
            elif kind == "module_done":
                module = event.get("module")
                summary = event.get("summary", {})
                if module == "username":
                    self.clear_bar()
                    self.rule()
                    self.write(" %s %s: %s %d, %s %d, %s %d" % (
                        self.ansi.ok(status_tag("done")), self.t("msg.done"),
                        self.t("sum.found"), summary.get("found", 0),
                        self.t("sum.blocked"), summary.get("blocked", 0),
                        self.t("sum.errors"), summary.get("errors", 0)))
                else:
                    self.write(" %s %s" % (self.ansi.ok(status_tag("done")),
                                           self._module_summary(module, summary)))
            elif kind == "warning":
                self.write(" %s %s" % (self.ansi.warn(status_tag("warn")),
                                       event.get("message", "")))
            elif kind == "writing_reports":
                self.write(" %s %s" % (self.ansi.dim(status_tag("info")),
                                       self.t("report.title")))

        self.engine = RunEngine(self.config, self.t, progress=on_event)
        run = self.engine.run(
            usernames=usernames, emails=emails, domains=domains, images=images,
            variants=variants, categories=categories, site_names=sites, geocode=geocode,
        )
        self.last_run = run
        self.print_summary(run)
        return run

    def _plan_total(self, event):
        return event.get("total", 0)

    def _module_name(self, module):
        return {
            "username": self.t("nav.search"),
            "email": self.t("nav.email"),
            "domain": self.t("nav.domain"),
            "image": self.t("nav.image"),
        }.get(module, module)

    def _module_summary(self, module, summary):
        if module == "email":
            if summary.get("breach_enabled"):
                return "%s: %d" % (self.t("report.breach"), summary.get("breaches", 0))
            return self.t("msg.no_key")
        if module == "domain":
            return "%s: %d" % (self.t("report.dns"), summary.get("domain_records", 0))
        if module == "image":
            return "%s: %s" % (self.t("report.gps"),
                               "yes" if summary.get("image_gps") else "no")
        return ""

    def _print_row(self, row):
        kind = row["status"]
        tag = status_tag(kind)
        colour = TAG_COLOURS.get(kind, "dim")
        profile = row.get("profile") or {}
        host = row.get("url", "").split("//")[-1].split("/")[0]
        left = truncate("%s/%s" % (host, row.get("username", "")), 40)
        middle = truncate(row.get("site", ""), 16)
        bits = []
        if row["status"] == "found":
            if profile.get("display_name"):
                bits.append(truncate(profile["display_name"], 22))
            if profile.get("followers"):
                bits.append("%s %s" % (humanize_count(profile["followers"]),
                                       self.t("col.followers")))
            if profile.get("state") and profile["state"] != "public":
                bits.append(self.t("status." + profile["state"]))
        elif row["status"] == "blocked":
            bits.append(self.t("status.blocked"))
        elif row["status"] == "error":
            bits.append(truncate(row.get("error", "error"), 28))
        right = self.ansi.dim(" | ".join(bits))
        painted = getattr(self.ansi, colour)(tag)
        body = " %s %s" % (painted, left)
        pad = self.width() - len(tag) - len(left) - 3 - len(middle)
        body += " " * max(1, pad) + self.ansi.dim(middle)
        if bits:
            body += "  " + right
        self.clear_bar()
        self.write(body)

    def print_summary(self, run):
        if not run or not run.get("modules"):
            return
        summary = run.get("summary", {})
        self.write()
        self.write(" %s %s" % (self.ansi.bold(self.t("report.summary")),
                               self.ansi.dim(format_duration(summary.get("duration", 0)))))
        self.rule()
        if "checked" in summary:
            self.write("   %-22s %s" % (self.t("sum.checked"), summary.get("checked", 0)))
            self.write("   %-22s %s" % (self.t("sum.found"), self.ansi.ok(str(summary.get("found", 0)))))
            self.write("   %-22s %s" % (self.t("sum.blocked"), self.ansi.warn(str(summary.get("blocked", 0)))))
            self.write("   %-22s %s" % (self.t("sum.errors"), self.ansi.bad(str(summary.get("errors", 0)))))
        history = run.get("history", {})
        if history.get("new"):
            self.write("   %-22s %s" % (self.t("sum.new"),
                                        self.ansi.ok(", ".join(history["new"][:8]))))
        elif history and history.get("first_run"):
            self.write("   %s" % self.ansi.dim(self.t("msg.first_run")))
        if history.get("gone"):
            self.write("   %-22s %s" % (self.t("sum.gone"), ", ".join(history["gone"][:8])))

        email = run.get("modules", {}).get("email")
        if email and not email.get("summary", {}).get("breach_enabled"):
            self.write("   %s" % self.ansi.dim(self.t("msg.no_key")))

        image = run.get("modules", {}).get("image")
        if image and image.get("gps", {}).get("lat") is not None:
            self.write("   %s %.6f, %.6f" % (self.t("report.gps"),
                                             image["gps"]["lat"], image["gps"]["lon"]))
            place = image.get("place", {}).get("display_name")
            if place:
                self.write("   %s %s" % (self.t("report.place"), truncate(place, 60)))
            map_url = image.get("map", {}).get("osm")
            if map_url:
                self.write("   %s %s" % (self.t("image.open_map"), self.ansi.ok(map_url)))

        reports = run.get("reports", {})
        if reports:
            self.write()
            for kind, path in reports.items():
                self.write(" %s %s %s" % (self.ansi.ok(status_tag("ok")),
                                          self.t("msg.report_written"),
                                          self.ansi.bold(path)))
        self.write()

    # -- menus ---------------------------------------------------------------
    def ask(self, label, default=""):
        suffix = " [%s]" % default if default else ""
        try:
            value = input(" %s %s%s: " % (self.ansi.ok(">"), label, self.ansi.dim(suffix)))
        except (EOFError, KeyboardInterrupt):
            return ""
        value = value.strip()
        return value or default

    def pause(self):
        try:
            input(self.ansi.dim(" %s ..." % self.t("cli.press_enter")))
        except (EOFError, KeyboardInterrupt):
            pass

    def menu(self):
        """Interactive loop. Returns an exit code."""
        database = self._safe_database()
        self.boot("cli", len(database) if database else 0)
        while True:
            self.write(" %s" % self.ansi.bold(self.t("app.name")))
            options = [
                ("1", self.t("nav.search")),
                ("2", self.t("nav.email")),
                ("3", self.t("nav.domain")),
                ("4", self.t("nav.image")),
                ("5", self.t("nav.settings")),
                ("6", self.t("nav.about")),
                ("q", self.t("nav.quit")),
            ]
            for key, label in options:
                self.write("   %s  %s" % (self.ansi.ok("[%s]" % key), label))
            choice = self.ask(self.t("cli.prompt")).lower()
            if choice in ("q", "0", "exit"):
                self.write(self.ansi.dim(" %s" % self.t("nav.quit")))
                return 0
            if choice == "1":
                username = self.ask(self.t("field.username"))
                if not username:
                    continue
                variants = self.config.get("variants")
                answer = self.ask(self.t("opt.variants") + " (y/n)",
                                  "y" if variants else "n").lower()
                self.run_targets(usernames=[username], variants=answer.startswith("y"))
                self.pause()
            elif choice == "2":
                email = self.ask(self.t("field.email"))
                if email:
                    self.run_targets(emails=[email])
                    self.pause()
            elif choice == "3":
                domain = self.ask(self.t("field.domain"))
                if domain:
                    self.run_targets(domains=[domain])
                    self.pause()
            elif choice == "4":
                path = self.ask(self.t("field.image_path"))
                if path:
                    self.run_targets(images=[path])
                    self.pause()
            elif choice == "5":
                self.settings_menu()
            elif choice == "6":
                self.about()
                self.pause()
            else:
                self.write(" %s" % self.ansi.warn(self.t("cli.invalid")))

    def settings_menu(self):
        while True:
            self.write()
            self.write(" %s" % self.ansi.bold(self.t("nav.settings")))
            items = [
                ("1", self.t("opt.lang"), self.config.get("lang")),
                ("2", self.t("opt.threads"), self.config.get("threads")),
                ("3", self.t("opt.timeout"), self.config.get("timeout")),
                ("4", self.t("opt.host_delay"), self.config.get("host_delay")),
                ("5", self.t("opt.proxy"), self.config.get("proxy") or "-"),
                ("6", self.t("opt.user_agent"), truncate(self.config.get("user_agent"), 30)),
                ("7", self.t("opt.hibp"), "set" if self.config.hibp_key() else "-"),
                ("8", self.t("opt.variants"), "yes" if self.config.get("variants") else "no"),
                ("9", self.t("btn.update_sites"), ""),
                ("b", self.t("nav.back"), ""),
            ]
            for key, label, value in items:
                self.write("   %s  %-28s %s" % (self.ansi.ok("[%s]" % key), label,
                                                self.ansi.dim(str(value))))
            choice = self.ask(self.t("cli.prompt")).lower()
            if choice == "b":
                return
            if choice == "1":
                lang = self.ask(self.t("opt.lang") + " (ar/en)", self.config.get("lang"))
                self.config["lang"] = "ar" if lang.lower().startswith("ar") else "en"
                self.t.set_lang(self.config["lang"])
            elif choice == "2":
                self.config["threads"] = self.ask(self.t("opt.threads"), str(self.config.get("threads")))
            elif choice == "3":
                self.config["timeout"] = self.ask(self.t("opt.timeout"), str(self.config.get("timeout")))
            elif choice == "4":
                self.config["host_delay"] = self.ask(self.t("opt.host_delay"), str(self.config.get("host_delay")))
            elif choice == "5":
                self.config["proxy"] = self.ask(self.t("opt.proxy"), self.config.get("proxy") or "")
            elif choice == "6":
                self.config["user_agent"] = self.ask(self.t("opt.user_agent"),
                                                     self.config.get("user_agent"))
            elif choice == "7":
                self.config["hibp_key"] = self.ask(self.t("opt.hibp"), "")
            elif choice == "8":
                current = "y" if self.config.get("variants") else "n"
                answer = self.ask(self.t("opt.variants") + " (y/n)", current)
                self.config["variants"] = answer.lower().startswith("y")
            elif choice == "9":
                self.update_sites()
                self.pause()
            if choice in list("12345678"):
                try:
                    self.config.save()
                    self.write(" %s %s" % (self.ansi.ok(status_tag("ok")), self.t("msg.saved")))
                except OSError as exc:
                    self.write(" %s %s" % (self.ansi.bad(status_tag("error")), exc))

    def update_sites(self):
        client = HttpClient(timeout=self.config.timeout(), retries=self.config.retries(),
                            user_agent=self.config.get("user_agent"),
                            proxy=self.config.proxy())
        target = self.config.sites_file()
        try:
            database, backup = update_database(client, DEFAULT_UPDATE_URL, target)
        except SiteError as exc:
            self.write(" %s %s" % (self.ansi.bad(status_tag("error")),
                                   self.t("msg.update_fail", error=exc)))
            return False
        self.write(" %s %s" % (self.ansi.ok(status_tag("ok")),
                               self.t("msg.update_ok", count=len(database))))
        if backup:
            self.write(" %s %s" % (self.ansi.dim(status_tag("info")), backup))
        return True

    def about(self):
        self.write()
        for line in banner_lines():
            self.write(self.ansi.ok(line))
        self.write(" %s %s" % (self.t("app.name"), __version__))
        self.write()
        self.write(" " + self.t("about.scope"))
        self.write(" " + self.t("about.disclaimer"))
        self.write()
        self.write(" " + self.ansi.warn(self.t("about.no_faces")))
        self.write()
        self.write(" %s" % self.t("about.license"))
        self.write(" %s" % self.t("about.copyright"))
        self.write(" %s" % REPO_URL)
        self.write()

    def _safe_database(self):
        try:
            return SiteDatabase.load(self.config.sites_file())
        except SiteError:
            return None


def list_sites(config, translator):
    """Print the database, one line per site."""
    ui = TerminalUI(config, translator)
    database = ui._safe_database()
    if not database:
        ui.write(translator("msg.update_fail", error="database not found"))
        return 1
    ui.write("%s %s (%s)" % (translator("app.name"), database.version, database.updated))
    current = ""
    for site in database:
        if site.category != current:
            current = site.category
            ui.write()
            ui.write(" " + ui.ansi.ok("[" + category_label(translator, current) + "]"))
        flag = ui.ansi.dim("waf") if site.waf else ""
        ui.write("   %-22s %-12s %s %s" % (site.name, site.check, site.url, flag))
    ui.write()
    return 0


def main(config, translator=None, args=None):
    """Entry point for the terminal interface."""
    config = config or Config.load()
    translator = translator or Translator(config.get("lang"))
    ui = TerminalUI(config, translator, color=getattr(args, "color", None))
    if args is not None and getattr(args, "update_sites", False):
        ui.boot("cli", 0)
        return 0 if ui.update_sites() else 1
    targets = {
        "usernames": getattr(args, "username", None) or [],
        "emails": getattr(args, "email", None) or [],
        "domains": getattr(args, "domain", None) or [],
        "images": getattr(args, "image", None) or [],
    }
    if any(targets.values()):
        database = ui._safe_database()
        ui.boot("cli", len(database) if database else 0)
        run = ui.run_targets(
            usernames=targets["usernames"], emails=targets["emails"],
            domains=targets["domains"], images=targets["images"],
            variants=getattr(args, "variants", None),
            categories=getattr(args, "categories", None),
            sites=getattr(args, "sites", None),
            geocode=not getattr(args, "no_geocode", False),
        )
        if getattr(args, "open_report", False):
            path = (run.get("reports") or {}).get("html")
            if path:
                open_in_browser(path)
        return 0 if run.get("modules") else 1
    if getattr(args, "about", False):
        ui.about()
        return 0
    return ui.menu()
