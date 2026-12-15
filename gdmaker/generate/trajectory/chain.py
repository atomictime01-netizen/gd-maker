"""Measure the press windows of a chain of motifs in the simulator, for the song's own hit times (slice 1).

Slice 0 placed one motif per hit and only when the player was standing again before the next window opened
(rest to rest), so a window measured once (``calibrate.py``) held anywhere. Hits closer than about 0.65 s at 1x
cannot work like that: the next press comes while the player is still in the air or has just landed, and its window
depends on where the previous jump landed (developer note 3, 2026-12-15). Here a chain is measured as it stands:

1. The terrain from a place where the player is known to stand (before the chain's first motif) to past the last
   motif is built as a small level, with a long exit floor, and the player is spawned standing there
   (``built.spawn_y``, as in calibration). Standing on a floor has no memory, so this start is exact.
2. Press k's window: presses 1..k-1 at their window centres, presses k+1.. on their hits (the player presses on the
   beat), and press k tried at every tick (one tick each). A press works when the run ends alive, in cube mode,
   standing on the exit row ``EXIT_RUN`` into the exit floor. The window is the longest run of working ticks.

No BPM table is baked in: every chain is measured for the hit times it serves. All x are level x; ticks are 1/240 s.
"""
from __future__ import annotations

from dataclasses import dataclass, replace

from gdmaker.generate.templates import GRID
from gdmaker.generate.trajectory.calibrate import LEVEL_Y_OFFSET, STAND_TOL, TICK_MS
from gdmaker.ir.model import LevelIR, LevelObject, default_header_extra, new_level_settings

LEFT_KEEP = GRID * 2        # objects this far left of the start are kept (the floor under the player)
MAX_TICKS = 2400


@dataclass(frozen=True)
class Window:
    early_x: float
    late_x: float
    ms: float
    late_land_x: float      # where the latest working press lands (standing again)

    @property
    def centre_x(self) -> float:
        return (self.early_x + self.late_x) / 2.0


class ChainSim:
    """One chain's terrain as a small simulator level, the player standing at ``x_stand`` on ``row``."""

    def __init__(self, objects: list[LevelObject], x_stand: float, row: int, goal_x: float, goal_row: int,
                 speed: str = "1x", safe_x: float | None = None):
        from gdmaker import playability, sim

        self.shift = -x_stand
        objs = [replace(o, x=o.x + self.shift) for o in objects if o.x >= x_stand - LEFT_KEEP]
        level = LevelIR(settings=new_level_settings(start_speed=speed), objects=objs,
                        header_extra=default_header_extra())
        built = sim._build(level)
        built.spawn_y = GRID * row + GRID / 2 + LEVEL_Y_OFFSET
        self.eng = playability._Engine(level, "auto", built=built)
        self.goal = goal_x + self.shift
        # past ``safe_x``, standing on the goal row with no press left to make is already a success: the trial's
        # exit floor is clean from there to the goal (``stretch._State.trial``), so the rest of the run is flat
        self.safe = (safe_x if safe_x is not None else goal_x) + self.shift
        self.stand_y = GRID * goal_row + GRID / 2
        q = getattr(self.eng, "_quick", None)
        self._q = q

    def _y(self, s) -> float:
        view = getattr(self.eng, "_view", None)
        return (view(s)["y"] if view is not None else s.y) - LEVEL_Y_OFFSET

    def _peek(self, s) -> tuple[float, float, bool, str, bool]:
        """(x, y, dead, mode, on_ground) with one read of the C state (``_Engine`` reads it once per field)."""
        if self._q is not None:
            view, handle, buf, byref, modes = self._q
            if view(handle, s._h, byref(buf)) == 0:
                return buf.x, buf.y - LEVEL_Y_OFFSET, bool(buf.dead), modes[buf.mode], bool(buf.on_ground)
        x, dead, mode = self.eng.info(s)
        return x, self._y(s), dead, mode, self.eng.on_ground(s)

    def _finish(self, s, later: list[float]) -> tuple[bool, float | None]:
        """Run on from ``s`` pressing (one tick) when x reaches each of ``later``; (works, first landing x)."""
        eng, pending = self.eng, list(later)
        left, land = False, None
        for _ in range(MAX_TICKS):
            x, y, dead, mode, ground = self._peek(s)
            if dead or mode != "cube":
                return False, None
            if not ground:
                left = True
            elif left and land is None:
                land = x
            if x >= self.goal:
                return ground and abs(y - self.stand_y) <= STAND_TOL, land
            if (ground and left and not pending and x >= self.safe and land is not None
                    and abs(y - self.stand_y) <= STAND_TOL):
                return True, land
            press = bool(pending) and x >= pending[0]
            if press:
                pending.pop(0)
            s = eng.step(s, press)
        return False, None

    def window(self, before: list[float], later: list[float], search_from: float) -> Window | None:
        """Window of the next press: ``before`` = level x where the earlier presses happen, ``later`` = level x of
        the presses after it (on their hits). ``search_from``: earliest level x tried."""
        eng = self.eng
        pend = [x + self.shift for x in before]
        lat = [x + self.shift for x in later]
        lo_x = search_from + self.shift
        hi_x = (lat[0] if lat else self.goal)
        s = eng.initial()
        states, xs = [], []
        for _ in range(MAX_TICKS):
            x, dead, mode = eng.info(s)
            if dead or mode != "cube" or x >= hi_x:
                break
            press = bool(pend) and x >= pend[0]
            if press:
                pend.pop(0)
            states.append((s, press))
            xs.append(x)
            s = eng.step(s, press)
        else:
            return None
        if not pend and not eng.info(s)[1] and self._finish(s, lat)[0]:
            return None                       # survives without this press: it is not a beat (as in calibration)
        works: dict[int, float | None] = {}
        for t, (st, pressed) in enumerate(states):
            if pend or xs[t] < lo_x or pressed:
                continue
            # a press on the tick right after an earlier one would merge with it into one longer press
            if t > 0 and states[t - 1][1]:
                continue
            ok, land = self._finish(eng.step(st, True), lat)
            if ok:
                works[t] = land
        if not works:
            return None
        best: list[int] = []
        cur: list[int] = []
        for t in range(len(states)):
            if t in works:
                cur.append(t)
                if len(cur) > len(best):
                    best = list(cur)
            else:
                cur = []
        lo, hi = best[0], best[-1]
        land = works[hi]
        return Window(xs[lo] - self.shift, xs[hi] - self.shift, (hi - lo + 1) * TICK_MS,
                      (land - self.shift) if land is not None else xs[hi] - self.shift)


