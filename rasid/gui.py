# Copyright (c) 2026 kheetdev. All rights reserved.
# Licensed under the PolyForm Strict License 1.0.0. See LICENSE.

"""Tk interface.

The window is laid out like a terminal tool: dark background, monospace text,
bracketed status lines, a progress bar made of blocks. Everything the terminal
interface can do is reachable from here, and both write the same reports.
"""

import os
import queue
import threading
import time

from . import __version__, REPO_URL
from .arabic import Shaper
from .config import Config
from .core import RunEngine
from .i18n import Translator, category as category_label
from .theme import PALETTE, accent_colors, arabic_family, banner_lines, mono_family
from .util import format_duration, humanize_count, open_in_browser, open_folder, truncate

BOOT_LINES = (
    ("boot.config", ""),
    ("boot.sites", "sites"),
    ("boot.net", "threads"),
    ("boot.ui", "gui"),
    ("boot.ready", ""),
)

STATUS_TAG = {
    "found": "found",
    "not_found": "missing",
    "blocked": "blocked",
    "error": "error",
    "skipped": "missing",
}


class RasidApp:
    """Main window. One instance per process."""

    def __init__(self, config=None, translator=None, args=None):
        import tkinter as tk
        from tkinter import ttk

        self.tk = tk
        self.ttk = ttk
        self.config = config or Config.load()
        self.t = translator or Translator(self.config.get("lang"))
        self.args = args
        self.shape = Shaper(self.config.get("shaping"))
        self.engine = None
        self.queue = queue.Queue()
        self.worker = None
        self.last_run = None
        self.started = 0.0
        self._boot_after = None
        self._poll_after = None

        accent = accent_colors(self.config.get("accent"))
        self.palette = dict(PALETTE)
        self.palette.update(accent)

        self.root = tk.Tk()
        self.root.title("RASID")
        self.root.configure(bg=self.palette["bg"])
        self.root.geometry("1180x790")
        self.root.minsize(940, 640)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self._make_fonts()
        self._make_styles()
        self._build()
        self._boot()

    # -- setup ---------------------------------------------------------------
    def _make_fonts(self):
        tk = self.tk
        import tkinter.font as tkfont
        mono = mono_family()
        arabic = arabic_family()
        # Tk on X11 has no per glyph fallback, so widgets that show Arabic use
        # a family that has Arabic coverage. Windows and macOS fall back by
        # themselves, so the monospace face is kept there.
        data_family = arabic if self.shape.enabled else mono
        self.font_mono = tkfont.Font(family=mono, size=10)
        self.font_mono_small = tkfont.Font(family=mono, size=9)
        self.font_mono_tiny = tkfont.Font(family=mono, size=8)
        self.font_mono_big = tkfont.Font(family=mono, size=13, weight="bold")
        self.font_data = tkfont.Font(family=data_family, size=9)
        self.font_data_tiny = tkfont.Font(family=data_family, size=8)
        self.font_label = tkfont.Font(family=arabic, size=10)
        self.font_label_bold = tkfont.Font(family=arabic, size=10, weight="bold")
        self.font_title = tkfont.Font(family=arabic, size=15, weight="bold")
        self.font_button = tkfont.Font(family=arabic, size=11, weight="bold")

    def _make_styles(self):
        style = self.ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except self.tk.TclError:
            pass
        p = self.palette
        style.configure("Treeview",
                        background=p["panel"], fieldbackground=p["panel"],
                        foreground=p["text"], bordercolor=p["border"], borderwidth=0,
                        rowheight=23, font=self.font_data)
        style.configure("Treeview.Heading",
                        background=p["bg_alt"], foreground=p["accent_dim"],
                        borderwidth=0, relief="flat",
                        font=self.font_data_tiny)
        style.map("Treeview.Heading", background=[("active", p["panel"])])
        style.map("Treeview", background=[("selected", "#16281f")],
                  foreground=[("selected", p["white"])])
        style.configure("Vertical.TScrollbar", background=p["panel"], troughcolor=p["bg"],
                        bordercolor=p["bg"], arrowcolor=p["text_dim"], relief="flat")
        style.configure("TCheckbutton", background=p["panel"], foreground=p["text"],
                        font=self.font_label, focuscolor=p["panel"])
        style.map("TCheckbutton", background=[("active", p["panel"])])
        style.configure("TCombobox", fieldbackground=p["bg_alt"], background=p["panel"],
                        foreground=p["text"], arrowcolor=p["accent"])
        style.configure("TPanedwindow", background=p["bg"])

    # -- widgets -------------------------------------------------------------
    def _label(self, parent, text, font=None, fg=None, bg=None, **kwargs):
        return self.tk.Label(parent, text=self.shape(text),
                             font=font or self.font_label,
                             fg=fg or self.palette["text"],
                             bg=bg or self.palette["panel"],
                             anchor="e" if self.t.is_arabic else "w",
                             justify="right" if self.t.is_arabic else "left",
                             **kwargs)

    def _entry(self, parent, width=22, show=None):
        entry = self.tk.Entry(
            parent, width=width, font=self.font_mono, show=show or "",
            bg=self.palette["bg_alt"], fg=self.palette["text"],
            insertbackground=self.palette["accent"], relief="flat", bd=0,
            highlightthickness=1, highlightbackground=self.palette["border"],
            highlightcolor=self.palette["accent"],
        )
        return entry

    def _button(self, parent, text, command, primary=False, width=12):
        p = self.palette
        return self.tk.Button(
            parent, text=self.shape(text), command=command, font=self.font_button,
            bg=p["accent_dim"] if primary else p["panel"],
            fg=p["bg"] if primary else p["accent"],
            activebackground=p["accent"], activeforeground=p["bg"],
            relief="flat", bd=0, padx=10, pady=6, width=width,
            highlightthickness=1,
            highlightbackground=p["accent_dim"] if primary else p["border"],
            cursor="hand2", disabledforeground=p["text_dim"],
        )

    def _build(self):
        tk = self.tk
        p = self.palette
        for child in self.root.winfo_children():
            if getattr(child, "_rasid_overlay", False):
                continue
            child.destroy()

        header = tk.Frame(self.root, bg=p["bg_alt"], height=58)
        header.pack(fill="x", side="top")
        header.pack_propagate(False)
        logo = tk.Label(header, text="RASID", font=self.font_mono_big,
                        fg=p["accent"], bg=p["bg_alt"])
        logo.pack(side="left", padx=(16, 8))
        tk.Label(header, text=self.shape("راصد"), font=self.font_title,
                 fg=p["text"], bg=p["bg_alt"]).pack(side="left")
        tk.Label(header, text="v%s" % __version__, font=self.font_mono_tiny,
                 fg=p["text_dim"], bg=p["bg_alt"]).pack(side="left", padx=(10, 0))
        tk.Label(header, text=self.shape(self.t("app.tagline")),
                 font=self.font_mono_tiny, fg=p["text_dim"],
                 bg=p["bg_alt"]).pack(side="left", padx=(18, 0))

        right = tk.Frame(header, bg=p["bg_alt"])
        right.pack(side="right", padx=12)
        self._button(right, "AR" if self.t.is_arabic else "EN", self.toggle_lang,
                     width=4).pack(side="right", padx=4)
        self._button(right, self.t("nav.about"), self.show_about, width=6).pack(side="right", padx=4)
        self._button(right, self.t("opt.accent"), self.toggle_accent, width=6).pack(side="right", padx=4)

        body = tk.Frame(self.root, bg=p["bg"])
        body.pack(fill="both", expand=True, padx=12, pady=(10, 12))

        left = tk.Frame(body, bg=p["panel"], width=372,
                        highlightthickness=1, highlightbackground=p["border"])
        left.pack(side="right" if self.t.is_arabic else "left", fill="y")
        left.pack_propagate(False)
        right_panel = tk.Frame(body, bg=p["bg"])
        right_panel.pack(side="left" if self.t.is_arabic else "right",
                         fill="both", expand=True, padx=(12, 0) if not self.t.is_arabic else (0, 12))

        self._build_form(left)
        self._build_output(right_panel)

    def _section(self, parent, title):
        p = self.palette
        frame = self.tk.Frame(parent, bg=p["panel"])
        frame.pack(fill="x", padx=12, pady=(12, 0))
        line = self.tk.Frame(frame, bg=p["panel"])
        line.pack(fill="x")
        self.tk.Label(line, text=self.shape(title), font=self.font_label_bold,
                      fg=p["accent"], bg=p["panel"]).pack(
            side="right" if self.t.is_arabic else "left")
        self.tk.Frame(frame, bg=p["border"], height=1).pack(fill="x", pady=(4, 8))
        return frame

    def _field(self, parent, label, variable, show=None, browse=None):
        p = self.palette
        row = self.tk.Frame(parent, bg=p["panel"])
        row.pack(fill="x", pady=3)
        self._label(row, label, font=self.font_label, fg=p["text_dim"]).pack(
            side="right" if self.t.is_arabic else "left", padx=(0, 8))
        entry = self._entry(row, show=show)
        entry.configure(textvariable=variable)
        if browse:
            self._button(row, self.t("btn.browse"), browse, width=5).pack(
                side="left" if self.t.is_arabic else "right", padx=(4, 0))
        entry.pack(side="left" if self.t.is_arabic else "right", fill="x", expand=True)
        return entry

    def _build_form(self, parent):
        tk = self.tk
        p = self.palette
        self.var_username = tk.StringVar()
        self.var_email = tk.StringVar()
        self.var_domain = tk.StringVar()
        self.var_image = tk.StringVar()
        self.var_variants = tk.BooleanVar(value=bool(self.config.get("variants")))
        self.var_threads = tk.StringVar(value=str(self.config.get("threads")))
        self.var_timeout = tk.StringVar(value=str(self.config.get("timeout")))
        self.var_proxy = tk.StringVar(value=str(self.config.get("proxy") or ""))
        self.var_agent = tk.StringVar(value=str(self.config.get("user_agent") or ""))
        self.var_hibp = tk.StringVar(value="")

        targets = self._section(parent, self.t("field.targets"))
        self._field(targets, self.t("field.username"), self.var_username)
        self._field(targets, self.t("field.email"), self.var_email)
        self._field(targets, self.t("field.domain"), self.var_domain)
        self._field(targets, self.t("field.image_path"), self.var_image, browse=self.pick_image)

        options = self._section(parent, self.t("nav.settings"))
        check = self.ttk.Checkbutton(options, text=self.shape(self.t("opt.variants")),
                                     variable=self.var_variants, style="TCheckbutton")
        check.pack(anchor="e" if self.t.is_arabic else "w", pady=2)
        self._label(options, self.t("opt.variants_hint"), font=self.font_mono_tiny,
                    fg=p["text_dim"]).pack(fill="x")
        self._field(options, self.t("opt.threads"), self.var_threads)
        self._field(options, self.t("opt.timeout"), self.var_timeout)
        self._field(options, self.t("opt.proxy"), self.var_proxy)
        self._field(options, self.t("opt.user_agent"), self.var_agent)
        self._field(options, self.t("opt.hibp"), self.var_hibp, show="\u2022")

        actions = tk.Frame(parent, bg=p["panel"])
        actions.pack(fill="x", padx=12, pady=(16, 6))
        self.btn_run = self._button(actions, self.t("btn.run"), self.start_run,
                                    primary=True, width=10)
        self.btn_run.pack(side="right" if self.t.is_arabic else "left", fill="x", expand=True)
        self.btn_stop = self._button(actions, self.t("btn.stop"), self.stop_run, width=8)
        self.btn_stop.pack(side="right" if self.t.is_arabic else "left",
                           fill="x", expand=True, padx=(6, 0) if not self.t.is_arabic else (0, 6))
        self.btn_stop.configure(state="disabled")

        reports = tk.Frame(parent, bg=p["panel"])
        reports.pack(fill="x", padx=12, pady=(2, 12), side="bottom")
        self.btn_report = self._button(reports, self.t("btn.report"), self.open_report, width=12)
        self.btn_report.pack(side="right" if self.t.is_arabic else "left", fill="x", expand=True)
        self.btn_report.configure(state="disabled")
        self._button(reports, self.t("btn.folder"), self.open_reports_folder, width=12).pack(
            side="right" if self.t.is_arabic else "left", fill="x", expand=True,
            padx=(6, 0) if not self.t.is_arabic else (0, 6))

        footer = self.tk.Label(parent, text=self.shape(self.t("boot.scope")),
                               font=self.font_mono_tiny, fg=p["text_dim"], bg=p["panel"],
                               wraplength=330, justify="right" if self.t.is_arabic else "left")
        footer.pack(fill="x", padx=12, pady=(0, 8), side="bottom")

    def _build_output(self, parent):
        tk = self.tk
        p = self.palette

        log_frame = tk.Frame(parent, bg=p["panel"],
                             highlightthickness=1, highlightbackground=p["border"])
        log_frame.pack(fill="both", expand=False, side="top")
        head = tk.Frame(log_frame, bg=p["panel"])
        head.pack(fill="x", padx=8, pady=(6, 0))
        tk.Label(head, text="LOG", font=self.font_mono_tiny, fg=p["accent_dim"],
                 bg=p["panel"]).pack(side="left")
        self.lbl_clock = tk.Label(head, text="", font=self.font_mono_tiny,
                                  fg=p["text_dim"], bg=p["panel"])
        self.lbl_clock.pack(side="right")
        self.log = tk.Text(log_frame, height=9, bg=p["bg"], fg=p["text"],
                           font=self.font_data, relief="flat", bd=0,
                           insertbackground=p["accent"], wrap="word",
                           padx=8, pady=6, highlightthickness=0)
        self.log.pack(fill="both", expand=True, padx=1, pady=(4, 1))
        self.log.configure(state="disabled")
        self.log.tag_configure("ok", foreground=p["accent"])
        self.log.tag_configure("dim", foreground=p["text_dim"])
        self.log.tag_configure("warn", foreground=p["amber"])
        self.log.tag_configure("bad", foreground=p["red"])
        self.log.tag_configure("info", foreground=p["blue"])

        table_frame = tk.Frame(parent, bg=p["panel"],
                               highlightthickness=1, highlightbackground=p["border"])
        table_frame.pack(fill="both", expand=True, side="top", pady=(10, 0))

        columns = ("site", "category", "status", "name", "followers", "url")
        self.tree = self.ttk.Treeview(table_frame, columns=columns, show="headings",
                                      selectmode="browse")
        headings = {
            "site": self.t("col.site"), "category": self.t("col.category"),
            "status": self.t("col.status"), "name": self.t("col.name"),
            "followers": self.t("col.followers"), "url": self.t("col.url"),
        }
        widths = {"site": 118, "category": 78, "status": 72, "name": 150,
                  "followers": 74, "url": 210}
        for key in columns:
            self.tree.heading(key, text=self.shape(headings[key]))
            self.tree.column(key, width=widths[key],
                             anchor="e" if self.t.is_arabic else "w",
                             stretch=(key in ("url", "name")))
        self.tree.tag_configure("found", foreground=p["accent"])
        self.tree.tag_configure("missing", foreground=p["text_dim"])
        self.tree.tag_configure("blocked", foreground=p["amber"])
        self.tree.tag_configure("error", foreground=p["red"])
        scroll = self.ttk.Scrollbar(table_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        scroll.pack(side="left" if self.t.is_arabic else "right", fill="y")
        self.tree.pack(side="right" if self.t.is_arabic else "left",
                       fill="both", expand=True, padx=(1, 0), pady=1)
        self.tree.bind("<Double-1>", self._open_selected)

        bar = tk.Frame(parent, bg=p["bg"])
        bar.pack(fill="x", side="bottom", pady=(8, 0))
        self.canvas = tk.Canvas(bar, height=16, bg=p["bg"], highlightthickness=0)
        self.canvas.pack(fill="x")
        self.lbl_counts = tk.Label(bar, text="", font=self.font_mono_small,
                                   fg=p["text_dim"], bg=p["bg"])
        self.lbl_counts.pack(fill="x", pady=(4, 0))
        self._draw_bar(0, 0)

    # -- boot ----------------------------------------------------------------
    def _boot(self):
        tk = self.tk
        p = self.palette
        overlay = tk.Frame(self.root, bg=p["bg"])
        overlay._rasid_overlay = True
        overlay.place(relx=0, rely=0, relwidth=1, relheight=1)
        text = tk.Text(overlay, bg=p["bg"], fg=p["accent"], font=self.font_mono,
                       relief="flat", bd=0, padx=26, pady=22, highlightthickness=0)
        text.pack(fill="both", expand=True)
        text.tag_configure("dim", foreground=p["text_dim"])
        text.tag_configure("ok", foreground=p["accent"])
        text.tag_configure("title", foreground=p["white"])
        text.insert("end", "\n".join(banner_lines()) + "\n", "ok")
        text.insert("end", "  %s %s   %s\n\n" % (self.t("app.name"), __version__,
                                                 self.t("app.tagline")), "dim")
        text.configure(state="disabled")
        self._boot_overlay = overlay
        self._boot_text = text
        self._boot_index = 0
        self.root.after(120, self._boot_step)

    def _boot_step(self):
        lines = [
            (self.t("boot.config"), os.path.expanduser("~/.rasid/config.json")),
            (self.t("boot.sites", count=self._site_count()), self.config.sites_file()),
            (self.t("boot.net", threads=self.config.workers()), ""),
            (self.t("boot.ui", mode=self.t("boot.gui")), ""),
            (self.t("boot.ready"), ""),
        ]
        if self._boot_index >= len(lines):
            if self._boot_overlay is not None:
                self._boot_overlay.destroy()
                self._boot_overlay = None
            self._log("ok", self.t("boot.ready"))
            self._log("dim", self.t("about.disclaimer"))
            return
        label, detail = lines[self._boot_index]
        self._boot_index += 1
        self._boot_text.configure(state="normal")
        self._boot_text.insert("end", "  [ ok ] %s %s\n" % (
            label, truncate(detail, 56) if detail else ""), "dim")
        self._boot_text.see("end")
        self._boot_text.configure(state="disabled")
        self.root.after(110, self._boot_step)

    def _site_count(self):
        try:
            from .sites import SiteDatabase
            return len(SiteDatabase.load(self.config.sites_file()))
        except Exception:
            return 0

    # -- logging -------------------------------------------------------------
    def _log(self, tag, message):
        stamp = time.strftime("%H:%M:%S")
        self.log.configure(state="normal")
        self.log.insert("end", "%s  %s\n" % (stamp, self.shape(message)), tag)
        self.log.see("end")
        self.log.configure(state="disabled")
        self.lbl_clock.configure(text=stamp)

    def _draw_bar(self, done, total):
        p = self.palette
        self.canvas.delete("all")
        width = max(200, self.canvas.winfo_width())
        blocks = max(20, int((width - 8) / 8))
        filled = 0 if not total else int(blocks * done / total)
        for index in range(blocks):
            x = 2 + index * 8
            colour = p["accent"] if index < filled else p["border"]
            self.canvas.create_rectangle(x, 3, x + 6, 13, fill=colour, outline="")

    # -- actions -------------------------------------------------------------
    def pick_image(self):
        from tkinter import filedialog
        path = filedialog.askopenfilename(
            title=self.t("field.image_path"),
            filetypes=[("Images", "*.jpg *.jpeg *.heic *.heif *.png *.tif *.tiff"),
                       ("All files", "*.*")],
        )
        if path:
            self.var_image.set(path)

    def toggle_lang(self):
        self.config["lang"] = "en" if self.t.is_arabic else "ar"
        self.t.set_lang(self.config["lang"])
        self.config.save()
        self._build()

    def toggle_accent(self):
        self.config["accent"] = "amber" if self.config.get("accent") == "green" else "green"
        self.config.save()
        accent = accent_colors(self.config.get("accent"))
        self.palette.update(accent)
        self.root.configure(bg=self.palette["bg"])
        self._build()

    def collect_targets(self):
        username = self.var_username.get().strip().lstrip("@")
        email = self.var_email.get().strip()
        domain = self.var_domain.get().strip()
        image = self.var_image.get().strip()
        return {
            "usernames": [username] if username else [],
            "emails": [email] if email else [],
            "domains": [domain] if domain else [],
            "images": [image] if image else [],
        }

    def start_run(self):
        if self.worker and self.worker.is_alive():
            return
        targets = self.collect_targets()
        if not any(targets.values()):
            self._log("warn", self.t("msg.no_target"))
            return

        self.config["threads"] = self.var_threads.get() or self.config.get("threads")
        self.config["timeout"] = self.var_timeout.get() or self.config.get("timeout")
        self.config["proxy"] = self.var_proxy.get().strip()
        self.config["user_agent"] = self.var_agent.get().strip() or self.config.get("user_agent")
        self.config["variants"] = bool(self.var_variants.get())
        if self.var_hibp.get().strip():
            self.config["hibp_key"] = self.var_hibp.get().strip()
        try:
            self.config.save()
        except OSError:
            pass

        self.tree.delete(*self.tree.get_children())
        self._draw_bar(0, 0)
        self.lbl_counts.configure(text="")
        self.btn_run.configure(state="disabled")
        self.btn_stop.configure(state="normal")
        self.btn_report.configure(state="disabled")
        self.started = time.monotonic()
        variants = bool(self.var_variants.get())
        self._log("info", "%s: %s" % (self.t("msg.running"), ", ".join(
            filter(None, targets["usernames"] + targets["emails"] +
                   targets["domains"] + targets["images"]))))

        self.engine = RunEngine(self.config, self.t, progress=self.queue.put)
        self.worker = threading.Thread(target=self._work, args=(targets, variants),
                                       daemon=True)
        self.worker.start()
        self._poll()

    def _work(self, targets, variants):
        try:
            run = self.engine.run(
                usernames=targets["usernames"], emails=targets["emails"],
                domains=targets["domains"], images=targets["images"],
                variants=variants,
            )
            self.last_run = run
            self.queue.put({"type": "engine_done"})
        except Exception as exc:  # keep the window alive on any failure
            self.queue.put({"type": "crash", "error": "%s: %s" % (type(exc).__name__, exc)})

    def stop_run(self):
        if self.engine:
            self.engine.stop()
            self._log("warn", self.t("msg.stopped"))
            self.btn_stop.configure(state="disabled")

    def _poll(self):
        try:
            while True:
                event = self.queue.get_nowait()
                self._handle(event)
        except queue.Empty:
            pass
        if self.worker and self.worker.is_alive():
            self._poll_after = self.root.after(90, self._poll)
        else:
            self._finish()

    def _handle(self, event):
        kind = event.get("type")
        if kind == "module_start":
            module = event.get("module")
            label = {
                "username": self.t("nav.search"), "email": self.t("nav.email"),
                "domain": self.t("nav.domain"), "image": self.t("nav.image"),
            }.get(module, module)
            self._log("info", "%s ..." % label)
        elif kind == "result":
            self._add_row(event["row"])
            self._draw_bar(event.get("done", 0), event.get("total", 0))
            elapsed = format_duration(time.monotonic() - self.started)
            self.lbl_counts.configure(text="%d/%d   %s" % (
                event.get("done", 0), event.get("total", 0), elapsed))
        elif kind == "module_done":
            summary = event.get("summary", {})
            if event.get("module") == "username":
                self._log("ok", "%s: %s %d, %s %d" % (
                    self.t("msg.done"), self.t("sum.found"), summary.get("found", 0),
                    self.t("sum.blocked"), summary.get("blocked", 0)))
            elif event.get("module") == "email" and not summary.get("breach_enabled"):
                self._log("dim", self.t("msg.no_key"))
        elif kind == "warning":
            self._log("warn", event.get("message", ""))
        elif kind == "crash":
            self._log("bad", event.get("error", "error"))

    def _add_row(self, row):
        profile = row.get("profile") or {}
        status = self.t("status." + row["status"]) if row["status"] in (
            "found", "not_found", "blocked", "error", "skipped") else row["status"]
        if row["status"] == "found" and profile.get("state") == "private":
            status = self.t("status.private")
        values = (
            row.get("site", ""),
            self.shape(category_label(self.t, row.get("category", ""))),
            self.shape(status),
            truncate(profile.get("display_name", ""), 40),
            humanize_count(profile.get("followers")) if profile.get("followers") else "",
            row.get("url", ""),
        )
        self.tree.insert("", "end", values=values, tags=(STATUS_TAG.get(row["status"], "missing"),))

    def _finish(self):
        self.btn_run.configure(state="normal")
        self.btn_stop.configure(state="disabled")
        self._draw_bar(1, 1)
        elapsed = format_duration(time.monotonic() - self.started)
        self.lbl_counts.configure(text="%s   %s" % (self.t("msg.done"), elapsed))
        reports = (self.last_run or {}).get("reports") or {}
        if reports.get("html"):
            self.btn_report.configure(state="normal")
            self._log("ok", "%s %s" % (self.t("msg.report_written"), reports["html"]))
        history = (self.last_run or {}).get("history") or {}
        if history.get("new"):
            self._log("ok", "%s: %s" % (self.t("sum.new"), ", ".join(history["new"][:6])))
        elif history.get("first_run") is False and not history.get("new"):
            self._log("dim", self.t("sum.gone") if history.get("gone") else "")

    # -- report helpers ------------------------------------------------------
    def _report_path(self):
        if not self.last_run:
            return ""
        return (self.last_run.get("reports") or {}).get("html", "")

    def open_report(self):
        path = self._report_path()
        if path and os.path.isfile(path):
            open_in_browser(path)

    def open_reports_folder(self):
        open_folder(self.config.report_dir())

    def _open_selected(self, _event=None):
        selection = self.tree.selection()
        if not selection:
            return
        values = self.tree.item(selection[0], "values")
        if len(values) >= 6 and values[5]:
            open_in_browser(values[5])

    def show_about(self):
        tk = self.tk
        p = self.palette
        window = tk.Toplevel(self.root)
        window.title(self.t("about.title"))
        window.configure(bg=p["panel"])
        window.geometry("620x520")
        window.transient(self.root)
        text = tk.Text(window, bg=p["bg"], fg=p["text"], font=self.font_mono_small,
                       relief="flat", bd=0, padx=16, pady=14, wrap="word",
                       highlightthickness=0)
        text.pack(fill="both", expand=True)
        text.tag_configure("title", foreground=p["accent"], font=self.font_mono_big)
        text.tag_configure("dim", foreground=p["text_dim"])
        text.tag_configure("warn", foreground=p["amber"])
        text.insert("end", "\n".join(banner_lines()) + "\n", "title")
        text.insert("end", "%s %s\n\n" % (self.t("app.name"), __version__), "dim")
        text.insert("end", self.shape(self.t("about.scope")) + "\n\n")
        text.insert("end", self.shape(self.t("about.disclaimer")) + "\n\n")
        text.insert("end", self.shape(self.t("about.no_faces")) + "\n\n", "warn")
        text.insert("end", self.t("about.license") + "\n", "dim")
        text.insert("end", self.t("about.copyright") + "\n", "dim")
        text.insert("end", REPO_URL + "\n", "dim")
        text.configure(state="disabled")
        self._button(window, self.t("btn.close"), window.destroy, width=10).pack(pady=10)

    # -- lifecycle -----------------------------------------------------------
    def _on_close(self):
        if self.engine:
            self.engine.stop()
        self.root.destroy()

    def set_targets(self, **kwargs):
        """Used by the screenshot harness and by scripted runs."""
        if "username" in kwargs:
            self.var_username.set(kwargs["username"])
        if "email" in kwargs:
            self.var_email.set(kwargs["email"])
        if "domain" in kwargs:
            self.var_domain.set(kwargs["domain"])
        if "image" in kwargs:
            self.var_image.set(kwargs["image"])

    def run(self):
        self.root.mainloop()


def main(config, translator=None, args=None):
    app = RasidApp(config, translator, args)
    app.run()
    return 0
