#!/usr/bin/env python3
# Copyright (c) 2026 kheetdev. All rights reserved.
# Licensed under the PolyForm Strict License 1.0.0. See LICENSE.

"""Rasid (راصد): open investigation of public data.

Run this file to start the tool:

    python rasid.py                  open the window, or the terminal on a headless machine
    python rasid.py --cli            force the terminal interface
    python rasid.py -u name          search one handle and write a report
    python rasid.py -u name -e mail -d example.com -i photo.jpg
                                     run several modules into one report

Standard library only. Nothing to install.
"""

import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)


def _fail(message):
    sys.stderr.write("rasid: %s\n" % message)
    return 2


def gui_available():
    """True when a window can be opened on this machine."""
    if os.name == "nt":
        return True
    if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        return False
    try:
        import tkinter  # noqa: F401
        return True
    except Exception:
        return False


def build_parser():
    parser = argparse.ArgumentParser(
        prog="rasid",
        description="Rasid: check a username, an email, a domain or an image "
                    "against public sources.",
        epilog="Without arguments Rasid opens its interface. "
               "With targets it runs once and writes a report.",
    )
    parser.add_argument("-u", "--username", action="append", metavar="HANDLE",
                        help="username to search (repeatable)")
    parser.add_argument("-e", "--email", action="append", metavar="ADDRESS",
                        help="email address to check (repeatable)")
    parser.add_argument("-d", "--domain", action="append", metavar="DOMAIN",
                        help="domain to inspect (repeatable)")
    parser.add_argument("-i", "--image", action="append", metavar="FILE_OR_URL",
                        help="image file or image URL (repeatable)")

    parser.add_argument("--cli", action="store_true", help="force the terminal interface")
    parser.add_argument("--gui", action="store_true", help="force the graphical interface")
    parser.add_argument("--lang", choices=("ar", "en"), help="interface language")
    parser.add_argument("-V", "--variants", action="store_true",
                        help="also try handle variants (leet, digits, affixes)")
    parser.add_argument("--no-variants", action="store_true", help="skip handle variants")
    parser.add_argument("--max-variants", type=int, metavar="N",
                        help="cap the number of generated handles (default 40)")
    parser.add_argument("-t", "--threads", type=int, metavar="N",
                        help="concurrent workers (default 12)")
    parser.add_argument("--timeout", type=float, metavar="SECONDS",
                        help="request timeout (default 10)")
    parser.add_argument("--retries", type=int, metavar="N",
                        help="retries per request (default 1)")
    parser.add_argument("--host-delay", type=float, metavar="SECONDS",
                        help="minimum delay between requests to one host (default 0.7)")
    parser.add_argument("--proxy", metavar="URL", help="proxy for every request")
    parser.add_argument("--user-agent", metavar="STRING", help="override the user agent")
    parser.add_argument("--hibp-key", metavar="KEY",
                        help="Have I Been Pwned key, needed for the breach check")
    parser.add_argument("--sites", metavar="FILE", help="use another site database")
    parser.add_argument("--categories", metavar="LIST",
                        help="only these categories, comma separated")
    parser.add_argument("--only", metavar="LIST",
                        help="only these sites, comma separated")
    parser.add_argument("--no-waf", action="store_true",
                        help="skip sites that often refuse automated connections")
    parser.add_argument("--format", default="html,json,csv", metavar="LIST",
                        help="report formats (default html,json,csv)")
    parser.add_argument("-o", "--out", metavar="DIR", help="report directory")
    parser.add_argument("--no-history", action="store_true",
                        help="do not save this run for change tracking")
    parser.add_argument("--no-geocode", action="store_true",
                        help="skip the place name lookup for image coordinates")
    parser.add_argument("--no-tls", action="store_true", help="skip the certificate read")
    parser.add_argument("--open", action="store_true", help="open the report when done")
    parser.add_argument("--no-color", action="store_true", help="plain text output")

    parser.add_argument("--list-sites", action="store_true", help="print the site database")
    parser.add_argument("--update-sites", action="store_true",
                        help="refresh the site database from the project repository")
    parser.add_argument("--about", action="store_true", help="print the about screen")
    parser.add_argument("--version", action="store_true", help="print the version")
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        from rasid import __version__
        from rasid.config import Config
        from rasid.i18n import Translator
    except ImportError as exc:
        return _fail("cannot find the rasid package next to this file (%s)" % exc)

    if args.version:
        print("rasid %s" % __version__)
        return 0

    config = Config.load()
    if args.lang:
        config["lang"] = args.lang
    translator = Translator(config.get("lang"))

    # Command line values win over the saved settings for this run only.
    overrides = {
        "threads": args.threads,
        "timeout": args.timeout,
        "retries": args.retries,
        "host_delay": args.host_delay,
        "proxy": args.proxy,
        "user_agent": args.user_agent,
        "sites_file": args.sites,
        "max_variants": args.max_variants,
        "report_dir": args.out,
    }
    for key, value in overrides.items():
        if value not in (None, ""):
            config[key] = value
    if args.hibp_key:
        config["hibp_key"] = args.hibp_key
    if args.variants:
        config["variants"] = True
    if args.no_variants:
        config["variants"] = False
    if args.no_history:
        config["history"] = False
    if args.no_color:
        args.color = False
    else:
        args.color = None

    if args.list_sites:
        from rasid.cli import list_sites
        return list_sites(config, translator)

    if args.update_sites:
        from rasid.cli import main as cli_main
        args.username = []
        return cli_main(config, translator, args)

    has_targets = any((args.username, args.email, args.domain, args.image))
    want_gui = args.gui or (not args.cli and not has_targets and gui_available())

    if want_gui:
        try:
            from rasid.gui import main as gui_main
        except Exception as exc:
            if args.gui:
                return _fail("the graphical interface is unavailable: %s" % exc)
            want_gui = False
        else:
            return gui_main(config, translator, args)

    from rasid.cli import main as cli_main
    args.categories = [item.strip() for item in (args.categories or "").split(",") if item.strip()]
    args.sites = [item.strip() for item in (args.only or "").split(",") if item.strip()]
    args.open_report = args.open
    args.no_geocode = args.no_geocode
    args.about = args.about
    return cli_main(config, translator, args)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.stderr.write("\nrasid: interrupted\n")
        sys.exit(130)
