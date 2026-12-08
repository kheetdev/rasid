# Copyright (c) 2026 kheetdev. All rights reserved.
# Licensed under the PolyForm Strict License 1.0.0. See LICENSE.

"""Test suite for Rasid. Standard library only.

    python -m unittest discover -s tests -v
    python tests/test_rasid.py

No test touches the network. The HTTP layer is exercised through a stub.
"""

import os
import struct
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from rasid import arabic, variants                                   # noqa: E402
from rasid.config import Config, DEFAULTS                            # noqa: E402
from rasid.domaincheck import parse_mx, page_title                    # noqa: E402
from rasid.emailcheck import gravatar_lookup, hibp_lookup             # noqa: E402
from rasid.history import History                                     # noqa: E402
from rasid.i18n import STRINGS, Translator                            # noqa: E402
from rasid.imageinfo import (ExifError, detect_format, image_dimensions,  # noqa: E402
                             parse_ifd, reverse_search_links, _dms_to_decimal)
from rasid.report import ReportWriter                                 # noqa: E402
from rasid.sites import SiteDatabase, SiteError, update_database      # noqa: E402
from rasid.username import clean_name, extract_profile, find_count, \
    FOLLOWER_PATTERNS                                                  # noqa: E402
from rasid.util import (HttpClient, RateLimiter, humanize_count, is_valid_email,  # noqa: E402
                        normalize_domain, parse_count, safe_filename, Response)


class StubResponse(Response):
    def __init__(self, url, status=200, body="", headers=None, error="", blocked=False):
        super().__init__(url)
        self.status = status
        self.body = body
        self.headers = headers or {}
        self.error = error
        self.blocked = blocked


class StubClient:
    """Stands in for HttpClient: returns canned answers per URL."""

    def __init__(self, routes):
        self.routes = routes
        self.calls = []
        self.limiter = RateLimiter(0)

    def get(self, url, headers=None):
        self.calls.append(url)
        for fragment, response in self.routes.items():
            if fragment in url:
                return response
        return StubResponse(url, status=404, body="not found")


# ------------------------------------------------------------------ variants ---

class VariantTests(unittest.TestCase):
    def test_original_comes_first(self):
        result = variants.generate("noor")
        self.assertEqual(result[0].value, "noor")
        self.assertEqual(result[0].kind, "original")

    def test_leet_substitutions_appear(self):
        values = variants.values(variants.generate("noor", 40))
        self.assertIn("n0or", values)
        self.assertIn("n00r", values)

    def test_digits_and_affixes(self):
        values = variants.values(variants.generate("noor", 60))
        self.assertIn("noor1", values)
        self.assertIn("realnoor", values)
        self.assertIn("noorofficial", values)

    def test_cap_is_respected(self):
        self.assertEqual(len(variants.generate("noor", 5)), 5)

    def test_no_duplicates(self):
        values = variants.values(variants.generate("noor", 80))
        self.assertEqual(len(values), len(set(values)))

    def test_invalid_candidates_are_dropped(self):
        for value in variants.values(variants.generate("noor", 80)):
            self.assertTrue(variants.valid(value), value)

    def test_empty_input(self):
        self.assertEqual(variants.generate(""), [])

    def test_kinds_map(self):
        mapping = variants.kinds(variants.generate("noor", 6))
        self.assertEqual(mapping["noor"], "original")


# --------------------------------------------------------------------- sites ---

