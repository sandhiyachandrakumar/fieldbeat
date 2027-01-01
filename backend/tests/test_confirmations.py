# Owner confirmation tests: gateway safety, public link, expiry, resend.
import sqlite3
from datetime import datetime, timedelta

import pytest

import main
import notify
from conftest import pick_outlets
from test_core import visit_body


def low_visit(client, headers, outlet):
    body = visit_body(outlet, lat=outlet["lat"] + 0.0054, dwell_sec=60)
    return client.post("/api/visits", json=body, headers=headers).json()


def test_phone_normalisation():
    assert notify.normalise_phone("98765 43210") == "+919876543210"
    assert notify.normalise_phone("+91 98765 43210") == "+919876543210"
    assert notify.normalise_phone("09876543210") == "+919876543210"
    assert notify.normalise_phone("12345") is None
    assert notify.normalise_phone(None) is None
    assert notify.mask_phone("+919876543210").endswith("3210")


def test_real_owners_are_never_texted_by_default(monkeypatch):
    monkeypatch.setenv("FIELDBEAT_NOTIFY", "twilio_sms")
    monkeypatch.delenv("FIELDBEAT_NOTIFY_LIVE", raising=False)
    monkeypatch.delenv("FIELDBEAT_TEST_PHONE", raising=False)
    sent = []
    monkeypatch.setattr(notify, "post_form",
                        lambda *a, **k: sent.append(a) or (201, {}))
    out = notify.send_confirmation("9876543210", "hello")
    assert out["status"] == "not_sent"
    assert not sent


def test_test_phone_receives_when_not_live(monkeypatch):
    monkeypatch.setenv("FIELDBEAT_NOTIFY", "twilio_whatsapp")
    monkeypatch.setenv("FIELDBEAT_TEST_PHONE", "9000000001")
    monkeypatch.setenv("TWILIO_ACCOUNT_SID", "ACtest")
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", "secret")
    monkeypatch.setenv("TWILIO_FROM", "+14155238886")
    calls = []

    def fake(url, fields, user, password, timeout=8):
        calls.append(fields)
        return 201, {"sid": "SM123", "status": "queued"}
    monkeypatch.setattr(notify, "post_form", fake)
    out = notify.send_confirmation("9876543210", "hello")
    assert out["status"] == "queued" and out["provider_id"] == "SM123"
    assert calls[0]["To"] == "whatsapp:+919000000001"
    assert calls[0]["From"] == "whatsapp:+14155238886"


def test_gateway_failure_is_reported_not_raised(monkeypatch):
    monkeypatch.setenv("FIELDBEAT_NOTIFY", "twilio_sms")
    monkeypatch.setenv("FIELDBEAT_NOTIFY_LIVE", "1")
    monkeypatch.setenv("TWILIO_ACCOUNT_SID", "ACtest")
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", "secret")
    monkeypatch.setenv("TWILIO_FROM", "+10000000000")

    def boom(*a, **k):
        raise OSError("network down")
    monkeypatch.setattr(notify, "post_form", boom)
    out = notify.send_confirmation("9876543210", "hello")
    assert out["status"] == "failed" and "network down" in out["error"]


def test_visit_creates_confirmation_with_link(client, bdm5, outlets5):
    res = low_visit(client, bdm5, outlets5[5])
    conf = res["confirmation"]
    assert conf["link"].endswith("/confirm/" + conf["token"])
    row = client.get("/api/confirmations/" + conf["token"]).json()
    assert row["status"] == "Pending" and row["expired"] is False
    assert set(row) == {"status", "created_at", "expires_at", "outlet",
                        "bdm", "visit_date", "check_in", "expired"}


def test_owner_confirm_and_deny(client, bdm5, outlets5):
    yes = low_visit(client, bdm5, outlets5[6])["confirmation"]["token"]
    no = low_visit(client, bdm5, outlets5[7])["confirmation"]["token"]
    a = client.post("/api/confirmations/" + yes, json={"confirmed": True})
    assert a.json()["trust_score"] == "High"
    b = client.post("/api/confirmations/" + no, json={"confirmed": False})
    assert b.json()["trust_score"] == "Denied"
    again = client.post("/api/confirmations/" + no, json={"confirmed": True})
    assert again.json()["already_answered"] is True


def test_expired_link_is_gone(client, bdm5, outlets5):
    token = low_visit(client, bdm5, outlets5[8])["confirmation"]["token"]
    old = (datetime.now() - timedelta(hours=1)).isoformat(timespec="seconds")
    conn = sqlite3.connect(main.DB_PATH)
    conn.execute("UPDATE confirmations SET expires_at = ? WHERE token = ?",
                 (old, token))
    conn.commit()
    conn.close()
    res = client.post("/api/confirmations/" + token, json={"confirmed": True})
    assert res.status_code == 410
    assert client.get("/api/confirmations/" + token).json()["expired"]


def test_unknown_token_404(client):
    assert client.get("/api/confirmations/nope").status_code == 404
    res = client.post("/api/confirmations/nope", json={"confirmed": True})
    assert res.status_code == 404


def test_resend_only_for_own_pending(client, bdm5, bdm6, outlets5):
    visit = low_visit(client, bdm5, outlets5[9])
    url = "/api/visits/%s/resend-confirmation" % visit["visit_id"]
    assert client.post(url, headers=bdm6).status_code == 404
    assert client.post(url, headers=bdm5).status_code == 200
    token = visit["confirmation"]["token"]
    client.post("/api/confirmations/" + token, json={"confirmed": True})
    assert client.post(url, headers=bdm5).status_code == 409


def test_inbox_listing_hidden_when_demo_off(client, monkeypatch):
    assert client.get("/api/confirmations").status_code == 200
    monkeypatch.setenv("FIELDBEAT_DEMO", "0")
    assert client.get("/api/confirmations").status_code == 404
    monkeypatch.setenv("FIELDBEAT_DEMO", "1")


def test_delivery_status_recorded(client, bdm5, outlets5):
    token = low_visit(client, bdm5, outlets5[10])["confirmation"]["token"]
    rows = client.get("/api/confirmations").json()
    mine = [r for r in rows if r["token"] == token][0]
    assert mine["delivery_status"] == "mock" and mine["channel"] == "mock"
