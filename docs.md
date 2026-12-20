# Soulplex: complete user experience and mobile design brief

This file describes how Soulplex works today, end to end, so that a designer or an AI design tool can produce a native mobile app (iOS and Android) from it without seeing the code.

- **Parts 1 to 8 are facts** about the product as it works today.
- **Part 9 lists what is broken or hard today**, so the mobile app does not copy it.
- **Parts 10 to 13 are proposals**: the mobile direction, screens, 3D rules and component system.
- **Part 14 has prompts to paste into ChatGPT.**

**How to use it with ChatGPT:** upload this file plus the 15 images in `docs/ux-screens/`, then paste Prompt 1 from Part 14.

**Source of truth.** Written on 30 November 2026 from the code at `origin/main` (commit `46c703c`), which matches the copy and questions on soulplex.xyz. The visitor flow and sign-up form were walked through on the live site at phone size (375 x 812). Signed-in screens were viewed in the same frontend running on fictional demo data. The seven dead ends in Part 9.1 are fixed on the branch `fix/flow-dead-ends` and described here as fixed. **Until that branch is released, soulplex.xyz still has the old behaviour.** The setup questions and server rules were read from the code and run against the real backend. No account was created on the live site.

---

## Part 1. The product in one minute

**One line:** Your AI twin goes on the first date. If it goes well, you both decide whether to meet.

**The idea:** Dating apps make people swipe and make small talk with strangers. In Soulplex you teach an AI version of yourself (your **twin**) by tapping answers. Your twin walks around a 3D world of floating islands, meets another person's twin, and has a short date there (8 messages). You replay the date like a scene in an animated film, see what you have in common, write one line in your own words, and choose "I'd like to meet" or "Not for me". Contact details unlock only when both humans say yes.

**What makes it different:**

1. The 3D world is the product. Dates physically happen at a place (a café table, a pier, a telescope), and you watch them.
2. The human does little work before the date. The twin does the small talk.
3. Consent is the spine. The twin may only say things its owner approved and marked as shareable.
4. No contact and no chat until both people accept.
5. The score is guidance. It never decides who can meet.

**Audience:** Adults 18+, currently Dubai and Delhi NCR as pilot cities, with 25 cities in 6 countries available at sign-up. Intent ranges from casual dating to marriage. The audience is largely South Asian and Arab, so modest and cultural options (hijab, turban, faith, diet, family plans) are first-class.

**Platform today:** A responsive website. There is no native app, push notifications, payments, video calls, or voice in the interface.

### Vocabulary (use these words in the app)

| Word | Meaning |
|---|---|
| **Twin** | The user's AI representative. Older screens still say "agent": always use "twin" in new designs. |
| **Archipelago / World** | The 3D world: one home island and 10 date islands. |
| **Home island** | The centre island with the pink Soul Tree, where idle twins wander. |
| **Date island** | One of 10 islands. Each hosts one kind of date. |
| **Spot** | A named place on an island (for example "Window table"). Each island has 2 or 3. |
| **Date / scene** | One conversation between two twins: 4 steps, 2 lines per step, 8 lines total. |
| **Things my twin knows** | Approved facts. Each is Private, Twin only, or Shareable. |
| **Connection score** | 0 to 100, called "resonance" in code. A conversation aid only. |
| **Your turn** | The human step after a date: write a line and decide. |
| **Mutual** | Both humans accepted. Photo and contact unlock. |
| **Essentials** | The 6-item checklist that gets a twin ready. |

---

## Part 2. The end-to-end journey

```
 DISCOVER            JOIN                 TEACH                  READY
 Landing      ->  Sign-up form   ->  Twin setup (20 steps) ->  Verify email
   |              (7 inputs)         tap-to-answer              Choose a face
   |                                                            Permissions on
   +-> Watch demo dates as a visitor (no account)               Discovery on
                                                                     |
 +-------------------------------------------------------------------+
 v
 SEND                    INVITE                   DATE                    REPLAY
 "Let my twin explore" -> Other person gets   ->  Twins walk over,   ->  Watch 8 lines
 or pick a person         an invitation           talk for 4 steps       in 3D + chat
 and a kind of date       Accept / No thanks      (runs on server)
                          (skipped if they                                  |
                           turned auto-accept on)                           v
 MEET                    MUTUAL                   DECIDE                 REFLECT
 They arrange it    <-   Both said yes:      <-  "Your turn": write  <-  What you share,
 themselves.             contact + photo          a line, choose         score, 5 dimensions,
 Feedback after.         unlock                   meet / not for me      private learnings
                                                                             |
                                                                             v
                                                                    Insights grow over time
```

**Human effort per match today:** (1) sender sends the twin, (2) receiver accepts the invitation, (3) sender reviews and accepts, (4) receiver reviews and accepts. Auto-accept is off by default, so step 2 normally applies.

### Emotional arc (what each stage should feel like)

| Stage | Feeling | Moment to design for |
|---|---|---|
| First open | Wonder | "What is this floating world?" |
| Setup | Easy, playful | "It's getting me." The twin visibly becomes me. |
| Sending the twin | Anticipation | Watching my character walk across the bridge. |
| Date running | Curiosity | "How is it going?" |
| Replay | Delight, a little suspense | Reading it line by line with both characters in view. |
| Reflection | Insight | "We both said that." |
| Your turn | Agency, safety | A clear, low-pressure choice. |
| Mutual | Joy | A big celebration, then a clear next step. |
| Pass or decline | Kindness | Nobody is humiliated. |

---

## Part 3. Every screen today, in order

Image names refer to files in `docs/ux-screens/`. Some interface text still says "agent" today. It is quoted here as "twin".

### 3.1 Loading
Logo, "Waking up the island…". Then Landing (signed out) or Home (signed in).

### 3.2 Landing (signed out) - `01-landing`
The 3D world is the backdrop, with a light pastel card on top. On a phone the card covers most of the world.

- Header: logo, "Example dates", "Sign in".
- Eyebrow: "Soulplex · Meet before you meet"
- Headline: "Your twin goes on the *first date.*"
- Text: "An AI version of you has a short, private chat with someone else's twin. If it goes well, you both decide whether to meet."
- Primary button: **Create my twin**
- Secondary link: **Watch an example date (fictional twins, no sign-up)**
- Stats: "~8 messages in a twin date", "2 min of tap-to-answer setup", "0 contact details shared until you both say yes"
- Below: How it works (3 steps: help your twin get to know you; it goes on dates; you decide to meet), Your twin learns, Trust by design (3 cards: you approve its memory; no contact until mutual yes; for adults, with email verification).

### 3.3 Sign up / sign in / reset - `02-sign-up`
A form over the landing page.

- **Sign up fields:** first name or nickname, country, city, gender ("I am": woman, man, non-binary, I describe my gender another way), email, password (12+ characters, show/hide eye), one required consent checkbox.
- Consent text: "I am 18 or older and agree to Soulplex storing my profile and the answers I approve to run the service. Matching, virtual dates, sharing and research are separate choices that all start off."
- **Sign in:** email, password, "Forgot password?".
- **Reset:** email in, link out (expires in 20 minutes), new password.
- After sign-up: account is created, a verification email is sent (link lasts 24 hours), and Twin setup opens right away. Age and who they want to meet are asked there.

### 3.4 Visitor mode (no account) - `03` to `07`
A visitor can explore the world and watch dates. On phones this is a bottom sheet under the 3D view with 3 tabs:

1. **Welcome**: "Watch a demo date. These are fictional AI twins, not real members…", Create my twin, Sign in.
2. **Islands**: grid of 10 islands. Each tile shows an emoji, name, and dots for how many spots are busy. Tapping flies the camera there and shows the island card: kind of date, description, list of spots, who is at each spot and their current step.
3. **Demo dates** (with a count): list of dates. Tapping flies to the couple, hides everyone else on that island, shows the 4-step tracker and the conversation. The newest line also floats as a speech bubble above the speaker in 3D.

