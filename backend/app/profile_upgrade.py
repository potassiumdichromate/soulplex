"""One-time privacy upgrade for About facts from pre-1.1.1 databases.

Old auto-generated rows looked identical to a deliberately shared fact. Pause those
ambiguous grants before accepting traffic. Never promote or delete a member's text.
"""

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from .db import Memory, Setting, User, now
from .mind_sync import enqueue

MARKER = "about_private_defaults_111"


def protect_legacy_facts(db):
    insert = pg_insert if db.get_bind().dialect.name == "postgresql" else sqlite_insert
    claimed = db.execute(
        insert(Setting)
        .values(key=MARKER, value="done")
        .on_conflict_do_nothing(index_elements=["key"])
    )
    if not claimed.rowcount:
        return 0
    affected = set()
    for row in db.scalars(
        select(Memory)
        .where(
            Memory.source_id.like("about:%"),
            Memory.status == "approved",
            Memory.visibility == "shareable",
            Memory.version == 1,
        )
        .with_for_update()
    ):
        row.visibility = "private"
        row.version += 1
        row.updated = now()
        affected.add(row.user_id)
    for key in sorted(affected):
        user = db.get(User, key)
        if user:
            user.memory_version += 1
            if user.mind_id:
                enqueue(db, key, "sync_persona")
    return len(affected)
