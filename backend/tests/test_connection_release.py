"""No request may hold a database connection while it waits on something slow.

The API is one event loop. A handler that parks on an await with a connection checked out can leave the pool empty,
and the next handler's synchronous query then blocks the whole loop, health checks included, until the pool times
out. Fifteen simultaneous sign-ins were enough to freeze a staging server. These tests pin the rule for the
handlers that await hashing or a model.
"""

from sqlalchemy import text

import app.main as main
from app.db import engine


def spy(real, seen, is_async):
    if is_async:
        async def wrapper(*args, **kwargs):
            seen.append(engine.pool.checkedout())
            return await real(*args, **kwargs)
    else:
        def wrapper(*args, **kwargs):
            seen.append(engine.pool.checkedout())
            return real(*args, **kwargs)
    return wrapper


def test_login_does_not_hold_a_connection_while_hashing(client, monkeypatch):
    seen = []
    monkeypatch.setattr(main, "check_password", spy(main.check_password, seen, False))
    r = client.post("/api/auth/login", json={"email": "maya@demo.soulplex.local", "password": "fixture-password-ok"})
    assert r.status_code == 200, r.text
    assert seen and max(seen) == 0, seen
    r = client.post("/api/auth/login", json={"email": "nobody@example.test", "password": "wrong-password-1"})
    assert r.status_code == 401
    assert max(seen) == 0, seen


def test_chat_does_not_hold_a_connection_while_the_model_runs(client, login, monkeypatch):
    seen = []
    monkeypatch.setattr(main, "interview", spy(main.interview, seen, True))
    monkeypatch.setattr(main, "moderate", spy(main.moderate, seen, True))
    login("maya")
    r = client.post("/api/chat", json={"message": "I love slow Sunday mornings and long walks by the sea."})
    assert r.status_code == 200, r.text
    assert seen and max(seen) == 0, seen


def test_a_throttled_sign_in_leaves_no_write_lock_behind(client):
    """A 429 used to leave its quota writes uncommitted until the session was torn down. The next request then waited
    for that lock on the event loop thread, and teardown needs the loop: the server froze until the database timed
    out. Reject without holding anything."""
    import time

    from fastapi import HTTPException
    from starlette.requests import Request

    from app.db import SessionLocal
    from app.main import auth_limit

    request = Request({"type": "http", "headers": [], "client": ("203.0.113.9", 1), "method": "POST", "path": "/"})
    db = SessionLocal()
    try:
        raised = False
        for _ in range(20):  # the per-address-and-email limit is 15
            try:
                auth_limit(request, db, "someone@example.test")
            except HTTPException as exc:
                assert exc.status_code == 429
                raised = True
                break
        assert raised
        # With the throttled session still open, a second connection must be able to write straight away.
        started = time.time()
        with engine.connect() as other:
            other.detach()  # closed afterwards, never reused: the short wait below must not follow it into other tests
            if engine.dialect.name == "postgresql":
                other.exec_driver_sql("SET lock_timeout = '500ms'")
            else:
                other.exec_driver_sql("PRAGMA busy_timeout = 500")
            other.execute(text("UPDATE quotas SET count = count WHERE key LIKE 'auth:%'"))
            other.commit()
        assert time.time() - started < 2
    finally:
        db.close()


def test_the_event_loop_never_waits_for_a_connection():
    """Every connection is out, as when a room full of people opens a page together. A loop that waits here can't
    finish the requests that would return them."""
    import asyncio
    import threading
    import time

    from sqlalchemy import create_engine
    from sqlalchemy.exc import TimeoutError as PoolTimeout

    from app.db import LoopSafePool, url

    small = create_engine(url, poolclass=LoopSafePool, pool_size=1, max_overflow=1, pool_timeout=0.3)
    held = [small.connect(), small.connect()]
    try:
        outcome = []

        def in_a_thread():
            try:
                small.connect().close()
                outcome.append("got one")
            except PoolTimeout:
                outcome.append("waited")

        thread = threading.Thread(target=in_a_thread)
        thread.start()
        thread.join()
        assert outcome == ["waited"]  # the limit still holds for threads

        async def on_the_loop():
            started = time.monotonic()
            with small.connect() as extra:
                extra.execute(text("SELECT 1"))
            return time.monotonic() - started

        assert asyncio.run(on_the_loop()) < 0.25
    finally:
        for connection in held:
            connection.close()
    assert small.pool.checkedout() == 0
    small.connect().close()  # and the pool still works afterwards
    small.dispose()
