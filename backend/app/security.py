import os, hashlib, secrets, hmac, ipaddress, threading, time
from pathlib import Path
from fastapi import HTTPException, Request
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from .db import AuthSession, AuthToken, MindTask, User, Quota, Event


def _load_dotenv():
    """Load the project .env without overriding variables already set in the process."""
    if os.environ.get("SOULPLEX_SKIP_DOTENV"):  # tests run with their own environment
        return
    root = Path(__file__).resolve().parents[2]
    for path in (root / ".env", root / "backend" / ".env"):
        if not path.is_file():
            continue
        for raw in path.read_text().splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                value = value[1:-1]
            if key:
                os.environ.setdefault(key, value)


_load_dotenv()

PRODUCTION = os.getenv("APP_ENV", "development") == "production"
# APP_ORIGIN may list several sites, comma-separated (a custom domain, its www form, the
# onrender.com address). The first is the canonical one used in emailed links. Render's own
# address is always allowed.
ORIGINS = [
    o.strip().rstrip("/")
    for o in (
        os.getenv("APP_ORIGIN") or os.getenv("RENDER_EXTERNAL_URL") or "http://localhost:8000"
    ).split(",")
    if o.strip()
]
if os.getenv("RENDER_EXTERNAL_URL", "").rstrip("/") not in ORIGINS + [""]:
    ORIGINS.append(os.environ["RENDER_EXTERNAL_URL"].rstrip("/"))
ORIGIN = ORIGINS[0]


# One hash needs 64 MB, so a burst of sign-ins must queue instead of exhausting a small server's memory.
HASH_SLOTS = threading.BoundedSemaphore(2)


def _scrypt(password, salt, work):
    word, salt = password.encode(), salt.encode()
    with HASH_SLOTS:
        try:
            return hashlib.scrypt(word, salt=salt, n=work, r=8, p=1, maxmem=128 * 1024 * 1024).hex()
        except (ValueError, MemoryError):  # each check needs 64 MB, and the server had none left: that is no wrong password
            from . import alerts

            alerts.note("out_of_memory", "checking a password")
            raise HTTPException(503, "Soulplex is busy right now. Your password wasn't checked. Please try again in a moment.") from None


def hash_password(password):
    salt = secrets.token_hex(16)
    work = 65536
    key = _scrypt(password, salt, work)
    return f"scrypt${work}${salt}${key}"


def check_password(password, encoded):
    try:
        if encoded.startswith("scrypt$"):
            _, work, salt, key = encoded.split("$")
            work = int(work)
            if work not in (16384, 32768, 65536):
                return False
        else:
            # Existing v1 accounts are rehashed on a successful sign-in.
            salt, key = encoded.split(":")
            work = 16384
        actual = _scrypt(password, salt, work)
        return hmac.compare_digest(key, actual)
    except (ValueError, TypeError):
        return False


# Equalize known/unknown login work without generating a fresh expensive hash
# for every unknown address. This value is deliberately not a real account.
DUMMY_HASH = hash_password("constant-dummy-password")


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def new_session(db, user, response):
    raw = secrets.token_urlsafe(32)
    csrf = secrets.token_urlsafe(32)
    db.add(
        AuthSession(
            token=digest(raw),
            user_id=user.id,
            csrf=csrf,
            expires=time.time() + 86400 * 7,
        )
    )
    response.set_cookie(
        "soulplex_session",
        raw,
        httponly=True,
        secure=PRODUCTION,
        samesite="lax",
        max_age=86400 * 7,
        path="/",
    )
    response.delete_cookie(LEAVING, path="/", secure=PRODUCTION, httponly=True, samesite="lax")  # a new sign-in is a new choice
    return csrf


# The page sets this when someone presses Sign out and Soulplex can't be reached. The session cookie can't be removed by
# a page, so whoever uses that browser next would still hold it: the first request that brings both ends the session.
LEAVING = "soulplex_leaving"


def authenticate(request, db, mutate=False):
    session = db.get(AuthSession, digest(request.cookies.get("soulplex_session", "")))
    if session and request.cookies.get(LEAVING):
        from . import mfa

        mfa.forget_session(db, session.token)
        db.delete(session)
        db.commit()
        raise HTTPException(401, "Please sign in.")
    if not session or session.expires < time.time():
        raise HTTPException(401, "Please sign in.")
    user = db.get(User, session.user_id)
    if not user or user.disabled:
        raise HTTPException(401, "Account unavailable.")
    if mutate and not hmac.compare_digest(
        request.headers.get("X-CSRF-Token", "").encode(), session.csrf.encode()
    ):
        raise HTTPException(403, "Refresh this page before continuing.")
    return user, session


def client_ip(request):
    """Who is calling, for rate limits. Behind a proxy the socket address is the proxy's, the same for everyone.

    TRUSTED_IP_HEADER names the header the proxy itself sets and a visitor can't forge. Render is always behind
    Cloudflare, which overwrites CF-Connecting-IP, so it is the default there. Without a proxy no header is trusted."""
    name = os.getenv("TRUSTED_IP_HEADER", "").strip() or ("cf-connecting-ip" if os.getenv("RENDER") else "")
    value = request.headers.get(name, "").split(",")[-1].strip() if name else ""
    try:
        address = ipaddress.ip_address(value)
    except ValueError:
        return request.client.host if request.client else "local"
    # One home or phone gets a whole /64 of IPv6, so that is one visitor.
    return str(ipaddress.ip_network(f"{address}/64", strict=False)) if address.version == 6 else str(address)


def prune(db):
    """Expired sessions, links and old counters. They are refused already; this stops them piling up."""
    today = int(time.time() // 86400)
    db.execute(delete(AuthSession).where(AuthSession.expires < time.time()))
    db.execute(delete(AuthToken).where(AuthToken.expires < time.time()))
    from . import mfa

    mfa.prune(db)
    from . import erasure

    erasure.prune(db)
    from . import early_access

    early_access.prune(db)
    for day in range(today - 40, today - 1):
        db.execute(delete(Quota).where(Quota.key.like(f"%:{day}")))
    db.execute(delete(MindTask).where(MindTask.status == "done", MindTask.updated < time.time() - 30 * 86400))


def quota(db, key, limit, why="Daily pilot limit reached. Please try tomorrow."):
    full = f"{key}:{int(time.time() // 86400)}"
    if not db.get(Quota, full):
        try:
            with db.begin_nested():
                db.add(Quota(key=full, count=0))
                db.flush()
        except IntegrityError:
            pass
    result = db.execute(
        update(Quota)
        .where(Quota.key == full, Quota.count < limit)
        .values(count=Quota.count + 1)
    )
    if not result.rowcount:
        raise HTTPException(429, why)


def log(db, user, kind, resource=""):
    db.add(Event(user_id=user.id, kind=kind, resource=resource))
