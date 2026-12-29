# Soulplex 1.3.2: safety, recovery and iPhone

25 December 2026. Built on 1.3.1. No database schema change. Rolling back needs only the 1.3.1 code, but members who were unblocked would see their old dates again.
A candidate for supervised staging, not an approval for a public launch.

## What changed

- **Signing out without a connection.** The page now leaves a marker that makes the server end the old session on the first request it gets, even if the page was closed at once and its storage cleared. It keeps trying by itself when the site returns.
- **A break in the database no longer ends the worker.** It used to quit, and every date under way went with it. It now waits. Found by the new recovery drill.
- **Blocked members** in Settings: a private list, with Unblock. Nothing from before a block returns, to either person, and neither is told.
- **Safety box on the Operator page**: alerts on both services, and two named people (`SAFETY_FIRST`, `SAFETY_BACKUP`). Red until all four are there. "Send a test alert" says whether the channel took it.
- **"Chose another date"** on the Operator page: members who sent their twin out again by themselves, 12 hours to 7 days after their first date. Saying yes to an invitation is counted apart.
- **"Was the date long enough to decide?"** after each date, one tap. The Operator page counts it. `rehearse --messages 12` plays the same couples with twelve messages, to compare. Members' dates stay at eight.
- **iPhone:** text fields are 16 px, so Safari doesn't zoom the page. An email or invite link pasted into a tab that is already open now works.
- `scripts/hosted_check.py https://<site>`: run after every deploy. Reads only.
- `scripts/recovery_drill.py`: kills the worker, the website and the database during dates. In CI too, without the database crash.

## Eight messages or twelve?

What can be said without a real model: in eight messages the twin that invited has three turns that share something about its person, the invited one two. In twelve it is three and four. So eight is enough for someone who approved two or three things, and leaves things unsaid for someone who approved more. With the stand-in model, twelve took 59% more tokens. Whether twelve is *better* needs real conversations and real readers; the checklist says how.

## Test results (local, stand-in model)

| Check | Result |
| --- | --- |
| Backend suite, PostgreSQL 17.12, Python 3.12 | 1,018 passed |
| Backend suite, SQLite, Python 3.12 | 1,015 passed, 3 skipped (PostgreSQL only) |
| WebKit 2.52 (Safari's engine, Linux build) with 3D: invite link to private chat as iPhone Safari and as Instagram's browser; offline sign-out; seven pages at two sizes | Pass |
| `scripts/recovery_drill.py`, PostgreSQL 17.12 | Passed. A date cut off by a killed worker is closed after about two minutes; both are told and can ask again. No message lost or sent twice |
| `scripts/backup_drill.sh`, PostgreSQL 16 | Passed. CI runs it on 17 |
| `scripts/pilot_simulation.py`, 40 members at once for 4 minutes, PostgreSQL 17.12, production mode | Passed: 9,473 requests, no server errors or leaks. Typical answer 0.6 s, 1 in 20 over 4.7 s, on two shared cores. 1.3.1 was as slow on the same machine the same day |
| `scripts/hosted_check.py` against a local production-mode site | Passes a good set-up, names what is wrong in a bad one |
| Production drill, `mobile_studio.py`, `mobile_pair.py`, the earlier journeys | Pass |

## Not proven here

A physical iPhone or Android, real links inside WhatsApp and Instagram, a real shared computer, the hosted service, a real model, live Hello Minds and real inboxes. See [PRE_PILOT_CHECKLIST.md](PRE_PILOT_CHECKLIST.md).
