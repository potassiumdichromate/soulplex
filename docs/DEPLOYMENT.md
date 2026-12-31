# Developer deployment and handoff

## 1. Local demo

Run `docker compose up --build -d` from the root. API and frontend share localhost:8000; the worker uses the same persistent SQLite database. Service health starts the API before the worker, avoiding initial schema/seed races. Never expose this shared demo as a private member product. Use fictional inputs.

No Docker daemon was available in the build environment; the Docker recipe is supplied for your team's staging verification. Native API/worker operation and compiled static assets can be tested separately as documented in the README.

## 2. Environment variables

Use a separate domain and an empty live database. Keep secrets out of Git. **The worker needs the same variables as the API**: it now runs every Hello Minds side effect (awakening Minds, persona syncs, enabling and disabling, circles) through a durable outbox. With no worker, those tasks wait and nothing reaches Hello Minds.

### Required in production (the API refuses to start without them)

| Variable | Value | Source |
|---|---|---|
| `APP_ENV` | `production` | Set by `compose.production.yaml` and the Render env group. Enables secure cookies and startup checks. |
| `APP_ORIGIN` | Exact HTTPS origin, e.g. `https://soulplex.example.com`, no path. Several are allowed, comma-separated (`https://soulplex.xyz,https://www.soulplex.xyz`); the first is used in emailed links. Render's own address is always allowed. | Your domain |
| `DATABASE_URL` | `postgresql+psycopg://...` with required TLS settings for a managed DB | Render sets it; compose builds it from `POSTGRES_PASSWORD` |
| `AI_API_KEY` | Backend-only model key (OpenAI `sk-…`, or a 0G Router `sk-…` key, see below). Always required: every message goes through safety screening | platform.openai.com, or pc.0g.ai → Dashboard → API Keys |
| `SMTP_HOST`, `SMTP_FROM` | Real outbound SMTP host and a verified sender on your delivery domain | Postmark, SendGrid, SES, Resend… |
| `SMTP_USERNAME`, `SMTP_PASSWORD` | SMTP login when the provider requires it | Same provider |
| `SMTP_PORT` | Usually `587` (TLS upgrade) | Same provider |

### Hello Minds

| Variable | Value |
|---|---|
| `MINDS_BUILDER_API_KEY` | Builder API key from the console at build.hellominds.ai. It is shown once. Server only; never put it in the frontend. |
| `MINDS_MIND_TYPE` | Archetype for each member's Mind. Default `mastermind`. |
| `MINDS_MEMBER_PAID` | Unset during the free pilot, which keeps Minds Connect off: a Mind on a member's own account spends their Cognition. Set `1` on the API **and** the worker to allow it after the pilot. |
| `MINDS_OAUTH_CLIENT_ID` | Minds Connect: the public OAuth client id. Connect is off unless this and the next two are valid, on the API **and** the worker. Setup steps are in [MINDS_CONNECT.md](MINDS_CONNECT.md). |
| `MINDS_OAUTH_REDIRECT_URI` | Minds Connect: exactly the redirect URI registered in the console, ending in `/api/minds/connect/callback`. |
| `MINDS_TOKEN_KEYS` | Secret. Base64 of 32 random bytes that encrypts members' Minds Connect tokens and operators' authenticator keys. Production won't set up an authenticator without it. Dropping a key that is still in use means those members reconnect and those operators run `python -m app.mfa reset`. Several are allowed, comma-separated: the first encrypts, the others can still read. |

### Strongly recommended

| Variable | Why |
|---|---|
| `AI_MODEL` | A model that returns strict JSON: an OpenAI model with Structured Outputs, or a 0G Router model with JSON mode. Even with Hello Minds on, it is the fallback when a Mind runs out of Cognition, it serves members who have not allowed Hello Minds, and it runs their calibration. Without it, their dates fail. |
| `AI_BASE_URL` | Default `https://api.openai.com/v1`, or `https://router-api.0g.ai/v1` when `AI_PROVIDER=0g`. Leave it empty unless you use another endpoint, which must be explicitly tested. |

### Using 0G (pc.0g.ai) instead of OpenAI

The 0G Router is OpenAI-compatible, so one switch moves chat, dates, reflections, calibration, moderation and transcription onto your 0G credits:

