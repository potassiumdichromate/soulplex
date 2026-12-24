# Quality and verification record

> **History.** Each section describes the version it is dated for. The current results are in [RELEASE_1_2_5.md](RELEASE_1_2_5.md). Older sections mention match scores and contact reveals, which the pilot no longer has.

## Beta hardening · 8 December 2026

The client's list before outside users: close the security, privacy and AI-spending gaps; all tests on PostgreSQL 17;
backups, monitoring and privacy checked; the full journey proven live. This section records what was done and tested
here, and what only a live run can prove. The output of every run is in [QA_TEST_LOG.txt](QA_TEST_LOG.txt).

### What changed

| Gap | Fix | Tests |
|---|---|---|
| Someone with only an operator's password could lock the operator out by guessing codes | Five tries per session; unknown browsers share twenty a day and set off an alert; a browser that passed is remembered for 90 days and keeps working | `test_operator_mfa.py` |
| Operator authenticator keys were stored as plain text | Encrypted with `MINDS_TOKEN_KEYS`; old keys are encrypted on the next good code; production refuses to store one without the key | `test_operator_mfa.py` |
| Nothing capped Hello Minds dates on Soulplex's own account | `MINDS_DAILY_DATE_LIMIT` (100). Past it the model speaks for both, or the date waits for tomorrow. Shown on the Operator page | `test_minds_allowance.py` |
| A twin could say a real name, workplace or social handle on an anonymous date | Every line is checked for those as well as contact details; the twin is told only the kind of work | `test_identifying.py` |
| A restored backup brought deleted accounts back | Deletions leave an anonymous fingerprint; `deletions-export` and `deletions-apply` around a restore | `test_backup_deletion.py`, `scripts/backup_drill.sh` |
| Operator setup could start from the browser; no worker monitoring; alerts | Pushed earlier on 8 December (see the commits before 5646371) | `test_operator_mfa.py`, `test_alerts.py`, `test_concurrency.py` |

New documents: [PRIVACY_REVIEW.md](PRIVACY_REVIEW.md) (data, processors, retention, deletion, and what advisers must
sign off), [LIVE_TEST_SCRIPT.md](LIVE_TEST_SCRIPT.md) (26 live steps with an evidence sheet), and "Restoring a
backup" in [DEPLOYMENT.md](DEPLOYMENT.md).

### Automated tests

| Run | Result |
|---|---|
| Backend, whole suite, SQLite (Python 3.12) | **548 passed, 0 failed**, 1 skipped (a PostgreSQL-only test) |
| Backend, whole suite, PostgreSQL 18 (local throwaway server) | **549 passed, 0 failed** |
| Backend, whole suite, PostgreSQL 17.12 (GitHub Actions) | Passed for the code pushed up to 929e6b8. **Runs again for these commits when they are pushed.** |
| Backup restore drill, PostgreSQL 18 (local) | **Passed.** The deleted member came back with 19 memories in the restored copy and was deleted again; users and memories then matched the live database (18 and 259) |
| Backup restore drill, PostgreSQL 17 (GitHub Actions) | Added to CI; **runs when pushed** |
| Website: TypeScript and production build | Passed |

The first full run on both databases had one failure, the same test on each:
`test_minds_connect::test_a_mind_on_a_members_account_is_not_told_who_the_other_person_is`. Its fake Mind said "I am
Arjun", which the new name check now refuses, so the date could not finish. The protection was working. The test was
rewritten as two (commit efdec6c), and both suites were run again in full. The results above are from that second
run.

### Seen in the browser (demo build, 1280 × 800)

- Operator page, Pilot numbers: "Hello Minds dates today · 0 of 100".
- Profile editor: the hint under Job title.

### Not verified here (needs the live service)

Everything in [LIVE_TEST_SCRIPT.md](LIVE_TEST_SCRIPT.md): real accounts and email, live Hello Minds dates, Minds
Connect, physical iPhone and Android phones, the worker alert reaching a real channel, one restore of a real Render
backup, and Render's logs. The legal items in section 7 of [PRIVACY_REVIEW.md](PRIVACY_REVIEW.md) need the owner and
advisers.

## Free pilot v1 · 3 December 2026

What changed is in [PILOT_V1.md](PILOT_V1.md). The full output of every run below is in [QA_TEST_LOG.txt](QA_TEST_LOG.txt).

### Automated tests

