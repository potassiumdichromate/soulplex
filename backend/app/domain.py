import hashlib
import re
import time
from sqlalchemy import select, update, or_, and_
from sqlalchemy.orm import object_session
from fastapi import HTTPException
from . import director, readahead
from .db import User, Memory, Block, Scene, Participation, PersonalityProfile
from .faces import view as face_view, spec_for
from .minds_connect import usable_mind
from .about import violates, completion, plain_name
from .date_types import ALIASES, DATE_TYPES, spot_for
from .studio import cities_fit, guidance_text, matching_allowed, may_start_virtual, sharing_off, starter_done, why_click
from .personality import shared_levels, style_hints
from .date_lease import lines_done as date_lines_done
from .handles import seen_by


def scene_key(a, b, venue, a_version, b_version):
    pair = sorted(((a, a_version), (b, b_version)))
    raw = f"{pair[0][0]}:{pair[0][1]}|{pair[1][0]}:{pair[1][1]}|{venue}"
    return hashlib.sha256(raw.encode()).hexdigest()


def memories(db, user_id, shareable=False):
    if shareable and sharing_off(db, user_id):
        return []
    q = (
        select(Memory)
        .where(Memory.user_id == user_id, Memory.status == "approved")
        .order_by(Memory.updated.desc(), Memory.id)
    )
    if shareable:
        from .ai import private_detail
        person = db.get(User, user_id)
        if not person:
            return []
        ahead = readahead.found(db, "memories", user_id)
        rows = db.scalars(q.where(Memory.visibility == "shareable")) if ahead is None else ahead
        return [m for m in rows if m.visibility == "shareable" and not private_detail(m.content, person)]
    return db.scalars(q).all()


def fact_data(m):
    return {
        "id": m.id,
        "category": m.category,
        "content": m.content,
        "source_quote": m.source_quote,
        "source_id": m.source_id,
        "status": m.status,
        "visibility": m.visibility,
        "version": m.version,
        "updated": m.updated,
    }


# What someone wants in a partner, and their habits, are for matching. They are never shown to anyone else.
PRIVATE_ABOUT = ("dealbreakers", "studio_habits", "partner_active", "studio_dealbreakers", "partner_values", "distance")


TWIN_NAMES = (
    "Aspen", "Basil", "Cedar", "Cove", "Dune", "Ember", "Fern", "Flint", "Harbor", "Indigo", "Juniper", "Kestrel",
    "Linden", "Maple", "Meadow", "Moss", "Nova", "Opal", "Pebble", "Quill", "Rain", "Reed", "Sable", "Saffron",
    "Sage", "Slate", "Sparrow", "Tide", "Willow", "Wren",
)


def hue(u):
    return int(hashlib.sha256(u.id.encode()).hexdigest()[:4], 16) % 360


TWIN_COLOURS = (
    "Amber", "Azure", "Blue", "Bronze", "Copper", "Coral", "Golden", "Green", "Grey", "Indigo", "Ivory", "Jade",
    "Lilac", "Olive", "Pearl", "Plum", "Rose", "Ruby", "Rust", "Sand", "Silver", "Teal", "Violet", "White",
)


def pseudonym(u):
    """What a member is called before they share their profile, such as "Blue Cedar": stable, says nothing about the
    person, and one of 720, so two rarely share one. Their twin is "Twin Blue Cedar"."""
    n = int(hashlib.sha256(("twin:" + u.id).encode()).hexdigest(), 16)
    return f"{TWIN_COLOURS[(n // len(TWIN_NAMES)) % len(TWIN_COLOURS)]} {TWIN_NAMES[n % len(TWIN_NAMES)]}"


def twin_alias(u):
    return "Twin " + pseudonym(u)


def twin_face(u):
    """An illustrated twin. Someone who chose an illustration keeps it; a photo is never sent, and in its place
    goes a drawing that doesn't follow the person's gender."""
    face = (u.face if u else None) or {}
    if face.get("kind") == "cast":
        return {"kind": "cast", "id": face.get("id", "")}
    if face.get("kind") == "illustrated" and not face.get("auto"):
        return {"kind": "illustrated", "spec": dict(face.get("spec") or {})}
    return {"kind": "illustrated", "spec": spec_for("", u.id)}


