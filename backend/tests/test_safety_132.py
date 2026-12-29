"""1.3.2: leaving a shared computer, taking back a block, safety set-up, second dates, and how long a date should be."""

import asyncio
import time

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

import app.alerts as alerts
import app.director as director
from app import ai, rehearse
from app.analytics import second_dates
from app.db import AuthSession, Block, Event, Report, Scene, SessionLocal, User
from app.worker import process_one
from ids import seen, uid


def drain():
    while asyncio.run(process_one()):
        pass


def met(client, login, chat=True):
    """Maya and Arjun have shared profiles and are talking."""
    login("maya")
    sid = client.post("/api/scenes", json={"partner_id": seen(uid("maya"), uid("arjun")), "venue": "cafe"}).json()["id"]
    drain()
    for who in ("maya", "arjun"):
        login(who)
        assert client.put(f"/api/scenes/{sid}/participation", json={"reviewed": True, "decision": "accept"}).status_code == 200
    for who in ("arjun", "maya"):
        login(who)
        client.post(f"/api/scenes/{sid}/chat", json={"start": True})
    return sid


def test_the_server_ends_a_session_that_was_signed_out_offline(client, login):
    login("maya")
    assert client.get("/api/me").status_code == 200
    raw = client.cookies.get("soulplex_session")
    client.cookies.set("soulplex_leaving", "1", domain="testserver.local", path="/")
    assert client.get("/api/me").status_code == 401
    client.cookies.clear()  # whoever sits down next clears the marker and keeps the session cookie
    client.cookies.set("soulplex_session", raw)
    assert client.get("/api/me").status_code == 401
    with SessionLocal() as db:
        assert not db.scalars(select(AuthSession).where(AuthSession.user_id == uid("maya"))).all()
    client.cookies.set("soulplex_leaving", "1", domain="testserver.local", path="/")
    client.cookies.delete("soulplex_session")
    login("arjun")  # and signing in again still works
    assert client.get("/api/me").json()["user"]["name"]


def test_a_member_sees_and_takes_back_their_own_blocks(client, login):
    sid = met(client, login)
    them = seen(uid("maya"), uid("arjun"))
    login("maya")
    assert client.get("/api/blocks").json() == []
    assert client.post("/api/blocks/" + them).status_code == 200
    (row,) = client.get("/api/blocks").json()
    assert row["id"] == them and row["name"] == "Arjun" and row["alias"].startswith("Twin ") and row["since"] > time.time() - 60
    assert uid("arjun") not in str(row) and "email" not in row and "age" not in row
    login("arjun")  # the other person can't see it, or undo it
    assert client.get("/api/blocks").json() == []
    assert client.delete("/api/blocks/" + seen(uid("arjun"), uid("maya"))).status_code == 404
    login("maya")
    assert client.delete("/api/blocks/" + them).status_code == 200
    assert client.get("/api/blocks").json() == [] and client.delete("/api/blocks/" + them).status_code == 404
    # nothing from before the block comes back, to either of them
    for who in ("maya", "arjun"):
        login(who)
        assert sid not in [s["id"] for s in client.get("/api/scenes").json()]
        assert sid not in [s["id"] for s in client.get("/api/dates").json()["dates"]] if "dates" in client.get("/api/dates").json() else True
        assert client.get("/api/scenes/" + sid).status_code == 404
        assert client.get(f"/api/scenes/{sid}/messages").status_code == 404
        assert client.post(f"/api/scenes/{sid}/messages", json={"text": "Hello?"}).status_code in (404, 409)
    # and the pair may meet afresh, as strangers
    login("maya")
    new = client.post("/api/scenes", json={"partner_id": them, "venue": "cafe"}).json()["id"]
    assert new != sid and client.get("/api/scenes/" + new).json()["partner"]["anonymous"]


def test_someone_known_only_as_a_twin_stays_one_in_the_list(client, login):
    login("maya")
    client.post("/api/blocks/" + seen(uid("maya"), uid("arjun")))
    (row,) = client.get("/api/blocks").json()
    assert row["name"] == row["alias"] and "Arjun" not in str(row)


def test_unblocking_doesnt_undo_or_reveal_the_other_persons_block(client, login):
    login("arjun")
    client.post("/api/blocks/" + seen(uid("arjun"), uid("maya")))
    login("maya")
    them = seen(uid("maya"), uid("arjun"))
    client.post("/api/blocks/" + them)
    assert client.delete("/api/blocks/" + them).json() == {"ok": True}
    assert them not in [c["id"] for c in client.get("/api/candidates").json()["candidates"]]
    with SessionLocal() as db:
        assert [(b.owner, b.target) for b in db.scalars(select(Block))] == [(uid("arjun"), uid("maya"))]


