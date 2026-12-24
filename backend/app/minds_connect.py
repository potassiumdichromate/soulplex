"""Minds Connect: who owns a member's Mind, and moving between Soulplex's account and their own.

A connected member's twin is a Mind that Soulplex awakens for this purpose on their account. Their other Minds are never
listed, read or used. Hello Minds documents no way to move a Mind between accounts, so the old one on Soulplex's account
keeps working until the new one is awake and has its persona; then it is told to forget and switched off.
"""

import logging
import os

from sqlalchemy import delete, select, update

from . import minds, minds_oauth
from .db import MindConnection, MindLink, MindOAuthFlow, MindTask, SessionLocal, User, now

log = logging.getLogger("soulplex.minds_connect")

CLOSE_WITHIN = 24 * 3600  # tokens are erased by then, whether or not Hello Minds could be reached
SHARED_NOTE = "The configured model spoke for both agents on this date."


# ---------- Who owns the Mind ----------


def live(db, user_id):
    """The member's connection, unless it is closed."""
    return db.scalar(select(MindConnection).where(MindConnection.user_slot == user_id))


def latest(db, user_id):
    return db.scalar(
        select(MindConnection).where(MindConnection.user_id == user_id).order_by(MindConnection.updated.desc()).limit(1)
    )


def may_host(db, user_id):
    """May Soulplex make a Mind for this member on its own account? Not while they are connected, and not after they
    disconnected, unless they asked for it: taking a Mind back must not quietly make another one."""
    if live(db, user_id):
        return False
    row = latest(db, user_id)
    return row is None or row.hosted


def usable_mind(db, user):
    """The Mind that may speak for this member right now, or "". Checks permission and, for their own account, sign-in."""
    from .studio import external_allowed

    if not user or not user.mind_id or not external_allowed(db, user):
        return ""
    row = db.scalar(select(MindConnection).where(MindConnection.mind_id == user.mind_id))
    if row is None:
        return user.mind_id if minds.builder_enabled() else ""
    if row.user_id == user.id and row.status == "active" and minds_oauth.ready():
        return user.mind_id
    return ""


def hold_back(db, a, b, aa, bb):
    """Before a date: a Mind on a member's own account hears the other person, so that person has to allow it.
    Otherwise the model speaks for both. The note does not say which of the two it was."""
    from .studio import partner_minds_allowed

    for data, other in ((aa, b), (bb, a)):
        if data.get("mind_id") and minds.member_owned(data["mind_id"]) and not partner_minds_allowed(db, other):
            aa["mind_id"] = bb["mind_id"] = ""
            return SHARED_NOTE
    return ""


# ---------- Connecting ----------


def accept(db, user, tokens):
    """Store a finished sign-in. Returns (row, "") or (None, reason). The caller commits, or revokes the tokens."""
    if live(db, user.id) and live(db, user.id).status != "reconnect":
        return None, "already"
    account = minds_oauth.account_hash(tokens["access"])
    if account and db.scalar(
        select(MindConnection.id).where(MindConnection.account_slot == account, MindConnection.user_id != user.id)
    ):
        return None, "in_use"
    had = live(db, user.id)
    hosted_before = may_host(db, user.id) or bool(user.mind_id and not (had and had.mind_id == user.mind_id))
    row = had
    if row and row.account_hash != account:
        # A different account this time. The old sign-in is already dead, so there is nothing left to revoke.
        if user.mind_id == row.mind_id:
            _unset(db, user)
        minds_oauth.wipe(db, row)
        row = None
    if row is None and account:
        row = db.scalar(
            select(MindConnection)
            .where(MindConnection.user_id == user.id, MindConnection.account_hash == account)
            .order_by(MindConnection.updated.desc())
            .limit(1)
        )
    if row is None:
        row = MindConnection(user_id=user.id)
        db.add(row)
        db.flush()
    row.status = "pending"
    row.account_hash = account
    row.account_slot = account or None
    row.user_slot = user.id
    row.hosted = False
    row.version = row.version + 1
    row.lease_id, row.lease_until, row.closing_since, row.last_error = "", 0, 0, ""
    for field, value in minds_oauth.seal_tokens(row.id, tokens).items():
        setattr(row, field, value)
    row.updated = now()
    db.flush()
    from .mind_sync import enqueue

    enqueue(db, user.id, "connect", {"connection_id": row.id, "hosted": hosted_before}, coalesce=False)
    return row, ""


def _unset(db, user):
    """The member's twin has no Mind for now. Dates use the model."""
    user.mind_id = user.mind_email = ""
    link = db.get(MindLink, user.id)
    if link:
        link.persona_hash = ""


