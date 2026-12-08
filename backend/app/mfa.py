"""Two-step sign-in for operators.

An operator can read reports and every member's account status, approve people and suspend them, so a password alone
isn't enough. After signing in, an operator proves they hold their authenticator app (time-based six-digit codes,
RFC 6238, the kind Google Authenticator, 1Password and Authy make) before any operator page opens. The proof
belongs to that one browser session and lasts 12 hours. A code works once.

Wrong guesses are slowed down without letting a stranger lock the operator out. A browser that has passed the check
before carries a "known browser" cookie for 90 days. Each session gets five tries a day. Browsers that aren't known share
twenty tries a day per operator, and running out of those sends an alert; the operator's own known browser keeps
working through it. So whoever has the password can neither guess a code (at most 20 tries against 1 in 333,000) nor
lock the operator out.

Setting it up is done on the server, like making someone an operator: `python -m app.mfa setup operator@example.com`
prints the key to add to the app, and the first code typed in the browser confirms it. The browser can't start a
setup: otherwise whoever learned an operator's password first could enrol their own phone. Starting over (a lost
phone) is `python -m app.mfa reset operator@example.com`, which also signs that operator out everywhere.

The authenticator keys are encrypted in the database with MINDS_TOKEN_KEYS (AES-256-GCM, each bound to its own
setting), the key Render already generates for Minds Connect. A database copy or backup on its own doesn't reveal them.
Production refuses to set one up without that key. A key stored before this was added is encrypted the next time its
operator types a code.
"""

import base64, hashlib, hmac, os, secrets, struct, sys, time
from urllib.parse import quote

from sqlalchemy import delete, select

from .db import Setting

STEP = 30
DIGITS = 6
VALID_FOR = 12 * 3600
DEVICE_COOKIE = "soulplex_known_browser"
DEVICE_DAYS = 90
TRIES_PER_SESSION = 5
TRIES_FROM_NEW_BROWSERS = 20
ISSUER = "Soulplex"


def _get(db, key):
    row = db.get(Setting, key)
    return row.value if row else None


def _set(db, key, value):
    db.merge(Setting(key=key, value=value))


def _sealing():
    from . import minds_oauth

    try:
        return bool(minds_oauth._keys())
    except ValueError:
        return False


def _secret(db, key):
    """An authenticator key, decrypted. One stored before encryption is returned as it is."""
    from . import minds_oauth

    value = _get(db, key)
    if not value or not value.startswith("v1."):
        return value
    try:
        return minds_oauth.unseal(value, key)
    except minds_oauth.KeyMissing:
        raise RuntimeError("An authenticator key can't be decrypted: MINDS_TOKEN_KEYS no longer has its key.") from None


def _store_secret(db, key, secret):
    from . import minds_oauth

    if _sealing():
        secret = minds_oauth.seal(secret, key)
    elif os.getenv("APP_ENV") == "production":
        raise ValueError("Set MINDS_TOKEN_KEYS first: production stores authenticator keys only encrypted.")
    _set(db, key, secret)


