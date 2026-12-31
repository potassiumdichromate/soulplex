"""Durable DB-backed bounded jobs. Run separately: python -m app.worker."""

import asyncio, time, os, logging
from sqlalchemy import select, update
from .db import SessionLocal, Scene, User, init_db
from .domain import scene_ok, stale, withdrawn, actor_data
from .ai import describe, run_dialogue, MindFailed, ProviderError
from . import updates, minds, minds_connect
from .minds import enabled as minds_enabled, bind_mind, judge_score, judge_enabled
from .mind_sync import process_outbox
from sqlalchemy.exc import InterfaceError, OperationalError, TimeoutError as PoolTimeout

from . import alerts, date_lease, errors
from .studio import external_allowed, may_start_virtual
from .resonance import assess
from .security import log, prune
from .usage import log as usage_log, area as usage_area, flush as flush_usage, prune as prune_usage

logging.basicConfig(level=logging.INFO)


# The database went away, or came back a moment ago. It is not the date's fault and not a reason to stop.
AWAY = (OperationalError, InterfaceError, PoolTimeout)


def abandon(sid, started, reason=date_lease.INTERRUPTED):
    """Close a date that can't go on. If the database can't be told now, the lease runs out and the next pass closes it."""
    try:
        date_lease.abandon(sid, started, reason)
    except AWAY:
        logging.warning("A date could not be closed now; it will be when its lease ends")


async def process_one():
    usage_area.set("worker: date")
    try:
        claim = date_lease.claim()
    except AWAY as exc:
        # Quitting here would end every other date under way over a second's break.
        logging.warning("The database can't be reached (%s); waiting for it", type(exc).__name__)
        alerts.note("database_unreachable", type(exc).__name__)
        await asyncio.sleep(2)
        return None
    if claim is None:
        return False
    if claim is False:
        return True
    sid, started = claim
    # Keep the lease alive during the provider awaits; never automatically replay an interrupted paid date.
    job = asyncio.create_task(_run_claim(sid, started))

    async def renew():
        while True:
            await asyncio.sleep(date_lease.RENEW_EVERY)
            try:
                if not date_lease.renew(sid, started):
                    job.cancel()
                    return
            except Exception:
                logging.warning("Date lease renewal failed; it will expire if the database stays unavailable")

    heartbeat = asyncio.create_task(renew())
    try:
        return await job
    except asyncio.CancelledError:
        abandon(sid, started)
        if asyncio.current_task().cancelling():
            raise
        return True
    except Exception as exc:
        abandon(sid, started)
        logging.warning("Date preparation failed (%s)", type(exc).__name__)
        alerts.note("date_failed", type(exc).__name__)
        return True
    finally:
        heartbeat.cancel()
        await asyncio.gather(heartbeat, return_exceptions=True)


def lock_people(db, *ids):
    """Both people's rows, for a date this session holds. None if one of them is in the middle of a change: everything
    is let go, the date too, and the caller starts again once that change is saved. They hold their own row and may
    need the date next (a withdrawal closes it), so waiting for them with the date in hand would be waiting for each
    other, until PostgreSQL cancels one of the two."""
    rows = select(User).where(User.id.in_(ids)).order_by(User.id)
    try:
        return {u.id: u for u in db.scalars(rows.with_for_update(key_share=True, nowait=True))}
    except OperationalError as exc:
        if getattr(exc.orig, "sqlstate", "") != "55P03":  # lock_not_available
            raise
    db.rollback()
    db.scalars(rows.with_for_update(key_share=True)).all()  # wait for them, holding nothing
    db.rollback()
    return None


