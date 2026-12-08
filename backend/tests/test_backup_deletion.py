"""A deleted account stays deleted when an older backup is restored: each deletion leaves a fingerprint that carries
across the restore and deletes the account again."""

import os
import subprocess
import sys
import time
from pathlib import Path

from sqlalchemy import inspect, select

from app import erasure
from app.db import Memory, SessionLocal, Setting, User

BACKEND = Path(__file__).resolve().parents[1]


def snapshot(email):
    """The account and its memories as a backup taken now would hold them."""
    with SessionLocal() as db:
        u = db.scalar(select(User).where(User.email == email))
        u.synthetic = False  # demo identities refuse deletion; this one stands in for a real member
        db.commit()
        row = {c.key: getattr(u, c.key) for c in inspect(User).column_attrs}
        notes = [{c.key: getattr(m, c.key) for c in inspect(Memory).column_attrs}
                 for m in db.scalars(select(Memory).where(Memory.user_id == u.id))]
    return row, notes


def restore(row, notes):
    """What restoring that older backup brings back."""
    with SessionLocal() as db:
        db.add(User(**row))
        db.flush()
        db.add_all([Memory(**n) for n in notes])
        db.commit()


def still_there(user_id):
    with SessionLocal() as db:
        return db.get(User, user_id) is not None or db.scalar(select(Memory.id).where(Memory.user_id == user_id)) is not None


def delete_own_account(client, login):
    login("maya")
    r = client.request("DELETE", "/api/account", json={"confirmation": "DELETE", "password": "fixture-password-ok"})
    assert r.status_code == 200, r.text


def test_a_deleted_account_is_deleted_again_after_a_restore(client, login):
    row, notes = snapshot("maya@demo.soulplex.local")
    assert notes
    delete_own_account(client, login)
    assert not still_there(row["id"])
    with SessionLocal() as db:
        carried = erasure.export_lines(db)
    assert carried == [erasure.fingerprint(row["id"])]
    assert row["id"] not in carried[0] and "maya" not in carried[0].lower()  # a fingerprint names no one
    restore(row, notes)
    assert still_there(row["id"])
    with SessionLocal() as db:
        assert erasure.apply_lines(db, carried) == 1
        db.commit()
    assert not still_there(row["id"])


def test_the_commands_carry_the_list_across(client, login, tmp_path):
    run = lambda *args: subprocess.run(  # noqa: E731
        [sys.executable, "-m", "app.cli", *args], cwd=BACKEND, env=os.environ.copy(), capture_output=True, text=True, timeout=120
    )
    row, notes = snapshot("maya@demo.soulplex.local")
    delete_own_account(client, login)
    exported = run("deletions-export")
    assert exported.returncode == 0, exported.stderr
    listing = tmp_path / "deletions.txt"
    listing.write_text(exported.stdout, encoding="utf-8")
    restore(row, notes)
    applied = run("deletions-apply", str(listing))
    assert applied.returncode == 0, applied.stderr
    assert "Deleted again: 1 account(s)" in applied.stdout
    assert not still_there(row["id"])


def test_fingerprints_last_as_long_as_backups_do(monkeypatch):
    monkeypatch.setenv("BACKUP_RETENTION_DAYS", "35")
    with SessionLocal() as db:
        db.merge(Setting(key=erasure.PREFIX + "a" * 64, value=str(time.time() - 36 * 86400)))
        db.merge(Setting(key=erasure.PREFIX + "b" * 64, value=str(time.time() - 5 * 86400)))
        db.commit()
        erasure.prune(db)
        db.commit()
        kept = erasure.export_lines(db)
        assert "b" * 64 in kept and "a" * 64 not in kept
