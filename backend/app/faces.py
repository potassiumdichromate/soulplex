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


class BadImage(ValueError):
    pass


# JPEG markers kept: the frame and tables, JFIF (APP0), the colour profile (APP2) and Adobe's colour marker (APP14).
# Everything else before the image data goes: Exif and XMP (APP1, where cameras put GPS, time and serial numbers),
# IPTC (APP13), maker notes and comments.
_JPEG_DROP = {0xE1, 0xE3, 0xE4, 0xE5, 0xE6, 0xE7, 0xE8, 0xE9, 0xEA, 0xEB, 0xEC, 0xED, 0xEF, 0xFE}
# PNG chunks kept: what it takes to draw the picture. Text, Exif and time chunks go.
_PNG_KEEP = {b"IHDR", b"PLTE", b"IDAT", b"IEND", b"tRNS", b"gAMA", b"cHRM", b"sRGB", b"iCCP", b"sBIT", b"bKGD", b"pHYs"}


def _jpeg(raw):
    out, i = bytearray(raw[:2]), 2
    while True:
        if i + 4 > len(raw) or raw[i] != 0xFF:
            raise BadImage
        marker = raw[i + 1]
        if marker == 0xFF:  # fill byte
            i += 1
            continue
        if marker == 0xD9:  # end, with no image data
            raise BadImage
        size = int.from_bytes(raw[i + 2:i + 4], "big")
        if size < 2 or i + 2 + size > len(raw):
            raise BadImage
        if marker == 0xDA:  # start of scan: the image itself, kept as it is
            return bytes(out + raw[i:])
        if marker not in _JPEG_DROP:
            out += raw[i:i + 2 + size]
        i += 2 + size


def _png(raw):
    out, i = bytearray(raw[:8]), 8
    while i + 12 <= len(raw):
        size = int.from_bytes(raw[i:i + 4], "big")
        kind = raw[i + 4:i + 8]
        end = i + 12 + size
        if end > len(raw):
            raise BadImage
        if kind in _PNG_KEEP:
            out += raw[i:end]
        i = end
        if kind == b"IEND":
            return bytes(out)
    raise BadImage


def _webp(raw):
    if int.from_bytes(raw[4:8], "little") + 8 > len(raw):
        raise BadImage
    chunks, i = [], 12
    while i + 8 <= len(raw):
        kind, size = raw[i:i + 4], int.from_bytes(raw[i + 4:i + 8], "little")
        end = i + 8 + size + (size & 1)
        if i + 8 + size > len(raw):
            raise BadImage
        if kind not in (b"EXIF", b"XMP "):
            body = bytearray(raw[i + 8:i + 8 + size])
            if kind == b"VP8X" and body:
                body[0] &= ~0x0C & 0xFF  # no Exif or XMP any more
            chunks.append(kind + size.to_bytes(4, "little") + bytes(body) + (b"\0" if size & 1 else b""))
        i = end
    if not chunks:
        raise BadImage
    body = b"WEBP" + b"".join(chunks)
    return b"RIFF" + len(body).to_bytes(4, "little") + body


def clean_image(value):
    """A photo as it may be kept and shown: a real JPEG, PNG or WebP, with everything but the picture removed
    (camera, place, time and any text a file can carry)."""
    match = DATA_URL.fullmatch(value) if isinstance(value, str) and len(value) <= MAX_IMAGE else None
    try:
        raw = base64.b64decode(value.split(",", 1)[1], validate=True) if match else b""
    except (binascii.Error, ValueError):
        raw = b""
    # The label is the sender's word. The first bytes say what it is.
    kind = match[1] if match else ""
    try:
        if kind == "jpeg" and raw.startswith(b"\xff\xd8\xff"):
            clean = _jpeg(raw)
        elif kind == "png" and raw.startswith(b"\x89PNG\r\n\x1a\n"):
            clean = _png(raw)
        elif kind == "webp" and raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
            clean = _webp(raw)
        else:
            raise BadImage
    except BadImage:
        raise ValueError("Upload a JPEG, PNG or WebP image under 90 KB after cropping.") from None
    return f"data:image/{kind};base64," + base64.b64encode(clean).decode()


def spec_for(gender: str, seed: str) -> dict:
    """Illustrated face that matches the gender the person chose.

    Indexes follow the client renderer: hair 1/2/6/8 and eyes 1 read as a woman,
    so a man never gets long hair, a bun, a hijab, lashes, a bindi, earrings or a flower.
    A turban (hair 7), a hijab (hair 8) and a bindi (accessory 2) say something about a person's faith or family.
    Everyone can choose them, but none is ever picked for anyone.
    """
    n = int(hashlib.sha256(seed.encode()).hexdigest(), 16)

    def one(pool, shift):
        return pool[(n >> shift) % len(pool)]

    g = (gender or "").lower()
    if g in ("man", "men"):
        hair, eyes, facial, accessory = one([0, 4, 5], 0), one([0, 2], 4), one([0, 1, 1, 2], 8), one([0, 0, 1], 12)
    elif g in ("woman", "women"):
        hair, eyes, facial, accessory = one([1, 2, 3, 6], 0), one([0, 1, 2], 4), 0, one([0, 1, 3, 4], 12)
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
    if face.get("kind") in ("photo", "cast"):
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
