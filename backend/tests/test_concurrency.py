"""Things that happen at the same moment: two workers on one queue, both people saying yes at once, the same invitation
sent twice, and a withdrawal that lands while a date is being saved. CI runs these on SQLite and on PostgreSQL."""

import asyncio
import threading
import time

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text, update

import app.worker as worker
from app.db import Memory, Participation, Scene, SessionLocal, User, engine
from app.main import app
from ids import seen, uid
from operator_proof import prove

POSTGRES = engine.dialect.name == "postgresql"
# Somebody here is waiting for a lock. Only in this database: other tests may be running on the same server.
WAITING = "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() AND wait_event_type = 'Lock'"


def member(persona):
    """A separate browser for one member, with its own session."""
    c = TestClient(app)
    r = c.post("/api/auth/login", json={"email": persona + "@demo.soulplex.local", "password": "fixture-password-ok"})
    assert r.status_code == 200, r.text
    c.headers["X-CSRF-Token"] = r.json()["csrf"]
    return c


def together(*calls):
    """Run each call on its own thread, released at the same instant. Returns their results in order."""
    start, out = threading.Barrier(len(calls)), [None] * len(calls)

    def run(i, call):
        start.wait()
        out[i] = call()

    threads = [threading.Thread(target=run, args=(i, c)) for i, c in enumerate(calls)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(60)
    return out


def drain():
    while asyncio.run(worker.process_one()):
        pass


def test_two_workers_never_run_the_same_date(client, monkeypatch):
    runs, real = [], worker.run_dialogue

    async def counted(venue, a, b, sid):
        runs.append(sid)
        await asyncio.sleep(0.05)  # long enough for the other worker to try to take it
        return await real(venue, a, b, sid)

    monkeypatch.setattr(worker, "run_dialogue", counted)
    maya = member("maya")
    queued = []
    for name in ("arjun", "karan", "omar"):
        r = maya.post("/api/scenes", json={"partner_id": seen(uid("maya"), uid(name)), "venue": "cafe"})
        if r.status_code == 200:
            queued.append(r.json()["id"])
    assert len(queued) >= 2

    def work():
        while asyncio.run(worker.process_one()):
            pass

    together(work, work, work)
    assert sorted(runs) == sorted(queued)  # each date ran once
    with SessionLocal() as db:
        assert {db.get(Scene, s).status for s in queued} == {"completed"}


def test_both_saying_yes_at_the_same_moment_reveals_once(client):
    maya, arjun = member("maya"), member("arjun")
    sid = maya.post("/api/scenes", json={"partner_id": seen(uid("maya"), uid("arjun")), "venue": "cafe"}).json()["id"]
    drain()
    say_yes = lambda c: c.put(f"/api/scenes/{sid}/participation", json={"reviewed": True, "decision": "accept"})
    results = together(lambda: say_yes(maya), lambda: say_yes(arjun))
    assert [r.status_code for r in results] == [200, 200], [r.text for r in results]
    assert maya.get(f"/api/scenes/{sid}").json()["revealed"] and arjun.get(f"/api/scenes/{sid}").json()["revealed"]
    with SessionLocal() as db:
        assert {p.decision for p in db.scalars(select(Participation).where(Participation.scene_id == sid))} == {"accept"}


def test_the_same_invitation_sent_twice_at_once_is_one_date(client):
    first, second = member("maya"), member("maya")
    body = {"partner_id": seen(uid("maya"), uid("arjun")), "venue": "walk"}
    results = together(lambda: first.post("/api/scenes", json=body), lambda: second.post("/api/scenes", json=body))
    assert [r.status_code for r in results] == [200, 200], [r.text for r in results]
    assert results[0].json()["id"] == results[1].json()["id"]
    with SessionLocal() as db:
        assert len(db.scalars(select(Scene).where(Scene.venue == "walk")).all()) == 1


def test_a_withdrawal_during_the_reply_wins(client, monkeypatch):
    """Withdrawn while the twins talk: the date is never kept."""
    maya_id = uid("maya")

    async def withdraw_midway(venue, a, b, sid):
        out = await real(venue, a, b, sid)
        with SessionLocal() as db:
            fact = db.scalar(select(Memory).where(Memory.user_id == maya_id, Memory.visibility == "shareable"))
            fact.visibility = "private"
            db.execute(update(User).where(User.id == maya_id).values(memory_version=User.memory_version + 1))
            db.commit()
        return out

    real = worker.run_dialogue
    monkeypatch.setattr(worker, "run_dialogue", withdraw_midway)
    maya = member("maya")
    sid = maya.post("/api/scenes", json={"partner_id": seen(maya_id, uid("arjun")), "venue": "cafe"}).json()["id"]
    drain()
    with SessionLocal() as db:
        s = db.get(Scene, sid)
        assert s.status == "failed" and not s.output


@pytest.mark.skipif(not POSTGRES, reason="row locks need PostgreSQL; SQLite runs one writer at a time")
def test_a_withdrawal_that_lands_during_the_final_save_is_seen(client):
    """The worker locks both people before its last check, so a withdrawal committing at that moment is either seen
    or waits until the date is saved (and then closes it). It can never slip in between."""
    maya_id = uid("maya")
    maya = member("maya")
    sid = maya.post("/api/scenes", json={"partner_id": seen(maya_id, uid("arjun")), "venue": "cafe"}).json()["id"]
    # Another member's browser is mid-withdrawal: it holds Maya's row and has changed a fact, not yet committed.
    other = engine.connect()
    tx = other.begin()
    other.execute(select(User.id).where(User.id == maya_id).with_for_update())
    other.execute(
        update(Memory)
        .where(Memory.id == select(Memory.id).where(Memory.user_id == maya_id, Memory.visibility == "shareable").limit(1).scalar_subquery())
        .values(visibility="private")
    )
    other.execute(update(User).where(User.id == maya_id).values(memory_version=User.memory_version + 1))
    done = threading.Event()
    job = threading.Thread(target=lambda: (asyncio.run(worker.process_one()), done.set()))
    job.start()
    # Wait until the worker is waiting on the lock, at its final save.
    with engine.connect() as watch:
        for _ in range(200):
            waiting = watch.execute(text(WAITING)).scalar()
            if waiting:
                break
            watch.rollback()  # PostgreSQL shows one transaction the same list every time
            time.sleep(0.05)
    assert waiting and not done.is_set()
    tx.commit()
    other.close()
    job.join(30)
    with SessionLocal() as db:
        s = db.get(Scene, sid)
        assert s.status == "failed" and not s.output


STOPPING = {
    "she withdraws": ("maya", lambda c: c.post("/api/privacy/revoke")),
    "she is suspended": ("operator", lambda c: c.patch("/api/admin/users/" + uid("maya"), json={"verified": True, "disabled": True})),
}


@pytest.mark.skipif(not POSTGRES, reason="row locks need PostgreSQL; SQLite runs one writer at a time")
@pytest.mark.parametrize("what", STOPPING)
def test_stopping_and_saving_a_date_never_wait_for_each_other(client, monkeypatch, what):
    """The worker holds the date and is about to ask for its two people. A withdrawal has just changed the row of one
    of them and now needs the date. Each would wait for the other until PostgreSQL cancelled one of the two: the withdrawal
    must go through, and the date must end because of it, not as a failure."""
    maya = member("maya")
    sid = maya.post("/api/scenes", json={"partner_id": seen(uid("maya"), uid("arjun")), "venue": "cafe"}).json()["id"]
    who, stop = STOPPING[what]
    browser = maya if who == "maya" else member(who)
    if who == "operator":
        prove(browser)
    real, answers, threads = worker.date_lease.locked_claim, [], []

    def locked_claim(db, *claim):
        held = real(db, *claim)
        if not threads:
            threads.append(threading.Thread(target=lambda: answers.append(stop(browser))))
            threads[0].start()
            with engine.connect() as watch:
                for _ in range(200):
                    if watch.execute(text(WAITING)).scalar():
                        break
                    watch.rollback()
                    time.sleep(0.05)
                else:
                    raise AssertionError("nobody came to wait for the date")
        return held

    monkeypatch.setattr(worker.date_lease, "locked_claim", locked_claim)
    drain()
    threads[0].join(30)
    assert answers and answers[0].status_code == 200, answers and answers[0].text
    with SessionLocal() as db:
        s = db.get(Scene, sid)
        assert s.status == "failed" and not s.output and s.error.startswith("Something changed while they were talking"), s.error
