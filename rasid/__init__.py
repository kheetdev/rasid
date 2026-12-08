# Copyright (c) 2026 kheetdev. All rights reserved.
# Licensed under the PolyForm Strict License 1.0.0. See LICENSE.

"""Rasid (راصد): open investigation toolkit for public data.

The package is organised by capability:

    config     user settings and paths
    theme      palette, fonts and console helpers shared by both interfaces
    i18n       Arabic and English interface strings
    util       HTTP client, rate limiting, small helpers
    sites      the external site database
    variants   username variation generator
    username   profile search across sites
    emailcheck email module (DNS, Gravatar, breach lookup)
    domaincheck domain module (RDAP, DNS, TLS, HTTP)
    imageinfo  image module (EXIF, GPS, place name, reverse search links)
    report     HTML, JSON and CSV output
    history    saved runs and change detection
    core       runs one or more modules and assembles the result
    cli        terminal interface
    gui        Tk interface
    arabic     Arabic shaping for Tk on platforms without complex text layout

Standard library only. No third party packages at runtime.
"""

__version__ = "1.0.0"
__author__ = "kheetdev"
__copyright__ = "Copyright (c) 2026 kheetdev"
__license__ = "PolyForm Strict License 1.0.0"

APP_NAME = "Rasid"
APP_NAME_AR = "راصد"
REPO_URL = "https://github.com/kheetdev/rasid"
