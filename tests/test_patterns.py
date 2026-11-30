"""M5a: chunks cut from level records, their measurement in the simulator, and placing them on the music."""
import json
from pathlib import Path

import numpy as np
import pytest

from gdmaker.data.chunks import chunks_of_record, cube_profile
from gdmaker.data.extract import canonical_id
from gdmaker.generate.patterns import Pattern, chunk_id, from_dict, to_dict
from gdmaker.music.adapter import MusicTimeline, Section
from gdmaker.plan import PlanSegment

ROOT = Path(__file__).resolve().parents[1]
CFG = json.loads((ROOT / "configs" / "generate_patterns.json").read_text(encoding="utf-8"))
SPIKE, BLOCK, SHIP, CUBE, BLUE_PAD, GRAVITY_NORMAL, SAW = 8, 1, 13, 12, 67, 10, 88


def row(col: float, y: float, oid: int) -> list:
    """One dataset row [t, x, y, canonical id, object id, rotation, flip, scale] in block column ``col``."""
    return [0.0, 30.0 * col + 15.0, y, canonical_id(oid), oid, 0.0, 0, 1.0]


def record(rows: list) -> dict:
    return {"start": {"mode": "cube", "speed": "1x", "mini": False, "upside_down": False}, "objects": rows}


# ---- cutting ---------------------------------------------------------------------------------------------

def test_chunks_are_cut_at_flat_floor_and_stored_relative_to_it():
    rows = [row(10, 15, SPIKE), row(11, 15, SPIKE)]                       # a double spike on the ground
    rows += [row(c, 15, BLOCK) for c in range(30, 46)]                    # a platform one block high ...
    rows += [row(37, 45, SPIKE)]                                          # ... with a spike on top
    chunks, why = chunks_of_record(record(rows))
    step = ((1, 15.0, 15.0, 0, 0), (1, 45.0, 15.0, 0, 0), (1, 75.0, 15.0, 0, 0))
    assert [c.cells for c in chunks] == [
        ((8, 15.0, 15.0, 0, 0), (8, 45.0, 15.0, 0, 0)),                   # the double spike, 2 columns wide
        step,                                    # the floor rises by a block: the step the cube has to jump onto
        ((8, 15.0, 15.0, 0, 0),),                # the spike on the platform: same chunk as a spike on the ground
    ]
    assert [c.cols for c in chunks] == [2, 0, 1] and [c.rise for c in chunks] == [0, 30.0, 0]
    assert all(c.speed == "1x" for c in chunks) and why == {}


def test_a_run_is_a_stretch_of_real_terrain_in_order():
    from gdmaker.data.chunks import runs_of_items, sequence_of_region
    rows = [row(10, 15, SPIKE), row(11, 15, SPIKE)]                       # double spike on the ground
    rows += [row(c, 15, BLOCK) for c in range(30, 46)] + [row(37, 45, SPIKE)]     # step up, spike on top, floor ends
    rows += [row(60, 15, SPIKE), row(90, 15, SAW), row(110, 15, SPIKE)]   # spike, then something we may not place
    rows.sort(key=lambda r: r[1])
    items, _ = sequence_of_region(rows, "1x")
    assert [(len(it.chunk.cells) if it.chunk else it.why, it.rise) for it in items] == [
        (2, 0.0), (3, 30.0), (1, 0.0), ("drop", -30.0), (1, 0.0), ("object not allowed", 0.0), (1, 0.0)]
    (run,) = runs_of_items(items)                                         # the saw ends the run; one spike is no run
    assert [it.why or len(it.chunk.cells) for it in run] == [2, 3, 1, "drop", 1]
    assert run[1].rest_cols == 7                 # the flat floor after the step, up to the spike (cols 30-36;
    #                                              its first 3 columns are also the step chunk's platform)


def test_a_chunk_that_ends_higher_keeps_its_exit_platform():
    rows = [row(10, 15, SPIKE)] + [row(c, 15, BLOCK) for c in range(11, 20)]     # spike, then straight onto blocks
    (chunk,), _ = chunks_of_record(record(rows))
    assert chunk.rise == 30.0 and chunk.cols == 1
    assert chunk.cells == ((1, 45.0, 15.0, 0, 0), (1, 75.0, 15.0, 0, 0), (1, 105.0, 15.0, 0, 0), (8, 15.0, 15.0, 0, 0))


