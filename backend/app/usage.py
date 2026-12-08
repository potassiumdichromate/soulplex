"""Where the AI provider's credits go. One row per model call, tagged with the feature and the
request (or worker job) that made it, so an operator can see what drains the balance.

Recording never breaks the call it describes. Rows wait in memory and are written by flush(),
outside any request's transaction (a second writer mid-request would lock SQLite). The web app
flushes every few seconds and the worker after each job, so a crash loses at most those seconds;
the log line is written at once either way.
"""

import asyncio
import contextvars
import logging
import re
import threading
import time

from sqlalchemy import delete, func, select

from .db import AiUsage, SessionLocal

log = logging.getLogger("soulplex.usage")
# Its own handler: uvicorn leaves the root logger unconfigured, which would drop INFO lines.
_handler = logging.StreamHandler()
_handler.setFormatter(logging.Formatter("%(levelname)s:%(name)s:%(message)s"))
log.addHandler(_handler)
log.setLevel(logging.INFO)
log.propagate = False

KEEP_DAYS = 30
MAX_PENDING = 5000

# What started the call: "PUT /api/about", "worker: date", ... Set per request by main.py.
area = contextvars.ContextVar("ai_usage_area", default="background")

_pending = []
_lock = threading.Lock()

_ID = re.compile(r"/(?:[0-9a-f]{8}-[0-9a-f-]{27,}|[0-9a-f]{16,}|\d+)(?=/|$)", re.I)


def route(method, path):
    """A request label with ids folded, so every date's scene shares one row in the totals."""
    return f"{method} {_ID.sub('/:id', path)}"


def record(feature, model, usage=None, status="ok"):
    usage = usage or {}
    details = usage.get("completion_tokens_details") or {}
    row = dict(
        created=time.time(),
        area=area.get()[:120],
        feature=feature,
        model=(model or "")[:120],
        status=status,
        prompt_tokens=int(usage.get("prompt_tokens") or 0),
        completion_tokens=int(usage.get("completion_tokens") or 0),
        reasoning_tokens=int(details.get("reasoning_tokens") or 0),
        total_tokens=int(usage.get("total_tokens") or 0),
    )
    log.info(
        "ai_usage area=%r feature=%s model=%s status=%s prompt=%d completion=%d reasoning=%d total=%d",
        row["area"], feature, row["model"], status, row["prompt_tokens"], row["completion_tokens"],
        row["reasoning_tokens"], row["total_tokens"],
    )
    with _lock:
        _pending.append(row)
        del _pending[:-MAX_PENDING]


def flush():
    with _lock:
        rows = _pending[:]
        _pending.clear()
    if not rows:
        return
    try:
        with SessionLocal() as db:
            db.add_all([AiUsage(**r) for r in rows])
            db.commit()
    except Exception:
        log.warning("Could not store AI usage; will retry", exc_info=True)
        with _lock:
            _pending[:0] = rows
            del _pending[:-MAX_PENDING]


async def flush_forever(every=10):
    while True:
        await asyncio.sleep(every)
        await asyncio.to_thread(flush)


def prune():
    try:
        with SessionLocal() as db:
            db.execute(delete(AiUsage).where(AiUsage.created < time.time() - KEEP_DAYS * 86400))
            db.commit()
    except Exception:
        log.warning("Could not prune AI usage", exc_info=True)


def summary(db, days=7):
    since = time.time() - days * 86400
    sums = (
        func.count(),
        func.sum(AiUsage.prompt_tokens),
        func.sum(AiUsage.completion_tokens),
        func.sum(AiUsage.reasoning_tokens),
        func.sum(AiUsage.total_tokens),
    )

    def rows(*keys):
        query = select(*keys, *sums).where(AiUsage.created >= since)
        if keys:
            query = query.group_by(*keys).order_by(func.sum(AiUsage.total_tokens).desc())
        out = []
        for r in db.execute(query).all():
            *labels, calls, prompt, completion, reasoning, total = r
            out.append({
                **{k.key: v for k, v in zip(keys, labels)},
                "calls": calls,
                "prompt_tokens": prompt or 0,
                "completion_tokens": completion or 0,
                "reasoning_tokens": reasoning or 0,
                "total_tokens": total or 0,
            })
        return out

    refused = db.scalar(
        select(func.count()).select_from(AiUsage).where(AiUsage.created >= since, AiUsage.status == "no_balance")
    )
    return {
        "days": days,
        "totals": rows()[0],
        "refused_for_balance": refused,
        "by_feature": rows(AiUsage.feature),
        "by_area": rows(AiUsage.area, AiUsage.feature)[:25],
        "by_model": rows(AiUsage.model),
    }


# ---------- The free pilot's daily allowance ----------
# Soulplex pays for every model call in the pilot, so the platform as a whole has a daily token allowance, held in
# the database so the API and the worker share one count. Each call reserves its most it could cost before it is
# made, in one conditional update, so two processes can never both take the last of it; the answer's real usage
# then replaces the reservation. A call that dies without saying what it used keeps its reservation: the count
# errs towards spent. AI_DAILY_TOKEN_LIMIT sets the allowance. 0 turns it off outside production only.

DEFAULT_DAILY_TOKENS = 2_000_000
MAX_DAILY_TOKENS = 1_000_000_000  # the counter is a 32-bit integer
BUDGET = "ai_tokens"


class BudgetSetting(ValueError):
    """AI_DAILY_TOKEN_LIMIT can't be used as set."""


def _production():
    import os

    return os.getenv("APP_ENV", "development") == "production"


