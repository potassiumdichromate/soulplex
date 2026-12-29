"""Someone deletes their account at the very moment another person starts a date with them, writes to them or blocks
them, or while they save something themselves in a second tab. Whichever comes first, nothing may stay behind."""

import time

import pytest
from sqlalchemy import or_, select

import app.erasure as erasure
import app.main as main
from app.db import Base, DirectMessage, Participation, Scene, SessionLocal, Setting, User, engine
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
    for _ in range(5):
        r = client.request("DELETE", "/api/account", json={"confirmation": "DELETE", "password": "fixture-password-ok"})
        if r.status_code != 503 or engine.dialect.name == "postgresql":
            break
        time.sleep(0.3)  # SQLite, one writer at a time: "busy, try again", so they do. PostgreSQL has to manage it at once.
    assert r.status_code == 200, r.text


def left_behind(user_id):
    with SessionLocal() as db:
        assert db.get(User, user_id) is None
        dates = set(db.scalars(select(Scene.id)))
        return (
            [s.id for s in db.scalars(select(Scene).where(or_(Scene.a == user_id, Scene.b == user_id)))]
            + [p.id for p in db.scalars(select(Participation)) if p.scene_id not in dates]
            + [m.content for m in db.scalars(select(DirectMessage)) if m.scene_id not in dates]
            + [s.key for s in db.scalars(select(Setting)) if user_id in s.key]
            + [
                (table.name, column.name)
                for table in Base.metadata.sorted_tables
                for column in table.columns
                if column.name in ("user_id", "owner", "sender_id") or (table.name, column.name) == ("blocks", "target")
                for _ in db.execute(select(column).where(column == user_id))
            ]
        )


def test_a_date_is_not_started_with_someone_who_has_just_left(client, monkeypatch):
    arjun, maya = leaver("arjun"), member("maya")
    gone, partner = uid("arjun"), seen(uid("maya"), uid("arjun"))
    real, left = main.quota, []

    def quota(db, key, limit, *why):  # they were eligible a moment ago, when this request looked
        if key.startswith("scene:") and not left:
            left.append(leave(arjun))
        return real(db, key, limit, *why)

    monkeypatch.setattr(main, "quota", quota)
    r = maya.post("/api/scenes", json={"partner_id": partner, "venue": "cafe"})
    assert left and r.status_code == 409, r.text
    assert left_behind(gone) == []


@postgres
def test_a_date_started_during_the_deletion_goes_with_it(client, monkeypatch):
    arjun, maya = leaver("arjun"), member("maya")
    gone, partner = uid("arjun"), seen(uid("maya"), uid("arjun"))
    real, started = erasure._erase_rows, []

    def erase_rows(db, user_id):
        real(db, user_id)
        if not started:  # their dates have been deleted, the account not yet
            started.append(maya.post("/api/scenes", json={"partner_id": partner, "venue": "cafe"}).status_code)

    monkeypatch.setattr(erasure, "_erase_rows", erase_rows)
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


@pytest.fixture
def during(monkeypatch):
    """Runs something else at the moment a request writes its last line in the log, just before it saves."""

    def arrange(kind, action):
        real, done = main.log, []

        def log(db, user, what, resource=""):
            if what == kind and not done:
                done.append(1)
                action()
            real(db, user, what, resource)

        monkeypatch.setattr(main, "log", log)
        return done

    return arrange


@postgres
def test_someone_who_has_just_left_is_not_blocked(client, during):
    arjun, maya = leaver("arjun"), member("maya")
    gone, shown = uid("arjun"), seen(uid("maya"), uid("arjun"))
    done = during("blocked", lambda: leave(arjun))
    r = maya.post(f"/api/blocks/{shown}")
    assert done and r.status_code == 404, r.text
    assert left_behind(gone) == []
    assert maya.get("/api/me").status_code == 200


@postgres
def test_a_note_saved_in_a_second_tab_is_not_kept(client, monkeypatch):
    first, second, gone = leaver("arjun"), member("arjun"), uid("arjun")
    real, done = main.same_fact, []

    def same_fact(*args):  # the second tab has been let in and is about to save
        if not done:
            done.append(leave(first))
        return real(*args)

    monkeypatch.setattr(main, "same_fact", same_fact)
    r = second.post("/api/memories", json={"category": "interests", "content": "I collect old maps"})
    assert done and r.status_code == 401, r.text
    assert left_behind(gone) == []


@postgres
def test_a_report_does_not_name_a_reporter_who_left(client, during):
    first, second, gone = leaver("arjun"), member("arjun"), uid("arjun")
    done = during("report", lambda: leave(first))
    r = second.post("/api/reports", json={"target_id": seen(gone, uid("maya")), "reason": "They were rude to me"})
    assert done and r.status_code == 401, r.text
    assert left_behind(gone) == []


def test_signing_in_while_the_account_is_deleted(client, monkeypatch):
    arjun, gone, real, done = leaver("arjun"), uid("arjun"), main.check_password, []

    def check(password, encoded):
        ok = real(password, encoded)
        if not done:
            done.append(1)
            leave(arjun)
        return ok

    monkeypatch.setattr(main, "check_password", check)
    r = client.post("/api/auth/login", json={"email": "arjun@demo.soulplex.local", "password": "fixture-password-ok"})
    assert r.status_code == 401, r.text
    assert left_behind(gone) == []


@pytest.mark.parametrize("what", ["note", "block"])
def test_saves_at_the_same_moment_as_the_deletion(client, what):
    """No order arranged: the two just start together, a few times over."""
    leaving = {p: leaver(p) for p in ("arjun", "kabir", "rohan")}
    maya, me = member("maya"), uid("maya")
    for persona, first in leaving.items():
        second, gone = member(persona), uid(persona)
        if what == "note":
            save = lambda: second.post("/api/memories", json={"category": "interests", "content": "I collect old maps"})  # noqa: E731
        else:
            save = lambda: maya.post(f"/api/blocks/{seen(me, gone)}")  # noqa: E731
        saved, _ = together(save, lambda: leave(first))
        assert saved.status_code in (200, 401, 404, 409), saved.text
        assert left_behind(gone) == []
