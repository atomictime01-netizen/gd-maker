"""Run manifests: every run records what produced it (CLAUDE.md "Configs over constants").

A manifest holds the run's config and seed, the gd-maker git commit (or "uncommitted"), the pinned game version,
the inputs it read (with sha256) and the Python/platform versions.
"""
from __future__ import annotations

import hashlib
import json
import platform
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from gdmaker import __version__
from gdmaker.ir.taxonomy import REPO_ROOT

GAME_VERSION = "2.2091"   # pinned target (SPEC.md §8, docs/RESEARCH.md D-002)


def git_commit() -> str:
    try:
        out = subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO_ROOT, capture_output=True, text=True)
        if out.returncode != 0:
            return "uncommitted"
        dirty = subprocess.run(["git", "status", "--porcelain"], cwd=REPO_ROOT, capture_output=True, text=True)
        return out.stdout.strip() + ("-dirty" if dirty.stdout.strip() else "")
    except OSError:
        return "unknown"


def sha256_file(path: Path, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while block := f.read(chunk):
            h.update(block)
    return h.hexdigest()


def write_manifest(run_dir: Path, name: str, config: dict, seed: int | None = None,
                   inputs: list[Path] | None = None, extra: dict | None = None) -> Path:
    manifest = {
        "run": name,
        "created_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "gdmaker_version": __version__,
        "git_commit": git_commit(),
        "game_version": GAME_VERSION,
        "config": config,
        "seed": seed,
        "inputs": [{"path": str(p), "sha256": sha256_file(p)} for p in (inputs or [])],
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        **(extra or {}),
    }
    run_dir.mkdir(parents=True, exist_ok=True)
    path = run_dir / "manifest.json"
    path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return path


def new_run_dir(name: str) -> Path:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    return REPO_ROOT / "runs" / name / stamp
