"""Read what a list needs in a few queries instead of a few for every person on it.

Discover and the date lists check consent, blocks and shared facts for each person. Each check stays exactly where it
was. This only lets it find the rows already read, for the rest of one read-only request. Anyone who wasn't read ahead
is looked up as before. A request that writes must call forget() first: a decision there must see the database as it is
now."""

from sqlalchemy import or_, select

from .db import Block, ConsentRecord, Memory, Participation, User

KEY = "read_ahead"


def people(db, viewer, ids):
    """Read the viewer's and these people's rows for this session."""
    ids = {*ids, viewer.id}
    ahead = {
        "users": db.scalars(select(User).where(User.id.in_(ids))).all(),  # held here, so db.get finds them
        "consents": {i: [] for i in ids},
        "memories": {i: [] for i in ids},
        "viewer": viewer.id,
        "blocks": set(),
        "parts": {},
    }
    for row in db.scalars(select(ConsentRecord).where(ConsentRecord.user_id.in_(ids))):
        ahead["consents"][row.user_id].append(row)
    for row in db.scalars(
        select(Memory).where(Memory.user_id.in_(ids), Memory.status == "approved").order_by(Memory.updated.desc(), Memory.id)
    ):
        ahead["memories"][row.user_id].append(row)
    for row in db.scalars(select(Block).where(or_(Block.owner == viewer.id, Block.target == viewer.id))):
        ahead["blocks"].add(row.target if row.owner == viewer.id else row.owner)
    db.info[KEY] = ahead


def forget(db):
    """Look at the database again from here on. For a request that chose from these rows and now has to act."""
    db.info.pop(KEY, None)
    db.expire_all()


def scenes(db, viewer, rows):
    """The same for a list of dates, with each date's two participations."""
    rows = list(rows)
    people(db, viewer, {i for s in rows for i in (s.a, s.b)})
    parts = db.info[KEY]["parts"] = {s.id: [] for s in rows}
    for row in db.scalars(select(Participation).where(Participation.scene_id.in_(parts))):
        parts[row.scene_id].append(row)
    return [s for s in rows if len(parts[s.id]) == 2]  # fewer: an account was deleted while this was reading


def found(db, kind, key):
    """The rows read ahead for this person or date, or None when they weren't."""
    return db.info.get(KEY, {}).get(kind, {}).get(key)


def is_blocked(db, a, b):
    """True or False when one of the two is the viewer, whose blocks were read. None: ask the database."""
    ahead = db.info.get(KEY)
    if not ahead or ahead["viewer"] not in (a, b):
        return None
    return (b if a == ahead["viewer"] else a) in ahead["blocks"]
