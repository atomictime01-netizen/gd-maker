"""Structural metrics (hazard runs, mode segments) and human timing windows."""
import pytest

from gdmaker import metrics
from gdmaker.ir import LevelBuilder


def test_hazard_runs_floor_ceiling_and_assists():
    b = LevelBuilder()
    b.fill("spike", range(10, 13))                     # 3 spikes on the ground: unassisted
    b.add("yellow_pad", 20).fill("spike", range(23, 27))   # pad, then 4 spikes: pad-assisted
    b.fill("spike", range(40, 46)).add("yellow_orb", 42, 2)  # 6 spikes under an orb: orb-assisted
    b.fill("block", range(50, 60), row=4).fill("spike", (55, 56), row=3, rotation=180)  # ceiling spikes
    b.add("spike", 70, 5)                              # floating spike (no support): not a run
    runs = metrics.hazard_runs(b.build())
    got = [(r.count, r.ceiling, r.assist) for r in runs]
    assert got == [(3, False, None), (4, False, "pad"), (6, False, "orb"), (2, True, None)]
    assert runs[0].ms == pytest.approx(90 / 311.58 * 1000)


def test_segments_follow_portals():
    b = LevelBuilder().add("speed_2x", 10, 1).add("ship_portal", 20, 1).add("cube_portal", 40, 1)
    segs = metrics.segments(b.build())
    assert [(s.mode, s.speed) for s in segs] == [("cube", "1x"), ("cube", "2x"), ("ship", "2x"), ("cube", "2x")]


def test_summary_runs_on_any_level():
    s = metrics.summary(LevelBuilder().fill("spike", range(10, 13)).build())
    assert s["cube_max_run_unassisted_count"] == 3
    assert s["mode_changes"] == 0


@pytest.mark.sim
def test_timing_windows_flag_the_m1_frame_perfect_input():
    """Section A of the first M1 test level: the jump onto the yellow pad had a 12 ms window (playtest 2026-11-22)."""
    sim = pytest.importorskip("gdmaker.sim")
    try:
        sim._gdgen()
    except sim.SimulatorUnavailable as e:
        pytest.skip(str(e))
    from gdmaker import playability
    b = LevelBuilder()
    b.add("spike", 10).add("yellow_pad", 17).fill("spike", range(20, 24))
    level = b.build()
    out = sim.search(level, time_limit=30)
    assert out.verdict == "pass"
    rep = playability.timing_windows(level, out.inputs)
    assert rep.min_window_ms() < 30          # only passable with a near frame-perfect input
    # A plain yellow pad at 1x lands the cube 5.5 blocks later [VERIFIED 2026-11-22 replay], so with only two
    # spikes after it no input is needed there; every required input has a human-sized window.
    easy = LevelBuilder().add("spike", 10).add("yellow_pad", 17).fill("spike", range(20, 22)).build()
    rep2 = playability.timing_windows(easy, sim.search(easy, time_limit=30).inputs)
    assert rep2.min_window_ms() > 100


def test_easy_limits_reject_long_runs_and_fast_speeds():
    from gdmaker import boundaries
    from gdmaker.ir import new_level_settings
    lim = boundaries.load("easy")
    ok = LevelBuilder().fill("spike", (10, 11)).build()                       # double spike at 1x: allowed
    assert boundaries.check_structure(ok, lim) == []
    bad = LevelBuilder(new_level_settings(start_speed="0.5x")).fill("spike", (10, 11)).build()
    assert [v.rule for v in boundaries.check_structure(bad, lim)] == ["cube-run"]   # 0.5x: single spikes only
    fast = LevelBuilder().add("speed_3x", 5, 1).add("spike", 20).build()
    assert [v.rule for v in boundaries.check_structure(fast, lim)] == ["speed"]


def _simulator():
    sim = pytest.importorskip("gdmaker.sim")
    try:
        sim._gdgen()
    except sim.SimulatorUnavailable as e:
        pytest.skip(str(e))
    return sim


@pytest.mark.sim
def test_comfortable_windows_on_a_slab_staircase():
    """Five slabs, four blocks apart, each one block higher, over spikes: the staircase of Stereo Madness.

    A player holds the button there. The search lands at the end of each slab, so its own presses have a few
    ticks each; re-timed with press-and-hold, every press has a human-sized window (RESEARCH 2.24)."""
    sim = _simulator()
    from gdmaker import playability
    from gdmaker.ir import new_level_settings
    from gdmaker.ir.model import LevelIR, LevelObject
    objs = [LevelObject(40, 435.0 + 120 * i, 23.0 + 30 * i) for i in range(5)]
    objs += [LevelObject(8, float(x), 15.0) for x in range(495, 1006, 30)]
    level = LevelIR(settings=new_level_settings(), objects=sorted(objs, key=lambda o: o.x))
    out = sim.search(level, goal_x=1500.0, time_limit=60)
    assert out.verdict == "pass"
    found = playability.timing_windows(level, out.inputs, goal_x=1500.0)
    res = playability.comfortable(level, out.inputs, goal_x=1500.0)
    assert res is not None
    inputs, report, replays = res
    assert replays                                          # one tap mode: the re-timed presses reach the goal
    assert len(report.required()) >= 5
    assert report.min_window_ms() >= 100
    assert report.min_window_ms() >= found.min_window_ms()


@pytest.mark.sim
def test_comfortable_does_not_widen_a_plain_triple_spike():
    """On flat ground there is nothing to re-time: a triple spike on the 30-unit grid stays at 46 ms, and the
    squeezed triple of Stereo Madness (26 units apart) at 75 ms [VERIFIED 2026-11-26 Resources/levels/1.txt]."""
    sim = _simulator()
    from gdmaker import boundaries, playability
    from gdmaker.ir import new_level_settings
    from gdmaker.ir.model import LevelIR, LevelObject
    grid = LevelBuilder().fill("spike", range(8, 11)).build()
    squeezed = LevelIR(settings=new_level_settings(), objects=[LevelObject(8, 257.0 + 26 * i, 15.0) for i in range(3)])
    got = {}
    for name, level in (("grid", grid), ("squeezed", squeezed)):
        out = sim.search(level, goal_x=630.0, time_limit=60)
        assert out.verdict == "pass"
        got[name] = playability.comfortable(level, out.inputs, goal_x=630.0)[1].min_window_ms()
    assert got["grid"] == pytest.approx(46, abs=5)
    assert got["squeezed"] == pytest.approx(75, abs=5)
    limit = boundaries.load("sm")["timing"]["min_tap_window_ms"]
    assert got["grid"] < limit <= got["squeezed"]           # the sm band is what Stereo Madness asks, no tighter
