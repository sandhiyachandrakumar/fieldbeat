# Deploy FieldBeat as one service (one URL)

FastAPI serves the built React app and the API from the same origin, so
there is no CORS or proxy setup. The database seeds itself on first boot.

## Run it locally as one service (PowerShell)

    npm --prefix frontend install
    npm --prefix frontend run build
    pip install -r backend/requirements.txt
    cd backend
    python -m uvicorn main:app --port 8000

Open http://localhost:8000 (also /manager and /owner-inbox).

## Render (free plan)

1. Push this folder to a GitHub repo.
2. Render dashboard: New > Blueprint > pick the repo. It reads render.yaml.
3. Wait for the build. Share the https://<name>.onrender.com URL.

Railway and Fly.io work the same way: point them at the Dockerfile.

## Environment variables

- FIELDBEAT_SECRET: signing key for login tokens. Render generates one.
- FIELDBEAT_DEMO: 1 shows the demo-credentials panel on the login page.
  Set 0 to hide it.
- FIELDBEAT_DB: database file path. Point it at a mounted volume to keep
  data across restarts.
- FIELDBEAT_UPLOADS: folder for storefront photos. Defaults to an
  `uploads` folder next to the database; put it on the same volume.
- PUBLIC_BASE_URL: the public https address, used in owner links.
- FIELDBEAT_NOTIFY: `mock` (default), `twilio_sms` or `twilio_whatsapp`.
- TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, TWILIO_FROM: gateway settings.
- FIELDBEAT_TEST_PHONE: while testing, every message goes to this number.
- FIELDBEAT_NOTIFY_LIVE: set 1 only when you really want to message the
  outlet owners on file. Until then no owner is ever contacted.

## Real owner messages (SMS or WhatsApp)

1. Create a Twilio account. For WhatsApp, use the sandbox number.
2. Set FIELDBEAT_NOTIFY, the three TWILIO_ values, PUBLIC_BASE_URL and
   FIELDBEAT_TEST_PHONE (your own phone) on the host.
3. Log a Low or Medium trust visit. Your phone gets a message with a link
   to `/confirm/<token>`. Tap Yes or No, no login needed.
4. Set FIELDBEAT_DEMO=0 once real owners are involved: it hides the demo
   inbox that lists every confirmation link.
5. Only when you are ready, set FIELDBEAT_NOTIFY_LIVE=1.

Links expire after 48 hours. A BDM can resend from the visit result.

## Location and photos

Check-in uses the phone's GPS, which browsers only allow on https (or
localhost), so test on the deployed URL from a phone. Photos are
re-encoded to 1280 px JPEG on upload; only the BDM who took one and
managers can view it.

## Watch-outs

- Without a persistent disk, SQLite resets on every restart or redeploy
  (visits logged in the demo disappear, the seed data returns).
- The free plan sleeps after inactivity; the first request takes about
  a minute to wake it. Open the URL before the demo.