World gestures: drag to orbit, pinch to zoom, tap an island or a couple. Floating controls: "Reset view" and "Hide panels" (theatre mode).

When no real dates are running, 10 fictional dates (one per island, 2 lines each) fill the world. Each row has a "Demo" badge.

### 3.5 Twin setup ("Studio")
A full-screen wizard that opens after sign-up. The twin "talks" in a speech bubble next to its avatar and the person taps. Every question has at most four answers. If "Other / Something else" is tapped, a small text box appears (up to 80 characters). A progress bar runs on top with Back and "Save and exit". The complete question bank is in Part 4.

Steps in order (20):

| # | Step | What the twin says |
|---|---|---|
| 1 | Welcome | "Hey, I'm your twin 👋 I'll go on the first dates for you, so I'd love to get to know you a little. Every question has four answers: just tap one. Takes about two minutes." |
| 2 | Age | "Quick thing first." Types their age. 18 to 100 only. |
| 3-9 | About you (7) | Gender, vibe, interests, weekend, what matters, lifestyle habits (4 on one screen), chat style |
| 10-16 | Who you're looking for (7) | Who to meet, age range and city, distance, intent, partner lifestyle (4 on one screen), what matters in a partner, first-date place |
| 17 | Preview | "Here's you, in a nutshell." Plain sentences from the answers. Untick anything wrong. Button: "This sounds like me". |
| 18 | Facts | "Who gets to see what?" Every answer gets Private / Twin only / Shareable. All start Private. |
| 19 | Permissions | "What I'm allowed to do." 7 switches, all off. |
| 20 | Ready | "That's it, we're ready! 🎉" |

### 3.6 Home / World (signed in) - `08-home-signed-in`
Full-screen 3D world. On phones a bottom sheet with 3 tabs (Your twin, Islands, Live) covers roughly the bottom half and can be folded away. A bottom navigation bar has 6 items: **World, My twin, Discover, Dates, Insights, Settings**.

"Your twin" tab contains:
- Greeting by time of day, avatar, live status: "On a date with Arjun right now", "Back from 5 dates, wandering the island", or "Wandering the island, waiting to meet someone".
- **Essentials**: "Your twin has 3 of 6 essentials" with 6 dots. The six: email verified; a face for your twin; starter questions answered; 3 things your twin knows; matching and virtual dates allowed; discovery switched on. (The screenshots show the older list of 5.)
- One primary button. If an essential is missing it is that next step ("Choose a face", "Answer a quick question"). Otherwise **Let my twin explore**.
- Invitations card when someone's twin has invited yours.
- The 4 latest dates with status.

"Islands" and "Live" are the same as in visitor mode, plus "Send my twin to this island" and your own date pinned as "your twin".

In the world, the signed-in person sees their own character, marked with a white pulsing ring, with a glowing **hologram twin** walking beside it.

### 3.7 My twin - `09-my-twin`
- Essentials checklist and "Redo the starter questions".
- Occasional optional "coach card" with one extra question (bank in Part 4).
- **Quick questions** tab: 16 questions, one at a time, four answers, previous/next arrows. A switch decides "My twin may mention this on dates" or "Private". Answering again replaces the old answer.
- **Things my twin knows** tab: cards grouped by category (Values, Lifestyle, Communication, Future, Interests, Backstory, Boundaries). Each card: text, visibility chip (tap cycles Private, Twin only, Shareable), edit, forget.
- **Review before sharing** tab (only if there are proposals): Approve (private), Approve and share, Reject.
- **Face** tab: Face studio.

### 3.8 Face studio
Two modes:
- **Illustrated**: skin tone (6), hair (Short, Long, Bun, Curly, Side part, Buzz, Wavy, Turban, Hijab), hair colour (black, brown), eyes (Round, Lashes, Smiling), brows (Soft, Bold, Raised), mouth (Smile, Grin, Calm), facial hair (None, Beard, Moustache), accessory (None, Glasses, Bindi, Earrings, Flower), avatar colour (6), **3D outfit style** (Auto or one of 15 looks). "Surprise me" randomises.
- **My photo**: pick, crop, zoom, style (Natural, Dreamy, Painted). Choose who sees the real photo: **Only mutual matches** (recommended; everyone else sees a soft-focus version) or **Everyone in discovery**. Must tick "This is a recent photo of me."

A live preview shows your avatar and "Others see this". A placeholder face is generated at sign-up from gender but does not count as a chosen face.

### 3.9 Discover - `10-discover`
"Who should your twin meet?" A vertical list of people in your city.

- Search by name, job, interests or prompts. Filters: looking for, food, kids, faith, age.
- **Your matches**: fit both ways.
- **Outside your preferences**: their preferences include you, but your age range or must-haves do not include them. Shows the reason and a "Meet anyway" button that relaxes only your own rules, once.
- People whose preferences exclude you are never shown, only counted.
- **Person card**: avatar, name, age, city, intent, "20 things their twin knows", shared-theme chips (green), vitals chips (height, job, family plans, food, drinking), one written prompt answer, "View full profile", a kind-of-date picker ("✨ Agents pick" or one of 10), and **Send on a date**. If already sent: "On a date…" or "View date".
- Locked photo note: "🔒 Photo after a mutual match".
- **Full profile** sheet: large avatar, prompts, details table, quotes "in their own words".
- Blocked state explains the missing requirement.

There are no photo carousels and no swiping today.

### 3.10 Dates list - `11-dates-list`
- Switch: My twin's dates / Watch demo dates.
- 5 stat tiles that act as filters: total, live, waiting for your words, invitations, mutual.
- Search, date-type filter, sort (newest, best connection), status tabs (All, Invitations, Live now, Your turn, Mutual, Finished).
- Row: both avatars, partner name, "invited you", date type, place and spot, time, 4-step mini progress, and one badge: Respond, Awaiting, Live, score %, Mutual, Declined, Outdated, Didn't happen. "Your turn" when a decision is due.

### 3.11 Date detail - `12`, `13`, `14`
The camera flies to the spot. On a phone the 3D view takes about the top 30% and a panel covers the rest. What shows depends on state (see Part 5):

**Invitation received:** stamp "💌 Invitation", "Arjun's twin would like to take yours to 🌅 Sunset at the Pier", description, shared themes, vitals, one prompt, full profile link, **Accept, let my twin go** / **No thanks**.

**Queued / running:** two orbiting avatars, "Your twins are walking over…" then "They're deep in conversation…".

**Completed, first view: replay.** Lines appear one by one, about 2 seconds each, with a typing indicator. Each step has a header ("Step 2 · Dreams & plans") and each line shows a mood (😌 relaxed, 💭 dreamy, 😂 laughing…). The same line floats in 3D over the speaker. A thread of light joins the two characters. "Skip to the reflection" is available. When it finishes, hearts and light particles burst, more of them for a higher score.

**Reflection** (one long scroll after the replay):
1. "Why you two might click": shared facts side by side ("yours" / "theirs"), differences ("A difference, not a flaw"), up to 3 quoted moments.
2. Score ring labelled "guidance, not a decision", with shared chips.
3. Five dimension bars with a one-line reason each: Values, Lifestyle, Communication, Future, Interests. Unknown dimensions show "-" and stay neutral.
4. "What your twin learned about Arjun", "What it noticed about you", "One thing to grow".
5. "Worth talking about in person".
6. Private note: each person sees only their own twin's reflections.

