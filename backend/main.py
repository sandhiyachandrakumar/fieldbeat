# FastAPI server: REST endpoints, trust scoring, mock owner confirmations.
import json
import math
import os
import sqlite3
import uuid
from datetime import date, datetime, timedelta
from pathlib import Path

from fastapi import (BackgroundTasks, Depends, FastAPI, File, Form,
                     HTTPException, Request, UploadFile)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

import auth
import notify
import photos

TODAY = "2026-07-31"
TODAY_DATE = date(2026, 7, 31)
DB_PATH = Path(
    os.environ.get("FIELDBEAT_DB")
    or Path(__file__).resolve().parent / "fieldbeat.db"
)
UPLOAD_DIR = Path(
    os.environ.get("FIELDBEAT_UPLOADS") or DB_PATH.parent / "uploads"
)
CONFIRM_HOURS = 48
DIST_DIR = Path(__file__).resolve().parent.parent / "frontend" / "dist"

TRUST_HIGH = 75
TRUST_MEDIUM = 50
MONTHS = ["2026-02", "2026-03", "2026-04", "2026-05", "2026-06", "2026-07"]

app = FastAPI(title="FieldBeat API")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------------------------------------------------------------- models --
class VisitIn(BaseModel):
    bdm_id: str
    outlet_id: str
    lat: float
    lng: float
    accuracy_m: float = Field(30, ge=0)
    dwell_sec: float = Field(..., ge=0)
    checklist_answers: dict = Field(default_factory=dict)
    notes: str = ""
    photo_id: str | None = None
    location_source: str = Field("gps", pattern="^(gps|simulated)$")


class LoginIn(BaseModel):
    portal: str
    username: str
    password: str


class ConfirmIn(BaseModel):
    confirmed: bool


# --------------------------------------------------------------- helpers --
NEW_COLUMNS = {
    "visits": [("followup_status", "TEXT"), ("photo_id", "TEXT"),
               ("location_source", "TEXT")],
    "confirmations": [("channel", "TEXT"), ("delivery_status", "TEXT"),
                      ("delivery_error", "TEXT"), ("provider_id", "TEXT"),
                      ("sent_to", "TEXT"), ("expires_at", "TEXT")],
}
PHOTOS_DDL = """
CREATE TABLE IF NOT EXISTS photos (
    photo_id TEXT PRIMARY KEY, bdm_id TEXT, outlet_id TEXT, visit_id TEXT,
    filename TEXT, sha256 TEXT, dhash TEXT, width INTEGER, height INTEGER,
    sharpness REAL, exif_time TEXT, exif_lat REAL, exif_lng REAL,
    client_age_min REAL, created_at TEXT)
"""
_schema_checked = set()


def ensure_schema(conn):
    """Upgrade a database seeded by an older version, once per process."""
    if str(DB_PATH) in _schema_checked:
        return
    for table, columns in NEW_COLUMNS.items():
        have = {r[1] for r in conn.execute("PRAGMA table_info(%s)" % table)}
        for name, kind in columns:
            if name not in have:
                conn.execute("ALTER TABLE %s ADD COLUMN %s %s"
                             % (table, name, kind))
    conn.execute(PHOTOS_DDL)
    conn.commit()
    _schema_checked.add(str(DB_PATH))


def connect():
    if not DB_PATH.exists():
        raise HTTPException(
            status_code=503,
            detail="Database missing. Run: python backend/seed.py",
        )
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    ensure_schema(conn)
    return conn


def fetch_all(conn, sql, args=()):
    return [dict(row) for row in conn.execute(sql, args).fetchall()]


def fetch_one(conn, sql, args=()):
    row = conn.execute(sql, args).fetchone()
    return dict(row) if row else None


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


def recency_factor(days):
    if days is None:
        return 2.0
    return min(2.0, max(0.3, 0.3 + days / 45.0))


def days_since(stamp):
    if not stamp:
        return None
    return (TODAY_DATE - date.fromisoformat(stamp)).days


def inr(value):
    if value >= 1e7:
        return "₹%.1f Cr" % (value / 1e7)
    if value >= 1e5:
        return "₹%.1f L" % (value / 1e5)
    return "₹%.0f K" % (value / 1e3)


def reason_chips(row):
    """Short human reasons explaining why an outlet is on the beat."""
    chips = []
    segment = row["segment"]
    if segment == "Declining":
        if row["drop_pct"] > 0:
            chips.append("Down %.0f%% vs prior 4 months" % (
                row["drop_pct"] * 100))
        else:
            chips.append("No billing last month")
    elif segment == "Quiet":
        chips.append("Silent 2+ months, peaked at %s a month" % inr(
            row["peak"]))
    elif segment == "Never Billed":
        chips.append("Never billed")
    else:
        chips.append("Billing %s a month" % inr(row["avg_6m"]))
    days = days_since(row["last_visit_date"])
    if days is None:
        chips.append("No visit in the last 3 months")
    elif days >= 21:
        chips.append("Not visited in %d days" % days)
    elif days == 0:
        chips.append("Visited today")
    else:
        chips.append("Visited %d day%s ago" % (days, "" if days == 1 else "s"))
    if row["cluster_id"]:
        chips.append("Shared-wall cluster")
    if not row["has_coords"]:
        chips.append("No location on file")
    return chips


ACTIONABLE_REMARKS = {
    "collection pending": "Collect the pending payment",
    "will order next week": "Follow up on the promised order",
}
FOLLOWUP_WINDOW_DAYS = 14


