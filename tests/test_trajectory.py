"""Trajectory generator (docs/TRAJECTORY_PLAN.md): terrain laying, motif calibration, composition, slice 0."""
import json
import random
from pathlib import Path

import pytest

from gdmaker.generate.templates import GRID
from gdmaker.generate.trajectory.motifs import VOCABULARY, Motif
from gdmaker.generate.trajectory.terrain import Course, Floor, column_centres
from gdmaker.ir import taxonomy

ROOT = Path(__file__).resolve().parents[1]
CFG = json.loads((ROOT / "configs" / "generate_trajectory_v1.json").read_text(encoding="utf-8"))


# ---- terrain (pure Python) -----------------------------------------------------------------------------------

@pytest.mark.parametrize("x0,x1", [(0.0, 90.0), (13.7, 100.0), (5.0, 35.0), (100.0, 161.4)])
def test_columns_cover_a_span_exactly_with_full_blocks(x0, x1):
    xs = column_centres(x0, x1)
    assert xs[0] - GRID / 2 == pytest.approx(x0)              # flush at the start
    assert xs[-1] + GRID / 2 == pytest.approx(x1)             # flush at the end
    for a, b in zip(xs, xs[1:]):
        assert 0 < b - a <= GRID + 1e-9                       # neighbours touch or overlap: never a gap


def test_a_span_narrower_than_a_block_is_refused():
    with pytest.raises(ValueError):
        column_centres(0.0, 20.0)


def test_course_objects_are_plain_blocks_filled_to_the_ground_and_spike_beds():
    c = Course([Floor(0.0, 95.0, 3), Floor(155.0, 260.0, 2)])
    assert c.check() == []
    objs = c.objects()
    names = {taxonomy.allowlist()[o.id].name for o in objs}
    assert names == {"block", "spike"}
    assert all(not o.extra for o in objs)                     # no scale keys: never a stretched block
    blocks = [o for o in objs if taxonomy.allowlist()[o.id].name == "block"]
    assert {round((o.y - 15) / GRID) for o in blocks if o.x < 95} == {0, 1, 2}     # filled down to the ground
    spikes = [o for o in objs if taxonomy.allowlist()[o.id].name == "spike"]
    assert spikes and all(95 <= o.x - 15 + 1e-6 and o.x + 15 <= 155 + 1e-6 for o in spikes)   # the pit's bed


def test_course_check_finds_slots_and_overlaps():
    assert any("gap" in p for p in Course([Floor(0, 90, 2), Floor(120, 210, 2)]).check())       # 30-unit slot
    assert any("overlap" in p for p in Course([Floor(0, 90, 2), Floor(60, 210, 2)]).check())


def test_motif_shapes_are_checked():
    with pytest.raises(ValueError):
        Motif("bad", gap=1)
    with pytest.raises(ValueError):
        Motif("bad", gap=2, top=1)
    with pytest.raises(ValueError):
        Motif("bad", dh=-1)                                   # a drop with no pit needs no press


# ---- simulator-backed --------------------------------------------------------------------------------------

sim = pytest.importorskip("gdmaker.sim")


@pytest.fixture(scope="module")
def ready():
    try:
        sim._gdgen()
    except sim.SimulatorUnavailable as e:
        pytest.skip(str(e))


@pytest.mark.sim
def test_every_usable_calibration_needs_its_press_and_lands_after_it(ready):
    from gdmaker.generate.trajectory.calibrate import calibrate
    usable = 0
    for m in VOCABULARY:
        for low_in, low_out in ((False, False), (True, False), (False, True), (True, True)):
            c = calibrate(m.name, low_in, low_out)
            if c.note == "case does not exist":
                continue
            if low_in and not m.fits_row(0, 6):
                continue        # the composer never places it from the ground (p3u2 there: 25 ms, slice 1b)
            if not c.ok:
                assert c.note in ("survives without a press", "no single press works", "window under the sm tap limit")
                continue
            usable += 1
            assert c.early_dx <= c.press_dx <= c.late_dx
            assert c.window_ms >= 70.0                        # the sm band's tap limit
            assert c.late_land_dx > c.late_dx                 # the player lands after pressing
            assert not c.capped
    assert usable >= 10


