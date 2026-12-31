"""The main event loop must never wait for the database: while it does, nothing else on the site can finish."""

import asyncio
import inspect
import threading
import time

import pytest
from fastapi.routing import APIRoute
from sqlalchemy import event, text

from app.db import SessionLocal, aside, engine
from app.main import app


def test_every_async_route_is_kept_off_the_main_loop():
    wrong = [r.path for r in app.routes if isinstance(r, APIRoute) and inspect.iscoroutinefunction(r.endpoint) and not getattr(r.endpoint, "off_main_loop", False)]
    assert not wrong, f"add @off_main_loop or @on_minds_loop to {wrong}"


def test_a_request_waiting_for_a_row_does_not_stop_the_site(client, login, monkeypatch):
    """One request holds a member's row. An edit that needs the row waits, and everybody else is still served."""
    if engine.dialect.name != "postgresql":
        pytest.skip("SQLite has no row locks")
    login("maya")
    fact = client.get("/api/memories").json()[0]
    holder = SessionLocal()
    holder.execute(text("SELECT id FROM memories WHERE id = :id FOR UPDATE"), {"id": fact["id"]})
    done = {}

    def edit():
        done["edit"] = client.patch("/api/memories/" + fact["id"], json={
            "content": fact["content"], "visibility": fact["visibility"], "status": "approved", "expected_version": fact["version"]})

    thread = threading.Thread(target=edit)
    try:
        thread.start()
        time.sleep(1.5)
        assert not done  # it is waiting
        began = time.monotonic()
        assert client.get("/api/health").status_code == 200
        assert time.monotonic() - began < 2
    finally:
        holder.close()  # lets go of the row
        thread.join(20)
    assert done["edit"].status_code == 200, done["edit"].text


def test_no_query_runs_on_the_main_loop(client, login):
    seen = []

    def look(conn, cursor, statement, *rest):
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return
        if not getattr(aside, "on", False):
            seen.append(statement[:80])

    login("maya")
    fact = client.get("/api/memories").json()[0]
    event.listen(engine, "before_cursor_execute", look)
    try:
        client.patch("/api/memories/" + fact["id"], json={"content": fact["content"], "visibility": "private", "status": "approved", "expected_version": fact["version"]})
        client.post("/api/chat", json={"message": "I love slow Sunday mornings."})
        client.get("/api/me")
    finally:
        event.remove(engine, "before_cursor_execute", look)
    assert not seen, seen[:3]


def test_a_crowd_signing_in_does_not_hold_up_someone_already_in(client, login, monkeypatch):
    """Checking a password is slow on purpose. More people than there are places wait for it here, and a member still saves."""
    from app import main, offloop

    login("maya")
    fact = client.get("/api/memories").json()[0]
    let_go, waiting = threading.Event(), []

    def slow(password, encoded):
        waiting.append(1)
        let_go.wait(30)
        return False

    monkeypatch.setattr(main, "check_password", slow)
    crowd = [threading.Thread(target=client.post, args=("/api/auth/login",), kwargs={"json": {"email": f"crowd{i}@example.com", "password": "not the password"}})
             for i in range(offloop.AT_ONCE + 5)]
    try:
        for t in crowd:
            t.start()
        for _ in range(100):
            if len(waiting) >= 5:
                break
            time.sleep(0.05)
        began = time.monotonic()
        saved = client.patch("/api/memories/" + fact["id"], json={
            "content": fact["content"], "visibility": fact["visibility"], "status": "approved", "expected_version": fact["version"]})
        assert saved.status_code == 200, saved.text
        assert time.monotonic() - began < 5
    finally:
        let_go.set()
        for t in crowd:
            t.join(30)
