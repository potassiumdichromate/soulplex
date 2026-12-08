"""Free pilot v1: café dates alone lead to an introduction, other members only ever see anonymous illustrated twins,
two consent steps come before a chat, an opened chat has its own state, and nothing is paid for by members."""

import asyncio
import json
import time

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.main import app
from app.db import AiUsage, Memory, Scene, SessionLocal, User
from app.worker import process_one
from ids import seen


def uid(key):
    with SessionLocal() as db:
        return db.scalar(select(User.id).where(User.email == key + "@demo.soulplex.local"))


def drain():
    while asyncio.run(process_one()):
        pass


def date(client, login, venue="cafe", a="maya", b="arjun"):
    login(a)
    r = client.post("/api/scenes", json={"partner_id": seen(uid(a), uid(b)), "venue": venue})
    assert r.status_code == 200, r.text
    sid = r.json()["id"]
    drain()
    assert client.get(f"/api/scenes/{sid}").json()["status"] == "completed"
    return sid


def share(client, sid, decision="accept"):
    return client.put(f"/api/scenes/{sid}/participation", json={"reviewed": True, "decision": decision})


def chat(client, sid, start=True):
    return client.post(f"/api/scenes/{sid}/chat", json={"start": start})


def say(client, sid, text="Hello from the café"):
    return client.post(f"/api/scenes/{sid}/messages", json={"text": text})


def keys(value):
    """Every key anywhere in a JSON value."""
    if isinstance(value, dict):
        return set(value) | {k for v in value.values() for k in keys(v)}
    if isinstance(value, list):
        return {k for v in value for k in keys(v)}
    return set()


def numbers(value):
    if isinstance(value, dict):
        return [n for v in value.values() for n in numbers(v)]
    if isinstance(value, list):
        return [n for v in value for n in numbers(v)]
    return [value] if isinstance(value, (int, float)) and not isinstance(value, bool) else []


REAL = ("Maya", "Arjun", "Karan", "maya@", "arjun@", "karan@")


def private(data):
    text = json.dumps(data)
    for word in REAL:
        assert word not in text, word
    assert not keys(data) & {"gender", "age", "contact", "email", "score", "avg_resonance", "photo", "speaker_id"}
    assert '"kind": "photo"' not in text


def reveal(client, login, sid):
    login("maya")
    assert share(client, sid).status_code == 200
    login("arjun")
    r = share(client, sid)
    assert r.status_code == 200, r.text
    assert r.json()["revealed"]
    return r.json()


def open_chat(client, login, sid):
    reveal(client, login, sid)
    assert chat(client, sid).json()["chat"] == "waiting"
    login("maya")
    r = chat(client, sid)
    assert r.json()["chat"] == "open", r.text
    return r.json()


def correct(client, login, key="arjun"):
    """A member takes back something their twin shared, which makes earlier recaps outdated."""
    login(key)
    m = client.get("/api/memories").json()[0]
    r = client.patch(
        "/api/memories/" + m["id"],
        json={"content": m["content"], "visibility": "private", "status": "approved", "expected_version": m["version"]},
    )
    assert r.status_code == 200, r.text


# ---------- Anonymous twins for everyone else ----------


def test_a_third_member_sees_only_anonymous_twins(client, login):
    done = date(client, login)  # Maya and Arjun, finished
    login("maya")
    waiting = client.post("/api/scenes", json={"partner_id": seen(uid("maya"), uid("karan")), "venue": "walk"}).json()["id"]
    login("sara")  # signed in, but on neither date

    island = client.get("/api/island").json()
    assert {x["id"] for x in island["live"]} >= {waiting}
    private(island)
    for x in island["live"]:
        assert x["a"]["name"] == x["b"]["name"] == "Twin"
    with TestClient(app) as visitor:
        private(visitor.get("/api/public/island").json())
        watched = visitor.get("/api/public/dates/" + done).json()
        assert watched["status"] == "completed" and watched["lines"] == []  # what the twins said stays private
        private(watched)
    private(client.get("/api/public/dates/" + done).json())
    assert client.get("/api/scenes/" + done).status_code == 404

    cards = client.get("/api/candidates").json()["candidates"]
    assert seen(uid("sara"), uid("arjun")) in {c["id"] for c in cards}
    for c in cards:
        assert c["anonymous"] and c["name"].startswith("Twin ")
    private(cards)
    found = client.get("/api/search").json()
    assert found["matches"] or found["outside"]
    private(found)
    assert not client.get("/api/search", params={"q": "arjun"}).json()["matches"]  # names can't be searched