class SiteDatabaseTests(unittest.TestCase):
    def setUp(self):
        self.path = os.path.join(ROOT, "data", "sites.json")
        self.database = SiteDatabase.load(self.path)

    def test_database_loads_and_is_valid(self):
        self.assertGreater(len(self.database), 30)
        self.assertEqual(self.database.validate(), [])

    def test_every_entry_has_a_placeholder(self):
        for site in self.database:
            self.assertIn("{username}", site.url, site.name)

    def test_select_by_category(self):
        chosen = self.database.select(categories=["developer"])
        self.assertTrue(chosen)
        self.assertTrue(all(site.category == "developer" for site in chosen))

    def test_select_by_name_is_case_insensitive(self):
        chosen = self.database.select(names=["github"])
        self.assertEqual(len(chosen), 1)
        self.assertEqual(chosen[0].name, "GitHub")

    def test_text_check_sites_have_markers(self):
        for site in self.database:
            if site.check == "text":
                self.assertTrue(site.not_found_body or site.expect_body, site.name)

    def test_missing_file_raises(self):
        with self.assertRaises(SiteError):
            SiteDatabase.load("/nonexistent/sites.json")

    def test_bad_payload_raises(self):
        with self.assertRaises(SiteError):
            SiteDatabase.from_data({"sites": []})

    def test_update_from_local_file(self):
        with tempfile.TemporaryDirectory() as folder:
            target = os.path.join(folder, "sites.json")
            self.database.save(target)
            client = StubClient({"sites.json": StubResponse("sites.json", 200,
                                                            open(target, encoding="utf-8").read())})
            database, backup = update_database(client, target, target)
            self.assertEqual(len(database), len(self.database))
            self.assertTrue(os.path.isfile(backup))

    def test_update_rejects_garbage(self):
        with tempfile.TemporaryDirectory() as folder:
            target = os.path.join(folder, "sites.json")
            self.database.save(target)
            client = StubClient({"raw": StubResponse("raw", 200, "{\"sites\": []}")})
            with self.assertRaises(SiteError):
                update_database(client, "https://example.invalid/raw", target)


# ---------------------------------------------------------------- extraction ---

PAGE = """<html><head>
<title>Noor Wahba (@noor) | Example</title>
<meta property="og:title" content="Noor Wahba">
<meta property="og:description" content="Engineer working on data tools">
<meta property="og:image" content="/avatar/1.png">
</head><body><div>12.4k Followers</div><div>310 Following</div></body></html>"""

PRIVATE_PAGE = """<html><head><title>noor | Example</title></head>
<body><h1>This account is private</h1></body></html>"""


class ExtractionTests(unittest.TestCase):
    def test_fields_are_read(self):
        profile = extract_profile(PAGE, "https://example.com/noor", "Example", "noor")
        self.assertEqual(profile["display_name"], "Noor Wahba")
        self.assertEqual(profile["bio"], "Engineer working on data tools")
        self.assertEqual(profile["avatar"], "https://example.com/avatar/1.png")
        self.assertEqual(profile["followers"], 12400)
        self.assertEqual(profile["following"], 310)

    def test_private_account_is_flagged(self):
        profile = extract_profile(PRIVATE_PAGE, "https://example.com/noor", "Example", "noor")
        self.assertEqual(profile["state"], "private")
        self.assertEqual(profile["display_name"], "")

    def test_clean_name_strips_site_and_handle(self):
        self.assertEqual(clean_name("Noor (@noor) | GitHub", "GitHub"), "Noor")
        self.assertEqual(clean_name("Profile: noor", "Example"), "noor")
        self.assertEqual(clean_name("GitHub", "GitHub"), "")

    def test_arabic_follower_label(self):
        self.assertEqual(find_count("1.2k متابع", FOLLOWER_PATTERNS), 1200)

    def test_arabic_tab_label_is_not_a_count(self):
        self.assertIsNone(find_count("123 المتابعون", FOLLOWER_PATTERNS))


# ----------------------------------------------------------------------- util ---

