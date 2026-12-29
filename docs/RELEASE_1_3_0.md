# Soulplex 1.3.0: the first session

25 December 2026. Built on 1.2.5 and the team's deletion fixes. No database schema change; rolling back needs only the 1.2.5 code.
A candidate for supervised staging, not an approval for a public launch.

## For members

- **The twin introduces itself** at the end of setup: how it will sound, a sample opening line, and, word for word, what it may mention. Built from saved answers; no model is called.
- **A date begins with an arrival**: where they are, two twins, two code names. One tap or 3.6 seconds. Skipped with reduced motion.
- **Meeting the person is a moment.** After both say yes, the profile waits behind "See who it is". Until then no name or photo shows anywhere in the app, notices included.
- **A poor fit is called one.** "Not much in common came up this time", with an easy pass.
- **Livelier dates.** The fourth turn is now a small joke, an unexpected question or a friendly disagreement, varying from date to date. Each twin is told to keep its own person's manner.
- **Nobody to meet** now says why and what to do next. Today shows invitations and dates under way.
- The front page says the first group is small and by invitation. It no longer says that contacts unlock; Soulplex never passes them on.
- **Fixed:** on computers the main buttons after a date (share, start a chat) were 19 px tall.

## For the team

- **A member's report now alerts someone.** Before, it only waited in the console. Reminder after `REPORT_REPLY_HOURS` (12). Needs `ALERT_WEBHOOK_URL`, which `render.yaml` now asks for on both services.
- [SAFETY_OPERATIONS.md](SAFETY_OPERATIONS.md): checking adults, handling reports, deletion, when to stop.
- `python -m app.cli erase --email … --yes` deletes a member on request.
- `rehearse` counts lines much like another person's. `rehearse-score` reads two readers' sheets and says READY or NOT YET.
- `INVITE_REQUEST_URL` shows visitors without a code where to ask for one.
- From the team: an account deleted while someone starts a date with it, or writes to it, leaves nothing behind.

## Test results (local, stand-in model)

| Check | Result |
| --- | --- |
| Backend suite, PostgreSQL 17.12, Python 3.12 | 997 passed |
| Backend suite, SQLite, Python 3.12 | 994 passed, 3 skipped (PostgreSQL only) |
| `scripts/pilot_simulation.py`, 40 members at once for 4 minutes, PostgreSQL 17.12, production mode | Passed: 12,327 requests, 97 finished dates, no server errors or leaks. Typical answer 0.6 s, 1 in 20 over 2.6 s, on two shared cores |
| Production drill, PostgreSQL 17.12 | Passed |
| A new member from invite link to first chat: phone, computer and in-app browser sizes | Pass |
| `mobile_studio.py`, `mobile_pair.py`, and the interrupted date at 320 px | Pass |

An early simulation run reported members reading other people's chats. It was the check, not the app: a deleted account takes its dates with it, so the check could no longer tell who had been in them. It now writes that down from the database while the dates exist, and every run deletes an account in the middle of a chat.

## Not proven here

A real model's conversations, live Hello Minds, real inboxes, physical phones, links opened inside WhatsApp and Instagram, and the hosted service. See [PRE_PILOT_CHECKLIST.md](PRE_PILOT_CHECKLIST.md).