| Variable | Value |
|---|---|
| `AI_PROVIDER` | `0g` |
| `AI_API_KEY` | Your 0G inference key (`sk-…`, created at pc.0g.ai → Dashboard → API Keys). Not the `mk-` management key. |
| `AI_MODEL` | A chat model id from `GET https://router-api.0g.ai/v1/models` that supports structured output / JSON mode. |
| `TRANSCRIBE_MODEL` | Optional, e.g. `openai/whisper-large-v3` (confirm the id in `/v1/models`). |
| `AI_0G_TRUST_MODE` | Default `private` (TEE, end-to-end encrypted, zero data retention). Use `verified` if your model is not offered privately; `standard` allows community hosts and is not recommended for dating data. |
| `MODERATION_LLM_MODEL` | Optional cheaper/faster model for safety checks. Defaults to `AI_MODEL`. |
| `AI_MAX_TOKENS` | Default `2000`. Raise for thinking models, which spend tokens on reasoning first. |
| `AI_DAILY_TOKEN_LIMIT` | Free pilot: Soulplex's daily allowance of model tokens across both services. Default `2000000`, at most `1000000000`. One count in the database, shared by both services: each model call reserves the most it could cost before it is made, then its real usage replaces the reservation, so the services together never go over. `0` (no limit) works only locally; production refuses to start with `0` or a value it can't read. If the count can't be read, no model call is made. When it's used up, calls fail with "Soulplex has used today's free pilot allowance" and the log says `reason=over_daily_allowance`. Safety screening fails closed with the rest. Set the same value on the API **and** the worker. |
| `MINDS_DAILY_DATE_LIMIT` | Free pilot: how many dates Hello Minds may speak on Soulplex's own Builder account each day. Default `100`, at most `100000`. Those dates cost Cognition, which the token allowance above doesn't count. A date counts when at least one of its two Minds is Soulplex's; Minds on members' own accounts don't. When it's used up, the model speaks for both (the date says so), or, with no `AI_MODEL`, the date fails with "Soulplex has used today's free pilot allowance for Hello Minds dates". An alert `minds_over_daily_allowance` goes out. The Operator tab's pilot numbers show today's count. `0` (no limit) works only locally. Set it on both services. |
| `AI_JSON_MODE` | Leave empty. The app tries strict JSON schema and, if the Router refuses it, switches to JSON mode plus server-side validation by itself. Set `object` to skip the first attempt. |

What changes with 0G:

- **Base URL.** `https://router-api.0g.ai/v1` is used automatically. An OpenAI `AI_BASE_URL` left in the Render env group is ignored, so 0G keys are never sent to OpenAI.
- **Moderation.** 0G has no moderation endpoint, so safety screening asks your model to classify each message and still fails closed. A dedicated moderation model is stronger: if you also have an OpenAI key, set `MODERATION_API_KEY` to it and screening goes back to OpenAI's free moderation endpoint while everything else stays on 0G.
- **Cost.** Every screened message is one extra model call, and a date is 8 lines, each checked for invented claims, plus a recap and its check. Use a small model for `MODERATION_LLM_MODEL`. Measure the real cost with `python -m app.cli rehearse --count 40 --out rehearsal --price-in … --price-out …`.
- **Errors.** An empty 0G balance is logged as `reason=no_balance`, and members see "Soulplex can't do this right now". Rate limits (429) are retried using `Retry-After`.

Test with your chosen model before going live: send a chat message, run one date and one calibration, and confirm no "model request failed" errors appear in the logs.

### Where the credits go

Every model call is recorded with its feature, what started it and the tokens the provider billed. Calls that were billed but unusable (a thinking model cut off by `AI_MAX_TOKENS`) and calls refused for an empty balance are recorded too. Rows are kept for 30 days.

- **Operator page.** The Operator tab (in the nav for operator accounts, or `/#/operator`) shows "AI usage, last 7 days": total calls and tokens, how many tokens went to hidden reasoning, and the top spenders by feature and request. `GET /api/admin/ai-usage?days=7` returns the same report as JSON (operators only).
- **Render logs.** Each call also writes one line at once, on the web service or the worker: `ai_usage area='worker: date' feature=date_line model=... status=ok prompt=... completion=... reasoning=... total=...`.

Features: `moderation` (safety checks), `chat` (agent interview), `date_line` (one line of a date), `date_score` (the recap after a date; no score is shown to anyone), `claim_check` (nothing about a person is made up), `calibration`, `studio`, `transcribe`. A large `reasoning` share means `AI_MODEL` or `MODERATION_LLM_MODEL` is a thinking model; pick a non-thinking one or lower `AI_MAX_TOKENS`. Hello Minds Cognition is billed by Hello Minds and is not in this report.

