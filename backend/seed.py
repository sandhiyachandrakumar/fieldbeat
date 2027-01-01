# Cleans the 4 CSVs and builds backend/fieldbeat.db; run once before the API.
import json
import math
import os
import re
import sqlite3
from datetime import date, datetime
from pathlib import Path

import pandas as pd

from auth import (
    MANAGER_PASSWORD,
    MANAGER_USERNAME,
    demo_password,
    hash_password,
)

TODAY = "2026-07-31"
TODAY_DATE = date(2026, 7, 31)
WINDOW_START = date(2026, 5, 1)
MONTHS = ["2026-02", "2026-03", "2026-04", "2026-05", "2026-06", "2026-07"]

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
DB_PATH = Path(
    os.environ.get("FIELDBEAT_DB")
    or Path(__file__).resolve().parent / "fieldbeat.db"
)

CLUSTER_RADIUS_M = 50.0
DECLINE_RATIO = 0.70
HIGH_VALUE_PERCENTILE = 0.75
URGENCY = {"Declining": 2.0, "Quiet": 1.2, "Active": 0.35, "Never Billed": 0.4}
NEVER_BILLED_BASE_FRACTION = 0.10
NEVER_BILLED_CAP = 25.0

TOWN_ALIASES = {
    "mdu": "madurai",
    "madras": "chennai",
    "cbe": "coimbatore",
    "tiruchirappalli": "trichy",
    "tanjore": "thanjavur",
    "nellai": "tirunelveli",
    "tiruppur": "tirupur",
}

SCHEMA = """
CREATE TABLE bdms (
    bdm_id TEXT PRIMARY KEY,
    name TEXT,
    territory TEXT,
    phone TEXT,
    joined TEXT
);
CREATE TABLE outlets (
    outlet_id TEXT PRIMARY KEY,
    name TEXT,
    type TEXT,
    town TEXT,
    owner TEXT,
    phone TEXT,
    onboarded TEXT,
    credit_days INTEGER,
    lat REAL,
    lng REAL,
    has_coords INTEGER,
    bdm_id TEXT,
    segment TEXT,
    cluster_id INTEGER,
    last_month_billing REAL,
    avg_6m REAL,
    prior4_avg REAL,
    drop_pct REAL,
    peak REAL,
    value_at_stake REAL,
    high_value INTEGER,
    raw_base REAL,
    priority_scale REAL,
    priority_score REAL,
    last_visit_date TEXT
);
CREATE TABLE billing_monthly (
    outlet_id TEXT,
    month TEXT,
    units INTEGER,
    value REAL,
    PRIMARY KEY (outlet_id, month)
);
CREATE TABLE visits (
    visit_id TEXT PRIMARY KEY,
    source TEXT,
    bdm_id TEXT,
    outlet_id TEXT,
    visit_date TEXT,
    check_in TEXT,
    duration_min REAL,
    purpose TEXT,
    remarks TEXT,
    in_window INTEGER,
    lat REAL,
    lng REAL,
    accuracy_m REAL,
    dwell_sec REAL,
    distance_m REAL,
    checklist_answers TEXT,
    notes TEXT,
    trust_score TEXT,
    trust_points INTEGER,
    trust_reasons TEXT,
    flag_cross_territory INTEGER DEFAULT 0,
    cluster_visit INTEGER DEFAULT 0,
    created_at TEXT,
    followup_status TEXT,
    photo_id TEXT,
    location_source TEXT
);
CREATE TABLE confirmations (
    token TEXT PRIMARY KEY,
    visit_id TEXT,
    outlet_id TEXT,
    bdm_id TEXT,
    phone TEXT,
    message TEXT,
    status TEXT,
    created_at TEXT,
    responded_at TEXT,
    channel TEXT,
    delivery_status TEXT,
    delivery_error TEXT,
    provider_id TEXT,
    sent_to TEXT,
    expires_at TEXT
);
CREATE TABLE photos (
    photo_id TEXT PRIMARY KEY,
    bdm_id TEXT,
    outlet_id TEXT,
    visit_id TEXT,
    filename TEXT,
    sha256 TEXT,
    dhash TEXT,
    width INTEGER,
    height INTEGER,
    sharpness REAL,
    exif_time TEXT,
    exif_lat REAL,
    exif_lng REAL,
    client_age_min REAL,
    created_at TEXT
);
CREATE TABLE data_quality (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT,
    ref TEXT,
    detail TEXT
);
CREATE TABLE users (
    username TEXT PRIMARY KEY,
    role TEXT,
    bdm_id TEXT,
    display_name TEXT,
    salt TEXT,
    pw_hash TEXT
);
CREATE INDEX ix_visits_outlet ON visits(outlet_id);
CREATE INDEX ix_visits_bdm ON visits(bdm_id, visit_date);
"""