| Run | Result |
|---|---|
| Backend, whole suite, SQLite (Python 3.12, 6 workers) | **455 passed, 0 failed** |
| Backend, whole suite, PostgreSQL 16 (throwaway local server) | **455 passed, 0 failed** |
| Website: TypeScript, production build, demo build | Passed |
| Phone app: TypeScript, rule tests | Passed, 25 of 25 |
| Phone web build (`npm run build:web` into `mobile-web/`) | Passed |

`backend/tests/test_pilot.py` holds the new privacy, consent and chat tests, one or more for each rule:

- A third signed-in member sees only anonymous twins in Discover, search, the island feed and the public island. That means no name, real photo, age, gender, dialogue or score. The quiet-island filler is anonymous too, and aliases rarely repeat.
- Owners see the exact conversation and a recap in words, with no number. Dates held before v1 have the other person's real name replaced.
- Only café dates (Coffee Date, Board Game Café) accept the consent steps.
- Both members need an adult declaration and operator approval. A queued date is refused if approval is taken away before it runs.
- Profiles show only after both choose "Share my limited profile". The chat opens only after both choose "Start a private chat". No contact field is sent.
- A correction makes the recap outdated and cancels a pending reveal or a pending chat, but an open chat stays open. Blocking, withdrawing and revoking consent close the chat.
- The upgrade marks dates that were already mutual as revealed and asks both people about the chat again.
- Member-paid Hello Minds (Minds Connect) is off, and Soulplex's model stops at the daily allowance.

Older tests were updated wherever they relied on names, scores or the old one-step reveal. A Hello Minds Mind running on a member's own account is still never told the other person's real name. This now holds when the other Mind says it, or when it appears in a fact.

### Database upgrade

Rehearsed on SQLite: the live code makes a schema 12 database, the new code upgrades it to 13, and a second start changes nothing. The old code refuses 13. `UPDATE schema_version SET version = 12;` lets the old code run again, and the new code upgrades it again without errors. The upgrade tests also ran inside the PostgreSQL suite.

### Real server, three members

The real backend ran over HTTP on a throwaway database, with the test suite's stand-in for the AI provider and mail. Three approved adults signed in with passwords. **45 checks passed.**

- Discover, the island, the public island and the invitation show twins by alias only.
- A walk date can't be shared. A café date runs both steps. Before the reveal, the other person's answer stays hidden.
- After the reveal there is a name and age but no email or contact. The chat works both ways.
- A correction leaves the chat open. A withdrawal closes it and hides the profile again.
- The third member can't open the date. Minds Connect reports unavailable.

### Browser, desktop and phone

- **Website, 1280 x 800**, as a member:
  - the date list shows aliases, and a real name only where both shared;
  - step one has the "can't be unseen" note;
  - after both shared, the other person's name, age and job show with "Start a private chat";
  - the chat opened and a message was sent.
- **Phone web app, 375 x 812**, as another member:
  - replay, recap and step one;
  - the reveal, "Waiting for Rishav", then the chat both ways;
  - withdrawing, with its "can't be unseen" warning.

  Afterwards the server reported the chat closed, the profile anonymous again and messages refused.

### Release clean-up

- `.claude-transfer/` was scanned and removed. It held no keys, tokens or real addresses, only placeholders. It is ignored by git and by Docker, and left out of the release ZIP.
- `scripts/package.py` puts the phone app's source in the ZIP as `soulplex-mobile/`, without the full-size original art in `design/`. It writes `SOURCE_MANIFEST.sha256` for both and checks every file in the ZIP against it.

### Not verified

- Real model output with live credentials. Dates here were spoken by the test stand-in.
- Hello Minds with live accounts.
- Native iOS and Android builds. Only the phone web build was run.
- Safari, Firefox and a real phone.
- The upgrade on the Render database. Back it up first.
- SMTP.
- Load and concurrency.
- **Contact details inside an opened chat.** Messages are screened for abuse as before. Two people who both opened a chat can type a phone number to each other, and the server does not block it. Only the date responses and the profile reveal are free of contact details.
- On the phone web app, Return doesn't send a chat message; the send button does. This was not introduced by v1.

## Earlier releases

The record for releases 0.4.0 and 0.4.1, kept as written then.

### Implemented release

The previous static concept has a separate full-stack implementation: React/TypeScript, actual procedural Three.js rendering, FastAPI, persistent relational data, a separate bounded agent worker, configurable live model calls, conversational onboarding, source-linked approved memories, mutual human introduction, and operator/data controls.

