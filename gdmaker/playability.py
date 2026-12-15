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
- shifting one press at a time ignores that a human may correct later inputs. :func:`comfortable` removes the
  worst of that: it moves every press to the middle of its window, left to right, before measuring the next;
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
    retimed: bool = True      # False: comfortable() found no working moment for it; window as the search found it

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

    def __init__(self, level: LevelIR, engine: str, built=None):
        """``built``: an already built simulator level (for callers that change it first, e.g. its spawn height)."""
        collide, fast, _, _ = _sim._gdgen()
        built = built if built is not None else _sim._build(level)
        if engine == "auto":
            engine = "cpp" if fast.available() else "python"
        self.name = engine
        self._quick = None
        if engine == "cpp":
            self.s = fast.FastSimulator(built)
            self._view = self.s.view
            # Fast path for info(): FastSimulator.view() copies about 60 fields into a dict on every call, and
            # timing_windows calls it once per simulated tick (80% of its run time, profiled 2026-11-26). Read
            # the three fields we need straight from the same C struct instead. If gd-levelgen's wrapper ever
            # changes shape, fall back to view().
            try:
                import ctypes
                self._quick = (self.s._lib.gd_state_view, self.s._h, fast.StateView(), ctypes.byref, fast.MODES)
            except AttributeError:
                self._quick = None
        else:
            self.s = collide.Simulator(built)
            self._view = None

    def initial(self):
        return self.s.initial_state()

    def view(self, state) -> dict:
        """All player fields as a dict (x, y, on_ground, dead, activated, ...), the same on either engine:
        FastSimulator.view() on the C++ engine, gd-levelgen's ``player_fields`` on the Python one."""
        if self._view is not None:
            return self._view(state)
        from gdgen.sim.fast import player_fields
        return player_fields(state)

    def step(self, state, hold: bool):
        return self.s.step(state, hold)

    def info(self, state) -> tuple[float, bool, str]:
        if self._view is None:
            return state.x, state.dead, state.mode
        if self._quick is not None:
            view, handle, buf, byref, modes = self._quick
            if view(handle, state._h, byref(buf)) == 0:
                return buf.x, bool(buf.dead), modes[buf.mode]
        v = self._view(state)
        return v["x"], v["dead"], v["mode"]

    def on_ground(self, state) -> bool:
        if self._view is None:
            return bool(state.on_ground)
        if self._quick is not None:
            view, handle, buf, byref, _ = self._quick
            if view(handle, state._h, byref(buf)) == 0:
                return bool(buf.on_ground)
        return bool(self._view(state)["on_ground"])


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
                   engine: str = "auto", widest: bool = True, built=None) -> TimingReport:
    """Timing window of every press in ``inputs`` (a passing input sequence from :func:`gdmaker.sim.search`).

    ``widest=True`` (default): the widest contiguous range of start ticks between the neighbouring presses that
    survives. ``widest=False``: only the range around the search's own press (faster; can under-report).
    """
    eng = _Engine(level, engine, built)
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


# ---- a comfortable way through, not the search's way (2026-11-26) ----------------------------------------------

MOVABLE_MODES = frozenset({"cube", "ball", "robot", "spider"})
BUFFER_MODES = frozenset({"cube"})      # holding makes the cube jump the moment it lands [VERIFIED CLAUDE.md gotcha]


def _press(eng: "_Engine", state, min_hold: int, buffer: bool, max_hold: int = 480):
    """Press from this state. Returns (state after the release, ticks held).

    ``buffer``: the button stays down until the jump has happened, that is until a tick on which the player
    stood on something (at least ``min_hold`` ticks). That is how people play jump chains: press early, in the
    air, and the cube jumps as it lands. Without ``buffer`` the press lasts exactly ``min_hold`` ticks.
    """
    s, held, fired = state, 0, not buffer
    while held < max_hold and (held < min_hold or not fired):
        if eng.info(s)[1]:
            break
        fired = fired or eng.on_ground(s)
        s = eng.step(s, True)
        held += 1
    return s, held


def _follow(eng: "_Engine", state, until_x: float, max_ticks: int) -> bool:
    """No input from this state on: is the player alive when x reaches ``until_x``?"""
    s = state
    for _ in range(max(1, max_ticks)):
        x, dead, _ = eng.info(s)
        if dead:
            return False
        if x >= until_x:
            return True
        s = eng.step(s, False)
    return not eng.info(s)[1]


