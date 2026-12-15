"""Calibrate a motif in the simulator: where its press window is, how wide, and where the player lands.

The same idea as the baseline's ``templates.calibrate`` (window centre = where the press should go, so it can be put
on the beat), measured directly instead of through a path search:

1. Build the motif alone: a long run-up floor at the entry row, the motif's anchor at block 12, then the exit floor
   (``Course``, so the objects are exactly the ones a level will hold). The player is spawned standing on the
   run-up floor (``built.spawn_y``, as ``scripts/build_sections.py`` does).
2. Run it with no input and keep the state at every tick. It must die: a press nobody needs is not a beat.
3. For every tick from 6 blocks before the anchor to where the no-input run dies, press there (one tick) and
   then let go. A press **works** when the player is alive, on the ground, standing at the exit row, 8 blocks into
   the exit floor.
4. The window is the longest run of consecutive working ticks. Its centre is the press point (``press_dx``); the
   landing of its latest press (``late_land_dx``) is where the next motif may start counting on a standing player.

Why a single motif measured once can be reused anywhere: a cube standing on a floor has no memory of how it got
there, so the motif behaves the same after any rest, up to where the 240 Hz ticks fall (at most 1.3 units at 1x).
``[ASSUMPTION 2026-12-15, tested in slice 0 by comparing the composed level's windows with these]``. Cube physics
has no ceiling here, so it does not matter how high the motif is, except next to the ground: a motif entered from
the ground or landing on it is calibrated there (``low_in`` / ``low_out``).

All x are relative to the anchor; ticks are 1/240 s.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

from gdmaker.generate.templates import GRID
from gdmaker.generate.trajectory.motifs import BY_NAME, Motif
from gdmaker.generate.trajectory.terrain import Course, Floor
from gdmaker.ir.model import LevelIR, default_header_extra, new_level_settings

TICK_MS = 1000.0 / 240.0
ANCHOR = GRID * 12          # anchor x in the calibration level
SEARCH_BEFORE = GRID * 6    # first press tried this far before the anchor
EXIT_RUN = GRID * 8         # the player must stand this far into the exit floor
EXIT_FLOOR = GRID * 14
REF_ROW = 3                 # entry row when the motif is not next to the ground
LEVEL_Y_OFFSET = 90.0       # simulator world y = level y + 90 [VERIFIED gd-levelgen sim/level.py:35, gdmaker.sim]
STAND_TOL = 1.0
MIN_WINDOW_MS = 70.0      # band sm's tap limit: a narrower window is never a usable motif (slice 1b; none of slice 1's were)


@dataclass(frozen=True)
class Calibration:
    motif: str
    speed: str
    row_in: int
    row_out: int
    ok: bool
    note: str = ""
    press_dx: float = 0.0        # centre of the window, x relative to the anchor
    early_dx: float = 0.0        # earliest working press
    late_dx: float = 0.0         # latest working press
    window_ms: float = 0.0
    land_dx: float = 0.0         # where a press at the centre lands (standing again)
    late_land_dx: float = 0.0    # where the latest working press lands
    capped: bool = False         # the window reached the first press tried (it may be wider)


def course_for(m: Motif, row_in: int, anchor: float, start: float, exit_len: float, kind_in: str = "filled",
               kind_out: str = "filled") -> Course:
    """The motif's terrain: entry floor [start, anchor) (or to the end, for top spikes), exit floor after it."""
    if m.top:
        c = Course([Floor(start, anchor + m.exit_dx + exit_len, row_in, kind_in)])
        c.top_spikes = [(anchor + GRID / 2 + GRID * k, row_in) for k in range(m.top)]
        return c
    c = Course([Floor(start, anchor, row_in, kind_in),
                Floor(anchor + m.exit_dx, anchor + m.exit_dx + exit_len, row_in + m.dh, kind_out)])
    c.extras = motif_extras(m, row_in, anchor)
    return c


def motif_extras(m: Motif, row_in: int, anchor: float) -> list[tuple[str, float, int]]:
    """The orb or pad of a motif, as Course extras (centre x, cell row)."""
    out = []
    if m.orb is not None:
        out.append(("yellow_orb", anchor + GRID * m.orb[0], row_in + m.orb[1]))
    if m.pad is not None:
        out.append((m.pad_name, anchor + GRID * m.pad, row_in))
    return out


