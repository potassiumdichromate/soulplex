"""Create a versioned handoff ZIP and verify its source manifest.

The ZIP holds this repository and the phone app's source: every file git tracks in soulplex-mobile, except the
full-size original art in design/. Set SOULPLEX_MOBILE if the phone app isn't at ../../Soulplexv2/soulplex-mobile.
"""

import hashlib
import os
import subprocess
import sys
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
MOBILE = Path(os.getenv("SOULPLEX_MOBILE", ROOT.parents[1] / "Soulplexv2" / "soulplex-mobile")).resolve()
EXCLUDED_DIRS = {
    ".git",
    ".venv",
    "node_modules",
    "__pycache__",
    ".pytest_cache",
    ".ruff_cache",
    ".claude",
    ".claude-transfer",
}
EXCLUDED_NAMES = {".env", "SOURCE_MANIFEST.sha256", ".DS_Store"}


def included(path):
    rel = path.relative_to(ROOT)
    return (
        path.is_file()
        and not any(part in EXCLUDED_DIRS for part in rel.parts)
        and path.name not in EXCLUDED_NAMES
        and not path.name.endswith(
            (".db", ".db-shm", ".db-wal", ".tsbuildinfo", ".pyc")
        )
    )


def phone_source():
    """The phone app's source, under soulplex-mobile/. A release without it is refused."""
    if not (MOBILE / "package.json").is_file():
        raise SystemExit(f"The phone app's source isn't at {MOBILE}. Set SOULPLEX_MOBILE.")
    listed = subprocess.run(
        ["git", "-C", str(MOBILE), "ls-files", "-z"], capture_output=True, check=True
    ).stdout.decode().split("\0")
    return [
        (MOBILE / rel, "soulplex-mobile/" + rel)
        for rel in sorted(filter(None, listed))
        if not rel.startswith("design/")
        and not any(part in EXCLUDED_DIRS for part in Path(rel).parts)
        and Path(rel).name not in EXCLUDED_NAMES
        and (MOBILE / rel).is_file()
    ]


def main():
    if len(sys.argv) != 2:
        raise SystemExit("Usage: python scripts/package.py /path/to/Soulplex_vX_Y.zip")
    output = Path(sys.argv[1]).resolve()
    if output.is_relative_to(ROOT):
        raise SystemExit("Write the ZIP outside the project folder.")
    files = [
        (p, p.relative_to(ROOT).as_posix())
        for p in sorted(ROOT.rglob("*"), key=lambda p: p.relative_to(ROOT).as_posix())
        if included(p)
    ] + phone_source()
    manifest = "".join(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {rel}\n" for p, rel in files)
    (ROOT / "SOURCE_MANIFEST.sha256").write_text(manifest, newline="\n")
    with zipfile.ZipFile(
        output, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9
    ) as archive:
        for p, rel in files + [(ROOT / "SOURCE_MANIFEST.sha256", "SOURCE_MANIFEST.sha256")]:
            archive.write(p, f"{ROOT.name}/{rel}")
    with zipfile.ZipFile(output) as archive:
        for line in manifest.splitlines():
            expected, rel = line.split("  ", 1)
            actual = hashlib.sha256(archive.read(f"{ROOT.name}/{rel}")).hexdigest()
            if expected != actual:
                raise RuntimeError(f"Manifest mismatch: {rel}")
    print(f"PASS: {output.name}, {len(files)} checksums verified")


if __name__ == "__main__":
    main()