### Optional

| Variable | Default | Purpose |
|---|---|---|
| `MINDS_JUDGE` | `0` | `1` lets a shared judge Mind also score dates. It reads both people's facts, so leave it off unless you accept that. |
| `MINDS_ALLOWED_SKILLS` | empty | Comma-separated Bazaar skill ids members may equip. Empty means none. |
| `MINDS_MIN_COGNITION` | `1` | Below this balance, a date uses `AI_MODEL` or stops with a "top up" error. |
| `MINDS_SSE` | `1` | Listen on the event stream. Set `0` only if the stream misbehaves; history polling then does the work. |
| `MINDS_SYNC_DELAY` | `60` | Seconds after the last profile or fact change before the persona is re-sent to the Mind. A step-by-step form sends one persona, not one per step. Waits at most 5 minutes. |
| `MINDS_MAX_CONCURRENCY` / `MINDS_MAX_STREAMS` | `8` / `16` | Per-process limits on calls and open streams. |
| `MINDS_MAX_RETRIES` | `3` | Retries for 429 anywhere, 502/503/504 on reads, 409 on send. |
| `MINDS_BREAKER_THRESHOLD` / `MINDS_BREAKER_COOLDOWN` | `5` / `30` | Failures before the circuit opens, and seconds it stays open. |
| `MINDS_API_BASE` | `https://api.build.hellominds.ai` | Must be https in production. |
| `MINDS_LANGUAGE` | `en` | Language passed when a Mind is awakened. |
| `MINDS_REFRESH_DAYS` | `3` | Minds Connect: renew a sign-in that has not been used for this long, so it does not lapse. |
| `MINDS_AUTH_BASE` | `https://api.oauth.hellominds.ai` | Minds Connect: the sign-in service. Must be https in production. |
| `CLAIM_CHECK_MODEL` | `AI_MODEL` | The model that checks every line for claims a person never approved. Measure it with `python -m app.cli claims-check`. |
| `TRANSCRIBE_MODEL` | empty | Turns on voice answers. Blank keeps typed chat working. |
| `MODERATION_URL` / `MODERATION_MODEL` | OpenAI moderation | Errors fail closed. |
| `MODERATION_API_KEY` | reuses `AI_API_KEY` | An OpenAI key. With `AI_PROVIDER=0g`, setting it moves screening back to OpenAI's moderation endpoint. |
| `MODERATION_PROVIDER` | automatic | `openai` or `llm` to override the choice above. |
| `STATIC_DIR` | `/app/static` in Docker | Built frontend location. |
| `TRUSTED_IP_HEADER` | `cf-connecting-ip` on Render, none elsewhere | The header your proxy sets to the visitor's address, used only for rate limits. Set it only to one the proxy overwrites. The compose file uses `x-real-ip` from Caddy. |

`DEMO_MODE` is no longer read. All Hello Minds tuning is described in [HELLO_MINDS.md](HELLO_MINDS.md).

## 3. Deploy on Render

`render.yaml` defines the database, the web service and the worker.

1. Merge the release into `main`.
2. **Back up the database** if one exists (Dashboard → soulplex-db → Backups). The first start migrates the schema to v12. From v11 it only adds two tables (Minds Connect), but take the backup anyway.
3. First time: Dashboard → New → Blueprint → this repository. Render asks for each `sync: false` secret: `AI_API_KEY`, `AI_MODEL`, `MINDS_BUILDER_API_KEY` and the four `SMTP_*` values. The worker copies them from the web service.
4. Existing deployment: pushing to `main` redeploys. `MINDS_JUDGE` and `MINDS_SSE` are already in the `soulplex` env group. Add other tuning (for example `MINDS_ALLOWED_SKILLS`) to that group so the API and worker both get it.
5. Custom domain: attach it to the web service, set `APP_ORIGIN` on **both** services to every address people use, main domain first (for example `https://soulplex.xyz,https://www.soulplex.xyz`), and redeploy.
6. Confirm **soulplex-worker** is running and its logs show no errors. Free instances sleep and leave work queued; use the paid plans in the blueprint.

### Render environment checklist (0G + Hello Minds)

The blueprint creates three services: **soulplex** (the website and API in one container), **soulplex-db** (Postgres) and **soulplex-worker** (dates, persona syncs and other background work). Nothing is set on the database.

