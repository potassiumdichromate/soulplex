# Pre-pilot checklist (operator)

Do these in order on the staging service. Tick only with evidence (a screenshot or a log line).

## Before deploy
- [ ] `sha256sum -c SOURCE_MANIFEST.sha256 --quiet` passes on the checkout.
- [ ] Hosted CI is green: both suites (SQLite and PostgreSQL) and the container build. `TEST_DATABASE_URL=<postgres> python -m pytest -q` passes.
- [ ] `/api/health` on the deployed site shows `"invite_only": true`. Make codes with `python -m app.cli invite --count N --links`.
- [ ] Back up the database. The first API start makes older auto-shared About facts private, once per database.
- [ ] Secrets only in the host's secret store: `AI_API_KEY`, SMTP credentials, `ALERT_WEBHOOK_URL`. Nothing in the repository or in chat.
- [ ] `ALLOW_PHOTO_UPLOADS=0`, `MOBILE_WEB_REDIRECT=0`, `APP_ENV=production`.

- [ ] Confirm actual provider-side monetary limits and backup storage retention; Render defaults are not a currency cap.
- [ ] Drain/stop the old worker; keep exactly one Minds worker. Confirm connection budget (32 per process plus operational headroom).
 
## Deploy
- [ ] Deploy the API first, wait for `/api/health` to answer `ok`, then the worker.
- [ ] `/api/health` shows `"database": "ok"` and `"worker": "ok"`. Point the uptime monitor at `/api/health/worker`.
- [ ] Create the operator, enrol a real authenticator app (`python -m app.mfa setup`), sign in on a laptop: the right code opens the console, a wrong one is refused.

## Live acceptance (two adult testers, real inboxes, real phones)
- [ ] Run `docs/LIVE_TEST_SCRIPT.md` L01 to L26 and keep the evidence sheet.
- [ ] Real email: verification and password reset arrive, links work once.
- [ ] One full date on the real model: read every line for invented facts, names, workplaces or a broken boundary. Any miss stops the pilot.
- [ ] Withdraw, block and delete account on both phones; the other person's view updates.
- [ ] Measure spend for one date and set the daily allowance.

- [ ] On isolated staging, interrupt an active date, restart the worker, confirm lease recovery and explicit retry without late output.
- [ ] Complete hosted restore drill and keep rollback image. Record owner-fidelity evidence from real Minds.
 
## Day one
- [ ] Approve members one at a time after your own adult-eligibility check outside the app. Each gets an email when you approve them.
- [ ] Watch the alert channel, the worker health URL and the daily allowance.
- [ ] Do not invite a second group until the first group's reviews and any reports are read.
