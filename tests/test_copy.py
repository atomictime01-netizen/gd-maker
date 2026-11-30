"""Copy mode (gdmaker.generate.copy, D-018) and the validator changes it needs. Pure Python, no simulator."""
import gzip
import json
from types import SimpleNamespace

import pytest

from gdmaker import boundaries, metrics
from gdmaker.generate.copy import GROUND_Y, CopyGenerator, _empties, load_pieces, rect_object, rect_objects
from gdmaker.ir import LevelBuilder
from gdmaker.ir.checks import check_level, errors
from gdmaker.ir.model import LevelIR, LevelObject, new_level_settings


def _section(**kw):
    s = {"key": "111:4", "level_id": 111, "source": 111, "creator": "c", "stars": 4, "band": "hard",
         "length": 900.0, "seconds": 2.9, "spawn_y": 135.0, "presses": [[100.0, 1, 200], [400.0, 1, 150]],
         "rects": [[-30.0, 0.0, 300.0, 30.0], [500.0, 0.0, 900.0, 60.0]],
         "objects": [[8, 200.0, 45.0, 0, 0, 0, []], [8, 700.0, 75.0, 0, 0, 0, []]],
         "rests": [[0.0, 60.0, 135.0], [600.0, 640.0, 165.0], [850.0, 880.0, 165.0]], "path_y": [135.0, 230.0]}
    s.update(kw)
    return s


def test_empties_measure_lead_inner_and_trail():
    s = _section()
    lead, inner, trail = _empties(s, 0.0, 880.0)
    # events: objects 200, 700; presses 100, 400; rectangle edges 300, 500 (inside the piece)
    assert lead == 100.0 and inner == 200.0 and trail == 180.0


def test_load_pieces_cut_at_rests(tmp_path):
    path = tmp_path / "copy_index.json.gz"
    with gzip.open(path, "wt", encoding="utf-8") as f:
        json.dump({"sections": [_section()]}, f)
    _sections, pieces = load_pieces(path, min_len=300.0, max_len=2500.0)
    spans = sorted((p.a, p.b) for p in pieces)
    # starts: the entry (0) and the rest at 600; ends: rests ending at least 300 units later
    assert spans == [(0.0, 640.0), (0.0, 880.0)]
    p = next(q for q in pieces if q.b == 880.0)
    assert p.presses == ((100.0, 200, 1), (400.0, 150, 1))     # (x, window ms, ticks held)
    assert p.y_in == 135.0 and p.y_out == 165.0 and not p.touches_ground


def _gen_with(section):
    g = CopyGenerator.__new__(CopyGenerator)          # no music needed for pasting
    g.sections = [section]
    return g


def test_paste_shifts_and_rebuilds_the_ground_only_when_played_on():
    s = _section(spawn_y=105.0, path_y=[105.0, 200.0])
    g = _gen_with(s)
    from gdmaker.generate.copy import Piece
    piece = Piece("111:4:0", 111, 111, "c", 4, 0.0, 880.0, 105.0, 105.0, (), 105.0, 200.0, True, 0, 0, 0, 0)
    objs = g._paste(piece, 1000.0, GROUND_Y + 60.0)          # the player stands 2 blocks up: shift by 60
    spikes = sorted((o.x, o.y) for o in objs if o.id == 8)
    assert spikes == [(1200.0, 105.0), (1700.0, 135.0)]
    blocks = [o for o in objs if o.id == 1]
    # ground rebuilt from 0 to 60 under the piece (from 30 units before its start to its end), as ordinary blocks
    floor = [o for o in blocks if o.y < 60.0 and 970.0 <= o.x <= 1880.0]
    assert _area(floor) == pytest.approx((1880.0 - 970.0) * 60.0)
    assert all(_size(o)[0] <= 30.0 + 1e-6 and _size(o)[1] <= 30.0 + 1e-6 for o in blocks)
    # the same piece from a section that never touched the ground gets no floor
    s2 = _section(spawn_y=135.0, path_y=[135.0, 200.0])
    g2 = _gen_with(s2)
    piece2 = Piece("111:4:0", 111, 111, "c", 4, 0.0, 880.0, 135.0, 135.0, (), 135.0, 200.0, False, 0, 0, 0, 0)
    objs2 = g2._paste(piece2, 1000.0, 195.0)
    # only the section's own two rectangles: 330 x 30 (kept from 30 units before the start) and 380 x 60 (cut at the end)
    assert _area([o for o in objs2 if o.id == 1]) == pytest.approx(330.0 * 30.0 + 380.0 * 60.0)


def _size(o):
    ex = o.extra_dict()
    return 30.0 * float(ex.get("128", 1.0)), 30.0 * float(ex.get("129", 1.0))


def _area(objs):
    return sum(w * h for w, h in map(_size, objs))


