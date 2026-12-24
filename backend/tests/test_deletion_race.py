"""Someone deletes their account at the very moment another person starts a date with them or writes to them.
Whichever comes first, nothing of the date may stay behind."""

import time

import pytest
from sqlalchemy import or_, select

import app.erasure as erasure
import app.main as main
from app.db import DirectMessage, Event, Participation, Scene, SessionLocal, Setting, User, engine
from ids import seen, uid
from test_concurrency import drain, member, together

postgres = pytest.mark.skipif(engine.dialect.name != "postgresql", reason="SQLite lets one request write at a time")


def leaver(persona):
    """A signed-in member who may delete their account (demo identities may not)."""
    with SessionLocal() as db:
        db.get(User, uid(persona)).synthetic = False
        db.commit()
    return member(persona)


def leave(client):
    r = client.request("DELETE", "/api/account", json={"confirmation": "DELETE", "password": "fixture-password-ok"})
    assert r.status_code == 200, r.text


def left_behind(user_id):
    with SessionLocal() as db:
        assert db.get(User, user_id) is None
        dates = set(db.scalars(select(Scene.id)))
        return (
            [s.id for s in db.scalars(select(Scene).where(or_(Scene.a == user_id, Scene.b == user_id)))]
            + [p.id for p in db.scalars(select(Participation)) if p.scene_id not in dates]
            + [m.content for m in db.scalars(select(DirectMessage)) if m.scene_id not in dates]
            + [e.kind for e in db.scalars(select(Event).where(Event.user_id == user_id))]
            + [s.key for s in db.scalars(select(Setting)) if user_id in s.key]
        )


def test_a_date_is_not_started_with_someone_who_has_just_left(client, monkeypatch):
    arjun, maya = leaver("arjun"), member("maya")
    gone, partner = uid("arjun"), seen(uid("maya"), uid("arjun"))
    real, left = main.quota, []

    def quota(db, key, limit):  # they were eligible a moment ago, when this request looked
        if key.startswith("scene:") and not left:
            left.append(leave(arjun))
        return real(db, key, limit)

    monkeypatch.setattr(main, "quota", quota)
    r = maya.post("/api/scenes", json={"partner_id": partner, "venue": "cafe"})
    assert left and r.status_code == 409, r.text
    assert left_behind(gone) == []


@postgres
def test_a_date_started_during_the_deletion_goes_with_it(client, monkeypatch):
    arjun, maya = leaver("arjun"), member("maya")
    gone, partner = uid("arjun"), seen(uid("maya"), uid("arjun"))
    real, started = erasure.fingerprint, []

    def fingerprint(user_id):  # their dates have been deleted, the account not yet
        if not started:
            started.append(maya.post("/api/scenes", json={"partner_id": partner, "venue": "cafe"}).status_code)
        return real(user_id)

    monkeypatch.setattr(erasure, "fingerprint", fingerprint)
    leave(arjun)
    assert started == [200]
    assert left_behind(gone) == []


def test_a_message_sent_during_the_deletion_goes_with_it(client, monkeypatch):
    arjun, maya = leaver("arjun"), member("maya")
    gone = uid("arjun")
    sid = maya.post("/api/scenes", json={"partner_id": seen(uid("maya"), gone), "venue": "cafe"}).json()["id"]
    drain()
    for c in (maya, arjun):
        assert c.put(f"/api/scenes/{sid}/participation", json={"reviewed": True, "decision": "accept"}).status_code == 200
    for c in (maya, arjun):
        assert c.post(f"/api/scenes/{sid}/chat", json={"start": True}).status_code == 200
    real, writing = main.log, []

    def log(db, user, kind, resource=""):
        real(db, user, kind, resource)
        if kind == "direct_message":
            writing.append(1)
            time.sleep(0.6)

    def leave_meanwhile():
        while not writing:
            time.sleep(0.01)
        leave(arjun)

    monkeypatch.setattr(main, "log", log)
    sent, _ = together(lambda: maya.post(f"/api/scenes/{sid}/messages", json={"text": "See you on Sunday"}), leave_meanwhile)
    assert sent.status_code == 200, sent.text
    assert left_behind(gone) == []
    assert maya.get("/api/scenes").status_code == 200
    assert maya.post(f"/api/scenes/{sid}/messages", json={"text": "Hello?"}).status_code == 404
