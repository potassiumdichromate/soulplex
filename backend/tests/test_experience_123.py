"""1.2.3: dates that talk rather than interview, real progress, emails only for those who asked, and "That's me"."""

import asyncio
import json

import httpx
import pytest

import app.ai as ai
import app.updates as updates
import app.worker as worker
from app import date_lease, director
from app.db import Scene, SessionLocal, User
from ids import seen, uid

REAL_DIALOGUE = ai.run_dialogue
A = {"id": "a", "name": "Ana", "facts": [{"id": f"a{i}", "content": f"Fact {i}.", "category": "lifestyle"} for i in range(5)]}
B = {"id": "b", "name": "Ben", "facts": [{"id": f"b{i}", "content": f"Note {i}.", "category": "values"} for i in range(5)]}


@pytest.fixture()
def model(monkeypatch, client):
    monkeypatch.setenv("AI_PROVIDER", "0g")
    monkeypatch.setenv("AI_API_KEY", "sk-x")
    monkeypatch.setenv("AI_MODEL", "m")
    monkeypatch.setattr(ai, "_wait", lambda r: 0)
    asked = []

    def play(write):
        def handle(request):
            payload = json.loads(json.loads(request.content)["messages"][1]["content"])
            if "turn" in payload:
                asked.append(payload)
                answer = write(payload, sum(p["turn"] == payload["turn"] for p in asked))
            else:
                answer = {"flagged": False, "categories": []}
            return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(answer)}, "finish_reason": "stop"}]})

        monkeypatch.setattr(ai, "transport", httpx.MockTransport(handle))
        return asyncio.run(REAL_DIALOGUE("cafe", A, B))[0]["dialogue"]

    play.asked = asked
    return play


def test_each_turn_has_a_purpose_and_facts_are_not_recited_every_time(model):
    lines = model(lambda p, n: {"text": f"Line number {p['turn']}.", "fact_ids": p["not_mentioned_yet"][:1] if p["turn"] in (1, 2, 3, 5, 6) else []})
    assert len({p["direction"] for p in model.asked}) == 8
    assert [bool(x["fact_ids"]) for x in lines] == [True, True, True, False, True, True, False, False]
    used = [f for x in lines for f in x["fact_ids"]]
    assert len(used) == len(set(used))  # new ground each time
    assert "ask" in model.asked[-1]["direction"] and "Don't" in model.asked[-1]["direction"].replace("don't", "Don't")


@pytest.mark.parametrize("bad", [
    "I grew up by the sea and I miss it.", "My sister would adore you.",
    "You might be my soulmate.", "I am falling in love with you.",
])
def test_an_unsupported_or_rushed_line_is_asked_for_again(model, bad):
    def write(p, n):
        if p["turn"] == 4 and n == 1:
            return {"text": bad, "fact_ids": []}
        return {"text": f"Line number {p['turn']}.", "fact_ids": p["not_mentioned_yet"][:1]}

    lines = model(write)
    assert bad not in [x["text"] for x in lines] and len(lines) == 8


def test_an_invented_life_never_gets_through(model):
    with pytest.raises(ai.ProviderError):
        model(lambda p, n: {"text": "I grew up by the sea.", "fact_ids": []} if p["turn"] == 4
              else {"text": f"Line number {p['turn']}.", "fact_ids": p["not_mentioned_yet"][:1]})


def test_a_repeat_is_retried_but_does_not_cost_the_date(model):
    same = "a slow morning at home with coffee and nothing planned"
    lines = model(lambda p, n: {"text": same, "fact_ids": p["not_mentioned_yet"][:1]})
    assert len(lines) == ai.ENOUGH and sum(p["turn"] == 2 for p in model.asked) == ai.LINE_TRIES


def test_someone_who_shared_little_is_not_made_to_repeat_themselves(model, monkeypatch):
    monkeypatch.setitem(A, "facts", A["facts"][:2])
    lines = model(lambda p, n: {"text": f"Line number {p['turn']}.", "fact_ids": p["not_mentioned_yet"][:1] if p["turn"] in (1, 2, 3, 5, 6) else []})
    assert [f for x in lines if x["speaker_id"] == "a" for f in x["fact_ids"]] == ["a0", "a1"]
    assert "nothing new" in model.asked[4]["direction"]


