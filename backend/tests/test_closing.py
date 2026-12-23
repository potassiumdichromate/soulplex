"""What must still reach a Mind when Hello Minds was not configured at the moment it was asked for, and what members
are told when something they can't pay for has run out."""

import httpx
import pytest
from sqlalchemy import select

import app.ai as ai
import app.main as main
import app.minds as minds
import app.worker as worker
from app.db import Memory, MindLink, MindTask, Scene, SessionLocal
from app.mind_sync import enqueue, process_outbox
from test_audit import date, finish, grant, person, texts, two_minds  # noqa: F401
from test_minds import fake, run  # noqa: F401


@pytest.fixture()
def member(client, login, fake):  # noqa: F811
    """Maya with a Mind that was taught. Returns (her id, her Mind's id)."""
    login("maya")
    grant(client, allow_external_minds=True)
    run(process_outbox())
    run(process_outbox())
    with SessionLocal() as db:
        u = person(db, "maya")
        assert not db.scalars(select(MindTask).where(MindTask.status == "pending")).all()  # nothing left over to do the job by luck
        assert u.mind_id and db.get(MindLink, u.id).persona_hash
        return u.id, u.mind_id


def key_gone(monkeypatch):
    monkeypatch.delenv("MINDS_BUILDER_API_KEY")


def key_back(monkeypatch):
    monkeypatch.setenv("MINDS_BUILDER_API_KEY", "test-builder-key")
    run(process_outbox())
    run(process_outbox())


def test_a_no_said_while_the_key_is_missing_is_carried_out_later(client, member, fake, monkeypatch):  # noqa: F811
    me, mind = member
    key_gone(monkeypatch)
    grant(client, allow_external_minds=False)
    before = len(fake.calls)
    run(process_outbox())
    assert len(fake.calls) == before and fake.minds[mind]["isEnabled"]  # nothing can be sent without a key
    key_back(monkeypatch)
    assert texts(fake, "soul-" + me)[-1] == minds.FORGET and not fake.minds[mind]["isEnabled"]


def test_withdrawing_everything_while_the_key_is_missing_is_carried_out_later(client, member, fake, monkeypatch):  # noqa: F811
    me, mind = member
    key_gone(monkeypatch)
    assert client.post("/api/privacy/revoke").status_code == 200
    key_back(monkeypatch)
    assert texts(fake, "soul-" + me)[-1] == minds.FORGET and not fake.minds[mind]["isEnabled"]


def test_deleting_an_account_while_the_key_is_missing_is_carried_out_later(client, member, fake, monkeypatch):  # noqa: F811
    me, mind = member
    key_gone(monkeypatch)
    assert client.request("DELETE", "/api/account", json={"confirmation": "DELETE", "password": "fixture-password-ok"}).status_code == 200
    key_back(monkeypatch)
    assert texts(fake, "soul-" + me)[-1] == minds.FORGET and not fake.minds[mind]["isEnabled"]


@pytest.mark.parametrize("how", ["delete", "private", "sharing off", "profile cleared", "range"])
def test_a_fact_taken_back_while_the_key_is_missing_is_taken_back_later(client, member, fake, monkeypatch, how):  # noqa: F811
    me, mind = member
    if how == "profile cleared":
        assert client.put("/api/about", json={"job": "a lighthouse keeper"}).status_code == 200
        run(process_outbox())
        assert "lighthouse keeper" not in texts(fake, "soul-" + me)[-1]
        job = next(m for m in client.get("/api/memories").json() if m["source_id"] == "about:job")
        assert job["visibility"] == "private"
        assert client.patch("/api/memories/" + job["id"], json={
            "content": job["content"], "status": "approved", "visibility": "shareable",
            "expected_version": job["version"]}).status_code == 200
        run(process_outbox())
        taken = "lighthouse keeper"
    else:
        m = next(x for x in client.get("/api/memories").json() if x["visibility"] == "shareable" and x["status"] == "approved")
        taken = m["content"]
    if how == "range":
        taken = "with people aged 21 to 38"
    assert taken in texts(fake, "soul-" + me)[-1]
    key_gone(monkeypatch)
    if how == "delete":
        client.delete("/api/memories/" + m["id"])
    elif how == "private":
        client.patch("/api/memories/" + m["id"], json={"content": m["content"], "visibility": "private", "status": "approved", "expected_version": m["version"]})
    elif how == "sharing off":
        grant(client, allow_shareable_facts=False)
    elif how == "range":
        client.put("/api/onboarding/range", json={"age_min": 30, "age_max": 40, "city": "Dubai"})
    else:
        client.put("/api/about", json={})
    key_back(monkeypatch)
    last = texts(fake, "soul-" + me)[-1]
    assert "SOULPLEX PERSONA" in last and taken not in last


