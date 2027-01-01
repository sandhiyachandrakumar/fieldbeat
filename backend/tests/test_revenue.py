# Revenue at risk tests: shape, arithmetic and access.


def test_revenue_at_risk_shape_and_totals(client, manager):
    data = client.get("/api/manager/revenue-at-risk", headers=manager).json()
    outlets = data["outlets"]
    assert outlets and data["totals"]["outlets"] == len(outlets)
    assert data["totals"]["monthly"] == sum(o["at_risk"] for o in outlets)
    assert data["totals"]["annual"] == data["totals"]["monthly"] * 12
    assert sum(b["monthly"] for b in data["by_bdm"]) == \
        data["totals"]["monthly"]
    assert set(data["by_segment"]) <= {"Declining", "Quiet"}
    assert all(o["at_risk"] > 0 for o in outlets)
    assert outlets == sorted(outlets, key=lambda o: -o["at_risk"])


def test_at_risk_is_baseline_minus_current(client, manager):
    data = client.get("/api/manager/revenue-at-risk", headers=manager).json()
    for o in data["outlets"][:50]:
        assert abs(o["at_risk"] - max(0, o["baseline"] - o["current"])) <= 1


def test_quiet_outlets_have_no_current_billing(client, manager):
    data = client.get("/api/manager/revenue-at-risk", headers=manager).json()
    quiet = [o for o in data["outlets"] if o["segment"] == "Quiet"]
    assert quiet and all(o["current"] == 0 for o in quiet)
