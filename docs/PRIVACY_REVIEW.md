# Privacy review — December 2026 beta

This is an engineering review of what Soulplex holds about a person, why, who else sees it, how long it stays, and how
a member gets it back or has it removed. It was written from the code in this repository on 2026-12-08. It is not
legal advice and makes no claim of compliance in any country: section 7 lists what a qualified adviser still has
to sign off before outside users are invited.

## 1. What is held

| Data | Where (table) | Why | Who can see it |
|---|---|---|---|
| Email, password hash, name, age, gender, city, intention, profile answers, face (photo or illustration) | `users` | Account, matching, the profile shown after both people agree to share | The member. Another member sees the limited profile only after **both** chose to share. Operators. |
| Sign-in sessions, email and reset links | `sessions`, `auth_tokens` | Staying signed in, verifying email, resetting a password | Nobody; stored as hashes and dropped when they expire (sessions after 7 days) |
| Memories (facts the member wrote or approved for their twin) | `memories` | What the twin knows and says on dates | The member. Only memories marked shareable reach a date. |
| Studio answers, personality answers and scores, calibration runs | `studio_answers`, `personality_*`, `calibrations`, `twin_calibrations` | Building and checking the twin | The member and operators |
| Dates (scenes), each side's choice, the lines the twins spoke | `scenes`, `participations` | The date itself and the decision after it | The two people on the date |
| Requests for an invitation | `invite_requests` | Sending the invitation they asked for. An email address and nothing else, kept until they join or for 180 days | Operators, masked |
| Direct messages after a match | `direct_messages` | Chat between two people who both said yes | The two people. Operators only through a report. |
| Private chat with one's own twin | `messages` | The member talking to their twin | The member |
| Blocks and reports | `blocks`, `reports` | Safety | The member who made them, operators. A report shows operators the names and email addresses of the two people in it, so the team can act and reply; the member list shows only a masked address |
| Consent records | `consents` | Proof of what was agreed, and when | The member, operators |
| Hello Minds link and Connect sign-in (tokens encrypted) | `mind_links`, `mind_connections`, `mind_oauth_flows`, `mind_tasks` | The member's Mind, if they allowed it | Nobody reads the tokens; they are sealed with `MINDS_TOKEN_KEYS` |
| Product events (no message text) | `events` | Pilot numbers on the Operator page | Operators |
| AI usage counts (feature, model, tokens; no text) | `ai_usage` | Spending limits | Operators |
| Daily counters, settings, operator two-step keys (encrypted), deletion fingerprints | `quotas`, `settings` | Limits, configuration, keeping deletions deleted after a restore | Operators |

Before both people share, the other person sees only the twin: a pseudonym such as "Twin Blue Cedar", a colour, an
illustration (a photo is never sent), the city and the intention. No name, age, gender or real face. Since this
release the twin also does not say a real name, a workplace or a social handle on a date (`ai.identifying`), and the
facts it is given name the kind of work, not the employer.

## 2. Who else processes it

| Processor | What it receives | When |
|---|---|---|
| The configured model provider (OpenAI by default, or 0G) | Memory text, date lines, chat messages for safety screening; voice notes if `TRANSCRIBE_MODEL` is set | Every date line, every message screened, every transcription |
| Hello Minds (Animoca Brands) | One compiled persona per member: their approved shareable facts. Date lines spoken by the Mind. | Only after the member granted `allow_external_minds`. With Connect, the Mind lives in the member's own Hello Minds account. |
| The email provider (SMTP) | Email address, verification and reset links | Sign-up, verification, password reset |
| Render (hosting, Oregon, USA) | Everything above, as the database and the running services | Always |
| The alert webhook, if `ALERT_WEBHOOK_URL` is set | Alert names and counts only; no names, emails or text (`alerts.py` is tested for this) | When something fails |
| Sentry (or whatever `SENTRY_DSN` points at), if set | Which page broke, the line of our own code, the kind of error, and the kind and version of phone and browser. Never an error's message, a name, an id, a link, an address or anything typed. The events are written by our server, so Sentry sees its address and not the member's (`errors.py`, tested in `test_errors.py`) | When a page, a request or the worker breaks |

## 3. How long it is kept

