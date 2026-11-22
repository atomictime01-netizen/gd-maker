"""Human playability: how much timing error each required input tolerates.

Why this exists: the simulator's path search works at 240 steps/s (4.2 ms per tick), so "a path exists" can
mean "a path exists if you press within one frame". The M1 playtest showed exactly that: the simulator passed
the test level, but two of its inputs had 12 ms and 21 ms windows and the level felt impossible in-game
(playtests/2026-11-22_m1_test.md). A level is only humanly playable if every required input has a window a
human can hit; this module measures those windows.

Method (for one found input sequence):
1. Replay the inputs once and keep the player state at every tick.
2. Split the inputs into presses (hold intervals).
3. For each press, try every start tick between the previous press and the next one (from the saved state,
   with no further input until the player reaches the x where the *next* press starts). The press's window is
   the widest contiguous range of start ticks that survive, in milliseconds. (Only shifting around the search's
   own choice under-reports: the search keeps the first path it finds, which may use a narrow trick.)
4. Also try leaving the press out: if the player still survives, the press is *optional* (the search added it,
   the level doesn't need it).

Limits (ASSUMPTION, to be refined at M2):
- shifting one press at a time ignores that a human may correct later inputs;
- for flying modes (ship, wave, ufo/swing holds) a "window" is less meaningful than corridor size, so the
  report keeps the mode of each press and callers can judge per mode.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from gdmaker import sim as _sim
from gdmaker.ir.model import LevelIR

TICK_MS = 1000.0 / 240.0      # one simulator step [VERIFIED gd-levelgen physics: 240 steps/s]


@dataclass
class PressWindow:
    index: int
    start_tick: int
    end_tick: int
    x: float
    mode: str
    early_ticks: int          # how many ticks earlier still works
    late_ticks: int           # how many ticks later still works
    required: bool            # False when leaving the press out also survives
    capped: bool              # True when the window reached max_shift (it may be even wider)

    @property
    def window_ms(self) -> float:
        return (self.early_ticks + self.late_ticks + 1) * TICK_MS


@dataclass
class TimingReport:
    presses: list[PressWindow] = field(default_factory=list)

    def required(self, modes: set[str] | None = None) -> list[PressWindow]:
        return [p for p in self.presses if p.required and (modes is None or p.mode in modes)]

    def min_window_ms(self, modes: set[str] | None = None) -> float | None:
        req = self.required(modes)
        return min(p.window_ms for p in req) if req else None

    def tightest(self, n: int = 5, modes: set[str] | None = None) -> list[PressWindow]:
        return sorted(self.required(modes), key=lambda p: p.window_ms)[:n]


class _Engine:
    """Step from saved states with either engine; both are bit-identical (gd-levelgen tests)."""

    def __init__(self, level: LevelIR, engine: str):
        collide, fast, _, _ = _sim._gdgen()
        built = _sim._build(level)
        if engine == "auto":
            engine = "cpp" if fast.available() else "python"
        self.name = engine
        if engine == "cpp":
            self.s = fast.FastSimulator(built)
            self._view = self.s.view
        else:
            self.s = collide.Simulator(built)
            self._view = None

    def initial(self):
        return self.s.initial_state()

    def step(self, state, hold: bool):
        return self.s.step(state, hold)

    def info(self, state) -> tuple[float, bool, str]:
        if self._view is None:
            return state.x, state.dead, state.mode
        v = self._view(state)
        return v["x"], v["dead"], v["mode"]


def press_intervals(inputs: list[bool]) -> list[tuple[int, int]]:
    """[(first held tick, first released tick), ...]"""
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


def timing_windows(level: LevelIR, inputs: list[bool], goal_x: float | None = None, max_shift: int = 48,
                   engine: str = "auto", widest: bool = True) -> TimingReport:
    """Timing window of every press in ``inputs`` (a passing input sequence from :func:`gdmaker.sim.search`).

    ``widest=True`` (default): the widest contiguous range of start ticks between the neighbouring presses that
    survives. ``widest=False``: only the range around the search's own press (faster; can under-report).
    """
    eng = _Engine(level, engine)
    goal = goal_x if goal_x is not None else level.length_x + _sim.GOAL_MARGIN
    # 1. replay once, keeping the state *before* each tick
    states, xs, modes = [], [], []
    st = eng.initial()
    for hold in inputs:
        x, _, mode = eng.info(st)
        states.append(st)
        xs.append(x)
        modes.append(mode)
        st = eng.step(st, hold)
    presses = press_intervals(inputs)
    report = TimingReport()

    def survives(start: int, hold_from: int, hold_to: int, until_x: float, tick_limit: int) -> bool:
        s = states[start]
        t = start
        while t < tick_limit:
            s = eng.step(s, hold_from <= t < hold_to)
            t += 1
            x, dead, _ = eng.info(s)
            if dead:
                return False
            if x >= until_x:
                return True
        return True     # still alive when the next press would start

    for i, (a, b) in enumerate(presses):
        prev_end = presses[i - 1][1] if i > 0 else 0
        if i + 1 < len(presses):
            until_x, tick_limit = xs[presses[i + 1][0]] - 0.01, presses[i + 1][0] + 240
        else:
            until_x, tick_limit = goal, len(inputs) + 480

        def trial(d: int) -> bool:
            if a + d < prev_end or a + d < 0:
                return False
            return survives(min(a, a + d), a + d, b + d, until_x, tick_limit)

        required = not survives(a, -1, -1, until_x, tick_limit)
        if widest:
            # Try every start tick between the previous press and the next one, and keep the widest contiguous
            # range that survives: the search's own choice may sit in a narrow "trick" range while a comfortable
            # range exists elsewhere (M2 study, 2026-11-22).
            hi = (presses[i + 1][0] if i + 1 < len(presses) else a + max_shift) - (b - a)
            ok = [trial(t - a) for t in range(prev_end, max(prev_end, hi) + 1)]
            best_len, best_start, run_start = 0, a, None
            for k, good in enumerate(ok + [False]):
                if good and run_start is None:
                    run_start = k
                elif not good and run_start is not None:
                    if k - run_start > best_len:
                        best_len, best_start = k - run_start, prev_end + run_start
                    run_start = None
            early, late = (a - best_start, best_start + best_len - 1 - a) if best_len else (0, 0)
            if best_len and not (best_start <= a < best_start + best_len):
                early, late = 0, best_len - 1            # widest range doesn't contain the found press
        else:
            early = late = 0
            while early < max_shift and trial(-(early + 1)):
                early += 1
            while late < max_shift and trial(late + 1):
                late += 1
        report.presses.append(PressWindow(
            index=i, start_tick=a, end_tick=b, x=xs[a], mode=modes[a], early_ticks=early, late_ticks=late,
            required=required, capped=not widest and (early >= max_shift or late >= max_shift)))
    return report

