"""A page broke on someone's screen, or a request or the worker did. The team hears where, and never who or what they wrote.

An error's own message is the problem: it can quote a name, a chat line or a link with a secret in it. So no message is
ever sent, not even a cleaned one. What a browser may tell us is picked from the short lists below, plus positions in our
own scripts, and anything else becomes "other" or is dropped. frontend/src/report.ts picks from the same lists before it
sends (the phone app at /app has its own copy, src/state/report.ts), and this file checks again, because anyone can post here.

Each report goes to the log as `page_error ...` or `server_error ...`, to the alert channel (ALERT_WEBHOOK_URL), and to
Sentry when SENTRY_DSN is set. There is no Sentry script on the page and no Sentry library here: this server writes the
whole event itself, so nothing is added to it on the way (no address, cookie, header or account).
"""

import functools
import json
import logging
import os
import re
import threading
import time
import traceback
import uuid
from array import array
from bisect import bisect_right
from collections import deque
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.exc import InterfaceError, OperationalError, TimeoutError as PoolTimeout
from sqlalchemy.orm import Session

from . import alerts
from .db import get_db
from .version import VERSION

log = logging.getLogger("soulplex.errors")
router = APIRouter()

# What went wrong, in our words. The browser sends the key.
WHAT = {
    "null_read": "read something from an empty value", "null_write": "wrote to an empty value", "not_function": "called something that isn't a function",
    "not_iterable": "looped over something that isn't a list", "not_defined": "used a name that doesn't exist", "too_deep": "called itself without end",
    "json": "couldn't read an answer", "download": "a part of the site couldn't be downloaded", "dom": "the page was changed from outside, often by a translator",
    "storage": "the browser refused to store something", "syntax": "the browser can't read our code", "react": "React stopped the page",
    "other": "something unexpected",
}
TYPES = {
    "Error", "TypeError", "ReferenceError", "RangeError", "SyntaxError", "EvalError", "URIError", "AggregateError", "NotFoundError",
    "HierarchyRequestError", "InvalidStateError", "QuotaExceededError", "SecurityError", "NotAllowedError", "NotSupportedError", "DataCloneError",
}
KINDS = {"error": "went wrong", "promise": "went wrong in the background", "screen": "a page stopped", "start": "the site didn't start"}
PAGES = {"front", "home", "agent", "discover", "dates", "insights", "settings", "operator", "setup"}
A_DAY, ALL_DAY = 20, 1000  # reports taken from one address, and from everyone
LOUD_AN_HOUR = 6  # different faults an hour that reach the alert channel. The log and Sentry get every one
_loud = deque()
_busy = threading.BoundedSemaphore(4)
_quiet_until = 0.0


class Frame(BaseModel):
    model_config = ConfigDict(extra="forbid")
    file: str = Field(pattern=r"^[\w+\[\]-]{1,80}\.js$")  # the phone app names one after its screen: "[id]-0c36….js"
    line: int = Field(ge=1, le=1_000_000)
    col: int = Field(ge=0, le=100_000_000)


