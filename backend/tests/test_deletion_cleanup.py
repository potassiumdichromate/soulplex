"""What deletions left behind before they caught everything: found, shown, and removed only when asked."""

import os
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy import delete, func, insert, select

from app import erasure
from app.db import (
    AuthSession, Base, Block, DirectMessage, Event, Invite, Memory, MindConnection, MindLink, MindOAuthFlow, MindTask,
    Participation, Report, Scene, SessionLocal, Setting, User,
)
from ids import uid

BACKEND = Path(__file__).resolve().parents[1]
GONE = "11111111-2222-3333-4444-555555555555"


def everything():
    """Every row of every table, to compare before and after."""
    with SessionLocal() as db:
        return {t.name: sorted(map(repr, db.execute(select(t)).all())) for t in Base.metadata.sorted_tables}


@pytest.fixture
def leftovers(client):
    """A date, chat and notes between two members who are still here, then what a deleted person left. The rows go
    straight into the tables: the app itself no longer lets them be saved."""
    maya, arjun = uid("maya"), uid("arjun")

    def date(sid, a, b):
        return [
            (Scene, dict(id=sid, a=a, b=b, venue="cafe", a_version=1, b_version=1, status="completed")),
            (Participation, dict(scene_id=sid, user_id=a)),
            (Participation, dict(scene_id=sid, user_id=b)),
            (DirectMessage, dict(scene_id=sid, sender_id=a, content="See you on Sunday")),
            (Setting, dict(key="date_lease:" + sid, value="1")),
            (Setting, dict(key="date_progress:" + sid, value="1")),
        ]

    def rows(who, other, tag):
        return [
            (Memory, dict(user_id=who, category="interests", content="maps", source_quote="maps", source_id=tag)),
            (Event, dict(user_id=who, kind="login")),
            (AuthSession, dict(token=tag, user_id=who, csrf="c", expires=9e9)),
            (Block, dict(owner=who, target=other)),
            (Block, dict(owner=other, target=who)),
            (Report, dict(owner=who, target=other, reason="sent by " + tag)),
            (Report, dict(owner=other, target=who, reason="about " + tag)),
            (Invite, dict(token=tag, expires=1, used_by=who)),
            (Setting, dict(key="mail_off:" + who, value="k")),
            (Setting, dict(key="totp:" + who, value="k")),
            (MindTask, dict(user_id=who, kind="sync_persona")),
            (MindTask, dict(user_id=who, kind="retire", payload={"mind_id": "m"})),
            (MindOAuthFlow, dict(state=tag, user_id=who, session="s", verifier_enc="v", return_to="web", expires=9e9)),
            (MindConnection, dict(user_id=who, status="closed")),
        ]

    def put(items):
        with SessionLocal() as db:
            for table, values in items:
                db.execute(insert(table).values(**values))
            db.commit()

    put(date("kept", maya, arjun) + rows(maya, arjun, "kept") + [(Invite, dict(token="unused", expires=9e9))])
    before = everything()
    put(date("left-a", GONE, maya) + date("left-b", maya, GONE) + rows(GONE, maya, "left") + [
        (DirectMessage, dict(scene_id="no-such-date", sender_id=maya, content="Hello?")),
        (MindLink, dict(user_id=GONE)),
        (MindConnection, dict(id="open", user_id=GONE, status="active", user_slot=GONE, mind_id="m")),
    ])
    return before


def clean(*args):
    r = subprocess.run([sys.executable, "-m", "app.cli", "deletions-clean", *args], cwd=BACKEND, env=os.environ.copy(),
                       capture_output=True, text=True, timeout=120)
    assert GONE not in r.stdout and "Sunday" not in r.stdout  # counts only
    return r


def test_looking_changes_nothing(leftovers):
    before = everything()
    r = clean()
    assert r.returncode == 0, r.stderr
    assert "      2  dates\n" in r.stdout and "      3  chat messages\n" in r.stdout and "Nothing was changed" in r.stdout
    assert everything() == before


def test_only_what_belongs_to_nobody_is_removed(leftovers):
    counted = clean().stdout.splitlines()[:-1]
    r = clean("--delete")
    assert r.returncode == 0, r.stderr
    assert r.stdout.splitlines()[:-1] == counted  # it removes exactly what it showed
    after = everything()
    extra = {name: [row for row in rows if row not in leftovers[name]] for name, rows in after.items()}
    assert all(row in after[name] for name, rows in leftovers.items() for row in rows)  # nothing of anyone else's went
    assert {name: len(rows) for name, rows in extra.items() if rows} == {
        "reports": 2,  # the one about them, kept for safety, and the one they sent, which no longer names them
        "invites": 1,
        "mind_tasks": 2,  # what Hello Minds still has to be told
        "mind_connections": 1,
    }
    with SessionLocal() as db:
        assert db.scalar(select(Report.owner).where(Report.reason == "sent by left")) == "deleted"
        assert db.scalar(select(Report.target).where(Report.reason == "about left")) == GONE
        assert db.get(Invite, "left").used_by == "deleted"
        assert db.get(MindConnection, "open").status == "closing"
        assert set(db.scalars(select(MindTask.kind).where(MindTask.user_id == GONE))) == {"retire", "disconnect"}
    assert "Nothing is left of deleted accounts." in clean().stdout


def test_a_database_without_accounts_is_left_alone(leftovers):
    with SessionLocal() as db:
        db.execute(delete(User))
        db.flush()
        with pytest.raises(ValueError, match="no accounts"):
            erasure.clean(db, remove=True)
        assert db.scalar(select(func.count()).select_from(Scene)) == 3
        db.rollback()


def test_an_operators_authenticator_goes_with_the_account(client):
    who = uid("maya")
    with SessionLocal() as db:
        for key, value in (("totp:" + who, "k"), ("totp_last:" + who, "1"), ("mfa_device:abc", who + "|9e9")):
            db.add(Setting(key=key, value=value))
        db.commit()
        erasure.erase(db, db.get(User, who))
        db.commit()
        assert not [s.key for s in db.scalars(select(Setting)) if who in s.key or who in s.value]
        assert erasure.clean(db) == {}
