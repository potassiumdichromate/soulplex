# Soulplex 1.2.0

Built on the 1.1.2 Final package. No database change: schema and stored data are the same, so rolling back to 1.1.2 needs only the old code.

## Reliability

| Change | Why |
|---|---|
| The event loop never waits for a database connection (`LoopSafePool` in `backend/app/db.py`); the pool is 10 + 20. | With 40 members browsing on PostgreSQL, 1.1.2 Final froze for 30 seconds at a time, health checks included. Its fix covered sign-in and chat only. |
| One worker runs up to 4 dates at once (`WORKER_DATES`). With Hello Minds on, the default stays 1, because a Mind keeps one memory across its conversations. | Dates ran strictly one after another. |
| The worker's heartbeat continues during a date. | A date over three minutes made a healthy worker look down and could raise a false alert. |
| Discover and the date lists read rows together (`backend/app/readahead.py`). The consent, block and approval checks are unchanged. | Discover took 146 queries with 20 matches, and the date list 123 with 20 dates. Now 10 and 8. |
| Sign-up sends its email off the event loop, and a mail failure keeps the account and says so. | A slow mail server could stall every request, and a failed one showed an error for an account that existed. |

## Members

- **Invite codes work.** One use, checked and used up in the same transaction as the account. A failed sign-up gives the code back. Links fill the code in.
- **Quick start in 5 steps**, or all 8. "Resume" picks up what the short path left out. Every permission still starts off.
- **Approval is announced**: by email, and in the open app without a reload. The app already promised "We'll let you know"; nothing did.
- **Waiting and failed dates explain themselves**: people can leave the page, are told when dates are paused, and can retry the same date in one tap.
- **Clear errors** for being offline and for server trouble.
- Phones with data saver on, 2 GB of memory or less, or no WebGL 2 skip the 3D islands. Hidden tabs stop polling.
- Fixes: the squashed button on a long sign-up form, notices hidden behind the scene controls, and an email-verified notice that vanished for signed-in members.

## Evidence (local; stand-in model and mail; no real members)

| Check | Result |
|---|---|
| Backend suite, PostgreSQL 19 | 605 passed |
| Backend suite, SQLite | 604 passed, 1 skipped (the PostgreSQL row-lock test) |
| Shipped browser scripts | `mobile_studio.py` at 320, 360 (quick start), 375, 390 and 1440 px, and `mobile_pair.py`, pass |
| Invite link to finished date, 390 px, PostgreSQL | Passes, including a wrong code, approval without a reload, paused dates, retry and offline |
| 40 members at once, PostgreSQL | 40 sign-ups, 39 dates completed, 1,693 requests, no errors |
| Discover, median under that load | 2.3 s before reading rows together, 0.5 s after |
| axe on the seven signed-in screens | No violations. The landing page's large decorative step numerals are still faint |
| Production dependencies | `npm audit --omit=dev` and `pip-audit`: none known |

CI pins PostgreSQL 17; the local run used 19.

## Still needs a real staging run

Real model dialogue, real email delivery, an operator's real authenticator app, Hello Minds, Docker and hosted CI, physical phones and screen readers. The load figures come from a two-core sandbox with a simulated 3-second model, so use them to compare builds, not to predict capacity. An interrupted worker leaves its running dates to time out after 30 minutes; members can then retry.
