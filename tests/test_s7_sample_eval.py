"""scripts/s7_sample_eval.py: the condition grid and the summaries (TASK-006). No model, no simulator."""
import importlib.util
from pathlib import Path

import numpy as np
import pytest

from gdmaker.learned import contract_v2 as C


@pytest.fixture(scope="module")
def ev():
    path = Path(__file__).resolve().parents[1] / "scripts" / "s7_sample_eval.py"
    spec = importlib.util.spec_from_file_location("s7_sample_eval_script", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_grid_is_24_conditions_inside_the_contract(ev):
    specs = ev.conditions()
    assert len(specs) == 24 and [s["index"] for s in specs] == list(range(24))
    assert {(s["mode"], s["band"], s["speed"]) for s in specs} == {
        (m, b, s) for m in ("cube", "ship") for b in ("easy", "hard", "insane", "demon") for s in ("1x", "2x", "3x")}
    for s in specs:
        assert set(s["cond"]) == set(C.COND_FIELDS)
        assert all(0 <= s["cond"][k] < C.COND_SIZES[k] for k in C.COND_FIELDS)
        assert s["cond"]["int"] == 2 and C.TRS[s["cond"]["tr"]] == "steady"
        assert C.CADS[s["cond"]["cad"]] == ("steady" if s["band"] in ("easy", "hard") else "busy")
        assert (s["steps"], s["yq0"]) == ((80, 2) if s["mode"] == "cube" else (64, 6))


def _row(index, mode, passed, presses=None, hazards=0, solids=0, flat=False):
    r = dict(index=index, mode=mode, band="easy", speed="1x", presses=presses, hazards=hazards, solids=solids,
             seconds=4.0, s1_presses=presses or 0, vertical_blocks=0.0 if flat else 2.0, solid_cells=10, orbs=0,
             pads=0, portals=0, s1_orb_pad_events=0, hazards_near_path=hazards, solid_cells_near_path=0,
             pin_kinds={}, pin_types={})
    r["pass"] = passed
    r["active"] = passed and ev_active(mode, r)
    if mode == "cube":
        r["empty_flat"] = flat or not presses
    return r


def ev_active(mode, r):
    return (r.get("presses") or 0) >= 1 if mode == "cube" else r["hazards"] >= 1 or r["solids"] >= 2


def test_rates_separate_empty_passes_from_real_play(ev):
    rows = [_row(0, "cube", True, presses=3), _row(0, "cube", True, presses=0, flat=True),
            _row(0, "cube", False, presses=2), _row(0, "cube", False),
            _row(1, "cube", False), _row(1, "cube", False), _row(1, "cube", False), _row(1, "cube", False),
            _row(2, "ship", True, solids=1), _row(2, "ship", True, hazards=4), _row(2, "ship", False),
            _row(2, "ship", False)]
    assert all(ev.active(r["mode"], r) == ev_active(r["mode"], r) for r in rows)
    out = ev.rates(rows)
    assert out["candidates"] == 12 and out["conditions"] == 3
    assert out["raw_pass_rate"] == round(4 / 12, 3)
    assert out["best_of_n_pass_rate"] == round(2 / 3, 3)
    assert out["active_pass_rate"] == round(2 / 12, 3)            # the no-press cube and the bare ship do not count
    assert out["empty_flat_rate"] == round(6 / 8, 3)
    stats = ev.play_stats(rows)
    assert stats["active_passing"] == 2 and stats["presses"]["mean"] == 3.0 and stats["hazards"]["mean"] == 2.0


def test_rank_correlation(ev):
    assert ev.spearman([1, 2, 3, 4]) == 1.0 and ev.spearman([9, 5, 2, 1]) == -1.0
    assert ev.spearman([1, None, 3, 4]) is None and ev.spearman([2, 2, 2, 2]) is None


def test_describe_counts_what_lies_near_the_path(ev):
    pins = C.PinIndex({"types": ["hazard:6x12", "orb"], "variants": {"hazard:6x12": [0], "orb": [0]},
                       "draw": [["hazard:6x12", 0, 8, 0.0, 0.0], ["orb", 0, 36, 0.0, 0.0]]})
    grid = {"pin": np.zeros((8, C.H), np.uint8), "solid": np.zeros((8, C.H), np.uint8)}
    grid["pin"][1, C.CENTRE] = 1                  # a hazard on the path
    grid["pin"][2, 2] = 1                         # a hazard 4.5 blocks under it
    grid["pin"][3, C.CENTRE + 1] = 2              # an orb
    grid["solid"][:, C.CENTRE - 3] = 1            # a floor under the feet
    grid["solid"][:, 0] = 1                       # and one far below
    act = np.array([0, C.ACT_ID["press_start"], C.ACT_ID["press_hold"], C.ACT_ID["orb_yellow"]])
    d = ev.describe("cube", "1x", 2, np.array([0, 4, 4, 0]), act, grid, pins, n_rects=2)
    assert (d["hazards"], d["hazards_near_path"], d["orbs"], d["pads"]) == (2, 1, 1, 0)
    assert (d["solid_cells"], d["solid_cells_near_path"], d["solids"]) == (16, 8, 2)
    assert (d["s1_presses"], d["s1_orb_pad_events"], d["vertical_blocks"]) == (1, 1, 2.0)
    assert d["pin_kinds"] == {"hazard": 2, "orb": 1}


def test_path_summary_counts_empty_paths(ev):
    rows = [dict(index=0, mode="cube", band="easy", speed="1x", seconds=4.0, presses=[0, 0, 2, 4],
                 vertical_blocks=[0.0, 0.0, 1.0, 3.0], orb_pad_events=[0, 0, 0, 1]),
            dict(index=1, mode="cube", band="demon", speed="1x", seconds=4.0, presses=[4, 4, 8, 0],
                 vertical_blocks=[2.0, 2.0, 2.0, 0.0], orb_pad_events=[0, 0, 0, 0])]
    out = ev.path_summary(rows)["cube"]
    assert out["by_band"]["easy"]["zero_press_share"] == 0.5 and out["by_band"]["demon"]["zero_press_share"] == 0.25
    assert out["by_band"]["easy"]["presses_per_second"] == 0.375 and out["all"]["paths"] == 8
    assert out["rank_correlation_with_band_order"]["presses_per_second"] == 1.0


# ---------------------------------------------------------------- TASK-007: corridor and texture measures
def _grid(ncol=16):
    return {"pin": np.zeros((ncol, C.H), np.uint8), "solid": np.zeros((ncol, C.H), np.uint8)}


def _describe(ev, grid, yq0=20):
    pins = C.PinIndex({"types": ["orb"], "variants": {"orb": [0]}, "draw": [["orb", 0, 36, 0.0, 0.0]]})
    ncol = len(grid["solid"])
    return ev.describe("ship", "1x", yq0, np.zeros(ncol // 2, int), np.zeros(ncol // 2, int), grid, pins, 0)


def test_ship_corridor_needs_solids_near_the_path_in_enough_columns(ev):
    low, high = C.HITBOX_ROWS[0], C.HITBOX_ROWS[-1]
    grid = _grid()
    grid["solid"][:5, low - 6] = 1                         # a floor 1.5 blocks under the ship in 5 of 16 columns
    d = _describe(ev, grid)
    assert (d["corridor_cols_share"], d["framed_cols_share"]) == (0.312, 0.0)
    assert ev.corridor(d) and not ev.framed(d)             # 31% of the columns: a corridor, not a framed one
    grid["solid"][:5, high + 8] = 1                        # and a ceiling over the same columns
    assert ev.framed(_describe(ev, grid))
    short = _grid()
    short["solid"][:4, low - 6] = 1                        # 25% of the columns: too few
    assert not ev.corridor(_describe(ev, short))
    far = _grid()
    far["solid"][:, C.CENTRE - ev.REACH - 1] = 1           # a floor just over 4 blocks under the path: not counted
    far["solid"][:, C.CENTRE + ev.REACH + 1] = 1
    d = _describe(ev, far)
    assert d["corridor_cols_share"] == 0.0 and d["solid_cells"] == 32
    edge = _grid()
    edge["solid"][:, C.CENTRE - ev.REACH] = 1              # exactly 4 blocks: counted
    assert _describe(ev, edge)["corridor_cols_share"] == 1.0


def test_texture_tells_slabs_from_specks(ev):
    solid = np.zeros((20, C.H), bool)
    solid[2:10, 4:8] = True                                # a slab of 32 cells ...
    solid[5, 5] = False                                    # ... with a pinhole
    solid[14, 30] = True                                   # a speck
    solid[16, 10:13] = True                                # a hair-thin piece of 3 cells: its two ends are specks
    t = ev.texture(solid)
    assert (t["solid_pieces"], t["solid_cells_in_big_pieces"], t["pinholes"]) == (3, 31, 1)
    assert t["solid_specks"] == 3 and t["solid_big_share"] == round(31 / 35, 3)
    assert ev.texture(np.zeros((4, C.H), bool)) == {"solid_pieces": 0, "solid_cells_in_big_pieces": 0,
                                                    "solid_specks": 0, "pinholes": 0, "solid_big_share": None,
                                                    "solid_speck_share": None}


def test_free_cells_leave_out_the_ground(ev):
    grid = _grid()
    assert _describe(ev, grid, yq0=20)["free_cells"] == 16 * C.H        # the path is high: no ground in the window
    low = _describe(ev, grid, yq0=2)["free_cells"]
    assert 0 < low < 16 * C.H


def test_rates_report_the_ship_corridor_and_what_every_candidate_draws(ev):
    def ship(index, passed, corridor, framed, cells):
        r = _row(index, "ship", passed, hazards=1)
        r.update(corridor=corridor, framed=framed, solid_cells=cells, free_cells=1000, solid_pieces=2, pinholes=0,
                 solid_cells_in_big_pieces=cells // 2, solid_specks=cells // 10)
        return r
    rows = [ship(0, True, True, True, 100), ship(0, False, True, False, 300), ship(1, True, False, False, 0),
            ship(1, True, False, False, 0)]
    out = ev.rates(rows)
    assert (out["ship_corridor_rate"], out["ship_corridor_pass_rate"]) == (0.5, 0.25)
    assert (out["ship_framed_rate"], out["ship_framed_pass_rate"]) == (0.25, 0.25)
    assert out["all.solid_cells_per_second"] == 25.0       # (25 + 75 + 0 + 0) / 4, failed candidates included
    assert out["all.solid_share_of_free_cells"] == 0.1 and out["all.solid_big_share"] == 0.5
    old = [_row(0, "ship", True, hazards=1)]               # a TASK-006 candidate cache has none of the new fields
    assert "ship_corridor_rate" not in ev.rates(old) and "all.solid_big_share" not in ev.rates(old)


def test_decoder_options_are_checked_before_any_work(ev, tmp_path):
    for bad in (["--decode-mode", "v3"], ["--decode-options", '{"no_such_option": 1}'],
                ["--decode-mode", "legacy", "--decode-options", '{"nms_r": 2}']):
        with pytest.raises(SystemExit):
            ev.main(["--out", str(tmp_path / "out")] + bad)
    assert not list((tmp_path / "out").glob("s7_*"))            # nothing generated, nothing written