def anonymous_profile(u, viewer_id):
    """What another member sees before both owners agree to share: an illustrated twin, never a name, real face,
    age or gender. The id is the one this viewer alone sees for them."""
    return {
        "id": seen_by(viewer_id, u.id),
        "anonymous": True,
        "name": twin_alias(u),
        "alias": twin_alias(u),
        "hue": hue(u),
        "face": twin_face(u),
        "city": u.city,
        "intent": u.intent,
        "synthetic": u.synthetic,
    }


def public_profile(u, revealed=False, viewer_id=None):
    """The limited profile: shown to the other person only after both chose to share it, under the id that viewer
    sees for them. Without a viewer it is the member's own."""
    return {
        "face": face_view(u.face, revealed=revealed),
        "about": {k: v for k, v in (u.about or {}).items() if k not in PRIVATE_ABOUT},
        "id": seen_by(viewer_id, u.id) if viewer_id else u.id,
        "anonymous": False,
        "alias": twin_alias(u),
        "hue": hue(u),
        "name": u.name,
        "age": u.age,
        "city": u.city,
        "intent": u.intent,
        "synthetic": u.synthetic,
        "gender": u.gender,  # the character on the island and in Discover matches the person
        **({"twin": twin_face(u)} if viewer_id and revealed else {}),  # the illustration they met first
    }


def dates_allowed(db, u):
    """Both permissions a twin needs before it can date: matching and virtual dates."""
    return bool(db and matching_allowed(db, u) and may_start_virtual(db, u))


def photo_uploads_enabled():
    import os
    return os.getenv("ALLOW_PHOTO_UPLOADS", "0" if os.getenv("APP_ENV") == "production" else "1") == "1"


def own_profile(u):
    return {
        **public_profile(u),
        "face": face_view(u.face, owner=True),
        "about": dict(u.about or {}),
        "about_complete": completion(u.about or {}),
        "auto_accept": u.auto_accept is not False,
        "photo_uploads": photo_uploads_enabled(),
        "twin_face": twin_face(u),  # what other members see
        "age_verified": bool(getattr(u, "age_verified", False)),
        "identity_status": getattr(u, "identity_status", None) or "unverified",
        "studio": dict(getattr(u, "studio", None) or {}),
        "starter_done": starter_done(u) or completion(u.about or {}) >= 60,
        "dates_allowed": dates_allowed(object_session(u), u),
        "sharing_allowed": not sharing_off(object_session(u), u.id),
        "public_dates": bool(u.public_dates),
        "email": u.email,
        "gender": u.gender,
        "seeking": u.seeking,
        "age_min": u.age_min,
        "age_max": u.age_max,
        "contact": u.contact,
        "discovery": u.discovery,
        "verified": u.verified,
        "email_verified": u.email_verified,
        "role": u.role,
        "memory_version": u.memory_version,
        "mind_ready": bool(u.mind_id),
    }


def blocked(db, a, b):
    known = readahead.is_blocked(db, a, b)
    if known is not None:
        return known
    return (
        db.scalar(
            select(Block.id)
            .where(
                or_(
                    and_(Block.owner == a, Block.target == b),
                    and_(Block.owner == b, Block.target == a),
                )
            )
            .limit(1)
        )
        is not None
    )


INTENT_STEP = {"marriage": 0, "relationship": 1, "dating": 2}


def intents_fit(a, b):
    """Marriage and a serious relationship fit; so do relationship and dating. Marriage and casual dating don't."""
    return abs(INTENT_STEP.get(a, 1) - INTENT_STEP.get(b, 1)) <= 1


def has_face(u):
    """A face the person chose (photo, illustration or cast character), not the automatic placeholder."""
    face = (u.face if u else None) or {}
    return bool(face.get("kind")) and not face.get("auto")


def date_ready(u):
    """What a member needs before their agent can go on dates: a verified email and a chosen face."""
    return bool(u and u.email_verified and has_face(u))


