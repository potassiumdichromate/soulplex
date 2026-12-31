# Soulplex 1.2.0 • Twin Studio launch handoff

**Since 31 December 2026 phones use the phone app at /app.** `render.yaml` sets `MOBILE_WEB=1` and `MOBILE_WEB_REDIRECT=1`: a phone that opens / is taken to /app, and invitation, verification and reset links go with it. Computers and tablets stay on the full site. The files at /app are built from the separate soulplex-mobile repository. To go back, set both to 0. The rest of this page was written for 1.2.0. The desktop and mobile web experiences use the same API, cookies, accounts and consent store. No schema change or new service credential is needed. The first API startup performs a one-time data privacy update.

## Upgrade from 1.0.0 or 1.1.0

Pause the previous worker and writes. Take a recoverable backup. Start the new API before restarting a worker. A single database transaction sets approved version-one About memories previously marked shareable to private and queues a persona refresh for affected linked Minds. It sets the `about_private_defaults_111` marker. New or changed About details are private. Existing members may need to deliberately re-share a detail from My twin. An earlier exposure cannot be undone, and an upstream forget instruction does not guarantee provider deletion. Check affected users and provider sync status before opening invitations. Rollback must never silently reinstate a withdrawn permission.

Only approved, currently shareable, non-identifying facts with global permission feed anonymous search. This is a heuristic filter. Recheck workplaces, handles and suburbs manually. A mutual profile reveal is a separate permission and can include raw lifestyle profile fields. Editing an age range can narrow matching to a band, never a single age through this rule. Matching uses only full bands inside the chosen limits. The Dubai target of 26–38 contains the four full bands 26–29, 30–32, 33–35 and 36–38. A narrower edge may exclude compatible people. Matching intent and city remain visible. Enforce pilot age eligibility at operator approval. The app checks adult declaration and does not verify a government ID automatically.

## What to deploy

Keep ALLOW_PHOTO_UPLOADS=0 until the photo moderation process has been tested. This blocks new uploads and leaves existing images unchanged. Review any existing photos before opening invitations. The API defaults to uploads off in production. The Render blueprint also sets this explicitly.


1. On a clean Linux checkout verify `sha256sum -c SOURCE_MANIFEST.sha256 --quiet`. The manifest here covers the web repository including its compiled phone export. The separate mobile source is deliberately excluded. Use the existing two-repository release script only when both repositories are present.
2. Keep the previous image, a staged database backup and existing environment values. Read DEPLOYMENT.md and PILOT_V1.md. Keep live secrets outside the checkout. Set provider budgets, SMTP and allowed origins on the staging host. Run the existing Postgres and Docker CI workflow before admitting people.
3. Build with the existing Dockerfile, which runs npm ci and builds the frontend from source. Deploy API and worker from the same revision. Use the new API before serving the new frontend. The onboarding routes remain. Private replay ratings use POST /api/scenes/{sid}/representation and explicit tone changes use PUT /api/twin/voice. Existing individual question and privacy routes remain available. Avoid caching HTML, authenticated responses or user data.
4. On a fresh staging account check that / opens the full site on a computer and /app on a phone. /?site=full keeps a phone on the full site, /?site=app undoes it. Verify the health and worker endpoints, register a new adult test account and complete both flows below. Keep any personal screenshots private.
5. Roll back UI, API and worker together if consent, discovery or withdrawal fails. Keep writes paused until any partially completed user actions are understood. The database has no new tables. A rollback does not reverse consent records. Honour withdrawals.

### Staging preflight

