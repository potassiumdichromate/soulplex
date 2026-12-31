"""The phone-first web app, served under /app from the same address as the API.

Same address means the session cookie and CSRF token work unchanged, and the security headers set in
main.py apply as they are. The files are a build made by soulplex-mobile/tools/build-web.mjs.

MOBILE_WEB=1 serves it; without that, /app goes to the full site. With MOBILE_WEB_REDIRECT=1 as well, phones that open
the home page are taken to /app; "/?site=full" opts a phone out, and "/?site=app" opts it back in. "/?site=once" opens
the full site this time only, for the pages the phone app doesn't have.
"""

import os
import re
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, RedirectResponse

ROOT = Path(os.getenv("MOBILE_STATIC_DIR", "../mobile-web"))
HASHED = re.compile(r"world/world\.[0-9a-f]{16}\.js$")
# Until 1.3.5 this was "soulplex_site", and /app itself set it while it was off. Those phones never chose the full site.
CHOICE = "soulplex_view"
PHONE = re.compile(r"iPhone|iPod|Android.+Mobile|Windows Phone", re.I)
# Set here rather than guessed: a phone refuses a script or video with the wrong type.
TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".json": "application/json",
    ".webmanifest": "application/manifest+json",
    ".png": "image/png",
    ".webp": "image/webp",
    ".svg": "image/svg+xml",
    ".ico": "image/x-icon",
    ".ttf": "font/ttf",
    ".mp4": "video/mp4",
    ".glb": "model/gltf-binary",
}

router = APIRouter(include_in_schema=False)


def off():
    return os.getenv("MOBILE_WEB", "0") != "1"


def ready():
    return (ROOT / "index.html").is_file()


def _find(path):
    """A file inside the build, or None. Anything that would leave the folder is None."""
    try:
        base = ROOT.resolve()
        target = (base / path).resolve()
        if target.is_file() and target.is_relative_to(base) and not target.name.startswith("."):
            # where our code came from: for the error reports, not for visitors
            return None if target.relative_to(base).parts[0].lower() == "maps" else target
    except (OSError, ValueError):
        pass
    return None


def _cache(path):
    # names under these folders carry a content hash, so they never change
    if path.startswith(("_expo/static/", "assets/")) or HASHED.match(path):
        return "public, max-age=31536000, immutable"
    if path.startswith(("world/models/", "icons/")):
        return "public, max-age=604800"
    return "no-cache"


@router.get("/app/{path:path}")
def app_file(path: str):
    if off():
        return RedirectResponse("/", 302)  # saved /app shortcuts land on the full site
    if not ready():
        raise HTTPException(404)
    found = _find(path) if path else None
    if not found:
        # a missing file is a 404; anything else is a screen, which the app draws itself
        if Path(path).suffix in TYPES:
            raise HTTPException(404)
        path, found = "index.html", ROOT / "index.html"
    return FileResponse(
        found,
        media_type=TYPES.get(found.suffix, "application/octet-stream"),
        headers={"Cache-Control": _cache(path)},
    )


@router.get("/app")
def app_root():
    if off():
        return RedirectResponse("/", 302)
    if not ready():
        raise HTTPException(404)
    return RedirectResponse("/app/", status_code=307)


def phone_redirect(request: Request):
    """Where the home page should send this visitor instead, or None.

    The part of an emailed link after # stays with the browser through the redirect.
    """
    if off() or os.getenv("MOBILE_WEB_REDIRECT") != "1" or not ready():
        return None
    choice = request.query_params.get("site") or request.cookies.get(CHOICE)
    if choice in ("full", "once") or not PHONE.search(request.headers.get("user-agent", "")):
        return None
    response = RedirectResponse("/app/", status_code=307)
    if request.query_params.get("site") == "app":
        response.delete_cookie(CHOICE, path="/")
    return response


def remember_choice(request: Request, response, secure: bool):
    """Keep a phone on the full site once it asked for it."""
    if request.query_params.get("site") == "full":
        response.set_cookie(CHOICE, "full", max_age=86400 * 180, samesite="lax", secure=secure, httponly=True, path="/")
    response.headers["Vary"] = "User-Agent, Cookie"
    return response