def _sweep(eng: "_Engine", inputs: list[bool], goal: float, skip_optional: bool,
           max_shift: int, fallback=None) -> tuple[list[bool], TimingReport] | None:
    """One left-to-right pass of :func:`comfortable`. None when a press is left without any working moment,
    unless ``fallback`` is given: a function (start tick of the search's press) -> its PressWindow as the search
    found it. Then that press keeps the search's moment and window (``retimed`` False) and the pass carries on
    from the search's own state after it."""
    presses = press_intervals(inputs)
    states, xs, modes = [], [], []
    st = eng.initial()
    for hold in inputs:                                    # the old path: state, x and mode before every tick
        x, _, mode = eng.info(st)
        states.append(st)
        xs.append(x)
        modes.append(mode)
        st = eng.step(st, hold)
    states.append(st)
    script = [False] * len(inputs)                         # holds that keep their moment (flying modes, UFO)
    taps = []
    for a, b in presses:
        if modes[a] in MOVABLE_MODES:
            taps.append((a, b))
        else:
            script[a:b] = [True] * (b - a)
    n = len(taps)

    def evaluate(i: int, st, t: int) -> dict | None:
        """Tap i, with the new path standing at state ``st`` before tick ``t``: is it needed, and for every
        start tick, what pressing there leads to. None when the player is already dead."""
        a, b = taps[i]
        length = b - a
        last = i + 1 >= n
        nxt = len(inputs) if last else taps[i + 1][0]
        # A flying part before this tap: go on from the old path's state where that part ends.
        block_end = max((k + 1 for k in range(t, a) if script[k]), default=None)
        if block_end is not None:
            st, t = states[block_end], block_end
        # A flying part after this tap: the tap only has to keep the player alive up to its first hold.
        first_script = next((k for k in range(a, nxt) if script[k]), None)
        stop = first_script if first_script is not None else nxt
        to_goal = last and first_script is None
        until_x = goal if to_goal else xs[stop] - 0.01
        budget = len(inputs) + 480 if to_goal else stop + 240
        if eng.info(st)[1]:
            return None
        required = not _follow(eng, st, until_x, budget - t)
        if not required and skip_optional:
            return {"skip": True, "st": st, "t": t}
        k_orig = max(0, a - t)
        k_max = max(k_orig, (a + max_shift if to_goal else stop - length) - t)
        coast, s = [st], st
        for _ in range(k_max):
            s = eng.step(s, False)
            coast.append(s)

        def press_at(k: int):
            """(state after the press, ticks held) when pressing at coast[k] keeps the player alive, else None.
            A plain tap of the found length is tried first (it is what clicks an orb); in the air, in cube
            mode, press-and-hold until the jump is tried as well."""
            _, dead, mode = eng.info(coast[k])
            if dead:
                return None
            s2, held = _press(eng, coast[k], length, False)
            if _follow(eng, s2, until_x, budget - (t + k + held)):
                return s2, held
            if mode in BUFFER_MODES and not eng.on_ground(coast[k]):
                s2, held = _press(eng, coast[k], length, True)
                if held > length and _follow(eng, s2, until_x, budget - (t + k + held)):
                    return s2, held
            return None

        return {"skip": False, "t": t, "coast": coast, "done": [press_at(k) for k in range(k_max + 1)],
                "k_orig": k_orig, "required": required}

    out = list(script)
    report = TimingReport()

    def keep_search_moment(i: int):
        """Fallback for tap i: the search's own press and window; go on from the search's state after it."""
        a, b = taps[i]
        pw = fallback(a)
        if pw is None:
            return None, False
        report.presses.append(PressWindow(i, a, b, xs[a], modes[a], pw.early_ticks, pw.late_ticks, pw.required,
                                          pw.capped, retimed=False))
        out.extend([False] * (b - len(out)))
        out[a:b] = [True] * (b - a)
        return (None if i + 1 >= n else evaluate(i + 1, states[b], b)), True

    ctx = evaluate(0, eng.initial(), 0) if n else None
    i = 0
    while i < n:
        a, b = taps[i]
        if ctx is None:
            if fallback is None:
                return None
            ctx = evaluate(i, states[a], a)                # resume from the search's state before this tap
            if ctx is None:
                return None
        last = i + 1 >= n
        if ctx["skip"]:
            report.presses.append(PressWindow(i, a, b, xs[a], modes[a], 0, 0, False, False))
            ctx = None if last else evaluate(i + 1, ctx["st"], ctx["t"])
            if ctx is None and not last and fallback is None:
                return None
            i += 1
            continue
        done = ctx["done"]
        runs, run = [], None                               # contiguous ranges of start ticks that work
        for k, d in enumerate(done + [None]):
            if d is not None and run is None:
                run = k
            elif d is None and run is not None:
                runs.append((run, k - 1))
                run = None
        if not runs:
            if fallback is None:
                return None
            ctx, ok = keep_search_moment(i)
            if not ok:
                return None
            i += 1
            continue
        lo, hi = max(runs, key=lambda r: r[1] - r[0])
        # Where to press: the middle of the widest range. If that leaves the next tap without any working
        # moment (a jump that then misses its orb, say), try the search's own moment, then the quarter points.
        cands = [(lo + hi) // 2]
        if done[min(ctx["k_orig"], len(done) - 1)] is not None:
            cands.append(min(ctx["k_orig"], len(done) - 1))
        cands += [lo + (hi - lo) // 4, lo + 3 * (hi - lo) // 4]
        chosen = None
        for k in dict.fromkeys(cands):
            st2, held = done[k]
            t2 = ctx["t"] + k + held
            nctx = None if last else evaluate(i + 1, st2, t2)
            if last or (nctx is not None and (nctx["skip"] or any(d is not None for d in nctx["done"]))):
                chosen = (k, held, t2, nctx)
                break
        if chosen is None:
            if fallback is None:
                return None
            ctx, ok = keep_search_moment(i)
            if not ok:
                return None
            i += 1
            continue
        k, held, t2, nctx = chosen
        lo, hi = next(r for r in runs if r[0] <= k <= r[1])
        out += [False] * (t2 - len(out))
        out[t2 - held:t2] = [True] * held
        x0, _, mode0 = eng.info(ctx["coast"][k])
        report.presses.append(PressWindow(i, t2 - held, t2, x0, mode0, k - lo, hi - k, ctx["required"], False))
        ctx = nctx
        i += 1
    return out, report


def comfortable(level: LevelIR, inputs: list[bool], goal_x: float | None = None, engine: str = "auto", built=None,
                sweeps: int = 2, max_shift: int = 48) -> tuple[list[bool], TimingReport, bool] | None:
    """A more comfortable version of a passing input sequence, and the timing windows along it.

    Why: :func:`timing_windows` measures each press with all other presses where the search put them, and as
    one-tick taps. The search keeps the first path it finds; in a chain of jumps that path often lands at the
    very end of each platform, leaving a few ticks for the next press. Measured that way the game's own first
    level, Stereo Madness, needs 17 ms taps on its slab staircase, where a player simply holds the button
    [VERIFIED 2026-11-26, Resources/levels/1.txt, RESEARCH 2.24].

    Method: go through the tap presses (cube, ball, robot, spider) from left to right. For each one, find the
    widest range of start ticks that keeps the player alive up to the place of the next tap press, move the
    press to the middle of that range, and carry on from the state that results. So every window is measured
    after the earlier presses have been put somewhere sensible.

    - In cube mode a press may also start in the air and be held until the cube has jumped (``_press``),
      because holding makes the cube jump as it lands. A plain tap of the found length is tried first, so orb
      clicks and presses that start on the ground are unchanged.
    - Presses the level does not need are dropped.
    - Holds in flying modes and UFO keep their exact moment. After a flying part the pass goes on from the
      state the search's path had there; a tap before a flying part only has to keep the player alive up to
      that part's first hold. So for a level with flying parts the windows are right stretch by stretch, but
      the returned inputs, played in one go, may fail in a flying part that was flown for a different entry.
    - The pass is repeated up to ``sweeps`` times; the pass with the widest tightest window wins.

    Returns (inputs, report, replays): ``replays`` says whether the inputs, played in one go, reach the goal
    (always the case for a stretch in one tap mode). When a press is left without any working moment, a last
    pass keeps that press at the search's moment with the search's window (``PressWindow.retimed`` False) and goes
    on from the search's state after it; ``replays`` is then False. None only when even that fails (callers then
    fall back to timing_windows). The report lists tap presses only. The result is still a lower bound: a
    different route may be more comfortable than any re-timing of this one.
    """
    eng = _Engine(level, engine, built)
    goal = goal_x if goal_x is not None else level.length_x + _sim.GOAL_MARGIN
    best = None
    cur = list(inputs)
    for _ in range(sweeps):
        res = _sweep(eng, cur, goal, True, max_shift) or _sweep(eng, cur, goal, False, max_shift)
        if res is None:
            break
        new, report = res
        s, replays = eng.initial(), False
        for k in range(len(new) + 480):
            x, dead, _ = eng.info(s)
            if dead or x >= goal:
                replays = not dead
                break
            s = eng.step(s, k < len(new) and new[k])
        if not replays and best is not None:
            break                                          # a second pass needs a path that can be replayed
        score = report.min_window_ms()
        score = float("inf") if score is None else score
        if best is None or score > best[3]:
            best = (new, report, replays, score)
        if new == cur or not replays:
            break
        cur = new
    if best is None:
        # One press without any working moment used to throw away the comfortable windows of the whole level
        # (2026-11-29: a copy-mode level with ship parts was then judged on the search's raw path from its first
        # tap on). Now that press alone keeps the search's moment and window, and the pass goes on.
        raw = {p.start_tick: p for p in timing_windows(level, inputs, goal_x=goal_x, max_shift=max_shift,
                                                         engine=engine, built=built).presses}
        res = _sweep(eng, list(inputs), goal, True, max_shift, fallback=raw.get)
        if res is not None:
            new, report = res
            return new, report, False
    return best[:3] if best else None