- Verify both running services have the same version and `APP_ORIGIN`. Keep invite links pointed at `/`: phones are sent on to `/app` with their code. Check the OAuth return address against the staging host if Connect is enabled.
- Set positive values for `AI_DAILY_TOKEN_LIMIT` and `MINDS_DAILY_DATE_LIMIT` on the API and worker. Record the approved limits before L01. Confirm provider-side billing limits separately. A number of dates or tokens is not a currency limit. Record unknown charges as unknown.
- Set `BACKUP_RETENTION_DAYS` to cover the longest recoverable backup, including copies held outside Render. The value controls deletion fingerprint retention. Storage retention must also be configured at the backup provider. Use the existing restore drill on an isolated database.
- Verify delivery, moderation, adult eligibility and operator approvals. Keep the previous image available. Do not reopen discovery with older code that reads raw profile text if a rollback is needed.

## What changed for a member

Twin Studio retains the welcome, eight numbered steps and a completion screen from 1.1.0. Reflection has two views. Measure completion time with real testers before promising a duration.

- Pick age and confirm the registration details. Gender has no preselected value at signup. Matching uses city coverage, without requesting precise location.
- Try a tone and a topic. The example line is scripted and private. It costs no model call. Custom words stay out of this example.
- Keep story and lifestyle questions optional. The answer and resume point save together when you continue. An unsubmitted draft stays in the open tab. Use Save & exit before closing it.
- Correct a section directly from the reflection. Review private notes separately and clear all if preferred. Leaving a line out of this save does not remove an existing memory. Use My twin to manage existing memories.
- Review matching, virtual dates, processing and sharing individually. No permission is required to finish. Only standard details are offered for sharing in the wizard. A custom note needs a separate review in My twin. Changing a previously shared answer withdraws that detail and resets the changed answer to private. A sharing grant and changed detail scopes are committed together. A stale answer version is refused.
- Open a replay and choose **Try a reply first**. Make a comparison in private or skip it. The member can review the replay without showing answers to their match. The optional voice control is separate and reversible. It changes instructions for the next conversation. A model can miss an instruction.
- A save failure stays in the editor. The transaction for scopes and switches is separate from authorisation and the final resume marker. If a connection drops after saving, reload the person's settings before assuming that a switch was unchanged. The privacy text filter is a safeguard, not a guarantee of anonymity.

## Reproduce on disposable data

Use the pinned toolchain in the repository. Run these commands from the root with a fresh Python environment and no live credentials. Never point the tests at staging or a persistent database. Tests can recreate tables.

```bash
(cd frontend && npm ci --ignore-scripts && npm run build)
python -m pip install -r backend/requirements-dev.txt
(cd backend && python -m pytest -q)
python -m pip install playwright==1.66.1
python -m playwright install chromium
python scripts/mobile_studio.py
python scripts/mobile_pair.py
```

The mobile runner starts its own local API and disposable SQLite database. Email delivery is stubbed, credentials are fictional, and WebGL is disabled. It accepts selected widths such as `python scripts/mobile_studio.py 375 390`. Set CHROME to override the browser executable. The first anonymous request to /api/me returns an expected 401. The 375 case intentionally interrupts a request and resizes the viewport. It is not a hardware keyboard test.

## Supervised pilot decision

Use two consenting adults on an actual iPhone Safari and Android Chrome. Start from the invitation URL and try an interrupted save, back navigation, a custom answer with the keyboard open, zoom, screen reader, and a slow network. Confirm a code sent by real email. Exercise one account with all switches off. Then use two approved accounts with explicit permission. Confirm an allowed detail can appear and a private detail cannot. Complete the existing two-sided date, introduction, chat and withdrawal checks with real provider screening. Verify that revising a shared detail suppresses the old replay on both devices. Confirm that enabling previously approved details matches what the member expects. Verify worker recovery, external-provider consent, budget stops, deletion and restore procedures before broadening access.

Record aggregate counts for started, reached the voice example, review reached, completed, resumed and corrected. Do not log free text, selections, credentials or identity. Measure median time to completion and the step with the highest exit rate. Ask privately after the first replay which sentence felt unlike them. Keep the existing 14-day conversation measure alongside onboarding completion. These are suggested measurements, not reported user results.
