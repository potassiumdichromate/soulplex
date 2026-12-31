# Free pilot v1: rules and API

The rules for the free Dubai pilot. The server enforces each one; the website and the phone app only show them.

## Rules

1. **The universe stays, but only café dates lead to a human introduction.** Coffee Date and Board Game Café (date types whose venue is `cafe`) can lead to one. Every other date type ends with the twins' conversation and a recap, and the server refuses the consent steps for it.
2. **Other members only ever see anonymous illustrated twins.** Discover, search, the island feed, the public island and watched dates never carry a name, real photo, age or gender. Nor do they carry what the twins said or any score. Before both owners share, a twin goes by a stable alias such as "Twin Cedar". Twins also speak under that alias on dates. Older dates held under real names have the other person's name replaced in the transcript.
3. **Before a twin date, both members must:** fit each other's preferences both ways, have declared that they're adults (`age_verified`), and be approved by an operator (`verified`, set in the operator dashboard). The worker checks again before a queued date runs.
4. **Owners see their twin's exact conversation and a qualitative recap.** No percentage or other number appears in a date, the date list or Insights.
5. **Consent step one:** each owner chooses **"Share my limited profile if they agree too."** Real photo, name, age, city, intention and public About details show only after both choose it. A note either of them left arrives with the profiles, never before, and never to someone who passed.
6. **Consent step two:** after seeing the profiles, each owner chooses **"Start a private chat."** The existing moderated chat opens only after both choose it. No phone number, email or social handle is ever sent in a date response; the `contact` field is gone from it.
7. **An opened chat has its own state.** A correction (a member withdraws or rewords a fact their twin shared) makes the recap outdated and cancels any step not yet complete. It never closes a chat that's already open. Blocking, withdrawing, revoking consent or a suspension closes the chat.
8. **What's seen can't be unseen.** After a withdrawal the profiles stop showing, but the other person may already have seen them. Both apps say so before step one and when withdrawing.
9. **Free for members.** Hello Minds on a member's own account (Minds Connect) spends that member's Cognition, so it is off unless an operator sets `MINDS_MEMBER_PAID=1`. Dates run on Soulplex's own model and Soulplex-funded Minds. Soulplex's AI spend stops at a daily allowance, `AI_DAILY_TOKEN_LIMIT` (default 2,000,000 tokens, counted once in the database for both services, with each call reserving its cost first; production can't turn it off), on top of each member's existing daily limits.

## API

### A date, `GET /api/scenes/{id}` (and every date response)

| Field | Meaning |
|---|---|
| `introducible` | Café date: it can lead to an introduction |
| `can_connect` | Step one can still be taken now: completed, café, not outdated, not yet revealed |
| `partner` | Before the reveal: `{id, anonymous: true, name: alias, alias, hue, face: illustrated twin, city, intent, synthetic}`. After it: `{id, anonymous: false, alias, name, age, city, intent, about, gender, face (real photo), twin (the illustration they met first), hue, synthetic}` |
| `revealed` | Both shared their limited profiles, and nobody has withdrawn since (`mutual` is the same value, kept for older clients) |
| `chat` | `"none"`: no chat possible yet. `"ready"`: profiles revealed and nobody has chosen the chat. `"waiting"`: one person chose it. `"open"`: both chose it, so messages work. `"closed"`: withdrawn, blocked, consent revoked or suspended. A closed chat never reopens |
| `mine.chat`, `other.chat` | Who has chosen "Start a private chat" (`other.chat` is shown only after the reveal) |
| `other.decision` | `"pending"` until you've made your own choice, so their answer can't sway yours |
| `stale`, `outdated` | A correction made this date's recap outdated. `output` is then empty, but an open chat carries on |
| `output.dialogue[]` | The exact conversation. `speaker` is `"Your twin"` or the partner's alias (their first name after the reveal) |
| `output.summary`, `output.assessment` | The recap in words. `assessment` has `shared`, `explore`, `dimensions[{name, note, known}]`, `perspective` (yours only) and `confidence` (`low`/`medium`/`high`). No `score` anywhere |

`contact` was removed from date responses.

### Calls

| Call | Does | Refused when |
|---|---|---|
| `PUT /api/scenes/{id}/participation` `{reviewed: true, decision: "accept" \| "pass" \| "pending", contribution?}` | Step one. `"accept"` means "Share my limited profile if they agree too". When both have accepted, the profiles are revealed | 409: not a café date, not completed, outdated, or already revealed (then use withdraw). 422: `accept` without `reviewed` |
| `POST /api/scenes/{id}/chat` `{start: true \| false}` | Step two. The chat opens when both have chosen it; `false` takes your choice back before then | 409: profiles not revealed, the date is outdated, or the chat was closed |
| `POST /api/scenes/{id}/withdraw` | Says no at any point: before the reveal it cancels it; after, the profiles stop showing and any chat closes | Never: it can always be used on your own date |
| `GET/POST /api/scenes/{id}/messages` | The private chat. Messages are screened for abuse as before; two people who opened a chat may swap numbers in it themselves | 409 unless `chat` is `"open"` |
| `POST /api/blocks/{member}` | Also closes every chat between the two | |

### Other responses

- `/api/candidates`, `/api/search`: each card is an anonymous twin (as `partner` above, plus `preview`, `traits`, `common`, `reason`). Search text matches what twins may mention, never names. "Outside" reasons no longer state a person's age.
- `/api/island`, `/api/public/island`: `live[].a` and `.b` are `{name: "Twin", hue, face}`. The face is illustrated or a cast character, never a photo, and no gender is sent. `avg_resonance` is gone.
- `/api/public/dates/{id}`: `lines` is always `[]` and `private` is `true`.
- `/api/dates`: list items carry only `output.assessment.shared`. `status=mutual` filters revealed dates and `status=chat` filters open chats. `sort=score` is ignored.
- `/api/insights`: no `score`, `average` or `dimensions`. It adds `discussed` (the parts of life the twins covered) and keeps `strengths`.
- A member who isn't approved yet gets `blocked: true` from Discover, with the reason "The Soulplex team approves each pilot member…".
- `/api/minds/connect` reports `available: false` during the pilot, and `/start` answers 503.

## Operator

- Approve a member: in the operator dashboard set them verified, or call `PATCH /api/admin/users/{id}` with `{verified: true, disabled: false}`. Their email must be verified first.
- Change the daily AI allowance with `AI_DAILY_TOKEN_LIMIT` on **both** Render services. A refused call logs `ai_failure feature=... reason=over_daily_allowance`.
- Database: schema 13. Upgrading marks dates that were already mutual as revealed; each person chooses the chat again. Rolling back to older code needs `UPDATE schema_version SET version = 12;`. The new columns are then ignored.