async def _awake(conn_id, known, name):
    """The Mind Soulplex made on this account before, switched on again, or a new one."""
    if known:
        try:
            await minds.set_enabled(known, True)
            return known
        except minds.MindsError as exc:
            if exc.status not in (400, 403, 404):
                raise
            log.info("An earlier Mind is gone from its account (%s); making a new one", exc.status)
            with SessionLocal() as db:
                db.execute(update(MindConnection).where(MindConnection.id == conn_id, MindConnection.mind_id == known).values(mind_id=""))
                db.commit()
    with minds.acting(minds.Credential(conn_id)):
        mind_id, _email = await minds.awaken_unique(name)
    with SessionLocal() as db:
        kept = db.execute(
            update(MindConnection)
            .where(MindConnection.id == conn_id, MindConnection.status == "pending", MindConnection.mind_id == "")
            .values(mind_id=mind_id)
        ).rowcount
        db.commit()
    if kept:
        return mind_id
    # They disconnected while it was being made. It was never told anything; leave it switched off.
    spare = minds.Credential(conn_id, mind_id, closing=True)
    try:
        with minds.acting(spare):
            await minds.set_enabled(mind_id, False)
    except minds.MindsError as exc:
        log.warning("A Mind made during a disconnect could not be switched off (%s)", exc.code)
    raise minds.MindsError("This Hello Minds account is not connected.", 401, "not_connected")


async def run_connect(db, task, max_attempts):
    from .mind_sync import enqueue, persona, unlink_all
    from .studio import external_allowed

    payload = task.payload or {}
    row, user = db.get(MindConnection, payload.get("connection_id", "")), db.get(User, task.user_id)
    if not row or row.status != "pending":
        return "skipped"
    hosted = bool(payload.get("hosted"))
    if not user or not external_allowed(db, user):
        begin_disconnect(db, user, row, "withdrawn", hosted=hosted)
        return "withdrawn"
    conn_id, known, name, user_id = row.id, row.mind_id, user.name, user.id
    text, digest = persona(db, user)
    db.commit()  # nothing is held open while Hello Minds answers
    try:
        mind_id = await _awake(conn_id, known, name)
        with minds.acting_for(mind_id):
            alias = minds.conversation("soul", mind_id, user_id)
            await minds.ensure_conversation(alias, mind_id)
            await minds.send(alias, text)
    except minds.MindsError as exc:
        db.expire_all()
        row, user = db.get(MindConnection, conn_id), db.get(User, user_id)
        if not row or row.status != "pending":
            return "ended"  # they disconnected, or have to sign in again
        if exc.transient and task.attempts < max_attempts:
            raise
        log.warning("A connected account could not be given its Mind (%s)", exc.code)
        begin_disconnect(db, user, row, "awaken_failed", hosted=hosted)
        return "failed"
    db.expire_all()
    user = db.get(User, user_id, with_for_update={"key_share": True})
    row = db.get(MindConnection, conn_id, with_for_update=True)
    if not row or row.status != "pending":
        return "ended"  # the disconnect has its own task, and it tells this Mind to forget
    if not user or not external_allowed(db, user):
        begin_disconnect(db, user, row, "withdrawn", hosted=hosted)
        return "withdrawn"
    if user.mind_id and user.mind_id != mind_id:
        unlink_all(db, user)
        enqueue(db, user.id, "retire", {"mind_id": user.mind_id, "known": True}, coalesce=False)
    user.mind_id, user.mind_email = mind_id, ""
    link = db.get(MindLink, user.id) or MindLink(user_id=user.id, persona_version=0)
    db.add(link)
    link.persona_hash, link.enabled, link.synced, link.last_error = digest, True, now(), ""
    link.persona_version += 1
    row.status, row.last_error, row.updated = "active", "", now()
    enqueue(db, user.id, "sync_persona")  # in case something was taken back while it was being sent
    return "connected"


# ---------- Disconnecting ----------


def begin_disconnect(db, user, row, reason="member", hosted=None):
    """The connection stops being usable in this transaction. The worker then tells the Mind to forget, switches it
    off, revokes the sign-in and erases the tokens. `user` is None once the account is gone."""
    from .mind_sync import enqueue

    if row.status in ("closing", "closed"):
        return
    if user and user.mind_id and user.mind_id == row.mind_id:
        _unset(db, user)
    # Someone who cancels before the swap still has the Mind Soulplex hosts for them.
    row.hosted = bool(user and user.mind_id) if hosted is None else hosted
    row.status = "closing"
    row.closing_since = row.updated = now()
    row.last_error = reason if reason != "member" else ""
    enqueue(db, row.user_id, "disconnect", {"connection_id": row.id}, coalesce=False)