def auto_discovery(u):
    """Switch discovery on the first time a member becomes date-ready. Later they can turn it off in Settings."""
    studio = dict(u.studio or {})
    if date_ready(u) and not studio.get("discovery_auto"):
        u.discovery = True
        studio["discovery_auto"] = True
        u.studio = studio


def base_ok(db, a, b):
    """Rules nobody can waive: active, email verified, has a face, adult (declared), approved by an operator for the
    pilot, opted in, same city, orientation both ways, compatible intentions, not blocked."""
    return bool(
        a
        and b
        and a.id != b.id
        and not a.disabled
        and not b.disabled
        and a.discovery
        and b.discovery
        and a.email_verified
        and b.email_verified
        and has_face(a)
        and has_face(b)
        and a.age >= 18
        and b.age >= 18
        and a.age_verified
        and b.age_verified
        and a.verified
        and b.verified
        and cities_fit(a, b)
        and matching_allowed(db, a)
        and matching_allowed(db, b)
        and intents_fit(a.intent, b.intent)
        and b.gender in a.seeking
        and a.gender in b.seeking
        and not blocked(db, a.id, b.id)
        and not a.synthetic
        and not b.synthetic
    )


# Fixed, non-overlapping adult cohorts. Never expand an owner's age limits,
# even at a partial edge. This same rule governs both directions and invitations.
AGE_BANDS = ((18, 21), (22, 25), (26, 29), (30, 32), (33, 35), (36, 38),
             *[(n, n + 3) for n in range(39, 95, 4)], (95, 100))


def age_fits(a, b):
    return any(a.age_min <= lo <= b.age <= hi <= a.age_max for lo, hi in AGE_BANDS)


def approved_about(db, person):
    """Do not allow anonymous preference checks to query hidden profile columns."""
    from .about import facts

    approved = {(m.source_id, m.content) for m in memories(db, person.id, True)}
    about = person.about or {}
    return {k: about[k] for k, _, sentence in facts(about)
            if k in about and ("about:" + k, sentence) in approved and k != "prompts"}


def unmet(a, b):
    rules = (a.about or {}).get("dealbreakers", [])
    if not rules:
        return []
    db = object_session(b)
    safe = approved_about(db, b) if db else {}
    fields = {"veg_partner": "diet", "heavy_drinking": "drinking"}
    # An unconfirmed must-have cannot silently count as a match.
    return [key for key in rules if fields.get(key, key) not in safe or
            violates({**a.about, "dealbreakers": [key]}, safe)]


def prefs_ok(a, b):
    """a's own soft filters accept b: age range and must-haves."""
    return age_fits(a, b) and not unmet(a, b)


def eligible(db, a, b, waived_by=None):
    return bool(
        base_ok(db, a, b)
        and (prefs_ok(a, b) or a.id == waived_by)
        and (prefs_ok(b, a) or b.id == waived_by)
    )


ENDED = -2  # as a_version: between two people one of whom once blocked the other. Neither sees this date again.


def end_dates(db, a, b):
    """Taking a block back is for the future. Nothing from before it returns to either of them: not the date, not the
    chat, not a profile. The pair may be asked again, so the old dates give up their place."""
    db.execute(update(Scene).where(or_(and_(Scene.a == a, Scene.b == b), and_(Scene.a == b, Scene.b == a)))
               .values(a_version=ENDED, dedupe_key=None))
    db.execute(update(Scene).where(or_(and_(Scene.a == a, Scene.b == b), and_(Scene.a == b, Scene.b == a)),
                                   Scene.status.in_(("invited", "queued"))).values(status="failed"))


def scene_ok(db, s, a=None, b=None):
    if s.a_version == ENDED:
        return False
    a = a or db.get(User, s.a)
    b = b or db.get(User, s.b)
    return eligible(db, a, b, s.waived_by)


def outside_reasons(a, b):
    """Why b falls outside a's own filters (only age range and must-haves)."""
    from .about import MUST_LABEL

    out = []
    if not age_fits(a, b):
        out.append(f"Age band not fully within {a.age_min}–{a.age_max}")  # never their exact age
    for d in unmet(a, b):
        out.append("Could not confirm your preference for " + MUST_LABEL.get(d, "lifestyle"))
    return out


