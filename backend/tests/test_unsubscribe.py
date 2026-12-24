"""Turning update emails off from the email itself: no sign-in, no accident, and only that."""

import re

import pytest

import app.updates as updates
from app.db import Setting, SessionLocal, User
from ids import uid


@pytest.fixture()
def mail(client, monkeypatch):
    monkeypatch.setattr(updates, "mail_ready", lambda: True)
    with SessionLocal() as db:
        u = db.get(User, uid("arjun"))
        u.synthetic, u.studio = False, {**(u.studio or {}), "email_updates": True}
        db.commit()
        made = updates.prepare(db, u.id, "back", "s1")
        db.commit()
    return made


def on():
    with SessionLocal() as db:
        return bool(db.get(User, uid("arjun")).studio.get("email_updates"))


def path(mail):
    return re.search(r"/api/emails/off\?\S+", mail[2]).group(0)


def test_the_link_asks_first_and_the_button_works_signed_out(client, mail):
    client.cookies.clear()
    page = client.get(path(mail))
    assert page.status_code == 200 and "<form" in page.text and on()  # a scanner opening it changes nothing
    assert client.post(path(mail)).status_code == 200 and not on()
    with SessionLocal() as db:
        assert updates.prepare(db, uid("arjun"), "back", "s2") is None


def test_mail_apps_can_offer_one_click(client, mail):
    headers = mail[3]
    assert headers["List-Unsubscribe-Post"] == "List-Unsubscribe=One-Click" and path(mail) in headers["List-Unsubscribe"]
    client.cookies.clear()
    assert client.post(path(mail), data={"List-Unsubscribe": "One-Click"}).status_code == 200 and not on()


@pytest.mark.parametrize("change", [lambda p: p[:-3] + "abc", lambda p: p.replace("m=", "m=x"), lambda p: "/api/emails/off", lambda p: p + "é"])
def test_a_wrong_link_does_nothing(client, mail, change):
    assert client.get(change(path(mail))).status_code == 404
    assert client.post(change(path(mail))).status_code == 404 and on()


def test_the_link_dies_with_the_account(client, mail):
    from app import erasure

    member = uid("arjun")
    with SessionLocal() as db:
        assert db.get(Setting, updates.KEY + member)
        erasure.erase(db, db.get(User, member))
        db.commit()
        assert not db.get(Setting, updates.KEY + member)
