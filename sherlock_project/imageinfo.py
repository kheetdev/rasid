"""Rasid image metadata module

Reads what a photo carries about itself: the camera, the capture time, the GPS
position with a map link and a place name, plus links for a reverse image
search.

It does not identify people. There is no face recognition here, and no name is
ever attached to a person in a photo.

Pillow is the one optional extra. Without it the username scan still runs; only
this module reports that it cannot open an image.
"""

from __future__ import annotations

import io
import os
from typing import Optional
from urllib.parse import quote

import requests
from colorama import Fore, Style

try:
    from PIL import ExifTags, Image
    from PIL.ExifTags import IFD
    PILLOW_AVAILABLE = True
except Exception:  # Pillow is optional, see the note above.
    PILLOW_AVAILABLE = False


USER_AGENT = "Rasid/1.0 (image metadata reader)"
NOMINATIM_URL = "https://nominatim.openstreetmap.org/reverse"
LABEL_WIDTH = 12


LABELS = {
    "en": {
        "title": "Image metadata",
        "file": "File",
        "camera": "Camera",
        "lens": "Lens",
        "taken": "Taken",
        "size": "Size",
        "gps": "GPS",
        "altitude": "Altitude",
        "map": "Map",
        "place": "Place",
        "search": "Reverse image search",
        "search_local": (
            "needs a public URL. Run --image with the photo's link instead of a local path."
        ),
        "no_exif": "No EXIF data in this file.",
        "no_gps": "No GPS position in this file.",
        "place_failed": "place name unavailable (no answer from the geocoding service)",
        "missing_pillow": "Reading image metadata needs Pillow: pip install Pillow",
        "unreadable": "Could not read this image",
    },
    "ar": {
        "title": "بيانات الصورة",
        "file": "الملف",
        "camera": "الكاميرا",
        "lens": "العدسة",
        "taken": "تاريخ التصوير",
        "size": "الأبعاد",
        "gps": "الإحداثيات",
        "altitude": "الارتفاع",
        "map": "الخريطة",
        "place": "المكان",
        "search": "البحث بالصورة",
        "search_local": (
            "يحتاج رابطاً عاماً. شغّل --image برابط الصورة بدل مسار محلي."
        ),
        "no_exif": "لا توجد بيانات EXIF في هذا الملف.",
        "no_gps": "لا يوجد موقع GPS في هذا الملف.",
        "place_failed": "تعذّر تحديد اسم المكان (لا استجابة من خدمة تحديد المواقع)",
        "missing_pillow": "قراءة بيانات الصورة تحتاج Pillow: pip install Pillow",
        "unreadable": "تعذّرت قراءة هذه الصورة",
    },
}


def _labels(lang: str) -> dict:
    return LABELS.get(lang, LABELS["en"])


def _ltr(value: str, lang: str) -> str:
    """Keep a left-to-right value (URL, coordinates, camera name) intact.

    Arabic runs read right to left, and without a boundary mark the last
    character of a URL can jump to the front of the line.
    """
    if lang == "ar":
        return "\u200e" + value + "\u200e"
    return value


def _row(label: str, value: str, lang: str) -> None:
    if lang == "ar":
        prefix = f"    {label}: "
    else:
        prefix = "    " + label.ljust(LABEL_WIDTH) + ": "
    print(Style.BRIGHT + Fore.WHITE + prefix + Style.RESET_ALL + value)


def _to_degrees(value) -> Optional[float]:
    """Turn an EXIF GPS value (degrees, minutes, seconds) into decimal degrees."""
    try:
        return float(value)
    except (TypeError, ValueError):
        pass
    try:
        degrees, minutes, seconds = (float(part) for part in value)
    except (TypeError, ValueError):
        return None
    return degrees + minutes / 60 + seconds / 60 / 60


def _read_exif(image) -> tuple[dict, dict, dict]:
    exif = image.getexif()
    base = {ExifTags.TAGS.get(tag, tag): value for tag, value in exif.items()}
    exif_ifd: dict = {}
    gps_ifd: dict = {}
    try:
        exif_ifd = {
            ExifTags.TAGS.get(tag, tag): value
            for tag, value in exif.get_ifd(IFD.Exif).items()
        }
    except Exception:
        pass
    try:
        # GPS tags have their own names, not the EXIF ones.
        gps_ifd = {
            ExifTags.GPSTAGS.get(tag, tag): value
            for tag, value in exif.get_ifd(IFD.GPSInfo).items()
        }
    except Exception:
        pass
    return base, exif_ifd, gps_ifd


def _coordinates(gps_ifd: dict) -> tuple[Optional[float], Optional[float], Optional[float]]:
    latitude = _to_degrees(gps_ifd.get("GPSLatitude"))
    longitude = _to_degrees(gps_ifd.get("GPSLongitude"))
    if latitude is None or longitude is None:
        return None, None, None
    if str(gps_ifd.get("GPSLatitudeRef", "N")).upper().startswith("S"):
        latitude = -latitude
    if str(gps_ifd.get("GPSLongitudeRef", "E")).upper().startswith("W"):
        longitude = -longitude
    altitude = _to_degrees(gps_ifd.get("GPSAltitude"))
    if altitude is not None and gps_ifd.get("GPSAltitudeRef") in (1, b"\x01"):
        altitude = -altitude
    return latitude, longitude, altitude