def open_followups(conn, bdm_id=None, outlet_id=None):
    """Open follow-ups: actions agreed in the app plus recent log remarks."""
    where = ["v.in_window = 1",
             "COALESCE(v.followup_status, 'open') = 'open'"]
    args = []
    if bdm_id:
        where.append("v.bdm_id = ?")
        args.append(bdm_id)
    if outlet_id:
        where.append("v.outlet_id = ?")
        args.append(outlet_id)
    rows = fetch_all(conn, """
        SELECT v.visit_id, v.source, v.visit_date, v.remarks,
               v.checklist_answers, v.outlet_id, o.name AS outlet_name
        FROM visits v JOIN outlets o ON o.outlet_id = v.outlet_id
        WHERE %s
        ORDER BY v.visit_date DESC, v.visit_id DESC
    """ % " AND ".join(where), tuple(args))
    items = []
    seen = set()
    for row in rows:
        if row["source"] == "live":
            answers = json.loads(row["checklist_answers"] or "{}")
            text = str(answers.get("agreed_action") or "").strip()
            if not text:
                continue
            due = answers.get("order_date")
        else:
            text = ACTIONABLE_REMARKS.get(row["remarks"])
            age = days_since(row["visit_date"])
            if not text or age is None or age > FOLLOWUP_WINDOW_DAYS:
                continue
            if row["outlet_id"] in seen:
                continue
            seen.add(row["outlet_id"])
            due = None
        items.append({
            "visit_id": row["visit_id"],
            "outlet_id": row["outlet_id"],
            "outlet_name": row["outlet_name"],
            "visit_date": row["visit_date"],
            "text": text,
            "due": due,
            "source": row["source"],
        })
    return items


def short_reason(reasons_json):
    """One short chip for a visit: the first problem, else a positive note."""
    reasons = json.loads(reasons_json or "[]")
    for label, points in reasons:
        if points < 0:
            return label
    for label, points in reasons:
        if points > 0:
            return label
    return "No issues flagged"


# ------------------------------------------------------------- checklist --
OUTCOMES = ["Met owner", "Met staff", "Owner unavailable", "Shop closed"]
BLOCKERS = ["Stock", "Price or margin", "Credit", "Competitor", "None"]
REASONS = ["Competitor", "Stock", "Price or margin", "Credit", "Footfall",
           "Other"]
COLLECTION = ["Nothing due", "Collected", "Promised"]


def outcome_item():
    return {"id": "outcome", "label": "Outcome and who you met",
            "type": "choice", "options": OUTCOMES, "required": True}


def build_checklist(segment):
    """Return at most five items, tailored to the outlet segment."""
    if segment == "Declining":
        items = [
            outcome_item(),
            {"id": "drop_reason", "label": "Why did billing drop?",
             "type": "choice", "options": REASONS, "required": True},
            {"id": "agreed_action", "label": "Agreed action",
             "type": "text", "required": True},
            {"id": "collection", "label": "Collection", "type": "choice",
             "options": COLLECTION, "required": True},
            {"id": "order_date", "label": "Order commitment date",
             "type": "date", "required": True},
        ]
    elif segment == "Quiet":
        items = [
            outcome_item(),
            {"id": "stop_reason", "label": "Why did they stop ordering?",
             "type": "choice", "options": REASONS, "required": True},
            {"id": "decision_maker", "label": "Decision-maker met?",
             "type": "choice", "options": ["Yes", "No"], "required": True},
            {"id": "agreed_action", "label": "Restart action",
             "type": "text", "required": True},
            {"id": "order_date", "label": "Restart order date",
             "type": "date", "required": True},
        ]
    elif segment == "Never Billed":
        items = [
            outcome_item(),
            {"id": "intent", "label": "Operational and interested?",
             "type": "choice",
             "options": ["Interested", "Not interested", "Not operational"],
             "required": True},
            {"id": "onboarding_blocker", "label": "Onboarding blocker",
             "type": "choice",
             "options": ["Credit terms", "Documents", "Margin", "None"],
             "required": True},
            {"id": "agreed_action", "label": "Agreed action",
             "type": "text", "required": True},
            {"id": "first_order_qty", "label": "First order target (units)",
             "type": "number", "required": True},
        ]
    else:
        items = [
            outcome_item(),
            {"id": "performance", "label": "Last month's billing",
             "type": "choice", "options": ["Strong", "On track", "Slight dip"],
             "required": True},
            {"id": "blocker", "label": "Any blocker?", "type": "choice",
             "options": BLOCKERS, "required": False},
            {"id": "collection", "label": "Collection", "type": "choice",
             "options": COLLECTION, "required": True},
            {"id": "next_order_qty", "label": "Next order (units)",
             "type": "number", "required": True},
        ]
    assert len(items) <= 5
    return items


def talking_point(row):
    segment = row["segment"]
    if segment == "Declining":
        return ("Billing is down %.0f%%. Find the cause and agree one "
                "concrete action." % (row["drop_pct"] * 100))
    if segment == "Quiet":
        return ("Previously billed up to %s a month. Meet the "
                "decision-maker and agree a restart date." % inr(row["peak"]))
    if segment == "Never Billed":
        return ("No billing yet. Confirm the shop is operational and find "
                "the onboarding blocker.")
    return "Healthy account. Confirm the next order and clear collections."