@pytest.mark.sim
def test_a_pit_calibrates_the_same_at_any_height(ready):
    """A cube standing on a floor has no memory: a motif high up behaves as the reference one (no ceiling)."""
    from gdmaker.generate.trajectory import calibrate as cal
    ref = cal.calibrate("p3", False, False)
    old = cal.REF_ROW
    try:
        cal.REF_ROW = 5
        cal.calibrate.cache_clear()
        high = cal.calibrate("p3", False, False)
    finally:
        cal.REF_ROW = old
        cal.calibrate.cache_clear()
    assert high.row_in == 5 and ref.row_in == 3
    assert high.window_ms == pytest.approx(ref.window_ms)
    assert high.press_dx == pytest.approx(ref.press_dx, abs=1.5)


@pytest.mark.sim
def test_composition_puts_every_window_centre_on_its_hit(ready):
    from gdmaker.generate.trajectory.compose import compose
    from gdmaker.timemap import TimeMap
    tm = TimeMap.constant("1x")
    hits = [2.0 + 0.46875 * k for k in range(30)]             # 128 BPM
    a = compose(hits, tm, 0.0, tm.x_of_t(17.0), CFG, random.Random(3))
    b = compose(hits, tm, 0.0, tm.x_of_t(17.0), CFG, random.Random(3))
    assert [(p.motif.name, p.hit_t) for p in a.placed] == [(p.motif.name, p.hit_t) for p in b.placed]   # seeded
    assert len(a.placed) >= 10 and len(a.placed) + len(a.dropped) == len(hits)
    assert a.course.check() == []
    lo, hi = CFG["trajectory"]["window_ms"]
    for p in a.placed:
        assert p.press_x == pytest.approx(tm.x_of_t(p.hit_t))
        assert lo <= p.cal.window_ms <= hi
        assert 0 <= p.row_out <= CFG["trajectory"]["max_row"]
    for prev, nxt in zip(a.placed, a.placed[1:]):           # standing again before the next window opens
        assert nxt.anchor + nxt.cal.early_dx >= prev.anchor + prev.cal.late_land_dx
    rows = [p.row_out for p in a.placed]
    assert max(rows) >= CFG["trajectory"]["rows_band"][0]     # it climbs off the ground


