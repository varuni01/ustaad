"""Stop private terms reaching the public repo. Run before every push.

The terms live in the git-ignored private/ folder so this file never names them.
"""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TERMS_FILE = ROOT / "private" / "forbidden_terms.txt"


def load_terms(path):
    if not path.exists():
        raise SystemExit(f"Missing {path}: cannot check for private terms")
    lines = path.read_text(encoding="utf-8").splitlines()
    terms = [line.strip().lower() for line in lines if line.strip()]
    if not terms:
        raise SystemExit(f"{path} is empty: cannot check for private terms")
    return terms


def _git(root, *args):
    return subprocess.run(["git", *args], cwd=root, check=True, capture_output=True).stdout


def find_leaks(root, terms):
    needles = [term.lower().encode("utf-8") for term in terms]

    def leaks(data):
        return any(needle in data.lower() for needle in needles)

    problems = []
    for name in filter(None, _git(root, "ls-files", "-z").decode("utf-8").split("\0")):
        path = Path(root) / name
        staged = _git(root, "show", f":{name}")
        on_disk = path.read_bytes() if path.exists() else b""
        if leaks(name.encode("utf-8")) or leaks(staged) or leaks(on_disk):
            problems.append(f"file: {name}")
    if leaks(_git(root, "log", "--all", "-p", "--text", "--format=%B")):
        problems.append("git history")
    return problems


if __name__ == "__main__":
    found = find_leaks(ROOT, load_terms(TERMS_FILE))
    if found:
        sys.exit("PRIVATE TERMS FOUND, do not push:\n" + "\n".join(found))
    print("No private terms found")