def configured_limit():
    """The allowance as set, checked. Production may not run without one."""
    import os

    raw = os.getenv("AI_DAILY_TOKEN_LIMIT", "").strip()
    if not raw:
        return DEFAULT_DAILY_TOKENS
    try:
        value = int(raw)
    except ValueError:
        raise BudgetSetting("AI_DAILY_TOKEN_LIMIT must be a whole number of tokens.") from None
    if value < 0 or value > MAX_DAILY_TOKENS:
        raise BudgetSetting(f"AI_DAILY_TOKEN_LIMIT must be between 1 and {MAX_DAILY_TOKENS:,}.")
    if value == 0 and _production():
        raise BudgetSetting("AI_DAILY_TOKEN_LIMIT=0 (no limit) is not allowed in production.")
    return value


def require_limit():
    """At start-up, on the API and the worker: production refuses to run with no limit or a broken one."""
    if _production():
        try:
            configured_limit()
            configured_minds_limit()
        except BudgetSetting as exc:
            raise RuntimeError(str(exc)) from None


# Dates that Hello Minds speak on Soulplex's own Builder account cost Cognition, which the token count above doesn't
# see. They have their own daily allowance, a number of dates, counted the same way. A date counts when at least one
# of its two Minds is Soulplex's. MINDS_DAILY_DATE_LIMIT sets it; 0 turns it off outside production only.

DEFAULT_MINDS_DATES = 100
MAX_MINDS_DATES = 100_000
MINDS_BUDGET = "minds_dates"


def configured_minds_limit():
    import os

    raw = os.getenv("MINDS_DAILY_DATE_LIMIT", "").strip()
    if not raw:
        return DEFAULT_MINDS_DATES
    try:
        value = int(raw)
    except ValueError:
        raise BudgetSetting("MINDS_DAILY_DATE_LIMIT must be a whole number of dates.") from None
    if value < 0 or value > MAX_MINDS_DATES:
        raise BudgetSetting(f"MINDS_DAILY_DATE_LIMIT must be between 1 and {MAX_MINDS_DATES:,}.")
    if value == 0 and _production():
        raise BudgetSetting("MINDS_DAILY_DATE_LIMIT=0 (no limit) is not allowed in production.")
    return value


def take_minds_date():
    """Take one Hello Minds date from today's allowance. False when it's used up. Raises if the count can't be
    read or written, so a date never goes ahead uncounted."""
    from .db import Quota
    from sqlalchemy import update
    from sqlalchemy.exc import IntegrityError

    try:
        limit = configured_minds_limit()
    except BudgetSetting:
        log.warning("minds_budget setting=invalid fallback=%d", DEFAULT_MINDS_DATES)
        limit = DEFAULT_MINDS_DATES
    key = f"{MINDS_BUDGET}:{int(time.time() // 86400)}"
    with SessionLocal() as db:
        if not db.get(Quota, key):
            try:
                db.add(Quota(key=key, count=0))
                db.commit()
            except IntegrityError:
                db.rollback()
        changed = update(Quota).where(Quota.key == key).values(count=Quota.count + 1)
        if limit:
            changed = changed.where(Quota.count + 1 <= limit)
        taken = db.execute(changed).rowcount
        db.commit()
    return bool(taken)


def minds_dates_today():
    from .db import Quota

    with SessionLocal() as db:
        row = db.get(Quota, f"{MINDS_BUDGET}:{int(time.time() // 86400)}")
        return row.count if row else 0


def daily_limit():
    """The allowance in force. A bad setting never means no limit: it falls back to the default."""
    try:
        return configured_limit()
    except BudgetSetting:
        log.warning("ai_budget setting=invalid fallback=%d", DEFAULT_DAILY_TOKENS)
        return DEFAULT_DAILY_TOKENS


def _day_start():
    return int(time.time() // 86400) * 86400


def _key(day=None):
    return f"{BUDGET}:{int(time.time() // 86400) if day is None else day}"


class Reservation:
    def __init__(self, key, tokens):
        self.key, self.tokens, self.open = key, tokens, True


def reserve(tokens):
    """Take `tokens` from today's allowance, or return None if it would go over. Raises if the count can't be
    read or written: a model call never goes ahead unbudgeted."""
    from .db import Quota
    from sqlalchemy import update
    from sqlalchemy.exc import IntegrityError

    tokens = max(1, int(tokens))
    limit, key = daily_limit(), _key()
    with SessionLocal() as db:
        if not db.get(Quota, key):
            try:
                db.add(Quota(key=key, count=0))
                db.commit()
            except IntegrityError:
                db.rollback()  # another process started the day first
        changed = update(Quota).where(Quota.key == key).values(count=Quota.count + tokens)
        if limit:
            changed = changed.where(Quota.count + tokens <= limit)
        taken = db.execute(changed).rowcount
        db.commit()
    return Reservation(key, tokens) if taken else None


def settle(reservation, used):
    """Replace a reservation with what the call really used (0 when it was refused before any work)."""
    from .db import Quota
    from sqlalchemy import update

    if not reservation or not reservation.open:
        return
    reservation.open = False
    delta = max(0, int(used)) - reservation.tokens
    if not delta:
        return
    try:
        with SessionLocal() as db:
            db.execute(update(Quota).where(Quota.key == reservation.key).values(count=Quota.count + delta))
            db.commit()
    except Exception:
        log.warning("ai_budget settle failed; the reservation stands", exc_info=True)


def spent_today():
    """Tokens used or reserved today, across every process."""
    from .db import Quota

    with SessionLocal() as db:
        row = db.get(Quota, _key())
        return int(row.count) if row else 0


def over_allowance():
    limit = daily_limit()
    return bool(limit) and spent_today() >= limit
