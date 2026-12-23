"""A bounded, database-backed date lease. No schema migration; settings are server-only.
Expired jobs fail, never silently repeat a paid provider call. A late worker cannot publish.
"""
import time

from sqlalchemy import delete, select, update

from .db import Scene, SessionLocal, Setting

PREFIX = "date_lease:"
RENEW_EVERY = 20
LEASE_SECONDS = 120
LEGACY_TIMEOUT = 1800
INTERRUPTED = "The date was interrupted. Your choices are saved. Please try the date again."


def locked_claim(db, sid, started):
    # Take a write lock even on SQLite, then re-check ownership. All lease writers use this order.
    result = db.execute(update(Scene).where(
        Scene.id == sid, Scene.status == "running", Scene.started == started
    ).values(started=Scene.started))
    return bool(result.rowcount)


def valid(db, sid):
    row = db.get(Setting, PREFIX + sid)
    return row is not None and float(row.value) > time.time()


def clear(db, sid):
    db.execute(delete(Setting).where(Setting.key == PREFIX + sid))


def fail(db, sid, reason):
    db.execute(update(Scene).where(Scene.id == sid).values(status="failed", dedupe_key=None, error=reason))
    clear(db, sid)


def recover(db):
    for sid, started in db.execute(select(Scene.id, Scene.started).where(Scene.status == "running")).all():
        row = db.get(Setting, PREFIX + sid)
        if (float(row.value) if row else started + LEGACY_TIMEOUT) > time.time():
            continue
        if not locked_claim(db, sid, started):
            continue
        # Refresh after taking the write lock: a live worker may have renewed meanwhile.
        row = db.get(Setting, PREFIX + sid, populate_existing=True)
        if (float(row.value) if row else started + LEGACY_TIMEOUT) <= time.time():
            fail(db, sid, INTERRUPTED)
    db.commit()


def claim():
    with SessionLocal() as db:
        recover(db)
        sid = db.scalar(select(Scene.id).where(Scene.status == "queued").order_by(Scene.created).limit(1))
        if not sid:
            return None
        started = time.time()
        result = db.execute(update(Scene).where(Scene.id == sid, Scene.status == "queued").values(
            status="running", started=started
        ))
        if not result.rowcount:
            db.rollback()
            return False
        db.merge(Setting(key=PREFIX + sid, value=str(started + LEASE_SECONDS)))
        db.commit()
        return sid, started


def renew(sid, started):
    with SessionLocal() as db:
        if not locked_claim(db, sid, started) or not valid(db, sid):
            return False
        db.get(Setting, PREFIX + sid).value = str(time.time() + LEASE_SECONDS)
        db.commit()
        return True


def abandon(sid, started, reason=INTERRUPTED):
    with SessionLocal() as db:
        if locked_claim(db, sid, started):
            fail(db, sid, reason)
            db.commit()