def test_the_quiet_island_filler_is_anonymous_too(client):
    with TestClient(app) as visitor:
        island = visitor.get("/api/public/island").json()
    assert island["simulated"] and island["live"]
    for x in island["live"]:
        assert x["a"]["name"] == x["b"]["name"] == "Twin" and x["lines"] == []
    assert not keys(island) & {"gender", "score", "avg_resonance"}


def test_aliases_rarely_repeat(client):
    from app.domain import twin_alias

    class Member:
        def __init__(self, i):
            self.id = f"member-{i}"

    assert len({twin_alias(Member(i)) for i in range(60)}) >= 57


def test_owners_see_the_exact_conversation_and_a_recap_without_a_score(client, login):
    sid = date(client, login)
    login("maya")
    d = client.get("/api/scenes/" + sid).json()
    assert d["partner"]["anonymous"] and not d["revealed"] and d["chat"] == "none"
    assert "contact" not in d and "Arjun" not in json.dumps(d)
    lines = d["output"]["dialogue"]
    assert len(lines) == 8 and {l["speaker"] for l in lines} == {"Your twin", d["partner"]["alias"]}
    with SessionLocal() as db:
        stored = db.get(Scene, sid).output
    assert [l["text"] for l in lines] == [l["text"] for l in stored["dialogue"]]  # nothing reworded
    recap = d["output"]["assessment"]
    assert recap and not keys(recap) & {"score", "judge_score", "nudge"}
    listed = client.get("/api/dates").json()["items"]
    assert listed and not keys(listed) & {"score", "confidence"}
    assert not keys(client.get("/api/insights").json()) & {"score", "average", "dimensions"}


def test_older_dates_held_under_real_names_are_unnamed(client, login):
    sid = date(client, login)
    with SessionLocal() as db:
        s = db.get(Scene, sid)
        out = dict(s.output)
        out["dialogue"] = [{**out["dialogue"][0], "text": "Hi, I'm Arjun's agent. ARJUN loves coffee."}] + out["dialogue"][1:]
        s.output = out
        db.commit()
    login("maya")
    text = client.get("/api/scenes/" + sid).json()["output"]["dialogue"][0]["text"]
    from app.domain import pseudonym

    with SessionLocal() as db:
        alias = pseudonym(db.get(User, uid("arjun")))
    assert "rjun" not in text and text == f"Hi, I'm {alias}'s agent. {alias} loves coffee."


# ---------- Café dates alone lead to an introduction ----------


def test_only_cafe_dates_lead_to_an_introduction(client, login):
    walk = date(client, login, "walk")
    login("maya")
    d = client.get("/api/scenes/" + walk).json()
    assert not d["introducible"] and not d["can_connect"]
    r = share(client, walk)
    assert r.status_code == 409 and "café" in r.json()["detail"]
    login("arjun")
    assert share(client, walk).status_code == 409
    games = date(client, login, "games", a="zara", b="omar")  # the board game café is a café
    login("zara")
    assert client.get("/api/scenes/" + games).json()["introducible"]
    assert share(client, games).status_code == 200


# ---------- Who may go on a twin date ----------


