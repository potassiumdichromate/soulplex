"""Pilot analytics for operators: how members move through onboarding, dates, introductions and chats, whether they
come back, and what the AI costs.

Counts and rates only. No name, email, id, age, city, gender, profile text, message or anything a twin said is read
into the report, so it can be shared outside the operator team. Seeded demo people and operators are left out.
Nothing new is tracked: it reads what the pilot keeps already.
"""

import time

from sqlalchemy import select

from .db import AuthSession, DirectMessage, Event, Participation, Scene, User

DAY = 86400
SESSION_DAYS = 7  # a session lasts seven days, so it began seven days before it ends


def _rate(part, whole):
    return round(100 * part / whole) if whole else None


def _members(db):
    return db.execute(
        select(User.id, User.created, User.email_verified, User.verified, User.discovery, User.studio)
        .where(User.synthetic == False, User.role == "member")  # noqa: E712
    ).all()


def _activity(db, people):
    """When each member did something, as days since the epoch. Sign-ins, anything logged, dates and messages."""
    active = {p: set() for p in people}

    def add(user_id, at):
        if user_id in active and at:
            active[user_id].add(int(at // DAY))

    for user_id, expires in db.execute(select(AuthSession.user_id, AuthSession.expires)):
        add(user_id, expires - SESSION_DAYS * DAY)
    for user_id, at in db.execute(select(Event.user_id, Event.created)):
        add(user_id, at)
    for user_id, at in db.execute(select(DirectMessage.sender_id, DirectMessage.created)):
        add(user_id, at)
    for a, at in db.execute(select(Scene.a, Scene.created)):
        add(a, at)
    return active


SITTING = 12 * 3600  # sending the twin out again in the same sitting is curiosity, not coming back


def second_dates(db, people, now=None):
    """Do they choose another date? Among members whose first finished date was at least a week ago: who sent their twin
    out again themselves, 12 hours to 7 days later. Saying yes to someone else's invitation is counted apart, because
    an email or a notice brought it. Automatic yeses aren't counted at all."""
    now = now or time.time()
    first, asked, said_yes = {}, {}, {}
    for a, b, status, at in db.execute(select(Scene.a, Scene.b, Scene.status, Scene.created)):
        if a in people:
            asked.setdefault(a, []).append(at)
        if status == "completed":
            for p in (a, b):
                if p in people:
                    first[p] = min(at, first.get(p, at))
    for p, at in db.execute(select(Event.user_id, Event.created).where(Event.kind == "invite_accepted")):
        said_yes.setdefault(p, []).append(at)
    ready = [p for p, at in first.items() if at <= now - 7 * DAY]
    later = lambda times, p: any(first[p] + SITTING <= t <= first[p] + 7 * DAY for t in times.get(p, []))
    chose = [p for p in ready if later(asked, p)]
    accepted = [p for p in ready if p not in chose and later(said_yes, p)]
    return {"went_on_one": len(first), "a_week_ago": len(ready), "chose_another": len(chose), "only_accepted": len(accepted),
            "neither": len(ready) - len(chose) - len(accepted), "rate_chose": _rate(len(chose), len(ready))}


def report(db, days=30):
    now = time.time()
    since = now - days * DAY
    members = _members(db)
    people = {m.id for m in members}
    joined = [m for m in members if m.created >= since]
    scenes = db.execute(
        select(Scene.id, Scene.a, Scene.b, Scene.venue, Scene.status, Scene.created, Scene.revealed, Scene.chat)
        .where(Scene.created >= since)
    ).all()
    scenes = [s for s in scenes if s.a in people and s.b in people]
    ids = {s.id for s in scenes}
    dated = {p for s in scenes if s.status == "completed" for p in (s.a, s.b)}

    decisions = {}
    for scene_id, decision in db.execute(select(Participation.scene_id, Participation.decision)):
        if scene_id in ids:
            decisions.setdefault(scene_id, []).append(decision)
    writers = {}
    for scene_id, sender in db.execute(select(DirectMessage.scene_id, DirectMessage.sender_id)):
        if scene_id in ids:
            writers.setdefault(scene_id, set()).add(sender)

    completed = [s for s in scenes if s.status == "completed"]
    cafe = [s for s in completed if s.venue == "cafe"]
    said_yes = [s for s in cafe if "accept" in decisions.get(s.id, [])]
    shared = [s for s in scenes if s.revealed]
    opened = [s for s in shared if s.chat in ("open", "closed") or writers.get(s.id)]
    both_wrote = [s for s in opened if len(writers.get(s.id, set())) >= 2]
    by_type = {}
    for s in completed:
        by_type[s.venue] = by_type.get(s.venue, 0) + 1

    onboarding = {
        "signed_up": len(joined),
        "email_verified": sum(1 for m in joined if m.email_verified),
        "started_twin_studio": sum(1 for m in joined if (m.studio or {}).get("step")),
        "approved": sum(1 for m in joined if m.verified),
        "discovery_on": sum(1 for m in joined if m.discovery),
        "went_on_a_date": sum(1 for m in joined if m.id in dated),
    }
    onboarding["rate_to_first_date"] = _rate(onboarding["went_on_a_date"], onboarding["signed_up"])

    # Retention: of the members who joined in a week, how many came back in each of the weeks after.
    activity = _activity(db, people)
    cohorts = []
    this_week = int(now // DAY) // 7
    for week in range(this_week - 5, this_week + 1):
        cohort = [m for m in members if int(m.created // DAY) // 7 == week]
        row = {"week_starting": time.strftime("%Y-%m-%d", time.gmtime(week * 7 * DAY)), "joined": len(cohort)}
        for later in range(1, 5):
            if week + later > this_week:
                break
            back = sum(1 for m in cohort if any(d // 7 == week + later for d in activity[m.id]))
            row[f"week_{later}"] = _rate(back, len(cohort))
        cohorts.append(row)

    from .usage import summary

    usage = summary(db, days=min(days, 30))
    tokens = usage["totals"]["total_tokens"]
    return {
        "days": days,
        "active_members": active_members(db),
        "onboarding": onboarding,
        "dates": {
            "requested": len(scenes),
            "completed": len(completed),
            "failed": sum(1 for s in scenes if s.status == "failed"),
            "declined": sum(1 for s in scenes if s.status == "declined"),
            "completion_rate": _rate(len(completed), len(scenes)),
            "completed_by_type": dict(sorted(by_type.items(), key=lambda x: -x[1])),
        },
        "introductions": {
            "cafe_dates": len(cafe),
            "someone_said_yes": len(said_yes),
            "both_shared_profiles": len(shared),
            "rate_both_shared": _rate(len(shared), len(cafe)),
        },
        "chat": {
            "both_shared_profiles": len(shared),
            "chat_opened": len(opened),
            "both_wrote": len(both_wrote),
            "rate_opened": _rate(len(opened), len(shared)),
            "rate_both_wrote": _rate(len(both_wrote), len(opened)),
        },
        "retention": cohorts,
        "second_date": second_dates(db, people, now),
        "ai_cost": {
            "days": usage["days"],
            "calls": usage["totals"]["calls"],
            "tokens": tokens,
            "tokens_per_completed_date": round(tokens / len(completed)) if completed else None,
            "refused_for_balance": usage["refused_for_balance"],
            "by_feature": [{k: r[k] for k in ("feature", "calls", "total_tokens")} for r in usage["by_feature"]],
            "minds_dates_today": _minds_today(),
        },
    }


def _minds_today():
    from .usage import BudgetSetting, DEFAULT_MINDS_DATES, configured_minds_limit, minds_dates_today

    try:
        limit = configured_minds_limit()
    except BudgetSetting:
        limit = DEFAULT_MINDS_DATES
    return {"used": minds_dates_today(), "limit": limit}


def active_members(db):
    """How many members did something today and in the last 7 and 30 days."""
    people = {m.id for m in _members(db)}
    today = int(time.time() // DAY)
    activity = _activity(db, people)
    return {
        label: sum(1 for days in activity.values() if any(today - d < span for d in days))
        for label, span in (("today", 1), ("last_7_days", 7), ("last_30_days", 30))
    }