def test_pits_and_objects_we_may_not_place_are_rejected():
    rows = [row(c, 15, BLOCK) for c in (60, 61, 62, 63, 66, 67, 68, 69)]         # two platforms ...
    rows += [row(64, 15, SPIKE), row(65, 15, SPIKE)]                             # ... spikes in the pit between
    rows += [row(90, 15, SAW)]                                                   # a saw: not on the chunk list
    chunks, why = chunks_of_record(record(rows))
    assert [len(c.cells) for c in chunks] == [3]                                 # only the step up onto the platform
    assert why == {"pit below the entry floor": 1, "object not allowed": 1}


def test_only_plain_cube_stretches_are_used():
    rows = [row(10, 15, SPIKE), row(20, 45, SHIP), row(30, 15, SPIKE),           # in the ship: not used
            row(40, 45, CUBE), row(45, 3, BLUE_PAD), row(50, 15, SPIKE),         # gravity unknown: not used
            row(55, 45, GRAVITY_NORMAL), row(60, 15, SPIKE)]
    chunks, _ = chunks_of_record(record(rows))
    assert [c.x for c in chunks] == [300.0, 1800.0]


def test_cube_profile_counts_objects_blocks_and_heights():
    rows = [row(c, 15, BLOCK) for c in range(0, 20)] + [row(5, 45, SPIKE), row(6, 345, BLOCK)]
    p = cube_profile(record(rows))
    assert p["blocks"] == 20 and p["objects"] == 22
    assert p["rows"][0] == 20 and p["rows"][1] == 1 and p["rows"][9] == 1          # row 11 lands in the last bin


def test_pattern_round_trips_through_json():
    p = Pattern(chunk_id(((8, 15.0, 15.0, 0, 0),)), ((8, 15.0, 15.0, 0, 0),), 1, 0.0, (-52.1,), (237.5,), 80.3, 7, 5, (1, 2))
    assert from_dict(json.loads(json.dumps(to_dict(p)))) == p
    (o,) = p.place(600.0)
    assert (o.id, o.x, o.y) == (8, 615.0, 15.0) and p.left == 0.0


def test_chunks_round_trip_through_tokens():
    from gdmaker.generate import chunk_tokens as ct
    a = ((1, 15.0, 15.0, 0, 0), (8, 15.0, 45.0, 0, 0), (8, 45.0, 15.0, 180, 2))
    b = ((8, 15.0, 15.0, 0, 0),)
    seqs = [ct.words_of(a, 2, True, 1), ct.words_of(b, 1, True, 1), ct.words_of(b, 1, False, None)]
    assert seqs[0][:4] == ["BOS", "OK", "P1", "W2"] and seqs[2][1:3] == ["NOK", "P?"]
    vocab = ct.build_vocab(seqs, min_count=1)
    assert vocab[:3] == ["PAD", "BOS", "EOS"]                       # the training script relies on these IDs
    d = ct.decode(ct.encode(seqs[0], vocab), vocab)
    assert d == {"cells": a, "cols": 2, "playable": True, "presses": 1}
    assert ct.decode(ct.encode(seqs[2], vocab), vocab)["presses"] is None
    assert ct.encode(ct.words_of(((39, 15.0, 6.0, 0, 0),), 1, True, 1), vocab) is None     # a value without a token
    assert ct.decode([1, 3, 2], vocab) is None                                              # not a well-formed chunk
    assert [ct.token_type(w) for w in ("BOS", "P1", "W2", "O8:0:0", "X30", "Y15")] == [0, 1, 2, 3, 4, 5]


def test_touching_objects_form_groups_and_same_play_compares_measurements():
    from gdmaker.generate.patterns import groups_of, same_play
    cells = ((8, 15.0, 15.0, 0, 0), (8, 45.0, 15.0, 0, 0),              # two spikes side by side: one group
             (1, 15.0, 135.0, 0, 0), (8, 15.0, 105.0, 180, 0),          # a block with a spike hanging from it
             (1, 315.0, 15.0, 0, 0))                                    # a block far to the right
    assert sorted(len(g) for g in groups_of(cells)) == [1, 2, 2]
    a = {"ok": True, "presses": [-52.1], "windows_ms": [237.5], "length": 80.3}
    assert same_play(a, {"ok": True, "presses": [-50.0], "windows_ms": [229.2], "length": 85.0})
    assert not same_play(a, {"ok": True, "presses": [-52.1], "windows_ms": [141.7], "length": 80.3})   # tighter
    assert not same_play(a, {"ok": True, "presses": [-52.1, 140.0], "windows_ms": [237.5, 391.7], "length": 250.0})
    assert not same_play(a, {"ok": False, "reason": "simulator fail"})