**Your turn:**
- A question tied to the date type (see Part 6).
- A text box, "Add something in your own words" (at least 5 characters to accept, up to 800). Sent to the other person, who can read it only after writing their own.
- "If it's mutual, I'd like": Video call / Public café.
- **I'd like to meet** / Save words / Not for me. If no private contact is saved yet, a field asks "How can Arjun reach you if it's mutual?" and it is needed to accept.
- "Did your twin sound like you?" Yes / Somewhat / Not like me.
- Report and Block.
- A collapsed "Every line is grounded in approved traits" list.

**Mutual:** "It's mutual! 💞", next step, the other person's contact, safety line ("Meet in public and tell a friend where you'll be"), and private feedback after meeting: We met / My twin represented me accurately / Would you like another date?

### 3.12 Insights - `15-insights`
Things your twin knows; average connection; mutual introductions; a 5-axis radar of where you may connect, with strongest areas and best date type; growth tips; what the twin discovered about others; themes you keep sharing; a bar timeline of every date; coverage by category; accuracy feedback from real meetings. Empty state: "Insights start after your twin's first date."

### 3.13 Settings
- **Profile & preferences**: name, age, country, city, gender, interested in, age range, looking for, **private contact**, discovery switch.
- **Twin Permission Center**: the 7 permission switches, Save, Withdraw consent (stops everything), Request identity check, Edit saved lifestyle profile.
- **Lifestyle profile editor** (opens from here, 8 steps): About you, What you want, First scene, Everyday life, Faith & love, Your voice (3 prompts), Your face, Must-haves. It shows live what the twin just learned.
- **Invitations**: let my twin accept invitations automatically (off by default).
- **Who can watch**: let anyone watch my twin's dates (off by default; needs both people).
- **Account**: email status, resend verification, export my data, sign out.
- **Delete account**: password plus confirmation.

### 3.14 Notifications
In-app toasts only, at most 3 stacked, that stay until swiped away. Events: invitation received, twin back from a date, mutual. Emails are sent only for verification and password reset. There is no push.

### 3.15 Operator console (staff only, not for the mobile app)
Member verification and suspension, reports, pilot metrics, AI usage.

---

## Part 4. The complete question bank

### 4.1 Setup questions

| Key | Question | Answers | Skip? |
|---|---|---|---|
| Gender | Let's start with you. I am a… | 👩 Woman / 👨 Man / 🌈 Non-binary / ✏️ I'd describe it another way | No |
| Vibe | How would your friends describe you? | 😄 Funny / 🧘 Calm / 🤗 Caring / ✏️ Something else | Yes |
| Interest | What are you into most? | 🎬 Movies and shows / ✈️ Travel / 💪 Fitness and sport / ✏️ Something else | Yes |
| Weekend | Your perfect weekend looks like… | 🍿 A cozy night in / 🎉 Out with friends / 🌿 Something outdoors / ✏️ Something else | Yes |
| Priority | What matters most to you right now? | 💼 My career / 👨‍👩‍👧 Family / ⚖️ A good balance / ✏️ Something else | Yes |
| Habits: drink | 🍷 Do you drink? | Never / Socially / Regularly / Rather not say | Yes |
| Habits: smoke | 🚬 Do you smoke? | Never / Sometimes / Yes / Rather not say | Yes |
| Habits: work out | 🏃 Do you work out? | Most days / Sometimes / Rarely / Never | Yes |
| Habits: food | 🍽️ What do you eat? | Vegetarian / Vegan / Non-veg / Other | Yes |
| Chat style | When you're chatting with someone new, you're usually… | ☀️ Warm and easy / 🎯 Direct and clear / 😜 Playful, lots of banter / ✏️ Something else | Yes |
| Seeking | Now, who would you like to meet? | 👨 Men / 👩 Women / 💫 Everyone / ✏️ Other | No |
| Ages and city | What age range feels right? | Two sliders (18 to 100), country, city | No |
| Distance | How far should I look? | 📍 Close by (10 km) / 🏙️ Anywhere in my city / 🇦🇪 Anywhere in the UAE / 🧭 Nearby cities too | No |
| Intent | What are you hoping to find? | 💞 Something serious / 💍 Long-term, with marriage in mind / 🌱 Seeing where it goes / 🤔 Still figuring it out | No |
| Partner: drink | 🍷 Their drinking | Non-drinker, please / Social drinking is fine / Doesn't matter / Other | Yes |
| Partner: smoke | 🚬 Their smoking | Non-smoker, please / Occasional is fine / Doesn't matter / Other | Yes |
| Partner: active | 🏃 Their activity | Very active / A bit active / Doesn't matter / Other | Yes |
| Partner: food | 🍽️ Their food | Vegetarian, please / Non-veg is great / Doesn't matter / Other | Yes |
| Partner value | What matters most in a partner? | 💗 Kindness / 😄 A great sense of humour / 🤝 Honesty / ✏️ Something else | Yes |
| First date | Where would you feel most yourself on a first date? | ☕ A quiet café / 🌳 A walk in the park / 🍽️ Dinner somewhere cosy / ✏️ Somewhere else | Yes |

### 4.2 Permissions (7 switches, all start off)

1. I have read how Soulplex uses my answers and can manage them later.
2. Use my approved matching preferences to find mutually eligible members. **(needed to date)**
3. Allow my twin to take part in virtual conversations within my boundaries. **(needed to date)**
4. Share only the individual facts I mark as shareable with matched twins.
5. Remember my twin's simulated experiences to improve future virtual interactions.
6. Allow approved, minimal information to be processed by the external Minds provider.
7. Use my optional feedback for product-evaluation research.

### 4.3 Quick questions (16, on My twin)

| Category | Question | Answers (4th is always Other) |
|---|---|---|
| Lifestyle | Your ideal Sunday? | A slow morning at home / Brunch with friends / Out exploring somewhere |
| Lifestyle | A typical weeknight? | Relaxing at home / At the gym / Out with friends |
| Lifestyle | Morning person or night owl? | A morning person / A night owl / Somewhere in between |
| Lifestyle | Pets? | I love dogs / I love cats / Not really a pet person |
| Interests | Your favourite way to unwind? | Movies or a series / Music / Cooking |
| Interests | Your kind of trip? | Beach and sunshine / Mountains and nature / A new city |
| Interests | Food you could eat every day? | Indian / Italian / Arabic |
| Values | You feel most respected when someone… | Is on time / Listens properly / Is honest with me |
| Values | What do you value most in a partner? | Kindness / Loyalty / A sense of humour |
| Communication | Texting style? | Quick replies / Long messages / Voice notes |
| Communication | How do you show you care? | Spending time together / Little surprises / Kind words |
| Communication | When you disagree, you… | Talk it out right away / Take a moment first / Look for a middle ground |
| Future | In a few years you'd love to be… | Settled with a family / Growing my career / Travelling more |
| Future | Where would you like to live? | Right where I am / In a bigger city / Somewhere quieter |
| Boundaries | Your pace when getting to know someone? | Take it slow / Go with the flow / Meet soon |
| Boundaries | Alone time? | I need it often / Now and then / I rarely need it |

### 4.4 Coach cards (optional, asked at the right moment)

| When | Question | Answers |
|---|---|---|
| Before an introduction | How do you like a first conversation to flow? | Light and playful / Slow and thoughtful / I'd rather just meet / Depends on the person |
| Before a date | Plans or spontaneous? | Spontaneous / Plans, please / A bit of both / Depends on the day |
| End of the replay | When the bill comes, you'd rather… | Split it / Offer to pay / Decide together / Depends on the date |
| After a date | When you disagree with someone, you usually… | Ask questions first / Say what I think / Take a moment / Look for common ground |
| My twin | Which value is most yours? | Kindness / Honesty / Family / Something else |
| My twin | How should your twin sound? | Just like me / A little warmer / Short and simple / A bit more formal |