def calibration_rows(m: Motif, low_in: bool, low_out: bool) -> tuple[int, int] | None:
    """The entry and exit rows the calibration uses for this case, or None when the case cannot exist."""
    if low_in and low_out:
        return (0, 0) if m.dh == 0 and m.top else None
    if low_in:
        return (0, m.dh) if m.dh > 0 else None
    if low_out:
        return (-m.dh, 0) if m.dh < 0 else None
    row_in = max(REF_ROW, 1 - m.dh)
    return row_in, row_in + m.dh


def _y(eng, state) -> float:
    view = getattr(eng, "_view", None)
    return (view(state)["y"] if view is not None else state.y) - LEVEL_Y_OFFSET


@lru_cache(maxsize=1024)
def calibrate(name: str, low_in: bool, low_out: bool, speed: str = "1x", kind_in: str = "filled",
              kind_out: str = "filled") -> Calibration:
    from gdmaker import playability, sim

    m = BY_NAME[name]
    rows = calibration_rows(m, low_in, low_out)
    if rows is None:
        return Calibration(name, speed, -1, -1, ok=False, note="case does not exist")
    row_in, row_out = rows
    course = course_for(m, row_in, ANCHOR, -GRID, EXIT_FLOOR, kind_in, kind_out)
    level = LevelIR(settings=new_level_settings(start_speed=speed), objects=course.objects(),
                    header_extra=default_header_extra())
    built = sim._build(level)
    built.spawn_y = GRID * row_in + GRID / 2 + LEVEL_Y_OFFSET
    eng = playability._Engine(level, "auto", built=built)
    goal = ANCHOR + m.exit_dx + EXIT_RUN
    stand_y = GRID * row_out + GRID / 2

    states = [eng.initial()]
    died = False
    while len(states) < 2400:
        x, dead, _ = eng.info(states[-1])
        if dead:
            died = True
            break
        if x >= goal:
            break
        states.append(eng.step(states[-1], False))
    if m.presses == 0:
        if _jump_does_it(m, row_in, row_out, speed):
            return Calibration(name, speed, row_in, row_out, ok=False,
                               note="a jump crosses without the pad (the path would jump over it)")
        return _calibrate_pad(m, eng, states, died, goal, stand_y, speed, row_in, row_out)
    if not died:
        return Calibration(name, speed, row_in, row_out, ok=False, note="survives without a press")

    def run(press_tick: int) -> tuple[bool, float | None]:
        """Press for one tick at ``press_tick``; (works, x where the player first stands again)."""
        s = eng.step(states[press_tick], True)
        left, land_x = False, None
        for _ in range(1200):
            x, dead, mode = eng.info(s)
            if dead or mode != "cube":
                return False, None
            ground = eng.on_ground(s)
            if not ground:
                left = True
            elif left and land_x is None:
                land_x = x
            if x >= goal:
                return ground and abs(_y(eng, s) - stand_y) <= STAND_TOL and land_x is not None, land_x
            s = eng.step(s, False)
        return False, None

    first = next(i for i, s in enumerate(states) if eng.info(s)[0] >= ANCHOR - SEARCH_BEFORE)
    works: dict[int, float] = {}
    for t in range(first, len(states) - 1):
        ok, land = run(t)
        if ok:
            works[t] = land
    if not works:
        return Calibration(name, speed, row_in, row_out, ok=False, note="no single press works")
    best: list[int] = []
    cur: list[int] = []
    for t in range(first, len(states)):
        if t in works:
            cur.append(t)
            if len(cur) > len(best):
                best = list(cur)
        else:
            cur = []
    lo, hi = best[0], best[-1]
    if (hi - lo + 1) * TICK_MS < MIN_WINDOW_MS:
        return Calibration(name, speed, row_in, row_out, ok=False, note="window under the sm tap limit",
                           window_ms=(hi - lo + 1) * TICK_MS)
    centre = (lo + hi) // 2
    xs = lambda t: eng.info(states[t])[0] - ANCHOR  # noqa: E731
    _, land_c = run(centre)
    return Calibration(
        name, speed, row_in, row_out, ok=True,
        press_dx=(xs(lo) + xs(hi)) / 2.0, early_dx=xs(lo), late_dx=xs(hi),
        window_ms=(hi - lo + 1) * TICK_MS, land_dx=land_c - ANCHOR, late_land_dx=works[hi] - ANCHOR,
        capped=lo == first)


