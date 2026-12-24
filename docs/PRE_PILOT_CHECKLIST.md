# Pre-pilot checklist (operator)

Do these in order on the staging service. Tick only with evidence (a screenshot or a log line).

## Before deploy
- [ ] `python3 scripts/manifest.py check` passes on the committed checkout, or `sha256sum -c SOURCE_MANIFEST.sha256 --quiet` on an unpacked ZIP.
- [ ] Hosted CI is green: both suites (SQLite and PostgreSQL) and the container build. `TEST_DATABASE_URL=<postgres> python -m pytest -q` passes.
- [ ] `scripts/production_drill.py` ends with `DRILL PASSED` (CI runs it too).
- [ ] `/api/health` on the deployed site shows `"invite_only": true`. Make codes with `python -m app.cli invite --count N --links`.
- [ ] Back up the database. The first API start makes older auto-shared About facts private, once per database.
- [ ] Secrets only in the host's secret store: `AI_API_KEY`, SMTP credentials, `ALERT_WEBHOOK_URL`. Nothing in the repository or in chat.
- [ ] `ALLOW_PHOTO_UPLOADS=0`, `MOBILE_WEB_REDIRECT=0`, `MOBILE_WEB=0`, `APP_ENV=production`.

- [ ] Confirm actual provider-side monetary limits and backup storage retention; Render defaults are not a currency cap.
- [ ] Drain/stop the old worker; keep exactly one Minds worker. Confirm connection budget (32 per process plus operational headroom).
 
## Deploy
- [ ] Deploy the API first, wait for `/api/health` to answer `ok`, then the worker.
- [ ] `/api/health` shows `"database": "ok"` and `"worker": "ok"`. Point the uptime monitor at `/api/health/worker`.
- [ ] Create the operator, enrol a real authenticator app (`python -m app.mfa setup`), sign in on a laptop: the right code opens the console, a wrong one is refused.

## Hear the twins first
- [ ] `python -m app.cli claims-check` with the real model: no invented line missed. If any is, set `CLAIM_CHECK_MODEL` to a stronger model and repeat.
- [ ] `AI_DAILY_TOKEN_LIMIT=2000000 python -m app.cli rehearse --count 40 --parallel 3 --out rehearsal --price-in … --price-out …` with the real model. Two people fill in lines.csv separately. Nothing invented, no interview, different voices. Change the model before inviting anyone if it doesn't hold up.
- [ ] `AI_DAILY_TOKEN_LIMIT` set from the measured tokens per date in report.md, times the dates you want in a day.
- [ ] `APP_ORIGIN` is set on the worker too, or the "your twin is back" emails stay off.

## Live acceptance (two adult testers, real inboxes, real phones)
- [ ] Run `docs/LIVE_TEST_SCRIPT.md` L01 to L26 and keep the evidence sheet.
- [ ] Real email, in Gmail, Outlook and iCloud: verification, password reset, approval and "Your twin is back" arrive in the inbox, not spam. Links work once. The mail app's own Unsubscribe button and the link both turn updates off.
- [ ] One full date on the real model: read every line for invented facts, names, workplaces or a broken boundary. Any miss stops the pilot.
- [ ] Withdraw, block and delete account on both phones; the other person's view updates.
- [ ] Measure spend for one date and set the daily allowance.

- [ ] On isolated staging, interrupt an active date, restart the worker, confirm lease recovery and explicit retry without late output.
- [ ] Complete hosted restore drill and keep rollback image. Record owner-fidelity evidence from real Minds.
 
## Day one
- [ ] Approve members one at a time after your own adult-eligibility check outside the app. Each gets an email when you approve them.
- [ ] Watch the alert channel, the worker health URL and the daily allowance.
- [ ] Do not invite a second group until the first group's reviews and any reports are read.