### 4.5 Lifestyle profile (optional, deeper)
Pronouns, height, job, hometown, education, languages (up to 6), marital status, children, family plans, timeline to settle, open to moving, food, drinking, smoking, exercise, body clock, pets, religion and how important it is, love languages (up to 2), first-date scene, and up to 3 written prompts:

My perfect Sunday looks like… / The way to win me over is… / We'll get along if… / My family would describe me as… / After a disagreement, I… / Something I'm learning right now… / A green flag I look for… / In five years, I hope… / I could talk for hours about…

**Must-haves** (hard filters): doesn't smoke; doesn't drink; drinks only socially; is vegetarian; agrees with me on having children; is vegetarian, if I am; shares my religion. Someone who hasn't answered is never excluded. Caste and income are never asked for or scored.

### 4.6 Cities
UAE: Dubai, Abu Dhabi, Sharjah, Ajman, Ras Al Khaimah. India: Delhi NCR, Mumbai, Bengaluru, Hyderabad, Pune, Chennai, Kolkata, Ahmedabad. Saudi Arabia: Riyadh, Jeddah, Dammam. Qatar: Doha. UK: London, Manchester, Birmingham. USA: New York, Los Angeles, San Francisco Bay Area, Chicago, Houston.

---

## Part 5. States and rules the design must handle

### 5.1 Life of a date

```
 (send) --> INVITED --accept--> QUEUED --> RUNNING --> COMPLETED --> decisions
              |                  ^            |            |
              +--decline--> DECLINED          +--> FAILED  +--> STALE (a shared fact was withdrawn)
 (send, partner has auto-accept on) ---------^
```

| State | Sender sees | Receiver sees |
|---|---|---|
| Invited | "Invitation sent, waiting for them" | Invitation card: Accept / No thanks |
| Queued | Twins walking over | Same |
| Running | "Deep in conversation" | Same |
| Completed, undecided | Replay, then Your turn | Same |
| I accepted, they haven't | "Waiting for Arjun…" | Your turn |
| I passed | "You chose to pass" | Sees no reveal |
| Mutual | Celebration, contact, photo, feedback | Same |
| Declined | "Arjun declined this time. That's okay." | "You declined. Nothing was shared." |
| Failed | "This date didn't happen" + Try again | Same |
| Stale | "This date is out of date" + Start a fresh date | Same |

### 5.2 Who can date
All are required: verified email; a chosen face (not the placeholder); age 18+; discovery on; permission for matching and for virtual dates; same city, or both in the UAE and both open to other cities; each gender is in the other's "interested in"; compatible intent; neither blocked the other.

- Intent: marriage fits serious relationship; serious relationship fits dating; marriage and casual dating do not fit.
- Soft rules a user may waive for one person ("Meet anyway"): their own age range and must-haves.
- Discovery turns on by itself the first time a user has a verified email and a chosen face.

### 5.3 Limits
5 new dates per person per day. "Let my twin explore" sends at most 3 at once. Discover returns up to 30 matches and 30 outside preferences. Date text has no contact details: phone numbers, emails and links are rejected everywhere outside the private contact field. All free text is moderated.

### 5.4 How a date runs
The two twins alternate 8 lines, 2 per step. Each line must cite an approved, shareable fact of its owner. A twin cannot invent facts, promise anything, share contact details, or accept a date. The whole conversation is generated on the server first (it can take minutes), and the app then **replays** it. So the design must treat "date in progress" as a wait, and "replay" as the show.

### 5.5 How the score is made
A model reads the dialogue and shared facts and scores five dimensions (0 to 100, 50 is neutral). Structured answers adjust them (same family plans, same diet, same body clock, same love language, shared faith, and so on). Unknown dimensions pull the total toward 50, so thin profiles never look like perfect matches. If the model fails, a transparent keyword method is used and labelled.

### 5.6 Privacy rules (never break these in the design)
1. Every answer starts Private. **Private**: not said on dates. **Twin only**: shapes tone, never spoken. **Shareable**: may be said on dates.
2. Contact is never shown to twins and is revealed only after both accept.
3. A locked photo shows soft-focus until mutual.
4. Private reflections are visible only to their owner.
5. Must-haves and lifestyle habits are never shown on the public profile.
6. People whose preferences exclude you are never shown.
7. Visitors see a real conversation only if both people opted in. They never see scores, contacts or private reflections.
8. Fictional dates must always be labelled as demo.
9. Block, report, export, withdraw consent and delete are always reachable.

---

## Part 6. The 10 date islands (content for the 3D world)

Order is clockwise around the home island as seen in the overview, starting from the front and going left. Every date has exactly 4 steps.

| Island | Date | Colour | Characters | Spots | 4 steps (mood) |
|---|---|---|---|---|---|
| ☕ **Coffee Cove** | Coffee Date. "Easy, everyday rhythm" | `#e0576b` | Sit | Window table, Terrace table, Corner table | 🧾 Ordering (relaxed) > 💬 Small talk (warming up) > 💗 Something real (opening up) > 🗓️ Planning a Sunday (hopeful) |
| 🌳 **Willow Park** | Park Walk. "Side by side, no pressure" | `#5fbf7a` | Walk | Willow loop, Pond loop | 🚪 At the gate (curious) > 🍃 Noticing things (playful) > 🪑 Bench break (thoughtful) > 🌅 Walking back (content) |
| 📖 **Paper Isle** | Bookshop Browse. "Curiosity and learning" | `#5f7f8f` | Sit | Reading bench, Poetry nook, Window seat | 📚 Browsing shelves (curious) > 🔁 Swapping favourites (animated) > 🎓 Teach me something (engaged) > 🎁 A book for each other (warm) |
| 🧺 **Bloom Garden** | Garden Picnic. "Handling a small change" | `#ff8fb1` | Sit | Rose blanket, Pond blanket, Arch blanket | 🧺 Setting up (cheerful) > 🥪 Sharing food (relaxed) > 🌧️ Rain! Plan B (surprised) > ☂️ How we adapt (connected) |
| 🍳 **Kitchen Quay** | Cooking Class. "Teamwork in the kitchen" | `#f4a261` | Stand | Pasta station, Dumpling station | 📋 Choosing a recipe (excited) > 🔪 Dividing tasks (focused) > 🔥 Something burns (laughing) > 🍲 Tasting together (proud) |
| 🌮 **Lantern Market** | Street Food Crawl. "Adventurous and playful" | `#ffb347` | Walk | Spice lane, Sweet lane | 🏮 First stall (curious) > 🌶️ Spice challenge (playful) > 🏡 Food memories (nostalgic) > 🍨 Dessert & plans (sweet) |
| 🖼️ **Gallery Isle** | Art Gallery. "Seeing the world differently" | `#8f7bd8` | Stand | Colour wall, Portrait wall, Sculpture corner | 👀 First impressions (intrigued) > 🎨 A piece we disagree on (spirited) > ✨ What moves us (moved) > ☕ Coffee after (warm) |
| 🌅 **Sunset Pier** | Sunset at the Pier. "Big dreams, golden light" | `#ff7a59` | Stand | North pier, South pier | 🌇 Golden hour (calm) > 🧭 Dreams & plans (dreamy) > 🏠 Family & home (tender) > 🌙 Last light (hopeful) |
| 🔭 **Star Hill** | Stargazing. "Deep questions under the sky" | `#6c8cff` | Stand | Brass telescope, Silver telescope, Meteor blanket | ✨ Finding constellations (wonder) > 🌌 Big questions (reflective) > 🕯️ Fears & hopes (vulnerable) > 🌠 A wish (hopeful) |
| 🎲 **Dice Isle** | Board Game Café. "Playful competition" | `#2a9d8f` | Sit | Chess table, Card table, Puzzle table | 🎲 Choosing a game (playful) > 🏆 Friendly competition (competitive) > 🤝 Losing gracefully (good-humoured) > 🔁 Rematch? (cheeky) |