async def _run_claim(sid, started):
    with SessionLocal() as db:
        scene = db.get(Scene, sid)
        if not scene or scene.status != "running" or scene.started != started:
            return True
        a, b = db.get(User, scene.a), db.get(User, scene.b)
        if not scene_ok(db, scene, a, b) or stale(db, scene, a, b) or not (may_start_virtual(db, a) and may_start_virtual(db, b)):
            db.rollback()
            abandon(sid, started, "Profiles changed. Start a fresh experience.")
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
                abandon(sid, started, "Your agent could not be created on Hello Minds. Please try again later.")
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
            # Lock both people before checking. Every withdrawal, consent change or setting change writes the person's
            # row, so it either lands before this check and is seen, or waits until the date is saved and then closes
            # it as it would any finished date.
            people = None
            while people is None:
                if not date_lease.locked_claim(db, sid, started) or not date_lease.valid(db, sid):
                    return True
                s = db.get(Scene, sid)
                people = lock_people(db, s.a, s.b)
            a, b = people.get(s.a), people.get(s.b)
            if not a or not b or not scene_ok(db, s, a, b) or stale(db, s, a, b) or withdrawn(db, output):
                s.status = "failed"
                s.dedupe_key = None
                s.error = "Something changed while they were talking, so this date was stopped and nothing from it was kept. Your twin can go again."
            else:
                s.output = output
                s.tokens = tokens
                s.model = (
                    "hellominds" if minds_spoke else os.environ.get("AI_MODEL", "")
                )
                s.status = "completed"
                log(db, a, "scene_completed", sid)
            date_lease.clear(db, sid)
            mails = [updates.prepare(db, uid, "back", sid) for uid in (s.a, s.b)] if s.status == "completed" else []
            db.commit()
        for mail in mails:
            await asyncio.to_thread(updates.deliver, mail)
    except Exception as exc:
        abandon(sid, started, str(exc) if isinstance(exc, ProviderError)
                           else "The experience could not complete. Please try again.")
        # The first sentence is always ours. What follows can be the provider's words, so it isn't logged.
        reason = str(exc).split(". ")[0] if isinstance(exc, ProviderError) else ""
        logging.warning("Scene job %s failed (%s) %s", sid, type(exc).__name__, reason)
        alerts.note("date_failed", type(exc).__name__)  # the kind of error only: no member, no words
        if not isinstance(exc, ProviderError):
            errors.server(exc, "a date", quiet=True)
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


def date_slots():
    """How many dates this worker runs at once. WORKER_DATES sets it.

    The model holds no state between calls, so its dates can overlap: 4 by default. A Hello Mind keeps one memory
    across everything it does, so with Hello Minds on dates must run one at a time."""
    if minds_enabled():
        return 1
    fallback = 4
    try:
        return min(16, max(1, int(os.getenv("WORKER_DATES", "").strip() or fallback)))
    except ValueError:
        logging.warning("WORKER_DATES is not a whole number; using %s", fallback)
        return fallback


async def loop():
    from .usage import require_limit

    require_limit()
    init_db()
    usage_log.info("%s service=worker minds=%s", describe(), "on" if minds_enabled() else "off")
    pruned = upkeep = beaten = 0
    jobs = 0
    slots = date_slots()
    running = set()  # dates in progress. The loop keeps turning meanwhile, so the heartbeat never waits for one
    try:
        while True:
            if time.time() - beaten >= alerts.BEAT_EVERY:
                try:
                    alerts.beat(jobs=jobs)
                    beaten = time.time()
                except Exception as exc:
                    logging.exception("Could not write the worker heartbeat")
                    errors.server(exc, "the worker's heartbeat")
            if time.time() - pruned > 3600:
                prune_usage()
                try:
                    with SessionLocal() as db:
                        prune(db)
                        db.commit()
                except Exception as exc:
                    logging.exception("Could not prune expired sessions")
                    errors.server(exc, "the hourly clean-up")
                pruned = time.time()
            if not running and time.time() - upkeep > 600:
                upkeep = time.time()
                try:
                    await minds_connect.maintain()
                except Exception as exc:
                    logging.exception("Minds Connect upkeep failed")
                    errors.server(exc, "Minds Connect upkeep")
            busy = False
            for task in [t for t in running if t.done()]:
                running.discard(task)
                jobs += bool(task.result())  # raises what the job raised
                busy = True
            if not running or slots > 1:  # with one slot, never while a Mind is speaking on a date
                try:
                    usage_area.set("worker: hello minds")
                    if await process_outbox():
                        busy = True
                except Exception as exc:
                    logging.exception("Hello Minds outbox pass failed")
                    errors.server(exc, "the Hello Minds outbox")
            while len(running) < slots:
                task = asyncio.create_task(process_one())
                running.add(task)  # track even if SIGTERM lands at the first await
                await asyncio.sleep(0)  # lets it claim a date, or find there is none, before it first waits
                if not task.done():
                    continue
                running.discard(task)
                if not task.result():
                    break
                jobs += 1
                busy = True
            flush_usage()
            if running:
                await asyncio.wait(running, timeout=1, return_when=asyncio.FIRST_COMPLETED)
            elif not busy:
                await asyncio.sleep(1)
    except Exception as exc:
        alerts.alert("worker_crashed", type(exc).__name__, wait=True)
        errors.server(exc, "the worker", wait=True, quiet=True)
        raise
    finally:
        for task in running:
            task.cancel()
        await asyncio.gather(*running, return_exceptions=True)
        flush_usage()
        await minds.aclose()


if __name__ == "__main__":
    os.environ.setdefault("SOULPLEX_SERVICE", "worker")  # names the service in its alerts
    async def serve():
        import signal
        task = asyncio.create_task(loop())
        asyncio.get_running_loop().add_signal_handler(signal.SIGTERM, task.cancel)
        try:
            await task
        except asyncio.CancelledError:
            pass
    asyncio.run(serve())
