"""Create a versioned handoff ZIP and verify its source manifest.

    python scripts/package.py /path/outside/the/project/Soulplex_v1_0_0.zip

The ZIP holds exactly what is committed: this repository at HEAD and, where it is checked out, the phone app's source at
its HEAD (without the full-size original art in design/). Without it, pass --without-phone-source: the ZIP then says so
in COMMITS.txt, and the /app build in mobile-web/ can't be rebuilt from it. Untracked files, local edits and Windows line endings never get in. It refuses to
build when either repository has uncommitted changes, or when SOURCE_MANIFEST.sha256 doesn't match the commits.
"""

import hashlib
import subprocess
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from manifest import MOBILE, NAME, PHONE_NAME, ROOT, check, collect, collect_phone, phone_available, read_manifest  # noqa: E402


def dirty(repo):
    changed = subprocess.run(
        ["git", "-C", str(repo), "status", "--porcelain", "--untracked-files=no"], capture_output=True, text=True, check=True
    ).stdout
    return [line[3:] for line in changed.splitlines()]


def head(repo):
    return subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()


def main():
    args = [a for a in sys.argv[1:] if a != "--without-phone-source"]
    alone = len(args) < len(sys.argv) - 1
    if len(args) != 1:
        raise SystemExit(__doc__)
    output = Path(args[0]).resolve()
    if output.is_relative_to(ROOT):
        raise SystemExit("Write the ZIP outside the project folder.")
    if not alone and not phone_available():
        raise SystemExit(f"The phone app's source isn't at {MOBILE}. Set SOULPLEX_MOBILE, or pass --without-phone-source.")
    for repo in (ROOT,) if alone else (ROOT, MOBILE):
        if dirty(repo):
            raise SystemExit(f"{repo.name} has uncommitted changes: {', '.join(dirty(repo)[:5])}. Commit them first.")
    problems = check()
    if problems:
        raise SystemExit(f"{NAME} doesn't match the commits: {problems[0]}. Run `python scripts/manifest.py write`.")
    files = collect() + ([] if alone else collect_phone())
    manifest = subprocess.run(["git", "-C", str(ROOT), "show", f"HEAD:{NAME}"], capture_output=True, check=True).stdout
    commits = {"soulplex": head(ROOT), "soulplex-mobile": "source not included" if alone else head(MOBILE)}
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for rel, data in files:
            archive.writestr(f"{ROOT.name}/{rel}", data)
        archive.writestr(f"{ROOT.name}/{NAME}", manifest)
        archive.writestr(f"{ROOT.name}/COMMITS.txt", "".join(f"{k} {v}\n" for k, v in commits.items()))
    expected = read_manifest(manifest.decode())
    if not alone:
        expected |= read_manifest((ROOT / PHONE_NAME).read_text(encoding="utf8"))
    with zipfile.ZipFile(output) as archive:
        names = {n[len(ROOT.name) + 1 :] for n in archive.namelist()} - {NAME, "COMMITS.txt"}
        if names != set(expected):
            raise RuntimeError(f"The ZIP and the manifest list different files: {sorted(names ^ set(expected))[:5]}")
        for rel, digest in expected.items():
            if hashlib.sha256(archive.read(f"{ROOT.name}/{rel}")).hexdigest() != digest:
                raise RuntimeError(f"Manifest mismatch: {rel}")
    print(f"PASS: {output.name}, {len(expected)} checksums verified")
    print("".join(f"  {k} {v}\n" for k, v in commits.items()), end="")


if __name__ == "__main__":
    main()
