"""Operator provisioning is deliberately unavailable through the public API."""

import argparse
import secrets
import time
from sqlalchemy import select
from .db import init_db, SessionLocal, User, Invite
from .security import ORIGIN, digest

p = argparse.ArgumentParser()
p.add_argument("command", choices=["init", "promote", "invite", "minds-check", "claims-check", "rehearse", "deletions-export", "deletions-apply", "deletions-clean"])
p.add_argument("file", nargs="?", help="deletions-apply: the list deletions-export wrote")
p.add_argument("--delete", action="store_true", help="deletions-clean: remove what was found, instead of only counting it")
p.add_argument("--email", help="promote: the operator's account. minds-check: also test this connected member's sign-in")
p.add_argument("--mind", help="minds-check: also send one message to this Mind and wait for its reply (uses Cognition)")
p.add_argument("--count", type=int, default=1)
p.add_argument("--days", type=int, default=14)
p.add_argument("--links", action="store_true", help="print sign-up links instead of bare codes")
p.add_argument("--parallel", type=int, default=1, help="rehearse: dates at the same time, 1 to 4")
p.add_argument("--out", help="rehearse: a folder for the report, every line to review, and the raw dates")
p.add_argument("--price-in", type=float, default=0, help="rehearse: your provider's price in USD per million input tokens")
p.add_argument("--price-out", type=float, default=0, help="rehearse: the same for output tokens")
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
            print(f"{ORIGIN}/#invite={raw}" if args.links else raw)
        db.commit()
elif args.command == "deletions-export":
    # Accounts deleted recently, as fingerprints only. Run on the live database before restoring a backup.
    from .erasure import export_lines

    with SessionLocal() as db:
        print("\n".join(export_lines(db)))
elif args.command == "deletions-apply":
    # On the restored database: delete again every account the list names.
    from .erasure import apply_lines

    if not args.file:
        raise SystemExit("Give the file deletions-export wrote.")
    with open(args.file, encoding="utf-8") as f:
        lines = f.read().splitlines()
    with SessionLocal() as db:
        found = apply_lines(db, lines)
        db.commit()
    print(f"Deleted again: {found} account(s) from a list of {len([x for x in lines if x.strip()])}.")
elif args.command == "deletions-clean":
    # What past deletions left behind. Counts only, unless --delete is given.
    from .erasure import clean

    with SessionLocal() as db:
        try:
            found = clean(db, remove=args.delete)
        except ValueError as exc:
            raise SystemExit(str(exc))
        if args.delete:
            db.commit()
    for what, n in found.items():
        print(f"{n:>7}  {what}")
    if not found:
        print("Nothing is left of deleted accounts.")
    elif args.delete:
        print("Cleaned up. This can't be undone, except from a backup.")
    else:
        print("Nothing was changed. Take a backup, then run this again with --delete to clean these up.")
elif args.command == "minds-check":
    from .minds_check import main

    raise SystemExit(main(args.mind, args.email))
elif args.command == "claims-check":
    from .claims import main

    raise SystemExit(main())
elif args.command == "rehearse":
    from .rehearse import main

    raise SystemExit(main(args.count, args.parallel, args.out, args.price_in, args.price_out))
else:
    print("Schema initialized.")
