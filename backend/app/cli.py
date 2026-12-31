"""Operator provisioning is deliberately unavailable through the public API."""

import argparse
import secrets
import time
from sqlalchemy import select
from .db import init_db, SessionLocal, User, Invite
from .security import ORIGIN, digest

p = argparse.ArgumentParser()
p.add_argument("command", choices=["init", "promote", "invite", "launch-check", "minds-check", "claims-check", "rehearse", "rehearse-score", "erase", "deletions-export", "deletions-apply", "deletions-clean"])
p.add_argument("file", nargs="?", help="deletions-apply: the list deletions-export wrote. rehearse-score: the folder with the readers' copies of lines.csv")
p.add_argument("--delete", action="store_true", help="deletions-clean: remove what was found, instead of only counting it")
p.add_argument("--email", help="launch-check: send yourself a test message. promote: the operator's account. erase: the member to delete for good. minds-check: also test this connected member's sign-in")
p.add_argument("--mind", help="minds-check: also send one message to this Mind and wait for its reply (uses Cognition)")
p.add_argument("--count", type=int, default=1)
p.add_argument("--days", type=int, default=14)
p.add_argument("--yes", action="store_true", help="erase: really delete")
p.add_argument("--links", action="store_true", help="print sign-up links instead of bare codes")
p.add_argument("--parallel", type=int, default=1, help="rehearse: dates at the same time, 1 to 4")
p.add_argument("--out", help="rehearse: a folder for the report, every line to review, and the raw dates")
p.add_argument("--messages", type=int, choices=[8, 12], default=8, help="rehearse: messages per date. Members' dates always have 8; 12 is for comparing")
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
    import os
    import sys

    missing = [name for name in ("ALERT_WEBHOOK_URL", "SAFETY_FIRST", "SAFETY_BACKUP") if not os.getenv(name, "").strip()]
    if missing and os.getenv("APP_ENV") == "production":
        print("Before you send these: nobody would hear a member's report. Not set: " + ", ".join(missing) + ". See docs/SAFETY_OPERATIONS.md.", file=sys.stderr)
    from . import legal

    if not legal.ready() and os.getenv("APP_ENV") == "production":
        print("Before you send these: the privacy notice and terms don't say who runs the site. Set SITE_OWNER and CONTACT_EMAIL.", file=sys.stderr)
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
elif args.command == "launch-check":
    from .launch_check import main

    raise SystemExit(main(args.email))
elif args.command == "minds-check":
    from .minds_check import main

    raise SystemExit(main(args.mind, args.email))
elif args.command == "claims-check":
    from .claims import main

    raise SystemExit(main())
elif args.command == "erase":
    # For a request by email, or someone who turns out to be under 18. The same deletion as the member's own button.
    from .erasure import erase

    with SessionLocal() as db:
        u = db.scalar(select(User).where(User.email == (args.email or "").strip().lower()))
        if not u:
            raise SystemExit("No member with that email.")
        if u.role == "admin":
            raise SystemExit("That is an operator's account.")
        if not args.yes:
            raise SystemExit("This deletes the account, its answers, dates and messages for good. Run it again with --yes.")
        erase(db, u)
        db.commit()
        print("Erased. Reports about them stay on record. Run deletions-export after this if you keep backups.")
elif args.command == "rehearse-score":
    from .rehearse import score

    if not args.file:
        raise SystemExit("Name the folder with the filled-in copies of lines.csv.")
    raise SystemExit(score(args.file))
elif args.command == "rehearse":
    from .rehearse import main

    raise SystemExit(main(args.count, args.parallel, args.out, args.price_in, args.price_out, args.messages))
else:
    print("Schema initialized.")