VOICE = {
    "warm": "Use a warm, easy tone. Acknowledge the other person before asking a question.",
    "direct": "Use short, straightforward sentences without extra flourishes.",
    "playful": "Use gentle, playful banter without teasing the other person.",
    "slow": "Take things slowly. Leave room for uncertainty and avoid pushing for more.",
    "curious": "Follow up on one specific thing they said before changing topics.",
}


def owner_style(db, u):
    from .db import StudioAnswer

    override = (u.studio or {}).get("voice_adjustment")
    if override in VOICE:
        return [VOICE[override]]
    row = db.scalar(select(StudioAnswer).where(
        StudioAnswer.user_id == u.id, StudioAnswer.field_id == "S01",
        StudioAnswer.status == "answered", StudioAnswer.permission_scope.in_(("twin", "shareable"))
    ))
    linked = db.scalar(select(Memory).where(Memory.user_id == u.id, Memory.source_id == "studio:S01"))
    if not row or not linked or linked.status != "approved" or linked.visibility != row.permission_scope:
        return []
    if linked.visibility == "shareable" and sharing_off(db, u.id):
        return []
    key = row.option_ids[0] if row.option_ids else None
    return [VOICE[key]] if key in VOICE else []


def actor_data(db, u):
    profile = db.get(PersonalityProfile, u.id)
    return {
        "id": u.id,
        "name": pseudonym(u),  # "I'm Blue Cedar's twin": the real name reaches the other side only after consent
        "real_name": u.name,  # never put in a prompt: only for removing it from what a member's own Mind reads
        "about": approved_about(db, u),
        "blocked_workplace": (u.about or {}).get("job", ""),  # local output check only
        # Prompts and hand-written traits lead the conversation; vitals follow.
        "facts": [
            {"id": m.id, "content": m.content, "category": m.category}
            for m in sorted(
                memories(db, u.id, True),
                key=lambda m: 0 if m.source_id.startswith("about:prompt")
                else 2 if m.source_id.startswith("about:")
                else 1,
            )[:16]
        ],
        "mind_id": usable_mind(db, u),
        "guidance": [item["content"] for item in guidance_text(db, u.id) if not item["disclose"]],
        # Tone guidance from the owner's own IPIP answers, and levels only if they opted into matching.
        "style": [*owner_style(db, u), *style_hints(profile)],
        "personality": shared_levels(profile),
        "intent": u.intent,
        "city": u.city,
        "age_min": u.age_min,
        "age_max": u.age_max,
    }


def chat_open(db, s, a, b):
    """An opened chat has its own life: a correction or a change of settings doesn't close it. Blocking, withdrawing,
    revoking consent or a suspension does."""
    return bool(
        s.chat == "open" and a and b and not a.disabled and not b.disabled and not blocked(db, a.id, b.id)
    )


def get_scene(db, sid, user):
    s = db.get(Scene, sid)
    if not s or user.id not in (s.a, s.b):
        raise HTTPException(404, "Experience not found.")
    a, b = db.get(User, s.a), db.get(User, s.b)
    if not scene_ok(db, s, a, b) and not chat_open(db, s, a, b):
        raise HTTPException(404, "This introduction is no longer available.")
    return s, a, b


def introducible(s):
    """Only café dates can lead to a human introduction. Every other date stays between the twins."""
    t = DATE_TYPES.get(ALIASES.get(s.venue, s.venue))
    return bool(t and t["venue"] == "cafe")


CLOSED = -1


def close_introductions(db, user_id):
    """Withdrawn consent or a suspension closes earlier introductions for good, even if the person comes back.
    Their chats close too."""
    mine = or_(Scene.a == user_id, Scene.b == user_id)
    db.execute(update(Scene).where(mine).values(a_version=CLOSED))
    close_chats(db, mine)


