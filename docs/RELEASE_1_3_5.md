# Soulplex 1.3.5: watch the date

30 December 2026. Built on 1.3.4, from four points of feedback. **No database change** (schema stays 14), so going back to 1.3.4 needs only its code.
A candidate for the supervised pilot, not an approval for a public launch.

## Changed

- **A date is watched, not read.** The replay shows the place with both twins large in it. Whoever is talking has the words in a bubble, one line at a time, for as long as that line takes to read. Back, Pause, Next and Skip sit underneath. All ten date places are drawn. The written conversation is folded up below the recap, with "Watch it again".
  - The example date and a date in progress use the same scene.
  - It is plain SVG and CSS: no 3D needed, nothing extra to download from elsewhere. It stands still for people who turn motion off, and screen readers get every line as text.
  - The figures are drawn from each twin's own face settings. If both would wear the same jacket, one is shown in another colour.
- **Waiting for approval** says "You're all set! We're reviewing your profile." once, and that an email will come. Approval no longer counts as one of the member's own steps, so nobody sees "5 of 6" with nothing left to do.
- **Notices on phones** have a strip of their own at the top, and what is open moves down to make room. `scripts/two_people.py` checks five times a second, through the whole journey, that no notice lies over a heading, field or button.
- **Signing in** answers the tap at once ("Signing you in…"), says why if it takes longer than 2.5 seconds, and can't be sent twice.

## Sign-in under load

The wait is the password check. One check takes about 0.16 s of processor time on purpose, and a crowd queues for it. On a server with half a processor that is about 0.4 s each.

| At the same moment | 0.5 / 0.1 CPU (`render.yaml` today): half are in / all are in | 1 / 0.5 CPU |
| --- | --- | --- |
| 1 | 0.3 s | not measured |
| 10 | 2.9 s / 4.5 s | 1.5 s / 2.3 s |
| 20 | 6.5 s / 10.6 s | 2.4 s / 4.2 s |
| 40 | 11.4 s / 19.7 s | 5.0 s / 9.0 s |

Website / database CPU, capped on one test machine. Runs differ by up to 3 s for 40 people.

**Password protection is unchanged** (scrypt, 64 MB, N = 65536). Argon2id at the same memory was tried: 8 to 22% faster, and members who signed in would be locked out after a rollback. Not worth it. A bigger server is what shortens this.

**Fixed on the way:** people signing in shared their queue with members already inside. While 40 signed in, saving something took up to 10 s. Sign-ins now have a queue of their own, and the longest wait measured was 3 s.

## Test results (local, stand-in model)

| Check | Result |
| --- | --- |
| Backend suite, PostgreSQL 17, Python 3.12 | 1,068 passed |
| Backend suite, SQLite, Python 3.12 | 1,060 passed, 8 skipped (PostgreSQL only) |
| `scripts/two_people.py`, `mobile_studio.py` (from 320 px), `mobile_pair.py`, the earlier browser journeys | Passed |
| A newcomer's journey on the Safari engine (WebKit) | Passed |
| `scripts/pilot_simulation.py`, 40 members at today's server size | Passed: no server errors, nothing leaked. Typical answer 1.1 s, slowest 1 in 20 3.4 s |
| `scripts/production_drill.py` | Passed |

Not repeated for this release, because nothing they cover changed: recovery drill, backup drill, upgrade from 1.3.3.

## Added after the build: error tracking

- When a page breaks on a member's device, the team is told which page, which line of our code, and what kind of phone and browser. It goes to the log, the alert channel and, with `SENTRY_DSN`, to Sentry. Unexpected faults in requests and in the worker are reported too.
- Names, messages, links, ids and the error's own text are never sent. The browser picks from fixed lists, and the server checks that again. Setup and details: DEPLOYMENT.md, "Error tracking".
- A page that breaks now says so and offers Reload. Before, the screen went blank. The same goes for a page that can't be fetched, which happens to everyone with the site open during a deploy, and for a browser too old to run the site.
- A server that is out of memory says it is busy when someone signs in. Before, it told them their password was wrong.
- The privacy notice says all this, so its version is now 2026-12-31.

## Added after the build: phones use the phone app

- A phone that opens the site goes to `/app`. Computers and tablets keep the full site. `MOBILE_WEB=0` and `MOBILE_WEB_REDIRECT=0` undo it, and Settings in the phone app has "Open the full site".
- The phone app takes invitation codes. Before, nobody could sign up in it while Soulplex is by invitation. A link fills the code in. Someone without a code hears that first and can ask for one.
- Links in emails open the right screen in it: verify, new password, a date, settings. The operator page opens on the full site.
- It says when a profile is being reviewed, where it used to call the twin ready. It has the terms and the privacy notice, and it reports broken screens the way the site does.
- Phones that opened `/app` while it was off were remembered as wanting the full site for half a year. That is forgotten.
- Someone who left before a file had arrived was reported as a fault of the server. No longer.

## Not proven

Real model conversations, live Hello Minds, real inboxes, physical phones, the in-app browsers of Instagram and WhatsApp, and the hosted service.