async def run_disconnect(db, task):
    from .mind_sync import _forget

    row = db.get(MindConnection, (task.payload or {}).get("connection_id", ""))
    if not row or row.status != "closing":
        return "skipped"
    conn_id, mind_id, user_id = row.id, row.mind_id, row.user_id
    final = now() - row.closing_since > CLOSE_WITHIN - 3600
    db.commit()
    told = not mind_id
    if mind_id:
        try:
            with minds.acting(minds.Credential(conn_id, mind_id, closing=True)):
                told = await _forget(user_id, mind_id, task.attempts)
                await minds.set_enabled(mind_id, False)
        except minds.MindsError as exc:
            if exc.transient and not final:
                raise
            log.warning("A member's Mind could not be switched off (%s)", exc.code)
            told = False
    try:
        token = minds_oauth.stored_refresh_token(conn_id)
        if token:
            await minds_oauth.revoke(token)
    except minds.MindsError as exc:
        if exc.transient and not final:
            raise
        log.warning("A sign-in could not be revoked (%s)", exc.code)
    db.expire_all()
    row = db.get(MindConnection, conn_id)
    if row and row.status == "closing":
        _close(db, row, told)
    return "disconnected" if told else "disconnected, not told"


def _close(db, row, told):
    if not told:
        row.last_error = "not_told"  # the member can still switch it off or delete it in their own account
    db.flush()
    minds_oauth.wipe(db, row)


def forget_account(db, user):
    """The account is about to be deleted. Closed rows hold nothing but ids, so they go now; an open one goes when its
    tokens have been revoked, or after a day at the latest."""
    row = live(db, user.id)
    if row:
        begin_disconnect(db, user, row)
    db.execute(delete(MindConnection).where(MindConnection.user_id == user.id, MindConnection.status == "closed"))
    db.execute(delete(MindOAuthFlow).where(MindOAuthFlow.user_id == user.id))


# ---------- Upkeep, from the worker ----------


def _has_task(db, row, kind):
    tasks = db.scalars(
        select(MindTask).where(MindTask.user_id == row.user_id, MindTask.kind == kind, MindTask.status.in_(("pending", "running")))
    )
    return any((t.payload or {}).get("connection_id") == row.id for t in tasks)


async def maintain():
    """Erase what must not be kept, restart what was dropped, and use each sign-in often enough to keep it alive."""
    from .mind_sync import enqueue

    with SessionLocal() as db:
        db.execute(delete(MindOAuthFlow).where(MindOAuthFlow.expires < now()))
        for row in db.scalars(select(MindConnection).where(MindConnection.status == "closing")).all():
            if now() - row.closing_since > CLOSE_WITHIN:
                log.warning("A sign-in could not be revoked within a day; its tokens are erased")
                _close(db, row, False)
            elif not _has_task(db, row, "disconnect"):
                enqueue(db, row.user_id, "disconnect", {"connection_id": row.id}, coalesce=False)
        for row in db.scalars(select(MindConnection).where(MindConnection.status == "pending")).all():
            if not _has_task(db, row, "connect") and now() - row.updated > 600:
                row.updated = now()
                enqueue(db, row.user_id, "connect", {"connection_id": row.id, "hosted": False}, coalesce=False)
        db.commit()
        if not minds_oauth.ready():
            return
        days = minds._int("MINDS_REFRESH_DAYS", 3, 1, 90)
        due = db.execute(
            select(MindConnection.id, MindConnection.version)
            .where(MindConnection.status == "active", MindConnection.refreshed < now() - days * 86400, MindConnection.lease_until < now())
            .order_by(MindConnection.refreshed)
            .limit(20)
        ).all()
    for conn_id, version in due:
        try:
            await minds_oauth.access_token(conn_id, not_version=version)
        except minds.MindsError as exc:
            log.info("A sign-in was not renewed (%s)", exc.code)
            if exc.transient:
                return


def summary(db):
    """For operators: counts only."""
    rows = db.scalars(select(MindConnection.status)).all()
    return {
        "ready": minds_oauth.ready(),
        "problem": minds_oauth.problem(),
        "connections": {s: rows.count(s) for s in sorted(set(rows))},
        "auth_base": os.getenv("MINDS_AUTH_BASE", "") or "default",
    }
