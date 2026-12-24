# Soulplex 1.2.3: twins that talk, and reasons to come back

24 December 2026. Built on 1.2.2. No database schema change; rolling back needs only the 1.2.2 code.
A candidate for supervised staging, not an approval for a public launch.

## Dates

- **They no longer have to quote a fact in every line.** That rule made every date an interview. `backend/app/director.py` now gives each of the eight turns a purpose: open, react, go further, play, slow down, differ, imagine, close. Five turns must rest on an approved fact; three may simply react. Twins are told which facts haven't come up yet, to say so when they differ, and when not to ask a question. It adds no model calls.
- **New checks on every model line.** A turn without a fact is refused if it claims something about the person's life. Declarations of love or fate are refused. A near-repeat is asked for again, but never costs the date. The claim check is a pattern: it catches common wording, not everything.
- **Hello Minds** get the same directions, and are asked once more if a line declares love or fate. A repeat is let through, to save Cognition.
- **Real progress.** The four steps used to move on a timer, whatever was happening. They now show how many of the eight messages have really been spoken.
- **Rehearsals.** `python -m app.cli rehearse --count 4` plays dates between made-up people with your real model, so you can judge the voices before a member does. It uses the AI allowance.

## Twin

- **"What I've learned about you."** Three things at a time, with "That's me" or "Refine". Only things the member said; nothing is guessed. A confirmation belongs to that exact wording.
- **Every detail says where it came from.**
- **Corrections teach.** After "Partly" or "No", a member can write what would be more like them. It waits in My twin and guides the twin only once approved. It is never quoted.

## Recap

- **The first coffee.** A headline, one moment that stood out (always a line that was really said), what they share, how each put it, something to explore, then the choice.

## Coming back

- **Today** on the home screen: one thing worth opening and one small question. No AI is called.
- **Emails**, off until the member turns them on: twin is back, invitation, both shared, chat open, new message. They never say who or what was said. At most one a day per kind and date, and six a day in all. The worker needs `APP_ORIGIN` and the SMTP settings.

## Test results (local, stand-in model and email)

| Check | Result |
|---|---|
| Backend suite, PostgreSQL 16 | 698 passed (production and CI use 17) |
| Backend suite, SQLite | 697 passed, 1 skipped (PostgreSQL only) |
| `mobile_studio.py`, `mobile_pair.py`, and the interrupted date at 320 px | Pass |
| TypeScript and Vite build | Pass on Node 22 (the container pins 24) |

Python 3.13 was used; the container pins 3.12.

## Not tested here

Real model dialogue. Every test uses a stand-in, so nobody has yet heard whether the new dates sound natural: that is what the rehearsal is for. Also Hello Minds, real email, physical phones, screen readers, hosted CI and the production host.
