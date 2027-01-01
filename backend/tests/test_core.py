# Core API tests: auth, role guards, visit scoring, follow-ups.
from conftest import pick_outlets


def visit_body(outlet, **extra):
    body = {"bdm_id": "BDM005", "outlet_id": outlet["outlet_id"],
            "lat": outlet["lat"], "lng": outlet["lng"], "accuracy_m": 10,
            "dwell_sec": 600, "checklist_answers": {}, "notes": ""}
    body.update(extra)
    return body


def test_login_and_portals(client):
    ok = client.post("/api/auth/login", json={
        "portal": "bdm", "username": "bdm005", "password": "bdm005@2026"})
    assert ok.status_code == 200
    wrong_portal = client.post("/api/auth/login", json={
        "portal": "manager", "username": "BDM005",
        "password": "bdm005@2026"})
    assert wrong_portal.status_code in (401, 403)
    bad = client.post("/api/auth/login", json={
        "portal": "bdm", "username": "nobody", "password": "x"})
    assert bad.status_code == 401


def test_lockout_after_five_failures(client):
    for _ in range(5):
        client.post("/api/auth/login", json={
            "portal": "bdm", "username": "BDM011", "password": "bad"})
    locked = client.post("/api/auth/login", json={
        "portal": "bdm", "username": "BDM011", "password": "bdm011@2026"})
    assert locked.status_code == 429


def test_role_guards(client, bdm5, bdm6, manager):
    assert client.get("/api/bdms/BDM005/beat").status_code == 401
    assert client.get("/api/bdms/BDM006/beat", headers=bdm5).status_code == 403
    assert client.get("/api/manager/overview", headers=bdm5).status_code == 403
    assert client.get("/api/manager/revenue-at-risk",
                      headers=bdm5).status_code == 403
    assert client.get("/api/manager/revenue-at-risk",
                      headers=manager).status_code == 200


def test_clean_visit_is_high_and_drive_by_is_low(client, bdm5, outlets5):
    clean = client.post("/api/visits", json=visit_body(outlets5[0]),
                        headers=bdm5).json()
    assert clean["trust_score"] == "High"
    assert clean["confirmation"] is None
    far = visit_body(outlets5[1], lat=outlets5[1]["lat"] + 0.0054,
                     dwell_sec=60)
    low = client.post("/api/visits", json=far, headers=bdm5).json()
    assert low["trust_score"] == "Low"
    assert low["confirmation"]["token"]


def test_cannot_log_for_another_bdm(client, bdm6, outlets5):
    res = client.post("/api/visits", json=visit_body(outlets5[2]),
                      headers=bdm6)
    assert res.status_code == 403


def test_simulated_location_is_recorded(client, bdm5, outlets5):
    body = visit_body(outlets5[3], location_source="simulated")
    res = client.post("/api/visits", json=body, headers=bdm5).json()
    labels = [r[0] for r in res["reasons"]]
    assert any("simulated" in label.lower() for label in labels)


def test_followup_lifecycle(client, bdm5, bdm6, manager, outlets5):
    body = visit_body(outlets5[4], checklist_answers={
        "agreed_action": "Send scheme sheet"})
    visit = client.post("/api/visits", json=body, headers=bdm5).json()
    home = client.get("/api/bdms/BDM005/home", headers=bdm5).json()
    assert any(f["visit_id"] == visit["visit_id"] for f in home["followups"])
    url = "/api/followups/%s/done" % visit["visit_id"]
    assert client.post(url, headers=bdm6).status_code == 403
    assert client.post(url, headers=manager).status_code == 403
    assert client.post(url, headers=bdm5).status_code == 200
