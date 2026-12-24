"""Routes for Minds Connect: link, see and unlink a member's own Hello Minds account.

The browser never sees a token, the PKCE verifier or anything Hello Minds wrote. It is sent to Hello Minds, comes back to
the callback with a one-time code, and is sent on to the app with one word for how it went.
"""

import hmac
import json
import logging
import secrets
import time
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, ConfigDict
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import minds, minds_oauth
from .offloop import on_minds_loop
from .db import AuthSession, MindOAuthFlow, User, get_db
from .minds_connect import accept, begin_disconnect, latest, live, may_host
from .mind_sync import enqueue
from .security import ORIGINS, authenticate, digest, log, quota
from .studio import external_allowed, partner_minds_allowed

router = APIRouter(prefix="/api/minds/connect")
logger = logging.getLogger("soulplex.minds_connect")

FLOW_SECONDS = 600
HOME = {"web": "/", "phone": "/app/"}


class StartIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    return_to: Literal["web", "phone"] = "web"


def _site(request):
    """The address this page was opened on. The sign-in cookie belongs to one host, so the callback has to be there too."""
    sent = (request.headers.get("origin") or "").rstrip("/")
    return sent if sent in ORIGINS else ""


def _state(db, user):
    row = live(db, user.id)
    if row:
        return {"pending": "connecting", "active": "connected", "reconnect": "reconnect", "closing": "disconnecting"}[row.status], row
    return "none", latest(db, user.id)


@router.get("")
def status(request: Request, db: Session = Depends(get_db)):
    user, _session = authenticate(request, db)
    state, row = _state(db, user)
    consented = external_allowed(db, user)
    own = bool(row and user.mind_id and user.mind_id == row.mind_id)
    home = "member" if own else "soulplex" if user.mind_id or may_host(db, user.id) else "none"
    return {
        "available": minds_oauth.ready() and not user.synthetic,
        "state": state,
        # Where the twin's Mind lives: on their account, on Soulplex's, or nowhere until they choose.
        "home": home,
        "needs_permission": not consented,
        "can_connect": minds_oauth.ready() and not user.synthetic and consented and state in ("none", "reconnect"),
        "can_disconnect": state in ("connecting", "connected", "reconnect"),
        "can_host": minds.builder_enabled() and consented and state == "none" and home == "none",
        "mind_id": row.mind_id if row and state != "none" else "",
        "since": row.created if row and state != "none" else 0,
        # awaken_failed: no Mind could be made there. not_told: it could not be asked to forget. reconnect_needed.
        "problem": row.last_error if row else "",
        "partner_minds_allowed": partner_minds_allowed(db, user),
        "site": minds_oauth.origin(),
        "scopes": list(minds_oauth.SCOPES),
    }


@router.post("/start")
def start(body: StartIn, request: Request, db: Session = Depends(get_db)):
    user, session = authenticate(request, db, True)
    if not minds_oauth.ready() or user.synthetic:
        raise HTTPException(503, "Connecting Hello Minds is not available right now.")
    if not user.email_verified:
        raise HTTPException(403, "Verify your email before connecting Hello Minds.")
    if not external_allowed(db, user):
        raise HTTPException(409, "Allow Hello Minds first, then connect your account.")
    if _site(request) != minds_oauth.origin():
        raise HTTPException(409, f"Open Soulplex at {minds_oauth.origin()} to connect your account.")
    state = live(db, user.id)
    if state and state.status == "closing":
        raise HTTPException(409, "Your last connection is still being closed. Try again in a minute.")
    if state and state.status != "reconnect":
        raise HTTPException(409, "Your Hello Minds account is already connected.")
    quota(db, "minds-connect:" + user.id, 20)
    raw, verifier = secrets.token_urlsafe(32), minds_oauth.new_verifier()
    db.execute(delete(MindOAuthFlow).where(MindOAuthFlow.user_id == user.id))  # only the newest attempt can finish
    db.add(
        MindOAuthFlow(
            state=digest(raw),
            user_id=user.id,
            session=session.token,
            verifier_enc=minds_oauth.seal(verifier, f"flow:{digest(raw)}"),
            return_to=body.return_to,
            expires=time.time() + FLOW_SECONDS,
        )
    )
    log(db, user, "minds_connect_started")
    db.commit()
    # The browser library sends the state as a JSON string, so this does too.
    return {"url": minds_oauth.authorize_url(json.dumps(raw), verifier)}


