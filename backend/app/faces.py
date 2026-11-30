"""Agent faces.

A face is either an illustrated avatar (a small JSON spec the client renders)
or a photo. A photo carries two images, both made in the owner's browser:

* ``photo``: the styled photo the owner chose
* ``public``: what others see while ``reveal == "mutual"``, a soft-focus version

The server decides per viewer which image to send, so an unrevealed photo
never leaves the server for someone who is not a mutual match.
"""

import base64
import binascii
import hashlib
import re

OPTIONS = {
    "skin": 6,
    "hair": 9,
    "hairColor": 7,
    "eyes": 3,
    "brows": 3,
    "mouth": 3,
    "facial": 3,
    "accessory": 5,
    "outfit": 6,
    "look": 16,  # 0 auto, 1-15 the cast's 3D outfit styles
}
DATA_URL = re.compile(r"^data:image/(jpeg|png|webp);base64,[A-Za-z0-9+/=]+$")
MAX_IMAGE = 120_000  # characters of base64, roughly 90 KB


def clean_spec(spec):
    if not isinstance(spec, dict):
        raise ValueError("Invalid face.")
    out = {}
    for k, n in OPTIONS.items():
        v = spec.get(k, 0)
        if not isinstance(v, int) or isinstance(v, bool) or not 0 <= v < n:
            raise ValueError(f"Invalid face option: {k}.")
        out[k] = v
    return out


def clean_image(value):
    match = DATA_URL.fullmatch(value) if isinstance(value, str) and len(value) <= MAX_IMAGE else None
    try:
        raw = base64.b64decode(value.split(",", 1)[1], validate=True) if match else b""
    except (binascii.Error, ValueError):
        raw = b""
    # The label is the sender's word. The first bytes say what it is.
    real = (
        raw.startswith(b"\xff\xd8\xff") if match and match[1] == "jpeg"
        else raw.startswith(b"\x89PNG\r\n\x1a\n") if match and match[1] == "png"
        else raw[:4] == b"RIFF" and raw[8:12] == b"WEBP"
    )
    if not real:
        raise ValueError("Upload a JPEG, PNG or WebP image under 90 KB after cropping.")
    return value


def spec_for(gender: str, seed: str) -> dict:
    """Illustrated face that matches the gender the person chose.

    Indexes follow the client renderer: hair 1/2/6/8 and eyes 1 read as a woman,
    so a man never gets long hair, a bun, a hijab, lashes, a bindi, earrings or a flower.
    """
    n = int(hashlib.sha256(seed.encode()).hexdigest(), 16)

    def one(pool, shift):
        return pool[(n >> shift) % len(pool)]

    g = (gender or "").lower()
    if g in ("man", "men"):
        hair, eyes, facial, accessory = one([0, 4, 5, 7], 0), one([0, 2], 4), one([0, 1, 1, 2], 8), one([0, 0, 1], 12)
    elif g in ("woman", "women"):
        hair, eyes, facial, accessory = one([1, 2, 3, 6], 0), one([0, 1, 2], 4), 0, one([0, 1, 2, 3, 4], 12)
    else:
        hair, eyes, facial, accessory = one([0, 3, 4, 5], 0), one([0, 2], 4), 0, one([0, 0, 1], 12)
    return {
        "skin": (n >> 1) % 6,
        "hair": hair,
        "hairColor": (n >> 3) % 2,  # black or brown
        "eyes": eyes,
        "brows": (n >> 5) % 3,
        "mouth": (n >> 7) % 3,
        "facial": facial,
        "accessory": accessory,
        "outfit": (n >> 9) % 6,
    }


def apply_auto_face(user) -> bool:
    """Give an account a gender-matched illustration until they choose their own."""
    face = user.face or {}
    if face.get("kind") == "photo":
        return False
    if face.get("kind") == "illustrated" and not face.get("auto"):
        return False
    spec = spec_for(user.gender, user.id)
    if face.get("auto") and face.get("spec") == spec:
        return False
    user.face = {"kind": "illustrated", "auto": True, "spec": spec}
    return True


def view(face, *, owner=False, revealed=False):
    """What a given viewer may see of someone's face."""
    face = face or {}
    if face.get("kind") == "photo":
        if owner:
            return dict(face)
        open_ = face.get("reveal") == "everyone" or revealed
        return {
            "kind": "photo",
            "image": face["photo"] if open_ else face["public"],
            "locked": not open_,
        }
    if face.get("kind") == "illustrated":
        out = {"kind": "illustrated", "spec": face.get("spec", {})}
        if owner and face.get("auto"):
            out["auto"] = True  # the owner's checklist shows the placeholder isn't a chosen face yet
        return out
    if face.get("kind") == "cast":  # fictional members drawn as the Soulplex cast
        return {"kind": "cast", "id": face.get("id", "")}
    return {}
