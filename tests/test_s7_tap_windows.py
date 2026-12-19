"""scripts/s7_tap_windows.py: the short-tap window of a press (TASK-011, part A).

The rules of the measure are tested on a toy engine whose obstacles are written as rules on the presses (so each
case is exact and needs no simulator); two real fixtures (a single spike, a triple spike on the 30-unit grid) are
played in the simulator."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import s7_tap_windows as T  # noqa: E402

AIR = 60          # ticks the toy player is in the air after a press


class Toy:
    """x = tick, always a cube. A gate ``(tick, rule)`` kills the player at that tick unless ``rule(presses)`` holds;
    ``presses`` are the (start, end) of every press so far (end None while the button is still down)."""

    def __init__(self, gates):
        self.gates = dict(gates)

    def initial(self):
        return (0, (), False)                      # tick, presses, dead

    def step(self, s, hold):
        t, presses, dead = s
        down = bool(presses) and presses[-1][1] is None
        if hold and not down:
            presses = presses + ((t, None),)
        elif not hold and down:
            presses = presses[:-1] + ((presses[-1][0], t),)
        rule = self.gates.get(t)
        dead = dead or (rule is not None and not rule(presses))
        return (t + 1, presses, dead)

    def info(self, s):
        return float(s[0]), s[2], "cube"

    def on_ground(self, s):
        return not s[1] or s[0] - s[1][-1][0] >= AIR


def inputs(n, *presses):
    out = [False] * n
    for a, b in presses:
        out[a:b] = [True] * (b - a)
    return out


def started_in(*ranges):
    return lambda presses: any(lo <= a <= hi for a, _ in presses for lo, hi in ranges)


def test_a_wide_gap_passes_and_its_margins_are_exact():
    eng = Toy({100: started_in((60, 99))})
    m = T.measure(None, inputs(300, (70, 74)), goal_x=290.0, eng=eng)
    (row,) = m["rows"]
    assert (row["class"], row["required"]) == ("tap", True)
    assert (row["early_ticks"], row["late_ticks"], row["tap_ticks"]) == (10, 29, 40)
    assert row["tap_ms"] == pytest.approx(40 * 1000 / 240, abs=0.05) and row["passes"]
    assert m["baseline"]["status"] == "alive" and m["summary"]["taps_under_17_ticks"] == 0


def test_seventeen_start_ticks_is_the_pass_mark():
    for width, passes in ((17, True), (16, False)):
        eng = Toy({100: started_in((80, 80 + width - 1))})
        (row,) = T.measure(None, inputs(300, (85, 89)), goal_x=290.0, eng=eng)["rows"]
        assert (row["tap_ticks"], row["passes"]) == (width, passes)


def test_only_the_run_that_holds_the_saved_start_counts():
    """Two separate ranges of start ticks work; the saved press sits in the narrow one."""
    eng = Toy({100: started_in((60, 64), (75, 99))})
    m = T.measure(None, inputs(300, (62, 66)), goal_x=290.0, eng=eng)
    (row,) = m["rows"]
    assert (row["class"], row["early_ticks"], row["late_ticks"], row["tap_ticks"]) == ("tap", 2, 2, 5)
    assert not row["passes"] and m["summary"]["taps_under_17_ticks"] == 1


def test_a_death_after_the_next_press_is_not_a_working_start_tick():
    """The first tap clears its own gate from 60 to 99, but started after tick 75 it makes the player die at
    tick 200, after the second saved press (150) has been made. Only 60..75 count."""
    def second(presses):
        return presses[0][0] <= 75 and any(130 <= a <= 190 for a, _ in presses)
    eng = Toy({100: started_in((60, 99)), 200: second})
    m = T.measure(None, inputs(400, (70, 74), (150, 154)), goal_x=390.0, eng=eng)
    first = m["rows"][0]
    assert (first["early_ticks"], first["late_ticks"], first["tap_ticks"]) == (10, 5, 16)
    assert not first["passes"]
    # judged on its own obstacle alone (what timing_windows looks at) it is 40 ticks wide
    assert first["own_obstacle_ticks"] == 40 and first["narrowed_by_the_next_saved_press"]
    assert m["summary"]["taps_under_17_ticks_only_because_the_next_saved_press_is_fixed"] == 1
    assert m["summary"]["taps_under_17_ticks_on_their_own_obstacle"] == 0


def test_a_press_that_must_be_held_is_a_hold_and_left_out_of_the_tap_comparison():
    def held_over_100(presses):
        return any(a <= 92 and (b is None or b > 100) for a, b in presses)
    eng = Toy({100: held_over_100, 200: started_in((150, 190))})
    m = T.measure(None, inputs(400, (90, 104), (160, 164)), goal_x=390.0, eng=eng)
    hold, tap = m["rows"]
    assert hold["class"] == "hold" and hold["tap_elsewhere"] is None and "passes" not in hold
    assert tap["class"] == "tap" and tap["passes"]
    s = m["summary"]
    assert (s["hold_only_presses"], s["ordinary_taps_compared"], s["taps_under_17_ticks"]) == (1, 1, 0)
    assert s["required_cube_presses"] == 2
    # the all-taps replay cuts the hold to four ticks and dies at its gate
    b = m["baseline"]
    assert b["status"] == "dead" and b["dead_at_tick"] == 101 and b["cube_presses_cut_to_the_tap"] == 1
    assert b["last_cut_press_before_the_death"]["tick"] == 90


def test_a_tap_that_only_works_at_another_moment_is_reported_and_not_counted():
    def rule(presses):                                    # held over tick 100, or a tap started at 96..99
        return any((a <= 92 and (b is None or b > 100)) or 96 <= a <= 99 for a, b in presses)
    eng = Toy({100: rule})
    (row,) = T.measure(None, inputs(300, (90, 104)), goal_x=290.0, eng=eng)["rows"]
    assert row["class"] == "hold"
    assert row["tap_elsewhere"] == {"nearest_start_offset_ticks": 6, "run_ticks": 4,
                                    "run_ms": pytest.approx(16.7, abs=0.05), "run_offsets": [6, 9]}


def test_an_unneeded_press_is_optional_and_a_tap_leaves_a_released_tick_on_both_sides():
    eng = Toy({100: started_in((60, 99))})
    run = T._Run(eng, inputs(300, (20, 24), (70, 74)), 290.0)
    assert run.span(0) == (0, 65)          # ends at tick 69 at the latest: tick 69 released before press 2 at 70
    assert run.span(1)[0] == 25            # tick 24 released after press 1
    rows = [run.window(i) for i in range(2)]
    assert rows[0]["class"] == "optional" and rows[1]["class"] == "tap"
    # the first press could do the second one's work, so the second is still needed only where the first is early
    assert T.summarise(rows)["optional_cube_presses"] == 1


class ShipFrom(Toy):
    """The toy with a ship portal: the player is a ship from tick ``portal`` on."""

    def __init__(self, gates, portal):
        super().__init__(gates)
        self.portal = portal

    def info(self, s):
        return float(s[0]), s[2], "cube" if s[0] < self.portal else "ship"


def test_a_press_held_from_a_cube_into_a_ship_is_left_as_saved_and_is_not_a_cube_tap():
    """Review r12, finding 1. The press starts at tick 95 as a cube and is still down at tick 110, ten ticks
    into the ship: the ship dies unless the button is down there. The all-taps replay must not cut it."""
    def down_at_110(presses):
        return any(a <= 110 and (b is None or b > 110) for a, b in presses)
    eng = ShipFrom({100: started_in((60, 99)), 110: down_at_110, 200: started_in((150, 199))}, portal=100)
    m = T.measure(None, inputs(400, (70, 74), (95, 120), (160, 170)), goal_x=390.0, eng=eng)
    b = m["baseline"]
    assert b["status"] == "alive"
    assert (b["mode_crossing_presses_left_as_saved"], b["cube_presses_cut_to_the_tap"]) == (1, 0)
    assert b["mode_crossing_presses"][0]["tick"] == 95
    assert b["mode_crossing_presses"][0]["mode_when_the_saved_press_ends"] == "ship"
    run = T._Run(eng, inputs(400, (70, 74), (95, 120), (160, 170)), 390.0)
    assert run.baseline()[0][95:120] == [True] * 25          # every held tick is still held
    # it is not among the cube presses that are measured, and it is counted on its own
    assert [r["tick"] for r in m["rows"]] == [70]
    assert m["cube_presses"] == 1 and m["summary"]["mode_crossing_presses_not_measured"] == 1
    assert [c["tick"] for c in m["mode_crossing_presses"]] == [95]
    # the ship press at 160 is neither a cube press nor a crossing one, and stays as saved
    assert run.baseline()[0][160:170] == [True] * 10


def test_a_press_that_ends_before_the_portal_is_still_a_cube_tap():
    eng = ShipFrom({100: started_in((60, 99))}, portal=100)
    m = T.measure(None, inputs(300, (70, 80)), goal_x=290.0, eng=eng)
    assert [r["tick"] for r in m["rows"]] == [70] and m["mode_crossing_presses"] == []
    assert m["baseline"]["cube_presses_cut_to_the_tap"] == 1


def test_a_saved_press_shorter_than_the_tap_is_lengthened_to_the_tap_in_the_all_taps_replay():
    """Review r12, finding 1. One-tick presses (Werq s7 v1) were replayed as one-tick presses while the sweep
    measured four-tick taps. Gate 100 lets through only a press of four ticks or more."""
    def four_ticks(presses):
        return any(60 <= a <= 99 and b is not None and b - a >= T.TAP_TICKS for a, b in presses)
    eng = Toy({100: four_ticks})
    run = T._Run(eng, inputs(300, (70, 71)), 290.0)
    out, b = run.baseline()
    assert out[69:76] == [False, True, True, True, True, False, False]
    assert (b["cube_presses_lengthened_to_the_tap"], b["cube_presses_cut_to_the_tap"]) == (1, 0)
    assert b["status"] == "alive" and b["lengthened_presses"][0]["saved_press_ticks"] == 1
    # the saved one-tick press itself dies at the gate: the replay is of four-tick taps, as the sweep is
    assert T._Run(eng, inputs(300, (70, 71)), 290.0).saved_dead_at is not None


def test_a_lengthened_tap_keeps_a_released_tick_before_the_next_press():
    eng = Toy({})
    out, b = T._Run(eng, inputs(300, (70, 71), (73, 83)), 290.0).baseline()
    assert out[70:78] == [True, True, False, True, True, True, True, False]      # 70-71, released 72, 73-76
    assert b["taps_kept_shorter_for_a_released_tick"] == 1
    assert (b["cube_presses_lengthened_to_the_tap"], b["cube_presses_cut_to_the_tap"]) == (1, 1)


def test_the_way_comfortable_presses_is_reported_with_its_subset_and_statistic():
    """Review r12, finding 4: median and mean, on named subsets."""
    def row(shift, held, tap_ticks, comfy=100.0):
        return {"class": "tap", "passes": tap_ticks >= T.NEED_TICKS, "tap_ticks": tap_ticks, "comfortable_ms": comfy,
                "comfortable_held_longer_than_saved": True, "comfortable_start_shift_ticks": shift,
                "comfortable_press_ticks": held}
    rows = [row(-40, 30, 5), row(-50, 40, 6), row(-90, 20, 40), {"class": "optional"},
            {"class": "tap", "passes": False, "tap_ticks": 3, "comfortable_ms": 100.0,
             "comfortable_held_longer_than_saved": False, "comfortable_start_shift_ticks": 0,
             "comfortable_press_ticks": 4}]
    st = T.shift_stats(rows)
    every, tight = st["all_required_presses_comfortable_holds_longer"], \
        st["of_those_comfortable_70_ms_or_more_and_tap_under_70_ms"]
    assert every["presses"] == 3 and every["ticks_earlier_than_saved"] == {"median": 50, "mean": 60.0, "min": 40, "max": 90}
    assert tight["presses"] == 2 and tight["ticks_earlier_than_saved"]["median"] == 45.0
    assert tight["ticks_held"] == {"median": 35.0, "mean": 35.0, "min": 30, "max": 40}


# ---------------------------------------------------------------- the simulator
def _simulator():
    sim = pytest.importorskip("gdmaker.sim")
    try:
        sim._gdgen()
    except sim.SimulatorUnavailable as e:
        pytest.skip(str(e))
    return sim


N_TICKS = 520


def _one_tap(start):
    return inputs(N_TICKS, (start, start + T.TAP_TICKS))


def _working_starts(sim, level):
    """Every start tick at which one tap alone gets the player through, found by replaying each one on the Python
    engine: the measure is not used here."""
    ok = [t for t in range(120, 330) if not sim.replay(level, _one_tap(t), extra_ticks=120).dead]
    assert ok and ok == list(range(ok[0], ok[-1] + 1)), "one unbroken run expected"
    return ok


@pytest.mark.sim
def test_a_single_spike_has_a_wide_tap_window_with_exact_edges():
    sim = _simulator()
    from gdmaker.ir import LevelBuilder
    level = LevelBuilder().add("spike", 12).add("block", 20, 8).build()      # the block, out of reach, only gives the level its length
    ok = _working_starts(sim, level)
    a = ok[len(ok) // 3]
    m = T.measure(level, _one_tap(a))
    assert m["saved_inputs_replay"] == "alive" and m["baseline"]["status"] == "alive"
    (row,) = m["rows"]
    assert row["class"] == "tap" and row["passes"] and not row["capped"]
    assert (row["early_ticks"], row["late_ticks"], row["tap_ticks"]) == (a - ok[0], ok[-1] - a, len(ok))
    assert row["tap_ticks"] >= T.NEED_TICKS and row["own_obstacle_ticks"] == len(ok)


@pytest.mark.sim
def test_a_triple_spike_on_the_grid_fails_the_tap_check():
    """Three spikes on the 30-unit grid: a 46 ms window at 1x (CLAUDE.md, physics facts), under the 70 ms mark."""
    sim = _simulator()
    from gdmaker.ir import LevelBuilder
    level = LevelBuilder().fill("spike", range(12, 15)).add("block", 22, 8).build()
    ok = _working_starts(sim, level)
    a = ok[len(ok) // 2]
    m = T.measure(level, _one_tap(a))
    (row,) = m["rows"]
    assert row["class"] == "tap" and row["tap_ticks"] == len(ok) and not row["passes"]
    assert 8 <= len(ok) <= 13                                   # 46 ms is 11 ticks
    assert m["summary"]["taps_under_17_ticks"] == 1 and m["summary"]["tap_window_min_ms"] < 70
