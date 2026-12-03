"""Minds Connect: a member's own Hello Minds account, and the tokens that act for it.

The wire shapes were read from the published source of @animocabrands/minds-connect 0.1.2. Hello Minds documents the
browser library but not the protocol below it. The client is public: there is a client id and no client secret.

  GET  {auth}/v2/oauth/login   response_type, client_id, redirect_uri, scope, state, code_challenge (S256)
  POST {auth}/v2/oauth/token   JSON {grant_type, client_id, ...} -> {accessToken, refreshToken, expiresIn, scope}
  POST {auth}/v2/oauth/revoke  JSON {token, client_id}

Dates run later in the worker, so this server refreshes the tokens itself. A refresh token is replaced each time it is
used, and the web service and the worker share one database, so a refresh is taken under a lease in the row and saved
only if nothing else changed the row meanwhile. One that may have reached Hello Minds is never sent again at once.
"""

import asyncio
import base64
import hashlib
import json
import logging
import os
import secrets
import time
from urllib.parse import urlencode, urlsplit

import httpx
from sqlalchemy import update

from .db import MindConnection, SessionLocal, User, now
from .minds import MindsError, _Breaker, _retry_after

log = logging.getLogger("soulplex.minds_oauth")

# Tests swap this for httpx.MockTransport. Production leaves it as None.
transport = None

# No scope here can list a member's other Minds or chats, and none reads their email or wallet.
SCOPES = (
    "minds:awaken",
    "minds:enable",
    "minds:disable",
    "minds:status",
    "minds:cognition",
    "conversations:create",
    "messaging:send",
    "messaging:history",
)

SKEW = 60  # refresh this long before the access token ends
LEASE = 45  # longer than the request below can take, so a lease never ends while its request is open
REQUEST_TIMEOUT = 20
WAIT = 25  # how long one caller waits for another's refresh
UNCLEAR = 60  # pause after a refresh whose outcome is not known
BREAKER = _Breaker()


# ---------- Settings ----------


def client_id():
    return os.getenv("MINDS_OAUTH_CLIENT_ID", "").strip()


def redirect_uri():
    return os.getenv("MINDS_OAUTH_REDIRECT_URI", "").strip()


def origin():
    parts = urlsplit(redirect_uri())
    return f"{parts.scheme}://{parts.netloc}" if parts.netloc else ""


def _auth():
    return os.getenv("MINDS_AUTH_BASE", "").strip().rstrip("/") or "https://api.oauth.hellominds.ai"


def _keys():
    """Key id -> 32-byte key. The first one encrypts; the others can still decrypt."""
    found = {}
    for raw in os.getenv("MINDS_TOKEN_KEYS", "").split(","):
        raw = raw.strip()
        if not raw:
            continue
        key = base64.b64decode(raw.replace("-", "+").replace("_", "/") + "=" * (-len(raw) % 4), validate=True)
        if len(key) != 32:
            raise ValueError("each key must be 32 bytes")
        found[hashlib.sha256(b"soulplex-token-key" + key).hexdigest()[:8]] = key
    return found


CALLBACK = "/api/minds/connect/callback"


def member_paid():
    """A Mind on a member's own Hello Minds account spends that member's Cognition. The pilot is free for members,
    so Connect stays off unless an operator sets MINDS_MEMBER_PAID=1 after the pilot."""
    return os.getenv("MINDS_MEMBER_PAID", "").strip() == "1"


def problem():
    """Why Connect is off, in words an operator can act on, or "" when it is on. Never contains a value."""
    if not client_id() and not redirect_uri() and not os.getenv("MINDS_TOKEN_KEYS", "").strip():
        return "not configured"
    if not client_id():
        return "MINDS_OAUTH_CLIENT_ID is not set"
    parts = urlsplit(redirect_uri())
    local = parts.hostname in ("localhost", "127.0.0.1", "testserver") and os.getenv("APP_ENV") != "production"
    if parts.scheme != "https" and not local:
        return "MINDS_OAUTH_REDIRECT_URI must be an https address"
    if parts.path != CALLBACK or parts.query or parts.fragment:
        return f"MINDS_OAUTH_REDIRECT_URI must end in {CALLBACK}"
    if os.getenv("APP_ENV") == "production" and not _auth().startswith("https://"):
        return "MINDS_AUTH_BASE must use https"
    try:
        if not _keys():
            return "MINDS_TOKEN_KEYS is not set"
    except ValueError:
        return "MINDS_TOKEN_KEYS must be base64 of 32 bytes (several are separated by commas)"
    if not member_paid():
        return "off for the free pilot: set MINDS_MEMBER_PAID=1 to let members' own accounts pay"
    return ""


