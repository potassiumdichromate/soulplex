"""Operator pages need the two-step check. Tests about something else mark a signed-in operator's session as having
passed it; test_operator_mfa.py goes through the check for real."""

import time

from app import mfa
from app.db import SessionLocal
from app.security import digest


def prove(client):
    with SessionLocal() as db:
        mfa._set(db, "mfa_session:" + digest(client.cookies.get("soulplex_session")), str(time.time() + 3600))
        db.commit()