| Data | Kept |
|---|---|
| Account and everything in section 1 | Until the member deletes the account, then removed at once from the live database |
| Expired sessions and links | Removed by the worker's hourly clean-up |
| Daily counters | About 40 days |
| AI usage counts | 30 days |
| Finished Hello Minds tasks | 30 days |
| Reports about a member | Kept after that member deletes their account, with the reporter shown as "deleted", so a person who harmed someone can't erase the record by leaving. **The owner must still decide how long** (section 7). |
| Deletion fingerprints | `BACKUP_RETENTION_DAYS` (35 by default), then dropped |
| Database backups | As long as Render keeps them (see the recovery window in the dashboard), and any copy an operator made |

## 4. Getting it back, and removing it

* **Export.** `GET /api/export` (the download button in Settings) returns the profile, memories, dates the member took
  part in with their own contributions and decisions, their chat, and their feedback.
* **Delete.** Settings → delete account, with the password and the word DELETE. `erasure.erase` removes the account,
  memories, dates, messages, chats, studio and personality data, consents, sessions and blocks in one transaction.
  It tells the Hello Mind to forget the person and disables it. Tested in `test_closing.py`, `test_audit.py` and
  `test_backup_deletion.py`.
* **Hello Minds can't delete.** Hello Minds has no way to erase what a Mind remembers. Soulplex tells it to forget
  and switches it off. The privacy notice must say "told to forget and switched off", not "deleted". With Connect,
  the Mind is in the member's own account, which they can delete themselves.
* **Withdrawing consent** for Hello Minds (`allow_external_minds`, `allow_partner_minds`) works the same way and
  keeps the account.

## 5. Backups and deletion (fixed in this release)

**The gap:** a backup taken before someone deleted their account still holds their data, so restoring it would bring
them back.

**The fix:** every deletion now leaves a fingerprint in `settings`, the SHA-256 of the account's internal id. It names
no one and can't be turned back into an email. Around a restore:

```
python -m app.cli deletions-export > deletions.txt      # on the live database, BEFORE restoring
# restore the backup
python -m app.cli deletions-apply deletions.txt         # on the restored database
```

The second command deletes every listed account again, the same way the member's own deletion did. Fingerprints are
kept for `BACKUP_RETENTION_DAYS` (35 by default). That must be at least as long as the oldest backup anyone could
restore. The full procedure is in DEPLOYMENT.md, "Restoring a backup". A test restores an old copy of a deleted account and
checks that both commands remove it again.

## 6. A product decision: the twin looks the same to everyone

A member's twin has one pseudonym, one colour and one illustration, and every viewer sees the same ones. The id each
viewer sees is different (`seen_by`), but the name and face are not. So two members who compare screenshots can tell
they met the same twin, and a member who later shares their profile with one person is recognisable to the others
who dated their twin.

This is a choice, not a bug:

* **Keep it (current).** The twin is a consistent character, which is what people are told they are meeting.
  Recognising it across members tells them only that they met the same twin, not who is behind it.
* **Change it.** Give every viewer their own pseudonym and illustration (as is already done for the id). Nobody can
  link twins across viewers, but the twin no longer has one name, and support and reports become harder to match up.

The owner should pick one and say which in the privacy notice. No code change was made.

## 7. Still to decide or sign off (owner and advisers)

1. **Privacy notice and terms.** Since 1.3.3 the site has both, at `/privacy` and `/terms` (`backend/app/legal.py`), written
   from this document in plain language. They are drafts: have a lawyer approve the wording, add what the law requires
   (legal basis, authority to complain to, governing law) and set `SITE_OWNER` and `CONTACT_EMAIL`.
2. **Data processing agreements** with the model provider, Hello Minds, the email provider and Render.
3. **Cross-border transfers.** Data is stored in the USA (Render, Oregon). Members elsewhere need the right basis.
4. **Sensitive data.** Dating profiles reveal sexual orientation through gender preferences, which many laws treat as
   special-category data. Confirm the legal basis and the consent wording.
5. **Age.** Age is self-reported. Decide how adults-only is checked before public launch.
6. **How long reports are kept** after the reported member leaves, and who may read them.
7. **Breach response.** Who is told, within what time, and how. The alert webhook covers detection, not this.
8. **Backup retention.** Set `BACKUP_RETENTION_DAYS` to at least the longest backup kept, and run the restore drill
   in DEPLOYMENT.md once before outside users join.