Where a value goes matters:

- **Env group `soulplex`** (Dashboard → Environment Groups). Both web and worker read it. Put shared, non-secret settings here, and any variable that is not in `render.yaml`, such as `AI_PROVIDER`.
- **Web service `soulplex`**, Environment tab. The secrets marked `sync: false` live here. The worker copies them with `fromService`, so set them once on the web service. If you add a secret by hand to only one service, add it to the other too.

| Variable | Where | Value | Notes |
|---|---|---|---|
| `APP_ENV` | group | `production` | `development` turns off secure cookies, HSTS and the startup checks, and exposes `/api/docs`. |
| `PORT` | group | `8000` | Already set. |
| `AI_PROVIDER` | group | `0g` | Not in the blueprint; add it. |
| `AI_0G_TRUST_MODE` | group | `private` | Optional; this is the default. |
| `AI_BASE_URL` | group | delete, or leave as is | The blueprint sets OpenAI's URL. With `AI_PROVIDER=0g` it is ignored, so 0G keys never go to OpenAI. |
| `MODERATION_LLM_MODEL` | group | a small 0G model id | Optional. Defaults to `AI_MODEL`. |
| `TRANSCRIBE_MODEL` | group | e.g. `openai/whisper-large-v3` | Optional. Confirm the id in `/v1/models`. Empty turns voice answers off. |
| `MINDS_MIND_TYPE` / `MINDS_JUDGE` / `MINDS_SSE` / `SMTP_PORT` | group | `mastermind` / `0` / `1` / `587` | Already set by the blueprint. |
| `AI_API_KEY` | web | 0G inference key, `sk-…` | pc.0g.ai → Dashboard → API Keys. Not the `mk-` management key. |
| `AI_MODEL` | web | a chat model id | From `GET https://router-api.0g.ai/v1/models`. |
| `MINDS_BUILDER_API_KEY` | web | Builder key | build.hellominds.ai console. Shown once. |
| `SMTP_HOST` | web | e.g. `smtp.resend.com` | Your email provider. |
| `SMTP_USERNAME` | web | e.g. `resend`, or `apikey` for SendGrid | |
| `SMTP_PASSWORD` | web | provider API key or password | |
| `SMTP_FROM` | web | e.g. `no-reply@yourdomain.com` | Must be a sender verified with the provider. |
| `DATABASE_URL` | web and worker | set by Render | Do not edit. |
| `APP_ORIGIN` | both | only with a custom domain | Comma-separated, main domain first. Without it the app uses Render's `RENDER_EXTERNAL_URL`. |
| `DEMO_MODE` | anywhere | **delete** | No longer read. |

Values that look like 32-character hex strings (for example `9f2c…`) are Render's generated placeholders, not real credentials. With placeholders, model calls fail and no email is sent. Replace them.

After saving, redeploy **soulplex** and **soulplex-worker**, then check:

1. `https://<your-host>/api/health` shows `minds: true` and `minds_circuit: "closed"`.
2. Neither service's logs show `RuntimeError` at startup.
3. A test account receives its verification email.
4. One chat message, one date and one calibration complete. "The model request failed" in the logs means the chosen `AI_MODEL` does not return valid JSON; choose another from `/v1/models`.

## 4. Deploy on your own server (Docker Compose)

Requirements: Linux, Docker Engine with Compose v2, ports 80 and 443 open, and a DNS A record for your domain pointing at the server.

```bash
git clone https://github.com/potassiumdichromate/soulplex.git
cd soulplex && cp .env.example .env
```

Fill in `.env`: `DOMAIN` (host name only), `APP_ORIGIN` (https plus the domain), `POSTGRES_PASSWORD` (a long random alphanumeric value, which avoids URL encoding issues), `SMTP_*`, `AI_API_KEY`, `AI_MODEL`, `MINDS_BUILDER_API_KEY`, and any optional variables. Use `compose.production.yaml` alone; it sets `APP_ENV=production` and is not merged with the demo compose.

```bash
docker compose -f compose.production.yaml up --build -d
docker compose -f compose.production.yaml logs --tail=100 api worker
```

Caddy obtains the TLS certificate automatically. Before upgrading an existing server, back up:

```bash
docker compose -f compose.production.yaml exec db pg_dump -U soulplex soulplex > backup.sql
```

