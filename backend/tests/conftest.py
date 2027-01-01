# Test fixtures: seed a throwaway database and build an API client.
import io
import os
import random
import sqlite3
import sys
import tempfile
from pathlib import Path

import pytest
from PIL import Image, ImageDraw, ImageFilter, TiffImagePlugin

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

TMP = Path(tempfile.mkdtemp(prefix="fieldbeat-test-"))
os.environ["FIELDBEAT_DB"] = str(TMP / "test.db")
os.environ["FIELDBEAT_UPLOADS"] = str(TMP / "uploads")
os.environ["FIELDBEAT_NOTIFY"] = "mock"
os.environ["FIELDBEAT_DEMO"] = "1"

import seed  # noqa: E402

seed.main()

import main  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


@pytest.fixture(scope="session")
def client():
    return TestClient(main.app)


def _login(client, portal, user, password):
    res = client.post("/api/auth/login", json={
        "portal": portal, "username": user, "password": password})
    assert res.status_code == 200, res.text
    return {"Authorization": "Bearer " + res.json()["token"]}


@pytest.fixture(scope="session")
def bdm5(client):
    return _login(client, "bdm", "BDM005", "bdm005@2026")


@pytest.fixture(scope="session")
def bdm6(client):
    return _login(client, "bdm", "BDM006", "bdm006@2026")


@pytest.fixture(scope="session")
def manager(client):
    return _login(client, "manager", "manager", "manager@2026")


def pick_outlets(bdm_id, count, **where):
    """Return outlets with coordinates, outside clusters, for one BDM."""
    conn = sqlite3.connect(os.environ["FIELDBEAT_DB"])
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        "SELECT * FROM outlets WHERE bdm_id = ? AND has_coords = 1 "
        "AND cluster_id IS NULL ORDER BY outlet_id", (bdm_id,)).fetchall()
    conn.close()
    return [dict(r) for r in rows][:count]


@pytest.fixture(scope="session")
def outlets5():
    return pick_outlets("BDM005", 12)


def make_photo(seed_value=1, blur=False, size=(900, 700), exif=None):
    """Create a synthetic storefront-like JPEG; optional EXIF dict."""
    rng = random.Random(seed_value)
    img = Image.new("RGB", size, (rng.randint(0, 255),) * 3)
    draw = ImageDraw.Draw(img)
    for _ in range(80):
        x, y = rng.randint(0, size[0]), rng.randint(0, size[1])
        draw.rectangle(
            [x, y, x + rng.randint(10, 160), y + rng.randint(10, 160)],
            fill=tuple(rng.randint(0, 255) for _ in range(3)))
    for i in range(0, size[0], 12):
        draw.line([(i, 0), (i, size[1])], fill=(0, 0, 0), width=1)
    if blur:
        img = img.filter(ImageFilter.GaussianBlur(14))
    out = io.BytesIO()
    if exif:
        data = Image.Exif()
        if "time" in exif:
            data[0x8769] = {36867: exif["time"]}
        if "gps" in exif:
            lat, lng = exif["gps"]

            def dms(value):
                value = abs(value)
                deg = int(value)
                mins = int((value - deg) * 60)
                secs = round(((value - deg) * 60 - mins) * 60 * 100)
                rat = TiffImagePlugin.IFDRational
                return (rat(deg, 1), rat(mins, 1), rat(secs, 100))
            data[0x8825] = {1: "N" if lat >= 0 else "S", 2: dms(lat),
                            3: "E" if lng >= 0 else "W", 4: dms(lng)}
        img.save(out, "JPEG", quality=92, exif=data)
    else:
        img.save(out, "JPEG", quality=92)
    return out.getvalue()
