"""The date's director: decides what each of the eight turns is for, so two twins talk instead of interviewing.

It costs no extra model calls. It adds a short direction to each line's prompt, says which approved facts haven't come
up yet, and checks what comes back. It never writes a line itself.
"""

import re

# (what this turn is for, must it rest on one of the speaker's own facts, may it end with a question)
BEATS = [
    ("Open. Say hello through the setting, and let one of your facts show who your person is.", True, True),
    ("React to what they just said in your own words first. Then add one of your facts that connects to it.", True, False),
    ("Pick up one specific thing they said and go further with it, using a fact of yours that hasn't come up. "
     "If you ask something, make it follow from their answer.", True, True),
    ("Stay with their last point. React honestly, and play with the setting a little. No new topic, and no need for a new fact.",
     False, True),
    ("Slow down. Share the fact that says most about what matters to your person, and why it belongs in this moment.", True, False),
    ("Say honestly where your person is alike or different here, from your facts. If you differ, say so kindly and don't "
     "smooth it over. If you can't tell from the facts, say you don't know.", True, True),
    ("Bring back something they said earlier and imagine one small, ordinary moment around it. It is an idea, not a plan or a promise.",
     False, False),
    ("Close. Name one thing you'll take back to your person. Leave the decision to the two humans, and don't ask anything.", False, False),
]
STYLE = (
    "Sound like a person talking, not an interviewer or an assistant: vary how you start, use short sentences, and leave "
    "room for the other to answer. Weave a fact in rather than reciting it. Don't thank them for sharing, don't call things "
    "amazing or beautiful, don't agree just to be nice, and don't repeat a point already made. This is a first meeting: no "
    "declarations and no talk of fate or a future together."
)
# Said on a first date between twins, any of these claims far too much.
TOO_SOON = re.compile(
    r"\b(?:soul\s?mates?|perfect (?:match|for each other)|made for each other|meant (?:for each other|to be together)|"
    r"(?:fall(?:ing|en)?|fell) (?:in love|for you)|in love with you|i love you|love at first|our (?:wedding|children|kids)|"
    r"marry (?:me|you)|the one for (?:me|you)|destiny|fated)\b",
    re.I,
)
# A personal claim. Without a fact behind it, it may be invented.
CLAIM = re.compile(
    r"\bI\s+(?:work|live|lived|grew|studied|studi|was|used to|once|always|usually|never|often|have\s+(?:a|an|two|three)|"
    r"play|cook|run|travel(?:led)?|moved|collect|volunteer)\b|\bI['’]ve\s+(?:been|always|lived|worked|never)\b|"
    r"\bmy\s+(?:job|work|family|mum|mom|dad|father|mother|sister|brother|friends?|flat|house|home|dog|cat|childhood|weekends?|ex)\b|"
    r"\bwhen I was\b",
    re.I,
)
_WORDS = re.compile(r"[a-z']{3,}")


def beat(turn):
    return BEATS[min(max(turn, 1), len(BEATS)) - 1]


def needs_fact(turn, actor, lines):
    """Later on, someone who shared little has nothing new to say about themselves, and shouldn't be made to."""
    return bool(actor.get("facts")) and beat(turn)[1] and (turn <= 3 or bool(unused(actor, lines)))


def direction(turn, actor=None, lines=()):
    what, shares, ask = beat(turn)
    if shares and actor is not None and turn > 3 and not unused(actor, lines):
        what = "You have nothing new to share about your person. Stay with what the other one said: react honestly, or go one step further with it."
    return what + ("" if ask else " Don't end with a question this time.")


def unused(actor, lines):
    """This person's facts that haven't come up yet. When all have, they may return to any."""
    said = {fid for line in lines if line.get("speaker_id") == actor.get("id") for fid in line.get("fact_ids") or []}
    return [f["id"] for f in actor.get("facts") or [] if f["id"] not in said]


def _runs(text, size=6):
    words = _WORDS.findall((text or "").lower())
    return {tuple(words[i : i + size]) for i in range(len(words) - size + 1)}


def repeats(text, lines):
    """It says again, nearly word for word, something already said on this date."""
    new = _runs(text)
    return bool(new) and any(len(new & _runs(line.get("text"))) >= max(1, len(new) // 4) for line in lines)


def problem(text, fact_ids, lines):
    """What is wrong with this line, or "". "repeat" is only a matter of style; the others must not be shown."""
    if TOO_SOON.search(text):
        return "too_soon"
    if not fact_ids and CLAIM.search(text):
        return "no_fact"
    return "repeat" if repeats(text, lines) else ""


def report(lines):
    """Simple counts for a rehearsal. They describe a conversation; they don't grade it."""
    n = len(lines) or 1
    questions = [line["text"].rstrip().endswith("?") for line in lines]
    return {
        "lines": len(lines),
        "average_words": round(sum(len(line["text"].split()) for line in lines) / n),
        "end_with_a_question": sum(questions),
        "questions_in_a_row": max((len(run) for run in "".join("q" if q else " " for q in questions).split()), default=0),
        "repeated_lines": sum(repeats(line["text"], lines[:i]) for i, line in enumerate(lines)),
        "facts_used": len({f for line in lines for f in line.get("fact_ids") or []}),
        "stock_phrases": sum(bool(re.search(r"\b(?:thank you for sharing|thanks for sharing|that(?:'|’)s (?:so )?(?:amazing|beautiful|wonderful)|i love that)\b", line["text"], re.I)) for line in lines),
    }


def moment(dialogue, words=()):
    """The line worth remembering, exactly as it was said. Later lines, lines that rest on a fact, and lines that
    touch what they have in common come first. None if nothing stands out."""
    best, top = None, 0
    for i, line in enumerate(dialogue or []):
        text = (line.get("text") or "").strip()
        if not i or i == len(dialogue) - 1 or not 30 <= len(text) <= 260 or line.get("hidden"):
            continue
        low = text.lower()
        score = 1 + (2 if line.get("fact_ids") else 0) + 2 * sum(w.lower() in low for w in words) + i / 10 - (1.5 if text.endswith("?") else 0)
        if score > top:
            best, top = i, score
    return best