def test_changing_their_mind_again_before_the_key_is_back_leaves_the_mind_on_and_taught(client, member, fake, monkeypatch):  # noqa: F811
    me, mind = member
    key_gone(monkeypatch)
    grant(client, allow_external_minds=False)
    grant(client, allow_external_minds=True)
    key_back(monkeypatch)
    assert fake.minds[mind]["isEnabled"] and minds.FORGET not in texts(fake, "soul-" + me)


def test_a_yes_after_a_carried_out_no_is_taught_again(client, member, fake, monkeypatch):  # noqa: F811
    me, mind = member
    grant(client, allow_external_minds=False)
    run(process_outbox())
    key_gone(monkeypatch)
    grant(client, allow_external_minds=True)
    key_back(monkeypatch)
    assert fake.minds[mind]["isEnabled"] and "SOULPLEX PERSONA" in texts(fake, "soul-" + me)[-1]


def test_nothing_is_created_or_connected_from_a_time_without_a_key(client, login, monkeypatch):
    key = "MINDS_BUILDER_API_KEY"
    monkeypatch.delenv(key, raising=False)
    login("maya")
    grant(client, allow_external_minds=True)
    with SessionLocal() as db:
        for kind in ("awaken", "link_pair", "connect"):
            assert enqueue(db, person(db, "maya").id, kind, coalesce=False) is None
        db.commit()
        assert not db.scalars(select(MindTask)).all()


# What members are told ------------------------------------------------------------------------


def blames_the_member(text):
    return any(word in text.lower() for word in ("top up", "top it up", "balance", "credits", "api key"))


def test_a_date_without_cognition_does_not_ask_the_members_to_pay(two_minds, monkeypatch, caplog):  # noqa: F811
    two_minds.credits = 0
    minds._credit_cache.clear()
    monkeypatch.delenv("AI_MODEL")
    s = finish(two_minds.sid)
    assert s.status == "failed" and "Cognition" in s.error and "later" in s.error
    assert not blames_the_member(s.error)
    assert "mind_failure" in caplog.text and "out_of_cognition" in caplog.text  # the operator is told instead


def test_an_empty_ai_balance_is_the_operators_to_fix(client, login, monkeypatch, caplog):
    monkeypatch.setenv("AI_PROVIDER", "0g")
    for name in ("MODERATION_API_KEY", "MODERATION_PROVIDER", "AI_BASE_URL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(ai, "transport", httpx.MockTransport(lambda r: httpx.Response(402, json={"error": {"code": "insufficient_balance"}})))
    monkeypatch.setattr(main, "moderate", ai.moderate)
    login("maya")
    r = client.post("/api/memories", json={"category": "values", "content": "I value patience."})
    assert r.status_code == 503 and "later" in r.json()["detail"] and not blames_the_member(r.json()["detail"])
    assert "reason=no_balance" in caplog.text
    with SessionLocal() as db:
        assert not db.scalar(select(Memory).where(Memory.content == "I value patience."))  # still never saved unscreened


def test_an_empty_ai_balance_during_a_date_is_told_the_same_way(client, monkeypatch):
    async def empty(*a):
        raise ai.OutOfBalance(ai.BUSY)

    monkeypatch.setattr(worker, "run_dialogue", empty)
    with SessionLocal() as db:
        sid = date(db, person(db, "maya"), person(db, "arjun"), "queued")
    s = finish(sid)
    assert isinstance(s, Scene) and s.status == "failed" and s.error == ai.BUSY and not blames_the_member(s.error)
