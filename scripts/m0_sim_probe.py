"""M0 research probe: run gd-levelgen's physics simulator on tiny hand-built levels.

What it does
------------
Builds six small test levels by hand (our own content), saves each one as a raw level string in
tests/fixtures/levels/m0_<name>.txt, and asks gd-levelgen's path search whether a player can finish it.
For every level it reports: a verdict (pass / fail / unknown when the search was pruned or timed out), the
furthest x reached, the button presses found, the wall-clock time, how many physics steps per second the
pure-Python simulator managed, and the route the found path took (mode / gravity / speed changes, checked
against the intended end state). It also measures the cube jump (height, air time, distance) at every speed,
which the music planner will need later.

Why
---
M0 has to decide whether we reuse gd-levelgen's simulator as our playability validator. This probe checks
that it runs on the developer's Windows machine, with the Python reference engine and optionally with the
C++ core loaded from a prebuilt DLL, and how fast each is. It is a research probe, not product code.

Where the facts come from
-------------------------
* gd-levelgen (MIT, kholkink/gd-levelgen, commit 9496709), read-only clone in external/gd-levelgen:
  - gdgen/levelstring.py: raw level text = "header;obj;obj;...", object = "key,value,..." (key 1 id, 2 x, 3 y).
  - gdgen/sim/level.py: build_level(); header kA2 = start mode, kA3 = mini, kA4 = speed, kA8 = dual,
    kA11 = upside down; level-string y is relative to the floor (ground-row objects at y = 15).
  - gdgen/sim/collide.py: Simulator (Python reference), Simulator.key / Simulator.bucket for the search.
  - gdgen/sim/search.py: find_path() breadth-first search over hold/release per tick.
* Object IDs used below are from gdgen/data/objects_2.2081.json (type in brackets):
  1 block [Solid], 8 spike [Hazard], 36 yellow orb [YellowJumpRing], 10 blue gravity portal
  [NormalGravityPortal], 11 yellow gravity portal [InverseGravityPortal], 12 cube portal [CubePortal],
  13 ship portal [ShipPortal], 201 / 202 speed portals 1x / 2x (gdgen/objects.py SPEED_PORTAL_IDS).

Run (from the gd-maker folder, with the project venv):
    .venv\\Scripts\\python.exe scripts\\m0_sim_probe.py
    .venv\\Scripts\\python.exe scripts\\m0_sim_probe.py --no-write      # don't rewrite the fixtures
    .venv\\Scripts\\python.exe scripts\\m0_sim_probe.py --frontiers 256 4000 100000
    set GDGEN_SIM_LIB=<path to an MSVC-built gdsim DLL>  then  ... --engines python cpp
(See docs/research/gd-levelgen.md for how the DLL was built with MSVC. Results go to runs/m0_sim_probe/.)
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import subprocess
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True          # never drop __pycache__ into the read-only reference clone

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_LEVELGEN = ROOT / "external" / "gd-levelgen"
FIXTURE_DIR = ROOT / "tests" / "fixtures" / "levels"
RUN_DIR = ROOT / "runs" / "m0_sim_probe"

# Object IDs (see the module docstring for where each one comes from).
BLOCK, SPIKE, YELLOW_ORB = 1, 8, 36
GRAVITY_NORMAL, GRAVITY_INVERSE = 10, 11
CUBE_PORTAL, SHIP_PORTAL = 12, 13
SPEED_1X, SPEED_2X = 201, 202

# kA4 values -> speed name, from gdgen/sim/level.py HEADER_SPEEDS ([0.9, 0.7, 1.1, 1.3, 1.6]) and
# gdgen/music.py PORTAL_SPEED ({0.5: 0.7, 1.0: 0.9, 2.0: 1.1, 3.0: 1.3, 4.0: 1.6}).
KA4_NAMES = {0: "1x", 1: "0.5x", 2: "2x", 3: "3x", 4: "4x"}


def obj(object_id: int, col: int, row: int = 0, **extra) -> dict[str, str]:
    """One object at grid column `col` and row `row` (cell centres at 15 + 30 * n, as in level strings)."""
    o = {"1": str(object_id), "2": str(15 + 30 * col), "3": str(15 + 30 * row)}
    o.update({k: str(v) for k, v in extra.items()})
    return o


def header(mode: int = 0, speed: int = 0) -> dict[str, str]:
    """Minimal gameplay header: start mode (kA2), mini (kA3), speed (kA4), dual (kA8), upside down (kA11).

    These are exactly the start-state keys gdgen/sim/level.py reads. A level the game opens may need more
    header keys (colours etc.); that is M1 work, so this header is for the simulator only.
    """
    return {"kA2": str(mode), "kA3": "0", "kA4": str(speed), "kA8": "0", "kA11": "0"}


def col_x(col: int) -> float:
    return 15.0 + 30.0 * col


def build_levels() -> list[dict]:
    """The probe levels: name, what we expect, header, objects and the x the player must reach."""
    levels = []

    # (a) Flat cube run with a single spike: one jump clears it.
    levels.append(dict(name="flat_spike", expect="pass", header=header(),
                       objects=[obj(SPIKE, 12)], goal_col=20,
                       note="cube, 1x, one spike at column 12"))

    # (b) A 3-block wall (90 units). A cube jump peaks around 65 units, so it cannot get over or onto it.
    levels.append(dict(name="tall_wall", expect="fail", header=header(),
                       objects=[obj(BLOCK, 12, r) for r in range(3)], goal_col=20,
                       note="cube, 1x, a 1-wide wall of 3 blocks at column 12"))

    # (c) A run of 7 spikes: too long for a plain jump, so the yellow orb above it is needed.
    # (Eight spikes were not passable with one yellow orb at columns 13-16, rows 1-3, in a probe run.)
    spikes = [obj(SPIKE, c) for c in range(12, 19)]
    levels.append(dict(name="orb_spike_pit", expect="pass", header=header(),
                       objects=spikes + [obj(YELLOW_ORB, 15, 2)], goal_col=26,
                       note="cube, 1x, spikes at columns 12-18, yellow orb at column 15 row 2"))
    levels.append(dict(name="orb_spike_pit_control", expect="fail", header=header(), objects=list(spikes),
                       goal_col=26, fixture=False,
                       note="control: the same spikes without the orb (not saved as a fixture)"))

    # (d) Ship section: ship portal, a 5-block-high tunnel under a block ceiling with a floor pillar,
    # a hanging pillar and another floor pillar, then a low ceiling (rows 3-4) that forces the ship down
    # through the cube portal. (Without that funnel the search flew over the cube portal and "passed" as a ship.)
    ship = [obj(SHIP_PORTAL, 8, 1)]
    ship += [obj(BLOCK, c, 5) for c in range(10, 49)]                  # ceiling: row 5
    ship += [obj(BLOCK, 20, r) for r in (0, 1)]                        # floor pillar
    ship += [obj(BLOCK, 30, r) for r in (3, 4)]                        # hanging pillar
    ship += [obj(BLOCK, 40, r) for r in (0, 1)]                        # floor pillar
    ship += [obj(BLOCK, c, r) for c in range(49, 54) for r in (3, 4)]  # low ceiling over the cube portal
    ship += [obj(CUBE_PORTAL, 52, 1)]
    levels.append(dict(name="ship_tunnel", expect="pass", header=header(), objects=ship, goal_col=58,
                       expect_end={"mode": "cube", "upside_down": False, "speed": 0.9},
                       note="cube -> ship portal (col 8) -> tunnel under a ceiling at row 5 with pillars at "
                            "cols 20 (floor), 30 (ceiling), 40 (floor) -> low ceiling rows 3-4 at cols 49-53 "
                            "-> cube portal (col 52)"))

    # (e) Speed and gravity: 2x speed portal, yellow gravity portal up to a block ceiling, a hanging spike
    # to jump (downwards) while upside down, blue gravity portal back down, 1x speed portal. The blue portal
    # sits at row 2 so that a downward jump cannot pass under it (at row 3 the search jumped under it and
    # then "passed" by flying up into the sky after the ceiling ended).
    grav = [obj(SPEED_2X, 6, 1), obj(GRAVITY_INVERSE, 15, 1)]
    grav += [obj(BLOCK, c, 4) for c in range(14, 46)]                  # ceiling: row 4
    grav += [obj(SPIKE, 26, 3, **{"6": 180})]                          # spike hanging from the ceiling
    grav += [obj(GRAVITY_NORMAL, 40, 2), obj(SPEED_1X, 50, 1)]
    levels.append(dict(name="gravity_speed", expect="pass", header=header(), objects=grav, goal_col=56,
                       expect_end={"mode": "cube", "upside_down": False, "speed": 0.9},
                       note="2x speed portal (col 6), inverse gravity portal (col 15), ceiling at row 4, "
                            "hanging spike (col 26, rotated 180), normal gravity portal (col 40 row 2), "
                            "1x portal (col 50)"))

    # (f) Deliberately impossible: six spikes in a row at 1x (gd-levelgen's own test says five already are).
    levels.append(dict(name="impossible_spikes", expect="fail", header=header(),
                       objects=[obj(SPIKE, c) for c in range(12, 18)], goal_col=24,
                       note="cube, 1x, six spikes in a row at columns 12-17"))
    return levels


def press_intervals(inputs: list[bool]) -> list[tuple[int, int]]:
    """[(first held tick, first released tick), ...] from a per-tick hold list."""
    out, start = [], None
    for t, h in enumerate(inputs):
        if h and start is None:
            start = t
        elif not h and start is not None:
            out.append((start, t))
            start = None
    if start is not None:
        out.append((start, len(inputs)))
    return out


def run_level(gl, spec: dict, max_frontier: int, time_limit: float, engine: str = "python") -> dict:
    """Path search on one level; replays the found inputs on the Python simulator as a check.

    engine "python" uses gdgen/sim/collide.py + search.py; "cpp" uses gdgen/sim/fast.py FastSimulator, whose
    library comes from $GDGEN_SIM_LIB (a prebuilt DLL) because gd-levelgen's own build step needs g++.
    The search keeps at most `max_frontier` states per tick. When the frontier peak reaches that cap, states
    were pruned and a "fail" may be a false negative ("pruned" in the result).
    """
    text = gl["serialize_level"](spec["header"], spec["objects"])
    hdr, objects = gl["parse_level"](text)               # round trip through the codec, like real input
    level = gl["build_level"](hdr, objects)
    goal = col_x(spec["goal_col"])
    max_ticks = int(goal / (0.7 * 5.98 * 0.25)) + 240     # same budget rule as gdgen/evaluate.py simulate()

    steps = None
    if engine == "cpp":
        sim = gl["FastSimulator"](level)
        t0 = time.perf_counter()
        res = sim.find_path(goal_x=goal, max_ticks=max_ticks, input_period=1, max_frontier=max_frontier,
                            time_limit=time_limit, bucket=True)
        dt = time.perf_counter() - t0
    else:
        sim = gl["Simulator"](level)
        steps = 0
        raw_step = sim.step

        def counted_step(state, hold):
            nonlocal steps
            steps += 1
            return raw_step(state, hold)

        t0 = time.perf_counter()
        res = gl["find_path"](sim.initial_state(), counted_step, goal_x=goal, max_ticks=max_ticks, input_period=1,
                              max_frontier=max_frontier, key=sim.key, time_limit=time_limit, bucket=sim.bucket)
        dt = time.perf_counter() - t0

    # Replay the best input sequence on a fresh Python simulator: a found path must survive on its own.
    # Also record where mode, gravity and speed change, so we can see whether the path went through the
    # portals we meant it to (the search only checks "alive at goal x", not "took the intended route").
    replay = gl["Simulator"](gl["build_level"](hdr, objects))
    p = replay.initial_state()
    state = (p.mode, p.upside_down, p.speed)
    transitions = []
    for hold in res.inputs:
        p = replay.step(p, hold)
        if p.dead:
            break
        if (p.mode, p.upside_down, p.speed) != state:
            state = (p.mode, p.upside_down, p.speed)
            transitions.append({"x": round(p.x, 1), "mode": p.mode, "upside_down": p.upside_down, "speed": p.speed})
    intervals = press_intervals(res.inputs)
    want = spec.get("expect_end")
    end_ok = None if want is None else all(getattr(p, k) == v for k, v in want.items())
    timed_out = (not res.passed) and dt >= time_limit
    return {
        "name": spec["name"], "engine": engine, "expect": spec["expect"], "note": spec["note"],
        "objects": len(objects), "goal_x": goal,
        "passed": res.passed, "max_x": round(res.max_x, 2), "ticks": res.ticks,
        "presses": len(intervals),
        "press_ticks": intervals,
        "replay_dead": p.dead, "replay_x": round(p.x, 2), "replay_mode": p.mode,
        "replay_upside_down": p.upside_down, "replay_speed": p.speed, "transitions": transitions,
        "end_state_ok": end_ok,
        "max_frontier": max_frontier, "frontier_peak": res.frontier_peak,
        "pruned": res.frontier_peak >= max_frontier, "timed_out": timed_out,
        # verdict: a fail is only trusted when the search was neither pruned nor stopped by the time limit
        "verdict": "pass" if res.passed else ("unknown" if timed_out or res.frontier_peak >= max_frontier
                                              else "fail"),
        "steps": steps, "seconds": round(dt, 3),
        "steps_per_s": round(steps / dt) if steps is not None and dt > 0 else None,
        "unsupported": dict(sim.unsupported),
        "matches_expectation": res.passed == (spec["expect"] == "pass") and end_ok is not False,
        "_text": text,
    }


def straight_run_speed(gl, n_ticks: int = 20000) -> dict:
    """Raw step rate of one trajectory (no search): idle cube on a long flat level with sparse blocks."""
    objects = [obj(BLOCK, c, 6) for c in range(0, 4000, 20)]          # sparse, out of the player's way
    sim = gl["Simulator"](gl["build_level"](header(), objects))
    p = sim.initial_state()
    t0 = time.perf_counter()
    for _ in range(n_ticks):
        p = sim.step(p, False)
    dt = time.perf_counter() - t0
    return {"ticks": n_ticks, "seconds": round(dt, 3), "ticks_per_s": round(n_ticks / dt),
            "x_end": round(p.x, 2), "dead": p.dead, "game_seconds": n_ticks / 240}


def jump_calibration(gl) -> list[dict]:
    """One tap jump on flat ground at every start speed: apex height, air time and distance (Python sim)."""
    out = []
    for ka4, name in KA4_NAMES.items():
        sim = gl["Simulator"](gl["build_level"](header(speed=ka4), [obj(BLOCK, 3000, 8)]))
        p = sim.initial_state()
        for _ in range(30):                     # the player spawns at y = 105 in the air; let it land
            p = sim.step(p, False)
        assert p.on_ground, "player should be on the ground before the jump"
        y0, x0, tick0 = p.y, p.x, p.tick
        p = sim.step(p, True)                   # one-tick tap
        apex, air = p.y, 1
        while True:
            p = sim.step(p, False)
            apex = max(apex, p.y)
            air += 1
            if p.on_ground or air > 2000:
                break
        dx = p.x - x0
        out.append({"speed": name, "kA4": ka4, "m_playerSpeed": p.speed,
                    "apex_units": round(apex - y0, 3), "air_ticks": air, "air_seconds": round(air / 240, 4),
                    "jump_length_units": round(dx, 2), "jump_length_blocks": round(dx / 30, 2),
                    "x_units_per_s": round(dx / air * 240, 3)})
    return out


def levelgen_commit(path: Path) -> str:
    try:
        return subprocess.run(["git", "-C", str(path), "rev-parse", "HEAD"], capture_output=True, text=True,
                              check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--levelgen", type=Path, default=DEFAULT_LEVELGEN, help="gd-levelgen clone (read-only)")
    ap.add_argument("--frontiers", type=int, nargs="+", default=[256, 4000],
                    help="search frontier caps to try (256 = README example, 4000 = search.find_path default)")
    ap.add_argument("--time-limit", type=float, default=120.0, help="seconds per level search")
    ap.add_argument("--no-write", action="store_true", help="don't (re)write the fixture files")
    ap.add_argument("--engines", nargs="+", choices=["python", "cpp"], default=["python"],
                    help="cpp needs $GDGEN_SIM_LIB pointing at a prebuilt simulator-core DLL")
    args = ap.parse_args()

    # If gd-levelgen ever finds a compiler it builds its core into GDGEN_SIM_BUILD; keep that out of the clone.
    os.environ.setdefault("GDGEN_SIM_BUILD", str(RUN_DIR / "simcore_build"))
    sys.path.insert(0, str(args.levelgen.resolve()))
    from gdgen.levelstring import encode_level_string, parse_level, serialize_level
    from gdgen.sim import fast
    from gdgen.sim.collide import Simulator
    from gdgen.sim.level import build_level
    from gdgen.sim.search import find_path
    gl = dict(serialize_level=serialize_level, parse_level=parse_level, build_level=build_level,
              Simulator=Simulator, find_path=find_path, FastSimulator=fast.FastSimulator)

    cpp_ok = fast.available()
    print(f"python {platform.python_version()} on {platform.platform()}")
    print(f"gd-levelgen {levelgen_commit(args.levelgen)}; C++ core available: {cpp_ok} "
          f"(GDGEN_SIM_LIB={os.environ.get('GDGEN_SIM_LIB', '')!r})")
    engines = [e for e in args.engines if e == "python" or cpp_ok]
    if engines != args.engines:
        print("skipping engine cpp: no simulator-core library (set GDGEN_SIM_LIB)")

    results = []
    for spec in build_levels():
        for engine in engines:
            for cap in args.frontiers:
                r = run_level(gl, spec, cap, args.time_limit, engine)
                results.append(r)
                r["encoded_len"] = len(encode_level_string(r["_text"]))
                print(f"{r['name']:<22} {engine:<6} cap={cap:<6} expect={r['expect']:<4} "
                      f"verdict={r['verdict']:<7} max_x={r['max_x']:>8} goal={r['goal_x']:>6} "
                      f"presses={r['presses']:>3} replay_dead={r['replay_dead']!s:<5} "
                      f"end_ok={r['end_state_ok']!s:<5} t={r['seconds']:>7}s steps={r['steps']!s:>7} "
                      f"steps/s={r['steps_per_s']} peak={r['frontier_peak']} ok={r['matches_expectation']}")
                if r["transitions"]:
                    print("    route: " + " -> ".join(
                        f"x={t['x']} {t['mode']}{' (upside down)' if t['upside_down'] else ''} speed {t['speed']}"
                        for t in r["transitions"]))
        if spec.get("fixture", True) and not args.no_write:
            FIXTURE_DIR.mkdir(parents=True, exist_ok=True)
            (FIXTURE_DIR / f"m0_{spec['name']}.txt").write_text(results[-1]["_text"] + "\n", encoding="utf-8")

    speed = straight_run_speed(gl)
    print(f"straight run: {speed}")
    jumps = jump_calibration(gl)
    for j in jumps:
        print(f"jump {j}")

    RUN_DIR.mkdir(parents=True, exist_ok=True)
    manifest = {
        "script": "scripts/m0_sim_probe.py", "time": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "python": platform.python_version(), "platform": platform.platform(),
        "gd_levelgen_commit": levelgen_commit(args.levelgen), "cpp_core_available": cpp_ok,
        "gdgen_sim_lib": os.environ.get("GDGEN_SIM_LIB"),
        "engines": engines, "search": {"input_period": 1, "frontiers": args.frontiers,
                                       "time_limit_s": args.time_limit},
        "levels": [{k: v for k, v in r.items() if not k.startswith("_")} for r in results],
        "straight_run": speed, "jumps": jumps,
    }
    (RUN_DIR / "results.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"wrote {RUN_DIR / 'results.json'}")
    # Success = at the largest frontier cap, no level contradicts its expectation. A pass with the wrong end
    # state is a contradiction; an "unknown" verdict (pruned or timed-out fail) is reported but not counted.
    top = max(args.frontiers)
    bad = [r for r in results if r["max_frontier"] == top and r["verdict"] != "unknown"
           and not r["matches_expectation"]]
    for r in bad:
        print(f"MISMATCH: {r['name']} ({r['engine']}, cap {top}): verdict {r['verdict']}, "
              f"end state ok: {r['end_state_ok']}")
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
