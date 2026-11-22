"""Thin bridge to gd-levelgen's simulator (GD 2.2081 classic-mode physics, 240 steps/s).

This is the M1 sanity-check layer: run a path search on a LevelIR, replay the found inputs and record the
player's path. M2 builds the real ``validate(level_ir) -> ValidationReport`` on top of it.

Decisions this follows (docs/RESEARCH.md D-005):
- **Wrap, don't fork.** gd-levelgen is imported from ``external/gd-levelgen`` at its pinned commit
  (``scripts/fetch_external.py``).
- **Engine:** the C++ core built by ``scripts/build_simcore.ps1`` (9–43x faster), else the Python engine.
  Both are tested bit-identical by gd-levelgen. Replays always use the Python engine (the reference).
- **Verdicts:** ``pass`` / ``fail`` / ``unknown``. The search keeps at most ``max_frontier`` states per
  tick; if it hit that cap or the time limit, a failure is *unknown*, not *fail*. [VERIFIED 2026-11-22: at
  the default cap of 256, passable levels were reported as failing]
- **Route check:** "passed" only means alive at the goal x. Callers must compare ``Trace.transitions``
  with the route they planned (portals hit, mode/gravity/speed sequence).

Physics status: 2.2081 constants, **provisional** for the pinned 2.2091 until in-game parity checks
pass (D-002). Nothing here can make a level "playable" on its own.
"""
from __future__ import annotations

import hashlib
import os
import sys
import time
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from gdmaker.ir.model import LevelIR
from gdmaker.ir.taxonomy import REPO_ROOT

EXTERNAL = REPO_ROOT / "external" / "gd-levelgen"
# Outside OneDrive on purpose: Smart App Control blocks the DLL when it is built inside the OneDrive-synced
# project folder, or copied anywhere (see scripts/build_simcore.ps1). [VERIFIED 2026-11-22]
SIMCORE_DIR = Path(os.environ.get("GDMAKER_SIMCORE_DIR")
                   or Path(os.environ.get("LOCALAPPDATA", Path.home())) / "gdmaker" / "simcore")
LEVEL_Y_OFFSET = 90.0      # world y = level y + 90 [VERIFIED gd-levelgen sim/level.py:35]
GOAL_MARGIN = 120.0        # search goal = right-most object + 4 blocks

# Internal player speed -> speed name [VERIFIED gd-levelgen sim/level.py:33, gdgen/music.py PORTAL_SPEED]
_SPEED_NAMES = {0.7: "0.5x", 0.9: "1x", 1.1: "2x", 1.3: "3x", 1.6: "4x"}


class SimulatorUnavailable(RuntimeError):
    pass


@lru_cache(maxsize=1)
def _gdgen():
    """Import gd-levelgen's simulator modules from the external clone."""
    if not (EXTERNAL / "gdgen" / "sim").is_dir():
        raise SimulatorUnavailable(f"{EXTERNAL} is missing; run: .venv\\Scripts\\python.exe scripts\\fetch_external.py")
    if str(EXTERNAL) not in sys.path:
        sys.path.insert(0, str(EXTERNAL))
    dll = simcore_dll()
    if dll is not None and "GDGEN_SIM_LIB" not in os.environ:
        os.environ["GDGEN_SIM_LIB"] = str(dll)
    from gdgen.sim import collide, fast, level, search  # noqa: E402

    return collide, fast, level, search


def simcore_dll() -> Path | None:
    """The MSVC-built core matching the clone's gdsim.cpp, if it has been built."""
    src = EXTERNAL / "gdgen" / "sim" / "core" / "gdsim.cpp"
    if not src.exists():
        return None
    sha = hashlib.sha1(src.read_bytes()).hexdigest()[:12]
    dll = SIMCORE_DIR / f"gdsim_{sha}.dll"
    return dll if dll.exists() else None


def engine_available(engine: str) -> bool:
    collide, fast, _, _ = _gdgen()
    return True if engine == "python" else fast.available()


def speed_name(internal: float) -> str:
    return _SPEED_NAMES.get(round(internal, 2), f"?{internal}")


@dataclass
class SearchOutcome:
    verdict: str                 # "pass", "fail" or "unknown"
    passed: bool
    max_x: float
    goal_x: float
    ticks: int
    inputs: list[bool]           # hold flag per 1/240 s tick of the best path
    frontier_peak: int
    max_frontier: int
    timed_out: bool
    seconds: float
    engine: str
    unsupported: dict[str, float] = field(default_factory=dict)

    @property
    def pruned(self) -> bool:
        return self.frontier_peak >= self.max_frontier

    def summary(self) -> str:
        return (f"{self.verdict} (engine {self.engine}, max_x {self.max_x:.0f}/{self.goal_x:.0f}, "
                f"frontier peak {self.frontier_peak}/{self.max_frontier}, {self.seconds:.1f} s)")