# --------------------------------------------------------------- trust ---
def score_visit(outlet, bdm_id, lat, lng, accuracy_m, dwell_sec,
                photo_eval=None, location_source="gps"):
    """Score one live visit. Returns level, points, reasons and flags."""
    points = 0
    reasons = []
    distance = None

    if outlet["has_coords"]:
        distance = haversine_m(lat, lng, outlet["lat"], outlet["lng"])
        tolerance = max(accuracy_m, 50.0)
        if distance <= tolerance:
            reasons.append(["Location matches the outlet (%.0f m away, "
                            "accuracy %.0f m)" % (distance, accuracy_m), 0])
        elif distance <= 150:
            points -= 15
            reasons.append(["Check-in %.0f m from the outlet" % distance,
                            -15])
        elif distance <= 300:
            points -= 35
            reasons.append(["Check-in %.0f m from the outlet" % distance,
                            -35])
        else:
            points -= 60
            reasons.append(["Check-in %.0f m from the outlet, not at the "
                            "counter" % distance, -60])
    else:
        points -= 10
        reasons.append(["Outlet has no coordinates on file, location "
                        "cannot be checked", -10])

    if accuracy_m > 100:
        points -= 10
        reasons.append(["Poor GPS accuracy (%.0f m)" % accuracy_m, -10])

    cluster_visit = 1 if outlet["cluster_id"] else 0
    if cluster_visit:
        reasons.append(["Shared-wall cluster: GPS alone cannot show which "
                        "shop was visited, capped at Medium", 0])

    cross = 1 if outlet["bdm_id"] != bdm_id else 0
    if cross:
        points -= 10
        reasons.append(["Outlet is outside this BDM's territory", -10])

    if dwell_sec < 180:
        points -= 30
        reasons.append(["Only %.0f min at the counter" % (dwell_sec / 60),
                        -30])
    elif dwell_sec <= 300:
        points -= 10
        reasons.append(["Short visit (%.0f min)" % (dwell_sec / 60), -10])

    if location_source == "simulated":
        reasons.append(["Location was simulated (demo mode)", 0])

    if photo_eval:
        photo_points, photo_reasons, _flags = photo_eval
        points += photo_points
        reasons.extend(photo_reasons)

    total = max(0, min(100, 100 + points))
    if total >= TRUST_HIGH:
        level = "High"
    elif total >= TRUST_MEDIUM:
        level = "Medium"
    else:
        level = "Low"
    if cluster_visit and level == "High":
        level = "Medium"
    return {
        "level": level, "points": total, "reasons": reasons,
        "distance_m": distance, "cross": cross, "cluster": cluster_visit,
    }


def refresh_priority(conn, outlet_id):
    """Recompute priority after a visit changes the recency factor."""
    row = fetch_one(conn, "SELECT * FROM outlets WHERE outlet_id = ?",
                    (outlet_id,))
    score = row["raw_base"] * recency_factor(
        days_since(row["last_visit_date"])) / row["priority_scale"]
    score = min(100.0, score * 100)
    if row["segment"] == "Never Billed":
        score = min(score, 25.0)
    conn.execute("UPDATE outlets SET priority_score = ? WHERE outlet_id = ?",
                 (round(score, 1), outlet_id))


# ------------------------------------------------------------------ auth --
@app.post("/api/auth/login")
def login(body: LoginIn, request: Request):
    """Separate portals: portal is 'bdm' or 'manager'."""
    if body.portal not in ("bdm", "manager"):
        raise HTTPException(status_code=400, detail="Unknown portal")
    username = body.username.strip().lower()
    client = request.client.host if request.client else "unknown"
    key = body.portal + "|" + username + "|" + client
    auth.check_lock(key)
    conn = connect()
    try:
        user = fetch_one(conn, "SELECT * FROM users WHERE username = ?",
                         (username,))
    finally:
        conn.close()
    valid = bool(
        user
        and user["role"] == body.portal
        and auth.verify_password(body.password, user["salt"],
                                 user["pw_hash"])
    )
    if not valid:
        auth.record_failure(key)
        raise HTTPException(status_code=401,
                            detail="Incorrect ID or password.")
    auth.clear_failures(key)
    subject = user["bdm_id"] if user["role"] == "bdm" else user["username"]
    token = auth.make_token(user["role"], subject, user["display_name"])
    return {
        "token": token,
        "role": user["role"],
        "bdm_id": user["bdm_id"],
        "name": user["display_name"],
    }


@app.get("/api/auth/me")
def whoami(user: dict = Depends(auth.current_user)):
    return {"role": user["role"], "sub": user["sub"], "name": user["name"]}


@app.get("/api/auth/demo-credentials")
def demo_credentials():
    """Demo only: lists sign-in details so reviewers can try each portal.

    Set FIELDBEAT_DEMO=0 to switch this endpoint off.
    """
    if os.environ.get("FIELDBEAT_DEMO", "1") == "0":
        raise HTTPException(status_code=404, detail="Not available")
    conn = connect()
    try:
        rows = fetch_all(conn, """
            SELECT bdm_id, name, territory FROM bdms ORDER BY bdm_id
        """)
    finally:
        conn.close()
    return {
        "manager": {"username": auth.MANAGER_USERNAME,
                    "password": auth.MANAGER_PASSWORD},
        "bdms": [
            {"username": r["bdm_id"], "name": r["name"],
             "territory": r["territory"],
             "password": auth.demo_password(r["bdm_id"])}
            for r in rows
        ],
    }


# ------------------------------------------------------------- endpoints --
@app.get("/api/bdms")
def list_bdms(user: dict = Depends(auth.require_manager)):
    conn = connect()
    try:
        return fetch_all(conn, """
            SELECT b.bdm_id, b.name, b.territory, COUNT(o.outlet_id) AS outlets
            FROM bdms b
            LEFT JOIN outlets o ON o.bdm_id = b.bdm_id
            GROUP BY b.bdm_id
            ORDER BY b.bdm_id
        """)
    finally:
        conn.close()


@app.get("/api/bdms/{bdm_id}/beat")
def bdm_beat(bdm_id: str, user: dict = Depends(auth.current_user)):
    auth.ensure_bdm_access(user, bdm_id)
    conn = connect()
    try:
        bdm = fetch_one(conn, "SELECT * FROM bdms WHERE bdm_id = ?",
                        (bdm_id,))
        if not bdm:
            raise HTTPException(status_code=404, detail="Unknown BDM")
        rows = fetch_all(conn, """
            SELECT * FROM outlets WHERE bdm_id = ?
            ORDER BY priority_score DESC, outlet_id
        """, (bdm_id,))
        beat = []
        for row in rows:
            beat.append({
                "outlet_id": row["outlet_id"],
                "name": row["name"],
                "type": row["type"],
                "town": row["town"],
                "segment": row["segment"],
                "cluster_id": row["cluster_id"],
                "last_month_billing": row["last_month_billing"],
                "priority_score": row["priority_score"],
                "days_since_visit": days_since(row["last_visit_date"]),
                "visited_today": row["last_visit_date"] == TODAY,
                "has_coords": bool(row["has_coords"]),
                "reasons": reason_chips(row),
            })
        pending = fetch_one(conn, """
            SELECT COUNT(*) AS n FROM confirmations
            WHERE bdm_id = ? AND status = 'Pending'
        """, (bdm_id,))["n"]
        return {"bdm": bdm, "today": TODAY, "outlets": beat,
                "pending_confirmations": pending}
    finally:
        conn.close()