def test_the_moment_is_a_line_that_was_said():
    talk = [{"text": t, "fact_ids": f} for t, f in [
        ("Hello, lovely to be here with you today.", ["a"]), ("What do you like to do at the weekend, usually?", []),
        ("A Sunday doesn't need a plan. Just good coffee.", ["b"]), ("See you around then, take good care of yourself.", [])]]
    assert director.moment(talk, ["coffee"]) == 2
    assert director.moment([], []) is None and director.moment(talk[:1]) is None


def start(client, login):
    login("maya")
    return client.post("/api/scenes", json={"partner_id": seen(uid("maya"), uid("arjun")), "venue": "cafe"}).json()["id"]


def test_progress_is_what_really_happened(client, login):
    sid = start(client, login)
    view = lambda: client.get("/api/scenes/" + sid).json()["progress"]
    claimed, began = date_lease.claim()
    assert claimed == sid and view() == 0
    date_lease.progress(sid, 5)
    assert view() == 5
    date_lease.abandon(sid, began)
    date_lease.progress(sid, 7)  # a worker that lost the date can't speak for it
    assert view() == 0
    with SessionLocal() as db:
        assert date_lease.lines_done(db, sid) == 0


def real_people(on):
    with SessionLocal() as db:
        for u in db.query(User):
            u.studio = {**(u.studio or {}), "email_updates": u.email.split("@")[0] in on}
        db.commit()


def test_emails_go_only_to_people_who_asked_and_never_say_who(client, login, monkeypatch):
    sent = []
    monkeypatch.setattr(updates, "mail_ready", lambda: True)
    monkeypatch.setattr(updates, "_deliver", lambda *mail: sent.append(mail))
    real_people({"arjun"})
    with SessionLocal() as db:
        db.get(User, uid("arjun")).synthetic = False
        assert updates.prepare(db, uid("maya"), "back", "s1") is None
        mail = updates.prepare(db, uid("arjun"), "back", "s1")
        assert mail and updates.prepare(db, uid("arjun"), "back", "s1") is None  # once
        assert not any(w in " ".join(mail[1:3]).lower() for w in ("maya", "arjun", "dating"))
        assert "date" not in mail[1].lower()
        assert sum(bool(updates.prepare(db, uid("arjun"), "message", f"s{i}")) for i in range(20)) == updates.DAILY - 1
        db.rollback()


def test_the_choice_is_saved_and_starts_off(client, login):
    login("maya")
    assert not client.get("/api/me").json()["user"]["studio"].get("email_updates")
    assert client.put("/api/settings", json={"email_updates": True}).json()["studio"]["email_updates"] is True


def test_a_failed_email_never_costs_the_date(client, login, monkeypatch):
    from fastapi import HTTPException

    def broken(*mail):
        raise HTTPException(503, "down")

    monkeypatch.setattr(updates, "mail_ready", lambda: True)
    monkeypatch.setattr(updates, "_deliver", broken)
    monkeypatch.setattr(updates, "prepare", lambda *a: ("x@example.com", "s", "t"))
    sid = start(client, login)
    assert asyncio.run(worker.process_one())
    assert client.get("/api/scenes/" + sid).json()["status"] == "completed"


def test_thats_me_belongs_to_one_wording(client, login):
    login("maya")
    fact = client.post("/api/memories", json={"category": "values", "content": "I love quiet mornings.", "visibility": "private"}).json()
    get = lambda: next(m for m in client.get("/api/memories").json() if m["id"] == fact["id"])
    assert not get()["confirmed"]
    assert client.post(f"/api/memories/{fact['id']}/confirm").status_code == 200 and get()["confirmed"]
    body = {"content": "I love loud mornings.", "status": "approved", "visibility": "private", "expected_version": fact["version"]}
    assert client.patch("/api/memories/" + fact["id"], json=body).status_code == 200
    assert not get()["confirmed"]
    login("arjun")
    assert client.post(f"/api/memories/{fact['id']}/confirm").status_code == 404
