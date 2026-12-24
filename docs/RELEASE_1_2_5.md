# Soulplex 1.2.5: a full pilot at once, and what it broke

24 December 2026. Built on 1.2.4. No database schema change; rolling back needs only the 1.2.4 code.
A candidate for supervised staging, not an approval for a public launch.

## The site could freeze for everyone. Fixed

With 40 simulated members using it together, the API stopped answering within three minutes and did not recover until a restart. One request waited for a database row on the server's main loop, while the request holding that row needed the same loop to finish. 1.2.4 and earlier have this fault.

- Handlers that wait for a model no longer run on the main loop (`backend/app/offloop.py`). A test fails if a new one is added without it.
- As a last resort, PostgreSQL gives up on a locked row after 15 seconds and ends an abandoned transaction after 120.

## Security and privacy

- **Every route was tried** signed out, from another site, as an ordinary member on operator pages, and as a third member on someone else's date (`backend/tests/test_access_sweep.py`; new routes are picked up by themselves). None let anyone in.
- **A NUL character in any request caused a server error** on PostgreSQL. Nothing leaked. It is now refused.
- **Pausing matching looked like a refusal** to the other person and kept the pair apart for 14 days. It now says the date was cancelled before it began.
- **"What you both brought up" has to be true of both.** The check now asks exactly that, and lists nothing when one person let nothing be mentioned.
- Dependencies: `npm audit` found one critical and one moderate issue in build tools (Vite's development server, semver); both updated. `pip-audit` found none.

## One website

Soulplex is soulplex.xyz on computers and phones. The older `/app` build is now off unless `MOBILE_WEB=1`; `/app` goes to the site.

## For members

- **Keep this look** on the home page, so a new member doesn't have to open the face editor to continue.
- The home page says when a twin has nothing it may mention, with a link to choose.
- Blank chat messages are refused. "Your dates" on a computer no longer squeezes text into a narrow column.

## Test results (local, stand-in model)

| Check | Result |
| --- | --- |
| Backend suite, PostgreSQL 17.12, Python 3.12 | 980 passed |
| Backend suite, SQLite, Python 3.12 | 978 passed, 2 skipped (PostgreSQL only) |
| `scripts/pilot_simulation.py`, 40 members at once for 4 minutes, PostgreSQL 17.12, production mode | Passed: 13,948 requests, 108 finished dates, no server errors or leaks. Typical answer 0.5 s, 1 in 20 over 2.2 s, on two shared cores |
| Production drill, PostgreSQL 17.12 | Passed |
| A new member from invite link to first chat: phone and computer sizes (an in-app browser size passed before the server change) | Pass |
| `mobile_studio.py`, `mobile_pair.py`, and the interrupted date at 320 px | Pass |
| TypeScript and Vite build, Node 24.23 | Pass |

CI now also runs the simulation with 12 members for a minute.

## Not tested here

A real model, Hello Minds, delivery by a real mail provider, physical phones, links opened inside WhatsApp or Instagram, the container images, and the hosted service. This was a review and automated checks, not an outside penetration test. Backup and restore were not repeated; CI does that. Follow PRE_PILOT_CHECKLIST.md.