@app.get("/api/bdms/{bdm_id}/home")
def bdm_home(bdm_id: str, user: dict = Depends(auth.current_user)):
    """Summary for the BDM homepage: week stats, follow-ups, recent visits."""
    auth.ensure_bdm_access(user, bdm_id)
    conn = connect()
    try:
        bdm = fetch_one(conn, "SELECT * FROM bdms WHERE bdm_id = ?",
                        (bdm_id,))
        if not bdm:
            raise HTTPException(status_code=404, detail="Unknown BDM")
        priority = fetch_all(conn, """
            SELECT outlet_id, name FROM outlets
            WHERE bdm_id = ? AND segment <> 'Never Billed'
            ORDER BY raw_base DESC, outlet_id LIMIT 8
        """, (bdm_id,))
        cutoff = (TODAY_DATE - timedelta(days=6)).isoformat()
        seen = {
            r["outlet_id"] for r in fetch_all(conn, """
                SELECT DISTINCT outlet_id FROM visits
                WHERE in_window = 1 AND visit_date >= ?
            """, (cutoff,))
        }
        covered = [o for o in priority if o["outlet_id"] in seen]
        visits_today = fetch_one(conn, """
            SELECT COUNT(*) AS n FROM visits
            WHERE bdm_id = ? AND visit_date = ? AND in_window = 1
        """, (bdm_id, TODAY))["n"]
        visits_today_app = fetch_one(conn, """
            SELECT COUNT(*) AS n FROM visits
            WHERE bdm_id = ? AND visit_date = ? AND source = 'live'
        """, (bdm_id, TODAY))["n"]
        awaiting = fetch_one(conn, """
            SELECT COUNT(*) AS n FROM confirmations
            WHERE bdm_id = ? AND status = 'Pending'
        """, (bdm_id,))["n"]
        followups = open_followups(conn, bdm_id=bdm_id)
        recent = fetch_all(conn, """
            SELECT v.visit_id, v.source, v.visit_date, v.check_in,
                   v.remarks, v.trust_score, v.trust_reasons,
                   o.outlet_id, o.name AS outlet_name
            FROM visits v JOIN outlets o ON o.outlet_id = v.outlet_id
            WHERE v.bdm_id = ? AND v.in_window = 1
            ORDER BY v.visit_date DESC, COALESCE(v.check_in, '') DESC,
                     v.visit_id DESC
            LIMIT 5
        """, (bdm_id,))
        for item in recent:
            item["reason"] = short_reason(item.pop("trust_reasons"))
        return {
            "bdm": bdm,
            "today": TODAY,
            "stats": {
                "priority_total": len(priority),
                "priority_covered": len(covered),
                "open_followups": len(followups),
                "awaiting_confirmation": awaiting,
                "visits_today": visits_today,
                "visits_today_app": visits_today_app,
            },
            "followups": followups[:10],
            "recent_visits": recent,
        }
    finally:
        conn.close()


@app.post("/api/followups/{visit_id}/done")
def complete_followup(visit_id: str,
                      user: dict = Depends(auth.require_bdm)):
    conn = connect()
    try:
        visit = fetch_one(conn, "SELECT * FROM visits WHERE visit_id = ?",
                          (visit_id,))
        if not visit:
            raise HTTPException(status_code=404, detail="Unknown visit")
        if visit["bdm_id"] != user["sub"]:
            raise HTTPException(
                status_code=403,
                detail="This follow-up belongs to another BDM.")
        conn.execute("UPDATE visits SET followup_status = 'done' "
                     "WHERE visit_id = ?", (visit_id,))
        conn.commit()
        return {"visit_id": visit_id, "status": "done"}
    finally:
        conn.close()


@app.get("/api/outlets/{outlet_id}")
def outlet_detail(outlet_id: str,
                  user: dict = Depends(auth.current_user)):
    conn = connect()
    try:
        outlet = fetch_one(conn, "SELECT * FROM outlets WHERE outlet_id = ?",
                           (outlet_id,))
        if not outlet:
            raise HTTPException(status_code=404, detail="Unknown outlet")
        if user["role"] == "bdm" and outlet["bdm_id"] != user["sub"]:
            raise HTTPException(
                status_code=403,
                detail="This outlet is outside your territory.")
        billed = {
            r["month"]: r["value"] for r in fetch_all(
                conn, "SELECT month, value FROM billing_monthly "
                      "WHERE outlet_id = ?", (outlet_id,))
        }
        outlet["billing"] = [
            {"month": m, "value": billed.get(m, 0.0)} for m in MONTHS
        ]
        recent = fetch_all(conn, """
            SELECT visit_id, source, visit_date, purpose, remarks,
                   duration_min, trust_score
            FROM visits
            WHERE outlet_id = ? AND in_window = 1
            ORDER BY visit_date DESC, visit_id DESC LIMIT 5
        """, (outlet_id,))
        outlet["recent_visits"] = recent
        outlet["checklist"] = build_checklist(outlet["segment"])
        outlet["talking_point"] = talking_point(outlet)
        outlet["open_actions"] = open_followups(conn, outlet_id=outlet_id)
        outlet["reasons"] = reason_chips(outlet)
        outlet["days_since_visit"] = days_since(outlet["last_visit_date"])
        outlet["cluster_peers"] = [] if not outlet["cluster_id"] else \
            fetch_all(conn, """
                SELECT outlet_id, name FROM outlets
                WHERE cluster_id = ? AND outlet_id <> ?
            """, (outlet["cluster_id"], outlet_id))
        for key in ("raw_base", "priority_scale"):
            outlet.pop(key, None)
        return outlet
    finally:
        conn.close()


