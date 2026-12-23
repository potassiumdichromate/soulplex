import asyncio
import time

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import TimeoutError

from app import date_lease, worker
from app.db import Scene, SessionLocal, Setting, LoopSafePool, url
from ids import seen, uid


def queued(client, login):
    login("maya")
    r = client.post("/api/scenes", json={"partner_id": seen(uid("maya"), uid("arjun")), "venue": "cafe"})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def test_expired_date_fails_without_replaying(client, login):
    sid = queued(client, login)
    assert date_lease.claim()[0] == sid
    with SessionLocal() as db:
        db.get(Setting, date_lease.PREFIX + sid).value = str(time.time() - 1)
        db.commit()
    assert date_lease.claim() is None
    with SessionLocal() as db:
        s = db.get(Scene, sid)
        assert s.status == "failed" and not s.dedupe_key and not s.output
        assert db.get(Setting, date_lease.PREFIX + sid) is None
    assert client.get("/api/scenes/" + sid).json()["status"] == "failed"


def test_renew_keeps_running_date_and_old_generation_cannot_write(client, login):
    sid = queued(client, login)
    _, start = date_lease.claim()
    assert date_lease.renew(sid, start)
    assert not date_lease.renew(sid, start - 1)
    date_lease.abandon(sid, start - 1)
    with SessionLocal() as db:
        assert db.get(Scene, sid).status == "running"
        date_lease.recover(db)
        assert db.get(Scene, sid).status == "running"
    assert not date_lease.claim()


def test_late_provider_output_cannot_publish(client, login, monkeypatch):
    sid = queued(client, login)
    real = worker.run_dialogue

    async def expired(*args):
        result = await real(*args)
        with SessionLocal() as db:
            db.get(Setting, date_lease.PREFIX + sid).value = str(time.time() - 1)
            db.commit()
            date_lease.recover(db)
        return result

    monkeypatch.setattr(worker, "run_dialogue", expired)
    assert asyncio.run(worker.process_one())
    with SessionLocal() as db:
        s = db.get(Scene, sid)
        assert s.status == "failed" and not s.output


def test_cancelled_worker_releases_date_promptly(client, login, monkeypatch):
    sid = queued(client, login)

    async def cancel():
        entered = asyncio.Event()
        async def slow(*args):
            entered.set()
            await asyncio.sleep(60)
        monkeypatch.setattr(worker, "run_dialogue", slow)
        task = asyncio.create_task(worker.process_one())
        await asyncio.wait_for(entered.wait(), 5)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(cancel())
    with SessionLocal() as db:
        assert db.get(Scene, sid).status == "failed"
        assert db.get(Setting, date_lease.PREFIX + sid) is None


def test_pool_emergency_reserve_is_bounded():
    e = create_engine(url, poolclass=LoopSafePool, pool_size=1, max_overflow=1)
    held = [e.connect(), e.connect()]
    async def overflow():
        extra = [e.connect(), e.connect()]
        try:
            assert e.pool.checkedout() == 4
            with pytest.raises(TimeoutError):
                e.connect()
        finally:
            for conn in extra:
                conn.close()
    try:
        asyncio.run(overflow())
    finally:
        for conn in held:
            conn.close()
        e.dispose()


def test_overload_returns_retryable_503(client, monkeypatch):
    import app.main as main
    def busy(*args):
        raise TimeoutError("internal pool details")
    monkeypatch.setattr(main, "me", busy)
    response = client.get("/api/memories")
    assert response.status_code == 503
    assert response.headers["Retry-After"] == "5"
    assert "internal" not in response.text
