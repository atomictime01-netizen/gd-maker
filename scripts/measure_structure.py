"""Measure generated trajectory levels the way step B1 measured rated levels (creative plan §5, phase A).

Every cube stretch of a generated level is cut out (its objects, the player standing on the ground at its start),
its required presses are played on their hits, and each press is labelled by ``gdmaker.data.steps`` exactly as the
rated sections were: gap to the next press, height change, what the player lands on, ceiling, hanging hazard, pit.
The same shares are computed for rated cube sections at 1x, normal size, of the chosen bands, from the **val** split
(the miner and the builder's weights use train only; CREATIVE_PLAN §5).

    python -I scripts/measure_structure.py artifacts/generated/<name>_s0 [...] [--bands normal hard] --out runs/structure/<tag>.json

Pre-built levels only; nothing is generated here.
"""
from __future__ import annotations

import argparse
import gzip
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from gdmaker.data.sections import merge_rectangles  # noqa: E402
from gdmaker.data.steps import replay_steps, summarise  # noqa: E402
from gdmaker.export import read_gdlvl  # noqa: E402
from gdmaker.ir import taxonomy  # noqa: E402

STEPS = ROOT / "data" / "blueprints" / "s1_steps.jsonl.gz"
KEYS = ["presses_per_s", "gap", "dh", "support", "ceiling", "hang_hazard", "pit_under_jump", "hazards_below_jump_mean",
        "action", "pads_per_min", "height_span_blocks"]


def stretches(folder: Path) -> list[dict]:
    """The cube stretches of one generated level as section records for ``replay_steps``."""
    rep = json.loads((folder / "report.json").read_text(encoding="utf-8"))
    level = read_gdlvl(next(p for p in folder.glob("*.gdlvl") if not p.stem.endswith("_rectangles")))[1]
    v = taxonomy.UNITS_PER_SECOND[rep.get("speed", "1x") if isinstance(rep.get("speed"), str) else "1x"]
    fix = (bool(getattr(level.settings, "fix_gravity_bug", False)), bool(getattr(level.settings, "fix_radius_collision", False)))
    plan = rep["plan"]
    out = []
    for log in rep.get("trajectory") or []:
        k = next(i for i, p in enumerate(plan) if abs(p["t0"] - log["t0"]) < 1e-6)
        x0 = v * log["t0"] + (0.0 if k == 0 else 60.0)
        x1 = v * log["t1"] - (0.0 if k == len(plan) - 1 else 150.0)
        objs = [o for o in level.objects if x0 - 30.0 <= o.x < x1]
        boxes = [(o.x - 15.0 - x0, o.y - 15.0, o.x + 15.0 - x0, o.y + 15.0) for o in objs if o.id == 1]
        others = [[o.id, o.x - x0, o.y, o.rotation, o.flip_x, o.flip_y, []] for o in objs if o.id != 1]
        presses = sorted([v * q["t"] - x0, 1, 0, 0, 0] for q in log["pieces"] if q["how"] != "pad")
        sec = {"mode": "cube", "sim": "pass", "mini": False, "upside_down": False, "speed": "1x",
               "length": x1 - x0, "seconds": (x1 - x0) / v, "spawn_y": 105.0,
               "rects": [list(r) for r in merge_rectangles(boxes)], "objects": others, "presses": presses}
        row = replay_steps(sec, fix)
        row.update(level=rep["name"], t0=log["t0"])
        out.append(row)
    return out


def rated(bands: list[str], split: str) -> list[dict]:
    rows = []
    for line in gzip.open(STEPS, "rt", encoding="utf-8"):
        r = json.loads(line)
        if r.get("split") == split and "error" not in r and r["band"] in bands and r["speed"] == "1x" and not r["mini"]:
            rows.append(r)
    return rows


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("folders", nargs="+", type=Path)
    ap.add_argument("--bands", nargs="+", default=["normal", "hard"])
    ap.add_argument("--split", default="val")
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    res = {"rated": {"bands": args.bands, "split": args.split}, "levels": {}}
    ref = rated(args.bands, args.split)
    res["rated"]["summary"] = summarise(ref)
    res["rated"]["sections"] = len(ref)
    for f in args.folders:
        rows = stretches(f)
        errors = [r["error"] for r in rows if "error" in r]
        res["levels"][f.name] = {"stretches": len(rows), "errors": errors, "summary": summarise(rows)}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(res, indent=1), encoding="utf-8")
    cols = [("rated " + "+".join(args.bands), res["rated"]["summary"])] + [(k, v["summary"]) for k, v in res["levels"].items()]
    for key in KEYS:
        print(f"== {key}")
        for name, s in cols:
            print(f"  {name[:28]:<28} {json.dumps(s.get(key))[:200]}")
    for k, v in res["levels"].items():
        if v["errors"]:
            print(f"{k}: {len(v['errors'])} of {v['stretches']} stretches not labelled: {v['errors']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