def test_the_operator_page_says_what_is_missing_and_tests_the_channel(client, login, monkeypatch):
    for name in ("ALERT_WEBHOOK_URL", "SAFETY_FIRST", "SAFETY_BACKUP"):
        monkeypatch.delenv(name, raising=False)
    login("maya")
    assert client.post("/api/admin/test-alert").status_code == 403
    login("operator")
    s = client.get("/api/admin").json()["safety"]
    assert not s["alerts"] and s["first"] == s["backup"] == ""
    assert client.post("/api/admin/test-alert").status_code == 409
    monkeypatch.setenv("ALERT_WEBHOOK_URL", "https://hooks.example.test/x")
    monkeypatch.setenv("SAFETY_FIRST", "Someone")
    alerts.beat()
    s = client.get("/api/admin").json()["safety"]
    assert s["alerts"] and s["worker_alerts"] and s["first"] == "Someone"
    assert "alerts" not in client.get("/api/health/worker").json()
    monkeypatch.setattr(alerts, "_post", lambda url, text: False)
    assert client.post("/api/admin/test-alert").status_code == 502
    monkeypatch.setattr(alerts, "_post", lambda url, text: True)
    assert client.post("/api/admin/test-alert").status_code == 200


def test_coming_back_means_they_chose_to():
    now, day = 1_800_000_000, 86400
    with SessionLocal() as db:
        for m in (Scene, Event):
            db.query(m).delete()

        def date(a, b, days_ago, status="completed"):
            db.add(Scene(a=a, b=b, venue="cafe", status=status, a_version=1, b_version=1, created=now - days_ago * day))

        date("chose", "x1", 20); date("chose", "x2", 18)
        date("same-sitting", "x3", 20); date("same-sitting", "x4", 19.9)
        date("too-late", "x5", 30); date("too-late", "x6", 10)
        date("x7", "invited", 20); db.add(Event(user_id="invited", kind="invite_accepted", created=now - 18 * day))
        date("new", "x8", 2); date("new", "x9", 1)
        db.flush()
        r = second_dates(db, {"chose", "same-sitting", "too-late", "invited", "new"}, now)
        db.rollback()
    assert r == {"went_on_one": 5, "a_week_ago": 4, "chose_another": 1, "only_accepted": 1, "neither": 2, "rate_chose": 25}


def test_a_member_can_say_the_date_was_too_short(client, login):
    login("maya")
    sid = client.post("/api/scenes", json={"partner_id": seen(uid("maya"), uid("arjun")), "venue": "cafe"}).json()["id"]
    drain()
    send = lambda answers: client.post(f"/api/scenes/{sid}/representation", json={"rating": "yes", "answers": answers}).status_code
    assert send({"length": "short", "natural": "yes"}) == 200
    assert send({"length": "yes"}) == 422 and send({"natural": "short"}) == 422


def test_a_rehearsal_can_run_longer_and_members_dates_stay_at_eight(monkeypatch):
    assert len(director.BEATS) == 8 and len(director.LONGER) == 12
    assert "Close" in director.direction(12, total=12) and "Close" in director.direction(8)
    a, b = rehearse.couples(1)[0]

    async def line(spec, stage, actor, lines, turn, other="", total=8):
        return ai.Turn(text=f"Line {turn} of {total}.", fact_ids=[]), 1

    monkeypatch.setattr(ai, "_line", line)
    for n in (8, 12):
        out, _ = asyncio.run(ai.run_dialogue("cafe", a, b, messages=n))
        assert len(out["dialogue"]) == n and [x["stage"] for x in out["dialogue"]] == sorted(x["stage"] for x in out["dialogue"])
        assert {x["stage"] for x in out["dialogue"]} == {0, 1, 2, 3}
    out, _ = asyncio.run(ai.run_dialogue("cafe", a, b))
    assert len(out["dialogue"]) == 8


def test_the_worker_waits_for_a_database_that_went_away(monkeypatch):
    """One failed look used to end the worker, and every date under way with it."""
    from sqlalchemy.exc import OperationalError

    import app.worker as worker

    def gone(*args):
        raise OperationalError("select", {}, Exception("server closed the connection"))

    async def at_once(seconds):
        return None

    monkeypatch.setattr(worker.date_lease, "claim", gone)
    monkeypatch.setattr(worker.asyncio, "sleep", at_once)
    assert asyncio.run(worker.process_one()) is None
    monkeypatch.setattr(worker.date_lease, "abandon", gone)
    worker.abandon("a-date", 1.0)  # its lease will close it


def test_other_worker_faults_still_stop_it(monkeypatch):
    import app.worker as worker

    def broken():
        raise KeyError("a real fault")

    monkeypatch.setattr(worker.date_lease, "claim", broken)
    with pytest.raises(KeyError):
        asyncio.run(worker.process_one())