def ready():
    return problem() == ""


# ---------- Encryption at rest ----------


class KeyMissing(Exception):
    pass


def seal(text, bound_to):
    """AES-256-GCM. `bound_to` names the row and field, so a copied value does not open anywhere else."""
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    kid, key = next(iter(_keys().items()))
    nonce = os.urandom(12)
    data = AESGCM(key).encrypt(nonce, text.encode(), bound_to.encode())
    return f"v1.{kid}.{base64.urlsafe_b64encode(nonce + data).decode()}"


def unseal(sealed, bound_to):
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    try:
        version, kid, body = sealed.split(".")
        raw = base64.urlsafe_b64decode(body)
        key = _keys()[kid]
        if version != "v1":
            raise KeyMissing
        return AESGCM(key).decrypt(raw[:12], raw[12:], bound_to.encode()).decode()
    except (KeyError, ValueError, InvalidTag) as exc:
        raise KeyMissing from exc


def seal_tokens(row_id, tokens):
    return {
        "access_enc": seal(tokens["access"], f"{row_id}:access"),
        "refresh_enc": seal(tokens["refresh"], f"{row_id}:refresh"),
        "access_expires": now() + tokens["expires_in"],
        "scopes": tokens["scope"],
        "refreshed": now(),
    }


def _unavailable():
    return MindsError("The stored Hello Minds sign-in could not be read.", 503, "token_key")


# ---------- Protocol ----------


def new_verifier():
    return secrets.token_urlsafe(48)


def authorize_url(state, verifier):
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    query = {
        "response_type": "code",
        "client_id": client_id(),
        "redirect_uri": redirect_uri(),
        "scope": " ".join(SCOPES),
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    }
    return f"{_auth()}/v2/oauth/login?{urlencode(query)}"


def _words(response):
    """Every error word in the reply: the OAuth form {error} or the Hello Minds form {error: {type, subType}}."""
    try:
        body = response.json()
    except ValueError:
        return ""
    err = body.get("error") if isinstance(body, dict) else None
    parts = [err.get("type"), err.get("subType")] if isinstance(err, dict) else [err]
    return " ".join(str(p) for p in parts if p).lower()


class Refused(MindsError):
    """Hello Minds answered, and the answer is no."""

    @property
    def ended(self):
        """The grant itself is over, so only the member can fix it. A wrong client id is our mistake, not theirs."""
        if "client" in self.code:
            return False
        return self.status == 401 or any(w in self.code for w in ("grant", "refresh", "expired", "revoked"))


class Unclear(MindsError):
    """The request may have been carried out. Sending it again could burn a token that was already replaced."""


async def _post(path, body):
    if not BREAKER.allow():
        raise MindsError("Hello Minds sign-in is temporarily unavailable.", 503, "circuit_open")
    try:
        async with httpx.AsyncClient(
            base_url=_auth(), transport=transport, trust_env=False, timeout=REQUEST_TIMEOUT, headers={"User-Agent": "soulplex-minds/1.0"}
        ) as client:
            # The whole exchange is bounded, not each read, so it always ends before the lease does.
            response = await asyncio.wait_for(client.post(path, json=body), REQUEST_TIMEOUT)
    except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
        BREAKER.failure()
        raise MindsError("Hello Minds sign-in could not be reached.", 0, "network_error") from exc
    except (httpx.HTTPError, asyncio.TimeoutError) as exc:
        BREAKER.failure()
        raise Unclear("Hello Minds sign-in did not answer.", 0, "network_error") from exc
    if response.status_code >= 500:
        BREAKER.failure()
        raise Unclear("Hello Minds sign-in failed.", response.status_code, "server_error")
    BREAKER.success()
    if response.status_code == 429:
        raise MindsError("Hello Minds sign-in is busy.", 429, "rate_limited", _retry_after(response))
    if response.status_code >= 400:
        # Only the code words are kept. The rest of the reply can name an account.
        raise Refused("Hello Minds refused the sign-in.", response.status_code, _words(response)[:80] or "refused")
    return response