def evaluate_photo(conn, visit, outlet):
    """Validate an uploaded photo for this visit and score it."""
    row = fetch_one(conn, "SELECT * FROM photos WHERE photo_id = ?",
                    (visit.photo_id,))
    if (not row or row["bdm_id"] != visit.bdm_id
            or row["outlet_id"] != visit.outlet_id):
        raise HTTPException(status_code=400,
                            detail="Photo does not match this visit.")
    if row["visit_id"]:
        raise HTTPException(status_code=400,
                            detail="This photo was already used.")
    taken = row["exif_time"]
    age = None
    if taken and row["client_age_min"] is not None:
        age = row["client_age_min"]
    info = {
        "width": row["width"], "height": row["height"],
        "sharpness": row["sharpness"], "exif_time": taken,
        "exif_lat": row["exif_lat"], "exif_lng": row["exif_lng"],
        "age_min": age,
    }
    twin = find_duplicate_photo(conn, row)
    return photos.evaluate(info, outlet, visit.lat, visit.lng, twin)


def find_duplicate_photo(conn, row):
    """Return the visit id of an earlier photo that looks identical."""
    others = fetch_all(conn, """
        SELECT visit_id, sha256, dhash FROM photos
        WHERE visit_id IS NOT NULL AND photo_id <> ?
    """, (row["photo_id"],))
    for other in others:
        if other["sha256"] == row["sha256"]:
            return other["visit_id"]
        if photos.hamming(other["dhash"], row["dhash"]) <= \
                photos.DUPLICATE_BITS:
            return other["visit_id"]
    return None


def public_base(request):
    base = os.environ.get("PUBLIC_BASE_URL")
    if base:
        return base.rstrip("/")
    return str(request.base_url).rstrip("/")


def deliver(token, phone, text):
    """Background task: send the owner message and record the outcome."""
    outcome = notify.send_confirmation(phone, text)
    conn = connect()
    try:
        conn.execute("""
            UPDATE confirmations SET channel = ?, delivery_status = ?,
                delivery_error = ?, provider_id = ?, sent_to = ?
            WHERE token = ?
        """, (outcome["channel"], outcome["status"], outcome["error"],
              outcome["provider_id"], notify.mask_phone(outcome["to"]),
              token))
        conn.commit()
    finally:
        conn.close()


def create_confirmation(conn, request, background, visit_id, visit, outlet,
                        bdm, now, reason):
    token = str(uuid.uuid4())
    link = "%s/confirm/%s" % (public_base(request), token)
    message = (
        "Did %s visit %s today at %s? Please confirm or deny."
        % (bdm["name"], outlet["name"], now)
    )
    if not outlet["phone"]:
        message += " (No valid phone on file: follow up by call.)"
    created = datetime.now()
    conn.execute("""
        INSERT INTO confirmations (
            token, visit_id, outlet_id, bdm_id, phone, message,
            status, created_at, channel, delivery_status, expires_at
        ) VALUES (?,?,?,?,?,?,?,?,?,?,?)
    """, (token, visit_id, visit.outlet_id, visit.bdm_id,
          outlet["phone"], message, "Pending",
          created.isoformat(timespec="seconds"), notify.provider_name(),
          "queued", (created + timedelta(hours=CONFIRM_HOURS)).isoformat(
              timespec="seconds")))
    background.add_task(deliver, token, outlet["phone"],
                        message + " Reply here: " + link)
    return {"token": token, "reason": reason,
            "channel": notify.provider_name(), "link": link}


@app.post("/api/visits")
def log_visit(visit: VisitIn, request: Request,
              background: BackgroundTasks,
              user: dict = Depends(auth.require_bdm)):
    if visit.bdm_id != user["sub"]:
        raise HTTPException(
            status_code=403,
            detail="Visits can only be logged under your own ID.")
    conn = connect()
    try:
        outlet = fetch_one(conn, "SELECT * FROM outlets WHERE outlet_id = ?",
                           (visit.outlet_id,))
        bdm = fetch_one(conn, "SELECT * FROM bdms WHERE bdm_id = ?",
                        (visit.bdm_id,))
        if not outlet or not bdm:
            raise HTTPException(status_code=404,
                                detail="Unknown outlet or BDM")
        photo_eval = None
        if visit.photo_id:
            photo_eval = evaluate_photo(conn, visit, outlet)
        result = score_visit(outlet, visit.bdm_id, visit.lat, visit.lng,
                             visit.accuracy_m, visit.dwell_sec,
                             photo_eval, visit.location_source)
        count = fetch_one(conn, "SELECT COUNT(*) AS n FROM visits "
                                "WHERE source = 'live'")["n"]
        visit_id = "L%05d" % (count + 1)
        now = datetime.now().strftime("%H:%M")
        conn.execute("""
            INSERT INTO visits (
                visit_id, source, bdm_id, outlet_id, visit_date, check_in,
                duration_min, purpose, in_window, lat, lng, accuracy_m,
                dwell_sec, distance_m, checklist_answers, notes,
                trust_score, trust_points, trust_reasons,
                flag_cross_territory, cluster_visit, created_at,
                followup_status, photo_id, location_source
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        """, (
            visit_id, "live", visit.bdm_id, visit.outlet_id, TODAY, now,
            round(visit.dwell_sec / 60, 1), outlet["segment"], 1,
            visit.lat, visit.lng, visit.accuracy_m, visit.dwell_sec,
            result["distance_m"], json.dumps(visit.checklist_answers),
            visit.notes, result["level"], result["points"],
            json.dumps(result["reasons"]), result["cross"],
            result["cluster"], datetime.now().isoformat(timespec="seconds"),
            "open" if str(visit.checklist_answers.get(
                "agreed_action") or "").strip() else None,
            visit.photo_id, visit.location_source,
        ))
        if visit.photo_id:
            conn.execute("UPDATE photos SET visit_id = ? WHERE photo_id = ?",
                         (visit_id, visit.photo_id))
        conn.execute("UPDATE outlets SET last_visit_date = ? "
                     "WHERE outlet_id = ?", (TODAY, visit.outlet_id))
        refresh_priority(conn, visit.outlet_id)

        confirmation = None
        if result["cluster"] or result["level"] in ("Low", "Medium"):
            confirmation = create_confirmation(
                conn, request, background, visit_id, visit, outlet, bdm,
                now, "Cluster visit" if result["cluster"]
                else "%s trust" % result["level"])
        conn.commit()
        return {
            "visit_id": visit_id,
            "trust_score": result["level"],
            "trust_points": result["points"],
            "reasons": result["reasons"],
            "flag_cross_territory": result["cross"],
            "cluster_visit": result["cluster"],
            "confirmation": confirmation,
        }
    finally:
        conn.close()


