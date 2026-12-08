# Copyright (c) 2026 kheetdev. All rights reserved.
# Licensed under the PolyForm Strict License 1.0.0. See LICENSE.

"""Image module: metadata, location, and where an image has appeared.

What this module does not do, on purpose: it does not look for faces, does not
compare them and does not try to name anyone in a photograph. It reads the
metadata the camera or the publisher left in the file, turns coordinates into
a place name, and prepares reverse image search links.

The EXIF reader is written against the TIFF structure directly so no imaging
package is needed. Files without metadata are reported as such, not guessed at.
"""

import hashlib
import html
import os
import re
import struct
import time
import urllib.parse

NOMINATIM_URL = (
    "https://nominatim.openstreetmap.org/reverse?format=jsonv2"
    "&lat={lat:.6f}&lon={lon:.6f}&zoom=16&addressdetails=1&accept-language={lang}"
)

TYPE_SIZES = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 6: 1, 7: 1, 8: 2, 9: 4, 10: 8, 11: 4, 12: 8}

IFD_TAGS = {
    0x010F: "make",
    0x0110: "model",
    0x0112: "orientation",
    0x011A: "x_resolution",
    0x011B: "y_resolution",
    0x0131: "software",
    0x0132: "datetime",
    0x8769: "exif_ifd",
    0x8825: "gps_ifd",
}

EXIF_TAGS = {
    0x9003: "datetime_original",
    0x9004: "datetime_digitized",
    0x829A: "exposure_time",
    0x829D: "fnumber",
    0x8822: "exposure_program",
    0x8827: "iso",
    0x9201: "shutter_speed",
    0x9202: "aperture",
    0x9209: "flash",
    0x920A: "focal_length",
    0x9286: "user_comment",
    0xA002: "pixel_x",
    0xA003: "pixel_y",
    0xA434: "lens",
}

GPS_TAGS = {
    0x0000: "version",
    0x0001: "lat_ref",
    0x0002: "lat",
    0x0003: "lon_ref",
    0x0004: "lon",
    0x0005: "alt_ref",
    0x0006: "alt",
    0x0007: "time_stamp",
    0x001D: "date_stamp",
}


class ExifError(Exception):
    pass


# ------------------------------------------------------------------ bytes ---