class UtilTests(unittest.TestCase):
    def test_parse_count_handles_suffixes(self):
        self.assertEqual(parse_count("1.2k"), 1200)
        self.assertEqual(parse_count("3M"), 3000000)
        self.assertEqual(parse_count("1,234"), 1234)
        self.assertIsNone(parse_count("no digits"))

    def test_humanize(self):
        self.assertEqual(humanize_count(940), "940")
        self.assertEqual(humanize_count(12400), "12.4k")
        self.assertEqual(humanize_count(1500000), "1.5M")

    def test_domain_normalisation(self):
        self.assertEqual(normalize_domain("https://www.Example.com/path"), "example.com")
        self.assertEqual(normalize_domain("example.com."), "example.com")
        self.assertEqual(normalize_domain("not a domain"), "")

    def test_email_validation(self):
        self.assertTrue(is_valid_email("noor@example.com"))
        self.assertFalse(is_valid_email("noor@example"))
        self.assertFalse(is_valid_email("noor.example.com"))

    def test_safe_filename(self):
        self.assertEqual(safe_filename("a/b c"), "a_b_c")
        self.assertEqual(safe_filename(""), "run")

    def test_rate_limiter_reserves_slots(self):
        limiter = RateLimiter(0.05)
        first = limiter.wait("example.com")
        second = limiter.wait("example.com")
        self.assertEqual(first, 0.0)
        self.assertGreater(second, 0.0)

    def test_block_detection_ignores_large_pages(self):
        from rasid.util import _is_blocked
        self.assertTrue(_is_blocked(403, ""))
        self.assertTrue(_is_blocked(200, "Just a moment..."))
        self.assertFalse(_is_blocked(200, "x" * 70000 + "captcha"))
        self.assertFalse(_is_blocked(404, ""))

    def test_client_reports_error_without_network(self):
        client = HttpClient(timeout=1, retries=0)
        response = client.get("http://127.0.0.1:9/never")
        self.assertFalse(response.ok)
        self.assertTrue(response.error)


# --------------------------------------------------------------------- arabic ---

class ArabicTests(unittest.TestCase):
    def test_detects_arabic(self):
        self.assertTrue(arabic.has_arabic("راصد"))
        self.assertFalse(arabic.has_arabic("rasid"))

    def test_joining_forms(self):
        shaped = arabic.shape("سلام")
        # Seen takes its initial form, lam and alef become one ligature,
        # and the final meem stands alone.
        self.assertEqual(shaped[0], "\ufeb3")
        self.assertEqual(shaped[1], "\ufefc")
        self.assertEqual(shaped[2], "\ufee1")
        self.assertEqual(len(shaped), 3)

    def test_lam_alef_ligature(self):
        shaped = arabic.shape("لا")
        self.assertEqual(shaped, "\ufefb")

    def test_visual_reverses_and_keeps_numbers(self):
        visual = arabic.visual("راصد 72")
        self.assertTrue(visual.startswith("72"))
        self.assertEqual(arabic.visual("plain"), "plain")

    def test_latin_text_is_untouched(self):
        self.assertEqual(arabic.visual("GitHub"), "GitHub")


# ---------------------------------------------------------------------- image ---

def build_tiff():
    """A tiny little endian TIFF with Make and Model, enough for the reader."""
    entries = [
        (0x010F, 2, 6, 38),      # Make -> offset 38
        (0x0110, 2, 4, b"D80\x00"),  # Model, fits inline
    ]
    data = bytearray()
    data += b"II" + struct.pack("<H", 42) + struct.pack("<I", 8)
    data += struct.pack("<H", len(entries))
    for tag, field_type, count, value in entries:
        data += struct.pack("<HHI", tag, field_type, count)
        if isinstance(value, bytes):
            data += value
        else:
            data += struct.pack("<I", value)
    data += struct.pack("<I", 0)
    data += b"NIKON\x00"
    return bytes(data)


