"""Optional emails that bring a member back: their twin returned, an invitation, a shared profile, a chat, a message.

Off until the member turns them on. They never say who, what was said, or anything about dating in the subject line,
because other people see inboxes. Each is sent at most once a day per date, and never more than six a day in all.
"""

import logging
import secrets

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

from .auth_flow import _deliver, mail_ready
from .db import Setting, User, get_db
from .security import ORIGIN, PRODUCTION, quota

DAILY = 6
KINDS = {
    "back": ("Your twin is back", "Your twin has a conversation to show you."),
    "invited": ("You have an invitation", "Someone's twin would like to meet yours. You can say yes or no."),
    "revealed": ("Something new on Soulplex", "You both chose to share. There's a profile waiting for you."),
    "chat": ("Something new on Soulplex", "You both chose to talk. Your private chat is open."),
    "message": ("You have a new message", "Someone wrote to you in your private chat."),
}


def wanted(user):
    return bool(user and not user.disabled and user.email_verified and (user.studio or {}).get("email_updates"))


def prepare(db, user_id, kind, sid):
    """The email to send, or None. Counts it, so call this before the commit and deliver after."""
    user = db.get(User, user_id)
    if not wanted(user) or getattr(user, "synthetic", False) or not mail_ready():
        return None
    try:
        quota(db, f"mail:{kind}:{sid}:{user.id}", 1)
        quota(db, "mail:" + user.id, DAILY)
    except HTTPException:
        return None
    if PRODUCTION and not ORIGIN.startswith("https://"):
        logging.warning("Update emails are off: set APP_ORIGIN on this service, or their links would go nowhere.")
        return None
    subject, line = KINDS[kind]
    stop = unsubscribe_link(db, user)
    return user.email, subject, (
        f"{line}\n\n{ORIGIN}/#/dates/{sid}\n\nYou asked for these emails. Turn them off here, no sign-in needed:\n{stop}"
    ), {"List-Unsubscribe": f"<{stop}>", "List-Unsubscribe-Post": "List-Unsubscribe=One-Click"}


KEY = "mail_off:"


def unsubscribe_link(db, user):
    """A private link that can do one thing: stop this member's update emails. It survives until they are erased."""
    row = db.get(Setting, KEY + user.id)
    if not row:
        row = Setting(key=KEY + user.id, value=secrets.token_urlsafe(24))
        db.add(row)
        db.flush()
    return f"{ORIGIN}/api/emails/off?m={user.id}&k={row.value}"


def _owner(db, member, key):
    row = db.get(Setting, KEY + member[:80])
    if row and secrets.compare_digest(row.value.encode(), key.encode()):
        return db.get(User, member)


PAGE = """<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex"><title>Soulplex emails</title>
<body style="font:17px/1.5 system-ui,sans-serif;max-width:420px;margin:15vh auto;padding:0 20px;color:#351943">{}</body></html>"""
router = APIRouter(include_in_schema=False)


@router.get("/api/emails/off", response_class=HTMLResponse)
def ask(m: str = "", k: str = "", db: Session = Depends(get_db)):
    """Mail scanners open links, so opening it changes nothing. The button does."""
    if not _owner(db, m, k):
        return HTMLResponse(PAGE.format("<h1>This link doesn't work</h1><p>Turn emails off in Settings instead.</p>"), 404)
    return PAGE.format(
        "<h1>Stop update emails?</h1><p>You'll still get account emails, such as password resets.</p>"
        '<form method="post"><button style="font:inherit;padding:12px 22px;border:0;border-radius:24px;background:#62327e;color:#fff">'
        "Stop the emails</button></form>"
    )


@router.post("/api/emails/off", response_class=HTMLResponse)
def stop(m: str = "", k: str = "", db: Session = Depends(get_db)):
    user = _owner(db, m, k)
    if not user:
        return HTMLResponse(PAGE.format("<h1>This link doesn't work</h1><p>Turn emails off in Settings instead.</p>"), 404)
    user.studio = {**(user.studio or {}), "email_updates": False}
    db.commit()
    return PAGE.format("<h1>Done</h1><p>No more update emails. You can turn them on again in Settings.</p>")


def deliver(mail):
    if not mail:
        return
    try:
        _deliver(*mail)
    except HTTPException:
        logging.warning("An update email could not be delivered.")