**"Your turn" question per date:**
- Coffee: You have a free Sunday afternoon together. Add one thing you would do and one detail that makes it yours.
- Park: Pick a walk you'd love to take together. Where would it end?
- Bookshop: Choose one thing you could teach each other. What would make it fun for both of you?
- Garden: Rain changed your plan. Suggest an alternative and ask your partner what they would change.
- Cooking: You're cooking dinner together. What would you make, and who does what?
- Street food: Name a street food you'd want to share, and one you'd dare the other to try.
- Gallery: Describe a piece of art, music or film that moved you, and ask what moves them.
- Sunset: Where do you see yourself in five years, and what would make that sunset perfect?
- Stars: Ask one big question you'd want to answer together under the stars.
- Games: Which game would you play together, and are you a gracious loser?

**Example date lines (from the demo data, "agent" changed to "twin", first line shortened):**
> Arjun's twin (calm): "Look at that light. I'm Arjun's twin. Arjun told me: 'I could talk for hours about light. Golden hour, street photography, why old film looks the way it does.'"
> Your twin (calm): "Lovely to meet you. I'm Maya's twin. From my side: 'My perfect Sunday looks like farmers market, a long lunch with friends, then a new book by the water.' What does Arjun need most from a partner?"

### What each island looks like
- **Home island**: largest, a glowing pink Soul Tree in the centre with falling petals, stepping-stone paths to 10 small gateways, lanterns.
- **Coffee Cove**: brick café, wooden terrace, fairy lights, striped awning, chalkboard, coffee cart, sleeping orange cat, bicycle, steam from cups.
- **Willow Park**: park gate, two gravel loops around weeping willows, benches, duck pond, kite.
- **Paper Isle**: two-storey bookshop, book trolleys, reading benches, paper birds circling.
- **Bloom Garden**: flowering arch, white picket fence, lily pond with two ducks, picnic blankets, butterflies.
- **Kitchen Quay**: open-air cooking pavilion, two stations, hanging pans, crates, barrels, bunting.
- **Lantern Market**: red gate, food stalls, rows of paper lanterns, shared table.
- **Gallery Isle**: pale stone courtyard, white pavilion, paintings with spotlights, sculptures, topiary.
- **Sunset Pier**: sandy beach, striped beach hut with surfboards, palms, umbrellas, bonfire.
- **Star Hill**: stone steps, observatory tower with an open dome and telescope, a constellation floating above, star lanterns.
- **Dice Isle**: board-game café, giant tumbling dice, giant chess corner, stacking-block tower, big meeple.

---

## Part 7. The 3D system today

### 7.1 World
- A ring of 10 small floating islands around one home island, joined by wooden rope bridges with fairy lights. Grassy tops, faceted rose-brown rock undersides, hanging vines. Some have waterfalls pouring into the clouds.
- Sky: soft lavender and pink daylight, low warm sun, hazy city skyline far away, calm lilac water, sailboats, a drifting sea of clouds, floating hearts, petals and fireflies (fewer particles in lite mode).
- Style: stylised low-poly, pastel, soft light, "soft animated film". Warm and friendly, not realistic, not anime, not chibi.
- Fog fades the distance. No day/night cycle yet.

### 7.2 Camera
| View | When | Framing |
|---|---|---|
| Landing | Signed out | Slow drifting wide shot |
| Overview | Home | Whole archipelago from above, slow auto-rotate, orbit and zoom enabled |
| Island | Island tapped | Flies in, whole island in frame |
| Spot | Date opened | Close on the couple. On walking dates the camera follows ahead of them so faces are visible and rises over obstacles |
| Calm | Other pages | Far, soft backdrop |

Moves are smooth flights, never hard cuts. The camera knows how much of the screen the sheet covers and centres its subject in the visible part.

### 7.3 Characters
- Two rigged 3D models exist today (a man in a dark shirt and a woman in a cream suit, about 13-16k triangles each, 430-520 KB), recoloured per person for skin, hair and outfit. Every men's and women's look currently falls back to one of these two models. Code-built low-poly people are the backup when a model can't load, and the hologram twin is code-built.
- Animations: idle, walking, sitting idle, sitting and talking, standing and talking. Code adds wave on greeting, nod while listening, blink, head turn to the viewer.
- 15 outfit looks are defined (only two have their own model, so most differ by colour today): Lavender Knit, Pink Cropped Jacket, Cream Suit, Lilac Hoodie Jacket, Midnight Shirt, Sheer Lilac, Teal Varsity, Black Bomber, Mint Cardigan, Butter Puffer, Rose Denim, Sky Track Jacket, Coral Overshirt, Plum Coat, Sage Hoodie.
- Your own character has a white pulsing ground ring and a glowing scan-lined **hologram twin** beside it. Everyone else has a ring in their personal hue.
- People standing in the world: up to 11 wandering on the home island (you and 10 others), and at most 2 couples drawn per island.

### 7.4 Date staging
Characters walk in from opposite sides, then sit, stand facing each other, or walk a loop side by side. They take turns talking. A **thread of light** in their two colours joins their chests. White speech bubbles float over the speaker for about 7 seconds. Hearts and particles burst at the end.

### 7.5 Performance behaviour
Three.js in the browser. A lite mode (no shadows, no glow, fewer particles) runs on small screens, slow networks and weak devices. Resolution adapts to hold frame rate. Rendering pauses when the tab is hidden and halves when the world is only a backdrop. Reduced-motion is respected. If WebGL fails, a CSS gradient is shown and every feature still works.

---

## Part 8. Visual identity today

| Token | Value |
|---|---|
| Background | `#fbf5fb` (very light pink-white) |
| Text | `#1d1430` (deep plum), 86% and 68% for secondary |
| Primary gradient | `#ffc39e` > `#ff86bb` > `#b597ff` (peach, pink, lavender), dark plum text on top |
| Accent gradient for headline words | `#e8673f` > `#d63f8a` > `#7a4fd9` |
| Accents | peach `#d9603a`, rose `#c93d83`, violet `#7448d6`, mint `#14845f`, gold `#a8700f`, danger `#d9435f` |
| Cast palette | pink `#ff7eb6`, sky `#7ec8ff`, butter `#ffd58a`, mint `#7ef0c9`, lavender `#a98bff`, cream `#f3efe6` |
| Skin tones | `#f9d9c6` `#efbf9c` `#dca37c` `#bb7f58` `#8e5c3c` `#5f3b25` |
| Cards | 90% white "frosted glass", thin plum border, radius 22, soft shadow |
| Display font | Fraunces (soft serif, italic for the key word) |
| Interface font | Manrope |
| Icons | Lucide line icons, plus emoji for dates, moods and answers |
| Logo | Two abstract people hugging, one pink-magenta, one teal, interlocked |
| Voice | Warm, plain, short. The twin speaks in first person ("I'll go on the first dates for you"). Honest: "guidance, not a decision". |

Each person also has a personal **hue** (0-359) used for their ring, glow and thread of light.

---

## Part 9. What is hard or broken today

Do not carry these into the mobile app.

### 9.1 Seven dead ends, fixed on the branch `fix/flow-dead-ends`
Each was reproduced on the backend at commit `46c703c`, then fixed with a test. Keep the new behaviour in the mobile design.

