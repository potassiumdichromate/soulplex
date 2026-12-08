import asyncio, base64
from app.worker import process_one
from ids import seen, uid


def jpeg(data):
    """The smallest well-formed JPEG: start, JFIF, a scan holding `data`, end."""
    app0 = b"\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"
    sos = b"\xff\xda\x00\x08\x01\x01\x00\x00\x3f\x00"
    return "data:image/jpeg;base64," + base64.b64encode(b"\xff\xd8" + app0 + sos + data + b"\xff\xd9").decode()


IMG = jpeg(b"real-photo")
SOFT = jpeg(b"soft-photo")


def test_seed_people_have_faces(client, login):
    login("maya")
    faces = [c["face"] for c in client.get("/api/candidates").json()["candidates"]]
    kinds = {f["kind"] for f in faces}
    assert kinds <= {"illustrated", "cast"} and "cast" in kinds
    assert all(("skin" in f["spec"]) if f["kind"] == "illustrated" else f["id"] for f in faces)


def test_illustrated_face_validation(client, login):
    login("maya")
    ok = client.put("/api/face", json={"kind": "illustrated", "spec": {"skin": 1, "hair": 2}})
    assert ok.status_code == 200 and ok.json()["face"]["spec"]["hair"] == 2
    bad = client.put("/api/face", json={"kind": "illustrated", "spec": {"skin": 99}})
    assert bad.status_code == 422


def test_photo_is_hidden_until_mutual(client, login):
    login("arjun")
    r = client.put(
        "/api/face",
        json={"kind": "photo", "photo": IMG, "public": SOFT, "style": "dreamy", "reveal": "mutual"},
    )
    assert r.status_code == 200 and r.json()["face"]["photo"] == IMG
    arjun_id = seen(uid("maya"), r.json()["id"])
    login("maya")
    c = next(x for x in client.get("/api/candidates").json()["candidates"] if x["id"] == arjun_id)
    assert c["face"]["kind"] == "illustrated" and IMG not in str(c) and SOFT not in str(c)  # a drawn twin, not even the soft photo
    sid = client.post("/api/scenes", json={"partner_id": arjun_id, "venue": "cafe"}).json()["id"]
    asyncio.run(process_one())
    before = client.get("/api/scenes/" + sid).json()["partner"]
    assert before["anonymous"] and before["face"]["kind"] == "illustrated" and IMG not in str(before)
    body = {"reviewed": True, "contribution": "Coffee and a walk?", "decision": "accept", "next_step": "video"}
    assert client.put(f"/api/scenes/{sid}/participation", json=body).status_code == 200
    login("arjun")
    assert client.put(f"/api/scenes/{sid}/participation", json=body).status_code == 200
    login("maya")
    s = client.get("/api/scenes/" + sid).json()
    assert s["revealed"] and s["partner"]["face"] == {"kind": "photo", "image": IMG, "locked": False}


def test_photo_rejects_non_images(client, login):
    login("maya")
    r = client.put("/api/face", json={"kind": "photo", "photo": "data:text/html;base64,PHNjcmlwdD4=", "reveal": "everyone"})
    assert r.status_code == 422
    r = client.put("/api/face", json={"kind": "photo", "photo": "data:image/png;base64," + "A" * 130000})
    assert r.status_code in (413, 422)