async def _tokens(body):
    response = await _post("/v2/oauth/token", body)
    try:
        data = response.json()
        tokens = {
            "access": data["accessToken"],
            "refresh": data["refreshToken"],
            "expires_in": float(data["expiresIn"]),
            "scope": data["scope"],
        }
        if not all(isinstance(tokens[k], str) and tokens[k] for k in ("access", "refresh", "scope")):
            raise ValueError
        if not 0 < tokens["expires_in"] < 10 * 365 * 86400:  # also refuses NaN
            raise ValueError
    except (ValueError, KeyError, TypeError) as exc:
        raise Unclear("Hello Minds sent an unreadable sign-in reply.", 502, "bad_tokens") from exc
    return tokens


async def exchange(code, verifier):
    return await _tokens(
        {
            "grant_type": "authorization_code",
            "client_id": client_id(),
            "redirect_uri": redirect_uri(),
            "code": code,
            "code_verifier": verifier,
        }
    )


async def revoke(refresh_token):
    """Raises only when it is worth trying again. A token that is already dead counts as revoked."""
    try:
        await _post("/v2/oauth/revoke", {"token": refresh_token, "client_id": client_id()})
    except Refused as exc:
        if "client" in exc.code:
            raise MindsError("Hello Minds refused the sign-out.", 503, "revoke_refused") from exc
        log.info("Revoke answered %s; treating the token as gone", exc.status)


def missing_scopes(tokens):
    return sorted(set(SCOPES) - set(tokens["scope"].split()))


def account_hash(access_token):
    """A fingerprint of the Hello Minds account, or "". The token came straight from Hello Minds over TLS, and this is
    used only to notice the same account again, never to sign anyone in."""
    try:
        part = access_token.split(".")[1]
        subject = json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))).get("sub")
    except (IndexError, ValueError, AttributeError):
        return ""
    return hashlib.sha256(f"hello-minds:{subject}".encode()).hexdigest() if isinstance(subject, str) and subject else ""


# ---------- Using and refreshing a stored token ----------

_refreshes = set()  # keeps a refresh alive when the request that started it is cancelled


def _read(db, conn_id, closing):
    row = db.get(MindConnection, conn_id)
    if not row or row.status == "closed" or (row.status == "closing" and not closing):
        raise MindsError("This Hello Minds account is not connected.", 401, "not_connected")
    if row.status == "reconnect" or not row.refresh_enc:
        raise MindsError("Sign in to Hello Minds again.", 401, "reconnect_needed")
    return row


async def access_token(conn_id, closing=False, not_version=None):
    """A usable access token and the row version it belongs to.

    `not_version` asks for a newer token than that one, after Hello Minds answered 401 to it."""
    deadline = time.monotonic() + WAIT
    while True:
        with SessionLocal() as db:
            row = _read(db, conn_id, closing)
            version, expires, sealed = row.version, row.access_expires, row.access_enc
            refused = not_version is not None and version <= not_version
            if not refused and expires - SKEW > now():
                try:
                    return unseal(sealed, f"{conn_id}:access"), version
                except KeyMissing as exc:
                    raise _unavailable() from exc
            lease = secrets.token_hex(8)
            taken = db.execute(
                update(MindConnection)
                .where(MindConnection.id == conn_id, MindConnection.version == version, MindConnection.lease_until < now())
                .values(lease_id=lease, lease_until=now() + LEASE)
            ).rowcount
            db.commit()
        if taken:
            # Shielded: a date that is cancelled now must not throw away a token that was already replaced.
            task = asyncio.create_task(_refresh(conn_id, version, lease))
            _refreshes.add(task)
            task.add_done_callback(_settled)
            await asyncio.shield(task)
            not_version = None
            continue
        if not refused and expires - 5 > now():
            try:
                return unseal(sealed, f"{conn_id}:access"), version
            except KeyMissing as exc:
                raise _unavailable() from exc
        if time.monotonic() >= deadline:
            raise MindsError("Another sign-in refresh is still running.", 503, "refresh_busy")
        await asyncio.sleep(0.2)


def _settled(task):
    _refreshes.discard(task)
    if not task.cancelled():
        task.exception()  # read it, so asyncio does not warn when the caller was cancelled first