def test_runs_are_loaded_through_the_purpose_test_and_cut_where_a_piece_cannot_be_used(tmp_path):
    import gzip
    from gdmaker.generate.terrain import load_runs
    spike = Pattern("spike", ((8, 15.0, 15.0, 0, 0),), 1, 0.0, (-52.1,), (237.5,), 80.3)
    step = Pattern("step", ((1, 15.0, 15.0, 0, 0), (1, 45.0, 15.0, 0, 0), (1, 75.0, 15.0, 0, 0)), 3, 30.0,
                   (-70.0,), (390.0,), 60.0)
    items = [["rawA", 0.0, 5], ["rawStep", 30.0, 6], ["rawFlat", 0.0, 4], ["rawA", 0.0, 3], [None, -30.0, 9],
             ["rawBad", 0.0, 4],                       # not in the library: the run ends here
             ["rawA", 0.0, 4], ["rawHalf", 15.0, 4],   # a half-block height change: cut again
             ["rawA", 0.0, 4]]
    with gzip.open(tmp_path / "runs.json.gz", "wt", encoding="utf-8") as f:
        json.dump({"runs": [{"level_id": 7, "creator": "c", "items": items}]}, f)
    (tmp_path / "map.json").write_text(json.dumps(
        {"rawA": "spike", "rawStep": "step", "rawFlat": "", "rawHalf": "spike"}), encoding="utf-8")
    runs = load_runs(tmp_path / "runs.json.gz", tmp_path / "map.json", {"spike": spike, "step": step}, 3, 2)
    assert len(runs) == 1 and runs[0]["level_id"] == 7
    # spike, step up one block, (flat piece gone), spike; the drop at the end of a run is trimmed
    assert [(p.pid if p else None, rise) for p, rise in runs[0]["steps"]] == [("spike", 0.0), ("step", 30.0), ("spike", 0.0)]


# ---- measuring and placing (need the simulator) --------------------------------------------------------------

sim = pytest.importorskip("gdmaker.sim")


@pytest.fixture(scope="module")
def ready():
    try:
        sim._gdgen()
    except sim.SimulatorUnavailable as e:
        pytest.skip(str(e))


def timeline() -> MusicTimeline:
    """60 s at 120 BPM, loud, with a hit on every beat."""
    beats = np.arange(0.5, 60.0, 0.5)
    t = np.arange(0, 60, 0.1)
    return MusicTimeline(
        duration=60.0, tempo_bpm=120.0, beat_period=0.5, beats=beats, downbeats=beats[::4],
        onset_times=beats.copy(), onset_strength=np.full(len(beats), 0.8), onset_low=np.full(len(beats), 0.6),
        sections=[Section(0, 60, None, 90, 90, -8, "A")], loud_t=t, loud_v=np.full(len(t), 0.95))


