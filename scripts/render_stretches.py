r"""Close-up pictures of the cube stretches of a copy-mode level, one PNG per stretch.

The level preview shows the whole level at a quarter pixel per unit; obstacles are a few pixels there. This draws
each cube stretch on its own at ``--scale`` pixels per unit, with the simulated path and a blue line where every
copied piece starts, labelled with the source level's ID and stars. The pictures show other players' level
parts: they are for the developer only, like everything under artifacts\ (never redistributed).

Usage:  .venv\Scripts\python.exe scripts\render_stretches.py artifacts\generated\raizhell_c3_s0 [--scale 0.6]
Output: <folder>\stretches\stretch_<nn>_<cube|ship>.png (in song order)
"""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from gdmaker import sim  # noqa: E402
from gdmaker.export import read_gdlvl  # noqa: E402
from gdmaker.ir.model import LevelIR  # noqa: E402
from gdmaker.render import render_level  # noqa: E402

V = 311.58                    # units per second at 1x


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", type=Path)
    ap.add_argument("--scale", type=float, default=0.6)
    ap.add_argument("--row-px", type=int, default=2200)
    args = ap.parse_args()
    rep = json.loads((args.folder / "report.json").read_text(encoding="utf-8"))
    level = read_gdlvl(next(args.folder.glob("*.gdlvl")))[1]
    inputs = [False] * rep["validation"]["ticks"]
    for a, b in rep["validation"]["presses"]:
        inputs[a:b] = [True] * (b - a)
    trace = sim.replay(level, inputs)
    out = args.folder / "stretches"
    out.mkdir(exist_ok=True)
    made = []
    stretches = [("cube", seg) for seg in rep["copy"]] + [(seg.get("mode", "ship"), seg) for seg in rep.get("ship_copy") or [] if seg["pieces"]]
    stretches.sort(key=lambda s: s[1]["x_start"])
    for n, (kind, seg) in enumerate(stretches, 1):
        lo, hi = seg["x_start"] - 240.0, seg["x_end"] + 240.0
        objs = [replace(o, x=o.x - lo) for o in level.objects if lo - 600 <= o.x <= hi + 600 and lo <= o.x <= hi + 300]
        pts = [replace(p, x=p.x - lo) for p in trace.points if lo <= p.x <= hi]
        sub = LevelIR(settings=level.settings, objects=objs, header_extra=level.header_extra)
        marks = [(p["x"] - lo, f"{p['level_id']} ({p['stars']}*)") for p in seg["pieces"]]
        marks += [(d["x"] - lo, "drop") for d in seg.get("drops", [])]
        title = (f"{rep['name']}: stretch {n} ({kind}), {seg['t0']:.0f}-{seg['t1']:.0f} s of the song, {len(seg['pieces'])} pieces "
                 f"from {len({p['source'] for p in seg['pieces']})} rated levels (blue line = a piece starts: level ID, stars)")
        path = render_level(sub, out / f"stretch_{n:02d}_{kind}.png", SimpleNamespace(points=pts, dead=False, death_x=None),
                            scale=args.scale, row_width_px=args.row_px, title=title, marks=marks)
        made.append(path)
        print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