def detect_format(head):
    if head[:3] == b"\xff\xd8\xff":
        return "jpeg"
    if head[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if head[:4] in (b"II*\x00", b"MM\x00*"):
        return "tiff"
    if head[4:8] == b"ftyp":
        brand = head[8:12]
        if brand in (b"heic", b"heix", b"hevc", b"heim", b"heis", b"hevm",
                     b"hevs", b"mif1", b"msf1", b"avif"):
            return "heic" if brand != b"avif" else "avif"
        return "isobmff"
    if head[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    if head[:2] == b"BM":
        return "bmp"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "webp"
    return "unknown"


def extract_exif_block(data):
    """Return the TIFF block holding EXIF, whatever the container."""
    fmt = detect_format(data[:16])
    if fmt == "jpeg":
        return _jpeg_exif(data)
    if fmt in ("heic", "avif", "isobmff"):
        return _heic_exif(data)
    if fmt == "png":
        return _png_exif(data)
    if fmt == "tiff":
        return data[:]
    return b""


def _jpeg_exif(data):
    index = 2
    length = len(data)
    while index + 4 < length:
        if data[index] != 0xFF:
            index += 1
            continue
        marker = data[index + 1]
        if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
            index += 2
            continue
        if marker == 0xDA:  # start of scan, no metadata after this
            break
        segment_length = struct.unpack(">H", data[index + 2:index + 4])[0]
        if marker == 0xE1 and data[index + 4:index + 10] == b"Exif\x00\x00":
            return data[index + 10:index + 2 + segment_length]
        index += 2 + segment_length
    return b""


def _heic_exif(data):
    """Find the EXIF payload inside an ISO base media file.

    The payload normally starts with a four byte offset to the TIFF header,
    but encoders differ, so both layouts are tried and validated.
    """
    marker = data.find(b"Exif\x00\x00")
    if marker != -1:
        start = marker + 6
        for skip in (0, 4):
            candidate = data[start + skip:start + skip + 8]
            if candidate[:4] in (b"II*\x00", b"MM\x00*"):
                return data[start + skip:]
    for magic in (b"II*\x00", b"MM\x00*"):
        position = data.find(magic, 0, 2_000_000)
        while position != -1:
            try:
                parse_ifd(data[position:position + 200_000])
                return data[position:]
            except ExifError:
                position = data.find(magic, position + 4, 2_000_000)
    return b""


def _png_exif(data):
    position = data.find(b"eXIf")
    if position == -1:
        return b""
    start = position + 4
    if data[start:start + 4] in (b"II*\x00", b"MM\x00*"):
        return data[start:]
    return b""


# -------------------------------------------------------------------- tiff ---

class TiffReader:
    """Minimal TIFF reader: enough for the EXIF and GPS directories."""

    def __init__(self, data):
        if len(data) < 8:
            raise ExifError("block too short")
        if data[:2] == b"II":
            self.order = "<"
        elif data[:2] == b"MM":
            self.order = ">"
        else:
            raise ExifError("unknown byte order")
        magic = struct.unpack(self.order + "H", data[2:4])[0]
        if magic != 42:
            raise ExifError("bad TIFF magic")
        self.data = data
        self.first_ifd = struct.unpack(self.order + "I", data[4:8])[0]

    def _read(self, fmt, offset):
        size = struct.calcsize(fmt)
        if offset + size > len(self.data):
            raise ExifError("read past end")
        return struct.unpack(self.order + fmt, self.data[offset:offset + size])[0]

    def entries(self, offset):
        """Yield (tag, type, count, raw_value) for one IFD."""
        if offset <= 0 or offset + 2 > len(self.data):
            return []
        count = self._read("H", offset)
        if count > 512:
            raise ExifError("unreasonable entry count")
        result = []
        position = offset + 2
        for _ in range(count):
            if position + 12 > len(self.data):
                break
            tag = self._read("H", position)
            field_type = self._read("H", position + 2)
            value_count = self._read("I", position + 4)
            size = TYPE_SIZES.get(field_type, 0) * value_count
            if size <= 4:
                raw = self.data[position + 8:position + 12]
            else:
                pointer = self._read("I", position + 8)
                raw = self.data[pointer:pointer + size]
            result.append((tag, field_type, value_count, raw))
            position += 12
        return result

    def value(self, field_type, count, raw):
        if field_type == 2:
            return raw.split(b"\x00")[0].decode("utf-8", "replace").strip()
        if field_type in (1, 7):
            return list(raw[:count])
        if field_type in (3, 8):
            return list(struct.unpack(self.order + "%dH" % count, raw[:2 * count]))
        if field_type in (4, 9):
            fmt = "i" if field_type == 9 else "I"
            return list(struct.unpack(self.order + "%d%s" % (count, fmt), raw[:4 * count]))
        if field_type in (5, 10):
            fmt = "i" if field_type == 10 else "I"
            values = struct.unpack(self.order + "%d%s" % (2 * count, fmt), raw[:8 * count])
            pairs = []
            for index in range(0, len(values), 2):
                numerator, denominator = values[index], values[index + 1]
                pairs.append(numerator / denominator if denominator else 0.0)
            return pairs
        return None

    def directory(self, offset, names):
        """Read one IFD into a dict keyed by the friendly names in `names`."""
        values = {}
        for tag, field_type, count, raw in self.entries(offset):
            name = names.get(tag)
            if not name:
                continue
            try:
                values[name] = self.value(field_type, count, raw)
            except (struct.error, IndexError):
                continue
        return values


def parse_ifd(data):
    """Read EXIF from a TIFF block. Raises ExifError when it is not usable."""
    reader = TiffReader(data)
    root = reader.directory(reader.first_ifd, IFD_TAGS)
    exif = {}
    exif_pointer = root.get("exif_ifd")
    if isinstance(exif_pointer, list) and exif_pointer:
        exif = reader.directory(exif_pointer[0], EXIF_TAGS)
    gps = {}
    gps_pointer = root.get("gps_ifd")
    if isinstance(gps_pointer, list) and gps_pointer:
        gps = reader.directory(gps_pointer[0], GPS_TAGS)
    merged = dict(root)
    merged.update(exif)
    merged["gps"] = gps
    return merged


# ---------------------------------------------------------------- helpers ---

def _first(value):
    if isinstance(value, list):
        return value[0] if value else None
    return value


def _rational(value):
    first = _first(value)
    if isinstance(first, float):
        return first
    if isinstance(first, int):
        return float(first)
    return None


def _dms_to_decimal(values, reference):
    if not isinstance(values, list) or len(values) < 3:
        return None
    degrees, minutes, seconds = (float(v) for v in values[:3])
    decimal = degrees + minutes / 60.0 + seconds / 3600.0
    if str(reference).upper().strip("'\"").startswith(("S", "W")):
        decimal = -decimal
    return round(decimal, 7)


def _format_dms(values, reference):
    if not isinstance(values, list) or len(values) < 3:
        return ""
    degrees, minutes, seconds = (float(v) for v in values[:3])
    return "%d\u00b0%02d'%05.2f\"%s" % (int(degrees), int(minutes), seconds, reference or "")


def image_dimensions(data, fmt):
    try:
        if fmt == "jpeg":
            index = 2
            while index + 9 < len(data):
                if data[index] != 0xFF:
                    index += 1
                    continue
                marker = data[index + 1]
                if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7,
                              0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                    height, width = struct.unpack(">HH", data[index + 5:index + 9])
                    return width, height
                if marker == 0xDA:
                    break
                segment = struct.unpack(">H", data[index + 2:index + 4])[0]
                index += 2 + segment
        elif fmt == "png":
            width, height = struct.unpack(">II", data[16:24])
            return width, height
        elif fmt in ("heic", "avif", "isobmff"):
            position = data.find(b"ispe")
            if position != -1:
                width, height = struct.unpack(">II", data[position + 8:position + 16])
                return width, height
    except (struct.error, IndexError):
        return None
    return None


def reverse_search_links(image_url=""):
    """Links for reverse image search, by URL when one is available."""
    if image_url:
        quoted = urllib.parse.quote(image_url, safe="")
        return [
            {"name": "Google Lens", "mode": "url",
             "url": "https://lens.google.com/uploadbyurl?url=" + quoted},
            {"name": "Yandex Images", "mode": "url",
             "url": "https://yandex.com/images/search?rpt=imageview&url=" + quoted},
            {"name": "Bing Visual Search", "mode": "url",
             "url": "https://www.bing.com/images/search?view=detailv2&iss=sbi&form=SBIVSP&q=imgurl:" + quoted},
            {"name": "TinEye", "mode": "url",
             "url": "https://tineye.com/search?url=" + quoted},
        ]
    return [
        {"name": "Google Lens", "mode": "manual", "url": "https://lens.google.com/"},
        {"name": "Yandex Images", "mode": "manual", "url": "https://yandex.com/images/"},
        {"name": "Bing Visual Search", "mode": "manual", "url": "https://www.bing.com/visualsearch"},
        {"name": "TinEye", "mode": "manual", "url": "https://tineye.com/"},
    ]


def map_links(lat, lon):
    return {
        "osm": "https://www.openstreetmap.org/?mlat=%.6f&mlon=%.6f#map=16/%.6f/%.6f" % (lat, lon, lat, lon),
        "google": "https://www.google.com/maps/search/?api=1&query=%.6f,%.6f" % (lat, lon),
        "geo": "geo:%.6f,%.6f" % (lat, lon),
    }


def reverse_geocode(http, lat, lon, lang="en"):
    """Place name from OpenStreetMap Nominatim. One request, no retries."""
    url = NOMINATIM_URL.format(lat=lat, lon=lon, lang="ar" if lang == "ar" else "en")
    response = http.get(url, headers={
        "User-Agent": "Rasid/1.0 (https://github.com/kheetdev/rasid)",
        "Accept": "application/json",
    })
    info = {"url": url, "error": ""}
    if not response.ok:
        info["error"] = response.error or "http %d" % response.status
        return info
    data = response.json() or {}
    address = data.get("address") or {}
    info["display_name"] = html.unescape(data.get("display_name", ""))
    info["country"] = address.get("country", "")
    info["city"] = (address.get("city") or address.get("town") or
                    address.get("village") or address.get("state", ""))
    info["road"] = address.get("road", "")
    info["postcode"] = address.get("postcode", "")
    info["type"] = data.get("type", "")
    return info


class ImageInfo:
    """Runs the image module for a local file or a URL."""

    def __init__(self, http, translator=None, geocode=True, lang="ar"):
        self.http = http
        self.t = translator
        self.geocode = geocode
        self.lang = lang
        self._place_cache = {}

    def run(self, target, is_url=None):
        started = time.monotonic()
        result = {
            "module": "image",
            "target": target,
            "source": "",
            "format": "",
            "size_bytes": 0,
            "dimensions": "",
            "hashes": {},
            "exif": {},
            "gps": {},
            "place": {},
            "map": {},
            "reverse": [],
            "notes": [],
            "summary": {},
        }
        if is_url is None:
            is_url = str(target).lower().startswith(("http://", "https://"))
        result["source"] = "url" if is_url else "file"

        if is_url:
            data, error = self._fetch(target)
            if error:
                result["error"] = error
                return result
            result["url"] = target
            image_url = target
        else:
            path = os.path.expanduser(str(target))
            if not os.path.isfile(path):
                result["error"] = "file not found"
                return result
            try:
                with open(path, "rb") as handle:
                    data = handle.read(6_000_000)
            except OSError as exc:
                result["error"] = "cannot read file: %s" % exc
                return result
            result["path"] = os.path.abspath(path)
            result["filename"] = os.path.basename(path)
            image_url = ""

        result["size_bytes"] = len(data)
        result["format"] = detect_format(data[:16])
        result["hashes"] = {
            "sha256": hashlib.sha256(data).hexdigest(),
            "md5": hashlib.md5(data).hexdigest(),
        }
        dimensions = image_dimensions(data, result["format"])
        if dimensions:
            result["dimensions"] = "%dx%d" % dimensions

        block = extract_exif_block(data)
        if block:
            try:
                exif = parse_ifd(block)
            except (ExifError, struct.error, IndexError):
                exif = {}
            if exif:
                result["exif"] = self._clean_exif(exif)
                result["gps"] = self._gps(exif.get("gps") or {})
        if not result["exif"]:
            result["notes"].append("no_exif")

        if result["gps"].get("lat") is not None:
            lat, lon = result["gps"]["lat"], result["gps"]["lon"]
            result["map"] = map_links(lat, lon)
            if self.geocode:
                result["place"] = self._place(lat, lon)
            else:
                result["place"] = {"error": "disabled"}
        else:
            result["place"] = {}

        result["reverse"] = reverse_search_links(image_url)
        result["summary"] = {
            "has_gps": result["gps"].get("lat") is not None,
            "has_camera": bool(result["exif"].get("make") or result["exif"].get("model")),
            "place": result["place"].get("display_name", ""),
            "duration": round(time.monotonic() - started, 2),
        }
        return result

    # -- internals -----------------------------------------------------------
    def _fetch(self, url):
        response = self.http.get(url)
        if not response.status:
            return b"", response.error or "download failed"
        if not response.ok:
            return b"", "http %d" % response.status
        raw = response.body
        if isinstance(raw, str):
            return b"", "the URL did not return a file"
        return raw[:6_000_000], ""

    def _clean_exif(self, exif):
        cleaned = {}
        simple = ("make", "model", "software", "datetime", "datetime_original",
                  "lens", "orientation")
        for key in simple:
            value = exif.get(key)
            if isinstance(value, list):
                value = value[0] if value else None
            if value in (None, ""):
                continue
            if isinstance(value, str):
                value = value.strip()
            cleaned[key] = value

        iso = _first(exif.get("iso"))
        if isinstance(iso, int):
            cleaned["iso"] = iso
        fnumber = _rational(exif.get("fnumber"))
        if fnumber:
            cleaned["fnumber"] = round(fnumber, 2)
        exposure = _rational(exif.get("exposure_time"))
        if exposure:
            cleaned["exposure_time"] = ("1/%d" % round(1 / exposure)) if 0 < exposure < 1 else str(exposure)
        focal = _rational(exif.get("focal_length"))
        if focal:
            cleaned["focal_length"] = round(focal, 1)
        return cleaned

    def _gps(self, gps):
        if not gps:
            return {}
        lat = _dms_to_decimal(gps.get("lat"), gps.get("lat_ref"))
        lon = _dms_to_decimal(gps.get("lon"), gps.get("lon_ref"))
        if lat is None or lon is None:
            return {}
        altitude = _rational(gps.get("alt"))
        info = {
            "lat": lat,
            "lon": lon,
            "dms_lat": _format_dms(gps.get("lat"), gps.get("lat_ref")),
            "dms_lon": _format_dms(gps.get("lon"), gps.get("lon_ref")),
        }
        if altitude is not None:
            reference = _first(gps.get("alt_ref"))
            info["altitude"] = round(-altitude if reference == 1 else altitude, 1)
        if gps.get("date_stamp") or gps.get("time_stamp"):
            clock = gps.get("time_stamp")
            if isinstance(clock, list) and len(clock) >= 3:
                clock = "%02d:%02d:%02d" % (int(clock[0]), int(clock[1]), int(clock[2]))
            info["timestamp"] = ("%s %s" % (gps.get("date_stamp", ""), clock or "")).strip()
        return info

    def _place(self, lat, lon):
        key = (round(lat, 4), round(lon, 4))
        if key in self._place_cache:
            return self._place_cache[key]
        info = reverse_geocode(self.http, lat, lon, self.lang)
        self._place_cache[key] = info
        return info
