# Minds Connect

A member can link their own Hello Minds account. Soulplex then awakens one new Mind on that account, only for Soulplex, and that Mind is their twin on dates, in private chat and in calibration. Members who do not connect keep a Mind on Soulplex's builder account, as before.

**Status.** Built and tested against a fake Hello Minds, on SQLite and PostgreSQL. It has never run against the real service. It is off until three settings are valid, so deploying it changes nothing by itself. The web app has its screens under Settings, Hello Minds; the phone app under My Twin, Mind.

## Set it up

### 1. Hello Minds console (build.hellominds.ai, OAuth client)

| Field | Value |
|---|---|
| Redirect URI | `https://soulplex.xyz/api/minds/connect/callback` |
| Origin | `https://soulplex.xyz` |
| Available scopes must include | `minds:awaken` `minds:enable` `minds:disable` `minds:status` `minds:cognition` `conversations:create` `messaging:send` `messaging:history` |

Both addresses must match exactly: `https`, no `www`, no slash at the end. The scope list can't be edited in the console. If one of the eight is missing, ask Hello Minds to add it: asking a member for a scope that is not on the list fails the sign-in. There is no client secret.

### 2. Render

| Variable | Where | Value |
|---|---|---|
| `MINDS_OAUTH_CLIENT_ID` | web service `soulplex` | The public client id from the console. Set it **before** the blueprint syncs, because the worker copies it. |
| `MINDS_OAUTH_REDIRECT_URI` | env group `soulplex` | `https://soulplex.xyz/api/minds/connect/callback` (already in `render.yaml`) |
| `MINDS_TOKEN_KEYS` | web service `soulplex` | 32 random bytes in base64. `render.yaml` lets Render generate it. If the services are not managed by the blueprint, make one with `python -c "import os,base64;print(base64.b64encode(os.urandom(32)).decode())"` and paste it yourself. |

**The worker needs exactly the same three values**, because it refreshes the tokens for dates. `render.yaml` copies them. If the worker's settings are kept by hand, add all three there too. Check that `APP_ORIGIN` on both services starts with `https://soulplex.xyz`.

Optional: `MINDS_REFRESH_DAYS` (default 3) is how often an unused sign-in is renewed so that it does not lapse.

### 3. Before members see the button

1. Back up the database. The first start migrates it from v11 to v12, which only adds two tables.
2. In the web service's Shell, run `python -m app.cli minds-check`. It prints the redirect URI, origin and scopes this server uses. Compare them with the console.
3. Connect one real account of your own (see "Front end" for the calls), wait for the worker, then run `python -m app.cli minds-check --email you@example.com`. It renews the sign-in from the server and reads the Mind's state.
4. Run one date with that account, then disconnect. Check at Hello Minds that the Mind is off and that Soulplex no longer has access.

Step 3 answers the first question under "Not confirmed by Hello Minds". If it fails there, leave `MINDS_OAUTH_CLIENT_ID` empty: Connect stays off and nothing else changes.

## How it works

**Sign-in.** Authorization code with PKCE (S256). `POST /api/minds/connect/start` stores a digest of a one-time state and the encrypted verifier for 10 minutes, tied to the member and to the exact session that asked. The callback needs the same session. The state is deleted before the code is spent, so it works once, and a new attempt cancels the one before it. The browser gets back one word and never sees a token or anything Hello Minds wrote.

**Tokens.** AES-256-GCM, bound to their row and field, so a copied value opens nowhere else. They are in no answer, export or log line.

**Refresh.** The access token is renewed a minute before it ends. A refresh token works once, and two services share the database, so a refresh takes a 45-second lease in the row and saves only if the row is still at the version it read. It is shielded from cancelled dates. If it is not known whether Hello Minds carried it out, it is not sent again for a minute. Only a clear "this grant is over" asks the member to sign in again; a wrong client id does not.

**Credentials.** `minds.credential_for(mind_id)` is the one place that decides. A Mind on a member's account uses that member's token or fails; it never falls back to the builder key. Hello Minds has no permission for a single Mind, so `Credential.check` refuses every call except the few that concern the Soulplex Mind.

**Circuit breakers.** Not reaching Hello Minds counts for everyone. A 5xx counts only for the credential that got it. One member holds at most two call slots.

**States of a connection.**

| State | Meaning |
|---|---|
| `pending` | Signed in. The worker is making the Mind and teaching it. An earlier Mind on Soulplex's account still speaks. |
| `active` | The member's own Mind is the twin. The earlier one was unlinked, told to forget and switched off. |
| `reconnect` | The sign-in ended. Their Mind is kept, but dates use `AI_MODEL` until they sign in again. |
| `closing` | Not usable from the moment they press Disconnect. The worker tells the Mind to forget, switches it off, revokes the sign-in and erases the tokens. Retried for up to a day. |
| `closed` | No tokens. The row only remembers which Mind was Soulplex's, so connecting the same account uses it again. |

Withdrawing the Hello Minds permission, "revoke everything" and deleting the account all disconnect. After a day the tokens are erased even if Hello Minds was never reachable. Deleting the account removes the row as well.

## Privacy

* A member's other Minds are never listed, read or used. Soulplex does not ask for their email, wallet, chat list or event stream. Replies come from polling one conversation.
* A date spoken by a Mind on someone's own account leaves the other person's lines in that account, where Soulplex can't delete them. So there is a separate permission, `allow_partner_minds`, off until chosen. Without it from the other person, `AI_MODEL` speaks for both, and the note on the date does not say whose choice it was. With it, that Mind is told "the other person" instead of their name.
* The permission is read when the date starts. Taking it back during a date does not stop that date.
* A Mind on a member's own account never joins a circle, and the shared judge Mind stays on the builder account.
* The member can change their own Mind outside Soulplex. Every line it says is still screened.
* Keep the privacy notice in step: name Hello Minds as the place a connected member's twin lives, and say that erasure there is "told to forget and switched off".

