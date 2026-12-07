"""One version and one toolchain everywhere they are written down."""

import json
import re
from pathlib import Path

from app.version import VERSION

ROOT = Path(__file__).resolve().parents[2]


def read(path):
    return (ROOT / path).read_text(encoding="utf8")


def test_one_version_everywhere():
    assert re.fullmatch(r"\d+\.\d+\.\d+", VERSION)
    for path in ("package.json", "frontend/package.json"):
        assert json.loads(read(path))["version"] == VERSION, path
    assert f"image: soulplex:{VERSION}" in read("compose.production.yaml")
    assert read("README.md").startswith(f"# Soulplex · {VERSION}")
    assert f'version: "{VERSION}"' in read("frontend/src/mock/server.ts")


def test_the_toolchain_is_pinned_to_exact_versions():
    node, python = read(".nvmrc").strip(), read(".python-version").strip()
    assert re.fullmatch(r"\d+\.\d+\.\d+", node) and re.fullmatch(r"\d+\.\d+\.\d+", python)
    docker = read("Dockerfile")
    assert f"FROM node:{node}-" in docker and f"FROM python:{python}-" in docker
    for path in ("package.json", "frontend/package.json"):
        data = json.loads(read(path))
        assert re.fullmatch(r"npm@\d+\.\d+\.\d+", data["packageManager"]) and data["engines"]["node"].startswith(">=" + node)
    for line in read("backend/requirements.txt").splitlines():
        assert not line.strip() or "==" in line, line
    images = re.findall(r"image: (\S+)", read("compose.production.yaml"))
    assert all(re.search(r":\d+\.\d+", image) for image in images), images


def test_the_api_reports_it(client):
    assert client.get("/api/health").json()["version"] == VERSION