# Owner side: the mock inbox stands in for the owner's own phone, so the
# confirmation endpoints are public and protected only by the random token.
def demo_enabled():
    return os.environ.get("FIELDBEAT_DEMO", "1") != "0"


@app.get("/api/confirmations")
def list_confirmations():
    """Mock owner inbox. Off when FIELDBEAT_DEMO=0 so tokens stay private."""
    if not demo_enabled():
        raise HTTPException(status_code=404, detail="Not available")
    conn = connect()
    try:
        rows = fetch_all(conn, """
            SELECT c.token, c.visit_id, c.message, c.phone, c.status,
                   c.created_at, c.responded_at, c.channel,
                   c.delivery_status, c.delivery_error, c.sent_to,
                   c.expires_at, o.name AS outlet_name,
                   o.owner AS owner_name, b.name AS bdm_name,
                   v.trust_score, v.cluster_visit
            FROM confirmations c
            JOIN outlets o ON o.outlet_id = c.outlet_id
            JOIN bdms b ON b.bdm_id = c.bdm_id
            JOIN visits v ON v.visit_id = c.visit_id
            ORDER BY c.created_at DESC
        """)
        return rows
    finally:
        conn.close()


def is_expired(row):
    return bool(row["expires_at"]
                and datetime.fromisoformat(row["expires_at"])
                < datetime.now())


@app.get("/api/confirmations/{token}")
def confirmation_details(token: str):
    """What the owner sees on the link: minimal, no phone or trust data."""
    conn = connect()
    try:
        row = fetch_one(conn, """
            SELECT c.status, c.created_at, c.expires_at, o.name AS outlet,
                   b.name AS bdm, v.visit_date, v.check_in
            FROM confirmations c
            JOIN outlets o ON o.outlet_id = c.outlet_id
            JOIN bdms b ON b.bdm_id = c.bdm_id
            JOIN visits v ON v.visit_id = c.visit_id
            WHERE c.token = ?
        """, (token,))
        if not row:
            raise HTTPException(status_code=404, detail="Invalid link")
        row["expired"] = is_expired(row) and row["status"] == "Pending"
        return row
    finally:
        conn.close()


@app.post("/api/confirmations/{token}")
def respond_confirmation(token: str, body: ConfirmIn):
    conn = connect()
    try:
        row = fetch_one(conn, "SELECT * FROM confirmations WHERE token = ?",
                        (token,))
        if not row:
            raise HTTPException(status_code=404, detail="Invalid link")
        if row["status"] != "Pending":
            return {"status": row["status"], "already_answered": True}
        if is_expired(row):
            raise HTTPException(status_code=410,
                                detail="This link has expired.")
        visit = fetch_one(conn, "SELECT * FROM visits WHERE visit_id = ?",
                          (row["visit_id"],))
        reasons = json.loads(visit["trust_reasons"] or "[]")
        if body.confirmed:
            status, trust = "Confirmed", "High"
            reasons.append(["Owner confirmed the visit", 25])
        else:
            status, trust = "Denied", "Denied"
            reasons.append(["Owner said no visit happened", -100])
        conn.execute("""
            UPDATE confirmations SET status = ?, responded_at = ?
            WHERE token = ?
        """, (status, datetime.now().isoformat(timespec="seconds"), token))
        conn.execute("""
            UPDATE visits SET trust_score = ?, trust_reasons = ?
            WHERE visit_id = ?
        """, (trust, json.dumps(reasons), row["visit_id"]))
        conn.commit()
        return {"status": status, "trust_score": trust,
                "already_answered": False}
    finally:
        conn.close()


@app.post("/api/visits/{visit_id}/resend-confirmation")
def resend_confirmation(visit_id: str, request: Request,
                        background: BackgroundTasks,
                        user: dict = Depends(auth.require_bdm)):
    """Send the owner message again (own visits, still pending)."""
    conn = connect()
    try:
        row = fetch_one(conn, """
            SELECT c.*, o.phone AS outlet_phone FROM confirmations c
            JOIN outlets o ON o.outlet_id = c.outlet_id
            WHERE c.visit_id = ?
        """, (visit_id,))
        if not row or row["bdm_id"] != user["sub"]:
            raise HTTPException(status_code=404, detail="Not found")
        if row["status"] != "Pending" or is_expired(row):
            raise HTTPException(status_code=409,
                                detail="This confirmation is closed.")
        link = "%s/confirm/%s" % (public_base(request), row["token"])
        conn.execute("UPDATE confirmations SET delivery_status = 'queued', "
                     "delivery_error = NULL WHERE token = ?", (row["token"],))
        conn.commit()
        background.add_task(deliver, row["token"], row["outlet_phone"],
                            row["message"] + " Reply here: " + link)
        return {"status": "queued"}
    finally:
        conn.close()


