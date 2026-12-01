"""Operator provisioning is deliberately unavailable through the public API."""

import argparse
import secrets
import time
from sqlalchemy import select
from .db import init_db, SessionLocal, User, Invite
from .security import digest

p = argparse.ArgumentParser()
p.add_argument("command", choices=["init", "promote", "invite", "minds-check"])
p.add_argument("--email", help="promote: the operator's account. minds-check: also test this connected member's sign-in")
p.add_argument("--mind", help="minds-check: also send one message to this Mind and wait for its reply (uses Cognition)")
p.add_argument("--count", type=int, default=1)
p.add_argument("--days", type=int, default=14)
args = p.parse_args()
init_db()
if args.command == "promote":
    with SessionLocal() as db:
        u = db.scalar(select(User).where(User.email == args.email))
        if not u:
            raise SystemExit("Register the operator account first.")
        if not u.email_verified:
            raise SystemExit("Verify the operator email before promotion.")
        u.role = "admin"
        db.commit()
        print("Operator role granted.")
elif args.command == "invite":
    if not 1 <= args.count <= 50 or not 1 <= args.days <= 90:
        raise SystemExit("Use 1-50 invitations and a 1-90 day expiry.")
    with SessionLocal() as db:
        for _ in range(args.count):
            raw = secrets.token_urlsafe(24)
            db.add(Invite(token=digest(raw), expires=time.time() + args.days * 86400))
            print(raw)
        db.commit()
elif args.command == "minds-check":
    from .minds_check import main

    raise SystemExit(main(args.mind, args.email))
else:
    print("Schema initialized.")