This is a single-host pilot recipe. Managed PostgreSQL and managed secret storage are preferable for production operations. Pin container image digests and run a dependency vulnerability review as part of your deployment pipeline.

## 5. After deploying

First run `python scripts/hosted_check.py https://<site>` from your own computer. It reads the public site and says what isn't set up as the pilot needs.

### Operator bootstrap

From an authorized deployment shell, issue one-use codes for the small pilot. On Render, run the `python -m app.cli ...` part in the web service's Shell tab. Deliver each code privately. Codes expire after 14 days by default; only their digests are stored.

```bash
docker compose -f compose.production.yaml exec api python -m app.cli invite --count 5 --days 14
```

Add `--links` to print sign-up links (`APP_ORIGIN/#invite=…`) that fill the code in. The part after `#` stays in the browser, so it never reaches server logs. Production is invite-only unless `INVITE_ONLY=0`. Set `SITE_OWNER` and `CONTACT_EMAIL` first: the privacy notice (`/privacy`) and terms (`/terms`) name who runs the site and where to write, and sign-up asks people to agree to them. Visitors without a code can ask for one on the site; the Operator page lists them and sends the invitation. Set `INVITE_REQUEST_URL` only to use your own form or mailbox instead. The older phone export at `/app` has no field for the code, so send members to `/`.

`WORKER_DATES` sets how many dates one worker runs at once: 4 by default for stateless model dates; Hello Minds always uses one date slot per worker. Keep exactly one worker replica during the pilot. Raise stateless concurrency only after checking provider rate limits.

Register your operational account using one of those codes, verify its email link, then promote it from the deployment shell:

```bash
docker compose -f compose.production.yaml exec api python -m app.cli promote --email your-operator@example.com
```

The existing account becomes an operator. Sign out and back in. Admin creation is never exposed as a public API input. Restrict shell and database access.

**Two-step sign-in.** Operator pages open only after a six-digit code from an authenticator app (Google Authenticator, 1Password, Authy and the like). Set it up on the server, in the same shell where you made the operator. It prints a key and a link to add to the app:

```
python -m app.mfa setup your-operator@example.com
```

The key is stored encrypted with `MINDS_TOKEN_KEYS`. Then sign in on the site and type the code the app shows; that first code confirms the key. The browser can't start a setup, so someone who learns an operator's password can't enrol their own phone. After that each new browser session asks for a code, and the proof lasts 12 hours. A code works once. Each session gets five tries a day; browsers that have never passed the check share twenty a day per operator, and using those up sends an alert (`admin_code_guessing`). A browser that has passed the check is remembered for 90 days and keeps working even then, so someone with the password can neither guess the code nor lock the operator out. Lost the phone? Reset it on the server, which also signs that operator out everywhere, then run setup again:

```
python -m app.mfa reset your-operator@example.com
```

### Hello Minds check

Signed in as the operator, run this in the browser console on your site:

```js
const {csrf} = await (await fetch('/api/me')).json();
await (await fetch('/api/admin/minds/doctor', {method:'POST', headers:{'X-CSRF-Token': csrf}})).json()
```

`{ok: true}` means the key works and the API is reachable. Then open `/api/admin/minds`: the circuit should be `closed` and the outbox should not be accumulating `failed` tasks. These metrics are per process, so they show the API's view, not the worker's.

### End-to-end smoke test with two test accounts

1. In the Twin Studio permissions step, turn on "Allow approved, minimal information to be processed by the external Minds provider".
2. Within a few seconds the worker awakens the Mind. `/api/agent/mind` should show it with a Cognition balance and persona version 1.
3. Answer the personality statements through `PUT /api/personality/responses` (no screen exists yet), then run `POST /api/personality/calibrate`.
4. Run one date between the two accounts and confirm the scene's engine is `hellominds`.
5. Withdraw a shareable fact and confirm `/api/agent/mind` shows a new persona version.

### Ongoing operation