def close_chats(db, where):
    """Close every chat, open or still to be agreed, on the dates that match."""
    db.execute(update(Scene).where(where, or_(Scene.chat == "open", Scene.revealed > 0)).values(chat="closed"))


def close_shared(db, user_id):
    """They stopped sharing their facts: every date that said one of them closes, as if each had been withdrawn."""
    for s in db.scalars(select(Scene).where(or_(Scene.a == user_id, Scene.b == user_id), Scene.status == "completed")):
        if any(e.get("owner_id") == user_id for e in (s.output or {}).get("evidence") or []):
            s.a_version = CLOSED


def retire_fact(db, owner, *contents):
    """The owner reworded, hid or deleted something they had shared. Dates that said it close for good: sharing the
    same words again later is a new choice, and must not bring back an old conversation."""
    said = {c for c in contents if c}
    if not said:
        return
    for s in db.scalars(select(Scene).where(or_(Scene.a == owner, Scene.b == owner), Scene.status == "completed")):
        if any(e.get("owner_id") == owner and e.get("content") in said for e in (s.output or {}).get("evidence") or []):
            s.a_version = CLOSED


def names_someone(output, people):
    """A date saved before the detail check got stricter may still quote something it would now refuse."""
    from .ai import private_detail

    return any(e.get("owner_id") in people and private_detail(e.get("content", ""), people[e["owner_id"]])
               for e in output.get("evidence") or [])


def withdrawn(db, output):
    """True if anything shared on this date is no longer approved, shareable and word for word the same."""
    shared = {(e.get("owner_id"), e.get("content")) for e in output.get("evidence") or []}
    if not shared:
        return False
    current = db.execute(
        select(Memory.user_id, Memory.content).where(
            Memory.user_id.in_({owner for owner, _ in shared}),
            Memory.status == "approved",
            Memory.visibility == "shareable",
        )
    ).all()
    return not shared <= {(owner, content) for owner, content in current}


def stale(db, s, a, b):
    """A date is out of date when something it shared was withdrawn or reworded, not whenever either person
    learns something new or tidies their profile. Eligibility is checked separately, by scene_ok()."""
    if s.a_version == CLOSED:
        return True
    if s.status != "completed":
        return False  # nothing has been shared yet; the worker reads current facts when it runs
    output = s.output or {}
    if not s.revealed and names_someone(output, {a.id: a, b.id: b}):
        return True  # still anonymous to each other
    if s.a_version == a.memory_version and s.b_version == b.memory_version:
        return False
    if output.get("dialogue") and "evidence" not in output:
        return True  # an old record that doesn't say what it shared: stay on the safe side
    return withdrawn(db, output)


NUMBERS = ("score", "judge_score", "nudge", "score_0_100")


def recap(assessment, user_id):
    """The owner's qualitative recap: what was shared, what to explore, their own twin's view. No numbers."""

    def clean(value):
        if isinstance(value, dict):
            return {k: clean(v) for k, v in value.items() if k not in NUMBERS}
        if isinstance(value, list):
            return [clean(v) for v in value]
        return value

    full = assessment or {}
    out = clean({k: v for k, v in full.items() if k != "perspectives"})
    out["perspective"] = clean((full.get("perspectives") or {}).get(user_id))
    return out


def _unname(text, names, alias):
    for name in names:
        if len(name) > 1:
            text = re.sub(r"(?<![\w])" + re.escape(name) + r"(?![\w])", alias, text, flags=re.I)
    return text


def private_transcript(dialogue, user, partner, revealed):
    """The owner sees their twin's exact conversation. Before both share, the other owner's real name is replaced
    by their twin's name wherever it appears (older dates were held under real names)."""
    alias = twin_alias(partner)
    names = [] if revealed else [w for w in (partner.name or "").split() if w]
    out = []
    for line in dialogue or []:
        line = dict(line)
        mine = line.get("speaker_id") == user.id
        line["speaker_id"] = user.id if mine else seen_by(user.id, partner.id)
        line["fact_ids"] = [f if mine else seen_by(user.id, f, "fact") for f in line.get("fact_ids") or []]
        line["speaker"] = "Your twin" if mine else (partner.name.split()[0] if revealed and partner.name else alias)
        line["text"] = _unname(line.get("text", ""), names, pseudonym(partner))
        out.append(line)
    return out