def _place_name(latitude: float, longitude: float, lang: str) -> Optional[str]:
    params = {
        "format": "jsonv2",
        "lat": f"{latitude:.6f}",
        "lon": f"{longitude:.6f}",
        "zoom": 14,
        "addressdetails": 1,
        # Place names stay in one language on purpose: the geocoder returns a
        # mix of translated and untranslated names when asked for Arabic.
        "accept-language": "en",
    }
    try:
        response = requests.get(
            NOMINATIM_URL,
            params=params,
            headers={"User-Agent": USER_AGENT},
            timeout=10,
        )
        if response.status_code != 200:
            return None
        data = response.json()
    except Exception:
        return None
    address = data.get("address") or {}
    parts = []
    for key in ("city", "town", "village", "municipality", "county", "state", "country"):
        value = address.get(key)
        if value and value not in parts:
            parts.append(value)
    if parts:
        return ", ".join(parts[:3])
    return data.get("display_name")


def _reverse_search_links(url: str) -> list[tuple[str, str]]:
    encoded = quote(url, safe="")
    return [
        ("Google Lens", f"https://lens.google.com/uploadbyurl?url={encoded}"),
        ("Yandex", f"https://yandex.com/images/search?rpt=imageview&url={encoded}"),
        ("Bing", f"https://www.bing.com/images/search?view=detailv2&iss=sbi&q=imgurl:{encoded}"),
        ("TinEye", f"https://tineye.com/search?url={encoded}"),
    ]


def _is_url(source: str) -> bool:
    return source.lower().startswith(("http://", "https://"))


def run_image_analysis(source: str, lang: str = "en", geocode: bool = True) -> int:
    """Print the metadata of one image. Returns 0 on success, 1 on failure."""
    labels = _labels(lang)
    print(Style.BRIGHT + Fore.GREEN + "[" +
          Fore.YELLOW + "*" +
          Fore.GREEN + f"] {labels['title']}")
    print()

    if not PILLOW_AVAILABLE:
        print(Style.BRIGHT + Fore.RED + "    " + labels["missing_pillow"])
        return 1

    is_url = _is_url(source)
    try:
        if is_url:
            response = requests.get(
                source, headers={"User-Agent": USER_AGENT}, timeout=30
            )
            response.raise_for_status()
            image = Image.open(io.BytesIO(response.content))
            shown_source = source
        else:
            image = Image.open(source)
            shown_source = os.path.abspath(source)
    except Exception as error:
        print(Style.BRIGHT + Fore.RED + f"    {labels['unreadable']}: {error}")
        return 1

    _row(labels["file"], _ltr(shown_source, lang), lang)
    _row(labels["size"], _ltr(f"{image.width} x {image.height}", lang), lang)

    base, exif_ifd, gps_ifd = _read_exif(image)
    if not base and not exif_ifd and not gps_ifd:
        print("    " + labels["no_exif"])
    else:
        make = str(base.get("Make", "")).strip()
        model = str(base.get("Model", "")).strip()
        camera = " ".join(part for part in (make, model) if part)
        if model and make and model.lower().startswith(make.lower()):
            camera = model
        if camera:
            _row(labels["camera"], _ltr(camera, lang), lang)
        lens = str(exif_ifd.get("LensModel", "")).strip()
        if lens:
            _row(labels["lens"], _ltr(lens, lang), lang)
        taken = (
            exif_ifd.get("DateTimeOriginal")
            or exif_ifd.get("DateTimeDigitized")
            or base.get("DateTime")
        )
        if taken:
            stamp = str(taken).strip().replace(":", "-", 2)
            _row(labels["taken"], _ltr(stamp, lang), lang)

        latitude, longitude, altitude = _coordinates(gps_ifd)
        if latitude is None or longitude is None:
            print("    " + labels["no_gps"])
        else:
            _row(labels["gps"], _ltr(f"{latitude:.6f}, {longitude:.6f}", lang), lang)
            if altitude is not None:
                _row(labels["altitude"], _ltr(f"{altitude:.0f} m", lang), lang)
            map_url = (
                "https://www.openstreetmap.org/?mlat="
                f"{latitude:.6f}&mlon={longitude:.6f}#map=16/{latitude:.6f}/{longitude:.6f}"
            )
            _row(labels["map"], _ltr(map_url, lang), lang)
            if geocode:
                place = _place_name(latitude, longitude, lang)
                _row(labels["place"], place if place else labels["place_failed"], lang)
            else:
                _row(labels["place"], labels["place_failed"], lang)

    if is_url:
        print("    " + labels["search"] + ":")
        for name, link in _reverse_search_links(shown_source):
            print("      " + Style.BRIGHT + Fore.WHITE + name.ljust(LABEL_WIDTH) +
                  Style.RESET_ALL + _ltr(link, lang))
    else:
        print("    " + labels["search"] + ":")
        print("      " + labels["search_local"])

    return 0
