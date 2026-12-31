# Soulplex 1.3.3: launch candidate

30 December 2026. 1.3.2, the team's deletion fixes of 29 December, and what was still missing for a launch.
No database schema change. Rolling back needs only the 1.3.2 code.
A candidate for the supervised pilot, not an approval for a public launch.

## What changed

- **Nothing is saved for an account that is being deleted** (team). A date, block, note or sign-in that arrives at the same moment either goes with the account or is refused. `python -m app.cli deletions-clean` counts what older deletions left behind, and removes it with `--delete`. Run it once, after both services run this version: see [DEPLOYMENT.md](DEPLOYMENT.md), "Cleaning up after earlier deletions".
- **Stopping a date and saving it no longer wait for each other** (team).
- **Privacy notice and terms**, at `/privacy` and `/terms`, linked from sign-up, the front page and Settings. There were none. They are drafts written from what the code does, and **a lawyer has to approve them**. Each sign-up records the version shown.
- **New settings: `SITE_OWNER` and `CONTACT_EMAIL`.** The pages name who runs the site and where to write. Until both are set, the Operator page's Safety box, `hosted_check.py` and the `invite` command say so.
- **A shared link shows a picture and a title** in WhatsApp, Instagram and the like.
- The front page says "Invite-only pilot · Dubai". It said "Web2 pilot" and named a second city.

## Server size

40 or 10 simulated members at once, all signing in and tapping without a pause, which is harsher than real use. CPU was capped on one test machine to match the plans, with the stand-in model, so read these as a guide, not as Render's own numbers. No run had a server error or a leak.

| Website / worker / database CPU | People at once | Typical answer | Slowest 1 in 20 | Signing in, all together |
| --- | --- | --- | --- | --- |
| 0.5 / 0.5 / 0.1 (`render.yaml` today) | 10 | 0.1 s | 0.5 s | 3.7 s |
| 0.5 / 0.5 / 0.1 (`render.yaml` today) | 40 | 1.1 s | 9.2 s | 17.4 s |
| 0.5 / 0.5 / 0.5 | 40 | 1.0 s | 5.0 s | 17.8 s |
| 1 / 0.5 / 0.5 | 40 | 0.5 s | 2.3 s | 9.1 s |

Today's sizes suit about ten people online at once. Before inviting 40 for the same evening, set the website to `1c-2g` and the database to `0.5c-1g` in `render.yaml`. That costs more, so it was not changed here. The website used at most 231 MB of memory, the worker 106 MB.

## Test results (local, stand-in model)

| Check | Result |
| --- | --- |
| Backend suite, PostgreSQL 17.12, Python 3.12 | 1,034 passed |
| Backend suite, SQLite, Python 3.12 | 1,026 passed, 8 skipped (PostgreSQL only) |
| `scripts/pilot_simulation.py`, 40 members for 4 minutes, no CPU cap (two shared cores) | Passed: 19,808 requests. Typical 0.3 s, 1 in 20 over 1.2 s |
| `scripts/recovery_drill.py`, PostgreSQL 17.12; `scripts/backup_drill.sh`, PostgreSQL 16; production drill | Passed |
| Browser journeys: sign-up, members, operator, visitor, blocking, slow network, new pages; `mobile_studio.py`, `mobile_pair.py` | Pass |
| Safari's engine (WebKitGTK, Linux): invite link to private chat as an iPhone | Pass |

## Not proven here

A real model, live Hello Minds, real inboxes, a physical iPhone or Android, real links inside WhatsApp and Instagram, a real shared computer, and the hosted service. See [PRE_PILOT_CHECKLIST.md](PRE_PILOT_CHECKLIST.md).