@pytest.mark.parametrize("field", ["verified", "age_verified"])
def test_both_need_operator_approval_and_an_adult_declaration(client, login, field):
    with SessionLocal() as db:
        setattr(db.get(User, uid("arjun")), field, False)
        db.commit()
    login("maya")
    assert seen(uid("maya"), uid("arjun")) not in {c["id"] for c in client.get("/api/candidates").json()["candidates"]}
    assert client.post("/api/scenes", json={"partner_id": seen(uid("maya"), uid("arjun")), "venue": "cafe"}).status_code == 409
    login("arjun")
    blocked = client.get("/api/candidates").json()
    assert blocked["blocked"] and blocked["reason"]
    assert client.post("/api/agent/explore", json={"count": 1}).status_code == 409


def test_a_date_already_queued_does_not_run_once_approval_is_taken_away(client, login):
    login("maya")
    sid = client.post("/api/scenes", json={"partner_id": seen(uid("maya"), uid("arjun")), "venue": "cafe"}).json()["id"]
    with SessionLocal() as db:
        db.get(User, uid("arjun")).verified = False
        db.commit()
    drain()
    with SessionLocal() as db:
        assert db.get(Scene, sid).status == "failed"


# ---------- Two consent steps ----------


def test_profiles_show_only_after_both_choose_to_share(client, login):
    sid = date(client, login)
    login("maya")
    d = share(client, sid).json()
    assert not d["revealed"] and d["partner"]["anonymous"]
    login("arjun")
    d = client.get("/api/scenes/" + sid).json()
    assert d["other"]["decision"] == "pending"  # Maya's choice shows only once Arjun has made his
    assert share(client, sid, "pass").json()["other"]["decision"] == "accept"
    login("maya")
    assert not client.get("/api/scenes/" + sid).json()["revealed"]

    sid = date(client, login, a="sara", b="daniel")
    login("sara")
    share(client, sid)
    login("daniel")
    d = share(client, sid).json()
    assert d["revealed"] and d["partner"]["name"] == "Sara" and d["partner"]["age"] == 27
    assert "contact" not in d and "sara@example.invalid" not in json.dumps(d)
    assert d["chat"] == "ready"
    assert say(client, sid).status_code == 409
    assert share(client, sid, "pass").status_code == 409  # after a reveal, saying no is a withdrawal


def test_a_chat_opens_only_after_both_choose_it(client, login):
    sid = date(client, login)
    login("maya")
    assert chat(client, sid).status_code == 409  # not before the profiles
    reveal(client, login, sid)
    assert chat(client, sid).json()["chat"] == "waiting"
    assert say(client, sid).status_code == 409
    login("maya")
    d = client.get("/api/scenes/" + sid).json()
    assert d["other"]["chat"] and not d["mine"]["chat"]
    assert chat(client, sid).json()["chat"] == "open"
    assert say(client, sid, "Hi Arjun").status_code == 200
    login("arjun")
    assert say(client, sid, "Hi Maya").status_code == 200
    assert [m["text"] for m in client.get(f"/api/scenes/{sid}/messages").json()] == ["Hi Arjun", "Hi Maya"]


# ---------- An opened chat has its own state ----------


def test_a_correction_marks_the_recap_outdated_but_keeps_an_open_chat(client, login):
    sid = date(client, login)
    open_chat(client, login, sid)
    correct(client, login, "arjun")
    for key in ("arjun", "maya"):
        login(key)
        d = client.get("/api/scenes/" + sid).json()
        assert d["outdated"] and d["output"] == {} and d["chat"] == "open" and d["revealed"]
        assert say(client, sid, "Still here").status_code == 200


def test_a_correction_cancels_a_pending_reveal(client, login):
    sid = date(client, login)
    login("maya")
    share(client, sid)
    correct(client, login, "arjun")
    r = share(client, sid)
    assert r.status_code == 409
    login("maya")
    d = client.get("/api/scenes/" + sid).json()
    assert not d["revealed"] and d["partner"]["anonymous"] and d["chat"] == "none"


def test_a_correction_cancels_a_pending_chat(client, login):
    sid = date(client, login)
    reveal(client, login, sid)
    correct(client, login, "maya")
    assert chat(client, sid).status_code == 409