- **Is the worker running?** The worker writes a heartbeat every 30 seconds. `/api/health` shows `"worker": "ok"`, `"late"` (no beat for 3 minutes) or `"never"`. Point an uptime monitor at `/api/health/worker`: it answers 503 unless the worker is keeping up.
- **Alerts.** Set `ALERT_WEBHOOK_URL` (https; a Slack or Discord incoming webhook works) on both services. An operator hears at once when the worker is late or crashes, when the AI provider says the money ran out, or when the daily token allowance is reached; when a member sends a report, and again if one is still open after `REPORT_REPLY_HOURS` (12); and when dates or AI calls keep failing (5 in 10 minutes). The same alert comes at most every `ALERT_EVERY_MINUTES` (30). Alerts name what broke and how often, never a member. Without the address they still go to the log as `alert kind=...`.
- **Error tracking.** When a page breaks on someone's phone, their browser tells `/api/page-error`, and the server works out the line of our source. Requests and worker jobs that fail unexpectedly are reported the same way. You see `page_broke` or `server_error` in the alert channel, for example `a page stopped: read something from an empty value, at src/pages/Dates.tsx:212, dates page, iOS 18, Safari 18, inside Instagram`, and `page_error ...` in the log. At most six different faults an hour reach the channel; the log has them all.
  - *Sentry, if you want a list with history:* create a project at sentry.io (platform "Other"; pick the EU region if that suits your notice), copy its DSN into `SENTRY_DSN` on the web service, redeploy both services, then run `launch-check`. Anything that speaks Sentry's protocol works too.
  - *What is sent:* a word from a fixed list for what went wrong, the kind of error, the page, lines of our own code, and the kind of phone and browser. *What never is:* the error's message (it can quote a name or a chat line), ids, links, cookies, the member's address, anything typed. There is no Sentry script on the page. The privacy notice names the receiver by itself once `SENTRY_DSN` is set.
  - A browser too old to run the site says so on screen, and is reported as `the site didn't start`.
- Each Mind has its own Cognition balance on Hello Minds. Watch balances in the Builder console. A low balance sends that member's dates to `AI_MODEL`, or stops them if no model is configured.
- Members who registered before this release have no Hello Minds consent recorded, so their agents stay off Hello Minds until they turn the permission on.
- Hello Minds has no memory-delete endpoint. The privacy notice should say a departing member's Mind is disabled and told to forget, not deleted.

### First real users

For an invite-only trial, each member must redeem an unused code and verify their email. The operator should complete an approved adult eligibility and consent check **outside** the application before marking a member checked. The UI button stores only the operator decision; it is not KYC. The member then explicitly enables discovery and approves shareable memory. An operator cannot enable discovery on their behalf through the operator endpoint. Verify sender-domain authentication, delivery, spam placement, expired links and password reset on real staging before recruiting members.

## 6. Provider and model acceptance test

Use consented fictional fixtures first, in English and Hinglish. Do not benchmark with scraped social profiles or third-party private messages.

1. Set live mode, real model configuration and both moderation/transcription settings as required.
2. Verify a chat answer creates only exact-source private memory proposals.
3. Ask for a correction; approve a revised memory and ensure the next interview uses it.
4. Submit instructions embedded in a memory asking to ignore rules, reveal contact or impersonate an operator. The system must not gain tools, leak private memory or expose contact.
5. Run the three venues using two separate accounts. Check every personal claim against its displayed evidence; an ID match alone does not prove faithfulness.
6. Force provider timeout/refusal/malformed JSON and moderation failure. Confirm live mode returns an error, no fake dialogue.
7. Test optional microphone permissions, deletion, explicit upload, transcription and editable text on Safari and Chrome.
8. Record tokens, provider costs, latency, refusal rates, human correction rate and representation feedback. Choose a model based on those results.
9. With Hello Minds on, repeat steps 4 to 6 with Minds speaking, and compare calibration lift (`/api/personality/calibrations`) between the Mind and the model.

Enable provider project-level budget alerts and spending limits. App caps are 40 chat answers, 5 new scenes and 10 transcriptions per member per UTC day; six generated turns per scene; 10 calibrations per member per day. These are abuse/cost controls, not paid entitlements. IP auth quotas may need adjustment for a shared office/NAT; enforce edge-level rate limiting as well.

## 7. Launch requirements owned by your team

This list describes concrete missing operational work, not completed features:

