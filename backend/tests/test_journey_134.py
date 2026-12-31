"""What two people walking through the whole site ran into, and must not again."""

import asyncio

from sqlalchemy import event, select

import app.ai as ai
from app import director, faces
from app.db import SessionLocal, User, engine
from ids import seen, uid
from test_concurrency import drain


def cafe(client, login):
    login("maya")
    sid = client.post("/api/scenes", json={"partner_id": seen(uid("maya"), uid("arjun")), "venue": "cafe"}).json()["id"]
    drain()
    return sid


def decide(client, sid, decision, note=""):
    r = client.put(f"/api/scenes/{sid}/participation", json={"reviewed": True, "decision": decision, "contribution": note, "next_step": "video"})
    assert r.status_code == 200, r.text
    return r.json()


def test_a_note_arrives_when_both_say_yes_even_without_one_in_return(client, login):
    sid = cafe(client, login)
    decide(client, sid, "accept", "I'd get us lost in the old town.")
    login("arjun")
    before = client.get(f"/api/scenes/{sid}").json()
    assert before["other"]["contribution"] == "" and "old town" not in str(before)
    after = decide(client, sid, "accept")
    assert after["revealed"] and after["other"]["contribution"] == "I'd get us lost in the old town."


def test_someone_who_passes_never_reads_the_note(client, login):
    sid = cafe(client, login)
    decide(client, sid, "accept", "I'd get us lost in the old town.")
    login("arjun")
    assert "old town" not in str(decide(client, sid, "pass", "Not this time."))


def test_no_sign_of_faith_is_picked_for_anyone():
    for i in range(400):
        assert faces.spec_for("woman", str(i))["accessory"] != 2 and faces.spec_for("woman", str(i))["hair"] != 8
        assert faces.spec_for("man", str(i))["hair"] != 7


def test_a_tapped_answer_becomes_something_a_person_would_say_and_only_once(client, login):
    login("maya")
    client.put("/api/onboarding/answers/S02", json={"option_ids": ["travel"], "status": "answered"})
    client.post("/api/onboarding/preview/approve", json={"lines": ["You're into travel."]})
    r = client.put("/api/onboarding/facts/S02", json={"field_id": "S02", "permission_scope": "shareable"})
    assert r.status_code == 200, r.text
    about = [m["content"] for m in client.get("/api/memories").json() if "travel" in m["content"].lower() and m["status"] == "approved" and m["source_id"].startswith("studio:")]
    assert about == ["I could talk for hours about travel."]


def speak(monkeypatch, say):
    """A date where the model answers with say(ask)."""
    async def structured(system, payload, typ, **_):
        return ai.Turn(**say(payload, system)), 1

    async def fine(*_a, **_k):
        return [], [], 0

    monkeypatch.setattr(ai, "structured", structured)
    monkeypatch.setattr(ai, "screen_and_check", fine)
    people = [{"id": i, "name": i, "facts": [{"id": "f" + i, "content": f"I like {i} mornings by the sea with coffee.", "category": "values"}]} for i in "ab"]
    return asyncio.run(ai.run_dialogue("cafe", *people))[0]["dialogue"]


def test_a_twin_that_recites_is_left_only_what_it_has_not_said(monkeypatch):
    def say(ask, system):
        if ask["your_facts"]:
            return {"text": ask["your_facts"][0]["content"], "fact_ids": [ask["your_facts"][0]["id"]]}
        assert "already said that" in system
        return {"text": ["Go on, what happens next?", "You said that so calmly.", "That one is worth taking home.", "The next table is listening.",
                         "Would you do it again tomorrow?", "A better answer than mine.", "That surprised me, in a good way.", "Warm bread, then silence."][ask["turn"] - 1], "fact_ids": []}

    lines = speak(monkeypatch, say)
    assert len(lines) == 8 and len({line["text"] for line in lines}) == 8


def test_a_date_that_goes_in_circles_ends_while_it_is_good(monkeypatch):
    lines = speak(monkeypatch, lambda ask, _s: {"text": "Same old line about nothing at all here.", "fact_ids": ["fa" if ask["turn"] % 2 else "fb"]})
    assert len(lines) == ai.ENOUGH


def test_what_exploring_says_is_what_happened(client, login):
    login("arjun")
    client.put("/api/settings", json={"auto_accept": False})
    with SessionLocal() as db:
        for u in db.scalars(select(User)):
            u.auto_accept = False
        db.commit()
    login("maya")
    r = client.post("/api/agent/explore", json={"count": 1}).json()
    assert r["message"].startswith("1 invitation sent. The date starts when they say yes."), r


def test_exploring_does_not_ask_the_database_about_every_person(client, login):
    login("maya")
    with SessionLocal() as db:
        base = db.scalar(select(User).where(User.id == uid("arjun")))
        same = {c.key: getattr(base, c.key) for c in User.__table__.columns if c.key not in ("id", "email", "mind_id")}
        db.add_all(User(**same, email=f"x{i}@x.example") for i in range(40))
        db.commit()
    asked = []
    count = lambda *_a: asked.append(1)  # noqa: E731
    event.listen(engine, "before_cursor_execute", count)
    try:
        assert client.post("/api/agent/explore", json={"count": 1}).status_code == 200
    finally:
        event.remove(engine, "before_cursor_execute", count)
    assert len(asked) < 70, len(asked)


def test_the_launch_check_names_what_is_missing_and_no_secret(client, monkeypatch, capsys):
    from app import alerts, launch_check

    for name in ("SITE_OWNER", "CONTACT_EMAIL", "ALERT_WEBHOOK_URL", "SAFETY_FIRST", "INVITE_REQUEST_URL", "MINDS_BUILDER_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("SMTP_PASSWORD", "hunter2-secret")
    assert launch_check.main() == 1
    said = capsys.readouterr().out
    for wanted in ("set SITE_OWNER", "set ALERT_WEBHOOK_URL", "set SAFETY_FIRST", "the worker is running: never", "AI spending"):
        assert wanted in said, said
    assert "hunter2" not in said
    alerts.beat()
    launch_check.main()
    assert "PASS  the worker is running" in capsys.readouterr().out


def test_nobody_is_made_to_say_their_only_fact_twice():
    one = {"id": "a", "facts": [{"id": "f1", "content": "I sail."}]}
    said = [{"speaker_id": "a", "text": "I sail.", "fact_ids": ["f1"]}, {"speaker_id": "b", "text": "Oh?", "fact_ids": []}]
    assert director.needs_fact(1, one, []) and not director.needs_fact(3, one, said)
    assert "nothing new to share" in director.direction(3, one, said)
