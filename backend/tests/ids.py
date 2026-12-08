"""Members see each other under ids made for them alone. Tests that reach for a member in the database use these to
cross between the two."""

from sqlalchemy import select

from app.db import SessionLocal, User
from app.handles import resolve, seen_by


def uid(name):
    """The internal id of a seeded member."""
    with SessionLocal() as db:
        return db.scalar(select(User.id).where(User.email == name + "@demo.soulplex.local"))


def seen(viewer, target):
    """The id `viewer` sees for `target` (both internal ids)."""
    return seen_by(viewer, target)


def real(viewer, shown):
    """The internal id behind an id `viewer` was given."""
    return resolve(viewer, shown)
