"""Build the M2 validator test set: short levels whose in-game outcome the validator predicts in advance.

M2 exit criterion 1 (docs/ROADMAP.md): the validator agrees with the developer's in-game results on a small set
of test levels, including deliberately impossible ones. Each level here targets one claim:

    VT1 easy cube        everything inside the easy limits                 -> predicted: playable (easy)
    VT2 triple spikes    passable only with 46 ms timing                   -> predicted: passable, not easy
    VT3 quad spike       4 spikes at 1x                                    -> predicted: impossible
    VT4 tall wall        a 3-block wall                                    -> predicted: impossible
    VT5 easy ship        wide ship tunnel                                  -> predicted: playable (easy)
    VT6 tight ship       ship squeeze through a 2-block gap                -> predicted: passable, not easy
    VT7 blocked ship     the tunnel is closed                              -> predicted: impossible
    VT8 wave squeeze     wave corridor narrowing to 2 blocks               -> predicted: passable, not easy

The predictions are computed by gdmaker.validate (not hand-written) and saved to artifacts/m2/predictions.json.
The developer plays each level without looking at them, so the check stays blind.

Usage:  .venv\\Scripts\\python.exe scripts\\make_m2_validator_set.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from gdmaker import sim  # noqa: E402
from gdmaker.export import write_gdlvl  # noqa: E402
from gdmaker.ir import LevelBuilder  # noqa: E402
from gdmaker.manifest import write_manifest  # noqa: E402
from gdmaker.render import render_level  # noqa: E402
from gdmaker.validate import validate  # noqa: E402

OUT = ROOT / "artifacts" / "m2"


def vt1():
    b = LevelBuilder()
    b.add("spike", 12)
    b.fill("spike", (20, 21))
    b.add("yellow_pad", 28).fill("spike", (29, 30))
    b.add("yellow_orb", 37, 1)
    for c in range(39, 45):
        b.column("block", c, range(3))
    for c in range(52, 58):
        b.column("block", c, range(2))                  # step up 2 blocks
    b.add("spike", 64)
    return b.build()


def vt2():
    b = LevelBuilder()
    for start in (12, 24, 36):
        b.fill("spike", range(start, start + 3))
    return b.build()


def vt3():
    return LevelBuilder().add("spike", 10).fill("spike", range(20, 24)).build()


def vt4():
    b = LevelBuilder().add("spike", 10)
    b.column("block", 20, range(3))
    return b.build()


def ship(gap_rows: tuple[int, int] | None, closed: bool = False):
    """Ship tunnel: floor = ground, ceiling at row 9. ``gap_rows`` = (low, high) rows of a squeeze in the
    middle; ``closed`` blocks the tunnel completely."""
    b = LevelBuilder()
    b.fill("block", range(8, 12), row=3)                 # funnel so the cube must take the portal
    b.add("ship_portal", 10, 1)
    b.fill("block", range(12, 60), row=9)                # tunnel ceiling
    b.column("block", 22, (0, 1, 2))                     # easy obstacles: floor and ceiling pillars
    b.column("block", 30, (6, 7, 8))
    if gap_rows:
        lo, hi = gap_rows
        for c in range(40, 44):
            b.column("block", c, [r for r in range(0, 9) if not lo <= r <= hi])
    if closed:
        b.column("block", 46, range(0, 9))
    b.fill("block", range(54, 62), row=3)                # funnel back down
    b.add("cube_portal", 58, 1)
    return b.build()


def vt8():
    b = LevelBuilder()
    b.fill("block", range(8, 12), row=3)
    b.add("wave_portal", 10, 1)
    b.fill("block", range(12, 50), row=7)                # wave corridor rows 0-6
    for c in range(24, 28):
        b.column("block", c, [0, 1, 2, 5, 6])            # squeeze: rows 3-4 open (2 blocks)
    b.fill("block", range(44, 52), row=3)
    b.add("cube_portal", 48, 1)
    return b.build()


LEVELS = {
    "VT1_easy_cube": vt1,
    "VT2_triple_spikes": vt2,
    "VT3_quad_spike": vt3,
    "VT4_tall_wall": vt4,
    "VT5_easy_ship": lambda: ship(None),
    "VT6_tight_ship": lambda: ship((4, 5)),
    "VT7_blocked_ship": lambda: ship(None, closed=True),
    "VT8_wave_squeeze": vt8,
}


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    predictions = {}
    for name, make in LEVELS.items():
        level = make()
        report = validate(level, band="easy")
        if report.playable:
            pred = "playable (easy)"
        elif report.verdict == "pass":
            pred = "passable, not easy"
        elif report.verdict == "fail":
            pred = "impossible"
        else:
            pred = "unknown"
        predictions[name] = {"prediction": pred, "summary": report.summary(), "violations": report.violations,
                             "death": str(report.death) if report.death else None}
        write_gdlvl(level, OUT / f"{name}.gdlvl", name=f"gdmaker {name.replace('_', ' ')}")
        inputs = report.inputs()
        trace = sim.replay(level, inputs, extra_ticks=0 if report.verdict == "pass" else 480)
        render_level(level, OUT / f"{name}.png", trace, title=f"{name}: {pred}")
        print(f"{name:20s} -> {pred:20s} | {report.summary()}")
    (OUT / "predictions.json").write_text(json.dumps(predictions, indent=2), encoding="utf-8")
    write_manifest(OUT, "make_m2_validator_set", config={"levels": list(LEVELS), "band": "easy"})
    return 0


if __name__ == "__main__":
    sys.exit(main())
