"""Build the hand-written M1 test level, check it with the simulator, render it and export it.

M1 exit criterion (docs/ROADMAP.md): a hand-written level using at least four modes, orbs, pads and speed
portals round-trips through the IR, exports, loads in the developer's game and plays as intended.

This level uses cube -> ship -> ball -> UFO -> wave -> cube, yellow/blue orbs, yellow/pink pads and the
0.5x / 1x / 2x speed portals. v2 (2026-11-22, after the first playtest) keeps every required tap inside the
easy-band limits in configs/playability_easy.json (each tap tolerates >= 100 ms) and refuses to export otherwise. Every mode change sits behind a "funnel" (a low ceiling) so the player has to go
through the portal; the simulator check below also compares the route it took with the planned route.

Outputs (artifacts/ is git-ignored):
    artifacts/m1/gdmaker_m1_test.gdlvl          <- import this one first (full key set)
    artifacts/m1/gdmaker_m1_test_minimal.gdlvl  <- fallback with the minimal key set
    artifacts/m1/gdmaker_m1_test.txt            raw level string
    artifacts/m1/gdmaker_m1_test.png            preview with the simulated path
    artifacts/m1/report.json + manifest.json

Usage:  .venv\\Scripts\\python.exe scripts\\make_m1_test_level.py
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from gdmaker import boundaries, sim  # noqa: E402
from gdmaker.export import SongRef, write_gdlvl  # noqa: E402
from gdmaker.ir import LevelBuilder, LevelIR, check_level, errors  # noqa: E402
from gdmaker.manifest import write_manifest  # noqa: E402
from gdmaker.render import render_level  # noqa: E402

NAME = "gdmaker M1 test v2"
BLUE1_COL, BLUE2_COL = 233, 250
OUT = ROOT / "artifacts" / "m1"

# The route the player must take: (mode, upside_down, speed) after each change, in order.
PLANNED_ROUTE = [
    ("cube", False, "1x"),
    ("cube", False, "2x"),      # 2x speed portal
    ("ship", False, "2x"),      # ship portal
    ("ship", False, "1x"),      # 1x speed portal inside the ship section
    ("ball", False, "1x"),      # ball portal
    ("ball", True, "1x"),       # ball flips to the ceiling
    ("ball", False, "1x"),      # ... and back
    ("ufo", False, "1x"),       # UFO portal
    ("wave", False, "1x"),      # wave portal
    ("cube", False, "1x"),      # cube portal
    ("cube", False, "0.5x"),    # 0.5x speed portal
    ("cube", True, "0.5x"),     # blue orb flips gravity
    ("cube", False, "0.5x"),    # second blue orb flips back
    ("cube", False, "1x"),      # 1x speed portal before the end
]


def build() -> tuple[LevelIR, dict[str, tuple[int, int]]]:
    b = LevelBuilder()
    sections: dict[str, tuple[int, int]] = {}

    # --- A. Cube, 1x (easy band, v2 after the 2026-11-22 playtest). Each obstacle's timing window is in the
    # obstacle table (runs/m2_obstacle_table): single spike 238 ms; yellow pad clears two spikes right after it
    # with no input; double spike 142 ms; yellow orb at row 1 one block before a 3-block platform, one click,
    # 162 ms; pink pad clears one spike right after it with no input.
    sections["A cube 1x"] = (0, 46)
    b.add("spike", 10)
    b.add("yellow_pad", 16)
    b.fill("spike", (17, 18))
    b.fill("spike", (24, 25))
    b.add("yellow_orb", 31, 1)
    for c in range(33, 39):
        b.column("block", c, range(3))               # 3-block platform: too high to jump, the orb gets you up
    b.add("pink_pad", 42)
    b.add("spike", 43)

    # --- B. 2x speed, then the ship portal behind a funnel (ceiling at row 3).
    b.add("speed_2x", 48, 1)
    b.fill("block", range(52, 58), row=3)             # funnel: cube can't jump over the portal
    b.add("ship_portal", 56, 1)
    sections["B ship 2x->1x"] = (56, 116)
    b.fill("block", range(58, 116), row=7)            # ship corridor ceiling (rows 0-6 open)
    b.column("block", 70, (0, 1, 2))                  # floor pillar
    b.column("block", 82, (4, 5, 6))                  # hanging pillar
    b.add("speed_1x", 90, 3)                          # back to 1x inside the corridor (tall enough to hit)
    b.add("speed_1x", 90, 5)
    b.add("speed_1x", 90, 1)
    b.column("block", 98, (0, 1, 2))                  # floor pillar
    b.fill("block", range(108, 118), row=3)           # funnel down to rows 0-2 for the ball portal
    b.fill("block", range(108, 118), row=4)
    b.fill("block", range(108, 118), row=5)
    b.fill("block", range(108, 118), row=6)

    # --- C. Ball: floor = ground, ceiling at row 4. Flip up over a floor spike, back down under a ceiling spike.
    b.add("ball_portal", 116, 1)
    sections["C ball"] = (116, 150)
    b.fill("block", range(118, 150), row=4)
    b.fill("spike", (126, 127))                       # floor spikes: be on the ceiling here
    b.fill("spike", (138, 139), row=3, rotation=180)  # ceiling spikes: be on the floor here
    b.fill("block", range(146, 152), row=3)           # funnel: rows 0-2 for the UFO portal

    # --- D. UFO: open space up to a ceiling at row 8; hop over two pillars.
    b.add("ufo_portal", 150, 1)
    sections["D ufo"] = (150, 186)
    b.fill("block", range(152, 186), row=8)
    b.add("block", 160)                               # low pillar
    b.column("block", 171, (0, 1))                    # two-block pillar
    b.fill("block", range(180, 188), row=3)           # funnel: rows 0-2 for the wave portal
    b.fill("block", range(180, 188), row=4)
    b.fill("block", range(180, 188), row=5)
    b.fill("block", range(180, 188), row=6)
    b.fill("block", range(180, 188), row=7)

    # --- E. Wave: corridor rows 0-5 (ceiling at row 6), weave around a floor and a hanging block.
    b.add("wave_portal", 186, 1)
    sections["E wave"] = (186, 222)
    b.fill("block", range(188, 222), row=6)
    b.column("block", 196, (0, 1, 2))
    b.column("block", 206, (3, 4, 5))
    b.fill("block", range(216, 224), row=3)           # funnel: rows 0-2 for the cube portal
    b.fill("block", range(216, 224), row=4)
    b.fill("block", range(216, 224), row=5)

    # --- F. Cube again at 0.5x: blue orbs flip gravity up to a ceiling and back; then 1x and the end.
    b.add("cube_portal", 222, 1)
    sections["F cube 0.5x"] = (222, 272)
    b.add("speed_0_5x", 226, 1)
    b.fill("block", range(232, 252), row=4)           # ceiling to run on while upside down (cube rows 0-3 free)
    b.add("blue_orb", BLUE1_COL, 1)                   # on the running path: flips gravity up to the ceiling
    b.fill("spike", range(237, 250, 3))               # single floor spikes under the ceiling run
    b.add("blue_orb", BLUE2_COL, 3)                   # on the upside-down path: flips back down
    b.add("speed_1x", 258, 1)
    b.add("spike", 264)
    b.fill("block", range(270, 272), row=0)           # a last step, then the level ends
    return b.build(), sections


def main() -> int:
    level, sections = build()
    issues = check_level(level)
    for i in issues:
        print(i)
    if errors(issues):
        print("level has errors; not exporting")
        return 1

    limits = boundaries.load("easy")
    violations = boundaries.check_structure(level, limits)
    outcome = sim.search(level, time_limit=300)
    if outcome.verdict == "pass":
        violations += boundaries.check_timing(level, outcome.inputs, limits)
    for v in violations:
        print("BOUNDARY", v)
    trace = sim.replay(level, outcome.inputs, extra_ticks=0)
    route = [(m, u, s) for m, u, s, _ in trace.route()]
    route_ok = route == PLANNED_ROUTE
    print("search:", outcome.summary())
    print("route ok:", route_ok)
    if not route_ok:
        print("  planned:", PLANNED_ROUTE)
        print("  actual: ", route)
    for t in trace.transitions:
        print(f"  x={t.x:7.1f}  tick={t.tick:5d}  -> {t.mode}{' (upside down)' if t.upside_down else ''} {t.speed}")

    OUT.mkdir(parents=True, exist_ok=True)
    png = render_level(level, OUT / "gdmaker_m1_test.png", trace, scale=0.45,
                       title=f"{NAME}: {outcome.summary()} | route ok: {route_ok}")
    text = level.to_text()
    (OUT / "gdmaker_m1_test.txt").write_text(text, encoding="utf-8")
    ok = outcome.verdict == "pass" and route_ok and not trace.dead and not violations
    report = {
        "name": NAME,
        "objects": len(level.objects),
        "level_sha256": hashlib.sha256(text.encode()).hexdigest(),
        "sections_cols": sections,
        "issues": [str(i) for i in issues],
        "search": {k: v for k, v in vars(outcome).items() if k != "inputs"},
        "presses": sum(1 for a, b in zip([False] + outcome.inputs, outcome.inputs) if b and not a),
        "route_planned": PLANNED_ROUTE,
        "route_actual": route,
        "route_ok": route_ok,
        "easy_boundary_violations": [str(v) for v in violations],
        "transitions": [vars(t) for t in trace.transitions],
        "duration_s": round(trace.end.tick / 240.0, 2) if trace.end else None,
        "simulator_verdict_is_provisional": "2.2081 physics; pinned game is 2.2091 (docs/RESEARCH.md D-002)",
    }
    (OUT / "report.json").write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    if ok:
        write_gdlvl(level, OUT / "gdmaker_m1_test.gdlvl", name=NAME, song=SongRef())
        write_gdlvl(level, OUT / "gdmaker_m1_test_minimal.gdlvl", name=NAME + " (minimal)", song=SongRef(),
                    variant="minimal")
    write_manifest(OUT, "make_m1_test_level", config={"name": NAME, "planned_route": PLANNED_ROUTE},
                   extra={"simulator_engine": outcome.engine, "level_sha256": report["level_sha256"]})
    print("preview:", png)
    print("exported .gdlvl" if ok else "NOT exported: fix the level first")
    return 0 if ok else 2


if __name__ == "__main__":
    sys.exit(main())
