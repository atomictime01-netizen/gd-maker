"""Does an ordinary short tap work? Finished levels measured press by press (TASK-011, part A;
docs/LEARNED_DESIGN_PLAN.md §17).

    .venv\\Scripts\\python.exe -I scripts\\s7_tap_windows.py <run folder> ... --out <report.json>
        [--summary <table.md>] [--workers 4] [--feedback <folder name>="<what a player said>" ...]

Reads only: each folder's ``.gdlvl`` and its saved validation (``report.json`` or ``validation.json``), as
``scripts/s7_benchmarks.py`` does. Nothing is written into a run folder.

Why a third measure. The two the project has answer other questions:

- ``playability.timing_windows`` (what ``sync`` saves) moves a press with its saved length and stops looking where
  the next press starts, so a death that the shifted press causes later is not seen;
- ``playability.comfortable`` (what decides band sm) may move every press, drop presses and hold the button in the
  air until the cube lands. Its 70 ms is "some way of pressing has 70 ms", not "tapping the route as shown has".

Here every other input stays exactly as saved, and one cube press at a time is replaced by a tap of ``TAP_TICKS``
ticks (4 ticks = 17 ms; the button is released for at least one tick before and after):

1. **Baseline:** the whole level replayed with every pure cube press made exactly that tap (a longer press cut,
   a shorter one lengthened, a released tick kept before the next press). Dead or alive, where and why. A press
   that starts as a cube and is still held in another mode (the hold into a ship portal) is a flying input: it is
   left as saved, listed as ``mode_crossing_presses`` and not measured as a cube tap.
2. **Per required pure cube press** (required: without it the player dies before the check point below):
   the tap is tried at the saved start tick, then one tick earlier, and earlier, until it fails; the same later.
   A start tick counts only if the player is still alive at the **check point**: the first moment after the *next*
   saved press has ended at which the player has stood on something for ``LAND_TICKS`` ticks (two seconds after
   that press at most; the goal for the last press). So a tap that survives its own obstacle and makes the next
   saved press miss is not counted.
   The window is the unbroken run of start ticks **that contains the saved start**, counted inclusively:
   early margin + late margin + 1. Another run somewhere else between the two neighbouring presses is reported
   (``tap_elsewhere``) and never counted. ``own_obstacle_ms`` is the same run judged only up to where the next
   saved press starts: a tap that is wide there and narrow at the check point is narrow because the next saved
   press does not move with it (``narrowed_by_the_next_saved_press``).
3. **Pass mark:** ``NEED_TICKS`` = 17 start ticks in a row (70 ms at 240 ticks a second), no exception by spacing.
4. **Classes:** ``tap`` (the tap at the saved start works); ``hold`` (it does not, and the saved press was longer
   than the tap: the route needs the button held, e.g. pressed in the air until the cube lands; kept out of the
   tap comparison and counted on its own); ``no_tap`` (it does not, and the saved press was no longer than the
   tap; a failed tap with a window of 0).

Next to it, press by press: the saved-route window (``timing_windows``, recomputed; the report's saved ``sync``
numbers are copied too) and the comfortable window (``comfortable`` with one pass, whose i-th tap is the i-th saved
tap; presses it drops are marked). The level's comfortable minimum with the validator's own two passes is given
as well, unmatched.

This check is experimental: it has not been tested on levels people enjoy, and nothing in the generators uses
it. ``sim_playable``, ``passes_playtest_checks`` and ``actual_player_feedback`` are three separate fields.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

TICK_MS = 1000.0 / 240.0
TAP_TICKS = 4          # the ordinary tap [codex_astra63.md 2026-12-19: "a short fixed tap (start with four ticks)"]
NEED_TICKS = 17        # 70 ms at 240 Hz, inclusive count [same source]
LAND_TICKS = 4         # ticks on the ground that count as "has landed"
CAP_TICKS = 480        # at most two seconds after the next press (a ship does not land)
MAX_SHIFT = 240        # start ticks tried each way from the saved start (1 s); a wider window is "capped"
BLOCK = 30.0
NEED_MS = NEED_TICKS * TICK_MS - 0.05      # windows are kept rounded to 0.1 ms; 17 ticks = 70.83 ms


def ms(ticks: int) -> float:
    return round(ticks * TICK_MS, 1)


class _Run:
    """The saved inputs replayed once, and variants of them started from any saved state."""

    def __init__(self, eng, inputs: list[bool], goal: float, tap: int = TAP_TICKS):
        from gdmaker.playability import press_intervals
        self.eng, self.inputs, self.goal, self.tap = eng, list(inputs), goal, tap
        self.states, self.xs, self.modes = [], [], []
        st = eng.initial()
        self.saved_dead_at = None
        for t, hold in enumerate(self.inputs):
            x, dead, mode = eng.info(st)
            if dead and self.saved_dead_at is None:
                self.saved_dead_at = t
            self.states.append(st)
            self.xs.append(x)
            self.modes.append(mode)
            st = eng.step(st, hold)
        self.states.append(st)
        x, dead, mode = eng.info(st)
        self.xs.append(x)
        self.modes.append(mode)
        if dead and self.saved_dead_at is None:
            self.saved_dead_at = len(self.inputs)
        self.presses = press_intervals(self.inputs)

    def span(self, i: int) -> tuple[int, int]:
        """(first, last) start tick a tap may have in place of press i with a released tick on either side."""
        prev_end = self.presses[i - 1][1] if i > 0 else -1
        nxt = self.presses[i + 1][0] if i + 1 < len(self.presses) else len(self.inputs) + MAX_SHIFT
        return prev_end + 1, nxt - self.tap - 1

    def alive(self, i: int, start: int | None, own_only: bool = False) -> bool:
        """Press i replaced by a tap that starts at ``start`` (None: left out), every other input as saved:
        is the player alive at the check point (module docstring)? ``own_only``: look no further than the place
        where the next saved press starts, as ``timing_windows`` does (the tap's own obstacle alone)."""
        eng, inputs, n = self.eng, self.inputs, len(self.inputs)
        a, b = self.presses[i]
        last = i + 1 >= len(self.presses)
        next_end = n if last else self.presses[i + 1][1]
        t = a if start is None else min(a, start)
        s = self.states[t]
        own_to = n if last else self.presses[i + 1][0]              # press i's own stretch: [.., own_to)
        stood, limit = 0, (n + CAP_TICKS if last else next_end + CAP_TICKS)
        stop_x = None if last or not own_only else self.xs[self.presses[i + 1][0]] - 0.01
        while t < limit:
            if t < own_to:
                hold = start is not None and start <= t < start + self.tap
            else:
                hold = t < n and inputs[t]
            s = eng.step(s, hold)
            t += 1
            x, dead, _ = eng.info(s)
            if dead:
                return False
            if x >= self.goal or (stop_x is not None and x >= stop_x):
                return True
            if not last and t >= next_end:
                stood = stood + 1 if eng.on_ground(s) else 0
                if stood >= LAND_TICKS:
                    return True
        return True

    def window(self, i: int) -> dict:
        a, b = self.presses[i]
        lo, hi = self.span(i)
        row = {"index": i, "tick": a, "t_s": round(a / 240.0, 3), "x": round(self.xs[a], 1),
               "block": round(self.xs[a] / BLOCK, 1), "saved_press_ticks": b - a,
               "mode_when_the_saved_press_ends": self.modes[min(b, len(self.modes) - 1)]}
        row["required"] = not self.alive(i, None)
        if not row["required"]:
            row["class"] = "optional"
            return row
        if lo <= a <= hi and self.alive(i, a):
            early = 0
            while early < MAX_SHIFT and a - early - 1 >= lo and self.alive(i, a - early - 1):
                early += 1
            late = 0
            while late < MAX_SHIFT and a + late + 1 <= hi and self.alive(i, a + late + 1):
                late += 1
            ticks = early + late + 1
            row.update({"class": "tap", "tap_ticks": ticks, "tap_ms": ms(ticks), "early_ticks": early,
                        "late_ticks": late, "early_ms": ms(early), "late_ms": ms(late),
                        "capped": early >= MAX_SHIFT or late >= MAX_SHIFT, "passes": ticks >= NEED_TICKS})
            # the same tap judged on its own obstacle only (up to where the next saved press starts)
            e2 = early
            while e2 < MAX_SHIFT and a - e2 - 1 >= lo and self.alive(i, a - e2 - 1, True):
                e2 += 1
            l2 = late
            while l2 < MAX_SHIFT and a + l2 + 1 <= hi and self.alive(i, a + l2 + 1, True):
                l2 += 1
            row.update({"own_obstacle_ticks": e2 + l2 + 1, "own_obstacle_ms": ms(e2 + l2 + 1),
                        "narrowed_by_the_next_saved_press": (e2 + l2 + 1) >= NEED_TICKS > ticks})
            return row
        row["class"] = "hold" if b - a > self.tap else "no_tap"
        if row["class"] == "no_tap":
            row.update({"tap_ticks": 0, "tap_ms": 0.0, "early_ticks": 0, "late_ticks": 0, "passes": False})
        # a tap somewhere else between the neighbours: reported, never counted as this press's window
        ok = [t for t in range(max(lo, a - MAX_SHIFT), min(hi, a + MAX_SHIFT) + 1) if t != a and self.alive(i, t)]
        if ok:
            near = min(ok, key=lambda t: abs(t - a))
            run = [near]
            while run[0] - 1 in ok:
                run.insert(0, run[0] - 1)
            while run[-1] + 1 in ok:
                run.append(run[-1] + 1)
            row["tap_elsewhere"] = {"nearest_start_offset_ticks": near - a, "run_ticks": len(run),
                                    "run_ms": ms(len(run)), "run_offsets": [run[0] - a, run[-1] - a]}
        else:
            row["tap_elsewhere"] = None
        return row

    def pure_cube(self, i: int) -> bool:
        """Press i starts as a cube and the player is a cube on every tick it is held, the tick of the release
        included. A press that starts as a cube and is still down in a ship (a hold into a portal) is not."""
        a, b = self.presses[i]
        return all(self.modes[t] == "cube" for t in range(a, min(b, len(self.modes) - 1) + 1))

    def crosses_mode(self, i: int) -> bool:
        return self.modes[self.presses[i][0]] == "cube" and not self.pure_cube(i)

    def _where(self, i: int) -> dict:
        a, b = self.presses[i]
        return {"index": i, "tick": a, "t_s": round(a / 240.0, 3), "block": round(self.xs[a] / BLOCK, 1),
                "saved_press_ticks": b - a,
                "mode_when_the_saved_press_ends": self.modes[min(b, len(self.modes) - 1)]}

    def baseline(self) -> tuple[list[bool], dict]:
        """Every pure cube press made exactly the tap: a longer one cut, a shorter one lengthened, and at least one
        released tick kept before the next press. A press that starts as a cube and is still held in another mode
        (the hold into a ship portal) is left exactly as saved and listed, as are the presses of other modes."""
        out = list(self.inputs)
        shortened, extended, capped, crossing, changed = [], [], 0, [], []
        for i, (a, b) in enumerate(self.presses):
            if self.modes[a] != "cube":
                continue
            if not self.pure_cube(i):
                crossing.append(self._where(i))
                continue
            end = a + self.tap
            nxt = self.presses[i + 1][0] if i + 1 < len(self.presses) else len(out) + 1
            if end > nxt - 1:                                     # one released tick before the next press
                end, capped = nxt - 1, capped + 1
            end = min(end, len(out))
            if end < b:
                shortened.append(self._where(i))
                out[end:b] = [False] * (b - end)
            elif end > b:
                extended.append(self._where(i))
                out[b:end] = [True] * (end - b)
            if end != b:
                changed.append(self._where(i))
        eng, s = self.eng, self.eng.initial()
        res = {"cube_presses_cut_to_the_tap": len(shortened), "cube_presses_lengthened_to_the_tap": len(extended),
               "taps_kept_shorter_for_a_released_tick": capped,
               "mode_crossing_presses_left_as_saved": len(crossing),
               "cut_presses": shortened, "lengthened_presses": extended, "mode_crossing_presses": crossing,
               "status": "alive"}
        for t in range(len(out) + CAP_TICKS):
            x, dead, mode = eng.info(s)
            if dead:
                res.update({"status": "dead", "dead_at_tick": t, "dead_at_s": round(t / 240.0, 3),
                            "dead_at_x": round(x, 1), "dead_at_block": round(x / BLOCK, 1), "mode": mode,
                            "last_cut_press_before_the_death": next((c for c in reversed(shortened) if c["tick"] <= t), None),
                            "last_changed_press_before_the_death": next((c for c in reversed(changed) if c["tick"] <= t), None)})
                break
            if x >= self.goal:
                break
            s = eng.step(s, t < len(out) and out[t])
        return out, res


def measure(level, inputs: list[bool], goal_x: float | None = None, engine: str = "auto", eng=None,
            tap: int = TAP_TICKS) -> dict:
    """The short-tap measure alone, for one level and its saved inputs. ``eng``: an engine object with
    ``initial``, ``step``, ``info`` and ``on_ground`` (tests pass a small one of their own)."""
    if eng is None:
        from gdmaker import playability, sim
        eng = playability._Engine(level, engine)
        goal_x = goal_x if goal_x is not None else level.length_x + sim.GOAL_MARGIN
    run = _Run(eng, inputs, float(goal_x), tap)
    # pure cube presses only: a press held from a cube into a ship is a flying input, not a cube tap
    rows = [run.window(i) for i in range(len(run.presses)) if run.pure_cube(i)]
    crossing = [run._where(i) for i in range(len(run.presses)) if run.crosses_mode(i)]
    _, base = run.baseline()
    return {"saved_inputs_replay": "alive" if run.saved_dead_at is None else f"dead at tick {run.saved_dead_at}",
            "presses": len(run.presses), "cube_presses": len(rows), "rows": rows, "baseline": base,
            "mode_crossing_presses": crossing,
            "summary": {**summarise(rows), "mode_crossing_presses_not_measured": len(crossing)}}


def summarise(rows: list[dict]) -> dict:
    taps = [r for r in rows if r["class"] in ("tap", "no_tap")]
    under = [r for r in taps if not r["passes"]]
    holds = [r for r in rows if r["class"] == "hold"]
    win = sorted(r["tap_ticks"] for r in taps)
    return {"required_cube_presses": len(taps) + len(holds),
            "optional_cube_presses": sum(r["class"] == "optional" for r in rows),
            "ordinary_taps_compared": len(taps),
            "tap_window_min_ticks": win[0] if win else None, "tap_window_min_ms": ms(win[0]) if win else None,
            "tap_window_median_ms": ms(win[len(win) // 2]) if win else None,
            "taps_under_17_ticks": len(under),
            "share_under_17_ticks": round(len(under) / len(taps), 3) if taps else None,
            "taps_under_17_ticks_on_their_own_obstacle": sum(r.get("own_obstacle_ticks", 0) < NEED_TICKS for r in taps),
            "taps_under_17_ticks_only_because_the_next_saved_press_is_fixed":
                sum(bool(r.get("narrowed_by_the_next_saved_press")) for r in under),
            "taps_with_no_working_tap_at_the_saved_start": sum(r["class"] == "no_tap" for r in taps),
            "hold_only_presses": len(holds),
            "hold_only_presses_with_a_tap_elsewhere": sum(bool(r.get("tap_elsewhere")) for r in holds)}


def compare(level, inputs: list[bool], goal_x: float, rows: list[dict]) -> dict:
    """The saved-route window and the comfortable window of the same presses, added to ``rows`` in place."""
    from gdmaker import playability as P
    raw = {p.start_tick: p for p in P.timing_windows(level, inputs, goal_x=goal_x).presses}
    for r in rows:
        p = raw.get(r["tick"])
        r["saved_route_ms"] = round(p.window_ms, 1) if p else None
        r["saved_route_required"] = bool(p.required) if p else None
    one = P.comfortable(level, inputs, goal_x=goal_x, sweeps=1)
    out = {"comfortable_one_pass": "none"}
    if one is not None:
        _new, rep, replays = one
        eng = P._Engine(level, "auto")
        st, modes = eng.initial(), []
        for hold in inputs:
            modes.append(eng.info(st)[2])
            st = eng.step(st, hold)
        taps = [(a, b) for a, b in P.press_intervals(inputs) if modes[a] in P.MOVABLE_MODES]
        by_tick = {taps[p.index][0]: p for p in rep.presses if p.index < len(taps)}
        for r in rows:
            p = by_tick.get(r["tick"])
            if p is None:
                r["comfortable_ms"] = None
                continue
            r["comfortable_required"] = bool(p.required)
            r["comfortable_ms"] = round(p.window_ms, 1) if p.required else None
            r["comfortable_dropped_the_press"] = not p.required
            r["comfortable_start_shift_ticks"] = p.start_tick - r["tick"]
            r["comfortable_press_ticks"] = p.end_tick - p.start_tick
            r["comfortable_held_longer_than_saved"] = (p.end_tick - p.start_tick) > r["saved_press_ticks"]
            r["comfortable_kept_the_search_moment"] = not p.retimed
        req = rep.required({"cube"})
        out = {"comfortable_one_pass": "replays" if replays else "does not replay in one go",
               "comfortable_one_pass_min_ms_cube": round(min(p.window_ms for p in req), 1) if req else None}
    two = P.comfortable(level, inputs, goal_x=goal_x)
    if two is not None:
        req = two[1].required({"cube"})
        out["comfortable_as_the_validator_min_ms_cube"] = round(min(p.window_ms for p in req), 1) if req else None
        out["comfortable_as_the_validator_required_cube_presses"] = len(req)
    return out


def disagreements(rows: list[dict]) -> dict:
    """Presses on which the measures part: comfortable says 70 ms or more, the tap says less (or hold only)."""
    need = NEED_MS
    comfy_ok = [r for r in rows if r.get("comfortable_ms") is not None and r["comfortable_ms"] >= need]
    tight = [r for r in comfy_ok if r["class"] in ("tap", "no_tap") and not r["passes"]]
    held = [r for r in comfy_ok if r["class"] == "hold"]
    dropped = [r for r in rows if r.get("comfortable_dropped_the_press") and r["class"] != "optional"]
    saved_tight = [r for r in rows if r["class"] == "tap" and r["passes"] and r.get("saved_route_ms") is not None
                   and r["saved_route_ms"] < need]
    pick = lambda rs: [{k: r.get(k) for k in ("index", "t_s", "block", "class", "tap_ms", "early_ms", "late_ms",
                                               "own_obstacle_ms", "saved_route_ms", "comfortable_ms", "comfortable_start_shift_ticks",
                                               "comfortable_held_longer_than_saved")} for r in rs]
    return {"comfortable_70_ms_or_more_but_tap_under_70_ms": {"count": len(tight), "presses": pick(tight)},
            "comfortable_70_ms_or_more_but_hold_only": {"count": len(held), "presses": pick(held)},
            "required_for_the_tap_but_dropped_by_comfortable": {"count": len(dropped), "presses": pick(dropped)},
            "saved_route_under_70_ms_but_tap_70_ms_or_more": {"count": len(saved_tight),
                                                              "presses": pick(saved_tight)[:40]}}


def one_level(job: tuple) -> dict:
    folder, feedback = job
    import s7_benchmarks as B
    from gdmaker import sim
    t0 = time.perf_counter()
    item = B.load(Path(folder))
    level, val, rep = item["level"], item["validation"], item["report"]
    inputs = B.inputs_of(val)
    goal = float((val.get("search") or {}).get("goal_x") or level.length_x + sim.GOAL_MARGIN)
    m = measure(level, inputs, goal_x=goal)
    rows = m["rows"]
    if m["baseline"]["status"] == "dead":                 # why: the Python engine names the killer
        from gdmaker import playability as P
        run = _Run(P._Engine(level, "auto"), inputs, goal)
        tr = sim.replay(level, run.baseline()[0])
        obj = level.objects[tr.death_object] if tr.death_object is not None else None
        m["baseline"].update({"cause": tr.death_cause,
                              "killed_by": None if obj is None else
                              {"object_id": obj.id, "x": obj.x, "y": obj.y, "scale": getattr(obj, "scale", None)}})
    cmp_ = compare(level, inputs, goal, rows)
    s = m["summary"]
    sync = rep.get("sync") or {}
    saved_win = [t["window_ms"] for t in sync.get("taps") or [] if t.get("window_ms") is not None]
    req = [r for r in rows if r["class"] != "optional"]
    sim_ok = bool(val.get("playable")) and m["saved_inputs_replay"] == "alive"
    passes = (m["baseline"]["status"] == "alive" and s["taps_under_17_ticks"] == 0 and s["hold_only_presses"] == 0)
    own_tight = [r for r in rows if r["class"] in ("tap", "no_tap") and r.get("own_obstacle_ticks", 0) < NEED_TICKS]
    need = NEED_MS
    return {
        "name": rep.get("name") or Path(folder).name, "folder": str(folder).replace("\\", "/"),
        "file": item["file"].name, "generator": "s7-direct" if rep.get("s7_direct_log") else "design",
        "sim_playable": sim_ok,
        "sim_playable_note": f"validator verdict as saved (band {val.get('band')}: {val.get('verdict')}), "
                             f"saved inputs replayed here: {m['saved_inputs_replay']}",
        "passes_playtest_checks": passes,
        "passes_playtest_checks_note": "experimental short-tap check: the all-taps replay is alive, every required "
                                       "ordinary cube tap has 17 start ticks or more, and no cube press needs the "
                                       "button held. Not a band, not used by any generator.",
        "actual_player_feedback": feedback or "unplayed",
        "short_tap": {**s, "baseline_all_cube_presses_as_taps": m["baseline"],
                      "mode_crossing_presses": m["mode_crossing_presses"],
                      "presses_on_the_saved_route": m["presses"], "cube_presses_on_the_saved_route": m["cube_presses"]},
        "saved_route": {"as_saved_in_the_report_sync": {
                            "required_taps": sync.get("required_taps"),
                            "tightest_ms": min(saved_win) if saved_win else None,
                            "under_70_ms": sum(w < 70 for w in saved_win),
                            "share_under_70_ms": round(sum(w < 70 for w in saved_win) / len(saved_win), 3) if saved_win else None},
                        "recomputed_on_the_matched_presses": _stats([r.get("saved_route_ms") for r in req], need)},
        "comfortable": {**cmp_, "one_pass_on_the_matched_presses":
                        _stats([r.get("comfortable_ms") for r in req if r.get("comfortable_ms") is not None], need),
                        "matched_presses_comfortable_dropped": sum(bool(r.get("comfortable_dropped_the_press")) for r in req),
                        "matched_presses_comfortable_held_longer": sum(bool(r.get("comfortable_held_longer_than_saved")) for r in req),
                        "how_comfortable_presses_where_it_holds_longer": shift_stats(rows)},
        "disagreements": disagreements(rows),
        "tap_windows_by_kind": {
            "note": "tap_ms is a sequence window (next saved press fixed); own_obstacle_ms is the obstacle alone",
            "under_70_ms_on_the_own_obstacle": len(own_tight),
            "under_70_ms_only_in_sequence": s["taps_under_17_ticks_only_because_the_next_saved_press_is_fixed"],
            "share_under_70_ms_on_the_own_obstacle":
                round(len(own_tight) / s["ordinary_taps_compared"], 3) if s["ordinary_taps_compared"] else None},
        "opening_first_required_cube_presses": [
            {k: r.get(k) for k in ("index", "t_s", "block", "class", "tap_ms", "early_ms", "late_ms", "passes",
                                   "own_obstacle_ms", "narrowed_by_the_next_saved_press", "saved_route_ms",
                                   "comfortable_ms", "comfortable_start_shift_ticks",
                                   "comfortable_press_ticks", "saved_press_ticks", "tap_elsewhere")} for r in req[:5]],
        "presses": rows,
        "seconds": round(time.perf_counter() - t0, 1),
    }


def shift_stats(rows: list[dict]) -> dict:
    """How ``comfortable`` presses where it holds the button longer than the saved route: ticks earlier than the
    saved start (positive = earlier) and ticks held, as median, mean, min and max, on two named subsets."""
    def of(rs):
        early = sorted(-r["comfortable_start_shift_ticks"] for r in rs)
        held = sorted(r["comfortable_press_ticks"] for r in rs)
        d = lambda v: None if not v else {"median": _median(v), "mean": round(sum(v) / len(v), 1),
                                          "min": v[0], "max": v[-1]}
        return {"presses": len(rs), "ticks_earlier_than_saved": d(early), "ticks_held": d(held)}
    longer = [r for r in rows if r["class"] != "optional" and r.get("comfortable_ms") is not None
              and r.get("comfortable_held_longer_than_saved")]
    tight = [r for r in longer if r["class"] in ("tap", "no_tap") and not r["passes"]
             and r["comfortable_ms"] >= NEED_MS]
    return {"all_required_presses_comfortable_holds_longer": of(longer),
            "of_those_comfortable_70_ms_or_more_and_tap_under_70_ms": of(tight)}


def _median(v: list) -> float:
    n = len(v)
    return v[n // 2] if n % 2 else round((v[n // 2 - 1] + v[n // 2]) / 2, 1)


def _stats(values: list, need: float) -> dict:
    v = sorted(x for x in values if x is not None)
    return {"presses": len(v), "min_ms": v[0] if v else None, "median_ms": v[len(v) // 2] if v else None,
            "under_70_ms": sum(x < need for x in v),
            "share_under_70_ms": round(sum(x < need for x in v) / len(v), 3) if v else None}


def table(levels: list[dict]) -> str:
    head = ["level", "sim playable", "passes tap check", "player feedback", "all-taps replay", "cut / lengthened / mode-crossing kept", "required cube presses",
            "ordinary taps", "tap min ms", "taps < 70 ms", "share", "hold only", "< 70 ms on own obstacle", "saved route min ms",
            "saved route < 70 ms", "comfortable (1 pass) min ms", "comfortable < 70 ms",
            "comfortable (validator) min ms"]
    lines = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    for L in levels:
        s, b = L["short_tap"], L["short_tap"]["baseline_all_cube_presses_as_taps"]
        sr, co = L["saved_route"]["recomputed_on_the_matched_presses"], L["comfortable"]
        base = "alive" if b["status"] == "alive" else f"dead at {b['dead_at_s']} s (block {b['dead_at_block']}, {b.get('mode')})"
        lines.append("| " + " | ".join(str(x) for x in [
            L["name"], L["sim_playable"], L["passes_playtest_checks"], L["actual_player_feedback"], base,
            f"{b['cube_presses_cut_to_the_tap']} / {b['cube_presses_lengthened_to_the_tap']} / {b['mode_crossing_presses_left_as_saved']}",
            s["required_cube_presses"], s["ordinary_taps_compared"], s["tap_window_min_ms"], s["taps_under_17_ticks"],
            s["share_under_17_ticks"], s["hold_only_presses"], s["taps_under_17_ticks_on_their_own_obstacle"], sr["min_ms"], sr["under_70_ms"],
            co["one_pass_on_the_matched_presses"]["min_ms"], co["one_pass_on_the_matched_presses"]["under_70_ms"],
            co.get("comfortable_as_the_validator_min_ms_cube")]) + " |")
    return "\n".join(lines) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("folders", nargs="+", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--summary", type=Path, default=None, help="also write the table as markdown")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--feedback", action="append", default=[], metavar="FOLDER=TEXT",
                    help="what a player said about a level (default: unplayed)")
    args = ap.parse_args()
    fb = dict(x.split("=", 1) for x in args.feedback)
    for f in args.folders:
        if args.out.resolve().is_relative_to(f.resolve()):
            ap.error("--out must not lie inside a run folder")
    jobs = [(str(f), fb.get(f.name)) for f in args.folders]
    t0 = time.perf_counter()
    if args.workers > 1 and len(jobs) > 1:
        from multiprocessing import Pool
        with Pool(min(args.workers, len(jobs))) as pool:
            levels = pool.map(one_level, jobs, chunksize=1)
    else:
        levels = [one_level(j) for j in jobs]
    report = {
        "what": "ordinary short taps on finished levels, press by press (TASK-011 part A)",
        "definitions": {
            "tap_ticks": TAP_TICKS, "need_ticks": NEED_TICKS, "need_ms": ms(NEED_TICKS), "tick_ms": round(TICK_MS, 4),
            "land_ticks": LAND_TICKS, "cap_ticks_after_the_next_press": CAP_TICKS, "max_shift_ticks": MAX_SHIFT,
            "window": "unbroken run of start ticks that contains the saved start, inclusive: early + late + 1",
            "check_point": "alive when the player has stood for land_ticks after the NEXT saved press ended "
                           "(cap_ticks at most; the goal for the last press); every other input as saved",
            "classes": {"tap": "a tap at the saved start works", "hold": "it does not and the saved press was longer "
                        "than the tap: kept out of the tap comparison", "no_tap": "it does not and the saved press "
                        "was a tap: window 0, counted as failed", "optional": "the player lives without the press"},
            "baseline": "every pure cube press made exactly tap_ticks long (cut or lengthened, one released tick "
                        "before the next press); presses of other modes and presses held from a cube into another "
                        "mode (mode_crossing_presses) are left as saved",
            "cube_press": "a press during which the player is a cube on every held tick and at the release",
            "own_obstacle_ms": "the tap's window judged only up to where the next saved press starts; tap_ms judges "
                               "to the check point with the next press fixed at its saved tick (a sequence window)",
            "saved_route_ms": "playability.timing_windows on the saved inputs (widest range, saved press length, "
                              "checked up to the next press only)",
            "comfortable_ms": "playability.comfortable with one pass, matched to the saved press by its place among "
                              "the tap presses; None where comfortable dropped the press",
            "passes_playtest_checks": "experimental; see each level's note"},
        "levels": levels, "table_markdown": table(levels), "seconds": round(time.perf_counter() - t0, 1)}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=1), encoding="utf-8")
    if args.summary:
        args.summary.write_text(report["table_markdown"], encoding="utf-8")
    print(report["table_markdown"])
    print(f"wrote {args.out} in {report['seconds']} s")


if __name__ == "__main__":
    main()
