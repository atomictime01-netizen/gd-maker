"""Clone the third-party reference repos into external/ at their pinned commits (git-ignored).

gd-maker imports gd-levelgen's simulator from external/gd-levelgen at run time (docs/RESEARCH.md D-005),
so a fresh checkout needs this once. Pins and licences are listed in THIRD_PARTY.md.

Usage:  .venv\\Scripts\\python.exe scripts\\fetch_external.py
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPOS = {
    "gd-levelgen": ("https://github.com/kholkink/gd-levelgen.git", "9496709"),
    "gdforge": ("https://github.com/hannesgook/gdforge.git", "a3134f9"),
}


def git(*args: str, cwd: Path | None = None) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


def main() -> int:
    ext = ROOT / "external"
    ext.mkdir(exist_ok=True)
    for name, (url, commit) in REPOS.items():
        dest = ext / name
        if not dest.exists():
            print(f"cloning {name} ...")
            git("clone", "-q", url, str(dest))
        head = git("rev-parse", "--short=7", "HEAD", cwd=dest)
        if head != commit:
            git("fetch", "-q", "origin", cwd=dest)
            git("checkout", "-q", commit, cwd=dest)
            head = git("rev-parse", "--short=7", "HEAD", cwd=dest)
        status = "ok" if head == commit else f"MISMATCH (at {head})"
        print(f"{name}: {commit} {status}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
