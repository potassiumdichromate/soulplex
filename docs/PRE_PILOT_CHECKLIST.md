# Pre-pilot checklist (operator)

Do these in order on the staging service. Tick only with evidence (a screenshot or a log line).

## Before deploy
- [ ] `python3 scripts/manifest.py check` passes on the committed checkout, or `sha256sum -c SOURCE_MANIFEST.sha256 --quiet` on an unpacked ZIP.
- [ ] Hosted CI is green: both suites (SQLite and PostgreSQL) and the container build. `TEST_DATABASE_URL=<postgres> python -m pytest -q` passes.
- [ ] `scripts/two_people.py` ends with `TWO PEOPLE PASSED`: two browsers go from an invitation to a chat, a block and a deletion (CI runs it too).
- [ ] `scripts/phone_app.py` ends with `PHONE APP PASSED`: the same journey on two phones in the app at `/app` (CI runs it too).
- [ ] `scripts/page_errors.py` ends with `PAGE ERRORS PASSED`: pages broken on purpose are reported, with nothing about the member (CI runs it too).
- [ ] `scripts/production_drill.py` ends with `DRILL PASSED` (CI runs it too).
- [ ] `python scripts/recovery_drill.py` ends with `RECOVERY DRILL PASSED`, and `scripts/backup_drill.sh` with `DRILL PASSED`.
- [ ] Make codes with `python -m app.cli invite --count N --links`.
- [ ] Back up the database. The first API start makes older auto-shared About facts private, once per database.
- [ ] Secrets only in the host's secret store: `AI_API_KEY`, SMTP credentials, `ALERT_WEBHOOK_URL`. Nothing in the repository or in chat.
- [ ] `ALLOW_PHOTO_UPLOADS=0`, `MOBILE_WEB=1`, `MOBILE_WEB_REDIRECT=1` (phones use `/app`), `APP_ENV=production`.

- [ ] Confirm actual provider-side monetary limits and backup storage retention; Render defaults are not a currency cap.
- [ ] Drain/stop the old worker; keep exactly one Minds worker. Confirm connection budget (32 per process plus operational headroom).
 
## Deploy
- [ ] Once, after 1.3.3 runs on **both** services: `python -m app.cli deletions-clean` in the web service's shell, and what it says (DEPLOYMENT.md, "Cleaning up after earlier deletions").
- [ ] Deploy the API first, wait for `/api/health` to answer `ok`, then the worker.
- [ ] In the web service's shell: `python -m app.cli launch-check --email you@example.com` ends with `LAUNCH CHECK PASSED`, and the message arrives outside spam. It tries the mail server, the AI provider, Hello Minds, alerts, the spending limit and the worker.
- [ ] `python scripts/hosted_check.py https://<site>` ends with `HOSTED CHECK PASSED`. Run it again after every deploy. Point the uptime monitor at `/api/health/worker`.
- [ ] Create the operator, enrol a real authenticator app (`python -m app.mfa setup`), sign in on a laptop: the right code opens the console, a wrong one is refused.

## Hear the twins first
- [ ] `python -m app.cli claims-check` with the real model: no invented line missed. If any is, set `CLAIM_CHECK_MODEL` to a stronger model and repeat.
- [ ] `AI_DAILY_TOKEN_LIMIT=2000000 python -m app.cli rehearse --count 40 --parallel 3 --out rehearsal --price-in … --price-out …` with the real model. Two people each fill in their own copy of lines.csv, then `python -m app.cli rehearse-score rehearsal` must say READY: nothing invented, and at least 80% of lines marked 4 or 5 both for sounding human and for sounding like that person. Look at "lines much like another person's" in report.md: many means one voice for everybody. Change the model before inviting anyone if it doesn't hold up.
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
 
## Safety is staffed
- [ ] [SAFETY_OPERATIONS.md](SAFETY_OPERATIONS.md): `SAFETY_FIRST` and `SAFETY_BACKUP` set, times agreed, checked by a lawyer.
- [ ] `ALERT_WEBHOOK_URL` is set on both services. The Operator page's Safety box shows five times ready, and both people saw the test alert. Then send a test report from a test account: the channel hears about it within a minute.
- [ ] Error tracking: `launch-check` sent its test to Sentry and somebody saw it there, or you chose to go without `SENTRY_DSN` and read `page_broke` in the alert channel.
- [ ] `SITE_OWNER` and `CONTACT_EMAIL` are set, somebody reads that mailbox, and a lawyer has approved `/privacy` and `/terms`. The first group signs up only after that.
- [ ] Before any post or video sends strangers to the site: ask for early access yourself, find it on the Operator page under "Asked for an invitation", press Invite, and use the link that arrives.

## Shared computer (P0, on a real one)
- [ ] Sign in on a real iPad or laptop. Turn Wi-Fi off, press Sign out, close the browser. Hand it to someone else, who turns Wi-Fi on and opens the site. They see the front page. Do it once more leaving the tab open: within ten seconds of Wi-Fi returning it says "You're signed out."

## How long should a date be?
- [ ] Rehearse the same couples twice with the real model: `--messages 8 --out rehearsal` and `--messages 12 --out rehearsal-12`. Compare in the two reports: approved facts heard, words per date, seconds, cost, repeated lines. Two readers say, for each couple and without knowing which is which, which one they could decide from.
- [ ] Members answer "Was the date long enough to decide?" after a date. The Operator page counts it. Keep eight unless clearly more say "too short" than "about right" once at least 15 have answered.

## Do they come back?
- [ ] Operator page, "Chose another date": members who sent their twin out again by themselves, 12 hours to 7 days after their first date. Someone who only said yes to an invitation is counted apart. With 20 to 30 people read it as a count, not a percentage, and ask those who didn't why: some had nobody left to meet.

## Day one
- [ ] Approve members one at a time after your own adult-eligibility check outside the app. Each gets an email when you approve them.
- [ ] Watch the alert channel, the worker health URL and the daily allowance.
- [ ] Do not invite a second group until the first group's reviews and any reports are read.
