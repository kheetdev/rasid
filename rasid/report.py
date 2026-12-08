# Copyright (c) 2026 kheetdev. All rights reserved.
# Licensed under the PolyForm Strict License 1.0.0. See LICENSE.

"""Reports: a self contained HTML page, plus JSON and CSV exports.

The HTML page carries its own styles, needs no network access and prints the
same information the terminal shows. Arabic output is right to left; the
layout is identical in both languages.
"""

import csv
import html
import io
import os
import time

from . import __version__, REPO_URL
from .i18n import category as category_label
from .theme import banner_lines
from .util import humanize_count, format_duration, safe_filename, truncate

STATUS_CLASS = {
    "found": "s-ok",
    "not_found": "s-dim",
    "blocked": "s-warn",
    "error": "s-bad",
    "skipped": "s-dim",
}

CSS = """
:root{
  --bg:#080b0a; --panel:#0d1211; --panel2:#111816; --line:#1e2a26;
  --fg:#c9e3d4; --dim:#6d8a7c; --ok:#39d97a; --warn:#e8a33d; --bad:#e05555;
  --blue:#5aa9e6;
}
*{box-sizing:border-box}
html,body{margin:0;padding:0;background:var(--bg);color:var(--fg)}
body{
  font:13px/1.55 "Cascadia Mono","Consolas","DejaVu Sans Mono","Liberation Mono",monospace;
  padding:28px 22px 60px; max-width:1180px; margin:0 auto;
  background-image:linear-gradient(rgba(57,217,122,.03) 1px,transparent 1px);
  background-size:100% 3px;
}
a{color:var(--ok);text-decoration:none;border-bottom:1px dotted #1f7f49}
a:hover{color:#8affc0}
pre.banner{color:var(--ok);margin:0 0 6px;font-size:11px;line-height:1;letter-spacing:0;direction:ltr;text-align:left;white-space:pre}
[dir="rtl"] pre.banner{text-align:right}
h1,h2,h3{font-weight:600;letter-spacing:.04em;margin:0}
h1{font-size:19px;color:#eaf5ee}
h2{font-size:14px;color:var(--ok);text-transform:uppercase;letter-spacing:.16em;
   margin:34px 0 10px;padding-bottom:6px;border-bottom:1px solid var(--line)}
h3{font-size:12px;color:var(--dim);text-transform:uppercase;letter-spacing:.14em;margin:18px 0 8px}
.sub{color:var(--dim);font-size:12px;margin-top:6px}
.hdr{display:flex;justify-content:space-between;gap:20px;align-items:flex-start;
     border-bottom:1px solid var(--line);padding-bottom:14px;flex-wrap:wrap}
.meta{color:var(--dim);font-size:12px;text-align:end}
.meta b{color:var(--fg);font-weight:500}
.cards{display:flex;gap:10px;flex-wrap:wrap;margin:18px 0 4px}
.card{background:var(--panel);border:1px solid var(--line);padding:10px 14px;min-width:132px}
.card .k{color:var(--dim);font-size:10px;text-transform:uppercase;letter-spacing:.14em}
.card .v{font-size:20px;color:#eaf5ee;margin-top:2px}
.card .v.ok{color:var(--ok)} .card .v.warn{color:var(--warn)} .card .v.bad{color:var(--bad)}
table{width:100%;border-collapse:collapse;margin:6px 0 4px;font-size:12px}
th{text-align:start;color:var(--dim);font-weight:500;text-transform:uppercase;
   font-size:10px;letter-spacing:.12em;border-bottom:1px solid var(--line);padding:6px 8px}
td{padding:5px 8px;border-bottom:1px solid #131b18;vertical-align:top}
tr:hover td{background:#0f1614}
.s-ok{color:var(--ok)} .s-dim{color:var(--dim)} .s-warn{color:var(--warn)} .s-bad{color:var(--bad)}
.tag{display:inline-block;border:1px solid var(--line);color:var(--dim);font-size:10px;
     padding:0 5px;margin-inline-start:6px;letter-spacing:.08em}
.tag.new{color:var(--ok);border-color:#1f7f49}
.tag.var{color:var(--blue);border-color:#1d3d52}
.kv{width:100%;font-size:12px}
.kv td:first-child{color:var(--dim);width:190px}
.mono{font-family:inherit}
.note{color:var(--dim);font-size:11.5px;border-inline-start:2px solid var(--line);
      padding:6px 10px;margin:10px 0}
.links a{display:inline-block;margin:2px 10px 2px 0}
footer{margin-top:44px;border-top:1px solid var(--line);padding-top:14px;
       color:var(--dim);font-size:11px;display:flex;justify-content:space-between;
       gap:16px;flex-wrap:wrap}
.empty{color:var(--dim);font-size:12px;padding:8px 0}
@media print{body{background:#fff;color:#111}pre.banner{color:#111}}
"""