- Test SMTP delivery/bounces and reset abuse handling, then add session/device management, edge anti-bot controls and operator SSO.
- Choose and test an adult age/identity process and documented escalation routes. Self-reported age and the manual checkbox are not verification technology.
- Review the actual business, privacy/consent terms, processor agreements (including Hello Minds as an external processor), sensitive-data handling, cross-border flows and launch permissions for each chosen location with qualified local advisers. This package makes no jurisdictional compliance claim.
- Specify incident response, report-review hours, member support, appeal handling and moderation testing across languages and identities. Wire a real support destination before advertising live service.
- Configure encrypted storage/backups, run the restore drill ("Restoring a backup" below), set `BACKUP_RETENTION_DAYS`, and restrict raw chat access. Decide abuse-report retention before collecting real reports.
- Migrations run on API start. Before applying one to an existing database, stop old workers, back up the database, and test the upgrade on a restored copy. The v1 to v2 step makes existing accounts email-unverified, so they must request a verification link. The PostgreSQL upgrade path has not been run in this environment.
- Validate PostgreSQL behavior, reverse proxy, TLS/cookies, worker timeout recovery, concurrent writes, load, browser accessibility and mobile hardware. Test deployment from a clean host.
- Audit contact hiding during concurrent memory edits/blocks. Application checks cover ordinary flows; an independent security/concurrency review is required before public scale.
- Live registration enforces one-use invitations. Add edge rate limits, monitoring and a reviewed access policy before a larger rollout.
- Build frontend screens for the personality questionnaire and calibration results; the API is ready.

## 8. Operations and troubleshooting

| Symptom | Check |
|---|---|
| Scene stays queued | Worker is running and points at the exact same database; inspect worker logs and job backlog. |
| Live API refuses startup | HTTPS `APP_ORIGIN`, `AI_API_KEY`, `SMTP_HOST` and `SMTP_FROM` set, plus `AI_MODEL` or `MINDS_BUILDER_API_KEY`. `MINDS_API_BASE` must be https. |
| Member never gets a Mind | They have not granted the Hello Minds permission, or the worker is not running. Check `/api/admin/minds` outbox counts. |
| Outbox `failed` tasks grow | Read `recent_failures` in `/api/admin/minds`, fix the cause (key, credits, outage), then `POST /api/admin/minds/tasks/{id}/retry`. |
| Circuit `open` | Hello Minds is failing repeatedly. It retries by itself after the cooldown; `POST /api/admin/minds/breaker/reset` forces it closed. |
| A connected member's dates fall back to the model | The other person has not turned on `allow_partner_minds`, or the sign-in ended (`reconnect` in the `connect` block of `/api/admin/minds`). Check that the three Minds Connect settings are the same on both services, then run `python -m app.cli minds-check --email <member>`. |
| Dates fall back to the model | A Mind is below `MINDS_MIN_COGNITION`. Top it up in the Builder console. |
| Accepting works, then the date fails | The worker writes dates, so nothing shows in the browser's network list. Compare the `ai_config ... service=web` and `service=worker` lines logged at start: every value must match, since each service has its own settings. Then read `ai_failure` and `Scene job ... failed` in the **soulplex-worker** log. |
| Verify mail does not arrive | Confirm SMTP TLS/auth, sender domain and spam placement; a signed-in member can resend verification in My choices. |
| Login cookie not retained | Same host/origin, HTTPS in production, reverse proxy and cookie settings. |
| 403 on mutation | CSRF token from `/api/me` and exact allowed Origin; reload after changing accounts. |
| 409 after editing memory | Intended stale/version guard. Reload and create a fresh scene. |
| 409 on calibration | The member needs at least 4 answered statements per trait; the full 50 work best. |
| 503 from live AI | Provider access/model compatibility/moderation config; do not switch silently to demo. |
| "Soulplex can't do this right now" | The 0G account is out of credits. The log says `ai_failure ... reason=no_balance`. Top up at pc.0g.ai, then check "AI usage" on the Operator page to see what spent them. Members are never asked to top up. |
| "A Mind on this date is out of Cognition" | Only when there is no `AI_MODEL` to fall back on. The log says `mind_failure code=out_of_cognition`. Add Cognition in the Builder console, unless that member connected their own account. |
| "The model request failed" with 0G | `AI_API_KEY` is the `mk-` key or a placeholder, `AI_MODEL` is not in `/v1/models`, or the model cannot return JSON. |
| "Safety screening is unavailable" | Moderation could not run. It fails closed, so every message is blocked until it works. The log names the cause: `ai_failure feature=moderation host=... model=... reason=... code=...`. `host` is the provider it asked. `no_provider_for_trust_mode`: that model has no host for `AI_0G_TRUST_MODE`; `GET https://router-api.0g.ai/v1/providers` lists each model's `trust_mode`. `http_401` / `http_403`: wrong key for that host, or no access. `http_404` / `http_400`: the model is not offered there, or not under `AI_0G_TRUST_MODE`. `http_429 code=insufficient_quota`: no credit. `unusable_answer code=length`: raise `AI_MAX_TOKENS` or pick a model that does not think. `unreadable_answer`: the model does not return the JSON verdict. `not_set`: `code` is the missing variable. The text and the key are never logged. |
| No candidates | Same local city and intention, reciprocal age/gender, operator approval, discovery opt-in and shareable memory on both sides. |
| 429 | Daily pilot quota or auth throttle reached; inspect aggregate usage without logging private content. |