def measured(cells, **kw) -> Pattern:
    from gdmaker.generate import patterns
    m = patterns.measure(cells)
    assert m["ok"], m
    return patterns.pattern_from({"cells": cells, "cols": int(max(c[1] for c in cells) // 30) + 1, "rise": 0.0, **kw}, m)


@pytest.mark.sim
def test_measure_finds_the_press_point_and_rejects_what_is_not_easy(ready):
    from gdmaker.generate import patterns
    m = patterns.measure(((8, 15.0, 15.0, 0, 0),))
    assert m["ok"] and len(m["presses"]) == 1
    assert -90 < m["presses"][0] < -30 and m["windows_ms"][0] >= 100          # jump before the spike, comfortably
    assert 60 < m["length"] < 120                                             # lands 2-4 blocks after the left edge
    triple = tuple((8, 15.0 + 30 * k, 15.0, 0, 0) for k in range(3))
    assert patterns.measure(triple) == {"ok": False, "reason": "outside the easy limits"}
    wall = tuple((1, 15.0, 15.0 + 30 * k, 0, 0) for k in range(4))
    assert patterns.measure(wall)["ok"] is False                              # a 4-block wall can't be jumped


@pytest.mark.sim
def test_patterns_are_placed_on_the_grid_and_unsyncable_ones_are_left_out(ready):
    from gdmaker.generate.assemble import PatternGenerator
    from gdmaker.generate.baseline import Segment
    half_s = 311.58 * 1.0                # 1 s of travel at 1x: exactly two beats here. (Two spikes one beat
    #                                      apart are outside the easy limits: the second press comes too soon
    #                                      after the landing.)
    lib = (
        measured(((8, 15.0, 15.0, 0, 0),), n_creators=50, n_levels=60),
        measured(((1, 15.0, 15.0, 0, 0),), n_creators=20, n_levels=25),
        measured(((8, 15.0, 15.0, 0, 0), (8, 15.0 + half_s, 15.0, 0, 0)), n_creators=5, n_levels=5),     # on the grid
        measured(((8, 15.0, 15.0, 0, 0), (8, 15.0 + 1.125 * half_s, 15.0, 0, 0)), n_creators=5, n_levels=5),   # off it
    )
    assert [len(p.presses) for p in lib] == [1, 1, 2, 2]
    tl = timeline()
    g = PatternGenerator(tl, CFG, seed=0, library=lib)
    seg = Segment(PlanSegment(0, 60, "cube", 2, 0.95, None, False, "A"), g.x(0), g.x(60))
    g.cube_segment(seg, first=True, last=True)
    used = {q.pid for q in seg.placed if q.pid}
    assert lib[2].pid in used and lib[3].pid not in used
    assert len(used) >= 2             # the tap budget fills up fast; at least one single-press pattern too
    grid = {round(t, 3) for t, _, _ in tl.grid()}
    for q in seg.placed:
        assert all(round(t, 3) in grid for t in q.press_targets())
        if q.pid:
            pat = g.by_pid[q.pid]
            for press, target in zip(pat.presses, q.press_targets()):
                assert abs((q.anchor + press) / g.v - target) * 1000 <= CFG["cube"]["patterns"]["sync_tolerance_ms"]
    gap = 30.0 * CFG["cube"]["min_gap_blocks"]
    order = sorted(seg.placed, key=lambda q: q.x0)
    assert all(b.x0 >= a.x1 + gap - 1e-6 for a, b in zip(order, order[1:]))


@pytest.mark.sim
def test_one_training_level_cannot_supply_many_chunks_or_two_in_a_row(ready):
    from gdmaker.generate.assemble import PatternGenerator
    from gdmaker.generate.baseline import Segment
    base = measured(((8, 15.0, 15.0, 0, 0),), n_creators=3, n_levels=40)
    # eight one-off chunks that all come from training level 111 (fake variants of the measured spike)
    rare = tuple(Pattern(f"rare{k}", ((8, 15.0 + k, 15.0, 0, 0),), 1, 0.0, base.presses, base.windows_ms, base.length,
                         1, 1, (111,)) for k in range(8))
    cfg = json.loads(json.dumps(CFG))
    cfg["cube"]["patterns"]["min_creators"] = 1          # the default (3) would never place a one-off chunk at all
    g = PatternGenerator(timeline(), cfg, seed=1, library=(base,) + rare)
    seg = Segment(PlanSegment(0, 60, "cube", 2, 0.95, None, False, "A"), g.x(0), g.x(60))
    g.cube_segment(seg, first=True, last=True)
    order = [q.pid for q in sorted(seg.placed, key=lambda q: q.x0)]
    from_111 = [str(pid).startswith("rare") for pid in order]
    assert 1 <= sum(from_111) <= CFG["cube"]["patterns"]["per_source_max"]
    assert not any(a and b for a, b in zip(from_111, from_111[1:]))
    # with the shipped setting, chunks that fewer than 3 creators built are never placed
    g3 = PatternGenerator(timeline(), CFG, seed=1, library=(base,) + rare)
    assert set(g3.by_pid) == {base.pid}


@pytest.mark.sim
def test_prune_removes_objects_without_effect_and_keeps_the_ones_that_matter(ready):
    """Developer rule 2026-11-26: every generated block must have a gameplay purpose."""
    from gdmaker.generate.patterns import prune
    spike = (8, 15.0, 15.0, 0, 0)
    rest, m, removed = prune((spike, (1, 15.0, 195.0, 0, 0)))             # a block floating far above the jump
    assert rest == (spike,) and removed == 1 and m["ok"]
    cells = (spike, (1, 195.0, 15.0, 0, 0))                               # a block that has to be jumped as well
    rest, m, removed = prune(cells)
    assert set(rest) == set(cells) and removed == 0 and len(m["presses"]) == 2 and "path" not in m
    # a single block hanging just past the top of the jump only narrows the window from the side: it goes too
    rest, m, removed = prune((spike, (1, 105.0, 135.0, 0, 0)))
    assert rest == (spike,) and removed == 1

@pytest.mark.sim
def test_terrain_mode_replays_a_run_on_built_floors(ready):
    """Pieces keep their order and relative heights; the floor under raised pieces is filled down to the ground."""
    from gdmaker.generate.baseline import Segment
    from gdmaker.generate.terrain import TerrainGenerator
    from gdmaker.validate import validate
    spike = measured(((8, 15.0, 15.0, 0, 0),), n_creators=9, n_levels=9)
    step = measured(((1, 15.0, 15.0, 0, 0), (1, 45.0, 15.0, 0, 0), (1, 75.0, 15.0, 0, 0)), n_creators=9, n_levels=9)
    run = {"level_id": 1, "creator": "c", "steps": [(spike, 0.0), (step, 30.0), (spike, 0.0), (step, 30.0), (spike, 0.0)]}
    cfg = json.loads((ROOT / "configs" / "generate_terrain_t1.json").read_text(encoding="utf-8"))
    g = TerrainGenerator(timeline(), cfg, seed=0, library=(spike, step), runs=[run])
    seg = Segment(PlanSegment(0, 30, "cube", 2, 0.95, None, False, "A"), g.x(0), g.x(30))
    g.cube_segment(seg, first=True, last=True)
    log = g.terrain_log[-1]
    assert log["mode"] == "terrain" and log["pieces"] >= 5 and log["max_height_rows"] == 2
    assert log["floor_blocks"] > 0 and len(seg.fixed) == log["floor_blocks"]
    order = sorted(seg.placed, key=lambda q: q.x0)
    assert [q.pid for q in order[:5]] == [spike.pid, step.pid, spike.pid, step.pid, spike.pid]     # the run's order
    third = order[2]                                         # the spike after the first step stands one block up
    assert min(o.y for o in third.objects) == 45.0
    under = [o for o in seg.fixed if abs(o.x - third.objects[0].x) <= 15.0]
    assert under and all(o.y == 15.0 for o in under)         # and has a block under it, down to the ground
    grid = {round(t, 3) for t, _, _ in g.tl.grid()}
    assert all(round(t, 3) in grid for q in seg.placed for t in q.press_targets())
    sub, _ = g._sub_level(seg)
    assert validate(sub, band="easy", expected_route=[("cube", False, "1x")], time_limit=120).playable


def test_merged_rectangles_cover_exactly_the_same_area():
    """M5 redesign: solids are written as rectangles with their real edges (gdmaker.data.sections)."""
    from gdmaker.data.sections import merge_rectangles

    def area(rects):
        return sum((x1 - x0) * (y1 - y0) for x0, y0, x1, y1 in rects)

    row = [(0, 0, 30, 30), (30, 0, 60, 30), (60, 0, 90, 30)]
    assert merge_rectangles(row) == [(0, 0, 90, 30)]                         # three blocks in a row: one rectangle
    step = merge_rectangles(row + [(30, 30, 60, 60), (200, 0, 230, 2.5)])    # a block on top, and a thin piece apart
    assert area(step) == 4 * 900 + 75 and (200, 0, 230, 2.5) in step
    overlap = merge_rectangles([(0, 0, 30, 30), (15, 15, 45, 45)])
    assert area(overlap) == 900 + 900 - 225                                  # the shared part is counted once
    assert merge_rectangles([]) == []