def shared_facts(evidence, user):
    """What each twin said it knew, with the other person's ids made for this viewer."""
    out = []
    for e in evidence:
        mine = e.get("owner_id") == user.id
        out.append({
            "id": e.get("id") if mine else seen_by(user.id, e.get("id"), "fact"),
            "owner_id": user.id if mine else seen_by(user.id, e.get("owner_id")),
            "content": e.get("content", ""),
        })
    return out


def scene_data(db, s, user):
    a, b = db.get(User, s.a), db.get(User, s.b)
    changed = stale(db, s, a, b)
    parts = readahead.found(db, "parts", s.id)
    if parts is None:
        parts = db.scalars(select(Participation).where(Participation.scene_id == s.id)).all()
    if len(parts) < 2:
        raise HTTPException(404)  # erased with an account while this was being read
    mine = next(p for p in parts if p.user_id == user.id)
    other = next(p for p in parts if p.user_id != user.id)
    partner = b if user.id == a.id else a
    both_share = all(p.decision == "accept" for p in parts)
    # Step one: both chose to share their limited profiles. A withdrawal, a block or a closed chat hides them again
    # from then on (what was seen can't be unseen).
    revealed = bool(s.revealed) and both_share and s.chat != "closed"
    if s.chat == "open":
        chat = "open" if chat_open(db, s, a, b) else "closed"
    elif s.chat == "closed":
        chat = "closed"
    elif revealed and not changed:
        chat = "waiting" if (mine.chat_ok or other.chat_ok) else "ready"
    else:
        chat = "none"
    output = {} if changed else dict(s.output or {})
    if output.get("assessment"):
        # Each person only sees their own twin's view, and words rather than a score.
        output["assessment"] = recap(output["assessment"], user.id)
    if output.get("dialogue"):
        output["dialogue"] = private_transcript(output["dialogue"], user, partner, revealed)
    if output.get("evidence"):
        output["evidence"] = shared_facts(output["evidence"], user)
    return {
        "id": s.id,
        "venue": s.venue,
        "spot": spot_for(s.venue, s.id),
        "status": s.status,
        "stale": changed,
        "outdated": changed,  # a correction made the recap out of date
        "introducible": introducible(s),
        "revealed": revealed,
        "partner": public_profile(partner, True, user.id) if revealed else anonymous_profile(partner, user.id),
        "incoming": s.a != user.id,
        "waived": bool(s.waived_by),
        "output": output,
        "model": s.model,
        "error": s.error,
        "progress": date_lines_done(db, s.id) if s.status == "running" else 0,  # of 8 lines
        "tokens": s.tokens,
        "created": s.created,
        "mine": {
            "reviewed": mine.reviewed,
            "contribution": mine.contribution,
            "decision": mine.decision,
            "next_step": mine.next_step,
            "feedback": mine.feedback,
            "chat": mine.chat_ok,
        },
        "other": {
            # Their note is for the person behind this twin, so it arrives with the reveal, once both have said yes.
            "contribution": other.contribution if revealed and not changed else "",
            # Their choice shows only once you've made yours, so it can't press you either way.
            "decision": other.decision if mine.decision != "pending" else "pending",
            "next_step": other.next_step if revealed else "",
            "chat": other.chat_ok if revealed else False,
        },
        "mutual": revealed,
        "chat": chat,
        "can_connect": s.status == "completed" and not changed and introducible(s) and not s.revealed,
        "moment": director.moment(output.get("dialogue"), ((output.get("assessment") or {}).get("shared") or []))
        if s.status == "completed" and not changed else None,
        "click": why_click(
            [m.content for m in memories(db, user.id, True)],
            [m.content for m in memories(db, partner.id, True)],
            [line.get("text", "") for line in (output.get("dialogue") or [])],
        )
        if s.status == "completed" and not changed
        else None,
    }


def _can_connect(output):
    """A resonance score is guidance. It does not open or close an introduction."""
    return True
