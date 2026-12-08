# Copyright (c) 2026 kheetdev. All rights reserved.
# Licensed under the PolyForm Strict License 1.0.0. See LICENSE.

"""Visual identity: palette, fonts, banner art and console helpers.

Both interfaces use the same values so the terminal and the window look like
the same tool. The palette is deliberately dark with a single accent colour.
"""

import os
import sys

# Palette. Keys are used by the GUI, the console and the HTML report.
PALETTE = {
    "bg": "#080b0a",
    "bg_alt": "#0d1211",
    "panel": "#111816",
    "border": "#1e2a26",
    "text": "#c9e3d4",
    "text_dim": "#6d8a7c",
    "accent": "#39d97a",
    "accent_dim": "#1f7f49",
    "amber": "#e8a33d",
    "red": "#e05555",
    "blue": "#5aa9e6",
    "white": "#eaf5ee",
}

ACCENTS = {
    "green": {"accent": "#39d97a", "accent_dim": "#1f7f49"},
    "amber": {"accent": "#e8a33d", "accent_dim": "#8a5c14"},
}

# Monospace stack per platform. The first family that exists wins.
MONO_STACK = [
    "Cascadia Mono", "Consolas", "DejaVu Sans Mono", "Liberation Mono",
    "Noto Sans Mono", "Menlo", "Courier New",
]

# Arabic capable families, used for Arabic labels when the mono face has no
# Arabic coverage.
ARABIC_STACK = [
    "Segoe UI", "Tahoma", "Noto Kufi Arabic", "Noto Naskh Arabic",
    "DejaVu Sans", "Arial",
]

BANNER_GLYPHS = {
    "R": (" ____ ", "|  _ \\", "| |_) |", "|  _ <", "|_| \\_\\"),
    "A": ("   _   ", "  / \\  ", " / _ \\ ", "/ ___ \\", "/_/   \\_\\"),
    "S": (" ____ ", "/ ___|", "\\___ \\", " ___) |", "|____/"),
    "I": (" ___ ", "|_ _|", " | | ", " | | ", "|___|"),
    "D": (" ____  ", "|  _ \\ ", "| | | |", "| |_| |", "|____/ "),
}


def _build_banner(word="RASID"):
    """Draw the name in block letters, one fixed width per cell."""
    cells = [BANNER_GLYPHS[ch] for ch in word]
    width = max(len(row) for cell in cells for row in cell)
    rows = []
    for index in range(5):
        rows.append(" ".join(cell[index].ljust(width) for cell in cells))
    return "\n".join(rows)


BANNER = _build_banner()


def banner_lines():
    """Return the banner as a list of lines without the surrounding blanks."""
    return [ln for ln in BANNER.split("\n") if ln.strip()]


def accent_colors(name):
    """Return the accent pair for a named accent, defaulting to green."""
    return ACCENTS.get((name or "green").lower(), ACCENTS["green"])


def _system_families():
    """Installed font families. Tk only, empty when Tk is unavailable."""
    try:
        import tkinter.font as tkfont
        return set(tkfont.families())
    except Exception:
        return set()


def mono_family(available=None):
    """Pick a monospace family that exists on this machine."""
    if available is None:
        available = _system_families()
    for fam in MONO_STACK:
        if fam in available:
            return fam
    return "TkFixedFont"


def arabic_family(available=None):
    """Pick a family with Arabic coverage for labels."""
    if available is None:
        available = _system_families()
    for fam in ARABIC_STACK:
        if fam in available:
            return fam
    return mono_family(available)


# ---------------------------------------------------------------- console ---

class Ansi:
    """ANSI escapes, disabled when the stream cannot take them."""

    RESET = "\033[0m"
    BOLD = "\033[1m"
    DIM = "\033[2m"
    RED = "\033[31m"
    GREEN = "\033[32m"
    AMBER = "\033[33m"
    BLUE = "\033[36m"
    GREY = "\033[90m"

    def __init__(self, enabled=True):
        self.enabled = bool(enabled)

    def __call__(self, code, text):
        if not self.enabled or not code:
            return text
        return code + text + self.RESET

    def ok(self, text):
        return self(self.GREEN, text)

    def warn(self, text):
        return self(self.AMBER, text)

    def bad(self, text):
        return self(self.RED, text)

    def dim(self, text):
        return self(self.GREY, text)

    def bold(self, text):
        return self(self.BOLD, text)


def enable_windows_ansi(stream=None):
    """Turn on virtual terminal processing on Windows consoles.

    Returns True when the stream can be expected to render ANSI sequences.
    """
    stream = stream or sys.stdout
    if os.name != "nt":
        return True
    if not getattr(stream, "isatty", lambda: False)():
        return False
    try:
        import ctypes
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.GetStdHandle(-11)
        mode = ctypes.c_uint32()
        if not kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            return False
        return bool(kernel32.SetConsoleMode(handle, mode.value | 0x0004))
    except Exception:
        return False


def supports_color(stream=None, force=False):
    """Decide whether colour should be used on this stream."""
    stream = stream or sys.stdout
    if force:
        return True
    if os.environ.get("NO_COLOR"):
        return False
    if os.environ.get("TERM") == "dumb":
        return False
    if not getattr(stream, "isatty", lambda: False)():
        return False
    return enable_windows_ansi(stream)


def status_tag(kind):
    """Short bracketed tag used in status lines."""
    return {
        "ok": "[ ok ]",
        "found": "[ ok ]",
        "miss": "[ -- ]",
        "not_found": "[ -- ]",
        "blocked": "[ !! ]",
        "error": "[ xx ]",
        "skip": "[ .. ]",
        "info": "[ .. ]",
        "warn": "[ !! ]",
        "run": "[ >> ]",
        "done": "[ ok ]",
    }.get(kind, "[ .. ]")