def _esc(value):
    return html.escape("" if value is None else str(value), quote=True)


def _count(value):
    if value is None or value == "":
        return ""
    return _esc(humanize_count(value))


def _link(url, text=None):
    if not url:
        return ""
    label = _esc(text or url)
    return '<a href="%s" dir="ltr" rel="noreferrer noopener" target="_blank">%s</a>' % (_esc(url), label)


def _status_text(t, status):
    return t("status." + status) if status else ""


def _targets(block):
    """Per target sections for a module, one entry per checked target."""
    results = block.get("results")
    if isinstance(results, list) and results:
        return [item for item in results if isinstance(item, dict)]
    return [block]


class ReportWriter:
    """Builds the three output files for one run."""

    def __init__(self, t, lang="ar"):
        self.t = t
        self.lang = lang
        self.rtl = str(lang).lower().startswith("ar")

    # -- naming --------------------------------------------------------------
    def paths(self, run, directory):
        targets = []
        for module in ("username", "email", "domain", "image"):
            block = run.get("modules", {}).get(module)
            if not block:
                continue
            for target in block.get("targets", []) or []:
                targets.append(str(target.get("value", "")))
            if not block.get("targets"):
                targets.append(str(block.get("target", "")))
        stem = safe_filename("-".join(filter(None, targets[:3])) or "run")
        stamp = time.strftime("%Y%m%d-%H%M%S")
        base = os.path.join(directory, "rasid_%s_%s" % (stem, stamp))
        return {"html": base + ".html", "json": base + ".json", "csv": base + ".csv"}

    def write_all(self, run, directory, formats=("html", "json", "csv")):
        os.makedirs(directory, exist_ok=True)
        paths = self.paths(run, directory)
        written = {}
        if "html" in formats:
            with open(paths["html"], "w", encoding="utf-8") as handle:
                handle.write(self.html(run))
            written["html"] = paths["html"]
        if "json" in formats:
            import json
            with open(paths["json"], "w", encoding="utf-8") as handle:
                json.dump(run, handle, indent=2, ensure_ascii=False)
                handle.write("\n")
            written["json"] = paths["json"]
        if "csv" in formats:
            with open(paths["csv"], "w", encoding="utf-8", newline="") as handle:
                handle.write(self.csv(run))
            written["csv"] = paths["csv"]
        return written

    # -- html ----------------------------------------------------------------
    def html(self, run):
        t = self.t
        meta = run.get("meta", {})
        direction = ' dir="rtl" lang="ar"' if self.rtl else ' dir="ltr" lang="en"'
        parts = [
            "<!DOCTYPE html>",
            "<html%s>" % direction,
            "<head>",
            '<meta charset="utf-8">',
            '<meta name="viewport" content="width=device-width, initial-scale=1">',
            "<title>%s</title>" % _esc(t("report.title")),
            "<style>%s</style>" % CSS,
            "</head>",
            "<body>",
            '<pre class="banner" dir="ltr">%s</pre>' % _esc("\n".join(banner_lines())),
            '<div class="hdr">',
            "<div>",
            "<h1>%s</h1>" % _esc("%s %s" % (t("report.title"), meta.get("version", ""))),
            '<div class="sub">%s</div>' % _esc(self._target_line(run)),
            "</div>",
            '<div class="meta">',
            "%s: <b>%s</b><br>" % (_esc(t("report.generated")), _esc(meta.get("finished", ""))),
            "%s: <b>%s</b><br>" % (_esc(t("sum.duration")), _esc(format_duration(meta.get("duration", 0)))),
            "%s: <b>%s</b>" % (_esc("rasid"), _esc(meta.get("version", ""))),
            "</div>",
            "</div>",
            self._summary_cards(run),
        ]

        username = run.get("modules", {}).get("username")
        if username:
            parts.append(self._username_section(username, run))
        email = run.get("modules", {}).get("email")
        if email:
            for item in _targets(email):
                parts.append(self._email_section(item))
        domain = run.get("modules", {}).get("domain")
        if domain:
            for item in _targets(domain):
                parts.append(self._domain_section(item))
        image = run.get("modules", {}).get("image")
        if image:
            for item in _targets(image):
                parts.append(self._image_section(item))

        parts.append(
            "<footer><div>%s</div><div>%s &middot; %s</div></footer>"
            % (_esc(t("report.footer_note")),
               _esc(t("about.copyright")),
               _link(REPO_URL, "github.com/kheetdev/rasid"))
        )
        parts.append("</body></html>")
        return "\n".join(parts)

    def _target_line(self, run):
        bits = []
        targets = run.get("meta", {}).get("targets", {})
        for module, label in (("username", "field.username"), ("email", "field.email"),
                              ("domain", "field.domain"), ("image", "field.image_path")):
            values = targets.get(module) or []
            if values:
                bits.append("%s: %s" % (self.t(label), ", ".join(values)))
        return " | ".join(bits) if bits else self.t("report.target")

    def _summary_cards(self, run):
        t = self.t
        summary = run.get("summary", {})
        cards = []
        if "checked" in summary:
            cards.append((t("sum.checked"), summary.get("checked"), ""))
            cards.append((t("sum.found"), summary.get("found"), "ok"))
            cards.append((t("sum.blocked"), summary.get("blocked"), "warn"))
            cards.append((t("sum.errors"), summary.get("errors"), "bad"))
        if summary.get("new") is not None:
            cards.append((t("sum.new"), summary.get("new"), "ok" if summary.get("new") else ""))
        if summary.get("variants"):
            cards.append((t("sum.variants"), summary.get("variants"), ""))
        if summary.get("breaches") is not None:
            cards.append((t("report.breach"), summary.get("breaches"),
                          "bad" if summary.get("breaches") else "ok"))
        if summary.get("domain_records"):
            cards.append((t("report.dns"), summary.get("domain_records"), ""))
        if summary.get("image_gps") is not None:
            cards.append((t("report.gps"),
                          t("report.yes") if summary.get("image_gps") else t("report.no"),
                          "ok" if summary.get("image_gps") else ""))
        cards.append((t("sum.duration"), format_duration(run.get("meta", {}).get("duration", 0)), ""))
        html_cards = ['<div class="cards">']
        for label, value, tone in cards:
            html_cards.append(
                '<div class="card"><div class="k">%s</div><div class="v %s">%s</div></div>'
                % (_esc(label), tone, _esc(value if value not in (None, "") else "0"))
            )
        html_cards.append("</div>")
        return "\n".join(html_cards)

    def _username_section(self, block, run):
        t = self.t
        rows = block.get("results", [])
        found = [row for row in rows if row["status"] == "found"]
        blocked = [row for row in rows if row["status"] == "blocked"]
        errors = [row for row in rows if row["status"] == "error"]
        new_sites = set()
        for item in (run.get("history", {}) or {}).get("new", []):
            new_sites.add(item)

        out = ["<h2>%s</h2>" % _esc(t("report.username"))]
        grouped = {}
        for row in found:
            grouped.setdefault(row["category"], []).append(row)

        if not found:
            out.append('<div class="empty">%s</div>' % _esc(t("report.none")))

        for category in sorted(grouped):
            out.append("<h3>%s <span class=\"s-dim\">(%d)</span></h3>"
                       % (_esc(category_label(t, category)), len(grouped[category])))
            out.append("<table><thead><tr>")
            for key in ("col.site", "col.name", "col.status", "col.followers", "col.url"):
                out.append("<th>%s</th>" % _esc(t(key)))
            out.append("</tr></thead><tbody>")
            for row in sorted(grouped[category], key=lambda item: item["site"]):
                profile = row.get("profile") or {}
                status = _status_text(t, row["status"])
                if profile.get("state") == "private":
                    status = t("status.private")
                elif profile.get("state") == "suspended":
                    status = t("status.suspended")
                badge = ""
                if row["site"] in new_sites:
                    badge = '<span class="tag new">%s</span>' % _esc(t("report.new_badge"))
                if row.get("variant") and row["variant"] != "original":
                    badge += '<span class="tag var">%s</span>' % _esc(row["variant"])
                out.append(
                    "<tr><td>%s%s</td><td>%s</td><td class=\"s-ok\">%s</td><td>%s</td><td>%s</td></tr>"
                    % (_esc(row["site"]), badge,
                       _esc(truncate(profile.get("display_name", ""), 60)),
                       _esc(status),
                       _count(profile.get("followers")),
                       _link(row.get("url", "")))
                )
            out.append("</tbody></table>")

        if blocked:
            out.append("<h3>%s (%d)</h3>" % (_esc(t("sum.blocked")), len(blocked)))
            out.append('<div class="note">%s</div>' % _esc(t("report.blocked_note")))
            out.append("<table><tbody>")
            for row in sorted(blocked, key=lambda item: item["site"]):
                out.append("<tr><td>%s</td><td class=\"s-warn\">%s</td><td>%s</td><td>%s</td></tr>"
                           % (_esc(row["site"]), _esc(t("status.blocked")),
                              _esc(row.get("error", "")), _link(row.get("url", ""))))
            out.append("</tbody></table>")

        if errors:
            out.append("<h3>%s (%d)</h3>" % (_esc(t("sum.errors")), len(errors)))
            out.append("<table><tbody>")
            for row in sorted(errors, key=lambda item: item["site"]):
                out.append("<tr><td>%s</td><td class=\"s-bad\">%s</td><td>%s</td></tr>"
                           % (_esc(row["site"]), _esc(row.get("error", "error")),
                              _link(row.get("url", ""))))
            out.append("</tbody></table>")
        return "\n".join(out)

    def _email_section(self, block):
        t = self.t
        out = ["<h2>%s</h2>" % _esc(t("report.email")), "<table class=\"kv\"><tbody>"]
        out.append("<tr><td>%s</td><td>%s</td></tr>" % (_esc(t("field.email")), _esc(block.get("target"))))
        if not block.get("valid"):
            out.append("<tr><td>%s</td><td class=\"s-bad\">%s</td></tr>"
                       % (_esc(t("status.error")), _esc(block.get("error", "invalid"))))
            out.append("</tbody></table>")
            return "\n".join(out)

        mx = block.get("mx", {}).get("records", [])
        hosts = ", ".join("%s (%d)" % (item["host"], item["priority"]) for item in mx) or t("report.none")
        out.append("<tr><td>%s</td><td>%s</td></tr>" % (_esc(t("report.mx")), _esc(hosts)))

        gravatar = block.get("gravatar", {})
        if gravatar.get("exists"):
            detail = gravatar.get("display_name") or gravatar.get("profile_url") or ""
            out.append("<tr><td>%s</td><td>%s</td></tr>"
                       % (_esc(t("report.gravatar")), _link(gravatar.get("url"), detail or gravatar.get("url"))))
        else:
            out.append("<tr><td>%s</td><td class=\"s-dim\">%s</td></tr>"
                       % (_esc(t("report.gravatar")), _esc(t("report.none"))))

        breach = block.get("breach", {})
        if not breach.get("enabled"):
            out.append("<tr><td>%s</td><td class=\"s-dim\">%s</td></tr>"
                       % (_esc(t("report.breach")), _esc(t("msg.no_key"))))
        elif breach.get("error"):
            out.append("<tr><td>%s</td><td class=\"s-bad\">%s</td></tr>"
                       % (_esc(t("report.breach")), _esc(breach["error"])))
        elif not breach.get("count"):
            out.append("<tr><td>%s</td><td class=\"s-ok\">%s</td></tr>"
                       % (_esc(t("report.breach")), _esc(t("report.no_breach"))))
        else:
            out.append("<tr><td>%s</td><td class=\"s-bad\">%d</td></tr>"
                       % (_esc(t("report.breach")), breach.get("count", 0)))
        out.append("</tbody></table>")

        if breach.get("count"):
            out.append("<table><thead><tr><th>%s</th><th>%s</th><th>%s</th><th>%s</th></tr></thead><tbody>"
                       % (_esc("breach"), _esc("date"), _esc("accounts"), _esc("data")))
            for item in breach["breaches"][:60]:
                out.append("<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>"
                           % (_esc(item.get("title") or item.get("name")),
                              _esc(item.get("date", "")),
                              _count(item.get("accounts")),
                              _esc(", ".join(item.get("classes", [])[:6]))))
            out.append("</tbody></table>")
        return "\n".join(out)

    def _domain_section(self, block):
        t = self.t
        out = ["<h2>%s</h2>" % _esc(t("report.domain"))]
        if not block.get("valid"):
            out.append('<div class="empty s-bad">%s</div>' % _esc(block.get("error", "invalid")))
            return "\n".join(out)

        out.append("<table class=\"kv\"><tbody>")
        out.append("<tr><td>%s</td><td>%s</td></tr>" % (_esc(t("field.domain")), _esc(block.get("domain"))))
        rdap = block.get("rdap", {})
        if rdap.get("error"):
            out.append("<tr><td>%s</td><td class=\"s-dim\">%s</td></tr>"
                       % (_esc(t("report.rdap")), _esc(rdap["error"])))
        else:
            for key, label in (("registrar", "registrar"), ("created", "created"),
                               ("expires", "expires"), ("changed", "changed")):
                value = rdap.get(key)
                if value:
                    out.append("<tr><td>%s</td><td>%s</td></tr>" % (_esc(label), _esc(value)))
            if rdap.get("status"):
                out.append("<tr><td>status</td><td>%s</td></tr>"
                           % _esc(", ".join(rdap.get("status") or [])))
            if rdap.get("nameservers"):
                out.append("<tr><td>nameservers</td><td>%s</td></tr>"
                           % _esc(", ".join(rdap.get("nameservers") or [])))

        dns = block.get("dns", {})
        for rtype in ("A", "AAAA", "MX", "NS", "TXT"):
            entry = dns.get(rtype, {})
            records = entry.get("records", [])
            if not records:
                continue
            text = ", ".join(str(item) for item in records[:12])
            out.append("<tr><td>%s</td><td class=\"mono\">%s</td></tr>" % (_esc(rtype), _esc(text)))

        tls = block.get("tls", {})
        if tls.get("error"):
            out.append("<tr><td>%s</td><td class=\"s-warn\">%s</td></tr>"
                       % (_esc(t("report.tls")), _esc(tls["error"])))
        elif tls:
            subject = (tls.get("subject") or {}).get("commonName", "")
            issuer = (tls.get("issuer") or {}).get("organizationName", "") or \
                     (tls.get("issuer") or {}).get("commonName", "")
            out.append("<tr><td>%s</td><td>%s / %s</td></tr>"
                       % (_esc(t("report.tls")), _esc(subject), _esc(issuer)))
            days = tls.get("days_left")
            tone = "s-bad" if isinstance(days, int) and days < 14 else "s-ok"
            out.append("<tr><td>expires</td><td class=\"%s\">%s (%s days)</td></tr>"
                       % (tone, _esc(tls.get("not_after", "")), _esc(days if days is not None else "?")))

        http_info = block.get("http", {})
        if http_info:
            out.append("<tr><td>%s</td><td>%s %s</td></tr>"
                       % (_esc(t("report.http")), _esc(http_info.get("status", "")),
                          _esc(truncate(http_info.get("title", ""), 80))))
        out.append("</tbody></table>")
        return "\n".join(out)

    def _image_section(self, block):
        t = self.t
        out = ["<h2>%s</h2>" % _esc(t("report.image"))]
        if block.get("error"):
            out.append('<div class="empty s-bad">%s</div>' % _esc(block["error"]))
            return "\n".join(out)

        out.append("<table class=\"kv\"><tbody>")
        out.append("<tr><td>%s</td><td>%s</td></tr>" % (_esc("source"), _esc(block.get("target"))))
        out.append("<tr><td>format</td><td>%s %s</td></tr>"
                   % (_esc(block.get("format", "")), _esc(block.get("dimensions", ""))))
        out.append("<tr><td>size</td><td>%s bytes</td></tr>" % _esc(block.get("size_bytes", 0)))
        hashes = block.get("hashes", {})
        if hashes.get("sha256"):
            out.append("<tr><td>sha256</td><td class=\"mono\">%s</td></tr>" % _esc(hashes["sha256"]))

        exif = block.get("exif", {})
        if exif:
            for key, label in (("make", t("report.camera")), ("model", "model"),
                               ("lens", "lens"), ("datetime_original", t("report.timestamp")),
                               ("software", "software"), ("iso", "iso"),
                               ("fnumber", "f/"), ("exposure_time", "exposure"),
                               ("focal_length", "focal mm")):
                value = exif.get(key)
                if value not in (None, ""):
                    out.append("<tr><td>%s</td><td>%s</td></tr>" % (_esc(label), _esc(value)))
        else:
            out.append("<tr><td>%s</td><td class=\"s-dim\">%s</td></tr>"
                       % (_esc(t("report.exif")), _esc(t("image.no_exif"))))

        gps = block.get("gps", {})
        if gps.get("lat") is not None:
            coords = "%.6f, %.6f" % (gps["lat"], gps["lon"])
            out.append("<tr><td>%s</td><td>%s</td></tr>"
                       % (_esc(t("report.gps")), _esc(coords)))
            if gps.get("dms_lat"):
                out.append("<tr><td></td><td>%s &nbsp; %s</td></tr>"
                           % (_esc(gps["dms_lat"]), _esc(gps.get("dms_lon", ""))))
            map_url = (block.get("map") or {}).get("osm", "")
            if map_url:
                out.append("<tr><td>%s</td><td>%s</td></tr>"
                           % (_esc(t("image.open_map")), _link(map_url, coords)))
            place = block.get("place", {})
            if place.get("display_name"):
                out.append("<tr><td>%s</td><td>%s</td></tr>"
                           % (_esc(t("report.place")), _esc(place["display_name"])))
            elif place.get("error"):
                out.append("<tr><td>%s</td><td class=\"s-dim\">%s</td></tr>"
                           % (_esc(t("report.place")), _esc(place["error"])))
        out.append("</tbody></table>")

        links = block.get("reverse", [])
        if links:
            out.append("<h3>%s</h3>" % _esc(t("report.reverse")))
            out.append('<div class="links">')
            for item in links:
                suffix = " (manual upload)" if item.get("mode") == "manual" else ""
                out.append(_link(item.get("url", ""), item.get("name", "") + suffix) + "<br>")
            out.append("</div>")
            if any(item.get("mode") == "manual" for item in links):
                out.append('<div class="note">%s</div>' % _esc(t("image.reverse_note")))
        return "\n".join(out)

    # -- csv -----------------------------------------------------------------
    def csv(self, run):
        buffer = io.StringIO()
        writer = csv.writer(buffer, lineterminator="\n")
        username = run.get("modules", {}).get("username")
        writer.writerow(["module", "target", "site", "category", "status", "http",
                         "display_name", "followers", "following", "state", "url", "variant"])
        if username:
            for row in username.get("results", []):
                profile = row.get("profile") or {}
                writer.writerow([
                    "username", row.get("username", ""), row.get("site", ""),
                    row.get("category", ""), row.get("status", ""), row.get("http", ""),
                    profile.get("display_name", ""), profile.get("followers", ""),
                    profile.get("following", ""), profile.get("state", ""),
                    row.get("url", ""), row.get("variant", ""),
                ])
        email = run.get("modules", {}).get("email")
        if email:
            writer.writerow(["email", email.get("target", ""), "", "", "", "", "", "", "", "", "", ""])
        domain = run.get("modules", {}).get("domain")
        if domain:
            writer.writerow(["domain", domain.get("domain", ""), "", "", "", "", "", "", "", "", "", ""])
        image = run.get("modules", {}).get("image")
        if image:
            writer.writerow(["image", image.get("target", ""), "", "", image.get("format", ""),
                             "", "", "", "", "", "", ""])
        return buffer.getvalue()