@app.post("/api/photos")
async def upload_photo(
        outlet_id: str = Form(...),
        client_local_time: str = Form(""),
        file: UploadFile = File(...),
        user: dict = Depends(auth.require_bdm)):
    """Analyse and store a storefront photo; attach it when logging."""
    data = await file.read(photos.MAX_BYTES + 1)
    client_now = None
    if client_local_time:
        try:
            client_now = datetime.fromisoformat(client_local_time[:19])
        except ValueError:
            client_now = None
    try:
        info = photos.analyse(data, client_now)
    except photos.PhotoError as err:
        raise HTTPException(status_code=400, detail=str(err))
    conn = connect()
    try:
        outlet = fetch_one(conn, "SELECT * FROM outlets WHERE outlet_id = ?",
                           (outlet_id,))
        if not outlet:
            raise HTTPException(status_code=404, detail="Unknown outlet")
        photo_id = "P" + uuid.uuid4().hex[:12]
        UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
        filename = photo_id + ".jpg"
        (UPLOAD_DIR / filename).write_bytes(info["jpeg"])
        conn.execute("""
            INSERT INTO photos (
                photo_id, bdm_id, outlet_id, filename, sha256, dhash,
                width, height, sharpness, exif_time, exif_lat, exif_lng,
                client_age_min, created_at
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        """, (photo_id, user["sub"], outlet_id, filename, info["sha256"],
              info["dhash"], info["width"], info["height"],
              info["sharpness"], info["exif_time"], info["exif_lat"],
              info["exif_lng"], info["age_min"],
              datetime.now().isoformat(timespec="seconds")))
        conn.commit()
        row = fetch_one(conn, "SELECT * FROM photos WHERE photo_id = ?",
                        (photo_id,))
        twin = find_duplicate_photo(conn, row)
        points, reasons, flags = photos.evaluate(
            info, outlet, outlet["lat"] or 0.0, outlet["lng"] or 0.0, twin)
        return {"photo_id": photo_id, "points": points,
                "reasons": reasons, "flags": flags,
                "has_metadata": info["exif_time"] is not None}
    finally:
        conn.close()


@app.get("/api/photos/{photo_id}")
def get_photo(photo_id: str, user: dict = Depends(auth.current_user)):
    conn = connect()
    try:
        row = fetch_one(conn, "SELECT * FROM photos WHERE photo_id = ?",
                        (photo_id,))
    finally:
        conn.close()
    if not row:
        raise HTTPException(status_code=404, detail="Not found")
    if user["role"] != "manager" and row["bdm_id"] != user["sub"]:
        raise HTTPException(status_code=403, detail="Not your photo.")
    path = UPLOAD_DIR / row["filename"]
    if not path.is_file():
        raise HTTPException(status_code=404, detail="File missing")
    return FileResponse(path, media_type="image/jpeg", headers={
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "private, max-age=3600"})


@app.get("/api/manager/revenue-at-risk")
def revenue_at_risk(user: dict = Depends(auth.require_manager)):
    """Monthly revenue slipping away from Declining and Quiet outlets.

    Declining baseline is the prior 4 month average. Quiet baseline is the
    average of the months the outlet did bill. At risk is the baseline
    minus the average of the last 2 months (never below zero).
    """
    conn = connect()
    try:
        rows = fetch_all(conn, """
            SELECT o.outlet_id, o.name, o.town, o.segment, o.bdm_id,
                   o.last_visit_date, b.name AS bdm_name,
                   b.territory, o.prior4_avg
            FROM outlets o JOIN bdms b ON b.bdm_id = o.bdm_id
            WHERE o.segment IN ('Declining', 'Quiet')
        """)
        series = {}
        for item in fetch_all(conn, """
            SELECT outlet_id, month, value FROM billing_monthly
        """):
            series.setdefault(item["outlet_id"], {})[item["month"]] = \
                item["value"]
        outlets = []
        for row in rows:
            values = [series.get(row["outlet_id"], {}).get(m, 0.0)
                      for m in MONTHS]
            current = sum(values[4:]) / 2
            if row["segment"] == "Declining":
                baseline = row["prior4_avg"] or (sum(values) / 6)
            else:
                billed = [v for v in values if v > 0]
                baseline = sum(billed) / len(billed) if billed else 0.0
            at_risk = max(0.0, baseline - current)
            if at_risk <= 0:
                continue
            days = days_since(row["last_visit_date"])
            outlets.append({
                "outlet_id": row["outlet_id"], "name": row["name"],
                "town": row["town"], "segment": row["segment"],
                "bdm_id": row["bdm_id"], "bdm_name": row["bdm_name"],
                "territory": row["territory"],
                "baseline": round(baseline), "current": round(current),
                "at_risk": round(at_risk),
                "days_since_visit": days,
            })
        outlets.sort(key=lambda o: -o["at_risk"])
        by_segment = {}
        by_bdm = {}
        for item in outlets:
            seg = by_segment.setdefault(
                item["segment"], {"outlets": 0, "monthly": 0})
            seg["outlets"] += 1
            seg["monthly"] += item["at_risk"]
            bdm = by_bdm.setdefault(item["bdm_id"], {
                "bdm_id": item["bdm_id"], "name": item["bdm_name"],
                "territory": item["territory"], "outlets": 0,
                "monthly": 0, "unvisited_30d": 0})
            bdm["outlets"] += 1
            bdm["monthly"] += item["at_risk"]
            if (item["days_since_visit"] is None
                    or item["days_since_visit"] >= 30):
                bdm["unvisited_30d"] += 1
        monthly = sum(o["at_risk"] for o in outlets)
        last_month = fetch_one(conn, """
            SELECT COALESCE(SUM(value), 0) AS v FROM billing_monthly
            WHERE month = ?
        """, (MONTHS[-1],))["v"]
        return {
            "today": TODAY,
            "context": {"billing_last_month": round(last_month)},
            "totals": {"outlets": len(outlets), "monthly": monthly,
                       "annual": monthly * 12},
            "by_segment": by_segment,
            "by_bdm": sorted(by_bdm.values(), key=lambda b: -b["monthly"]),
            "outlets": outlets,
            "defaults": {
                "recovery_rate": {"Declining": 0.35, "Quiet": 0.15},
                "visits_needed": {"Declining": 2, "Quiet": 3},
                "capacity_per_week": 5, "weeks": 8,
            },
        }
    finally:
        conn.close()


