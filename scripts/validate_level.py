r"""Validate a level file: is it playable for a difficulty band, and if not, why?

Input: a .gdlvl export, or a text file holding a raw or compressed level string.
Output: a one-line verdict, plus <out>/<name>_report.json and <name>_preview.png (simulated path).

Usage:  .venv\Scripts\python.exe scripts\validate_level.py <file> [--band easy] [--out runs\validate]
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from gdmaker import sim  # noqa: E402
from gdmaker.export import read_gdlvl  # noqa: E402
from gdmaker.ir import LevelIR  # noqa: E402
from gdmaker.render import render_level  # noqa: E402
from gdmaker.validate import validate  # noqa: E402


def load(path: Path) -> LevelIR:
    if path.suffix == ".gdlvl":
        return read_gdlvl(path)[1]
    return LevelIR.from_text(path.read_text(encoding="utf-8").strip())


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("file", type=Path)
    ap.add_argument("--band", default="easy")
    ap.add_argument("--out", type=Path, default=ROOT / "runs" / "validate")
    ap.add_argument("--time-limit", type=float, default=900.0, help="safety stop in seconds (wall clock)")
    args = ap.parse_args()
    level = load(args.file)
    report = validate(level, band=args.band, time_limit=args.time_limit)
    print(report.summary())
    for v in report.violations:
        print("  -", v)
    if report.death:
        print("  -", report.death)
    args.out.mkdir(parents=True, exist_ok=True)
    stem = args.file.stem
    (args.out / f"{stem}_report.json").write_text(report.to_json(), encoding="utf-8")
    inputs = report.inputs()
    trace = sim.replay(level, inputs, extra_ticks=0 if report.verdict == "pass" else 480)
    render_level(level, args.out / f"{stem}_preview.png", trace, title=report.summary())
    print("report:", args.out / f"{stem}_report.json")
    return 0 if report.playable else 1


if __name__ == "__main__":
    sys.exit(main())