@pytest.mark.sim
@pytest.mark.slow
def test_slice0_stretch_is_playable_and_synced(ready):
    """Slice 0 in small: a 10 s stretch, built once, passes the sm band with every tap on its hit."""
    import importlib.util
    from gdmaker.sync import measure
    from gdmaker.validate import validate
    spec = importlib.util.spec_from_file_location("slice0", ROOT / "scripts" / "traj_slice0.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    tl, _tm, _hits, comp, level = mod.build(10.0, 0, CFG)
    rep = validate(level, band="sm", expected_route=[("cube", False, "1x")], time_limit=900)
    assert rep.playable, rep.summary()
    sync = measure(level, rep.inputs(), tl, comp.targets())
    assert sync.on_beat == sync.required_taps == len(comp.placed)
    assert sync.median_abs_offset_ms <= 25.0


# ---- slice 1: chains, pads, stretches -------------------------------------------------------------------------

def test_pads_need_no_press_and_orbs_alone_are_not_motifs():
    from gdmaker.generate.trajectory.motifs import PADS
    assert PADS and all(m.presses == 0 and m.gap >= 2 and m.orb is None for m in PADS)
    with pytest.raises(ValueError):
        Motif("bad", top=1, pad=-0.5)
    assert all(m.orb is None for m in VOCABULARY)


@pytest.mark.sim
def test_a_chain_of_one_measures_like_the_calibration(ready):
    from gdmaker.generate.trajectory.calibrate import ANCHOR, EXIT_RUN, calibrate_for, course_for
    from gdmaker.generate.trajectory.chain import measure_chain
    from gdmaker.generate.trajectory.motifs import BY_NAME
    for name in ("p3", "u1", "s1"):
        m, base, row = BY_NAME[name], 1000.0, 3
        cal = calibrate_for(m, row)
        c = course_for(m, row, base + ANCHOR, base - GRID, GRID * 14)
        w = measure_chain(c.objects(), base, row, base + ANCHOR + m.exit_dx + EXIT_RUN, row + m.dh,
                          [base + ANCHOR + cal.press_dx], [None], [base + ANCHOR - GRID * 6])[0]
        assert w is not None
        assert abs((w.early_x - base - ANCHOR) - cal.early_dx) < 1.5
        assert abs((w.late_x - base - ANCHOR) - cal.late_dx) < 1.5


@pytest.mark.sim
def test_a_chain_press_nobody_needs_is_refused(ready):
    from gdmaker.generate.trajectory.calibrate import ANCHOR, EXIT_RUN, course_for
    from gdmaker.generate.trajectory.chain import measure_chain
    from gdmaker.generate.trajectory.motifs import BY_NAME
    m, base, row = BY_NAME["p2d1"], 1000.0, 3          # crossed by falling (calibration, 2026-12-15)
    c = course_for(m, row, base + ANCHOR, base - GRID, GRID * 14)
    w = measure_chain(c.objects(), base, row, base + ANCHOR + m.exit_dx + EXIT_RUN, row + m.dh,
                      [base + ANCHOR], [None], [base + ANCHOR - GRID * 6])[0]
    assert w is None


def _cfg_s1():
    return json.loads((ROOT / "configs" / "generate_trajectory_s1.json").read_text(encoding="utf-8"))


@pytest.mark.sim
def test_hits_one_beat_apart_get_a_measured_chain_and_the_stretch_ends_on_the_ground(ready):
    from gdmaker.generate.trajectory.stretch import Hit, compose_stretch
    from gdmaker.timemap import TimeMap
    cfg = _cfg_s1()
    tmap = TimeMap.constant("1x")
    beat = 60.0 / 125.0
    hits = [Hit(2.0 + beat * k) for k in range(12)]
    st = compose_stretch(hits, tmap, 0.0, tmap.x_of_t(10.0), cfg, random.Random(0))
    assert any(p.how == "chain" for p in st.pieces)
    tol = cfg["trajectory"]["chain_tolerance_units"]
    for p in st.pieces:
        assert abs(p.press_x - p.hit_x) <= max(tol, 1.5)
        assert p.window_ms >= 100
    assert st.course.floors[-1].row == 0
    assert not st.course.check()


@pytest.mark.sim
def test_a_drop_gets_a_pad_whose_launch_is_on_the_hit_and_needs_no_press(ready):
    from gdmaker.generate.trajectory.stretch import Hit, compose_stretch
    from gdmaker.timemap import TimeMap
    cfg = _cfg_s1()
    tmap = TimeMap.constant("1x")
    st = compose_stretch([Hit(2.0, "drop")], tmap, 0.0, tmap.x_of_t(6.0), cfg, random.Random(0))
    (p,) = st.pieces
    assert p.how == "pad" and p.motif.pad is not None
    assert abs(p.press_x - tmap.x_of_t(2.0)) < 1e-6
    assert st.targets() == []
    assert any(o.id == 35 for o in st.course.objects())


@pytest.mark.sim
def test_two_close_hits_get_a_jump_and_an_orb_both_on_their_hits(ready):
    from gdmaker.generate.trajectory.stretch import Hit, compose_stretch
    from gdmaker.timemap import TimeMap
    cfg = _cfg_s1()
    cfg["trajectory"]["orb_pairs"]["share"] = 1.0
    tmap = TimeMap.constant("1x")
    st = compose_stretch([Hit(2.0), Hit(3.0), Hit(4.0), Hit(4.35)], tmap, 0.0, tmap.x_of_t(8.0), cfg,
                         random.Random(0))
    hows = [p.how for p in st.pieces]
    assert hows[-2:] == ["orb-jump", "orb"]
    for p in st.pieces[-2:]:
        assert abs(p.press_x - p.hit_x) <= cfg["trajectory"]["chain_tolerance_units"]
        assert p.window_ms >= cfg["trajectory"]["orb_pairs"]["window_ms"]
    assert sum(1 for o in st.course.objects() if o.id == 36) == 1


@pytest.mark.sim
def test_a_pad_a_plain_jump_can_cross_is_refused(ready):
    from gdmaker.generate.trajectory.calibrate import calibrate_for
    from gdmaker.generate.trajectory.motifs import BY_NAME
    assert not calibrate_for(BY_NAME["y2u1"], 2).ok            # p2u1 is an ordinary jump (Werq s1, 2026-12-15)
    assert calibrate_for(BY_NAME["y3u3"], 2).ok
