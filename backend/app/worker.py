"""Durable DB-backed bounded jobs. Run separately: python -m app.worker."""

import asyncio, time, os, logging
from sqlalchemy import select, update
from .db import SessionLocal, Scene, User, init_db
from .domain import scene_ok, stale, withdrawn, actor_data
from .ai import describe, run_dialogue, MindFailed, ProviderError
from . import minds, minds_connect
from .minds import enabled as minds_enabled, bind_mind, judge_score, judge_enabled
from .mind_sync import process_outbox
from . import alerts
from .studio import external_allowed, may_start_virtual
from .resonance import assess
from .security import log, prune
from .usage import log as usage_log, area as usage_area, flush as flush_usage, prune as prune_usage

logging.basicConfig(level=logging.INFO)


async def process_one():
    usage_area.set("worker: date")
    with SessionLocal() as db:
        db.execute(
            update(Scene)
            .where(Scene.status == "running", Scene.started < time.time() - 1800)
            .values(
                status="failed",
                dedupe_key=None,
                error="Worker timed out. Start a new experience.",
            )
        )
        db.commit()
        sid = db.scalar(
            select(Scene.id)
            .where(Scene.status == "queued")
            .order_by(Scene.created)
            .limit(1)
        )
        if not sid:
            return False
        claimed = db.execute(
            update(Scene)
            .where(Scene.id == sid, Scene.status == "queued")
            .values(status="running", started=time.time())
        )
        db.commit()
        if not claimed.rowcount:
            return True
        scene = db.get(Scene, sid)
        a, b = db.get(User, scene.a), db.get(User, scene.b)
        if not scene_ok(db, scene, a, b) or stale(db, scene, a, b) or not (may_start_virtual(db, a) and may_start_virtual(db, b)):
            scene.status = "failed"
            scene.dedupe_key = None
            scene.error = "Profiles changed. Start a fresh experience."
            db.commit()
            return True
        try:
            if minds_enabled():
                for person in (a, b):
                    if external_allowed(db, person):
                        await bind_mind(db, person)
                db.commit()
        except MindFailed:
            db.rollback()
            if not _has_model():
                scene.status = "failed"
                scene.dedupe_key = None
                scene.error = "Your agent could not be created on Hello Minds. Please try again later."
                db.commit()
                return True
        aa, bb = actor_data(db, a), actor_data(db, b)
        held_back = minds_connect.hold_back(db, a, b, aa, bb)
        venue = scene.venue
        sid = scene.id
    try:
        engine_note = held_back or await _check_cognition(aa, bb)
        engine_note = _within_minds_allowance(aa, bb) or engine_note
        speaking = bool(aa.get("mind_id") and bb.get("mind_id"))
        try:
            output, tokens = await asyncio.wait_for(run_dialogue(venue, aa, bb, sid), timeout=900 if speaking else 480)
        except (MindFailed, asyncio.TimeoutError) as exc:
            if not speaking or not _has_model():
                raise
            # Start over with the model. Half a date spoken by one and half by the other would pretend to be neither.
            logging.warning("Scene job %s: Hello Minds could not finish it (%s); using the model", sid, type(exc).__name__)
            aa["mind_id"] = bb["mind_id"] = ""
            engine_note = "Hello Minds could not finish this date, so the configured model spoke for both agents."
            output, tokens = await asyncio.wait_for(run_dialogue(venue, aa, bb, sid), timeout=480)
        assessment, extra = await asyncio.wait_for(
            assess(aa, bb, output["dialogue"]), timeout=120
        )
        minds_spoke = bool(minds_enabled() and aa.get("mind_id") and bb.get("mind_id"))
        if minds_spoke and judge_enabled():
            try:
                judged = await asyncio.wait_for(
                    judge_score(sid, aa, bb, output["dialogue"]), timeout=80
                )
                # Blend rather than replace, so the dimensions still explain the number.
                assessment["judge_score"] = judged
                assessment["score"] = round((assessment["score"] + judged) / 2)
                assessment["method"] = assessment["method"] + "+minds-judge"
            except Exception:
                logging.warning("Mind score unavailable; keeping the reflection score")
        output["assessment"] = assessment
        output["engine"] = "hellominds" if minds_spoke else "model"
        if engine_note:
            output["engine_note"] = engine_note
        tokens += extra
        with SessionLocal() as db:
            s = db.get(Scene, sid, with_for_update=True)
            if not s:
                return True
            # Lock both people (always in the same order) before checking. Every withdrawal, consent change or
            # setting change writes the person's row, so it either lands before this check and is seen, or waits
            # until the date is saved and then closes it as it would any finished date.
            people = {u.id: u for u in db.scalars(select(User).where(User.id.in_((s.a, s.b))).order_by(User.id).with_for_update())}
            a, b = people.get(s.a), people.get(s.b)
            if not a or not b or not scene_ok(db, s, a, b) or stale(db, s, a, b) or withdrawn(db, output):
                s.status = "failed"
                s.dedupe_key = None
                s.error = "Consent or memory changed during the experience."
            else:
                s.output = output
                s.tokens = tokens
                s.model = (
                    "hellominds" if minds_spoke else os.environ.get("AI_MODEL", "")
                )
                s.status = "completed"
                log(db, a, "scene_completed", sid)
            db.commit()
    except Exception as exc:
        with SessionLocal() as db:
            s = db.get(Scene, sid)
            if s:
                s.status = "failed"
                s.dedupe_key = None
                s.error = (
                    str(exc)
                    if isinstance(exc, ProviderError)
                    else "The experience could not complete. Please try again."
                )
                db.commit()
        # The first sentence is always ours. What follows can be the provider's words, so it isn't logged.
        reason = str(exc).split(". ")[0] if isinstance(exc, ProviderError) else ""
        logging.warning("Scene job %s failed (%s) %s", sid, type(exc).__name__, reason)
        alerts.note("date_failed", type(exc).__name__)  # the kind of error only: no member, no words
    return True