## Front end

Built in the web app: `frontend/src/minds.ts` and `frontend/src/pages/HelloMinds.tsx`. Built in the phone app (soulplex-mobile, served from `mobile-web`): `src/ui/connect.tsx`. Change the wording in both together. All calls are same-origin with the session cookie; every POST needs `X-CSRF-Token`. Show the section only when `available` is true.

`GET /api/minds/connect` returns:

| Field | Use |
|---|---|
| `available` | Connect is configured. If false, show nothing. |
| `state` | `none`, `connecting`, `connected`, `reconnect`, `disconnecting` |
| `home` | `soulplex`, `member`, or `none` (no Mind until they choose) |
| `needs_permission` | The Hello Minds permission is off. Ask for it first. |
| `can_connect`, `can_disconnect`, `can_host` | Which buttons to show |
| `problem` | `awaken_failed`, `reconnect_needed`, `not_told`, `withdrawn` or empty |
| `site` | The address connecting works on |
| `partner_minds_allowed` | The new permission's state |

| Button or screen | Show when | Call |
|---|---|---|
| **Connect my Hello Minds** | `can_connect` and `state` is `none` | `POST /api/minds/connect/start` with `{"return_to": "web"}` or `"phone"`, then `location.assign(url)` in the **same tab**. Not a popup, not a new tab, not an in-app browser. |
| **Sign in to Hello Minds again** | `can_connect` and `state` is `reconnect` | The same call |
| **Disconnect** (ask first) | `can_disconnect` | `POST /api/minds/connect/disconnect` |
| **Let Soulplex host my Mind** | `can_host` | `POST /api/minds/connect/host` |
| "Setting up your Mind…" | `state` is `connecting` | Poll the status every few seconds |
| "Disconnecting…" | `state` is `disconnecting` | Poll the status |
| Permission switch `allow_partner_minds` | In the list from `/api/onboarding/schema` (it is there only when Connect is on) | `PUT /api/privacy/permissions`. The web Settings and Studio pages list it by themselves; the phone app shows it under Privacy when the schema lists it. |

Before Connect, say: a new Mind is made on their account, it uses their Cognition, it receives their approved facts, and what it hears on dates stays in their account. Before Disconnect, say: the Mind is told to forget and switched off, but is not deleted.

Hello Minds sends the member back to `/?minds=…` or `/app/?minds=…`. Show a message and remove the word from the address:

| Word | Message |
|---|---|
| `connecting` | Connected. We're waking your Mind. |
| `denied` | You didn't allow it. Nothing changed. |
| `scopes` | Soulplex needs all of the listed permissions. Try again and allow them all. |
| `in_use` | That Hello Minds account is linked to another Soulplex member. |
| `already` | Your account is already connected. |
| `expired` | That took too long or opened in another tab. Try again. |
| `failed` | Hello Minds could not finish signing you in. Try again. |

`problem` messages: `awaken_failed`, no Mind could be made on your account, so nothing changed; `reconnect_needed`, your sign-in ended; `not_told`, Soulplex could not reach your Mind to tell it to forget, so switch it off or delete it in your account.

## Operations

* `GET /api/admin/minds` has a `connect` block: ready or why not, and how many connections are in each state. No names, ids or tokens.
* **Replace the token key:** put the new key first and keep the old one after a comma, on both services. Tokens move to the new key as they are refreshed, within `MINDS_REFRESH_DAYS`. Then remove the old one.
* **Lose the token key:** no one's sign-in can be read. Put the old value back. If it is gone, members must connect again, and the old sign-ins stay valid at Hello Minds until they expire or the member removes Soulplex there.
* **Turn it off:** empty `MINDS_OAUTH_CLIENT_ID` on both services. Connected members fall back to `AI_MODEL`. Disconnecting still erases tokens, but can't revoke them while it is empty.
* **Roll back to older code:** disconnect connected members first, let the worker finish, then `UPDATE schema_version SET version = 11;`. Older code would try their Minds with the builder key, which Hello Minds should refuse.
* A worker killed in the fraction of a second between a refresh and saving it loses that sign-in. The member is asked to sign in again.

## Not confirmed by Hello Minds

The protocol was read from the published source of `@animocabrands/minds-connect` 0.1.2, because the documentation covers only the browser library. No code was copied. The fake server in `backend/tests/minds_fake.py` enforces what that source and the docs imply, and can't prove any of these:

1. **Whether a server may refresh tokens.** Their README says to keep login and refresh in the browser, and also describes storing tokens in a back end. Dates run later in the worker, so this design needs it.
2. Whether every Builder API route used accepts a member's token. The OpenAPI file lists only `X-Api-Key`; the client library says either works.
3. Who owns a Mind awakened with a member's token, and whose Cognition it spends. Assumed: the member, for both. The owner of Soulplex reported from a live test on 2026-12-01 that the member's account pays the Cognition; Hello Minds has not documented it.
4. How long tokens last, what reusing an old refresh token does, and whether revoking one ends other sign-ins of the same member.
5. Which scope each route needs. Only `minds:list` and `messaging:send` are documented. Asking for one too few shows up as a 403.
6. The shape of error replies. Both the OAuth form and Hello Minds' own form are understood.
7. Whether the access token carries a `sub`. Without it, the same account can't be recognised, so each reconnection makes a new Mind.
