# FieldBeat

A field-ops app for a B2B retail distributor (Apple iPhones, Tamil Nadu:
about 800 outlets, 12 BDMs). It answers four problems:

| Problem | How FieldBeat handles it |
|---|---|
| Visit logs cannot be trusted | Every visit gets a trust level (High, Medium, Low, Denied) from GPS distance, GPS accuracy, time at the counter and territory. Reasons are always shown. |
| Shared-wall shops confuse GPS | Visits at clustered outlets are capped at Medium and the owner is asked to confirm. |
| Effort is spread blindly | Outlets are ranked by revenue at stake, with segments and a coverage-vs-revenue view for managers. |
| BDMs are tired of tools | One home screen, one ranked list, a checklist of 5 items or fewer. |

Three independent signals back each visit: the phone's GPS, a storefront
photo, and the shop owner, who answers "Yes, they visited" or "No" from a
link sent by SMS or WhatsApp. A manager view shows revenue at risk and
simulates what extra visits could win back.

## Run it (Windows PowerShell)

Needs Python 3.11+ and Node 18+. Run from the project folder.

    pip install -r backend/requirements.txt
    npm --prefix frontend install
    python backend/seed.py
    python -m py_compile backend/main.py backend/seed.py backend/auth.py

Terminal 1 (API):

    cd backend
    python -m uvicorn main:app --port 8000

Terminal 2 (UI):

    npm --prefix frontend run dev

Open http://localhost:5173.

Run the tests:

    cd backend
    python -m pytest tests -q
    cd ../frontend
    npm test

Optional browser test (needs Playwright, a freshly seeded database and
both servers running): `python e2e/run_e2e.py`.

Single-service mode (one URL, used for hosting): see `DEPLOY.md`.

## Sign in

| Portal | URL | Username | Password |
|---|---|---|---|
| BDM | `/` | BDM code, e.g. `BDM005` | lowercase code + `@2026`, e.g. `bdm005@2026` |
| Management | `/manager` | `manager` | `manager@2026` |
| Owner phone (demo) | `/owner-inbox` | none | none |

The login page has a demo-credentials picker. These are demo passwords:
set `FIELDBEAT_DEMO=0` to hide the picker and `FIELDBEAT_SECRET` to your
own value for any shared deployment.

## Real GPS, photo, owner messages

- **GPS.** The visit drawer reads the device location and keeps the most
  accurate reading over a few seconds. Demo mode (a checkbox) swaps in a
  distance picker for recordings; those visits are labelled "simulated".
  Time at the counter is measured from check-in to submit.
- **Storefront photo.** Optional. The server checks camera time (fresh),
  geotag (near the outlet), sharpness and resolution, and compares a
  perceptual hash against earlier photos to catch reuse. A clean photo adds
  10 points. Reuse costs 40, a stale or far-away photo 20 to 25, missing
  metadata, blur or low resolution 10. Managers see the photo beside any
  flagged visit.
- **Owner confirmation.** Low and Medium trust visits and shared-wall
  visits send the owner a message with a one-time link (48 hours). Set up
  Twilio SMS or WhatsApp in `DEPLOY.md`. Real owners are never messaged
  unless `FIELDBEAT_NOTIFY_LIVE=1`; until then messages go to a test phone
  or the mock inbox.
- **Revenue at risk (`/manager/risk`).** Monthly billing slipping from
  Declining and Quiet outlets, by BDM and outlet, with a simulator: set
  visits per BDM per week, weeks, recovery rates and who to visit first to
  see expected monthly recovery. Rates are assumptions, not measured.

## What each user sees

**BDM (`/`)**: personal header (greeting, code, territory, pinned date),
four stats (priority coverage, open follow-ups, awaiting owner, visits
today), Today's Beat (top 10 outlets with segment, reason chip, last
month billing, Cluster and No GPS badges) with tabs and search, Recent
Visits, and a collapsible Skip Today list. Tapping an outlet opens the
visit drawer: 6-month sparkline, open actions, check-in, checklist and
timer.

**Owner (`/confirm/<token>`)**: the page behind the SMS or WhatsApp link,
no login. Yes lifts a visit to High, No marks it Denied. `/owner-inbox`
is a demo stand-in that lists every message.

**Management (`/manager`)**: KPIs, visit coverage vs revenue share by
segment, quiet high-value queue, flagged and low-trust visits with
reasons, and the data-quality log.

## Rules in plain words

**Demo clock.** Fixed to 31 Jul 2026 so the data (visits May to July,
billing Feb to Jul) always lines up.

**Segments** (from 6 months of billing):
Never Billed (no billing at all), Quiet (nothing in June or July),
Declining (nothing in July, or the last 2 months under 70% of the prior
4), otherwise Active.

**Priority score (0 to 100).** Revenue at stake, times urgency by
segment, times a recency factor that grows with days since the last
visit. Never Billed is capped at 25.

**Trust score.** Starts at 100. Distance from the outlet costs 15, 35 or
60 points (up to 150 m, 300 m, beyond). No coordinates, poor GPS
accuracy (over 100 m) and cross-territory each cost 10. Under 3 minutes
at the counter costs 30, up to 5 minutes costs 10. High is 75 or more,
Medium 50 or more, otherwise Low. Cluster visits are capped at Medium.
An owner confirmation is created for cluster visits and Low or Medium
trust. Cross-territory is a soft reason, never an auto-reject.

**Legacy log.** The 4,652 in-window visits from the old log are scored
with extra signals (Sunday, missing or very short duration, shop closed
but 20+ minutes, repeated outlet in a day, 12+ visits a day, odd hours,
back-to-back visits, impossible travel speed). They can reach Medium at
best, since nobody witnessed them.

**Follow-ups.** An action agreed in the checklist, plus recent legacy
remarks such as "collection pending" and "will order next week".

## Data cleaning (seed time)

`backend/seed.py` reads the four CSVs in `data/` and builds
`backend/fieldbeat.db`. It merges 23 duplicate outlets (same rounded
coordinates and owner, or same name, owner and town; billing is summed),
leaving 797. Every fix is listed in the data-quality log on the
Management page. Territory comes from the outlet's town, with common
spellings normalised.

## Security notes

- Passwords are hashed with PBKDF2-SHA256. Tokens are HMAC-signed and
  expire after 8 hours.
- Roles are enforced on the server. A BDM can only read their own beat
  and territory outlets and can only log visits as themselves.
- 5 failed logins lock that account and IP for 10 minutes.
- The owner confirmation endpoints are public by design (a link sent to
  an owner), protected by a one-time token.

## Project layout

    backend/   main.py (API, scoring), seed.py (clean and build DB), auth.py
    data/      the four source CSVs
    frontend/  React 18, Vite, Tailwind 3, lucide-react
    Dockerfile, render.yaml, DEPLOY.md   single-service hosting

## Known limits

- Browser GPS can be faked with a mock-location app. The photo and owner
  checks exist to catch that, but nothing here proves presence.
- Photo checks are heuristics (metadata, hash, sharpness), not image
  recognition. The app does not read the shop board.
- Twilio sending is written and tested against a stub; it has not been run
  against a live account.
- Revenue-at-risk recovery rates are assumptions, not learned from data.
- Only 1 shared-wall cluster exists at the 50 m radius in this data;
  `CLUSTER_RADIUS_M` in `seed.py` is the knob.
- 105 outlets have no coordinates, so distance cannot be checked there.
- SQLite resets on redeploy unless a persistent disk is used.
- The Docker image and devcontainer have not been tested on a clean
  machine.
