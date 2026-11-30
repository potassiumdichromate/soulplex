"""Checks the Hello Minds integration against the live API: python -m app.cli minds-check [--mind ID]

Without --mind it only reads, and costs nothing. It prints no key, name, address or message.
"""

import asyncio
import os
import time

from sqlalchemy import func, select

from . import minds
from .db import MindTask, Scene, SessionLocal, User


async def _check(mind_id):
    ok = True

    def line(good, what, detail=""):
        nonlocal ok
        ok = ok and good
        print(("ok    " if good else "FAIL  ") + what + (f": {detail}" if detail != "" else ""))

    line(minds.enabled(), "MINDS_BUILDER_API_KEY is set")
    if not minds.enabled():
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
        linked = {m for m in db.scalars(select(User.mind_id).where(User.mind_id != ""))}
        spoken = db.scalar(select(func.count()).select_from(Scene).where(Scene.status == "completed", Scene.model == "hellominds"))
        done = db.scalar(select(func.count()).select_from(Scene).where(Scene.status == "completed"))
        stuck = db.scalar(select(func.count()).select_from(MindTask).where(MindTask.status == "failed"))
    print(f"      members with a Mind: {len(linked)}. Finished dates: {done}, spoken by Minds: {spoken}.")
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


async def _main(mind_id):
    try:
        return await _check(mind_id)
    finally:
        await minds.aclose()


def main(mind_id=None):
    return asyncio.run(_main(mind_id))
