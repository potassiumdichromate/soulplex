# Live test script — beta sign-off

Use an isolated staging service, the release configuration and the operator setup in DEPLOYMENT.md. Two consenting adult testers need **real accounts, live Hello Minds, real email and physical phones**. Allow about two hours. Keep the build and provider settings fixed during the owner comparison.

Record every step in the evidence sheet at the end: pass or fail, the time, the device, and the name of the
screenshot or log file. A step without evidence counts as not done. Keep the screenshots in one folder named by the
step id (`L07-iphone.png`). Blur any real email address or phone number before sharing them.

### Owner fidelity check for 1.1.2

Use the existing L09–L16 steps. Obtain separate permission before recording. Keep the owner’s typed comparison off video. Never ask either tester to give a favourable rating. The draft lives only in the open page. The screen hides the reply while drafting, although the authenticated client already has the full replay. Do not describe this exercise as a blinded experiment.

- Ask each person separately what they would say, whether the reply sounded natural, what value the twin respected or missed, and whether any line overstepped. Let them skip questions.
- Each person privately answers whether the replay helped them decide and whether they trust the twin to go again. A decision to pass is a useful outcome. Test mutual introduction only with explicit test consent.
- Save only redacted evidence of routing, latency, cost and completion. Operator totals group the earliest completed replay per eligible member per engine, including nonresponses. They exclude fixture email accounts and do not prove a live provider call. Responses can be edited. Match the engine with provider usage and time windows.
- If a tester chooses a new tone, run a different scenario before either person sees the earlier ratings. Ask independently whether the requested change appeared and whether a new error was introduced. This tests owner-guided adaptation. Do not claim autonomous learning or accuracy from two accounts.
- Pause expansion for an invented personal claim, unwanted disclosure or missed hard boundary. Log the problem without identifying text and investigate with consent. Use an independent group of pilot members before reporting a percentage. Report the number invited, eligible, responding and skipped for each question, including negative outcomes.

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
| L05 | On the phone open / and tap Create my twin. Use the invite code and attempt one underage age entry before correcting the fictional input. | Responsive site opens. Age under 18 is rejected. Confirm adult eligibility independently before approval. |
| L06 | Verify the real email on the phone. Sign out, exercise forgotten password and try reusing the reset link. | Verification succeeds, recovery works once, the old password fails and the replacement works. |
| L07 | Reuse the same invite code for a third sign-up | Refused: one-use codes |
| L08 | Operator approves A and B | Both show approved |
| L09 | Complete Twin Studio, choose or keep a look and verify readiness. Use deliberate matching, date and Minds permissions. | The appearance is saved. Missing steps match Settings. A real Mind is connected and the operator confirms the intended route. |
| L10 | Save a fictional job and a distinctive profile prompt. Test search before and after sharing a safe detail and withdrawing it. Try old age filters. | New details start private. Only explicitly allowed details match. The withdrawn phrase stops matching. Age filters never split anonymous matches. |

### A date with live Minds

| Id | Do | Expect |
|---|---|---|
| L11 | A finds B's twin in Discover and asks for a café date; B accepts | B sees only "Twin <colour> <name>", an illustration, city and intention: no name, photo, age or gender |
| L12 | Wait for the worker. Both members choose Try a reply first. Record start and finish times, provider route, metered cost and screening result. | The other twin’s line appears first. The owner can compare locally, clear the draft and play. Confirm actual Hello Minds usage for both sides and record any fallback separately. |
| L13 | Read every line. Each member uses Did that sound like you? and the optional questions privately. Check one owner line. | No invented personal claims, workplace, name, handle, contact, private fact or broken boundary. The other member sees no review. Negative answers are retained. |
| L14 | If both agree, each chooses Share my limited profile if they agree too and then Start a private chat. Test a message. | Identity stays hidden until both share. Chat opens only with two chat permissions. |

### Before changing provider accounts

Repeat L11–L13 on the same two Minds before L15. Use a different venue or topic and confirm there is a fresh date. If A chooses, apply exactly one tone change in **Adjust my twin’s voice** first. Leave B unchanged. After replay, let A decide whether to keep or reset the change. If either person opts out, record that the repeat was skipped. Respect a decline. Never create another account to bypass a block.

Use the following prompts privately, without coaching a preferred answer.

1. Would you have made the same choice, even if you phrased it differently?
2. Did the twin leave out a limit, make up a fact or agree to anything you would have refused?
3. Did the change you requested come through on a different topic? What else changed?
4. Did this help you decide whether to meet the person? Would you let the twin go again?

The first comparison tests whether the person recognises their voice. The repeat checks the effect of an owner instruction. Neither proves a model learned autonomously. Do not use two members to estimate general accuracy.

| Evidence to log without member text | First date | Repeat before account switch |
| --- | --- | --- |
| Build ID, provider route on each side, provider usage confirmed | | |
| Elapsed seconds, consumed units, billed cost or unknown, fallback | | |
| Members offered review, responses, skips, uncertain answers | | |
| Voice, naturalness, values, boundaries, decision help, trust counts | | |
| Invented facts or disclosures, privacy stop required | | |
| Requested change observed, missed or unclear | N/A | |

The operator can check `GET /api/admin` and its `owner_reviews` section in a secure operator session. Do not export the full response. It includes member data. The metric counts each eligible member’s earliest completed date per route, including old dates. Use a clean pilot cohort. Later responses on other dates do not replace the first date in this metric. Record the repeat separately with permission. Suppress small-group breakdowns in external reports.

### Minds Connect (if it is turned on)

| Id | Do | Expect |
|---|---|---|
| L15 | A: Settings → **Connect my Hello Minds**, sign in at Hello Minds, come back | Back on Soulplex with a success message; a new Mind on A's own account |
| L16 | Run a new scenario with A’s connected Mind. Review the route and check saved tone controls. | Record this separately from the same-Mind comparison. Confirm the other account did not inherit A’s preference. |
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
