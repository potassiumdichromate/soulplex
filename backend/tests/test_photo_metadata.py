"""A photo keeps only its picture. Camera, place, time and any text a file can carry are removed on the server,
whatever the browser did first."""

import base64
import zlib

import pytest

from app.faces import clean_image

SECRET = b"GPS 51.5007N 0.1246W serial 1234567 Maya's phone"


def url(kind, raw):
    return f"data:image/{kind};base64," + base64.b64encode(raw).decode()


def raw_of(value):
    return base64.b64decode(value.split(",", 1)[1])


def segment(marker, body):
    return bytes([0xFF, marker]) + (len(body) + 2).to_bytes(2, "big") + body


def jpeg():
    return (
        b"\xff\xd8"
        + segment(0xE0, b"JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00")
        + segment(0xE1, b"Exif\x00\x00" + SECRET)
        + segment(0xE1, b"http://ns.adobe.com/xap/1.0/\x00<x:xmpmeta>" + SECRET + b"</x:xmpmeta>")
        + segment(0xED, b"Photoshop 3.0\x00" + SECRET)
        + segment(0xFE, SECRET)
        + segment(0xDB, b"\x00" + bytes(range(64)))
        + segment(0xC0, b"\x08\x00\x01\x00\x01\x01\x01\x11\x00")
        + segment(0xDA, b"\x01\x01\x00\x00\x3f\x00")
        + b"\x12\x34\x56\x78"
        + b"\xff\xd9"
    )


def chunk(kind, body):
    return len(body).to_bytes(4, "big") + kind + body + zlib.crc32(kind + body).to_bytes(4, "big")


def png():
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", (1).to_bytes(4, "big") * 2 + b"\x08\x02\x00\x00\x00")
        + chunk(b"tEXt", b"Comment\x00" + SECRET)
        + chunk(b"eXIf", SECRET)
        + chunk(b"tIME", b"\x07\xea\x0c\x08\x0c\x00\x00")
        + chunk(b"IDAT", zlib.compress(b"\x00\xff\x00\x00"))
        + chunk(b"iTXt", b"XML:com.adobe.xmp\x00\x00\x00\x00\x00" + SECRET)
        + chunk(b"IEND", b"")
    )


def riff(kind, body):
    return kind + len(body).to_bytes(4, "little") + body + (b"\0" if len(body) & 1 else b"")


def webp():
    body = (
        b"WEBP"
        + riff(b"VP8X", bytes([0x0C, 0, 0, 0]) + (0).to_bytes(3, "little") * 2)
        + riff(b"VP8 ", b"\x9d\x01\x2a" + b"\x00" * 7)
        + riff(b"EXIF", SECRET)
        + riff(b"XMP ", b"<x:xmpmeta>" + SECRET + b"</x:xmpmeta>")
    )
    return b"RIFF" + len(body).to_bytes(4, "little") + body


@pytest.mark.parametrize("kind,make", [("jpeg", jpeg), ("png", png), ("webp", webp)])
def test_everything_but_the_picture_is_removed(kind, make):
    original = make()
    assert SECRET in original
    cleaned = raw_of(clean_image(url(kind, original)))
    assert SECRET not in cleaned and b"Exif" not in cleaned and b"xmpmeta" not in cleaned
    assert len(cleaned) < len(original)
    assert raw_of(clean_image(url(kind, cleaned))) == cleaned  # nothing more to take away


def test_the_picture_itself_is_kept():
    j = raw_of(clean_image(url("jpeg", jpeg())))
    assert j.startswith(b"\xff\xd8") and b"JFIF" in j and j.endswith(b"\x12\x34\x56\x78\xff\xd9")
    assert jpeg()[jpeg().index(b"\xff\xdb"):] in j  # tables, frame and scan exactly as they were
    p = raw_of(clean_image(url("png", png())))
    assert [p[i + 4:i + 8] for i in (8, 33)] == [b"IHDR", b"IDAT"] and p.endswith(chunk(b"IEND", b""))
    w = raw_of(clean_image(url("webp", webp())))
    assert w[:4] == b"RIFF" and int.from_bytes(w[4:8], "little") == len(w) - 8
    assert w[12:16] == b"VP8X" and w[20] & 0x0C == 0 and b"VP8 " in w  # no longer claims Exif or XMP


@pytest.mark.parametrize("kind,raw", [
    ("jpeg", b"\xff\xd8\xff\xe0\x00\x10JFIF"),  # cut off before the picture
    ("jpeg", b"\xff\xd8\xff\xe1\xff\xffExif"),  # a segment longer than the file
    ("png", b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", b"\x00" * 13)),  # no end
    ("webp", b"RIFF\xff\xff\x00\x00WEBP"),  # claims more than it has
    ("png", jpeg()),  # labelled as something else
])
def test_broken_or_mislabelled_files_are_refused(kind, raw):
    with pytest.raises(ValueError):
        clean_image(url(kind, raw))


def test_an_uploaded_photo_is_stored_without_its_metadata(client, login):
    from sqlalchemy import select

    from app.db import SessionLocal, User

    user = login("arjun")
    photo, soft = url("jpeg", jpeg()), url("jpeg", jpeg().replace(b"\x12\x34", b"\x56\x78"))
    r = client.put("/api/face", json={"kind": "photo", "photo": photo, "public": soft, "style": "natural", "reveal": "mutual"})
    assert r.status_code == 200, r.text
    with SessionLocal() as db:
        stored = db.scalar(select(User.face).where(User.id == user["id"]))
    for key in ("photo", "public"):
        assert SECRET not in raw_of(stored[key])