def code_at(secret, step):
    """The six-digit code for a base32 secret at a time step."""
    key = base64.b32decode(secret + "=" * (-len(secret) % 8))
    digest = hmac.new(key, struct.pack(">Q", step), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    number = struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF
    return str(number % 10**DIGITS).zfill(DIGITS)


def _matching_step(secret, code, now=None):
    """The time step a code belongs to, allowing one step of clock drift either way, or None."""
    if not isinstance(code, str) or len(code) != DIGITS or not code.isdigit():
        return None
    now = int((now or time.time()) // STEP)
    for step in (now - 1, now, now + 1):
        if hmac.compare_digest(code_at(secret, step), code):
            return step
    return None


def enrolled(db, user_id):
    return bool(_get(db, "totp:" + user_id))


def pending(db, user_id):
    return bool(_get(db, "totp_pending:" + user_id))


def start(db, user):
    """A new secret waiting to be confirmed, with the link an authenticator app reads. Refused once enrolled."""
    if enrolled(db, user.id):
        raise ValueError("Two-step sign-in is already set up for this account.")
    secret = base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")
    _store_secret(db, "totp_pending:" + user.id, secret)
    label = quote(f"{ISSUER}:{user.email}")
    return {
        "secret": secret,
        "uri": f"otpauth://totp/{label}?secret={secret}&issuer={ISSUER}&digits={DIGITS}&period={STEP}",
    }


def confirm(db, user, session_digest, code):
    """Check a code. The first good one finishes setting up. Marks this session as proven. False if it's wrong."""
    secret = _secret(db, "totp:" + user.id)
    pending = None if secret else _secret(db, "totp_pending:" + user.id)
    step = _matching_step(secret or pending or "", code) if (secret or pending) else None
    last = int(_get(db, "totp_last:" + user.id) or -1)
    if step is None or step <= last:  # wrong, or already used
        return False
    _set(db, "totp_last:" + user.id, str(step))
    if pending:
        _store_secret(db, "totp:" + user.id, pending)
        db.execute(delete(Setting).where(Setting.key == "totp_pending:" + user.id))
    elif not _get(db, "totp:" + user.id).startswith("v1.") and _sealing():
        _store_secret(db, "totp:" + user.id, secret)  # stored before encryption: encrypt it now
    _set(db, "mfa_session:" + session_digest, str(time.time() + VALID_FOR))
    return True


def proven(db, session_digest):
    until = _get(db, "mfa_session:" + session_digest) if session_digest else None
    try:
        return bool(until) and float(until) > time.time()
    except ValueError:
        return False


def forget_session(db, session_digest):
    db.execute(delete(Setting).where(Setting.key == "mfa_session:" + session_digest))


def _device_key(token):
    return "mfa_device:" + hashlib.sha256(token.encode()).hexdigest()


def remember_browser(db, user_id):
    """A new known-browser token for the cookie. Only its digest is stored."""
    token = secrets.token_urlsafe(32)
    _set(db, _device_key(token), f"{user_id}|{time.time() + DEVICE_DAYS * 86400}")
    return token


def known_browser(db, user_id, token):
    if not token or len(token) > 100:
        return False
    owner, _, until = (_get(db, _device_key(token)) or "").partition("|")
    try:
        return hmac.compare_digest(owner, user_id) and float(until) > time.time()
    except ValueError:
        return False


def prune(db):
    """Proofs whose 12 hours are over, and known browsers whose 90 days are."""
    now = time.time()
    rows = db.execute(select(Setting.key, Setting.value).where(
        Setting.key.like("mfa_session:%") | Setting.key.like("mfa_device:%"))).all()
    for key, value in rows:
        try:
            gone = float(value.rpartition("|")[2]) <= now
        except ValueError:
            gone = True
        if gone:
            db.execute(delete(Setting).where(Setting.key == key))


def reset(db, user_id):
    """Start over: the next sign-in sets up a new authenticator. The operator is signed out everywhere, so no session
    proven with the old one lives on."""
    from .db import AuthSession

    for prefix in ("totp:", "totp_pending:", "totp_last:"):
        db.execute(delete(Setting).where(Setting.key == prefix + user_id))
    db.execute(delete(Setting).where(Setting.key.like("mfa_device:%"), Setting.value.like(user_id + "|%")))
    db.execute(delete(AuthSession).where(AuthSession.user_id == user_id))


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] not in ("setup", "reset"):
        sys.exit("Usage: python -m app.mfa setup|reset <operator email>")
    from .db import SessionLocal, User

    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == sys.argv[2].lower()))
        if not user or user.role != "admin":
            sys.exit("No operator with that email.")
        if sys.argv[1] == "reset":
            reset(db, user.id)
            db.commit()
            print("Two-step sign-in reset and the operator signed out. Run setup to give them a new key.")
            sys.exit(0)
        try:
            new = start(db, user)
        except ValueError as exc:
            sys.exit(f"{exc} Run reset first to replace it." if enrolled(db, user.id) else str(exc))
        db.commit()
    print("Add this key to the operator's authenticator app, then sign in and type the code it shows:")
    print("  key:  " + " ".join(new["secret"][i:i + 4] for i in range(0, len(new["secret"]), 4)))
    print("  link: " + new["uri"])
