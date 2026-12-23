"""The pilot is invite-only: a sign-up uses up one unused, unexpired code, in the same transaction as the account."""

import sys
import threading
import time

import pytest
from sqlalchemy import func, select

import app.auth_flow as auth_flow
import app.main as main
from app.db import Invite, SessionLocal, User
from app.security import digest

NEW = {"name": "Nia", "age_min": 25, "age_max": 40, "intent": "relationship", "city": "Dubai", "gender": "woman", "password": "a-long-password-1", "consent": True}


def code(raw="pilot-code-0123456789", days=1):
    with SessionLocal() as db:
        db.add(Invite(token=digest(raw), expires=time.time() + days * 86400))
        db.commit()
    return raw


def join(client, email="nia@example.com", **over):
    return client.post("/api/auth/register", json={**NEW, "email": email, **over})


def members():
    with SessionLocal() as db:
        return db.scalar(select(func.count()).select_from(User))


@pytest.fixture
def invite_only(monkeypatch):
    monkeypatch.setenv("INVITE_ONLY", "1")


def test_a_code_is_needed_and_works_once(client, invite_only):
    before = members()
    assert client.get("/api/health").json()["invite_only"] is True
    r = join(client)
    assert r.status_code == 403 and "invite" in r.json()["detail"]
    assert join(client, invite="made-up").status_code == 403
    raw = code()
    r = join(client, invite=f"  {raw} ")  # pasted with spaces
    assert r.status_code == 200, r.text
    with SessionLocal() as db:
        assert db.scalar(select(Invite.used_by)) == r.json()["user"]["id"]
    again = join(client, "second@example.com", invite=raw)
    assert again.status_code == 403 and "used" in again.json()["detail"]
    assert members() == before + 1


def test_an_expired_code_is_refused(client, invite_only):
    assert join(client, invite=code(days=-1)).status_code == 403


def test_a_failed_sign_up_gives_the_code_back(client, invite_only):
    first, second = code("first-code-0123456789"), code("second-code-0123456789")
    assert join(client, invite=first).status_code == 200
    assert join(client, invite=second).status_code == 409  # the same email
    assert join(client, invite=second, email="x").status_code == 422
    assert join(client, "other@example.com", invite=second).status_code == 200


def test_two_people_racing_for_one_code(client, invite_only):
    from fastapi.testclient import TestClient

    raw, before, results = code(), members(), []
    gate = threading.Barrier(4)

    def go(i):
        with TestClient(main.app) as c:
            gate.wait()
            results.append(join(c, f"race{i}@example.com", invite=raw).status_code)

    threads = [threading.Thread(target=go, args=(i,)) for i in range(4)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sorted(results) == [200, 403, 403, 403]
    assert members() == before + 1


def test_open_sign_up_still_checks_a_code_that_is_given(client, monkeypatch):
    monkeypatch.setenv("INVITE_ONLY", "0")
    assert client.get("/api/health").json()["invite_only"] is False
    assert join(client, invite="made-up").status_code == 403
    assert join(client).status_code == 200


@pytest.mark.parametrize("value,production,wanted", [(None, True, True), (None, False, False), ("0", True, False), ("1", False, True), ("", True, True), ("maybe", True, True)])
def test_production_is_invite_only_unless_told_otherwise(monkeypatch, value, production, wanted):
    monkeypatch.setattr(auth_flow, "PRODUCTION", production)
    if value is None:
        monkeypatch.delenv("INVITE_ONLY", raising=False)
    else:
        monkeypatch.setenv("INVITE_ONLY", value)
    assert auth_flow.invite_only() is wanted


def test_the_operator_command_makes_codes_and_links(client, invite_only):
    # Runs in this process: the command's own process would open the test database a second time.
    import contextlib, io, runpy

    argv, out = sys.argv, io.StringIO()
    try:
        sys.argv = ["cli", "invite", "--count", "2", "--links"]
        sys.modules.pop("app.cli", None)
        with contextlib.redirect_stdout(out):
            runpy.run_module("app.cli", run_name="__main__")
    finally:
        sys.argv = argv
    links = out.getvalue().split()
    assert len(links) == 2 and all("/#invite=" in x for x in links)
    assert join(client, invite=links[0].split("#invite=")[1]).status_code == 200


def test_a_mail_failure_keeps_the_new_account_and_says_so(client, monkeypatch):
    from fastapi import HTTPException

    def down(*a):
        raise HTTPException(503, "Email delivery is unavailable. Try again later.")

    monkeypatch.setattr(main, "send_auth_email", down)
    r = join(client)
    assert r.status_code == 200 and r.json()["mail_sent"] is False
    assert client.get("/api/me").json()["user"]["email"] == "nia@example.com"  # signed in, so Resend link works


def test_a_slow_mail_server_does_not_stall_everyone_else(client, monkeypatch):
    on_loop = []

    def slow(*a):
        on_loop.append(threading.current_thread() is loop_thread[0])

    loop_thread = []
    real = main.auth_limit
    monkeypatch.setattr(main, "auth_limit", lambda *a: (loop_thread.append(threading.current_thread()), real(*a))[1])
    monkeypatch.setattr(main, "send_auth_email", slow)
    assert join(client).status_code == 200
    assert on_loop == [False]


def test_approval_tells_the_member_once(client, login, monkeypatch):
    sent = []
    monkeypatch.setattr(main, "send_approval_email", sent.append)
    uid = join(client).json()["user"]["id"]
    with SessionLocal() as db:
        db.get(User, uid).email_verified = True
        db.commit()
    login("operator")
    for body in ({"verified": True, "disabled": False}, {"verified": True, "disabled": False}):
        assert client.patch("/api/admin/users/" + uid, json=body).status_code == 200
    assert sent == ["nia@example.com"]


def test_the_approval_email_is_plain_and_points_home(monkeypatch):
    seen = []
    monkeypatch.setenv("SMTP_HOST", "mail.example.test")
    monkeypatch.setenv("SMTP_FROM", "hello@example.test")
    monkeypatch.delenv("SMTP_USERNAME", raising=False)
    monkeypatch.setattr(auth_flow, "_deliver", lambda *a: seen.append(a))
    auth_flow.send_approval_email("nia@example.com")
    address, subject, text = seen[0]
    assert address == "nia@example.com" and "approved" in subject and auth_flow.ORIGIN in text
