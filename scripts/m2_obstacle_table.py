"""Timing windows of single cube obstacles, measured exactly in the simulator, per speed.

Why: real-level timing data is noisy (search artefacts, simulator mismatches), but the physics of one obstacle
in isolation is exact. This table says, for example, how many milliseconds of error a triple spike at 1x
tolerates, or how many spikes a yellow pad clears with no input. The playability boundaries
(configs/playability_easy.json) and the generator's templates are built on it.

Each template sits after an 8-block run-up on flat ground; the goal is 10 empty blocks after it. Orbs sit at
row 1, one block before the spikes, where a running cube passes through them (one click), as easy levels do. Result per template and speed:
- verdict of the path search (pass / fail / unknown);
- required inputs and the narrowest window among them (gdmaker.playability, widest-range method);
- "auto" when no input is needed at all.
Physics: gd-levelgen 2.2081 (provisional for 2.2091, D-002). The yellow-pad rows agree with the M1 playtest.

Usage:  .venv\\Scripts\\python.exe scripts\\m2_obstacle_table.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from gdmaker import playability, sim  # noqa: E402
from gdmaker.ir import LevelBuilder, new_level_settings  # noqa: E402
from gdmaker.manifest import new_run_dir, write_manifest  # noqa: E402

SPEEDS = ["0.5x", "1x", "2x", "3x"]
START = 8


def spikes(n):
    def f(b):
        b.fill("spike", range(START, START + n))
        return START + n
    return f, f"{n} spike{'s' if n > 1 else ''}"


def pad_spikes(pad, n, gap):
    def f(b):
        b.add(pad, START)
        b.fill("spike", range(START + gap, START + gap + n))
        return START + gap + n
    return f, f"{pad} + {n} spikes ({gap} blocks after)"


def orb_spikes(orb, n, col_off, row):
    def f(b):
        b.fill("spike", range(START, START + n))
        b.add(orb, START + col_off, row)
        return START + n
    return f, f"{orb} (col +{col_off}, row {row}) over {n} spikes"


def step_up(h):
    def f(b):
        for c in range(START, START + 12):
            b.column("block", c, range(h))
        return START + 12
    return f, f"step up {h} block{'s' if h > 1 else ''}"


TEMPLATES = (
    [spikes(n) for n in (1, 2, 3, 4)]
    + [pad_spikes("yellow_pad", n, g) for n in (1, 2, 3, 4) for g in (1, 2, 3)]
    + [pad_spikes("pink_pad", n, g) for n in (1, 2) for g in (1, 2)]
    + [orb_spikes("yellow_orb", n, -1, 1) for n in (3, 4, 5, 6, 7, 8)]          # orb on the running path: one click
    + [orb_spikes("pink_orb", n, -1, 1) for n in (3, 4)]
    + [step_up(h) for h in (1, 2)]
)


def measure(template, speed: str) -> dict:
    build, name = template
    b = LevelBuilder(new_level_settings(start_speed=speed))
    end = build(b)
    level = b.build()
    out = sim.search(level, goal_x=30.0 * (end + 10), time_limit=60)     # goal: 10 empty blocks after the obstacle
    row = {"template": name, "speed": speed, "verdict": out.verdict}
    if out.verdict == "pass":
        rep = playability.timing_windows(level, out.inputs)
        req = rep.required()
        row["required_inputs"] = len(req)
        row["min_window_ms"] = round(min((p.window_ms for p in req), default=0.0))
        row["auto"] = not req
    return row


def main() -> int:
    rows = [measure(t, s) for t in TEMPLATES for s in SPEEDS]
    run = new_run_dir("m2_obstacle_table")
    run.mkdir(parents=True, exist_ok=True)
    (run / "table.json").write_text(json.dumps(rows, indent=1), encoding="utf-8")
    write_manifest(run, "m2_obstacle_table", config={"speeds": SPEEDS, "templates": [t[1] for t in TEMPLATES]})
    by = {}
    for r in rows:
        cell = r["verdict"] if r["verdict"] != "pass" else ("auto" if r.get("auto") else f"{r['min_window_ms']} ms")
        by.setdefault(r["template"], {})[r["speed"]] = cell
    print("| obstacle | " + " | ".join(SPEEDS) + " |")
    print("|---|" + "---|" * len(SPEEDS))
    for name, cells in by.items():
        print(f"| {name} | " + " | ".join(cells[s] for s in SPEEDS) + " |")
    print("run:", run)
    return 0


if __name__ == "__main__":
    sys.exit(main())