@dataclass(frozen=True)
class TracePoint:
    tick: int
    x: float
    y: float                     # level coordinates (centre of the player)
    mode: str
    upside_down: bool
    speed: str
    mini: bool
    held: bool


@dataclass
class Trace:
    points: list[TracePoint]
    transitions: list[TracePoint]   # first point after each change of (mode, upside_down, speed, mini)
    dead: bool
    death_x: float | None
    death_cause: str | None = None          # "object", "squished" or "out-of-bounds"
    death_object: int | None = None         # index into LevelIR.objects of the object that killed the player

    @property
    def end(self) -> TracePoint | None:
        return self.points[-1] if self.points else None

    def route(self) -> list[tuple[str, bool, str, bool]]:
        """The sequence of (mode, upside_down, speed, mini) states the player went through."""
        start = self.points[0] if self.points else None
        seq = [] if start is None else [(start.mode, start.upside_down, start.speed, start.mini)]
        seq += [(p.mode, p.upside_down, p.speed, p.mini) for p in self.transitions]
        return seq


def _build(level: LevelIR):
    _, _, lvl, _ = _gdgen()
    header, objects = level.sim_input()
    return lvl.build_level(header, objects)


def search(level: LevelIR, goal_x: float | None = None, max_frontier: int = 4000,
           time_limit: float = 120.0, engine: str = "auto", input_period: int = 1) -> SearchOutcome:
    """Breadth-first search for an input sequence that keeps the player alive up to ``goal_x``.

    ``input_period``: the input may only change every N ticks (1 = every 1/240 s). Larger values model a
    player who can't act with frame precision (gdmaker.playability.coarse_control).
    """
    collide, fast, _, search_mod = _gdgen()
    if engine == "auto":
        engine = "cpp" if fast.available() else "python"
    built = _build(level)
    goal = goal_x if goal_x is not None else level.length_x + GOAL_MARGIN
    max_ticks = int(goal / (0.7 * 5.98 * 0.25)) + 240   # slowest speed's x per tick + 1 s [gd-levelgen evaluate.py]
    t0 = time.perf_counter()
    if engine == "cpp":
        sim = fast.FastSimulator(built)
        res = sim.find_path(goal_x=goal, max_ticks=max_ticks, input_period=input_period, max_frontier=max_frontier,
                            time_limit=time_limit, bucket=True)
    elif engine == "python":
        sim = collide.Simulator(built)
        res = search_mod.find_path(sim.initial_state(), sim.step, goal_x=goal, max_ticks=max_ticks,
                                   input_period=input_period, max_frontier=max_frontier, key=sim.key,
                                   time_limit=time_limit, bucket=sim.bucket)
    else:
        raise ValueError(f"unknown engine {engine!r}")
    dt = time.perf_counter() - t0
    timed_out = (not res.passed) and dt >= time_limit
    if res.passed:
        verdict = "pass"
    elif timed_out or res.frontier_peak >= max_frontier:
        verdict = "unknown"
    else:
        verdict = "fail"
    return SearchOutcome(verdict=verdict, passed=res.passed, max_x=res.max_x, goal_x=goal, ticks=res.ticks,
                         inputs=list(res.inputs), frontier_peak=res.frontier_peak, max_frontier=max_frontier,
                         timed_out=timed_out, seconds=dt, engine=engine, unsupported=dict(sim.unsupported))


def replay(level: LevelIR, inputs: list[bool], extra_ticks: int = 0) -> Trace:
    """Run ``inputs`` (one hold flag per tick) on the Python engine and record the path."""
    collide, _, _, _ = _gdgen()
    built = _build(level)
    sim = collide.Simulator(built)
    p = sim.initial_state()

    def point(tick: int, held: bool) -> TracePoint:
        return TracePoint(tick, p.x, p.y - LEVEL_Y_OFFSET, p.mode, p.upside_down, speed_name(p.speed), p.mini, held)

    points = [point(0, False)]
    transitions: list[TracePoint] = []
    state = (p.mode, p.upside_down, p.speed, p.mini)
    holds = list(inputs) + [False] * extra_ticks
    for t, hold in enumerate(holds, start=1):
        p = sim.step(p, hold)
        if p.dead:
            # killer: physics-object index; -2 squished, -3 out of bounds [VERIFIED gd-levelgen sim/physics.py:83].
            # PhysObject.source is the index in the object list given to build_level, i.e. LevelIR.objects order.
            cause, obj = "object", None
            if p.killer >= 0:
                obj = getattr(built.objects[p.killer], "source", None)
            else:
                cause = {-2: "squished", -3: "out-of-bounds"}.get(p.killer, "unknown")
            return Trace(points, transitions, dead=True, death_x=p.x, death_cause=cause, death_object=obj)
        tp = point(t, hold)
        points.append(tp)
        now = (p.mode, p.upside_down, p.speed, p.mini)
        if now != state:
            transitions.append(tp)
            state = now
    return Trace(points, transitions, dead=False, death_x=None)