class ImageTests(unittest.TestCase):
    def test_format_detection(self):
        self.assertEqual(detect_format(b"\xff\xd8\xff\xe0" + b"\x00" * 12), "jpeg")
        self.assertEqual(detect_format(b"\x89PNG\r\n\x1a\n"), "png")
        self.assertEqual(detect_format(b"\x00\x00\x00\x18ftypheic"), "heic")

    def test_tiff_reader(self):
        parsed = parse_ifd(build_tiff())
        self.assertEqual(parsed["make"], "NIKON")
        self.assertEqual(parsed["model"], "D80")

    def test_tiff_reader_rejects_garbage(self):
        with self.assertRaises(ExifError):
            parse_ifd(b"not a tiff at all")

    def test_gps_conversion(self):
        values = [43.0, 28.0, 2.81]
        self.assertAlmostEqual(_dms_to_decimal(values, "N"), 43.46744, places=4)
        self.assertLess(_dms_to_decimal(values, "S"), 0)

    def test_reverse_links_with_url(self):
        links = reverse_search_links("https://example.com/a.jpg")
        self.assertEqual(len(links), 4)
        self.assertTrue(all(item["mode"] == "url" for item in links))
        self.assertIn("lens.google.com", links[0]["url"])

    def test_reverse_links_for_local_file(self):
        links = reverse_search_links("")
        self.assertTrue(all(item["mode"] == "manual" for item in links))

    def test_missing_file_is_reported(self):
        from rasid.imageinfo import ImageInfo
        result = ImageInfo(StubClient({})).run("/nonexistent/photo.jpg")
        self.assertEqual(result["error"], "file not found")

    def test_jpeg_dimensions(self):
        # SOI, APP0 with length 4, SOF0 with 480x640, then EOI.
        data = b"\xff\xd8" + b"\xff\xe0" + struct.pack(">H", 4) + b"\x00\x00"
        data += b"\xff\xc0" + struct.pack(">H", 11) + b"\x08" + struct.pack(">HH", 480, 640)
        data += b"\x01\x01\x11\x00" + b"\xff\xd9"
        self.assertEqual(image_dimensions(data, "jpeg"), (640, 480))


# -------------------------------------------------------------------- modules ---

class EmailTests(unittest.TestCase):
    def test_gravatar_hash_is_stable(self):
        import hashlib
        client = StubClient({"gravatar.com": StubResponse("g", status=404)})
        info = gravatar_lookup(client, "Noor@Example.com")
        expected = hashlib.md5(b"noor@example.com").hexdigest()
        self.assertEqual(info["hash"], expected)
        self.assertFalse(info["exists"])

    def test_breach_check_without_key_says_so(self):
        info = hibp_lookup(StubClient({}), "noor@example.com", "")
        self.assertFalse(info["enabled"])
        self.assertEqual(info["reason"], "no_key")

    def test_breach_check_with_key_parses_records(self):
        body = ('[{"Name":"Adobe","Title":"Adobe","BreachDate":"2013-10-04",'
                '"PwnCount":152000000,"DataClasses":["Emails"],"IsVerified":true}]')
        client = StubClient({"haveibeenpwned": StubResponse("h", 200, body)})
        info = hibp_lookup(client, "noor@example.com", "key")
        self.assertEqual(info["count"], 1)
        self.assertEqual(info["breaches"][0]["date"], "2013-10-04")


class DomainTests(unittest.TestCase):
    def test_mx_parsing(self):
        parsed = parse_mx(["10 mx1.example.com.", "5 mx2.example.com."])
        self.assertEqual(parsed[0]["host"], "mx2.example.com")
        self.assertEqual(parsed[0]["priority"], 5)

    def test_page_title(self):
        self.assertEqual(page_title("<html><title>A &amp; B</title></html>"), "A & B")
        self.assertEqual(page_title("<html></html>"), "")


class HistoryTests(unittest.TestCase):
    def test_first_run_then_diff(self):
        with tempfile.TemporaryDirectory() as folder:
            history = History(directory=folder)
            first = history.diff("username", "noor", {"GitHub": {"url": "u"}})
            self.assertTrue(first["first_run"])
            history.save("username", "noor", {"GitHub": {"url": "u"}})
            second = history.diff("username", "noor",
                                  {"GitHub": {"url": "u"}, "GitLab": {"url": "v"}})
            self.assertFalse(second["first_run"])
            self.assertEqual(second["new"], ["GitLab"])

    def test_removed_site_is_reported(self):
        with tempfile.TemporaryDirectory() as folder:
            history = History(directory=folder)
            history.save("username", "noor", {"GitHub": {"url": "u"}})
            diff = history.diff("username", "noor", {})
            self.assertEqual(diff["gone"], ["GitHub"])


