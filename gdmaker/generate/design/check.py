"""Can a stretch of designed cube terrain be cleared comfortably from a standing spot? (design generator, D-025)

The design generator draws a phrase first and asks the simulator afterwards, so every phrase is checked here:

1. The terrain from ``x_stand`` on is put in a small level; the player starts standing at ``x_stand`` on ``row``
   (``built.spawn_y``, as ``trajectory.calibrate`` does; standing on a floor has no memory, so the start is exact).
2. The simulator's search looks for any way to ``goal_x``.
3. ``playability.comfortable`` re-times that way and measures every required tap; each must tolerate
   ``min_window_ms`` (band ``sm``: 70 ms).
4. The re-timed presses are played once more; the player must reach the goal alive and, if ``goal_row`` is given,
   standing on that row (the next phrase starts there).

Coordinates in and out are level coordinates.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace

from gdmaker.generate.templates import GRID
from gdmaker.ir.model import LevelIR, LevelObject, default_header_extra, new_level_settings

LEVEL_Y_OFFSET = 90.0      # simulator world y = level y + 90 [VERIFIED gd-levelgen sim/level.py:35; trajectory.calibrate]
LEFT_KEEP = GRID * 2       # objects this far left of the start are kept (the floor under the player)


@dataclass
class Check:
    ok: bool
    why: str
    presses_x: list[float] = field(default_factory=list)     # required presses, level x
    windows_ms: list[float] = field(default_factory=list)
    end_row: int | None = None
    bad_x: float | None = None                                # where it failed, level x (None if not known)

    @property
    def min_window_ms(self) -> float | None:
        return min(self.windows_ms) if self.windows_ms else None


def check(objects: list[LevelObject], x_stand: float, row: int, goal_x: float, goal_row: int | None = None,
          speed: str = "1x", min_window_ms: float = 70.0, time_limit: float = 30.0) -> Check:
    from gdmaker import playability, sim

    shift = -x_stand
    objs = [replace(o, x=o.x + shift) for o in objects if x_stand - LEFT_KEEP <= o.x <= goal_x + GRID * 3]
    level = LevelIR(settings=new_level_settings(start_speed=speed), objects=objs, header_extra=default_header_extra())
    built = sim._build(level)
    built.spawn_y = GRID * row + GRID / 2 + LEVEL_Y_OFFSET
    goal = goal_x + shift
    _, fast, _, _ = sim._gdgen()
    if not fast.available():
        raise RuntimeError("the design generator needs the C++ simulator core (scripts/build_simcore.ps1)")
    fs = fast.FastSimulator(built)
    res = fs.find_path(goal_x=goal, max_ticks=int(goal / 1.0) + 480, input_period=1, max_frontier=4000,
                       time_limit=time_limit, bucket=True)
    if not res.passed:
        return Check(False, "no way through", bad_x=res.max_x - shift)
    com = playability.comfortable(level, list(res.inputs), goal_x=goal, built=built)
    if com is None:
        return Check(False, "no comfortable timing", bad_x=None)
    inputs, report, replays = com
    req = report.required()
    xs = [p.x - shift for p in req]
    ws = [p.window_ms for p in req]
    for p in req:
        if p.window_ms < min_window_ms:
            return Check(False, f"a press tolerates only {p.window_ms:.0f} ms", xs, ws, bad_x=p.x - shift)
    if not replays:
        return Check(False, "re-timed presses do not replay", xs, ws)
    # play the re-timed presses again: alive at the goal, and on which row
    eng = playability._Engine(level, "auto", built=built)
    s = eng.initial()
    end_row = None
    for k in range(len(inputs) + 2400):
        x, dead, _ = eng.info(s)
        if dead:
            return Check(False, "dies on replay", xs, ws, bad_x=x - shift)
        if x >= goal:
            v = eng._view(s) if getattr(eng, "_view", None) else None
            y = (v["y"] if v is not None else s.y) - LEVEL_Y_OFFSET
            on_ground = bool(v["on_ground"]) if v is not None and "on_ground" in v else True
            end_row = int(round((y - GRID / 2) / GRID))
            if goal_row is not None and (end_row != goal_row or not on_ground):
                return Check(False, f"ends on row {end_row}, not {goal_row}", xs, ws, end_row, bad_x=goal_x)
            break
        s = eng.step(s, k < len(inputs) and inputs[k])
    return Check(True, "ok", xs, ws, end_row)