def test_blocking_closes_the_chat(client, login):
    sid = date(client, login)
    open_chat(client, login, sid)
    assert client.post("/api/blocks/" + seen(uid("maya"), uid("arjun"))).status_code == 200
    assert client.get("/api/scenes/" + sid).status_code == 404
    assert say(client, sid).status_code == 404
    login("arjun")
    assert say(client, sid).status_code == 404
    with SessionLocal() as db:
        assert db.get(Scene, sid).chat == "closed"


def test_withdrawing_closes_the_chat_and_hides_the_profiles(client, login):
    sid = date(client, login)
    open_chat(client, login, sid)
    login("arjun")
    d = client.post(f"/api/scenes/{sid}/withdraw").json()
    assert d["chat"] == "closed" and not d["revealed"] and d["partner"]["anonymous"]
    assert say(client, sid).status_code == 409
    login("maya")
    d = client.get("/api/scenes/" + sid).json()
    assert d["chat"] == "closed" and d["partner"]["anonymous"] and "Arjun" not in json.dumps(d)
    assert say(client, sid).status_code == 409
    assert chat(client, sid).status_code == 409  # a closed chat doesn't open again


def test_revoking_consent_closes_the_chat(client, login):
    sid = date(client, login)
    open_chat(client, login, sid)
    assert client.post("/api/privacy/revoke").status_code == 200
    login("arjun")
    assert say(client, sid).status_code in (404, 409)


def test_older_mutual_dates_count_as_revealed_but_chat_is_asked_again(client, login):
    """The v13 upgrade: profiles both already saw stay revealed; each person chooses the chat again."""
    from sqlalchemy import text, update
    from app.db import Participation, _add_consent_steps, engine

    sid = date(client, login)
    with engine.begin() as conn:
        conn.execute(update(Participation).where(Participation.scene_id == sid).values(decision="accept", reviewed=True))
        for table, column in (("scenes", "revealed"), ("scenes", "chat"), ("participations", "chat_ok")):
            conn.execute(text(f"ALTER TABLE {table} DROP COLUMN {column}"))
        _add_consent_steps(conn)
    login("maya")
    d = client.get("/api/scenes/" + sid).json()
    assert d["revealed"] and d["chat"] == "ready"


# ---------- Free for members ----------


def test_member_paid_hello_minds_is_off_for_the_pilot(client, login, monkeypatch):
    import base64

    monkeypatch.setenv("MINDS_OAUTH_CLIENT_ID", "pilot-client")
    monkeypatch.setenv("MINDS_OAUTH_REDIRECT_URI", "http://testserver/api/minds/connect/callback")
    monkeypatch.setenv("MINDS_TOKEN_KEYS", base64.b64encode(b"k" * 32).decode())
    monkeypatch.delenv("MINDS_MEMBER_PAID", raising=False)
    login("maya")
    status = client.get("/api/minds/connect").json()
    assert not status["available"] and not status["can_connect"]
    assert client.post("/api/minds/connect/start", json={}).status_code == 503
    monkeypatch.setenv("MINDS_MEMBER_PAID", "1")
    assert client.get("/api/minds/connect").json()["available"]


def test_the_platform_stops_at_its_daily_allowance(client, monkeypatch):
    from app import ai, usage

    usage._spent["day"] = -1
    with SessionLocal() as db:
        db.add(AiUsage(created=time.time(), area="test", feature="date_line", model="m", status="ok", total_tokens=500))
        db.commit()
    monkeypatch.setenv("AI_DAILY_TOKEN_LIMIT", "400")
    with pytest.raises(ai.OverAllowance):
        asyncio.run(ai.structured("system", {}, ai.Turn, feature="date_line"))
    usage._spent["day"] = -1
    monkeypatch.setenv("AI_DAILY_TOKEN_LIMIT", "0")  # off
    assert not usage.over_allowance()
    monkeypatch.setenv("AI_DAILY_TOKEN_LIMIT", "")
    assert usage.daily_limit() == usage.DEFAULT_DAILY_TOKENS
