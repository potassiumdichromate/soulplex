"""Is the worker alive, and does an operator hear about it when something breaks?

The worker writes a heartbeat to the database every half minute. The API reads it: `/api/health` says whether the
worker is keeping up, and `/api/health/worker` answers 503 when it isn't, for an uptime monitor to watch.

Alerts go to ALERT_WEBHOOK_URL (Slack, Discord or any service that takes `{"text": ...}`), and always to the log
as `alert kind=...`. They carry what broke and how often, never a member's name, words or id. Each kind is sent at most
once every ALERT_EVERY_MINUTES (30) per process, so a fault that lasts an hour is two messages, not hundreds.
"""

import json
import logging
import os
import threading
import time
from collections import deque
from urllib.parse import urlsplit

from .db import SessionLocal, Setting

log = logging.getLogger("soulplex.alerts")
HEARTBEAT = "worker_heartbeat"
BEAT_EVERY = 30
LATE_AFTER = 180  # six missed beats

# Some faults need a person at once (the money ran out, the setup is wrong). Others only matter when they repeat.
AT_ONCE = {
    "ai_no_balance", "ai_over_daily_allowance", "ai_budget_unavailable", "ai_no_provider_for_trust_mode", "ai_not_set",
    "worker_late", "worker_crashed", "admin_code_guessing", "member_report", "member_report_waiting", "minds_over_daily_allowance",
}
REPEATS = 5  # ... within
WINDOW = 600  # seconds

_sent: dict[str, float] = {}
_seen: dict[str, deque] = {}
_lock = threading.Lock()


def _every():
    try:
        return max(1, int(os.getenv("ALERT_EVERY_MINUTES", "30"))) * 60
    except ValueError:
        return 1800


def webhook():
    """The alert address, or "" when alerts only go to the log. Production sends only over https."""
    url = os.getenv("ALERT_WEBHOOK_URL", "").strip()
    if not url:
        return ""
    parts = urlsplit(url)
    if parts.scheme != "https" and (os.getenv("APP_ENV") == "production" or parts.hostname not in ("localhost", "127.0.0.1")):
        log.warning("alert webhook=refused reason=not_https")
        return ""
    return url


def _post(url, text):
    import httpx

    try:
        httpx.post(url, json={"text": text, "content": text}, timeout=5).raise_for_status()
        return True
    except Exception as exc:  # an alert that can't be sent must never break what raised it
        log.warning("alert webhook=failed error=%s", type(exc).__name__)
        return False


def _in_background(url, text):
    threading.Thread(target=_post, args=(url, text), daemon=True).start()


def alert(kind, detail="", count=1, wait=False, about=""):
    """Tell an operator. `detail` is a short code or count, never personal data. `wait` sends before returning, for
    a process about to exit. `about` tells faults of one kind apart, so that a second one isn't taken for the first."""
    now = time.time()
    with _lock:
        if now - _sent.get(kind + about, 0) < _every():
            return False
        _sent[kind + about] = now
    service = os.getenv("SOULPLEX_SERVICE", "web")
    log.warning("alert kind=%s detail=%s count=%d service=%s", kind, detail or "-", count, service)
    url = webhook()
    if url:
        text = f"Soulplex alert ({service}): {kind}" + (f" — {detail}" if detail else "") + (f" ({count} in 10 min)" if count > 1 else "")
        (_post if wait else _in_background)(url, text)
    return True


def note(kind, detail=""):
    """Something went wrong once. Alerts at once for faults that need a person, otherwise when it keeps happening."""
    if kind in AT_ONCE:
        return alert(kind, detail)
    now = time.time()
    with _lock:
        times = _seen.setdefault(kind, deque())
        times.append(now)
        while times and now - times[0] > WINDOW:
            times.popleft()
        count = len(times)
    return alert(kind, detail, count) if count >= REPEATS else False


def beat(**stats):
    """The worker is alive. Written in its own transaction."""
    from .version import VERSION

    with SessionLocal() as db:
        db.merge(Setting(key=HEARTBEAT, value=json.dumps({"at": time.time(), "version": VERSION, "alerts": bool(webhook()), **stats})))
        db.commit()


def worker_status(db):
    row = db.get(Setting, HEARTBEAT)
    try:
        data = json.loads(row.value) if row else None
    except ValueError:
        data = None
    if not data:
        return {"state": "never", "seconds_ago": None}
    ago = max(0, int(time.time() - float(data.get("at", 0))))
    return {"state": "ok" if ago <= LATE_AFTER else "late", "seconds_ago": ago, "version": data.get("version"), "alerts": data.get("alerts")}


def report_hours():
    """How long a member's report may wait before the team is reminded (REPORT_REPLY_HOURS, 12)."""
    try:
        return max(1, float(os.getenv("REPORT_REPLY_HOURS", "12")))
    except ValueError:
        return 12


def reports_waiting(db):
    """(open reports, hours the oldest has waited). No names, no words."""
    from sqlalchemy import func, select

    from .db import Report

    n, oldest = db.execute(select(func.count(Report.id), func.min(Report.created)).where(Report.status == "open")).one()
    return n, (time.time() - oldest) / 3600 if oldest else 0


async def watch_worker(every=60):
    """On the API: alert when the worker stops beating, and when a member's report has waited too long. A worker that never started since a fresh database isn't
    reported until it has beaten once, so a local start without a worker stays quiet."""
    import asyncio

    while True:
        await asyncio.sleep(every)
        try:
            def look():
                with SessionLocal() as db:
                    return worker_status(db), reports_waiting(db)

            status, (waiting, hours) = await asyncio.to_thread(look)
            if hours >= report_hours():
                alert("member_report_waiting", f"{waiting} open, the oldest for {hours:.0f} h")
            if status["state"] == "late":
                alert("worker_late", f"last heartbeat {status['seconds_ago']}s ago")
        except Exception:
            log.warning("alert check=worker failed", exc_info=True)
