"""Asking for an invitation, and talking to your own twin."""

import pytest
from sqlalchemy import select

import app.ai as ai
import app.auth_flow as auth_flow
import app.early_access as early
from app import resonance
from app.db import InviteRequest, Memory, SessionLocal, User
from app.erasure import erase
from ids import uid


def ask(client, email="new@example.com", adult=True):
    return client.post("/api/early-access", json={"email": email, "adult": adult})


def rows():
    with SessionLocal() as db:
        return [(r.email, r.invited > 0) for r in db.scalars(select(InviteRequest))]


def test_the_list_takes_an_address_once_and_tells_nobody_who_is_a_member(client):
    assert ask(client, "not an address").status_code == 422 and ask(client, adult=False).status_code == 422
    answers = [ask(client, e) for e in ("New@Example.com", "new@example.com ", "maya@demo.soulplex.local")]
    assert {(r.status_code, r.text) for r in answers} == {(200, '{"ok":true}')}
    assert rows() == [("new@example.com", False)]


def test_one_visitor_cannot_fill_the_list(client):
    codes = [ask(client, f"n{i}@example.com").status_code for i in range(12)]
    assert codes[:10] == [200] * 10 and codes[-1] == 429


def test_an_operator_invites_with_a_link_that_works_once(client, login, monkeypatch):
    sent = []
    monkeypatch.setattr(early, "mail_ready", lambda: True)
    monkeypatch.setattr(early, "_deliver", lambda *a, **k: sent.append(a))
    ask(client)
    login("maya")
    with SessionLocal() as db:
        rid = db.scalar(select(InviteRequest.id))
    assert client.post(f"/api/admin/early-access/{rid}/invite").status_code == 403
    login("operator")
    seen = client.get("/api/admin").json()["early_access"]
    assert seen["waiting"] == 1 and seen["people"][0]["email_hint"] == "n•••w@example.com" and "new@" not in str(seen)
    assert client.post(f"/api/admin/early-access/{rid}/invite").status_code == 200
    assert client.post(f"/api/admin/early-access/{rid}/invite").status_code == 409  # not twice by a double tap
    (to, _subject, text), = sent
    assert to == "new@example.com"
    monkeypatch.setenv("INVITE_ONLY", "1")
    from test_hardening import REG

    code = text.split("#invite=")[1].split()[0]
    assert client.post("/api/auth/register", json={**REG, "email": "new@example.com", "invite": code}).status_code == 200
    assert rows() == []  # they joined, so the list forgets them


def test_an_invitation_that_could_not_be_sent_leaves_no_code(client, login, monkeypatch):
    from fastapi import HTTPException

    def down(*_a, **_k):
        raise HTTPException(503, "Email delivery is unavailable. Try again later.")

    monkeypatch.setattr(early, "mail_ready", lambda: True)
    monkeypatch.setattr(early, "_deliver", down)
    ask(client)
    login("operator")
    rid = client.get("/api/admin").json()["early_access"]["people"][0]["id"]
    assert client.post(f"/api/admin/early-access/{rid}/invite").status_code == 503
    assert rows() == [("new@example.com", False)]
    assert client.delete(f"/api/admin/early-access/{rid}").status_code == 200 and rows() == []


def test_leaving_and_time_both_clear_the_list(client):
    with SessionLocal() as db:
        maya = db.get(User, uid("maya"))
        db.add_all([InviteRequest(email=maya.email.lower()), InviteRequest(email="old@example.com", created=1.0)])
        db.commit()
        early.prune(db)
        erase(db, maya)
        db.commit()
    assert rows() == []


@pytest.fixture
def twin(client, login, monkeypatch):
    login("maya")
    with SessionLocal() as db:
        for m in db.scalars(select(Memory).where(Memory.user_id == uid("maya"))):
            m.visibility = "private"
        db.commit()
    client.put("/api/privacy/permissions", json={"grants": {"allow_shareable_facts": True}})

    def fact(content, visibility="shareable", category="interests"):
        r = client.post("/api/memories", json={"category": category, "content": content, "visibility": visibility})
        assert r.status_code == 200, r.text

    def say(text, claims, fact_ids=()):
        async def structured(system, payload, typ, **_):
            if typ is ai.Turn:
                twin.asked = payload
                return ai.Turn(text=text, fact_ids=list(fact_ids)), 1
            return typ(claims=claims(payload)), 1

        async def fine(_text):
            return None

        monkeypatch.setattr(ai, "structured", structured)
        monkeypatch.setattr(ai, "moderate", fine)

    twin.fact, twin.say, twin.ask = fact, say, lambda **b: client.post("/api/twin/ask", json=b)
    return twin


def test_a_twin_with_nothing_to_say_says_so_without_a_model(twin):
    r = twin.ask(question="about").json()
    assert r["empty"] and r["free"]


def test_it_hears_only_what_others_would_hear(twin):
    twin.fact("I sail on Fridays.")
    twin.fact("I am afraid of deep water.", "private")
    twin.say("You sail on Fridays.", lambda p: [{"words": "sail on Fridays", "about": "other", "source": p["approved_facts"][0]["id"]}])
    r = twin.ask(question="about").json()
    assert r["text"] == "You sail on Fridays." and r["used"] == ["I sail on Fridays."]
    assert "deep water" not in str(twin.asked)


def test_what_it_makes_up_never_reaches_its_owner(twin):
    twin.fact("I sail on Fridays.")
    twin.say("You grew up on a boat.", lambda p: [{"words": "grew up on a boat", "about": "self", "source": "none"}])
    r = twin.ask(question="about").json()
    assert "boat" not in r["text"] and "“I sail on Fridays”" in r["text"]


def test_three_questions_a_day_and_the_gaps_are_free(twin):
    twin.fact("I sail on Fridays.")
    twin.say("You sail on Fridays.", lambda p: [])
    codes = [twin.ask(text=f"Question number {i}?").status_code for i in range(4)]
    assert codes == [200, 200, 200, 429]
    gaps = twin.ask(question="gaps").json()
    assert gaps["free"] and "what matters most to you" in gaps["text"] and "hours" not in gaps["text"]


def test_a_recap_asks_for_differences_and_lives_without_them():
    schema = resonance.Assessment.model_json_schema()
    assert "differ" in schema["required"] and set(schema["required"]) == set(schema["properties"])
    empty = {"learned_about_partner": [], "noticed_about_you": [], "growth": ""}
    assert resonance.Assessment(dimensions=[], shared=[], explore=[], for_a=empty, for_b=empty).differ == []


def test_mail_is_really_needed_for_an_invitation(client, login, monkeypatch):
    monkeypatch.delenv("SMTP_HOST", raising=False)
    ask(client)
    login("operator")
    rid = client.get("/api/admin").json()["early_access"]["people"][0]["id"]
    assert not auth_flow.mail_ready() and client.post(f"/api/admin/early-access/{rid}/invite").status_code == 503
