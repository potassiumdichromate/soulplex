# Safety: who does what

The app enforces consent. This page is for the parts a person has to do. Name the people before the first invitation: set `SAFETY_FIRST` and `SAFETY_BACKUP`, and the Operator page's Safety box shows them. It stays red until alerts and both names are there. Then press **Send a test alert** and check that both people saw it.

| Role | Name | Reached by |
|---|---|---|
| Reads reports, first | | |
| Reads reports, when the first is away | | |
| Decides on removals and appeals | | |

The times below are proposals for the pilot. Change them if you can't keep them; don't promise members a time you haven't staffed. Have a UAE lawyer check this page and the privacy notice before launch. It is not legal advice.

## Before approving someone

The email check proves an inbox, and the 18+ box is only their word. Approval is the real check.

1. Know who invited them, or speak to them: a short video call is enough.
2. See that they are an adult. If you look at a document, look only: don't copy, photograph or store it.
3. Check that the name and story they gave you match the account.
4. If in doubt, don't approve. If you believe someone is under 18, disable the account at once, then erase it: `python -m app.cli erase --email … --yes`.

Approve one at a time in the Operator tab. Each row shows age, a masked email and whether they confirmed 18+, to match against the person you spoke to. Keep men and women roughly balanced for who they want to meet, or some members will see nobody.

## When a report arrives

A report alerts the team at once (`member_report`) and again if any is still open after `REPORT_REPLY_HOURS` (12). The alert never says who or what. Read it in the operator console, where the longest wait is on top. It names both people and has Suspend beside it. The alert needs `ALERT_WEBHOOK_URL`; without it, it goes only to the log and nobody hears.

| What it says | Do | Within |
|---|---|---|
| Danger, threats, stalking, assault, someone under 18 | Disable the reported account first, then read on. Tell the member to call their local emergency number (999 for police in the UAE). Tell whoever decides on removals. | 1 hour of seeing it |
| Harassment, pressure for money, contact or pictures, a false identity | Disable while you look into it | 12 hours |
| Rude, uncomfortable, a bad match | Remind them they can block; talk to the other member if it repeats | 24 hours |
| The twin said something untrue or private | Stop new dates, keep the date's id, tell the developer. An invented or private detail stops the pilot until it is understood | 12 hours |

Then: write to the member who reported, say it was read and what you can tell them. Never tell the reported person who reported them. Press Resolve only when it is finished. Two reports about one person from different members: disable until reviewed.

Don't read private chats out of curiosity. Look only at what a report concerns.

## Leaving

- A member can see and undo their own blocks in Settings. What came before a block never returns: the old date, chat and profiles stay closed for both. The other person isn't told of a block or of its end.
- A member deletes their account in Settings. Their profile, answers, dates and messages go from the live database at once. Reports about them stay, for everyone else's safety.
- Backups keep a copy until they expire (`BACKUP_RETENTION_DAYS`). A restore must be followed by `deletions-apply`; see "Restoring a backup" in [DEPLOYMENT.md](DEPLOYMENT.md).
- Someone who asks by email: confirm it is their address, then have them delete it in the app, or run `python -m app.cli erase --email … --yes` within 7 days.

## Every week

- Open reports: none older than a day.
- Members waiting for approval: none longer than two days, or tell them why.
- Read ten real reviews of "Did that sound like you?" and every "No".
- Anyone with nobody to meet: invite for the gap, or tell them honestly.

## Stop inviting when

a twin states an invented fact or a private detail, a name shows before both said yes, a serious report waited past its time, or dates fail for more than an hour. Restart after the cause is known and fixed.