@app.get("/api/manager/overview")
def manager_overview(user: dict = Depends(auth.require_manager)):
    conn = connect()
    try:
        total = fetch_one(conn, "SELECT COUNT(*) AS n FROM outlets")["n"]
        billing = fetch_one(conn, """
            SELECT COUNT(*) AS n FROM outlets WHERE last_month_billing > 0
        """)["n"]
        revenue = {r["segment"]: r["revenue"] for r in fetch_all(conn, """
            SELECT o.segment, SUM(b.value) AS revenue
            FROM outlets o JOIN billing_monthly b USING (outlet_id)
            GROUP BY o.segment
        """)}
        revenue_total = sum(revenue.values()) or 1.0
        visit_counts = {r["segment"]: r["n"] for r in fetch_all(conn, """
            SELECT o.segment, COUNT(*) AS n
            FROM visits v JOIN outlets o USING (outlet_id)
            WHERE v.in_window = 1 GROUP BY o.segment
        """)}
        visits_total = sum(visit_counts.values()) or 1
        outlet_counts = {r["segment"]: r["n"] for r in fetch_all(conn, """
            SELECT segment, COUNT(*) AS n FROM outlets GROUP BY segment
        """)}
        coverage = []
        for segment in ("Active", "Declining", "Quiet", "Never Billed"):
            n_outlets = outlet_counts.get(segment, 0)
            n_visits = visit_counts.get(segment, 0)
            coverage.append({
                "segment": segment,
                "outlets": n_outlets,
                "visits": n_visits,
                "visit_share": n_visits / visits_total,
                "revenue_share": revenue.get(segment, 0.0) / revenue_total,
                "visits_per_outlet": (n_visits / n_outlets) if n_outlets
                else 0,
            })

        quiet = fetch_all(conn, """
            SELECT o.outlet_id, o.name, o.town, o.segment, b.name AS bdm_name,
                   o.value_at_stake,
                   CAST(julianday(?) - julianday(o.last_visit_date) AS INT)
                       AS days_since_visit
            FROM outlets o JOIN bdms b ON b.bdm_id = o.bdm_id
            WHERE o.segment IN ('Quiet', 'Declining') AND o.high_value = 1
              AND (o.last_visit_date IS NULL
                   OR julianday(?) - julianday(o.last_visit_date) >= 30)
            ORDER BY o.value_at_stake DESC
        """, (TODAY, TODAY))

        flagged = fetch_all(conn, """
            SELECT v.visit_id, v.source, v.visit_date, v.trust_score,
                   v.trust_points, v.trust_reasons, v.photo_id,
                   v.location_source, o.name AS outlet_name,
                   b.name AS bdm_name
            FROM visits v
            JOIN outlets o ON o.outlet_id = v.outlet_id
            JOIN bdms b ON b.bdm_id = v.bdm_id
            WHERE v.in_window = 1 AND v.trust_score IN ('Low', 'Denied')
            ORDER BY (v.source = 'live') DESC,
                     (v.trust_score = 'Denied') DESC,
                     v.trust_points ASC, v.visit_date DESC
            LIMIT 30
        """)
        for item in flagged:
            item["reasons"] = [
                r for r in json.loads(item.pop("trust_reasons") or "[]")
                if r[1] < 0
            ]
        flagged_total = fetch_one(conn, """
            SELECT COUNT(*) AS n FROM visits
            WHERE in_window = 1 AND trust_score IN ('Low', 'Denied')
        """)["n"]
        cross = fetch_one(conn, """
            SELECT COUNT(*) AS n FROM visits
            WHERE in_window = 1 AND flag_cross_territory = 1
        """)["n"]
        clusters = fetch_one(conn, """
            SELECT COUNT(DISTINCT cluster_id) AS n FROM outlets
            WHERE cluster_id IS NOT NULL
        """)["n"]
        no_coords = fetch_one(conn, """
            SELECT COUNT(*) AS n FROM outlets WHERE has_coords = 0
        """)["n"]
        quality = fetch_all(conn, "SELECT kind, ref, detail "
                                  "FROM data_quality ORDER BY id")
        return {
            "today": TODAY,
            "kpis": {
                "total_outlets": total,
                "billing_last_month": billing,
                "active_billing_share": billing / total if total else 0,
                "quiet_high_value": len(quiet),
                "flagged_visits": flagged_total,
                "cross_territory_visits": cross,
                "visits_in_window": visits_total,
                "clusters": clusters,
                "outlets_without_coordinates": no_coords,
            },
            "coverage": coverage,
            "quiet_high_value": quiet[:25],
            "flagged": flagged,
            "data_quality": quality,
        }
    finally:
        conn.close()


# ------------------------------------------------- single-service hosting --
@app.on_event("startup")
def ensure_database():
    """Seed on first boot so a fresh deploy works with no manual step."""
    if not DB_PATH.exists():
        import seed
        DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        seed.main()


if (DIST_DIR / "index.html").exists():
    app.mount("/assets", StaticFiles(directory=DIST_DIR / "assets"),
              name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa(full_path: str):
        """Serve built files; any other path gets index.html (SPA routes)."""
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not found")
        candidate = (DIST_DIR / full_path).resolve()
        if (full_path and candidate.is_file()
                and DIST_DIR.resolve() in candidate.parents):
            return FileResponse(candidate)
        return FileResponse(DIST_DIR / "index.html")
