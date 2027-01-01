# Storefront photo tests: upload checks, EXIF rules, reuse, access control.
import io
from datetime import datetime

from PIL import Image

import photos
from conftest import make_photo
from test_core import visit_body


def now_exif():
    return datetime.now().strftime("%Y:%m:%d %H:%M:%S")


def upload(client, headers, outlet, data, name="shop.jpg", now=None):
    now = now or datetime.now().isoformat(timespec="seconds")
    return client.post(
        "/api/photos", headers=headers,
        data={"outlet_id": outlet["outlet_id"], "client_local_time": now},
        files={"file": (name, data, "image/jpeg")})


def test_clean_fresh_geotagged_photo_scores_bonus(client, bdm5, outlets5):
    o = outlets5[0]
    data = make_photo(11, exif={"time": now_exif(),
                                "gps": (o["lat"], o["lng"])})
    res = upload(client, bdm5, o, data)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["points"] == 10
    assert "geotag_ok" in body["flags"]


def test_photo_without_metadata_is_penalised(client, bdm5, outlets5):
    res = upload(client, bdm5, outlets5[0], make_photo(12)).json()
    assert "no_metadata" in res["flags"] and res["points"] == -10


def test_stale_photo(client, bdm5, outlets5):
    old = "2020:01:01 10:00:00"
    res = upload(client, bdm5, outlets5[0],
                 make_photo(13, exif={"time": old})).json()
    assert "stale" in res["flags"]


def test_photo_taken_far_away(client, bdm5, outlets5):
    o = outlets5[0]
    data = make_photo(14, exif={"time": now_exif(),
                                "gps": (o["lat"] + 0.05, o["lng"])})
    res = upload(client, bdm5, o, data).json()
    assert "photo_far" in res["flags"]


def test_blurry_and_low_resolution(client, bdm5, outlets5):
    blurry = upload(client, bdm5, outlets5[0],
                    make_photo(15, blur=True,
                               exif={"time": now_exif()})).json()
    assert "blurry" in blurry["flags"]
    tiny = upload(client, bdm5, outlets5[0],
                  make_photo(16, size=(200, 150),
                             exif={"time": now_exif()})).json()
    assert "low_res" in tiny["flags"]


def test_rejects_non_images_and_empty(client, bdm5, outlets5):
    bad = upload(client, bdm5, outlets5[0], b"not an image")
    assert bad.status_code == 400
    assert upload(client, bdm5, outlets5[0], b"").status_code == 400
    gif = io.BytesIO()
    Image.new("RGB", (600, 600)).save(gif, "GIF")
    assert upload(client, bdm5, outlets5[0],
                  gif.getvalue()).status_code == 400


def test_photo_applies_to_visit_trust(client, bdm5, outlets5):
    o = outlets5[1]
    data = make_photo(21, exif={"time": now_exif(),
                                "gps": (o["lat"], o["lng"])})
    pid = upload(client, bdm5, o, data).json()["photo_id"]
    visit = client.post("/api/visits", headers=bdm5,
                        json=visit_body(o, photo_id=pid)).json()
    labels = [r[0] for r in visit["reasons"]]
    assert any("storefront photo" in label.lower() for label in labels)
    assert visit["trust_score"] == "High"


def test_reused_photo_is_flagged(client, bdm5, outlets5):
    a, b = outlets5[2], outlets5[3]
    data = make_photo(31, exif={"time": now_exif()})
    first = upload(client, bdm5, a, data).json()["photo_id"]
    client.post("/api/visits", headers=bdm5,
                json=visit_body(a, photo_id=first))
    second = upload(client, bdm5, b, data).json()
    assert "reused" in second["flags"]
    visit = client.post("/api/visits", headers=bdm5,
                        json=visit_body(b, photo_id=second["photo_id"])).json()
    assert any("already used" in r[0] for r in visit["reasons"])
    assert visit["trust_score"] in ("Medium", "Low")


def test_photo_must_match_bdm_outlet_and_be_unused(client, bdm5, bdm6,
                                                   outlets5):
    o, other = outlets5[4], outlets5[5]
    pid = upload(client, bdm5, o,
                 make_photo(41, exif={"time": now_exif()})).json()["photo_id"]
    wrong_outlet = client.post("/api/visits", headers=bdm5,
                               json=visit_body(other, photo_id=pid))
    assert wrong_outlet.status_code == 400
    assert client.post("/api/visits", headers=bdm5,
                       json=visit_body(o, photo_id=pid)).status_code == 200
    assert client.post("/api/visits", headers=bdm5,
                       json=visit_body(o, photo_id=pid)).status_code == 400
    assert client.post("/api/visits", headers=bdm5,
                       json=visit_body(o, photo_id="nope")).status_code == 400


def test_photo_access_control(client, bdm5, bdm6, manager, outlets5):
    pid = upload(client, bdm5, outlets5[6],
                 make_photo(51, exif={"time": now_exif()})).json()["photo_id"]
    url = "/api/photos/" + pid
    assert client.get(url).status_code == 401
    assert client.get(url, headers=bdm6).status_code == 403
    mine = client.get(url, headers=bdm5)
    assert mine.status_code == 200
    assert mine.headers["content-type"] == "image/jpeg"
    assert mine.headers["x-content-type-options"] == "nosniff"
    assert client.get(url, headers=manager).status_code == 200


def test_upload_requires_bdm(client, manager, outlets5):
    res = upload(client, manager, outlets5[0], make_photo(61))
    assert res.status_code == 403


def test_analyse_hash_and_sharpness_helpers():
    sharp = Image.open(io.BytesIO(make_photo(71)))
    soft = Image.open(io.BytesIO(make_photo(71, blur=True)))
    assert photos.sharpness(sharp) > photos.SHARPNESS_MIN > photos.sharpness(
        soft)
    same = photos.dhash(sharp)
    assert photos.hamming(same, photos.dhash(sharp)) == 0
