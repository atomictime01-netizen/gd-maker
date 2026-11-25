"""Run sonora's headless analysis (deep mode) on an audio file, once per file (cached by the audio's sha256).

sonora is used as an external tool, never modified (CLAUDE.md). It runs with its own venv from its own folder,
so the audio path is always made absolute first.
"""
from __future__ import annotations

import subprocess
from pathlib import Path

from gdmaker.ir.taxonomy import REPO_ROOT
from gdmaker.manifest import sha256_file

DEFAULT_SONORA = REPO_ROOT.parent / "sonora"


def sonora_analysis(audio: Path | str, sonora: Path | str = DEFAULT_SONORA) -> Path:
    """Return the path of the deep-mode ``result.json`` for ``audio``, running sonora if it isn't cached."""
    audio, sonora = Path(audio).resolve(), Path(sonora).resolve()
    if not audio.is_file():
        raise FileNotFoundError(audio)
    out = REPO_ROOT / "data" / "sonora_runs" / sha256_file(audio)[:16] / "deep"
    result = out / "result.json"
    if result.exists():
        return result
    out.mkdir(parents=True, exist_ok=True)
    py = sonora / "backend" / ".venv" / "Scripts" / "python.exe"
    cmd = [str(py), str(sonora / "backend" / "scripts" / "analyse_file.py"), str(audio), "--mode", "deep",
           "--out", str(out)]
    print("running sonora (deep):", audio.name, flush=True)
    proc = subprocess.run(cmd, cwd=sonora, capture_output=True, text=True)
    if proc.returncode != 0 or not result.exists():
        raise RuntimeError(f"sonora failed:\n{proc.stderr[-2000:]}")
    return result