async def finish_refreshes():
    """On shutdown: let a refresh that is already on the wire save its token."""
    mine = [task for task in _refreshes if task.get_loop() is asyncio.get_running_loop()]
    if mine:
        await asyncio.wait(mine, timeout=REQUEST_TIMEOUT)


def _release(conn_id, lease, pause):
    with SessionLocal() as db:
        db.execute(
            update(MindConnection)
            .where(MindConnection.id == conn_id, MindConnection.lease_id == lease)
            .values(lease_until=now() + pause if pause else 0)
        )
        db.commit()


async def _refresh(conn_id, version, lease):
    with SessionLocal() as db:
        row = db.get(MindConnection, conn_id)
        try:
            refresh = unseal(row.refresh_enc, f"{conn_id}:refresh")
        except KeyMissing as exc:
            _release(conn_id, lease, 0)
            raise _unavailable() from exc
        except AttributeError as exc:
            raise MindsError("This Hello Minds account is not connected.", 401, "not_connected") from exc
    try:
        tokens = await _tokens({"grant_type": "refresh_token", "client_id": client_id(), "refresh_token": refresh})
    except Refused as exc:
        if not exc.ended:
            _release(conn_id, lease, UNCLEAR)
            log.error("Hello Minds refused a refresh (%s); check MINDS_OAUTH_CLIENT_ID", exc.status)
            raise MindsError("Hello Minds refused the sign-in.", 503, "refresh_refused") from exc
        _needs_reconnect(conn_id, version, lease)
        raise MindsError("Sign in to Hello Minds again.", 401, "reconnect_needed") from exc
    except Unclear:
        _release(conn_id, lease, UNCLEAR)
        raise
    except MindsError as exc:
        _release(conn_id, lease, min(exc.retry_after or 5, 300))  # it was not carried out, so it can be sent again
        raise
    values = {**seal_tokens(conn_id, tokens), "version": version + 1, "lease_id": "", "lease_until": 0, "updated": now()}
    for attempt in range(4):
        try:
            with SessionLocal() as db:
                saved = db.execute(
                    update(MindConnection)
                    .where(MindConnection.id == conn_id, MindConnection.version == version, MindConnection.lease_id == lease)
                    .values(**values)
                ).rowcount
                db.commit()
            break
        except Exception:
            # The old token is already spent, so this pair is the only one left: try hard to keep it.
            if attempt == 3:
                log.error("A refreshed Hello Minds sign-in could not be saved; that member must connect again")
                raise
            await asyncio.sleep(0.2 * 2**attempt)
    if not saved:
        # It was disconnected meanwhile, so nothing holds this pair any more.
        try:
            await revoke(tokens["refresh"])
        except MindsError as exc:
            log.warning("A token left over from a disconnect could not be revoked (%s)", exc.code)
        raise MindsError("This Hello Minds account is not connected.", 401, "not_connected")


def _needs_reconnect(conn_id, version, lease):
    with SessionLocal() as db:
        db.execute(
            update(MindConnection)
            .where(MindConnection.id == conn_id, MindConnection.version == version, MindConnection.lease_id == lease)
            .values(access_enc="", refresh_enc="", access_expires=0, lease_id="", lease_until=0, version=version + 1, updated=now())
        )
        db.execute(
            update(MindConnection)
            .where(MindConnection.id == conn_id, MindConnection.refresh_enc == "", MindConnection.status.in_(("pending", "active")))
            .values(status="reconnect", last_error="reconnect_needed")
        )
        db.commit()


def stored_refresh_token(conn_id):
    with SessionLocal() as db:
        row = db.get(MindConnection, conn_id)
        if not row or not row.refresh_enc:
            return ""
        try:
            return unseal(row.refresh_enc, f"{conn_id}:refresh")
        except KeyMissing as exc:
            raise _unavailable() from exc


def wipe(db, row):
    """Forget the tokens for good. The new version makes a refresh that is still running throw its result away."""
    db.execute(
        update(MindConnection)
        .where(MindConnection.id == row.id)
        .values(
            access_enc="", refresh_enc="", access_expires=0, lease_id="", lease_until=0, status="closed",
            version=MindConnection.version + 1, user_slot=None, account_slot=None, updated=now(),
        )
    )
    db.refresh(row)
    if not db.get(User, row.user_id):
        db.delete(row)