class PageError(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: str = Field(default="error", max_length=20)
    what: str = Field(default="other", max_length=20)
    type: str = Field(default="Error", max_length=40)
    page: str = Field(default="front", max_length=20)
    react: int = Field(default=0, ge=0, le=9999)  # React's own error number
    width: int = Field(default=0, ge=0, le=20000)
    frames: list[Frame] = Field(default_factory=list, max_length=12)


# ---- where: from a position in the built script to a line of our source ----

_DIGITS = {c: i for i, c in enumerate("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/")}


def _maps():
    """The full site's, then the phone app's. Neither folder is served."""
    from . import mobile_web

    return Path(os.getenv("STATIC_DIR", "../frontend/dist")) / "maps", mobile_web.ROOT / "maps"


@functools.lru_cache(maxsize=24)
def _positions(path, _changed):
    """A source map as (names of our files, [per built line: columns, file numbers, source lines])."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    lines, source, at = [], 0, 0
    for row in data["mappings"].split(";"):
        cols, files, rows, col = array("l"), array("l"), array("l"), 0
        for segment in row.split(",") if row else ():
            values, value, shift = [], 0, 0
            for c in segment:
                digit = _DIGITS[c]
                value |= (digit & 31) << shift
                if digit & 32:
                    shift += 5
                else:
                    values.append(-(value >> 1) if value & 1 else value >> 1)
                    value = shift = 0
            col += values[0]
            if len(values) >= 4:
                source += values[1]
                at += values[2]
                cols.append(col), files.append(source), rows.append(at + 1)
        lines.append((cols, files, rows))
    return data["sources"], lines


def _place(frame):
    """("src/pages/Dates.tsx", 212), or None for a script this server didn't build: an older version, or made up."""
    path = next((p for p in (folder / (frame.file + ".map") for folder in _maps()) if p.is_file()), None)
    if not path:
        return None
    try:
        sources, lines = _positions(str(path), path.stat().st_mtime_ns)
        cols, files, rows = lines[frame.line - 1]
        i = bisect_right(cols, max(0, frame.col - 1)) - 1
        if i < 0:
            return None
        return re.sub(r"^(?:\.\./)+", "", sources[files[i]])[:160], rows[i]
    except (OSError, ValueError, LookupError):
        return None


def _device(agent):
    """The kind of phone and browser, from fixed words and a version number. The header itself is never kept."""
    def first(table):
        for name, pattern in table:
            found = re.search(pattern, agent)
            if found:
                return name + (" " + found.group(1)[:3] if found.groups() and found.group(1) else "")
        return "other"

    system = first((("iOS", r"(?:iPhone|iPad|iPod).{0,40}? OS (\d+)"), ("Android", r"Android (\d+)"), ("Android", r"Android"), ("Windows", r"Windows"), ("macOS", r"Mac OS X"), ("Linux", r"Linux")))
    browser = first((("Samsung", r"SamsungBrowser/(\d+)"), ("Edge", r"Edg[A-Za-z]*/(\d+)"), ("Opera", r"OPR/(\d+)"), ("Firefox", r"(?:Firefox|FxiOS)/(\d+)"),
                     ("Chrome", r"(?:Chrome|CriOS)/(\d+)"), ("Safari", r"Version/(\d+).*Safari"), ("Safari", r"AppleWebKit")))
    inside = first((("Instagram", r"Instagram"), ("WhatsApp", r"WhatsApp"), ("Facebook", r"FBA[NV]|FB_IAB"), ("TikTok", r"musical_ly|BytedanceWebview|TikTok"), ("Snapchat", r"Snapchat")))
    return system, browser, "" if inside == "other" else inside


# ---- telling the team ----

def dsn():
    """(address to send to, key) from SENTRY_DSN, or None. Sentry itself, or anything that speaks its protocol."""
    raw = os.getenv("SENTRY_DSN", "").strip()
    if not raw:
        return None
    try:
        parts = urlsplit(raw)
        path = re.fullmatch(r"((?:/[\w.-]+)*)/(\d+)/?", parts.path)
        near = parts.hostname in ("localhost", "127.0.0.1")
        if path and parts.username and parts.hostname and (parts.scheme == "https" or (parts.scheme == "http" and near)):
            host = parts.hostname + (f":{parts.port}" if parts.port else "")
            return f"{parts.scheme}://{host}{path[1]}/api/{path[2]}/envelope/", parts.username
    except ValueError:
        pass
    log.warning("sentry dsn=refused reason=not_a_dsn")
    return None


def receiver():
    """Who gets these reports, for the privacy notice. Empty when nobody outside does."""
    to = dsn()
    host = urlsplit(to[0]).hostname if to else ""
    return "Sentry" if host == "sentry.io" or host.endswith(".sentry.io") else host


def send(event):
    """One event to Sentry. True when it was taken. Never raises: a report must not break anything else."""
    global _quiet_until
    to = dsn()
    if not to or time.time() < _quiet_until:
        return False
    import httpx

    body = json.dumps(event, ensure_ascii=True)
    head = json.dumps({"event_id": event["event_id"], "sent_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
    item = json.dumps({"type": "event", "length": len(body)})
    try:
        r = httpx.post(to[0], content=f"{head}\n{item}\n{body}\n", timeout=5, headers={
            "Content-Type": "application/x-sentry-envelope", "User-Agent": "soulplex",
            "X-Sentry-Auth": f"Sentry sentry_version=7, sentry_client=soulplex/{VERSION}, sentry_key={to[1]}"})
        if r.status_code == 429:
            _quiet_until = time.time() + 600
        r.raise_for_status()
        return True
    except Exception as exc:
        log.warning("sentry send=failed error=%s", type(exc).__name__)
        return False


def _event(platform, where, kind, words, frames, tags, transaction):
    """The whole event. `frames` are (file, line, function), the culprit last, all from our own source."""
    return {
        "event_id": uuid.uuid4().hex, "timestamp": time.time(), "platform": platform, "level": "error",
        "release": "soulplex@" + VERSION, "environment": "production" if os.getenv("APP_ENV") == "production" else "development",
        "transaction": transaction, "tags": {k: v for k, v in tags.items() if v}, "fingerprint": [kind, words, where],
        "sdk": {"name": "soulplex", "version": VERSION},
        "exception": {"values": [{"type": kind, "value": f"{words} ({where})", "stacktrace": {"frames": [
            {"filename": f, "lineno": n, "in_app": not f.startswith("node_modules/"), **({"function": fn} if fn else {})} for f, n, fn in frames]}} ]},
    }


def _tell(name, fault, text, event):
    """The alert channel hears of a fault at once, and of the same one again after ALERT_EVERY_MINUTES."""
    now = time.time()
    while _loud and now - _loud[0] > 3600:
        _loud.popleft()
    if len(_loud) < LOUD_AN_HOUR and alerts.alert(name, text, about=fault):
        _loud.append(now)
    send(event)


def _aside(fn, *args):
    """In the background, a few at a time. When all are busy the report stays in the log only."""
    if not _busy.acquire(blocking=False):
        return

    def run():
        try:
            fn(*args)
        except Exception as exc:
            log.warning("error report failed error=%s", type(exc).__name__)
        finally:
            _busy.release()

    threading.Thread(target=run, daemon=True).start()


def page(body, agent=""):
    kind = body.kind if body.kind in KINDS else "error"
    what = body.what if body.what in WHAT else "other"
    name = body.type if body.type in TYPES else "Error"
    screen = body.page if body.page in PAGES else "other"
    places = [p for p in map(_place, body.frames) if p]
    ours = [p for p in places if p[0].startswith(("src/", "phone/src/"))]
    where = "{}:{}".format(*(ours or places)[0]) if places else "an older version of the site" if body.frames else f"the {screen} page"
    system, browser, inside = _device(agent)
    words = f"{KINDS[kind]}: {WHAT[what]}" + (f" (React {body.react})" if what == "react" and body.react else "")
    log.warning("page_error where=%s kind=%s what=%s type=%s page=%s device=%s browser=%s inside=%s width=%d",
                where, kind, what, name, screen, system, browser, inside or "-", body.width)
    event = _event("other", where, name, words, [(f, n, "") for f, n in reversed(places)],
                   {"part": "phone app" if where.startswith("phone/") else "website", "kind": kind, "page": screen, "os": system, "browser": browser, "inside": inside, "width": str(body.width or "")}, screen)
    device = ", ".join(x for x in (system, browser, inside and f"inside {inside}") if x)
    _tell("page_broke", f"{where}|{what}", f"{words}, at {where}, {screen} page, {device}", event)


_HERE = Path(__file__).resolve().parent


def server(exc, where, wait=False, quiet=False):
    """Something our own code didn't expect. Only the kind of error and the lines of our code it passed through."""
    try:
        frames = []
        for f in traceback.extract_tb(exc.__traceback__):
            path = Path(f.filename)
            if path.is_relative_to(_HERE):
                frames.append(("app/" + path.relative_to(_HERE).as_posix(), f.lineno or 0, f.name))
        place = "{}:{}".format(*frames[-1][:2]) if frames else "unknown"
        kind = type(exc).__name__[:60]
        log.warning("server_error where=%s type=%s during=%s", place, kind, where)
        event = _event("python", place, kind, "unexpected error", frames[-20:], {"part": os.getenv("SOULPLEX_SERVICE", "web")}, where)
        if quiet or isinstance(exc, (OperationalError, InterfaceError, PoolTimeout)):  # another alert covers it, or it's the database
            (send(event) if wait else _aside(send, event))
        elif wait:
            _tell("server_error", place + kind, f"{kind} at {place}, during {where}", event)
        else:
            _aside(_tell, "server_error", place + kind, f"{kind} at {place}, during {where}", event)
    except Exception as failed:
        log.warning("error report failed error=%s", type(failed).__name__)


def test_event():
    return send(_event("python", "launch-check", "Test", "this is a test, nothing is wrong", [], {"part": "launch-check"}, "launch-check"))


@router.post("/api/page-error")
def page_error(body: PageError, request: Request, db: Session = Depends(get_db)):
    """Open to everyone, because the sign-in page can break too. It answers the same whatever becomes of the report."""
    import hashlib

    from .security import client_ip, quota

    try:
        quota(db, "page-error:" + hashlib.sha256(client_ip(request).encode()).hexdigest(), A_DAY)
        quota(db, "page-error-all", ALL_DAY)
        db.commit()
    except HTTPException:
        db.rollback()
        return {"ok": True}
    _aside(page, body, request.headers.get("user-agent", "")[:600])
    return {"ok": True}