# --------------------------------------------------------------------- report ---

def sample_run():
    return {
        "meta": {"tool": "Rasid", "version": "1.0.0", "started": "2026-01-01 10:00:00",
                 "finished": "2026-01-01 10:00:04", "duration": 4.2, "lang": "ar",
                 "targets": {"username": ["noor"], "email": [], "domain": [], "image": []}},
        "modules": {"username": {
            "module": "username",
            "targets": [{"value": "noor", "kind": "original"}],
            "results": [
                {"site": "GitHub", "category": "developer", "username": "noor",
                 "variant": "original", "url": "https://github.com/noor", "status": "found",
                 "http": 200, "profile": {"display_name": "Noor", "followers": 12400,
                                          "state": "public"}},
                {"site": "Medium", "category": "developer", "username": "noor",
                 "variant": "original", "url": "https://medium.com/@noor", "status": "blocked",
                 "http": 403, "error": "http 403", "profile": {}},
            ],
            "summary": {"checked": 2, "found": 1, "blocked": 1, "errors": 0,
                        "duration": 1.0, "by_category": {"developer": 1}},
        }},
        "summary": {"checked": 2, "found": 1, "blocked": 1, "errors": 0, "duration": 4.2, "new": 0},
        "history": {"new": [], "gone": [], "changed": [], "previous_at": ""},
    }


class ReportTests(unittest.TestCase):
    def test_html_is_self_contained_and_arabic(self):
        translator = Translator("ar")
        html = ReportWriter(translator, "ar").html(sample_run())
        self.assertIn('dir="rtl"', html)
        self.assertIn("GitHub", html)
        self.assertIn("kheetdev", html)
        self.assertIn("<style>", html)
        self.assertNotIn("<script src", html)
        self.assertNotIn("http://", html.replace("https://", ""))

    def test_english_report_direction(self):
        html = ReportWriter(Translator("en"), "en").html(sample_run())
        self.assertIn('dir="ltr"', html)

    def test_csv_has_a_row_per_result(self):
        text = ReportWriter(Translator("en"), "en").csv(sample_run())
        lines = [line for line in text.splitlines() if line.strip()]
        self.assertEqual(len(lines), 3)
        self.assertIn("GitHub", text)

    def test_files_are_written(self):
        with tempfile.TemporaryDirectory() as folder:
            paths = ReportWriter(Translator("en"), "en").write_all(sample_run(), folder)
            for kind in ("html", "json", "csv"):
                self.assertTrue(os.path.isfile(paths[kind]))


# --------------------------------------------------------------------- config ---

class ConfigTests(unittest.TestCase):
    def test_defaults_present(self):
        config = Config()
        self.assertEqual(config.get("threads"), DEFAULTS["threads"])
        self.assertEqual(config.get("lang"), "ar")

    def test_save_and_load_roundtrip(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "config.json")
            config = Config()
            config["threads"] = 5
            config.save(path)
            self.assertEqual(Config.load(path).get("threads"), 5)

    def test_unknown_keys_are_ignored(self):
        config = Config({"threads": 4, "nonsense": 1})
        self.assertNotIn("nonsense", config.as_dict())

    def test_hibp_key_from_environment(self):
        os.environ["RASID_HIBP_KEY"] = "from-env"
        try:
            self.assertEqual(Config().hibp_key(), "from-env")
        finally:
            del os.environ["RASID_HIBP_KEY"]


class TranslationTests(unittest.TestCase):
    def test_both_languages_cover_the_same_keys(self):
        self.assertEqual(set(STRINGS["ar"]), set(STRINGS["en"]))

    def test_missing_key_falls_back(self):
        self.assertEqual(Translator("ar")("no.such.key"), "no.such.key")

    def test_formatting(self):
        self.assertIn("12", Translator("en")("boot.sites", count=12))


if __name__ == "__main__":
    unittest.main(verbosity=2)
