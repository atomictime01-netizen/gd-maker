r"""Calibration level for copy mode: are stretched blocks and ground spikes as solid in the game as in the simulator?

Copy mode (gdmaker.generate.copy, D-018) draws every solid rectangle of a real section as one plain block (ID 1)
stretched with scale keys 128 (x) and 129 (y), and takes ground spikes 9 and 61 (and hitbox twins written as
them). The simulator gives them the hitboxes of the game's object table, scaled
[REPORTED gd-levelgen sim/level.py make_phys_object, reverse-engineered from the 2.2081 binary]. Nothing of ours
has used them in the game yet. Each check below is built so that a hitbox other than the simulator's changes what
happens in the game:

  T1 low tunnel      a ceiling block stretched to 10 x 0.5 blocks, its bottom 3 units above the running cube.
                     Simulator: the cube runs through without a press. If the game did not stretch the hitbox in
                     height (or made it larger), the cube dies at the tunnel's start.
  T2 long step       a block stretched to 12 x 1 blocks on the ground: one press to jump on, then the cube runs
                     its whole length and drops off the end. If the game did not stretch the hitbox in width, the
                     cube lands on the ground and hits a 1-block box in the middle, or falls off early.
  T3 hanging spikes  ground spikes 61 and 9 hanging upside down so that their *picture* overlaps the running cube
                     (by 3.4 and 6.1 units) while their *hitbox* stays 2 units clear. Simulator: survives without a
                     press. If the game's hitbox were the full picture, the cube dies there.
  T4 ground spikes   two ground spikes 61 side by side, later one ground spike 9, on the ground: one press each.

Usage:  .venv\Scripts\python.exe scripts\make_copy_calibration.py
Output: artifacts\copy_calibration\ (git-ignored): copy_calibration.gdlvl, preview.png, prediction.json
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from gdmaker import sim  # noqa: E402
from gdmaker.export import write_gdlvl  # noqa: E402
from gdmaker.generate.copy import rect_objects  # noqa: E402
from gdmaker.generate.templates import GRID  # noqa: E402
from gdmaker.ir import taxonomy  # noqa: E402
from gdmaker.ir.model import LevelIR, LevelObject, default_header_extra, new_level_settings  # noqa: E402
from gdmaker.render import render_level  # noqa: E402
from gdmaker.validate import validate  # noqa: E402

CUBE_TOP = 30.0               # level y of the top of a cube running on the ground (30-unit hitbox)


def hanging(oid: int, x: float, clearance: float = 2.0) -> LevelObject:
    """A hazard turned upside down whose hitbox bottom is ``clearance`` units above the running cube."""
    inf = taxonomy.info(oid)
    hb = inf.height * inf.hitbox_mul[1]
    return LevelObject(oid, x, CUBE_TOP + clearance + hb / 2.0, 180.0)


def on_ground(oid: int, x: float) -> LevelObject:
    """A hazard standing on the ground (its picture's bottom on the ground line)."""
    return LevelObject(oid, x, taxonomy.info(oid).height / 2.0, 0.0)


def build() -> tuple[LevelIR, dict]:
    b = lambda n: GRID * n          # noqa: E731  block -> units
    # Rectangles are laid as copy mode lays them since 2026-11-30: ordinary blocks, the leftover row or column
    # scaled down (rect_objects). T1: ten blocks squashed to half height; T2: twelve ordinary blocks and a strip
    # 0.4 blocks wide at its end.
    objs = [
        *rect_objects(b(12), CUBE_TOP + 3.0, b(22), CUBE_TOP + 18.0),         # T1 tunnel ceiling, 10 x 0.5 blocks
        *rect_objects(b(30), 0.0, b(42) + 12.0, 30.0),                         # T2 long step, 12.4 x 1 blocks
        hanging(61, b(50) + 15), hanging(9, b(53) + 15),                         # T3
        on_ground(61, b(60) + 15), on_ground(61, b(61) + 15),                    # T4
        on_ground(9, b(70) + 15),
        *rect_objects(b(78), 0.0, b(79), 30.0),                                # end marker (one ordinary block)
    ]
    objs.sort(key=lambda o: (o.x, o.y))
    level = LevelIR(settings=new_level_settings(start_speed="1x"), objects=objs, header_extra=default_header_extra())
    what = {
        "T1": "blocks 12-22: low tunnel, no press; the cube must survive",
        "T2": "blocks 30-42: one press onto the long block; the cube runs its whole length, drops at block 42",
        "T3": "blocks 50 and 53: hanging ground spikes 61 and 9 grazing the cube's picture; no press; must survive",
        "T4": "blocks 60-61 and 70: ground spikes 61, 61 and 9 on the ground; one press each",
    }
    return level, what


def main() -> int:
    out = ROOT / "artifacts" / "copy_calibration"
    out.mkdir(parents=True, exist_ok=True)
    level, what = build()
    rep = validate(level, band="sm", expected_route=[("cube", False, "1x")], time_limit=120,
                   extra_ids=frozenset({9, 61}), extra_keys=frozenset({"128", "129"}))
    print("validation:", rep.summary())
    presses = [round((a / 240.0) * taxonomy.UNITS_PER_SECOND["1x"] / GRID, 1) for a, _ in rep.presses]
    print("presses start near block:", presses)
    write_gdlvl(level, out / "copy_calibration.gdlvl", name="gdmaker copy calibration")
    trace = sim.replay(level, rep.inputs(), extra_ticks=0 if rep.verdict == "pass" else 480)
    render_level(level, out / "preview.png", trace, scale=1.0, row_width_px=2500,
                 title=f"copy calibration: {rep.summary()}")
    (out / "prediction.json").write_text(json.dumps({
        "checks": what, "verdict": rep.verdict, "playable_sm": rep.playable, "presses_near_block": presses,
        "violations": rep.violations, "reasons": rep.reasons}, indent=1), encoding="utf-8")
    print("->", out)
    return 0 if rep.playable else 1


if __name__ == "__main__":
    sys.exit(main())
