# Soulplex 1.3.1: what real journeys broke

25 December 2026. Built on 1.3.0. Fixes only; no new features and no database schema change. Rolling back needs only the 1.3.0 code.
A candidate for supervised staging, not an approval for a public launch.

Seventeen journeys were played in a real browser as different people: a stranger without a code, a newcomer who makes mistakes, the person who is invited, two people chatting on a bad line, someone who blocks and reports, someone who leaves, an operator, a keyboard user, and every page at eight screen sizes, with and without 3D.

## Safety and privacy

- **An operator could not see who a report was about.** Only the words were shown. It now names both people, with their addresses, and has Suspend beside it. The member list shows age, a masked address and whether 18+ was confirmed, so two people with one name can be told apart.
- **Signing out without a connection did not sign out.** The page said so, and the next person on that computer got in. It now finishes as soon as the connection returns, before anyone can get back in, and says so.
- **Changing the answer to a question that was already shared** made it private without saying so.

## Broken paths

- **"Watch an example date"** promised a conversation and showed none, with three zeros, and vanished while real dates were running. It now opens on a written example, labelled as one, and all ten islands have one.
- **A chat could not be reached after a reload** until the whole date had replayed. It now opens at the chat.
- **When a session ended, the app stayed open and every action failed.** It now goes to sign-in, then back to the same page.
- **Links in emails** lost their place when signed out.
- **A date closed by the other person** said "Opening the date…" for ever.
- **Unsaved changes in Settings** were wiped by flipping any switch lower down.
- **Deleting an account** gave no confirmation. Opening a verification link twice said it had failed.
- **On a phone turned sideways** Insights and Settings could not be reached, and the menu covered the other twin.
- **On a laptop** the top of the right-hand column on World was cut off and could not be scrolled to.

## Smaller

- Home asked a newcomer to confirm they are 18 while the button said something else; it counted unanswered invitations as dates; an invitation put no number on Dates.
- An error message stayed up after the next try worked.
- "Both people agreed" was shown over dates where nobody had been asked. They are anonymous, and it now says that.
- Clearer words for a failed date and for the daily limit. Links and headings are dark enough to read (WCAG AA).

## Test results (local, stand-in model)

| Check | Result |
| --- | --- |
| Backend suite, PostgreSQL 17.12, Python 3.12 | 1,000 tests: 999 passed in the full run. One timed out when the test machine paused; it then passed 12 times out of 12 |
| Backend suite, SQLite, Python 3.12 | 997 passed, 3 skipped (PostgreSQL only) |
| `scripts/pilot_simulation.py`, 40 members at once for 4 minutes, PostgreSQL 17.12, production mode | Passed: 12,271 requests, 97 finished dates, 210 chat messages, no server errors or leaks. Typical answer 0.6 s, 1 in 20 over 2.5 s, on two shared cores |
| Production drill, PostgreSQL 17.12 | Passed |
| The seventeen journeys, repeated after the fixes | Pass |
| New member from invite link to first chat: phone, computer and in-app browser sizes | Pass |
| `mobile_studio.py`, `mobile_pair.py` | Pass |

## Known and left alone

- A member cannot see or undo their blocks. Ask the team.
- "Not for me" cannot be taken back. A second thought would show someone's profile to a person already told no.
- The recap closes for both people when either changes something their twin said. That is the consent rule.

## Not proven here

A real model's conversations, live Hello Minds, real inboxes, physical phones, links opened inside WhatsApp and Instagram, and the hosted service. See [PRE_PILOT_CHECKLIST.md](PRE_PILOT_CHECKLIST.md).