| # | What was broken | How it works now | Design for this |
|---|---|---|---|
| 1 | Finishing the starter questions left that step at 0%, so Home never offered "Let my twin explore". | Reaching the preview with the required questions answered completes the step. | The readiness meter reflects what the user just did. |
| 2 | With nothing shareable, the date was accepted and then failed. | The date happens. A twin with nothing to share only asks and reacts, and makes no personal claims. The app says it will keep things light. | Encourage choosing 3 shareable things before the first send, but don't block. |
| 3 | Matching and virtual-date permissions were required but missing from the checklist. | They are an essential, linked straight to the switches, which are marked "Needed for dates". | Ask in context, when first sending the twin. |
| 4 | Contact was needed to accept but never asked for. | It is asked inside "Your turn". | Keep it in the same sheet as the decision. |
| 5 | Any edit by either person erased earlier dates and mutual matches. | A date closes only if something it shared is withdrawn or reworded, or if someone withdraws consent, is suspended or blocked. New facts, private edits, and profile edits that still fit keep it open. | Warn before withdrawing a fact: "This closes your match with Arjun." |
| 6 | "Anywhere in the UAE" and "Nearby cities" did nothing. | Both reach the other Emirates when both people chose them. Outside the UAE they aren't offered. | "Close by (10 km)" still means the whole city: don't promise precise distance. |
| 7 | Choosing "Everyone" made Settings impossible to save. | It saves. | None. |

### 9.2 Confirmed usability problems (seen on screen)
1. **Setup is long**: 20 steps and about 20 questions, then a privacy choice for every answer, then 7 legal-sounding switches. The promise is "2 minutes".
2. **Six bottom tabs**, each opening a long scrolling panel that looks like a desktop page (`09`, `10`, `11`).
3. **The reflection is a wall**: the date page is about 4,450 px tall inside a panel about 485 px high, so "I'd like to meet" is around 9 screens down (`13`, `14`).
4. **Discover is a list of forms**: one person fills the screen, with a dropdown and no gesture.
5. **The dates list shows about 17 controls** (buttons, tiles, filters, tabs) before the first date. Rows overflow on the right (`11`).
6. **Toasts pile up over the 3D scene** during a replay and don't time out (`12`).
7. **"Hide panels" leaves an empty white sheet** over half the screen on phones (`07`).
8. **Floating buttons cover island labels**, and labels are cut off at the sides (`03`).
9. **Speech bubbles run off the screen edge** (`06`).
10. **Demo dates show the tag "Both people agreed"** although the couple is fictional (`06`).
11. **The 3D view is small and secondary**: about 45% on Home, 30% on a date.
12. **Mixed words**: "agent" and "twin" appear together.
13. A seated character sometimes slumps onto the table (`07`).

### 9.3 Missing for a mobile app
Push notifications, deep links, phone or Apple/Google sign-in, a chat screen after a mutual match (the server supports it, the app has no screen for it), voice answers (component exists, not used), real-time presence, offline states, haptics, sound, widgets, photo verification, and any reason to open the app daily. Watching a real couple's public date is effectively impossible: lines become available only when the date ends, and the date leaves the live list at that moment.

---

# PROPOSALS

Everything below is a direction for the new native app, not current behaviour.

## Part 10. Mobile direction

**Goal:** as easy as the most popular social and dating apps. A new user should understand it in 10 seconds, have a living 3D twin in 60 seconds, and send it on a date within 3 minutes.

**What to borrow (interaction ease only):**
- From camera-first social apps: the app opens straight into the living thing (here, the 3D world). Everything else is one swipe away. Full screen, almost no chrome, fast, playful.
- From modern dating apps: one person at a time, big visuals, one-thumb decisions, clear yes/no, joyful match moment, safety always in reach.

**Do not copy** any other app's logo, colours, yellow/ghost identity, icons, card layout, or wording. Soulplex must look like Soulplex.

### Principles
1. **The world is the home screen**, full-bleed. UI floats on it lightly.
2. **One screen, one decision.** One primary button, thumb height.
3. **Tap or swipe before typing.** Typing only for "in your own words".
4. **Show, don't tabulate.** Results as swipeable story cards, not dashboards.
5. **Ask for permission at the moment it makes sense**, in one plain sentence.
6. **The twin is a character.** It reacts, waves, walks, waits, celebrates. It is how the app talks.
7. **Private by default, obvious at a glance.** One lock icon system everywhere.
8. **Honest.** Guidance not verdict. Demo labelled demo. AI labelled AI.
9. **Kind.** No rejection notifications, no "X people passed on you", no pressure timers.
10. **Works one-handed, in sunlight, on a mid-range Android.**

### Information architecture: 6 tabs become 3 spaces

```
        swipe right                              swipe left
  +------------------+      +------------------+      +------------------+
  |      PEOPLE      | <--  |      WORLD       |  --> |      DATES       |
  |  one at a time   |      |  3D home screen  |      | stories + matches|
  |  3D character    |      |  twin + islands  |      | your turn, chats |
  +------------------+      +------------------+      +------------------+
                                    |
                             tap avatar (top left)
                                    v
                          MY TWIN: look, knowledge,
                          insights, privacy, settings
```

- A small floating bottom bar with 3 items: **People · World · Dates**. World is the larger centre button and shows the twin's face with a status ring.
- **My twin** opens from the avatar at top left. Insights and Settings live inside it.
- A badge on Dates means "your turn".

| Today | New home |
|---|---|
| World | World |
| My twin, Insights, Settings | My twin (avatar) |
| Discover | People |
| Dates | Dates |
| Islands and Live lists | Directly in the World (tap islands), with a pull-up tray |

---

## Part 11. Proposed screens

### A. First run
1. **Splash**: the camera falls through clouds and the islands appear. No text wall.
2. **Welcome**: full 3D world, two twins at a café table mid-date with speech bubbles. "Your twin goes on the first date." Buttons: **Create my twin**, "Watch one first", "I have an account".
3. **Watch one first**: a 20-second replay of a labelled demo date, tap to advance. Ends with "Yours could be next."

### B. Sign up (under 30 seconds)
4. Continue with Apple / Google / phone / email. (Needs backend work; email exists today.)
5. First name. 6. Birthday wheel (18+). 7. City (auto-suggested). Consent in one line with a link.

### C. Make your twin (the fun part, before questions)
8. **Pick a base**: the 3D twin stands on a small island. Swipe between ready-made looks.
9. **Customise**: 3D character on the top 60%, icon tabs below (skin, hair, face, outfit, extras). Changes apply instantly. "Surprise me" shake or dice.
10. **Optional photo**: "Only shown after you both say yes."

### D. Teach your twin (12 quick cards, about 90 seconds)
11. The twin asks, the user taps one of four big tiles and it auto-advances. The twin reacts physically to each answer (picks up a book, puts on headphones, sits with a coffee). Order: gender, seeking, vibe, interest, weekend, priority, chat style, habits (4 mini-taps on one card), intent, ages, partner value, first-date place. Skippable ones have a quiet Skip.
12. **"What may I mention?"** Show 5 to 8 plain sentences as bubbles. Tap to mark shareable. **Need at least 3** to go on dates. Everything else stays locked. This replaces the per-answer permission list.
13. **"Can I go on dates for you?"** One clear yes that turns on matching and virtual dates, with two bullets about what is never shared. Other consents live in Privacy, off, each with one sentence. Consents must stay separate and revocable.
14. **Verify email/phone** with a 6-digit code, inline.
15. **Reveal**: the twin waves from the home island. "I'm ready. Shall I go meet someone?" **Send me out**.

### E. World (home)
- Full-screen 3D. Top left: avatar with status ring. Top right: bell, theatre toggle.
- Bottom: one context pill above the bar that always shows the single most useful next action:
  - "Choose 2 more things I can mention"
  - "**Send my twin out**"
  - "On a date with Arjun at Sunset Pier · **Watch**"
  - "Back from a date! **Replay**"
  - "Leila's twin invited yours · **Open**"
