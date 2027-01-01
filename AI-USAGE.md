# AI Usage

## Summary

I designed and directed this project. The problem framing, the product
decisions and the screens I wanted were mine, including the owner
confirmation as an independent witness, the pinned demo date, merging
duplicate outlets, and treating cross-territory visits as a soft flag.
I used Claude (Anthropic) as a coding assistant to turn those decisions
into working code, and to offer options for scoring rules that I reviewed
and chose from.

## Where AI helped

- Writing the FastAPI backend, the data-cleaning seed script and the
  React screens from my specification.
- Profiling the four spreadsheets and reporting data quirks.
- Running checks on its own output: endpoint tests, browser runs and
  style checks.
- Drafting the README and deployment files.

## Where I decided

- What to build, for whom, and what each user sees.
- Trust rules, segments and what counts as a flag.
- How data problems are handled (duplicates, cross-territory visits).
- Login separation for BDMs and management, and the single-URL hosting.

## Issues found during testing (general)

- Data checks: an early distance check overlooked identical-coordinate
  records, which led to finding and merging 23 duplicate outlets.
- Edge cases: blank values in the visit log caused a crash until handled.
- Scoring: the first legacy-visit rules flagged too few visits, so more
  checks were added.
- UI: a session-expired notice disappeared on reload, and some text
  needed grammar fixes.

All were fixed and re-tested.

## Limitations

- Real GPS is used on phones; demo mode simulates it for recordings.
- Trust thresholds and the priority formula are starting values, not
  validated against real outcomes.
- Only 1 shared-wall cluster appears at the 50 m radius in this data, and
  105 outlets have no coordinates.
- SMS and WhatsApp sending is built for Twilio but not tested on a live
  account. Photo checks are heuristics, not image recognition.
- SQLite resets on redeploy without a persistent disk.
- The Docker image, devcontainer and a live deployment are untested.

## Future development

- Read the shop board from the photo and match it to the outlet name.
- Delivery receipts and automatic retries for owner messages.
- Move from SQLite to Postgres, with a managed disk and backups.
- Offline mode for BDMs in low-signal areas.
- Tune trust and priority rules against real order outcomes.
- Manager actions: assign a quiet outlet to a BDM, add notes, set targets.
- Weekly summary reports and alerts for repeated Low-trust patterns.
- Admin screen for managing users and resetting passwords.