Demo mode is explicitly synthetic and deterministic. It does not call a model or consume tokens. The source package does not update or deploy the earlier public static demo URL.

### Automated verification

- Backend regression suite: 22 tests passed in the current local run.
- TypeScript check and Vite production build passed.
- Tests cover authentication and CSRF, role boundaries, underage input rejection, operator-gated discovery, deletion/export, private memory defaults, ownership, optimistic revisions, contact filtering, mutual human acceptance, withdrawal, stale memory, blocking, pre-run eligibility checks, reciprocal preferences, request size/origin limits, report permissions, venue reuse and deduplicated feedback counts.
- Mocked provider tests cover strict schemas and `store:false`, provider failure without simulated fallback, rejection of invented memory quotes and source IDs from outside the acting representative's approved set. New tests cover one-use invites and verification links, blocked unverified AI access, reset replay/session revocation, legacy password upgrade, unique scene keys, failed-scene retry and an idempotent SQLite v1 to v2 upgrade.
- The QA addendum generated during packaging records the final rerun and native API/worker integration smoke result.

The installed Starlette test client emits an upstream deprecation warning concerning its httpx adapter. The tests pass; do not treat this warning as a product failure or silently change the pinned dependencies without rerunning them.

### Not verified in this build environment

- Real model output, transcription, model spend and provider moderation decisions (no configured live credentials).
- Actual SMTP provider delivery, bounce handling, spam placement and real emailed reset links.
- Docker image/container execution, PostgreSQL runtime or Caddy certificate provisioning (no local Docker daemon).
- Browser screenshot/visual inspection, WebGL hardware, Safari microphone support or mobile interaction QA (browser automation unavailable).
- Load, adversarial security testing, high-concurrency consent races, failover, disaster recovery and jurisdiction-specific launch readiness.

### Browser checklist for the developer

At 390px and 1440px widths: sign up/sign in/out; navigate every tab; rotate and click the three venues; use keyboard venue buttons; test WebGL unavailable and reduced motion; check readable forms and errors. Exercise microphone denied, recorded playback/delete, explicit live transcription and edited text before sending. Confirm no horizontal page overflow, keyboard focus visibility and readable screen-reader labels.

Use two isolated accounts to check no private memory/contact leaks. Verify pending/completed/failed/stale scene states and block both ways. Revoke discovery after a mutual acceptance and ensure contact disappears on reload. Inspect network responses, not only the rendered UI. Run the demo from a clean database as well as after a restart.

### Known limits

This is pilot code, not a security certification. Manual verification is not KYC. Model evidence references do not fully validate meaning. Contact filtering is heuristic. Candidate ordering is a simple eligibility shortlist. A tested SQLite v1 to v2 upgrade exists, but PostgreSQL migration and high-concurrency behavior are not verified here. Rich outcome funnels, operator MFA, worker heartbeat, automated retention, billing and booking remain additional work, documented in Deployment and Architecture.

### Original 0.4.0 packaging verification · 14 October 2026

- Fresh dependency installation from the pinned requirements completed.
- Final backend rerun: **16 passed** (one upstream Starlette/httpx deprecation warning).
- Final frontend build: TypeScript and Vite passed; generated main bundle about 290 kB and separately chunked Three.js about 480 kB before gzip.
- **Native integration smoke passed**: built frontend served over real HTTP; demo authentication and candidate retrieval succeeded; a durable queued scene was completed by a separate worker process with six dialogue turns; contact remained hidden.
- The reproducible smoke script is `scripts/smoke.py`. From the root, with dependencies installed and frontend built, run `.venv/bin/python scripts/smoke.py`. It creates an isolated temporary database, uses an ephemeral localhost port and cleans up both processes and its database.
- Docker/PostgreSQL, live AI credentials and browser/device testing remain unverified as listed above.

### 0.4.1 hardening verification · 14 October 2026

- Current backend suite: **22 passed**, with the existing Starlette/httpx adapter deprecation warning.
- Frontend TypeScript and Vite compilation passed after adding verification, invitation and reset UI. Final rerun should follow packaging.
- The unique scene key is a database constraint; losing concurrent transactions should roll back their quota charge. Unique constraint and retry behavior were tested with SQLite, but simultaneous HTTP requests under PostgreSQL load were not.
- SQLite v1 schema upgrade/backfill and repeat invocation were tested. A staging restore and PostgreSQL run remain required before upgrading a real deployment.
- Password reset and email verification were exercised with a stub mail sender. SMTP and the live model path have not been called with production credentials.
