# Copyright (c) 2026 kheetdev. All rights reserved.
# Licensed under the PolyForm Strict License 1.0.0. See LICENSE.

"""Arabic shaping and bidi ordering for Tk.

Tk 8.6 on X11 draws characters one at a time and does no complex text layout,
so Arabic arrives with unjoined letters in logical order. Windows and macOS
builds of Tk hand text to the system layout engine and are left alone.

`visual()` turns a logical Arabic string into the presentation-form sequence a
naive renderer needs: joined glyphs, in right to left order, with Latin runs
and numbers kept readable.
"""

import sys

# (isolated, final, initial, medial); empty means the form does not exist.
FORMS = {
    "\u0621": ("\ufe80", "", "", ""),                      # hamza
    "\u0622": ("\ufe81", "\ufe82", "", ""),                # alef madda
    "\u0623": ("\ufe83", "\ufe84", "", ""),                # alef hamza above
    "\u0624": ("\ufe85", "\ufe86", "", ""),                # waw hamza
    "\u0625": ("\ufe87", "\ufe88", "", ""),                # alef hamza below
    "\u0626": ("\ufe89", "\ufe8a", "\ufe8b", "\ufe8c"),    # yeh hamza
    "\u0627": ("\ufe8d", "\ufe8e", "", ""),                # alef
    "\u0628": ("\ufe8f", "\ufe90", "\ufe91", "\ufe92"),    # beh
    "\u0629": ("\ufe93", "\ufe94", "", ""),                # teh marbuta
    "\u062a": ("\ufe95", "\ufe96", "\ufe97", "\ufe98"),    # teh
    "\u062b": ("\ufe99", "\ufe9a", "\ufe9b", "\ufe9c"),    # theh
    "\u062c": ("\ufe9d", "\ufe9e", "\ufe9f", "\ufea0"),    # jeem
    "\u062d": ("\ufea1", "\ufea2", "\ufea3", "\ufea4"),    # hah
    "\u062e": ("\ufea5", "\ufea6", "\ufea7", "\ufea8"),    # khah
    "\u062f": ("\ufea9", "\ufeaa", "", ""),                # dal
    "\u0630": ("\ufeab", "\ufeac", "", ""),                # thal
    "\u0631": ("\ufead", "\ufeae", "", ""),                # reh
    "\u0632": ("\ufeaf", "\ufeb0", "", ""),                # zain
    "\u0633": ("\ufeb1", "\ufeb2", "\ufeb3", "\ufeb4"),    # seen
    "\u0634": ("\ufeb5", "\ufeb6", "\ufeb7", "\ufeb8"),    # sheen
    "\u0635": ("\ufeb9", "\ufeba", "\ufebb", "\ufebc"),    # sad
    "\u0636": ("\ufebd", "\ufebe", "\ufebf", "\ufec0"),    # dad
    "\u0637": ("\ufec1", "\ufec2", "\ufec3", "\ufec4"),    # tah
    "\u0638": ("\ufec5", "\ufec6", "\ufec7", "\ufec8"),    # zah
    "\u0639": ("\ufec9", "\ufeca", "\ufecb", "\ufecc"),    # ain
    "\u063a": ("\ufecd", "\ufece", "\ufecf", "\ufed0"),    # ghain
    "\u0640": ("\u0640", "\u0640", "\u0640", "\u0640"),    # tatweel
    "\u0641": ("\ufed1", "\ufed2", "\ufed3", "\ufed4"),    # feh
    "\u0642": ("\ufed5", "\ufed6", "\ufed7", "\ufed8"),    # qaf
    "\u0643": ("\ufed9", "\ufeda", "\ufedb", "\ufedc"),    # kaf
    "\u0644": ("\ufedd", "\ufede", "\ufedf", "\ufee0"),    # lam
    "\u0645": ("\ufee1", "\ufee2", "\ufee3", "\ufee4"),    # meem
    "\u0646": ("\ufee5", "\ufee6", "\ufee7", "\ufee8"),    # noon
    "\u0647": ("\ufee9", "\ufeea", "\ufeeb", "\ufeec"),    # heh
    "\u0648": ("\ufeed", "\ufeee", "", ""),                # waw
    "\u0649": ("\ufeef", "\ufef0", "", ""),                # alef maksura
    "\u064a": ("\ufef1", "\ufef2", "\ufef3", "\ufef4"),    # yeh
    "\u0671": ("\ufb50", "\ufb51", "", ""),                # alef wasla
    "\u067e": ("\ufb56", "\ufb57", "\ufb58", "\ufb59"),    # peh
    "\u0686": ("\ufb7a", "\ufb7b", "\ufb7c", "\ufb7d"),    # tcheh
    "\u0698": ("\ufb8a", "\ufb8b", "", ""),                # jeh
    "\u06a4": ("\ufb6a", "\ufb6b", "\ufb6c", "\ufb6d"),    # veh
    "\u06a9": ("\ufb8e", "\ufb8f", "\ufb90", "\ufb91"),    # keheh
    "\u06af": ("\ufb92", "\ufb93", "\ufb94", "\ufb95"),    # gaf
    "\u06cc": ("\ufbfc", "\ufbfd", "\ufbfe", "\ufbff"),    # farsi yeh
}