- Tap an island: camera flies in and a compact card rises (name, kind of date, who's here, **Go here**).
- Tap a couple: theatre view.
- Pinch to zoom, drag to orbit, double-tap to recentre, pull up for the island grid (an accessible list alternative).

### F. People (one at a time)
- The person's **3D twin stands on their favourite island** and slowly turns. Their face card shows soft-focus photo or illustration with a lock.
- Bottom overlay: name, age, city, intent, up to 3 shared-theme chips, one quote in their words.
- Swipe up for the full profile. **Swipe right or tap "Send my twin"**; swipe left to skip. No swipe-up superlike.
- On send: pick the place with a horizontal carousel of 10 mini islands, "Let the twins pick" first. Then the twin visibly walks off across the bridge.
- "Outside your preferences" appears as a separate deck with the reason and "Meet anyway".
- Empty deck: "That's everyone for now." The twin sits on a swing and waits. Never a fake profile.

### G. Dates (inbox)
- Top: a row of round **story rings** (date replays not yet watched), like a story tray. Ring colour mixes both people's hues.
- Below, three simple groups: **Your turn**, **Matches** (chat), **On the way** (invited, walking, talking). Everything else under History.

### H. Invitation
Full-screen 3D postcard: their twin at the gate of the island, holding an envelope. "Leila's twin would like to take yours to Bloom Garden." Peek profile. **Let my twin go** / **Not this time**.

### I. Date in progress
The twins at their spot, ambient animation, 4-dot step tracker, "They're talking. I'll tell you when it's done." Leave any time, a push arrives. (The real conversation isn't available until it ends, so no fake live text.)

### J. Date replay (the signature screen)
- Full-screen 3D theatre, portrait. Both characters in the upper two thirds.
- 4 segmented bars at the top (one per step), like story progress.
- **Tap right for the next line, left for previous, hold to pause, swipe down to exit.** Auto-play optional.
- The line shows as a large caption bubble near the speaker, clamped to screen, with name and mood emoji. Camera cuts gently to whoever speaks. Thread of light brightens with mood.
- Step change: a short title card ("2 · Dreams & plans").
- Tap a line to see "Based on: 'I could talk for hours about light'".
- End: particles, then slides straight into K.

### K. Reflection as 5 story cards
1. **What you share**: 2 or 3 pairs of quotes side by side.
2. **How it went**: the five dimensions as five glowing petals around the Soul Tree, score small, "guidance, not a verdict".
3. **A difference worth talking about**.
4. **Just for you** 🔒: what your twin learned, one gentle tip.
5. **Your turn** (L). A persistent "Decide" button lets people jump here from any card.

### L. Your turn
- The question in large type. One text box, with optional voice-to-text.
- Two large choices: **I'd like to meet** and **Not for me**. Then "How?": video call or public café.
- If contact is missing, ask here in the same sheet, with a lock.
- "Did your twin sound like you?" as three faces, after the decision.
- Passing: "Okay. They won't be told why." Nothing else.

### M. Waiting and mutual
- Waiting: "Saved. If Arjun feels the same, you'll both know." No countdown.
- **Mutual**: both real-world people's twins run to each other on the home island and hug under the Soul Tree; soft photos sharpen into real photos; hearts; strong haptic. Then: **Say hi** (chat), **Plan it** (chosen next step), **Share my contact**. Safety tip one tap away.

### N. Chat after mutual
Standard chat. Both twins sit in a small 3D header strip. Starter chips from "Worth talking about in person". Report and block in the header. (Server endpoints exist.)

### O. After you meet
Gentle check-in: We met? / Did your twin represent you well? / Again?

### P. My twin
- 3D twin on top, drag to rotate. Segments: **Look · Knows · Insights · Privacy**.
- **Knows**: stack of one-tap question cards and a list of facts. Each fact has a 3-state lock: 🔒 private, 🤫 twin only, 💬 can mention.
- **Insights**: swipeable cards, with the 5-petal tree, top themes, one tip.
- **Privacy**: permission switches in plain words, who can watch, auto-accept, pause my twin, withdraw consent, export, delete.
- **Settings**: profile, preferences, must-haves, contact, notifications, accessibility, 3D quality.

### Required states for every screen
Loading (3D silhouette, not a spinner), empty, error with retry, offline, permission missing, 3D unavailable (2D illustrated fallback), reduced motion, large text, right-to-left (Arabic).

### Push notifications
"Leila's twin invited yours to Bloom Garden." / "Your twin is back from Sunset Pier. Watch the replay." / "It's mutual with Arjun 💞" / "Arjun sent you a message." / "Your twin has a quick question." Never notify about a pass or a decline by name. No sensitive text on the lock screen.

---

## Part 12. 3D rules for the mobile design

1. **3D is on screen in every core moment**: welcome, make my twin, world, people, invitation, replay, mutual. It is a small header or still image in chat, settings and forms.
2. **Portrait first.** Compose every scene for 9:19.5, subject in the upper 60%, controls in the lower 40%.
3. **Safe areas.** No label, bubble or face under the notch, the context pill or the bottom bar. Bubbles clamp to the screen with 16 pt margins.
4. **One camera move per action**, 600 to 900 ms, ease in-out. Interruptible. Reduced motion uses a cross-fade.
5. **Faces are readable.** Characters at least 35% of screen height in replay and People.
6. **Diegetic UI first**: gateways, envelopes, lanterns and the Soul Tree carry meaning before boxes do.
7. **Every 3D action has a plain 2D equivalent** (list, button) for screen readers and slow phones.
8. **Budget (targets to validate):** 60 fps on recent phones, 30 fps minimum on mid-range Android; under 20k triangles per character; at most 2 full characters in close-ups, 12 in overview; textures 1024 px or smaller; first 3D frame within 2 seconds with a still image before it; pause rendering when hidden.
9. **Assets can be reused**: the GLB characters are standard glTF. The islands are built in code in Three.js and would be exported to glTF or rebuilt.
10. **Engine options for developers:** React Native or Expo with a three.js/WebGL layer (closest to today's code), React Native with Filament, or Unity as a library. Designs must not depend on one.
11. **Light tells time**: morning pink, golden hour, starry night, matched to the user's clock. Each island keeps its own mood.
12. **Sound and haptics**: soft ambient per island, off by default. Light tap on answer, medium on send, strong on mutual.

---

## Part 13. Design system for mobile

- **Type:** Fraunces for big emotional lines (28 to 36), Manrope for everything else (17 body, 15 secondary, 13 minimum). Support Dynamic Type.
- **Colour:** tokens from Part 8. Gradient only on the single primary action. Add a night theme for evening worlds: deep plum `#120c28`, same accents.
- **Spacing:** 4 pt grid, 16 pt screen margin. **Radius:** 24 cards, 28 sheets, full pill for buttons. **Touch:** 48 pt minimum, primary button 56 pt.
- **Surfaces over 3D:** frosted white at 85 to 92% so text keeps 4.5:1 contrast. Never text directly on the world without a scrim.
- **Motion:** springy and soft, 200 to 300 ms UI, 600 to 900 ms camera.

**Components:** twin avatar with status ring (idle, walking, on a date, back, needs you), context pill, 2 x 2 answer tiles, person stage, island carousel card, invitation postcard, story ring, step bar (4 segments), speech bubble, mood tag, theme chip, 3-state lock, 5-petal resonance flower, quote pair card, decision bar, mutual celebration, demo badge, safety sheet, permission sheet.

**Copy style:** short, warm, first person from the twin. "I'm back! Want to see how it went?" Avoid: "agent", "resonance", "eligible", "scene", "representation", "episode memory".

**Success measures:** twin created in under 60 s; setup finished by 80% of starters; first date sent within 3 minutes; replay completion over 70%; decision made within 24 hours; zero dates failing for missing shareable facts.

---

## Part 14. Prompts for ChatGPT

### Prompt 1: understand and plan (paste first, with this file and the screenshots)

```
You are a senior mobile product designer and 3D interaction designer.

I uploaded docs.md (a full description of my product, Soulplex) and 15 screenshots of the
current website at phone size. Read all of it first.

Design a native mobile app for iOS and Android. It must feel as effortless as the most
popular social and dating apps: opens straight into the experience, one decision per
screen, one-thumb gestures, almost no reading. The difference is that the whole app lives
in a 3D world of floating islands, where AI twins go on dates that users watch.

Rules:
- Parts 1-8 are facts. Part 5 rules (states, consent, privacy) must never be broken.
- Part 9 lists current problems. Solve them; don't copy them.
- Parts 10-13 are my starting direction. Improve on them where you can justify it.
- Keep the Soulplex identity in Part 8. Don't imitate any other app's branding or layout.
- Use the word "twin", never "agent".
- Where a design needs a backend change, mark it [BACKEND].

First give me, in this order:
1. A one-paragraph product vision for mobile.
2. The navigation map.
3. A numbered list of every screen with its purpose, its one primary action, what the 3D
   scene shows, its gestures, and its empty / loading / error states.
4. The first 3 minutes of a new user, second by second.
5. Three risks in this design and how you'd test them.
Then wait for my feedback before drawing anything.
```

### Prompt 2: generate screen images (one at a time, after Prompt 1)

```
Create a high-fidelity mobile UI image, portrait 9:19.5, one phone screen, no hand, no
device mockup around it, no extra text.

Screen: [NAME FROM THE LIST, e.g. "J. Date replay"]
Moment: [e.g. "Step 2 of 4 at Sunset Pier, Arjun's twin is speaking"]

World: stylised low-poly 3D, soft animated-film look, pastel lavender-pink sky, floating
grassy islands with rose-brown rock undersides, rope bridges with fairy lights, drifting
clouds, gentle warm sunlight. Characters: friendly stylised adults aged 25-35, South Asian
and Arab, large expressive eyes, modern casual clothes, original designs, no real people.

UI: Soulplex identity. Frosted white surfaces, deep plum text #1d1430, one primary button
with the peach-pink-lavender gradient (#ffc39e, #ff86bb, #b597ff), Fraunces serif for the
one emotional line, Manrope for the rest, rounded 24-28 corners, generous space.
3D fills the screen; UI floats in the lower 40%. Respect notch and home indicator.

Text on screen, exactly:
[PASTE THE FEW LINES OF COPY]

Keep the same characters, island and style in every later image.
```

**Suggested order for images:** Welcome > Make my twin > Question card > "What may I mention?" > World with twin idle > World with twin on a date > People > Pick an island > Invitation > Date replay > Reflection card "What you share" > Reflection flower > Your turn > Mutual > Dates inbox > Chat > My twin.

### Prompt 3: clickable prototype

```
Build a single-file HTML prototype of the approved screens, sized 390 x 844, using
three.js for the world. Include: World home with orbit, pinch and tap-to-fly islands;
People with swipe; send-a-twin flow; Date replay with tap-to-advance and 4 progress bars;
Reflection story cards; Your turn; Mutual celebration. Use the demo text in docs.md.
Simple low-poly placeholder islands and capsule characters are fine, but camera moves,
gestures, timing, safe areas and copy must be final quality. Label all people as demo.
Respect prefers-reduced-motion and give every 3D action a button alternative.
```

### Prompt 4: developer handoff

```
Turn the approved design into a handoff: component list with props and states, design
tokens as JSON, navigation routes and deep links, a 3D scene table (scene, camera,
characters, animations, triggers, triangle budget), an API mapping to the endpoints in
Part 15, every [BACKEND] change needed, accessibility notes, and analytics events.
```

---

## Part 15. Data and API reference (for developers)

**Person:** id, name, age, city, gender, seeking[], age_min, age_max, intent (relationship / marriage / dating), contact (private), discovery, email_verified, auto_accept, public_dates, hue, face, about, about_complete (0-100).

**Fact ("thing my twin knows"):** id, category, content, status (proposed / approved / rejected), visibility (private / twin / shareable), version, source.

**Person card in People:** name, age, city, intent, hue, face (may be locked), about, preview quotes, traits count, common themes[], outside reasons[].

**Date:** id, venue (island), spot, status, stale, incoming, waived, partner, created, output { dialogue[8] {speaker, text, stage 0-3, mood, fact_ids}, question, evidence[], assessment {score, confidence, dimensions[5] {name, score, note, known}, shared[], explore[], perspective {learned_about_partner[], noticed_about_you[], growth}} }, click {shared[], differences[], moments[]}, mine {contribution, decision, next_step, feedback}, other {…}, mutual, contact.

| Area | Endpoint |
|---|---|
| Account | `POST /api/auth/register`, `/login`, `/logout`, `/verify-email`, `/resend-verification`, `/request-reset`, `/reset-password`; `GET /api/me` |
| Setup | `GET /api/onboarding/schema`, `GET /api/onboarding`, `POST /api/onboarding/age`, `PUT /api/onboarding/answers/{id}`, `PUT /api/onboarding/range`, `PUT /api/onboarding/state`, `POST /api/onboarding/preview`, `POST /api/onboarding/preview/approve`, `PUT /api/onboarding/facts/{id}` |
| Permissions | `GET/PUT /api/privacy/permissions`, `POST /api/privacy/revoke`, `POST /api/twin/authorize`, `POST /api/trust/identity` |
| Profile | `PUT /api/profile`, `PUT /api/about`, `PUT /api/face`, `PUT /api/settings` |
| Twin knowledge | `GET/POST /api/memories`, `PATCH/DELETE /api/memories/{id}` |
| People | `GET /api/candidates`, `GET /api/search` |
| Dates | `POST /api/scenes`, `POST /api/agent/explore`, `GET /api/scenes`, `GET /api/dates`, `GET /api/scenes/{id}`, `POST /api/scenes/{id}/respond`, `PUT /api/scenes/{id}/participation`, `POST /api/scenes/{id}/representation`, `POST /api/scenes/{id}/feedback` |
| Chat after mutual | `GET/POST /api/scenes/{id}/messages` (no screen uses it yet) |
| World | `GET /api/island`; visitors: `GET /api/public/island`, `GET /api/public/dates/{id}` |
| Insights | `GET /api/insights` |
| Safety | `POST /api/blocks/{id}`, `POST /api/reports`, `GET /api/export`, `DELETE /api/account` |
| Server features with no screen today | `/api/chat` (free-text interview), `/api/transcribe` (voice to text), `/api/personality/*` (optional OCEAN questionnaire), `/api/calibration/*` (guess-my-answer game), `/api/agent/mind*` |

The website authenticates with a cookie plus a CSRF token and polls (dates every 9 s, or 2.5 s while one is active; islands every 4 s). A native app would need token sign-in, push, and ideally live updates [BACKEND].

## Part 16. Screenshot index (`docs/ux-screens/`)

| File | Shows | Source |
|---|---|---|
| 01-landing | Landing page | Live site |
| 02-sign-up | Sign-up form | Live site |
| 03-visitor-world | Visitor home, whole archipelago | Live site |
| 04-islands-tab | 10 islands grid | Live site |
| 05-island-close-up | Coffee Cove with a couple | Live site |
| 06-watching-a-date | Watching a demo date | Live site |
| 07-hide-panels-bug | "Hide panels" leaves a blank sheet | Live site |
| 08-home-signed-in | Home with bottom navigation | Demo data |
| 09-my-twin | My twin page | Demo data |
| 10-discover | Discover list | Demo data |
| 11-dates-list | Dates list | Demo data |
| 12-date-replay | Date replay with toasts | Demo data |
| 13-date-reflection | Score and shared chips | Demo data |
| 14-your-turn | The decision step | Demo data |
| 15-insights | Insights | Demo data |

Not captured: the Twin setup screens and Face studio. Parts 3.5, 3.8 and 4 describe them in full from the code.
