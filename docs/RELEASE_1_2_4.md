# Soulplex 1.2.4: nothing made up, and tools to prove it

24 December 2026. Built on 1.2.3. No database schema change; rolling back needs only the 1.2.3 code.
A candidate for supervised staging, not an approval for a public launch.

## Nothing about a person is made up

- **Every line's personal claims are checked** (`backend/app/claims.py`). A second model call lists what the line says about either person. Code then requires one of the speaker's approved facts behind each claim about them, and something already said on this date behind each claim about the other. Otherwise the line is refused, the twin is told what to leave out, and it tries again, three times at most.
- **It fails closed.** No check, no line. Hello Minds lines go through it too when `AI_MODEL` is set.
- **The recap is checked too.** Statements nothing supports are dropped.
- **Measure it.** `python -m app.cli claims-check` runs 24 lines with known answers through your model and lists what it missed. `CLAIM_CHECK_MODEL` can point to a stronger model.
- **It costs more.** Up to nine extra calls a date. With a stand-in model, a date came to roughly 17,000 to 22,000 tokens, so 250,000 a day is about 12 dates. Real answers may be longer. Set the limit from the rehearsal below.

## 40 rehearsals with one command

`python -m app.cli rehearse --count 40 --parallel 3 --out rehearsal --price-in … --price-out …` runs 40 different couples from 20 made-up people: talkative, shy, blunt, formal, one who shared nothing, and one whose saved note tries to give the twin orders. It writes speed, tokens and cost per date, how many lines were refused and why, and `lines.csv` for people to mark each line as invented or natural. **It hasn't been run with a real model yet.**

## Email

- **One-tap unsubscribe** in every update email, without signing in, and the mail app's own Unsubscribe button. Opening the link only asks, so mail scanners can't turn emails off. Account emails still arrive.

## Tests

- **Any test file runs on its own.** The test database is now created before the first test. All files were run alone.
- **`scripts/production_drill.py`** runs the pilot journey in production mode with the real API and worker, PostgreSQL and SMTP over STARTTLS: invites, verification, recovery, operator two-step, approval, a date, sharing, chat, unsubscribe. CI runs it.

## Packaging and documents

- `SOURCE_MANIFEST.sha256` lists only this repository, so `sha256sum -c` passes on the ZIP. The phone app's files moved to `MOBILE_SOURCE_MANIFEST.sha256`.
- **The phone app's source is still missing.** Only its compiled build is here, and it is older than the site. `MOBILE_WEB=0` (set in `render.yaml`) sends `/app` to the full site. `scripts/package.py --without-phone-source` builds a ZIP that says so.
- Removed: `docs.md`, `docs/ux-screens/`, `INVESTOR_DEMO.md`, `ROADMAP.md`, `BEFORE_AND_AFTER.md` and the old launch report. They described match scores or contact reveals the pilot no longer has. They remain in git history. `README.md` and `ARCHITECTURE.md` were rewritten. The unused `MATCH_SCORE_MIN` setting is gone.

## Test results (local, stand-in model)

| Check | Result |
| --- | --- |
| Backend suite, PostgreSQL 17.12, Python 3.12 | 726 passed |
| Backend suite, SQLite, Python 3.12 | 725 passed, 1 skipped (PostgreSQL only) |
| Production drill, PostgreSQL 17.12 | Passed |
| `mobile_studio.py`, `mobile_pair.py`, and the interrupted date at 320 px | Pass |
| TypeScript and Vite build, Node 24.23 | Pass |

## Not tested here

A real model, Hello Minds, delivery by a real mail provider, physical phones, the container images, and the hosted service. Backup and restore were not repeated on PostgreSQL 17; CI does that. Follow PRE_PILOT_CHECKLIST.md.