def plain_jump_crosses(gap: int, dh: int, low_in: bool, low_out: bool, speed: str = "1x") -> bool:
    """True when one press, at any moment, crosses a pit of ``gap`` blocks with a row change ``dh`` (slice 1b).

    A jump-to-orb pair over such a pit has an orb the path can skip: Pixelland s1b's first 90 s test (2026-12-15)
    had the validator's search cross a 5-block pit one row up with a single 4 ms jump instead of using the orb, and
    judge that jump. Only pits no single press crosses may carry an orb pair (the same rule as for pads)."""
    name = f"bare{gap}{'u' if dh >= 0 else 'd'}{abs(dh)}"
    if name not in BY_NAME:
        BY_NAME[name] = Motif(name, gap=gap, dh=dh)
    return calibrate(name, low_in, low_out, speed).note != "no single press works"


def calibrate_for(m: Motif, row_in: int, speed: str = "1x", kind_in: str = "filled",
                  kind_out: str = "filled") -> Calibration:
    """The calibration that applies to ``m`` entered at ``row_in``, from a floor of ``kind_in`` to one of
    ``kind_out`` (phase A; only kinds that change the drawing at the calibration rows are told apart)."""
    rows = calibration_rows(m, row_in == 0, row_in + m.dh == 0)
    if rows is None:
        return calibrate(m.name, row_in == 0, row_in + m.dh == 0, speed)
    k_in = Floor(0.0, 4 * GRID, rows[0], kind_in).drawn_kind if not m.top else "filled"
    k_out = Floor(0.0, 4 * GRID, rows[1], kind_out).drawn_kind
    k_in = "filled" if k_in == "ground" else k_in
    k_out = "filled" if k_out == "ground" else k_out
    return calibrate(m.name, row_in == 0, row_in + m.dh == 0, speed, k_in, k_out)


def _calibrate_pad(m: Motif, eng, states, died: bool, goal: float, stand_y: float, speed: str, row_in: int,
                   row_out: int) -> Calibration:
    """A pad needs no press: the no-input run must land standing on the exit floor. Its musical moment is the
    launch (where the player starts rising off the pad), put on the hit the way the baseline's ``pad_over`` is.
    ``early_dx`` / ``late_dx`` both hold the launch; ``window_ms`` is 0."""
    if died:
        return Calibration(m.name, speed, row_in, row_out, ok=False, note="dies without a press")
    end = states[-1]
    if not eng.on_ground(end) or abs(_y(eng, end) - stand_y) > STAND_TOL:
        return Calibration(m.name, speed, row_in, row_out, ok=False, note="does not land on the exit floor")
    y0 = GRID * row_in + GRID / 2
    launch = land = None
    left = False
    for s in states:
        x = eng.info(s)[0]
        if launch is None and x >= ANCHOR - SEARCH_BEFORE and _y(eng, s) > y0 + 0.5:
            launch = x
        if launch is not None:
            if not eng.on_ground(s):
                left = True
            elif left:
                land = x
                break
    if launch is None or land is None:
        return Calibration(m.name, speed, row_in, row_out, ok=False, note="the pad does not launch")
    dx = launch - ANCHOR
    return Calibration(m.name, speed, row_in, row_out, ok=True, press_dx=dx, early_dx=dx, late_dx=dx,
                       window_ms=0.0, land_dx=land - ANCHOR, late_land_dx=land - ANCHOR)


def _jump_does_it(m: Motif, row_in: int, row_out: int, speed: str) -> bool:
    """True when one press, at any tick, crosses the pad motif's pit with the pad taken away. Such a pad is optional:
    a validator path (and a player) may jump over it, which the readability rule forbids (CLAUDE.md, RAIZHELL c7)."""
    from gdmaker import playability, sim

    course = course_for(m, row_in, ANCHOR, -GRID, EXIT_FLOOR)
    course.extras = []
    level = LevelIR(settings=new_level_settings(start_speed=speed), objects=course.objects(),
                    header_extra=default_header_extra())
    built = sim._build(level)
    built.spawn_y = GRID * row_in + GRID / 2 + LEVEL_Y_OFFSET
    eng = playability._Engine(level, "auto", built=built)
    goal, stand_y = ANCHOR + m.exit_dx + EXIT_RUN, GRID * row_out + GRID / 2
    states = [eng.initial()]
    while len(states) < 2400:
        x, dead, _ = eng.info(states[-1])
        if dead or x >= goal:
            break
        states.append(eng.step(states[-1], False))
    for st in states[:-1]:
        if eng.info(st)[0] < ANCHOR - SEARCH_BEFORE:
            continue
        s = eng.step(st, True)
        for _ in range(1200):
            x, dead, mode = eng.info(s)
            if dead or mode != "cube":
                break
            if x >= goal:
                if eng.on_ground(s) and abs(_y(eng, s) - stand_y) <= STAND_TOL:
                    return True
                break
            s = eng.step(s, False)
    return False
