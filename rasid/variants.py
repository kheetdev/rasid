# Copyright (c) 2026 kheetdev. All rights reserved.
# Licensed under the PolyForm Strict License 1.0.0. See LICENSE.

"""Username variation generator.

People reuse a handle with small changes: a leet swap, a year, a trailing
digit, a dot, an "official" suffix. Generating those variations is what turns
an exact handle lookup into a search for alternate accounts.

Every variation is tagged with the rule that produced it so a result can say
why a candidate was tried.
"""

import re

# Ordered so the most common substitutions come first.
LEET = {
    "a": ("4", "@"),
    "e": ("3",),
    "i": ("1",),
    "o": ("0",),
    "s": ("5", "$"),
    "t": ("7",),
    "g": ("9",),
    "l": ("1",),
    "b": ("8",),
    "z": ("2",),
}

PREFIXES = ("real", "the", "its", "iam", "x", "official", "thereal", "mr")
SUFFIXES = ("official", "real", "hq", "dev", "alt", "backup", "x", "ig", "yt")
DIGIT_SUFFIXES = ("1", "2", "7", "99", "123", "0", "01", "007")

MIN_LENGTH = 3
MAX_LENGTH = 30
ALLOWED = re.compile(r"^[A-Za-z0-9._-]+$")


class Variant:
    """One candidate handle and the rule that produced it."""

    __slots__ = ("value", "kind")

    def __init__(self, value, kind):
        self.value = value
        self.kind = kind

    def __repr__(self):
        return "<Variant %s %s>" % (self.value, self.kind)

    def __eq__(self, other):
        return isinstance(other, Variant) and self.value == other.value

    def __hash__(self):
        return hash(self.value)

    def as_dict(self):
        return {"value": self.value, "kind": self.kind}


def valid(candidate):
    """A candidate we are willing to send to a site."""
    if not candidate or not (MIN_LENGTH <= len(candidate) <= MAX_LENGTH):
        return False
    if candidate[0] in "._-":
        return False
    return bool(ALLOWED.match(candidate))


def _leet_forms(username):
    """One pass of substitutions, plus a fully substituted form."""
    lowered = username.lower()
    single = []
    for index, char in enumerate(lowered):
        for replacement in LEET.get(char, ()):
            candidate = username[:index] + replacement + username[index + 1:]
            single.append(candidate)
    full = ""
    for char in lowered:
        full += LEET.get(char, (char,))[0]
    return single, [full]


def _separator_forms(username):
    forms = []
    if "." in username or "_" in username or "-" in username:
        stripped = re.sub(r"[._-]+", "", username)
        forms.append(stripped)
        forms.append(re.sub(r"[._-]+", ".", username))
        forms.append(re.sub(r"[._-]+", "_", username))
    return forms


def _affix_forms(username):
    forms = []
    for suffix in DIGIT_SUFFIXES:
        forms.append(username + suffix)
    for prefix in PREFIXES:
        forms.append(prefix + username)
        forms.append(prefix + "." + username)
        forms.append(prefix + "_" + username)
    for suffix in SUFFIXES:
        forms.append(username + suffix)
        forms.append(username + "." + suffix)
        forms.append(username + "_" + suffix)
    return forms


def _case_forms(username):
    forms = []
    if username[:1].islower():
        forms.append(username[:1].upper() + username[1:])
    if username != username.lower():
        forms.append(username.lower())
    return forms


def generate(username, max_count=40, include_original=True):
    """Return a de-duplicated list of Variant, most likely first.

    `max_count` caps the total including the original handle.
    """
    username = (username or "").strip().lstrip("@")
    if not username:
        return []
    variants = []
    seen = set()

    def add(value, kind):
        if len(variants) >= max_count:
            return
        if value in seen:
            return
        if value != username and not valid(value):
            return
        seen.add(value)
        variants.append(Variant(value, kind))

    if include_original:
        add(username, "original")

    single, full = _leet_forms(username)
    for candidate in single:
        add(candidate, "leet")
    for candidate in full:
        add(candidate, "leet")

    for candidate in _separator_forms(username):
        add(candidate, "separator")

    digits = list(DIGIT_SUFFIXES) + [str(_current_year() % 100), str(_current_year())]
    for suffix in digits:
        add(username + suffix, "digit")

    for candidate in _affix_forms(username):
        add(candidate, "affix")

    for candidate in _case_forms(username):
        add(candidate, "case")

    return variants


def _current_year():
    import time
    return time.localtime().tm_year


def values(variants):
    return [variant.value for variant in variants]


def kinds(variants):
    """Map of value to kind, for reporting."""
    return {variant.value: variant.kind for variant in variants}