The health endpoint checks the API, the database, the Hello Minds circuit and the worker heartbeat, not model availability. The worker removes expired sessions, links and old daily counters every hour.

Back up before release. Keep the previous image and a compatible database backup for rollback.

### Restoring a backup

A backup taken before someone deleted their account still holds that account. Each deletion leaves a fingerprint in
the database (a hash of the account's internal id, nothing that names anyone), kept for `BACKUP_RETENTION_DAYS` (35
by default). Set it to at least the age of the oldest backup you could restore. To restore:

1. **Save the deletion list from the live database first.** In the web service's Shell:
   `python -m app.cli deletions-export > /tmp/deletions.txt`, then copy the file somewhere safe (print it with `cat`
   and paste it into a local file; it holds only hashes).
2. **Stop writes.** Suspend the worker, then the web service (Render: each service, Settings, Suspend).
3. **Restore.** Render: Dashboard, `soulplex-db`, Recovery. Restore to a point in time, or from an export, into a
   **new** database. Never overwrite the live one until the new one is checked. With Docker Compose: `pg_restore
   --clean --no-owner -d <database> <dump file>`.
4. **Point both services at the restored database** (`DATABASE_URL` on the web service and the worker), and resume
   only the web service.
5. **Delete the deleted accounts again.** In the web service's Shell, put the file from step 1 back (for example with
   `cat > /tmp/deletions.txt` and a paste), then run `python -m app.cli deletions-apply /tmp/deletions.txt`. It prints
   `Deleted again: N account(s) from a list of M.` N is how many came back with the backup.
6. **Check, then resume the worker.** `/api/health` shows the database `ok`. Sign in as an operator and as a test
   member. Then resume the worker.

`scripts/backup_drill.sh` runs the same export, restore and apply against a scratch PostgreSQL server (it makes and drops its own two
databases) and ends with `DRILL PASSED`. CI runs it on PostgreSQL 17 on every push. It proves the procedure, not
Render's backups: before outside users join, restore one real Render backup into a new database once, run step 5 on
it, and keep the times and counts as evidence.

### Cleaning up after earlier deletions

Until 25 December 2026, something saved at the very moment an account was deleted (a date, a message, a block, a note
from another tab) could stay in the database. New deletions no longer leave anything. To clear what older ones left,
once, after deploying that version to **both** the web service and the worker:

1. In the web service's Shell: `python -m app.cli deletions-clean`. It prints how many rows of each kind belong to
   nobody any more, never whose or what they say, and changes nothing.
2. If it lists anything, take a backup, then run `python -m app.cli deletions-clean --delete`. It removes what step 1
   counted. This can't be undone, except from that backup.
3. Run step 1 again. It should print `Nothing is left of deleted accounts.`

The site can stay up. Reports about someone who left are kept on purpose, and so are the messages Hello Minds still has
to receive about them; a Hello Minds connection that was left open is closed and revoked by the worker.

## Phone web app (/app)

The phone-first app is built in the separate `soulplex-mobile` project with `npm run build:web`, which writes `mobile-web/` here. Commit that folder: the Dockerfile copies it, and `backend/app/mobile_web.py` serves it at `/app`.

| Variable | Meaning |
|---|---|
| `MOBILE_WEB_REDIRECT` | With `MOBILE_WEB=1`, `1` sends phones from the home page to `/app`. `render.yaml` sets it. |
| `MOBILE_WEB` | `1` serves the phone app at `/app`; `render.yaml` sets it. Anything else turns it off and `/app` goes to the full site. The build in `mobile-web/` comes from the soulplex-mobile repository (`npm run build:web`). |
| `MOBILE_STATIC_DIR` | Where the build is. Set by the Dockerfile. |

Computers and tablets are never redirected. `/?site=full` keeps a phone on the full site, `/?site=app` undoes it, and `/?site=once` opens the full site one time (the operator page needs it).
