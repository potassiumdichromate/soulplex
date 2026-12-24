"""Single-use account tokens and SMTP delivery. Never log or persist raw tokens."""

import logging
import os
import secrets
import smtplib
import ssl
import time
from email.message import EmailMessage
from email.utils import formatdate, make_msgid, parseaddr
from urllib.parse import quote

from fastapi import HTTPException
from sqlalchemy import delete, select, update

from .db import AuthToken, Invite, User
from .security import ORIGIN, PRODUCTION, digest

log = logging.getLogger("soulplex.mail")


def mail_ready():
    return all(os.getenv(key) for key in ("SMTP_HOST", "SMTP_FROM")) and (
        not os.getenv("SMTP_USERNAME") or bool(os.getenv("SMTP_PASSWORD"))
    )


def issue_token(db, user, purpose):
    db.execute(
        delete(AuthToken).where(
            AuthToken.user_id == user.id, AuthToken.purpose == purpose
        )
    )
    raw = secrets.token_urlsafe(32)
    db.add(
        AuthToken(
            token=digest(raw),
            user_id=user.id,
            purpose=purpose,
            expires=time.time() + (86400 if purpose == "verify" else 1200),
        )
    )
    return raw


INVITE_REFUSED = "This invite code isn't valid. It may have been used or expired. Ask the Soulplex team for a new one."


def invite_only():
    """Sign-up needs an unused code. On in production unless INVITE_ONLY=0; off locally unless INVITE_ONLY=1."""
    return os.getenv("INVITE_ONLY", "1" if PRODUCTION else "0").strip().lower() not in ("0", "false", "off", "no")


def _open_invite(raw):
    return (Invite.token == digest(raw), Invite.used_by.is_(None), Invite.expires >= time.time())


def check_invite(db, raw):
    """Refuse a missing, used or expired code before any slow work. This doesn't use the code up."""
    if not raw:
        if invite_only():
            raise HTTPException(403, "Soulplex is invite-only for now. Enter the invite code you were given.")
        return
    if not db.scalar(select(Invite.token).where(*_open_invite(raw))):
        raise HTTPException(403, INVITE_REFUSED)


def redeem_invite(db, raw, user):
    """Use the code up in the same transaction as the new account. The conditional update lets only one sign-up win."""
    if raw and not db.execute(update(Invite).where(*_open_invite(raw)).values(used_by=user.id)).rowcount:
        raise HTTPException(403, INVITE_REFUSED)


def consume_token(db, raw, purpose):
    if not raw or len(raw) > 200:
        raise HTTPException(400, "Link is invalid or expired.")
    hashed = digest(raw)
    item = db.get(AuthToken, hashed)
    if not item or item.purpose != purpose or item.expires < time.time():
        raise HTTPException(400, "Link is invalid or expired.")
    # A conditional delete makes simultaneous submissions single-use.
    deleted = db.execute(
        delete(AuthToken).where(
            AuthToken.token == hashed,
            AuthToken.purpose == purpose,
            AuthToken.expires >= time.time(),
        )
    )
    if not deleted.rowcount:
        raise HTTPException(400, "Link is invalid or expired.")
    user = db.get(User, item.user_id)
    if not user or user.disabled:
        raise HTTPException(400, "Link is invalid or expired.")
    return user


def send_auth_email(address, raw, purpose):
    if not mail_ready():
        raise HTTPException(503, "Email delivery is unavailable. Try again later.")
    if purpose == "verify":
        subject, instruction, fragment = (
            "Verify your Soulplex email",
            "Verify your email",
            "verify",
        )
    else:
        subject, instruction, fragment = (
            "Reset your Soulplex password",
            "Reset your password",
            "reset",
        )
    link = f"{ORIGIN}/#{fragment}={quote(raw)}"
    _deliver(
        address,
        subject,
        f"{instruction}: {link}\n\nThis link expires soon. If you did not request it, you can ignore this email.",
    )


def send_approval_email(address):
    """The app tells members "We'll let you know" while they wait for approval. This is that message."""
    if not mail_ready():
        raise HTTPException(503, "Email delivery is unavailable. Try again later.")
    _deliver(
        address,
        "You're approved for the Soulplex pilot",
        f"The Soulplex team approved your account. Sign in to see what's left before your twin can date: {ORIGIN}/\n\n"
        "You're receiving this because you signed up for the Soulplex pilot.",
    )


def _deliver(address, subject, text, headers=None):
    message = EmailMessage()
    message["From"] = os.environ["SMTP_FROM"]
    message["To"] = address
    message["Subject"] = subject
    message["Date"] = formatdate()
    message["Message-ID"] = make_msgid(domain=parseaddr(os.environ["SMTP_FROM"])[1].partition("@")[2] or None)
    for name, value in (headers or {}).items():
        message[name] = value
    message.set_content(text)
    try:
        port = int(os.getenv("SMTP_PORT", "587"))
        context = ssl.create_default_context()
        # 465 speaks TLS from the first byte; 587 (and 25) start plain and upgrade with STARTTLS.
        if port == 465:
            smtp = smtplib.SMTP_SSL(os.environ["SMTP_HOST"], port, timeout=15, context=context)
        else:
            smtp = smtplib.SMTP(os.environ["SMTP_HOST"], port, timeout=15)
        with smtp:
            if port != 465:
                smtp.starttls(context=context)
            if os.getenv("SMTP_USERNAME"):
                smtp.login(os.environ["SMTP_USERNAME"], os.environ["SMTP_PASSWORD"])
            smtp.send_message(message)
    except (OSError, smtplib.SMTPException, KeyError, ValueError) as exc:
        # The reason only, never the message or credentials.
        log.warning(
            "SMTP delivery failed (%s)", type(exc).__name__,
        )
        raise HTTPException(
            503, "Email delivery is unavailable. Try again later."
        ) from exc