# Lam followed by an alef variant: (isolated, final)
LAM_ALEF = {
    "\u0622": ("\ufef5", "\ufef6"),
    "\u0623": ("\ufef7", "\ufef8"),
    "\u0625": ("\ufef9", "\ufefa"),
    "\u0627": ("\ufefb", "\ufefc"),
}

TRANSPARENT = set("\u064b\u064c\u064d\u064e\u064f\u0650\u0651\u0652\u0653"
                  "\u0654\u0655\u0670\u06d6\u06d7\u06d8\u06d9\u06da\u06db"
                  "\u06dc\u06df\u06e0\u06e1\u06e2\u06e3\u06e4\u06e7\u06e8"
                  "\u06ea\u06eb\u06ec\u06ed")

MIRROR = {"(": ")", ")": "(", "[": "]", "]": "[", "{": "}", "}": "{",
          "<": ">", ">": "<"}

RTL_RANGES = (
    (0x0600, 0x06FF), (0x0750, 0x077F), (0x08A0, 0x08FF),
    (0xFB50, 0xFDFF), (0xFE70, 0xFEFF),
)


def has_arabic(text):
    return any(_is_arabic(ch) for ch in (text or ""))


def _is_arabic(ch):
    code = ord(ch)
    return any(low <= code <= high for low, high in RTL_RANGES)


def _joins_forward(ch):
    """True when this letter connects to the following letter."""
    forms = FORMS.get(ch)
    return bool(forms and forms[2])


def _joins_backward(ch):
    """True when this letter connects to the preceding letter."""
    forms = FORMS.get(ch)
    return bool(forms and forms[1])


def shape(text):
    """Join Arabic letters into presentation forms. Order is unchanged."""
    chars = list(text or "")
    out = []
    index = 0
    total = len(chars)
    while index < total:
        ch = chars[index]
        if ch in TRANSPARENT:
            out.append(ch)
            index += 1
            continue
        if ch not in FORMS:
            out.append(ch)
            index += 1
            continue

        previous = _neighbour(chars, index, -1)
        following_index = index + 1
        # Lam alef ligature.
        if ch == "\u0644" and following_index < total:
            candidate = chars[following_index]
            if candidate in LAM_ALEF:
                isolated, final = LAM_ALEF[candidate]
                joined = previous is not None and _joins_forward(previous)
                out.append(final if joined else isolated)
                index += 2
                continue

        following = _neighbour(chars, index, 1)
        previous_joins = previous is not None and _joins_forward(previous)
        following_joins = following is not None and _joins_backward(following)
        isolated, final, initial, medial = FORMS[ch]
        if previous_joins and following_joins and medial:
            out.append(medial)
        elif previous_joins and final:
            out.append(final)
        elif following_joins and initial:
            out.append(initial)
        else:
            out.append(isolated)
        index += 1
    return "".join(out)


def _neighbour(chars, index, step):
    """Next real letter in a direction, skipping transparent marks."""
    position = index + step
    while 0 <= position < len(chars):
        ch = chars[position]
        if ch not in TRANSPARENT:
            return ch
        position += step
    return None


def _char_direction(ch):
    if _is_arabic(ch):
        return "R"
    if _is_ltr(ch):
        return "L"
    return "N"


def reorder(text):
    """Reverse an RTL line for a renderer that draws left to right.

    The line is split into runs of Arabic, Latin and neutral characters. A
    neutral run between two runs of the same direction joins them, so a Latin
    phrase keeps its word order inside an Arabic sentence. Runs are then
    placed right to left, Arabic characters reversed, Latin left alone.
    """
    if not text:
        return text

    runs = []
    for ch in text:
        direction = _char_direction(ch)
        if runs and runs[-1][0] == direction:
            runs[-1][1].append(ch)
        else:
            runs.append([direction, [ch]])

    # Give neutral runs the direction of their neighbours, then join runs
    # that ended up with the same direction so a phrase moves as one block.
    for index, run in enumerate(runs):
        if run[0] != "N":
            continue
        before = next((r[0] for r in reversed(runs[:index]) if r[0] != "N"), "R")
        after = next((r[0] for r in runs[index + 1:] if r[0] != "N"), before)
        run[0] = before if before == after else before

    merged = []
    for direction, chars in runs:
        if merged and merged[-1][0] == direction:
            merged[-1][1].extend(chars)
        else:
            merged.append([direction, list(chars)])
    runs = merged

    out = []
    for direction, chars in reversed(runs):
        chunk = "".join(chars)
        if direction == "R":
            out.append("".join(MIRROR.get(ch, ch) for ch in reversed(chunk)))
        else:
            out.append(chunk)
    return "".join(out)


def _is_ltr(ch):
    if ch.isdigit():
        return True
    if "a" <= ch.lower() <= "z":
        return True
    return ch in "@#%&+=/\\_$~^|"


def visual(text):
    """Shape and reorder for a naive renderer. No-op for Latin only text."""
    if not text or not has_arabic(text):
        return text
    return reorder(shape(text))


def native_layout():
    """True when Tk delegates shaping and bidi to the platform."""
    return sys.platform.startswith("win") or sys.platform == "darwin"


class Shaper:
    """Callable that applies `visual` unless the platform handles it."""

    def __init__(self, mode="auto"):
        self.mode = (mode or "auto").lower()
        if self.mode == "on":
            self.enabled = True
        elif self.mode == "off":
            self.enabled = False
        else:
            self.enabled = not native_layout()

    def __call__(self, text):
        return visual(text) if self.enabled else text
