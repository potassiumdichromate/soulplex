"""The source manifests: a SHA-256 for every file git has committed, here and in the phone app.

    python scripts/manifest.py write     rewrite SOURCE_MANIFEST.sha256 from what is staged (git add first)
    python scripts/manifest.py check     fail if it doesn't match them (CI runs this)

Hashes are of the committed bytes, never the working folder: untracked files, local edits and Windows line endings
can't get in. SOURCE_MANIFEST.sha256 lists this repository only, so `sha256sum -c SOURCE_MANIFEST.sha256` passes on
any complete copy. The phone app is a separate repository with its own list, MOBILE_SOURCE_MANIFEST.sha256. That list is
rewritten and checked only where the phone app is checked out: set SOULPLEX_MOBILE if it isn't at
../../Soulplexv2/soulplex-mobile.
"""

import hashlib
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MOBILE = Path(os.getenv("SOULPLEX_MOBILE", ROOT.parents[1] / "Soulplexv2" / "soulplex-mobile")).resolve()
NAME = "SOURCE_MANIFEST.sha256"
PHONE_NAME = "MOBILE_SOURCE_MANIFEST.sha256"
PHONE = "soulplex-mobile/"
SKIP_PHONE = ("design/",)  # full-size original art: kept in its repo, not shipped


def _git(repo, *args, data=None):
    return subprocess.run(["git", "-C", str(repo), *args], input=data, capture_output=True, check=True).stdout


def committed(repo, rev="HEAD"):
    """{path: bytes} for every file in that commit, or in the staging area when rev is None."""
    if rev is None:
        rows = [r for r in _git(repo, "ls-files", "-s", "-z").decode().split("\0") if r]
        objects = {row.split("\t", 1)[1]: row.split()[1] for row in rows}
        paths = list(objects)
        query = "".join(objects[p] + "\n" for p in paths)
    else:
        paths = [p for p in _git(repo, "ls-tree", "-r", "-z", "--name-only", rev).decode().split("\0") if p]
        query = "".join(f"{rev}:{p}\n" for p in paths)
    out = _git(repo, "cat-file", "--batch", data=query.encode())
    files, at = {}, 0
    for path in paths:
        end = out.index(b"\n", at)
        size = int(out[at:end].split()[2])
        files[path] = out[end + 1 : end + 1 + size]
        at = end + 2 + size
    return files


def phone_available():
    return (MOBILE / ".git").exists() and (MOBILE / "package.json").is_file()


def collect(rev="HEAD"):
    """[(path, bytes)] for this repository, sorted. The manifest itself is not in it."""
    return sorted((p, b) for p, b in committed(ROOT, rev).items() if p != NAME)


def collect_phone():
    """The same for the phone app at its own HEAD, under soulplex-mobile/. Empty where it isn't checked out."""
    if not phone_available():
        return []
    return sorted((PHONE + p, b) for p, b in committed(MOBILE).items() if not p.startswith(SKIP_PHONE))


def render(files):
    return "".join(f"{hashlib.sha256(b).hexdigest()}  {p}\n" for p, b in files)


def read_manifest(text):
    return dict(reversed(line.split("  ", 1)) for line in text.splitlines() if line.strip())


def check(rev="HEAD"):
    problems = compare(NAME, collect(rev), rev)
    return problems + (compare(PHONE_NAME, collect_phone(), rev) if phone_available() else [])


def compare(name, files, rev):
    try:
        written = read_manifest(_git(ROOT, "show", f"{rev}:{name}").decode())
    except subprocess.CalledProcessError:
        return [f"{name} is not committed"]
    want = read_manifest(render(files))
    problems = []
    for p in sorted(set(want) | set(written)):
        if p not in written:
            problems.append(f"not listed: {p}")
        elif p not in want:
            problems.append(f"listed but not committed: {p}")
        elif written[p] != want[p]:
            problems.append(f"wrong hash: {p}")
    return problems


def main():
    command = sys.argv[1] if len(sys.argv) > 1 else ""
    if command == "write":
        if phone_available():
            (ROOT / PHONE_NAME).write_bytes(render(collect_phone()).encode())
            _git(ROOT, "add", PHONE_NAME)  # it is one of the files listed below
            print(f"Wrote {PHONE_NAME}.")
        else:
            print(f"The phone app isn't at {MOBILE}, so {PHONE_NAME} was left as it is.")
        files = collect(None)
        (ROOT / NAME).write_bytes(render(files).encode())
        print(f"Wrote {NAME}: {len(files)} files, from what is staged. `git add {NAME}` and commit them together.")
    elif command == "check":
        problems = check()
        if not phone_available():
            print(f"The phone app isn't checked out here, so {PHONE_NAME} was not checked.")
        if problems:
            print(f"{NAME} does not match the commit ({len(problems)}):")
            print("\n".join("  " + p for p in problems[:40]))
            print("Run `python scripts/manifest.py write` and commit the result.")
            raise SystemExit(1)
        print(f"{NAME} matches the commit.")
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