def measure_chain(objects: list[LevelObject], x_stand: float, row: int, goal_x: float, goal_row: int,
                  hits_x: list[float], centres: list[float | None], search_from: list[float],
                  speed: str = "1x", only: int | None = None, safe_x: float | None = None) -> list[Window | None]:
    """Windows of every press of a chain (or only press ``only``). Press k uses the centres of the earlier presses
    (``centres[j]``, falling back to the hit) and the hits of the later ones."""
    cs = ChainSim(objects, x_stand, row, goal_x, goal_row, speed, safe_x)
    out: list[Window | None] = []
    known = [c if c is not None else h for c, h in zip(centres, hits_x)]
    for k in range(len(hits_x)):
        if only is not None and k != only:
            out.append(None)
            continue
        w = cs.window(known[:k], hits_x[k + 1:], search_from[k])
        out.append(w)
        if w is not None:
            known[k] = w.centre_x
    return out


def greedy_middle(objects: list[LevelObject], x_stand: float, row: int, before: list[float], x_limit: float,
                  search_from: float, speed: str = "1x") -> float | None:
    """Where ``playability.comfortable`` would put the next press: the middle of the longest run of one-tick press
    ticks that keep the player alive until x reaches ``x_limit`` (the next press's place), earlier presses at
    ``before``. It judges one press at a time, so it may put a chain's first press later than the chain allows
    (Pixelland s1, 2026-12-15: four second presses lost their beat on the validator's path)."""
    cs = ChainSim(objects, x_stand, row, x_limit + GRID * 20, row, speed)
    eng = cs.eng
    pend = [x - x_stand for x in before]
    lim, lo_x = x_limit - x_stand, search_from - x_stand
    s = eng.initial()
    states: list[tuple[object, bool, float]] = []
    for _ in range(MAX_TICKS):
        x, _, dead, mode, _ = cs._peek(s)
        if dead or mode != "cube" or x >= lim:
            break
        press = bool(pend) and x >= pend[0]
        if press:
            pend.pop(0)
        states.append((s, press, x))
        s = eng.step(s, press)
    ok: list[int] = []
    for t, (st, pressed, x) in enumerate(states):
        if pend or x < lo_x or pressed or (t > 0 and states[t - 1][1]):
            continue
        r = eng.step(st, True)
        alive = True
        for _ in range(MAX_TICKS):
            rx, _, dead, mode, _ = cs._peek(r)
            if dead or mode != "cube":
                alive = False
                break
            if rx >= lim:
                break
            r = eng.step(r, False)
        if alive:
            ok.append(t)
    if not ok:
        return None
    best: list[int] = []
    cur: list[int] = []
    for t in ok:
        if cur and t == cur[-1] + 1:
            cur.append(t)
        else:
            cur = [t]
        if len(cur) > len(best):
            best = list(cur)
    return (states[best[0]][2] + states[best[-1]][2]) / 2.0 + x_stand


def held_press_crosses(objects: list[LevelObject], x_stand: float, row: int, goal_x: float, goal_row: int,
                       from_x: float, to_x: float, speed: str = "1x", safe_x: float | None = None,
                       holds: tuple[int, ...] = tuple(range(4, 125, 8)), every: int = 2) -> bool:
    """True when one press, started anywhere between ``from_x`` and ``to_x`` and held for any of ``holds`` ticks,
    reaches the goal standing (start tried every ``every`` ticks; phase A, 2026-12-15): a jump-to-orb pair one held press clears is a pair the path
    may take with one press. RAIZHELL a1's whole-level validator held a press 233 ms from the jump into the orb,
    which left the next press a 33 ms window."""
    cs = ChainSim(objects, x_stand, row, goal_x, goal_row, speed, safe_x)
    eng = cs.eng
    s = eng.initial()
    starts = []
    for _ in range(MAX_TICKS):
        x, _, dead, mode, _ = cs._peek(s)
        if dead or mode != "cube" or x - cs.shift > to_x:
            break
        if x - cs.shift >= from_x:
            starts.append(s)
        s = eng.step(s, False)
    for st in starts[::every]:
        for h in holds:
            r = st
            for _ in range(h):
                r = eng.step(r, True)
            if cs._finish(r, [])[0]:
                return True
    return False
