"""Deleting an account, and keeping it deleted when an older backup is restored.

A backup taken before someone deleted their account still holds their data. So each deletion leaves a fingerprint
in the settings table: the SHA-256 of the account's internal id and the time, nothing that names anyone. The
fingerprints are kept for as long as backups are (BACKUP_RETENTION_DAYS, 35 by default), then dropped: no backup
can be older than that.

Restoring a backup, then (see docs/DEPLOYMENT.md):

    python -m app.cli deletions-export > deletions.txt     on the live database, BEFORE restoring
    ...restore the backup...
    python -m app.cli deletions-apply deletions.txt        on the restored database

The second command deletes every account in the list again, exactly as the member's own deletion did.
"""

import hashlib
import os
import time

from sqlalchemy import delete, or_, select, update

from .db import (
    AuthSession, AuthToken, Block, CalibrationRun, ConsentRecord, DeletionRequest, DirectMessage, Event, Invite,
    Memory, Message, MindLink, MindTask, Participation, PersonalityProfile, PersonalityResponse, Report, Scene,
    Setting, StudioAnswer, TwinCalibration, User,
)

PREFIX = "deleted_account:"


def fingerprint(user_id):
    return hashlib.sha256(("soulplex-deleted:" + user_id).encode()).hexdigest()


def keep_days():
    try:
        return max(1, int(os.getenv("BACKUP_RETENTION_DAYS", "35")))
    except ValueError:
        return 35


def _erase_dates(db, user_id):
    """Their dates and everything attached to them. The date itself goes first: whoever is writing to it holds its row
    (main.hold), so this waits for them, and what they wrote is there to be deleted next."""
    ids = list(db.scalars(select(Scene.id).where(or_(Scene.a == user_id, Scene.b == user_id))))
    db.execute(delete(Scene).where(Scene.id.in_(ids)))
    db.execute(delete(DirectMessage).where(DirectMessage.scene_id.in_(ids)))
    db.execute(delete(Participation).where(Participation.scene_id.in_(ids)))
    db.execute(delete(Setting).where(Setting.key.in_(
        ["mail_off:" + user_id] + [prefix + sid for sid in ids for prefix in ("date_lease:", "date_progress:")])))


def _erase_rows(db, user_id):
    """Everything kept about them outside their own row."""
    _erase_dates(db, user_id)
    for cls in (
        Message, Memory, AuthSession, AuthToken, Event, StudioAnswer, ConsentRecord, CalibrationRun,
        PersonalityResponse, PersonalityProfile, TwinCalibration, MindLink, DeletionRequest,
    ):
        db.execute(delete(cls).where(cls.user_id == user_id))
    db.execute(delete(Block).where(or_(Block.owner == user_id, Block.target == user_id)))
    # Reports about this person stay, for the safety of everyone they met: deleting an account must not erase them.
    db.execute(update(Report).where(Report.owner == user_id).values(owner="deleted"))
    db.execute(delete(MindTask).where(MindTask.user_id == user_id, MindTask.kind.not_in(("retire", "unlink_pair", "disconnect"))))
    db.execute(update(Invite).where(Invite.used_by == user_id).values(used_by="deleted"))


def erase(db, u):
    """Everything about one member, as their own deletion removes it. The caller commits."""
    from .mind_sync import retire as retire_mind
    from .minds_connect import forget_account

    retire_mind(db, u)
    _erase_rows(db, u.id)
    db.flush()
    # Something may have been saved since that look: a date with them, a block, a note from their other tab. From here
    # on nothing can be (db._still_members), so a second look finds the last of it. The person is locked after their
    # rows, never before: whoever is saving holds a row first and asks for the person last.
    mind_id = u.mind_id
    u = db.get(User, u.id, with_for_update=True, populate_existing=True)
    if not u:
        return  # deleted by another request while this one waited
    if u.mind_id != mind_id:
        retire_mind(db, u)  # a Mind that was made for them meanwhile
    else:
        forget_account(db, u)
    _erase_rows(db, u.id)
    db.merge(Setting(key=PREFIX + fingerprint(u.id), value=str(time.time())))
    db.delete(u)


def export_lines(db):
    """The fingerprints, one per line, for carrying across a restore."""
    rows = db.scalars(select(Setting.key).where(Setting.key.like(PREFIX + "%")).order_by(Setting.key))
    return [key[len(PREFIX):] for key in rows]


def apply_lines(db, lines):
    """Delete again every account whose fingerprint is listed. Returns how many were found. The caller commits."""
    wanted = {line.strip() for line in lines if len(line.strip()) == 64}
    found = 0
    for u in list(db.scalars(select(User))):
        if fingerprint(u.id) in wanted:
            erase(db, u)
            found += 1
    for mark in wanted:  # keep the list, so a second restore is covered too
        db.merge(Setting(key=PREFIX + mark, value=str(time.time())))
    return found


def prune(db):
    cutoff = time.time() - keep_days() * 86400
    for key, value in db.execute(select(Setting.key, Setting.value).where(Setting.key.like(PREFIX + "%"))).all():
        try:
            old = float(value) < cutoff
        except ValueError:
            old = True
        if old:
            db.execute(delete(Setting).where(Setting.key == key))