def _has_model():
    return bool(os.getenv("AI_API_KEY", "").strip() and os.getenv("AI_MODEL", "").strip())


def _within_minds_allowance(aa, bb):
    """A date Hello Minds speak on Soulplex's account takes one from today's allowance. When it's used up, the model
    speaks for both, or the date waits for tomorrow if there is none."""
    from .usage import take_minds_date

    if not (aa.get("mind_id") and bb.get("mind_id")):
        return ""
    if all(minds.member_owned(data["mind_id"]) for data in (aa, bb)):
        return ""  # both Minds are on the members' own accounts
    if take_minds_date():
        return ""
    alerts.note("minds_over_daily_allowance", "dates spoken by Hello Minds today")
    if not _has_model():
        raise ProviderError("Soulplex has used today's free pilot allowance for Hello Minds dates. Please try again tomorrow.")
    aa["mind_id"] = bb["mind_id"] = ""
    return "Today's Hello Minds allowance was used up, so the configured model spoke for both agents."


async def _check_cognition(aa, bb):
    """Hello Minds stops replying when a Mind runs out of Cognition. Check before the first line."""
    if not (minds_enabled() and aa.get("mind_id") and bb.get("mind_id")):
        return ""
    short = await minds.short_of_cognition([aa["mind_id"], bb["mind_id"]])
    if not short:
        return ""
    if _has_model():
        aa["mind_id"] = bb["mind_id"] = ""
        return "A Hello Mind was out of Cognition, so the configured model spoke for both agents."
    # Both members read this, and most can't add Cognition: their Mind is on Soulplex's account. Nor does either
    # need to know whose Mind it was.
    logging.warning("mind_failure code=out_of_cognition minds=%s and no model to fall back on", len(short))
    raise ProviderError("A Mind on this date is out of Cognition, so the date couldn't happen. Please try again later.")


async def loop():
    from .usage import require_limit

    require_limit()
    init_db()
    usage_log.info("%s service=worker minds=%s", describe(), "on" if minds_enabled() else "off")
    pruned = upkeep = beaten = 0
    jobs = 0
    try:
        while True:
            if time.time() - beaten >= alerts.BEAT_EVERY:
                try:
                    alerts.beat(jobs=jobs)
                    beaten = time.time()
                except Exception:
                    logging.exception("Could not write the worker heartbeat")
            if time.time() - pruned > 3600:
                prune_usage()
                try:
                    with SessionLocal() as db:
                        prune(db)
                        db.commit()
                except Exception:
                    logging.exception("Could not prune expired sessions")
                pruned = time.time()
            if time.time() - upkeep > 600:
                upkeep = time.time()
                try:
                    await minds_connect.maintain()
                except Exception:
                    logging.exception("Minds Connect upkeep failed")
            busy = await process_one()
            jobs += bool(busy)
            try:
                usage_area.set("worker: hello minds")
                if await process_outbox():
                    busy = True
            except Exception:
                logging.exception("Hello Minds outbox pass failed")
            flush_usage()
            if not busy:
                await asyncio.sleep(1)
    except Exception as exc:
        alerts.alert("worker_crashed", type(exc).__name__, wait=True)
        raise
    finally:
        flush_usage()
        await minds.aclose()


if __name__ == "__main__":
    os.environ.setdefault("SOULPLEX_SERVICE", "worker")  # names the service in its alerts
    asyncio.run(loop())
