# Soulplex 1.3.4: the experience

30 December 2026. Built on 1.3.3, after two people walked through the whole site and an outside review of the live 1.3.2.
**Database schema 13 to 14:** one new table (`invite_requests`), nothing existing is altered. Rolling back needs the 1.3.3 code and `UPDATE schema_version SET version = 13`.
A candidate for the supervised pilot, not an approval for a public launch.

## Fixed

- **A note reaches the other person.** It used to show only if they had written one too. Now it arrives with the profile when both say yes, and never to someone who passed.
- **Dates don't go in circles.** A twin with one shared answer was made to say it again. It now reacts instead, a repeated line is asked for again without the facts already used, and a date that would still repeat itself ends after six lines. Tapped answers reach a twin as sentences ("I could talk for hours about travel."), not labels ("Travel").
- **Sharing one answer** no longer ends at a refusal: the switch is right there. Words typed before that are kept, and so are half-written messages, notes and reports.
- **Nobody is given a sign of faith or culture.** A bindi or a turban could be picked automatically. They are now only ever chosen.
- **Notices match what happened:** "You both said yes", "1 invitation sent". A yes, a withdrawal or a block shows on the other screen in seconds.
- The reveal promises a photo only when photos are on. Own words are saved as they were written. "Refine" opens that answer. Changing a permission no longer marks setup as unfinished.
- **Phones:** country and city aren't cut off, "Watch it" and invitations come first on the home screen, short sheets aren't stretched.
- Setup shows the city and gender from sign-up instead of asking again, and puts "what can I mention?" under its own switch.

## New

- **Request early access.** Without a code, that is said before anything is asked. The Operator page lists requests and sends the invitation.
- **Meet your own twin.** Three questions a day, answered only from what the member lets it share, with the same screening and claim check as a date. "What don't you know about me yet?" is free and uses no model.
- **The example date plays** line by line with pause and skip, says what came of it, and asks "Would you give them a second date?"
- **While you wait** for approval: talk to your twin, teach it, see what others will see, watch an example.
- **The recap** has "What brought you together", "Where you might differ" and "What to ask next". A difference shows only if the conversation really had one: it goes through the same check as everything else.
- Emails are offered where someone starts to wait.
- `python -m app.cli launch-check --email you@example.com`: tries the mail server, the AI provider, Hello Minds, alerts, the spending limit and the worker on the real server.
- `scripts/two_people.py`: two browsers, from the invitation to a chat, a block and a deleted account. In CI too.

## Server size

40 simulated members at once, all signing in and tapping without a pause, CPU capped on one test machine to match the plans.

| Website / worker / database CPU | Typical answer | Slowest 1 in 20 | in 1.3.3 |
| --- | --- | --- | --- |
| 0.5 / 0.5 / 0.1 (`render.yaml` today) | 0.9 s | 3.0 s | 9.2 s |
| 1 / 0.5 / 0.5 | 0.3 s | 0.7 s | 2.3 s |

Forty people signing in at the same moment still wait: 17 s and 8 s. Passwords are slow to check on purpose. In a normal evening they don't all arrive at once.

## Test results (local, stand-in model)

| Check | Result |
| --- | --- |
| Backend suite, PostgreSQL 17.12, Python 3.12 | 1,067 passed |
| Backend suite, SQLite, Python 3.12 | 1,059 passed, 8 skipped (PostgreSQL only) |
| `scripts/two_people.py`: a visitor, a man on a phone, a woman on a computer, to a block and a deleted account | Passed |
| Upgrade from 1.3.3, rollback as above, and forward again, PostgreSQL 17.12 | Passed |
| `scripts/pilot_simulation.py`, 40 members, no cap and at two server sizes | Passed, no server errors or leaks. Run before the early-access and twin-talk pages were added |
| `scripts/recovery_drill.py` (PostgreSQL 17.12), `scripts/backup_drill.sh` (PostgreSQL 16), production drill | Passed |
| `mobile_studio.py` (from 320 px), `mobile_pair.py`, the earlier browser journeys | Pass |
| Safari's engine (WebKitGTK, Linux): invite link to private chat as an iPhone | Pass |

## Not proven here

A real model, live Hello Minds, real inboxes, a physical iPhone or Android, real links inside WhatsApp and Instagram, a real shared computer, and the hosted service. See [PRE_PILOT_CHECKLIST.md](PRE_PILOT_CHECKLIST.md).
