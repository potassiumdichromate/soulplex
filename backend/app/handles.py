"""Ids that one member sees for everyone else.

A member never sees another member's internal id. Each viewer gets a different, stable id for each person, so two
members can't compare ids to learn they met the same person, and an id copied from one account means nothing in
another. The server turns an id back into the person only for the viewer it was made for.

The ids are AES-SIV encryptions of the internal id, bound to the viewer: deterministic (the same person always has the
same id for the same viewer), authenticated (an altered or foreign id fails), and reversible without a lookup table.
The key is made once per database and kept in the settings table. A restored copy of the database keeps its ids.
"""

import base64, secrets, uuid

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESSIV
from sqlalchemy.exc import IntegrityError

SETTING = "member_id_key"
PREFIX = {"member": "m_", "fact": "f_"}
_cipher = {}


def load():
    """Read the key, making it on first start. Called at start-up, so requests never write it."""
    from .db import SessionLocal, Setting

    with SessionLocal() as db:
        row = db.get(Setting, SETTING)
        if not row:
            try:
                db.add(Setting(key=SETTING, value=base64.b64encode(secrets.token_bytes(64)).decode()))
                db.commit()
            except IntegrityError:
                db.rollback()  # another process made it first
            row = db.get(Setting, SETTING)
        key = base64.b64decode(row.value)
    _cipher.clear()
    _cipher["siv"] = AESSIV(key)
    return _cipher["siv"]


def _siv():
    return _cipher.get("siv") or load()


def _b64(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64(text):
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _pack(raw):
    """Internal ids are UUIDs, kept in 16 bytes so the ids stay short. Anything else is kept as text."""
    try:
        if str(uuid.UUID(raw)) == raw:
            return b"u" + uuid.UUID(raw).bytes
    except ValueError:
        pass
    return b"s" + raw.encode()


def _unpack(data):
    if data[:1] == b"u" and len(data) == 17:
        return str(uuid.UUID(bytes=data[1:]))
    if data[:1] == b"s":
        return data[1:].decode()
    raise ValueError("not an id")


def seen_by(viewer_id, target_id, kind="member"):
    """The id `viewer_id` sees for `target_id`. A member sees their own ids unchanged."""
    if not target_id or target_id == viewer_id:
        return target_id
    sealed = _siv().encrypt(_pack(target_id), [kind.encode(), (viewer_id or "").encode()])
    return PREFIX[kind] + _b64(sealed)


def resolve(viewer_id, shown, kind="member"):
    """The internal id behind an id this viewer was given, or None if it wasn't made for them."""
    prefix = PREFIX[kind]
    if not isinstance(shown, str) or not shown.startswith(prefix) or len(shown) > 200:
        return None
    try:
        return _unpack(_siv().decrypt(_unb64(shown[len(prefix):]), [kind.encode(), (viewer_id or "").encode()]))
    except (InvalidTag, ValueError, UnicodeDecodeError):
        return None