def _back(return_to, result):
    response = RedirectResponse(f"{HOME[return_to]}?minds={result}", status_code=303)
    response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"  # this address holds the one-time code
    return response


def _plain_state(raw):
    try:
        value = json.loads(raw)
    except ValueError:
        return raw
    return value if isinstance(value, str) else ""


async def _give_back(tokens):
    try:
        await minds_oauth.revoke(tokens["refresh"])
    except minds.MindsError as exc:
        logger.warning("An unused Hello Minds sign-in could not be revoked (%s)", exc.code)


@router.get("/callback")
@on_minds_loop
async def callback(request: Request, db: Session = Depends(get_db)):
    query = request.query_params
    state, code = digest(_plain_state(query.get("state", "")[:500])), query.get("code", "")
    session = db.get(AuthSession, digest(request.cookies.get("soulplex_session", "")))
    flow = db.get(MindOAuthFlow, state)
    # Someone else's link, a signed-out tab or an old bookmark: the flow is left alone, because it is not theirs to end.
    if not flow or not session or session.expires < time.time() or not hmac.compare_digest(flow.session, session.token):
        return _back(flow.return_to if flow else "web", "expired")
    user_id, return_to, verifier_enc, live_until = flow.user_id, flow.return_to, flow.verifier_enc, flow.expires
    used = db.execute(delete(MindOAuthFlow).where(MindOAuthFlow.state == state)).rowcount
    db.commit()  # before the code is spent, so the same state can never start a second exchange
    if not used or live_until < time.time() or session.user_id != user_id:
        return _back(return_to, "expired")
    if query.get("error"):
        return _back(return_to, "denied" if query["error"] == "access_denied" else "failed")
    if not code or len(code) > 4000 or not minds_oauth.ready():
        return _back(return_to, "failed")
    try:
        tokens = await minds_oauth.exchange(code, minds_oauth.unseal(verifier_enc, f"flow:{state}"))
    except (minds.MindsError, minds_oauth.KeyMissing) as exc:
        logger.warning("A Hello Minds sign-in did not finish (%s)", getattr(exc, "code", "token_key"))
        return _back(return_to, "failed")
    if minds_oauth.missing_scopes(tokens):
        await _give_back(tokens)
        return _back(return_to, "scopes")
    result = _store(db, user_id, session.token, tokens)
    if result != "connecting":
        await _give_back(tokens)
    return _back(return_to, result)


def _store(db, user_id, session_token, tokens):
    db.rollback()
    db.expire_all()
    user = db.get(User, user_id)
    # They may have signed out, been suspended or taken permission back while they were at Hello Minds.
    if not user or user.disabled or not db.get(AuthSession, session_token) or not external_allowed(db, user):
        return "expired"
    try:
        row, reason = accept(db, user, tokens)
        if not row:
            db.rollback()
            return reason
        log(db, user, "minds_connected")
        db.commit()
    except IntegrityError:
        db.rollback()
        return "in_use"
    except Exception:
        db.rollback()
        logger.exception("A Hello Minds sign-in could not be saved")
        return "failed"
    return "connecting"


@router.post("/disconnect")
def disconnect(request: Request, db: Session = Depends(get_db)):
    user, _session = authenticate(request, db, True)
    row = live(db, user.id)
    if not row or row.status == "closing":
        return {"state": _state(db, user)[0]}
    begin_disconnect(db, user, row)
    db.execute(delete(MindOAuthFlow).where(MindOAuthFlow.user_id == user.id))
    log(db, user, "minds_disconnected")
    db.commit()
    return {"state": "disconnecting"}


@router.post("/host")
def host(request: Request, db: Session = Depends(get_db)):
    """After a disconnect: let Soulplex make a Mind for this member on its own account again."""
    user, _session = authenticate(request, db, True)
    if not minds.builder_enabled():
        raise HTTPException(503, "Hello Minds is not available right now.")
    if not external_allowed(db, user):
        raise HTTPException(409, "Allow Hello Minds first.")
    if live(db, user.id):
        raise HTTPException(409, "Disconnect your own Hello Minds account first.")
    quota(db, "minds-host:" + user.id, 10)
    row = latest(db, user.id)
    if row:
        row.hosted = True
    if not user.mind_id:
        enqueue(db, user.id, "awaken")
    log(db, user, "minds_hosted")
    db.commit()
    return {"home": "soulplex"}
