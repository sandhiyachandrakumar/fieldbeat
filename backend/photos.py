# Storefront photo analysis: metadata, sharpness, near-duplicate hashing.
import hashlib
import io
import math
from datetime import datetime

from PIL import Image, ImageFilter, ImageOps, ImageStat

MAX_BYTES = 8 * 1024 * 1024
MIN_SIDE = 480
SHARPNESS_MIN = 25.0
FRESH_MINUTES = 30
GPS_FAR_M = 300.0
DUPLICATE_BITS = 6
ALLOWED = {"JPEG", "PNG", "WEBP"}


class PhotoError(ValueError):
    """Raised for files that are not usable photos."""


def _ratio(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _dms(parts, ref):
    try:
        deg, minutes, seconds = (_ratio(p) for p in parts)
        value = deg + minutes / 60 + seconds / 3600
    except (TypeError, ValueError):
        return None
    return -value if ref in ("S", "W") else value


def read_exif(img):
    """Return (taken_at, lat, lng); any may be None."""
    taken = lat = lng = None
    try:
        exif = img.getexif()
        raw = exif.get_ifd(0x8769).get(36867) or exif.get(306)
        if raw:
            taken = datetime.strptime(str(raw).strip(), "%Y:%m:%d %H:%M:%S")
        gps = exif.get_ifd(0x8825)
        if gps and 2 in gps and 4 in gps:
            lat = _dms(gps[2], gps.get(1))
            lng = _dms(gps[4], gps.get(3))
    except (ValueError, TypeError, KeyError, OSError):
        pass
    return taken, lat, lng


def sharpness(img):
    """Variance of a Laplacian on a 512 px greyscale copy; low is blurry."""
    grey = ImageOps.exif_transpose(img).convert("L")
    grey.thumbnail((512, 512))
    kernel = ImageFilter.Kernel((3, 3), [0, 1, 0, 1, -4, 1, 0, 1, 0],
                                scale=1, offset=128)
    return float(ImageStat.Stat(grey.filter(kernel)).var[0])


def dhash(img):
    """64-bit difference hash as a 16 character hex string."""
    small = ImageOps.exif_transpose(img).convert("L").resize(
        (9, 8), Image.LANCZOS)
    pixels = list(small.tobytes())
    bits = 0
    for row in range(8):
        for col in range(8):
            left = pixels[row * 9 + col]
            right = pixels[row * 9 + col + 1]
            bits = (bits << 1) | (1 if left > right else 0)
    return "%016x" % bits


def hamming(a_hex, b_hex):
    return bin(int(a_hex, 16) ^ int(b_hex, 16)).count("1")


def analyse(data, client_now=None):
    """Inspect an upload. Returns metrics plus a re-encoded JPEG."""
    if not data:
        raise PhotoError("The file is empty.")
    if len(data) > MAX_BYTES:
        raise PhotoError("The photo is larger than 8 MB.")
    try:
        probe = Image.open(io.BytesIO(data))
        fmt = probe.format
        probe.verify()
        img = Image.open(io.BytesIO(data))
        img.load()
    except Exception as err:
        raise PhotoError("This file is not a readable image.") from err
    if fmt not in ALLOWED:
        raise PhotoError("Use a JPEG, PNG or WebP photo.")
    width, height = img.size
    taken, lat, lng = read_exif(img)

    age_min = None
    if taken and client_now:
        age_min = abs((client_now - taken).total_seconds()) / 60.0

    clean = ImageOps.exif_transpose(img).convert("RGB")
    clean.thumbnail((1280, 1280))
    out = io.BytesIO()
    clean.save(out, "JPEG", quality=80, optimize=True)
    return {
        "width": width,
        "height": height,
        "sharpness": round(sharpness(img), 1),
        "dhash": dhash(img),
        "sha256": hashlib.sha256(data).hexdigest(),
        "exif_time": taken.isoformat() if taken else None,
        "exif_lat": lat,
        "exif_lng": lng,
        "age_min": age_min,
        "jpeg": out.getvalue(),
    }


def haversine_m(lat1, lng1, lat2, lng2):
    radius = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = p2 - p1
    dlmb = math.radians(lng2 - lng1)
    a = (math.sin(dphi / 2) ** 2
         + math.cos(p1) * math.cos(p2) * math.sin(dlmb / 2) ** 2)
    return 2 * radius * math.asin(math.sqrt(a))


def evaluate(info, outlet, check_lat, check_lng, duplicate_of=None):
    """Turn photo metrics into (points, reasons, flags) for trust scoring."""
    points = 0
    reasons = []
    flags = []

    if duplicate_of:
        points -= 40
        flags.append("reused")
        reasons.append(["Photo matches one already used for visit %s"
                        % duplicate_of, -40])

    if info["exif_time"] is None:
        points -= 10
        flags.append("no_metadata")
        reasons.append(["Photo has no camera metadata (screenshot or "
                        "forwarded image?)", -10])
    elif info["age_min"] is not None and info["age_min"] > FRESH_MINUTES:
        points -= 20
        flags.append("stale")
        reasons.append(["Photo was taken %.0f min from now, not at the "
                        "visit" % info["age_min"], -20])

    if info["exif_lat"] is not None and info["exif_lng"] is not None:
        if outlet["has_coords"]:
            ref = (outlet["lat"], outlet["lng"])
        else:
            ref = (check_lat, check_lng)
        away = haversine_m(info["exif_lat"], info["exif_lng"], *ref)
        if away > GPS_FAR_M:
            points -= 25
            flags.append("photo_far")
            reasons.append(["Photo geotag is %.0f m from the outlet" % away,
                            -25])
        else:
            flags.append("geotag_ok")

    if min(info["width"], info["height"]) < MIN_SIDE:
        points -= 10
        flags.append("low_res")
        reasons.append(["Photo resolution is too low to read the shop "
                        "board", -10])
    elif info["sharpness"] < SHARPNESS_MIN:
        points -= 10
        flags.append("blurry")
        reasons.append(["Photo is blurry", -10])

    if points == 0:
        if info["age_min"] is not None:
            points = 10
            reasons.append(["Fresh, sharp storefront photo attached", 10])
        else:
            reasons.append(["Storefront photo attached", 0])
    return points, reasons, flags