# --------------------------------------------------------------- helpers --
def is_blank(value):
    if value is None:
        return True
    try:
        return bool(pd.isna(value))
    except (TypeError, ValueError):
        return False


def norm_town(raw):
    text = re.sub(r"\s+", " ", str(raw or "")).strip().lower()
    return TOWN_ALIASES.get(text, text)


def norm_phone(raw):
    """Return a 10-digit Indian mobile number or None."""
    if is_blank(raw):
        return None
    text = str(raw).strip()
    if re.fullmatch(r"\d+\.0", text):
        text = text[:-2]
    digits = re.sub(r"\D", "", text)
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    if len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    if len(digits) == 10 and digits[0] in "6789":
        return digits
    return None


def parse_date(raw):
    if is_blank(raw):
        return None
    text = str(raw).strip()
    for fmt in ("%d/%m/%Y", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d", "%d-%m-%Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def parse_time(raw):
    if is_blank(raw):
        return None
    match = re.match(r"(\d{1,2}):(\d{2})", str(raw))
    if not match:
        return None
    return f"{int(match.group(1)):02d}:{match.group(2)}"


def parse_credit(raw):
    if is_blank(raw):
        return None
    text = str(raw).strip().lower()
    if text == "cod":
        return 0
    match = re.search(r"\d+", text)
    return int(match.group()) if match else None


def clean_name(raw):
    return re.sub(r"\s+", " ", str(raw or "")).strip()


def name_key(raw):
    text = clean_name(raw).lower()
    return re.sub(r"\s*-\s*branch$", "", text)


def haversine_m(lat1, lng1, lat2, lng2):
    radius = 6371000.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = phi2 - phi1
    dlam = math.radians(lng2 - lng1)
    a = (
        math.sin(dphi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(dlam / 2) ** 2
    )
    return 2 * radius * math.asin(math.sqrt(a))


class UnionFind:
    def __init__(self, items):
        self.parent = {item: item for item in items}

    def find(self, item):
        while self.parent[item] != item:
            self.parent[item] = self.parent[self.parent[item]]
            item = self.parent[item]
        return item

    def union(self, first, second):
        root_a, root_b = self.find(first), self.find(second)
        if root_a != root_b:
            low, high = sorted((root_a, root_b))
            self.parent[high] = low


def classify(series):
    """Segment from 6 monthly billing values, oldest first."""
    if sum(series) <= 0:
        return "Never Billed"
    if series[4] <= 0 and series[5] <= 0:
        return "Quiet"
    prior4 = sum(series[:4]) / 4
    last2 = sum(series[4:]) / 2
    if series[5] <= 0 or (prior4 > 0 and last2 < DECLINE_RATIO * prior4):
        return "Declining"
    return "Active"


def recency_factor(days):
    if days is None:
        return 2.0
    return min(2.0, max(0.3, 0.3 + days / 45.0))


def log_dq(rows, kind, ref, detail):
    rows.append((kind, ref, detail))


def minutes_of(stamp):
    if is_blank(stamp) or not stamp:
        return None
    hours, minutes = stamp.split(":")
    return int(hours) * 60 + int(minutes)


def score_legacy(visits, coords):
    """Score self-reported log rows; returns {row_index: (level, pts, json)}.

    Legacy rows carry no location or owner evidence, so the best level
    they can reach is Medium.
    """
    ordered = visits.copy()
    minute = ordered["check_in"].map(minutes_of).astype(object)
    ordered["minute"] = minute.where(minute.notna(), None)
    ordered["daily"] = ordered.groupby(["bdm_id", "visit_date"])[
        "visit_id"].transform("count")
    ordered = ordered.sort_values(
        ["bdm_id", "visit_date", "minute", "visit_id"])

    results = {}
    previous = None
    for idx, row in ordered.iterrows():
        points = 0
        reasons = []

        def add(label, value):
            reasons.append([label, value])
            return value

        if row["flag_cross_territory"]:
            points += add("Outlet is outside this BDM's territory", -10)
        if row["visit_date"].weekday() == 6:
            points += add("Logged on a Sunday", -10)
        duration = row["duration_min"]
        if pd.isna(duration):
            points += add("No duration recorded", -10)
        else:
            if duration <= 5:
                points += add("Very short visit", -10)
            if row["remarks"] == "shop closed" and duration >= 20:
                points += add("Shop closed but visit lasted 20+ min", -35)
        if row["dup_same_day"]:
            points += add("Same outlet logged twice in one day", -25)
        if row["daily"] >= 12:
            points += add("%d visits logged by this BDM in one day"
                          % row["daily"], -15)
        minute = row["minute"]
        if minute is not None and (minute < 420 or minute > 1200):
            points += add("Check-in before 7 am or after 8 pm", -15)

        same_day = (
            previous is not None
            and previous["bdm_id"] == row["bdm_id"]
            and previous["visit_date"] == row["visit_date"]
        )
        if same_day and minute is not None \
                and previous["minute"] is not None \
                and previous["outlet_id"] != row["outlet_id"]:
            gap = minute - previous["minute"]
            if 0 <= gap < 10:
                points += add("Previous visit logged under 10 min earlier",
                              -20)
            first = coords.get(previous["outlet_id"])
            second = coords.get(row["outlet_id"])
            if first and second and gap >= 0:
                km = haversine_m(first[0], first[1],
                                 second[0], second[1]) / 1000
                speed = km / (max(gap, 1) / 60)
                if km >= 2 and speed > 80:
                    points += add("Implied %.0f km/h from the previous "
                                  "visit (%.0f km apart)" % (speed, km),
                                  -30)
        previous = row

        total = 100 + points
        level = "Low" if total < 50 else "Medium"
        results[idx] = (level, max(0, total), json.dumps(reasons))
    return results


# ------------------------------------------------------------------ main --
def load_outlets(dq):
    frame = pd.read_csv(DATA_DIR / "outlets.csv", dtype=str)
    frame.columns = [c.strip() for c in frame.columns]
    frame["Outlet Code"] = frame["Outlet Code"].str.strip()
    frame = frame.sort_values("Outlet Code").reset_index(drop=True)
    frame["lat"] = pd.to_numeric(frame["Latitude"], errors="coerce")
    frame["lng"] = pd.to_numeric(frame["Longitude"], errors="coerce")
    frame["town_key"] = frame["Town"].map(norm_town)
    frame["owner_key"] = frame["Owner Name"].fillna("").str.strip().str.lower()
    return frame


def merge_duplicates(outlets, dq):
    """Return {duplicate_id: canonical_id} using two documented rules."""
    uf = UnionFind(outlets["Outlet Code"].tolist())
    reason = {}

    with_coords = outlets.dropna(subset=["lat", "lng"])
    keys = (
        with_coords["lat"].round(5).astype(str)
        + "|"
        + with_coords["lng"].round(5).astype(str)
        + "|"
        + with_coords["owner_key"]
    )
    for _, group in with_coords.groupby(keys):
        codes = group["Outlet Code"].tolist()
        for other in codes[1:]:
            uf.union(codes[0], other)
            reason[other] = "identical rounded coordinates + owner"

    name_keys = (
        outlets["Outlet Name"].map(name_key)
        + "|"
        + outlets["owner_key"]
        + "|"
        + outlets["town_key"]
    )
    named = outlets[outlets["Outlet Name"].notna()]
    for _, group in named.groupby(name_keys[named.index]):
        codes = group["Outlet Code"].tolist()
        for other in codes[1:]:
            if uf.find(codes[0]) != uf.find(other):
                reason.setdefault(
                    other, "same name + owner + town (no usable coordinates)"
                )
            uf.union(codes[0], other)

    alias = {}
    for code in outlets["Outlet Code"]:
        root = uf.find(code)
        if root != code:
            alias[code] = root
            log_dq(
                dq,
                "duplicate_outlet_merged",
                code,
                "Merged into %s (%s)."
                % (root, reason.get(code, "linked duplicate")),
            )
    return alias


def build_outlet_rows(outlets, alias, dq):
    canonical = outlets[~outlets["Outlet Code"].isin(alias)].copy()
    by_code = outlets.set_index("Outlet Code")
    for dup, root in alias.items():
        for col in ("lat", "lng"):
            if pd.isna(canonical.loc[canonical["Outlet Code"] == root, col]
                       .iloc[0]) and not pd.isna(by_code.loc[dup, col]):
                canonical.loc[canonical["Outlet Code"] == root, col] = (
                    by_code.loc[dup, col]
                )
    return canonical.reset_index(drop=True)


def main():
    dq = []
    bdm_frame = pd.read_csv(DATA_DIR / "bdms.csv", dtype=str)
    bdm_frame["territory_key"] = bdm_frame["Territory"].map(norm_town)
    territory_to_bdm = dict(
        zip(bdm_frame["territory_key"], bdm_frame["BDM Code"].str.strip())
    )

    raw_outlets = load_outlets(dq)
    alias = merge_duplicates(raw_outlets, dq)
    outlets = build_outlet_rows(raw_outlets, alias, dq)
    outlets["bdm_id"] = outlets["town_key"].map(territory_to_bdm)
    unmapped = outlets["bdm_id"].isna().sum()
    if unmapped:
        log_dq(dq, "unmapped_town", "outlets", "%d outlets" % unmapped)

    visits_raw = pd.read_csv(DATA_DIR / "visit-log.csv", dtype=str)
    visit_names = (
        visits_raw.dropna(subset=["Outlet Name"])
        .drop_duplicates("Outlet Code")
        .set_index("Outlet Code")["Outlet Name"]
    )
    missing_name = 0
    names = []
    for _, row in outlets.iterrows():
        name = row["Outlet Name"]
        if is_blank(name):
            missing_name += 1
            name = visit_names.get(row["Outlet Code"])
        names.append(
            clean_name(name) if not is_blank(name)
            else "Outlet " + row["Outlet Code"]
        )
    outlets["name"] = names
    if missing_name:
        log_dq(dq, "missing_outlet_name", "outlets",
               "%d blank names replaced with a placeholder." % missing_name)

    outlets["has_coords"] = (
        outlets["lat"].notna() & outlets["lng"].notna()
    ).astype(int)
    log_dq(dq, "missing_coordinates", "outlets",
           "%d outlets have no coordinates; distance cannot be checked."
           % (len(outlets) - outlets["has_coords"].sum()))
    outlets["phone_clean"] = outlets["Phone"].map(norm_phone)
    log_dq(dq, "invalid_phone", "outlets",
           "%d outlets have no usable phone; owner confirmation cannot be "
           "sent. The dataset has no email column."
           % outlets["phone_clean"].isna().sum())
    log_dq(dq, "status_ignored", "outlets",
           "Status column contradicts billing; segment uses billing only.")

    # ---- billing -----------------------------------------------------
    billing = pd.read_csv(DATA_DIR / "billing-monthly.csv")
    billing["Outlet Code"] = billing["Outlet Code"].str.strip().replace(alias)
    zero_rows = int(((billing["Value"] <= 0) | (billing["Units"] <= 0)).sum())
    billing = billing[(billing["Value"] > 0) & (billing["Units"] > 0)]
    log_dq(dq, "zero_billing_rows", "billing",
           "%d rows with zero units/value treated as not billed." % zero_rows)
    overlap = int(billing.duplicated(["Outlet Code", "Month"]).sum())
    if overlap:
        log_dq(dq, "billing_overlap_after_merge", "billing",
               "%d outlet-months existed under a duplicate and its "
               "canonical outlet; values were summed." % overlap)
    billing = billing.groupby(["Outlet Code", "Month"], as_index=False)[
        ["Units", "Value"]
    ].sum()

    pivot = (
        billing.pivot_table(index="Outlet Code", columns="Month",
                            values="Value", aggfunc="sum")
        .reindex(index=outlets["Outlet Code"], columns=MONTHS)
        .fillna(0.0)
    )

    # ---- segments and metrics ---------------------------------------
    records = {}
    for code, row in pivot.iterrows():
        series = [float(v) for v in row.values]
        prior4 = sum(series[:4]) / 4
        last2 = sum(series[4:]) / 2
        segment = classify(series)
        peak = max(series)
        avg6 = sum(series) / 6
        drop = max(0.0, 1 - last2 / prior4) if prior4 > 0 else 0.0
        if segment == "Declining":
            stake = prior4 if prior4 > 0 else avg6
        elif segment == "Quiet":
            stake = peak
        elif segment == "Active":
            stake = avg6
        else:
            stake = 0.0
        records[code] = {
            "segment": segment, "series": series, "avg6": avg6,
            "prior4": prior4, "drop": drop, "peak": peak, "stake": stake,
        }
    outlets["segment"] = outlets["Outlet Code"].map(
        lambda c: records[c]["segment"])

    billed_values = [
        max(r["prior4"], r["peak"]) for r in records.values()
        if r["segment"] != "Never Billed"
    ]
    threshold = float(pd.Series(billed_values).quantile(HIGH_VALUE_PERCENTILE))

    # ---- 50 m ambiguity clusters -----------------------------------
    located = outlets[outlets["has_coords"] == 1]
    codes = located["Outlet Code"].tolist()
    lats = dict(zip(codes, located["lat"]))
    lngs = dict(zip(codes, located["lng"]))
    uf = UnionFind(codes)
    for i, first in enumerate(codes):
        for second in codes[i + 1:]:
            if abs(lats[first] - lats[second]) > 0.001:
                continue
            distance = haversine_m(lats[first], lngs[first],
                                   lats[second], lngs[second])
            if distance <= CLUSTER_RADIUS_M:
                uf.union(first, second)
    groups = {}
    for code in codes:
        groups.setdefault(uf.find(code), []).append(code)
    cluster_of = {}
    next_id = 0
    for members in groups.values():
        if len(members) > 1:
            next_id += 1
            for code in members:
                cluster_of[code] = next_id
            log_dq(dq, "ambiguity_cluster", "cluster-%d" % next_id,
                   "Outlets within %dm: %s."
                   % (CLUSTER_RADIUS_M, ", ".join(sorted(members))))

    # ---- visits ----------------------------------------------------
    visits = visits_raw.rename(columns={
        "Visit ID": "visit_id", "BDM Code": "bdm_id",
        "Outlet Code": "outlet_id", "Check In": "check_in",
        "Duration (mins)": "duration_min", "Purpose": "purpose",
        "Remarks": "remarks",
    })
    visits["outlet_id"] = visits["outlet_id"].str.strip().replace(alias)
    visits["visit_date"] = visits["Visit Date"].map(parse_date)
    visits["check_in"] = visits["check_in"].map(parse_time)
    visits["duration_min"] = pd.to_numeric(visits["duration_min"],
                                           errors="coerce")
    purpose_map = {"routine": "Routine visit", "followup": "Follow up",
                   "follow up": "Follow up"}
    visits["purpose"] = visits["purpose"].map(
        lambda p: None if is_blank(p)
        else purpose_map.get(p.strip().lower(), p.strip()))
    visits["remarks"] = visits["remarks"].map(
        lambda r: None if is_blank(r) else r.strip().lower())
    visits["in_window"] = visits["visit_date"].map(
        lambda d: int(WINDOW_START <= d <= TODAY_DATE))
    log_dq(dq, "visits_outside_window", "visit-log",
           "%d of %d visits fall outside 2026-05-01..2026-07-31 and are "
           "excluded from coverage and flags."
           % ((visits["in_window"] == 0).sum(), len(visits)))

    territory_of = dict(zip(outlets["Outlet Code"], outlets["bdm_id"]))
    visits["territory_bdm"] = visits["outlet_id"].map(territory_of)
    visits["flag_cross_territory"] = (
        visits["territory_bdm"] != visits["bdm_id"]
    ).astype(int)
    visits["dup_same_day"] = visits.duplicated(
        ["bdm_id", "outlet_id", "visit_date"], keep="first")
    cluster_visit = visits["outlet_id"].map(
        lambda c: int(c in cluster_of))

    coords = {
        r["Outlet Code"]: (r["lat"], r["lng"])
        for _, r in outlets[outlets["has_coords"] == 1].iterrows()
    }
    scored = score_legacy(visits, coords)
    legacy_rows = []
    for idx, row in visits.iterrows():
        duration = row["duration_min"]
        level, total, reasons = scored[idx]
        legacy_rows.append((
            row["visit_id"], "legacy", row["bdm_id"], row["outlet_id"],
            row["visit_date"].isoformat(), row["check_in"],
            None if pd.isna(duration) else float(duration),
            row["purpose"], row["remarks"], int(row["in_window"]),
            level, total, reasons,
            int(row["flag_cross_territory"]), int(cluster_visit[idx]),
        ))

    last_visit = {}
    for row in legacy_rows:
        if row[9]:
            current = last_visit.get(row[3])
            if current is None or row[4] > current:
                last_visit[row[3]] = row[4]

    # ---- priority --------------------------------------------------
    active_avgs = [r["avg6"] for r in records.values()
                   if r["segment"] == "Active"]
    nb_base = (
        float(pd.Series(active_avgs).median()) * NEVER_BILLED_BASE_FRACTION
        if active_avgs else 0.0
    )
    raw_base = {}
    for code, rec in records.items():
        if rec["segment"] == "Never Billed":
            base = nb_base * URGENCY["Never Billed"]
        else:
            severity = (1 + rec["drop"]) if rec["segment"] == "Declining" \
                else 1.0
            base = rec["stake"] * URGENCY[rec["segment"]] * severity
        raw_base[code] = base

    def days_since(code):
        stamp = last_visit.get(code)
        if not stamp:
            return None
        return (TODAY_DATE - date.fromisoformat(stamp)).days

    raw_scores = [
        raw_base[c] * recency_factor(days_since(c))
        for c in records if records[c]["segment"] != "Never Billed"
    ]
    scale = float(pd.Series(raw_scores).quantile(0.95)) or 1.0

    # ---- write database -------------------------------------------
    if DB_PATH.exists():
        DB_PATH.unlink()
    conn = sqlite3.connect(DB_PATH)
    conn.executescript(SCHEMA)

    conn.executemany(
        "INSERT INTO bdms VALUES (?,?,?,?,?)",
        [(r["BDM Code"].strip(), r["Name"].strip(), r["Territory"].strip(),
          norm_phone(r["Phone"]), str(parse_date(r["Joined"])))
         for _, r in bdm_frame.iterrows()])

    user_rows = []
    for _, r in bdm_frame.iterrows():
        bdm_id = r["BDM Code"].strip()
        salt, digest = hash_password(demo_password(bdm_id))
        user_rows.append(
            (bdm_id.lower(), "bdm", bdm_id, r["Name"].strip(), salt, digest)
        )
    salt, digest = hash_password(MANAGER_PASSWORD)
    user_rows.append(
        (MANAGER_USERNAME, "manager", None, "Management", salt, digest)
    )
    conn.executemany("INSERT INTO users VALUES (?,?,?,?,?,?)", user_rows)

    outlet_rows = []
    for _, row in outlets.iterrows():
        code = row["Outlet Code"]
        rec = records[code]
        score = raw_base[code] * recency_factor(days_since(code)) / scale
        score = min(100.0, score * 100)
        if rec["segment"] == "Never Billed":
            score = min(score, NEVER_BILLED_CAP)
        reference = max(rec["prior4"], rec["peak"])
        if rec["segment"] == "Active":
            high_value = rec["avg6"] >= threshold
        else:
            high_value = (rec["segment"] in ("Declining", "Quiet")
                          and rec["stake"] >= threshold)
        outlet_rows.append((
            code, row["name"], row["Type"], row["town_key"].title(),
            None if is_blank(row["Owner Name"]) else row["Owner Name"].strip(),
            row["phone_clean"], str(parse_date(row["Onboarded"])),
            parse_credit(row["Credit Days"]),
            None if pd.isna(row["lat"]) else float(row["lat"]),
            None if pd.isna(row["lng"]) else float(row["lng"]),
            int(row["has_coords"]), row["bdm_id"], rec["segment"],
            cluster_of.get(code), rec["series"][5], rec["avg6"],
            rec["prior4"], rec["drop"], rec["peak"], rec["stake"],
            int(high_value and reference > 0), raw_base[code], scale,
            round(score, 1), last_visit.get(code),
        ))
    conn.executemany(
        "INSERT INTO outlets VALUES (%s)" % ",".join("?" * 25), outlet_rows)

    conn.executemany(
        "INSERT INTO billing_monthly VALUES (?,?,?,?)",
        [(r["Outlet Code"], r["Month"], int(r["Units"]), float(r["Value"]))
         for _, r in billing.iterrows()])
    conn.executemany(
        "INSERT INTO visits (visit_id, source, bdm_id, outlet_id, "
        "visit_date, check_in, duration_min, purpose, remarks, in_window, "
        "trust_score, trust_points, trust_reasons, flag_cross_territory, "
        "cluster_visit) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        legacy_rows)
    conn.executemany(
        "INSERT INTO data_quality (kind, ref, detail) VALUES (?,?,?)", dq)
    conn.commit()

    summary = {
        t: conn.execute("SELECT COUNT(*) FROM %s" % t).fetchone()[0]
        for t in ("bdms", "outlets", "billing_monthly", "visits",
                  "confirmations", "data_quality")
    }
    segments = dict(conn.execute(
        "SELECT segment, COUNT(*) FROM outlets GROUP BY segment").fetchall())
    conn.close()
    print("Seeded %s" % DB_PATH)
    print("Rows:", summary)
    print("Segments:", segments)
    print("Merged duplicates:", len(alias), "| clusters:", next_id)


if __name__ == "__main__":
    main()
