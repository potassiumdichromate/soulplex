# Live test script — beta sign-off

The automated suites prove the code. This script proves the deployed service with **real accounts, live Hello
Minds, real email and physical phones**. Do it on the production site after the release is deployed and the
operator setup in DEPLOYMENT.md is done. It takes two testers about two hours.

Record every step in the evidence sheet at the end: pass or fail, the time, the device, and the name of the
screenshot or log file. A step without evidence counts as not done. Keep the screenshots in one folder named by the
step id (`L07-iphone.png`). Blur any real email address or phone number before sharing them.

## Before you start

| Need | Detail |
|---|---|
| Testers | **A** and **B**, two adults with their own email inboxes. Opposite or matching preferences so they can match: same city, same intention. |
| Devices | A: a laptop (Chrome or Edge) **and** an iPhone (Safari). B: an Android phone (Chrome). If the native apps are built, also install them on both phones. |
| Operator | One operator account with the authenticator app set up (`python -m app.mfa setup`). |
| Render | Web service, worker and database live. `ALERT_WEBHOOK_URL` set on both services and pointed at a channel you can see. An uptime monitor on `/api/health/worker`. |
| Hello Minds | Builder key set and Minds with Cognition. For L15–L17, a Hello Minds account for tester A. |
| Codes | Two invite codes: `python -m app.cli invite --count 2` in the web service's Shell. |

## Steps

### Service health

| Id | Do | Expect |
|---|---|---|
| L01 | Open `https://<site>/api/health` | `"database": "ok"`, `"worker": "ok"` |
| L02 | Open `/api/health/worker` from the uptime monitor's dashboard | Monitor shows up; the URL answers 200 |
| L03 | Operator: sign in on the laptop | Asked for the six-digit code; the right code opens the Operator page; a wrong code is refused |
| L04 | Operator: Settings → Pilot numbers | "Hello Minds dates today" shows `0 of 100` (or your limit); AI usage shows today's tokens |

### Joining (repeat for A on the iPhone and B on Android)

| Id | Do | Expect |
|---|---|---|
| L05 | Open the site on the phone, Create account with the invite code | Account made; "check your email" |
| L06 | Open the verification email on the phone and tap the link | Email arrives within 2 minutes, not in spam; the link verifies the account |
| L07 | Reuse the same invite code for a third sign-up | Refused: one-use codes |
| L08 | Operator approves A and B | Both show approved |
| L09 | Each tester completes the Twin Studio: profile, memories, adult declaration, and turns on the Hello Minds permission | The twin shows; within a minute the Agent page shows a Mind with a Cognition balance |
| L10 | Each tester writes a job like "Nurse at City Hospital" in their profile | Saved. Hint under the field says the twin mentions only the work |

### A date with live Minds

| Id | Do | Expect |
|---|---|---|
| L11 | A finds B's twin in Discover and asks for a café date; B accepts | B sees only "Twin <colour> <name>", an illustration, city and intention: no name, photo, age or gender |
| L12 | Wait for the date to finish (worker) | The replay plays on both phones. Operator: the date's engine is `hellominds`. "Hello Minds dates today" went up by 1 |
| L13 | Read every line of the date | No real name, workplace ("City Hospital"), social handle, phone, email or link from either person |
| L14 | Both choose **Yes**, then **Share my limited profile**, then **Start a private chat** | Each sees the other's name, age and job only after both shared. The chat opens both ways on both phones |

### Minds Connect (if it is turned on)

| Id | Do | Expect |
|---|---|---|
| L15 | A: Settings → **Connect my Hello Minds**, sign in at Hello Minds, come back | Back on Soulplex with a success message; a new Mind on A's own account |
| L16 | Run a second date between A and B | Date works; A's lines come from A's own Mind; B's from Soulplex's or the model |
| L17 | A: Disconnect | Warning says the Mind is told to forget and switched off; afterwards dates use Soulplex's Minds again |

### Privacy

| Id | Do | Expect |
|---|---|---|
| L18 | B: Settings → **Export my data** on the phone | A JSON file with B's profile, memories, dates (B's own lines and choices) and chat. Nothing of A's beyond what B saw |
| L19 | A blocks B in the chat | Chat closes on both phones; B can no longer see A's profile |
| L20 | B: **Delete account** with password and DELETE | Signed out. Signing in again fails. A's date list no longer shows B. Operator: B is gone; any report about B is still there |
| L21 | Web Shell: `python -m app.cli deletions-export` | One line for B (a hash, no name) |

### Monitoring and limits

| Id | Do | Expect |
|---|---|---|
| L22 | Suspend the worker on Render for 4 minutes, then resume it | Within ~4 minutes: `/api/health` says `late`, the uptime monitor goes red, and the alert channel gets `worker_late` with no member names. All clear after resume |
| L23 | Operator on a new private window: type 6 wrong codes | The 6th is refused with "Too many tries". The browser that passed L03 still works |
| L24 | Render logs for both services, for the whole test | No email address, message text or token in any line. `ai_failure` lines name only the cause |

### Backup

| Id | Do | Expect |
|---|---|---|
| L25 | Render → `soulplex-db` → Recovery: restore to a point **before L20** into a **new** database | New database ready. Record how long it took |
| L26 | Point a scratch copy of the web service at it (or run the Shell with `DATABASE_URL` set to it), then `python -m app.cli deletions-apply` with the list from L21 | `Deleted again: 1 account(s) from a list of 1.` B is not in the restored database. Delete the scratch database afterwards |

## Evidence sheet

Copy this table into the sign-off email or a spreadsheet.

| Id | Pass / Fail | Time (UTC) | Device and browser or app | Evidence file | Notes |
|---|---|---|---|---|---|
| L01 | | | | | |
| L02 | | | | | |
| L03 | | | | | |
| L04 | | | | | |
| L05 | | | | | |
| L06 | | | | | |
| L07 | | | | | |
| L08 | | | | | |
| L09 | | | | | |
| L10 | | | | | |
| L11 | | | | | |
| L12 | | | | | |
| L13 | | | | | |
| L14 | | | | | |
| L15 | | | | | |
| L16 | | | | | |
| L17 | | | | | |
| L18 | | | | | |
| L19 | | | | | |
| L20 | | | | | |
| L21 | | | | | |
| L22 | | | | | |
| L23 | | | | | |
| L24 | | | | | |
| L25 | | | | | |
| L26 | | | | | |

Signed off by: ______________________  Date: ____________

Any **Fail** blocks inviting outside users until it is fixed and that step is run again.
