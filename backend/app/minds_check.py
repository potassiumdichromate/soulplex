"""Checks the Hello Minds integration against the live API: python -m app.cli minds-check [--mind ID]

Without --mind it only reads, and costs nothing. --email renews one connected member's sign-in (Minds Connect) and reads
their Mind's state. It prints no key, name, address or message.
"""

import asyncio
import os
import time

from sqlalchemy import func, select

from . import minds, minds_oauth
from .db import MindConnection, MindTask, Scene, SessionLocal, User
from .minds_connect import live, summary


async def _check_connect(email):
    """Minds Connect. With an email, also renews that member's stored sign-in once and reads their Mind's state."""
    ok = True

    def line(good, what, detail=""):
        nonlocal ok
        ok = ok and good
        print(("ok    " if good else "FAIL  ") + what + (f": {detail}" if detail != "" else ""))

    problem = minds_oauth.problem()
    if problem == "not configured":
        print("      Minds Connect is not configured.")
        return not email
    line(not problem, "Minds Connect settings", problem)
    if problem:
        return False
    print(f"      redirect URI to register: {minds_oauth.redirect_uri()}")
    print(f"      origin to register: {minds_oauth.origin()}")
    print(f"      scopes to allow: {' '.join(minds_oauth.SCOPES)}")
    with SessionLocal() as db:
        print(f"      connections: {summary(db)['connections'] or 'none'}")
        if not email:
            return ok
        user = db.scalar(select(User).where(User.email == email.lower()))
        row = live(db, user.id) if user else None
        conn = (row.id, row.status, row.mind_id, row.version) if row else None
    line(bool(conn and conn[1] == "active"), "that member is connected", conn[1] if conn else "no")
    if not conn or conn[1] != "active":
        return False
    conn_id, _status, mind_id, version = conn
    try:
        await minds_oauth.access_token(conn_id, not_version=version)
        line(True, "this server can renew the sign-in")
        detail = await minds.get_mind(mind_id)
        line(bool(isinstance(detail, dict) and detail.get("isEnabled")), "their Mind is on")
        line(await minds.cognition(mind_id, max_age=0) > 0, "their Mind has Cognition")
    except minds.MindsError as exc:
        line(False, "Hello Minds accepts it", f"{exc.status} {exc.code}")
    return ok


async def _check(mind_id):
    ok = True

    def line(good, what, detail=""):
        nonlocal ok
        ok = ok and good
        print(("ok    " if good else "FAIL  ") + what + (f": {detail}" if detail != "" else ""))

    line(minds.builder_enabled(), "MINDS_BUILDER_API_KEY is set")
    if not minds.builder_enabled():
        return 1
    info = minds.key_info()
    line(bool(info["human_id"]), "the key names an account")
    if info["expires"]:
        days = int((info["expires"] - time.time()) // 86400)
        line(days >= 0, "the key is valid for", f"{days} more days")
    kind = os.getenv("MINDS_MIND_TYPE", "").strip() or "mastermind"
    line(kind in minds.MIND_TYPES, "the Mind type is one Hello Minds offers", kind)
    worst = max(
        minds.alias_for("date", "x" * 36, "y" * 36), "soul-" + "x" * 36, "judge-" + "x" * 36, "calib-" + "x" * 36, key=len
    )
    line(bool(minds.ALIAS.fullmatch(worst)), "every conversation name fits the API's limit", f"longest is {len(worst)} of 64")
    result = await minds.doctor()
    line(result["ok"], "the API accepts the key", f"{result.get('latency_ms')} ms" if result["ok"] else f"{result['status']} {result['code']}")
    if not result["ok"]:
        return 1
    with SessionLocal() as db:
        own = set(db.scalars(select(MindConnection.mind_id).where(MindConnection.mind_id != "")))
        linked = {m for m in db.scalars(select(User.mind_id).where(User.mind_id != ""))} - own
        spoken = db.scalar(select(func.count()).select_from(Scene).where(Scene.status == "completed", Scene.model == "hellominds"))
        done = db.scalar(select(func.count()).select_from(Scene).where(Scene.status == "completed"))
        stuck = db.scalar(select(func.count()).select_from(MindTask).where(MindTask.status == "failed"))
    print(f"      members with a Mind on this account: {len(linked)}. Finished dates: {done}, spoken by Minds: {spoken}.")
    line(not stuck, "no failed background tasks", stuck or "")
    try:
        account = {str(m.get("mindId")) for m in await minds.list_minds() if isinstance(m, dict)}
        line(linked <= account, "every member's Mind exists on the account", f"{len(linked & account)} of {len(linked)}")
        print(f"      other Minds on the account: {len(account - linked)} (yours, or ones no member owns)")
    except minds.MindsError as exc:
        line(False, "the account's Minds can be listed", f"{exc.status} {exc.code}")
    if mind_id:
        try:
            balance = await minds.cognition(mind_id, max_age=0)
            line(balance > 0, "that Mind has Cognition", round(balance))
            started = time.monotonic()
            before = dict(minds.METRICS)
            reply = await minds.say(minds.alias_for("check", mind_id), mind_id, "Connection test. Reply only with: ready", 120)
            how = "the live stream" if minds.METRICS["replies_stream"] > before["replies_stream"] else "history"
            line(bool(reply), "it answered", f"in {time.monotonic() - started:.1f} s, over {how}" if reply else "no reply in 120 s")
        except minds.MindsError as exc:
            line(False, "it can be messaged", f"{exc.status} {exc.code}")
    print("All checks passed." if ok else "Something needs attention. See the FAIL lines.")
    return 0 if ok else 1


async def _main(mind_id, email):
    try:
        connect_ok = await _check_connect(email)
        if not minds.builder_enabled() and minds_oauth.ready() and not mind_id:
            return 0 if connect_ok else 1
        return await _check(mind_id) or (0 if connect_ok else 1)
    finally:
        await minds.aclose()


def main(mind_id=None, email=None):
    return asyncio.run(_main(mind_id, email))
