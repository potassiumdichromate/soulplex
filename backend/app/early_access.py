"""Ask for an invitation. The pilot is invite-only, so a visitor without a code leaves an email address and nothing else.

An operator sends the invitation from the Operator page. The address is dropped when its owner joins, when an operator
removes it, or after KEEP_DAYS.
"""

import re
import secrets
import time

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .auth_flow import _deliver, mail_ready
from .db import InviteRequest, Invite, User, get_db
from .security import ORIGIN, digest, quota

KEEP_DAYS = 180
INVITE_DAYS = 14
router = APIRouter()


class Ask(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(max_length=254)
    adult: bool = False


@router.post("/api/early-access")
def ask(body: Ask, request: Request, db: Session = Depends(get_db)):
    import hashlib

    from .security import client_ip

    email = body.email.strip().lower()
    if not re.fullmatch(r"[^\s@<>\"']+@[^\s@<>\"']+\.[^\s@<>\"']+", email):
        raise HTTPException(422, "Enter a valid email.")
    if not body.adult:
        raise HTTPException(422, "Soulplex is for adults of 18 and over.")
    quota(db, "early:" + hashlib.sha256(client_ip(request).encode()).hexdigest(), 10, "That's enough requests from here for today.")
    quota(db, "early-all", 2000, "The list is full for today. Please try again tomorrow.")
    db.commit()
    # The same answer whether they are new, already on the list or already a member: it must not tell who uses Soulplex.
    member = db.scalar(select(User.id).where(func.lower(User.email) == email))
    if not member and not db.scalar(select(InviteRequest.id).where(InviteRequest.email == email)):
        db.add(InviteRequest(email=email))
        try:
            db.commit()
        except IntegrityError:  # asked twice at the same moment
            db.rollback()
    return {"ok": True}


def waiting(db, limit=200):
    """For the Operator page. Addresses are masked, like everywhere else on it."""
    from .main import email_hint

    rows = db.scalars(select(InviteRequest).order_by(InviteRequest.invited > 0, InviteRequest.created).limit(limit)).all()
    return {
        "waiting": db.scalar(select(func.count()).select_from(InviteRequest).where(InviteRequest.invited == 0)) or 0,
        "people": [{"id": r.id, "email_hint": email_hint(r.email), "created": r.created, "invited": r.invited} for r in rows],
    }


def _asked(db, rid):
    row = db.get(InviteRequest, rid)
    if not row:
        raise HTTPException(404, "That request isn't there any more.")
    return row


@router.post("/api/admin/early-access/{rid}/invite")
def invite(rid: str, request: Request, db: Session = Depends(get_db)):
    from .main import admin, log

    operator = admin(request, db, True)
    row = _asked(db, rid)
    if not mail_ready():
        raise HTTPException(503, "Email isn't set up, so an invitation can't be sent.")
    if row.invited and time.time() - row.invited < 3600:
        raise HTTPException(409, "They were invited less than an hour ago.")
    raw = secrets.token_urlsafe(24)
    db.add(Invite(token=digest(raw), expires=time.time() + INVITE_DAYS * 86400))
    before, row.invited, email = row.invited, time.time(), row.email
    log(db, operator, "early_access_invited", rid)
    db.commit()  # the code works before the email can arrive, and no connection is held while it is sent
    try:
        _deliver(email, "Your Soulplex invitation", (
            f"You asked to join Soulplex. Here is your invitation:\n\n{ORIGIN}/#invite={raw}\n\n"
            f"It works once, for {INVITE_DAYS} days. If you didn't ask for this, ignore it and nothing happens."))
    except HTTPException:
        row = db.get(InviteRequest, rid)
        if row:
            row.invited = before
        db.execute(delete(Invite).where(Invite.token == digest(raw)))
        db.commit()
        raise
    return {"ok": True}


@router.delete("/api/admin/early-access/{rid}")
def remove(rid: str, request: Request, db: Session = Depends(get_db)):
    from .main import admin

    admin(request, db, True)
    db.delete(_asked(db, rid))
    db.commit()
    return {"ok": True}


def forget(db, email):
    """They joined, or left. Either way the list no longer needs them."""
    db.execute(delete(InviteRequest).where(InviteRequest.email == (email or "").strip().lower()))


def prune(db):
    db.execute(delete(InviteRequest).where(InviteRequest.created < time.time() - KEEP_DAYS * 86400))
