# Soulplex 1.2.2: privacy and first-date experience

24 December 2026. Built on 1.2.1. No database change, so rolling back needs only the 1.2.1 code.
This is a candidate for supervised staging, not an approval for a public launch.

## Privacy

- **Stricter detail check.** Text marked for dates is refused when it names a workplace, hospital, school, gym, neighbourhood, family member, own name or account, or asks to be found on another app. "A nurse at a hospital" and "I live in Dubai" are fine; "a nurse at Cleveland Clinic" and "I live in JVC" are not. It is a pattern check, so an unusual wording can still get through: read the first dates.
- **Older data is covered.** Details saved by an earlier version are held back, and My twin shows "Needs a rewrite". An old date that quoted one closes, unless both people already shared their profiles.
- **Withdrawing is final.** If someone rewords, hides or deletes a shared detail, dates that used it close for good. Sharing the same words again doesn't bring them back. My twin says so before they confirm.

## Experience

- **Coffee first.** "Let my twin explore" and Discover used to choose any date type, including ones that can never lead to an introduction. Two twins now start with coffee. Other places are listed as "Just between the twins".
- **After a date:** a short version, then the choice to share, then the full recap for anyone who wants it. The choice used to sit below the whole recap.
- **First message:** ideas from what the twins found. Tapping one fills the box; nothing is sent.
- **Send button** no longer collapses to one letter per line. `mobile_pair.py` checks it at 320, 360 and 390 px.
- **Dates** explains the first date instead of showing six zeros. **My twin** opens with the twin. Only one optional question shows at a time.
- **Code names** are explained on each date.
- **Phones without 3D** show a still of the islands instead of an empty sky.
- One word throughout: "twin", not "agent". Larger tap targets on touch screens.

## Settings to approve

`render.yaml` and `.env.example` now set 250,000 model tokens and 10 Hello Minds dates a day, for a small first group. Measure one real date, then raise them. When the token allowance runs out, new dates wait. An existing host keeps whatever it already has set.

## Test results (local, stand-in model and email)

| Check | Result |
|---|---|
| Backend suite, SQLite | 683 passed, 1 skipped (PostgreSQL only) |
| Backend suite, PostgreSQL 16 | 684 passed (production and CI use 17) |
| `mobile_studio.py`, `mobile_pair.py`, and the interrupted date at 320 px | Pass |
| TypeScript and Vite build | Pass on Node 22 (the container pins 24) |

Python 3.13 was used; the container pins 3.12. Two tests in `test_search_invites.py` left a database session open, which could hang the PostgreSQL suite. That is fixed.

## Not tested here

Real model dialogue, Hello Minds, real email, a real moderation provider, physical phones, screen readers, hosted CI and the production host. Follow PRE_PILOT_CHECKLIST.md.