def test_rectangles_are_laid_as_ordinary_blocks():
    """In the game a block stretched over many blocks let the player fall through (playtest 2026-11-30)."""
    objs = rect_objects(30.0, 0.0, 150.0, 45.0)                # 4 x 1.5 blocks
    assert len(objs) == 8
    assert all(o.id == 1 for o in objs)
    assert max(_size(o)[0] for o in objs) == 30.0 and max(_size(o)[1] for o in objs) == 30.0
    assert _area(objs) == pytest.approx(120.0 * 45.0)
    full = [o for o in objs if not o.extra]                     # the bottom row: plain blocks, no scale keys at all
    assert sorted((o.x, o.y) for o in full) == [(45.0, 15.0), (75.0, 15.0), (105.0, 15.0), (135.0, 15.0)]
    top = [o for o in objs if o.extra]
    assert all(o.extra_dict() == {"129": "0.500000"} and o.y == 37.5 for o in top)
    thin = rect_objects(0.0, 0.0, 3.0, 30.0)                    # narrower than a block: one block scaled down
    assert len(thin) == 1 and thin[0].extra_dict() == {"128": "0.100000"}


def test_checks_accept_copy_mode_extras_only_when_asked():
    level = LevelIR(settings=new_level_settings(), objects=[rect_object(0.0, 0.0, 15.0, 30.0),
                                                            LevelObject(61, 200.0, 9.0)])
    codes = {i.code for i in errors(check_level(level))}
    assert codes == {"unsupported-key", "not-allowed"}
    assert errors(check_level(level, extra_ids=frozenset({61}), extra_keys=frozenset({"128", "129"}))) == []


def _trace(points):
    return SimpleNamespace(points=[SimpleNamespace(x=x, y=y) for x, y in points])


def test_hazard_run_rule_only_applies_without_a_passing_path():
    lim = boundaries.load("sm")
    b = LevelBuilder()
    b.fill("spike", range(20, 26))                        # 6 spikes on the ground
    level = b.build()
    assert [v.rule for v in boundaries.check_structure(level, lim)] == ["cube-run"]   # no path: the row counts
    # with a passing path the row was crossed with help (a platform over the pit); timing is judged elsewhere
    path = _trace([(x, 105.0) for x in range(0, 900, 5)])
    assert boundaries.check_structure(level, lim, path) == []


def test_index_keeps_only_content_within_reach_of_the_path():
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
    from build_copy_index import within_reach
    rec = {"rects": [[0.0, 0.0, 300.0, 30.0], [0.0, 600.0, 90.0, 630.0]],          # floor; a block 20 blocks up
           "objects": [[8, 150.0, 45.0, 0, 0, 0, []], [8, 150.0, 400.0, 0, 0, 0, []]]}   # spike on the floor; one far up
    band = {c: [135.0, 200.0] for c in range(0, 10)}                                  # the player stays low
    rects, objects, dropped = within_reach(rec, band)
    assert rects == [[0.0, 0.0, 300.0, 30.0]] and objects == [[8, 150.0, 45.0, 0, 0, 0, []]] and dropped == 2


def test_empty_stretches_along_the_path_count_rectangle_ends_not_block_seams():
    # a step 40 blocks long made of 40 ordinary blocks, then a spike; the player runs into the step's front
    lvl = LevelIR(settings=new_level_settings(),
                  objects=[*rect_objects(300.0, 0.0, 1500.0, 30.0), LevelObject(8, 3000.0, 15.0)])
    path = _trace([(x, 15.0) for x in range(0, 3100, 5)])
    ends_s = sorted(round(e, 2) for _, e in metrics.empty_stretches(lvl, top=None, trace=path))
    v = 311.58
    assert ends_s == [round(300 / v, 2), round(1500 / v, 2), round(3000 / v, 2)]


def test_credits_list_pieces_in_song_order_and_levels_by_share():
    from gdmaker.generate.credits import credits
    copy_log = [{"t0": 0.0, "pieces": [{"level_id": 11, "stars": 3, "t": 2.0, "seconds": 4.0},
                                       {"level_id": 22, "stars": 5, "t": 6.5, "seconds": 1.5}]},
                {"t0": 30.0, "pieces": [{"level_id": 11, "stars": 3, "t": 31.0, "seconds": 2.0}]}]
    ship_log = [{"mode": "wave", "t0": 10.0, "pieces": [{"level_id": 33, "stars": 6, "t": 12.0, "seconds": 5.0}]}]

    def info(level_id):
        if level_id == 33:
            raise KeyError(level_id)                     # a record that cannot be read: credited by ID alone
        return {"name": f"Level {level_id}", "player_id": "7"}

    c = credits(copy_log, ship_log, info)
    assert [p["t"] for p in c["pieces"]] == [2.0, 6.5, 12.0, 31.0]
    assert [p["mode"] for p in c["pieces"]] == ["cube", "cube", "wave", "cube"]
    assert [(lv["level_id"], lv["pieces"], lv["seconds"]) for lv in c["levels"]] == [(11, 2, 6.0), (33, 1, 5.0), (22, 1, 1.5)]
    assert c["levels"][0]["name"] == "Level 11" and c["levels"][1]["name"] is None
    assert c["pieces"][2]["name"] is None and c["pieces"][3]["name"] == "Level 11"
    assert credits(copy_log, ship_log)["levels"][0]["name"] is None       # no raw data: IDs only
