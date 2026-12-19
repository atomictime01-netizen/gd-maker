"""scripts/s7_direct_eval.py: the measures of a direct-generation run (TASK-010). Pure numpy, no simulator."""
import importlib.util
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("s7_direct_eval", ROOT / "scripts" / "s7_direct_eval.py")
E = importlib.util.module_from_spec(spec)
spec.loader.exec_module(E)


def test_a_block_is_sixteen_cells_and_a_quarter_block_is_a_speck():
    g = E.raster(np.array([[0.0, 0.0, 30.0, 30.0], [60.0, 0.0, 75.0, 15.0]]), 0.0, 120.0)
    assert g.sum() == 16 + 4
    assert sorted(E.components(g)) == [4, 16]


def test_pieces_that_touch_are_one_piece_and_diagonal_ones_are_two():
    touching = E.raster(np.array([[0.0, 0.0, 30.0, 30.0], [30.0, 0.0, 60.0, 30.0]]), 0.0, 90.0)
    assert E.components(touching) == [32]
    diagonal = E.raster(np.array([[0.0, 0.0, 30.0, 30.0], [30.0, 30.0, 60.0, 60.0]]), 0.0, 90.0)
    assert sorted(E.components(diagonal)) == [16, 16]


def test_top_runs_follow_the_surface_not_the_bulk():
    # a floor five blocks long with a one-block step on its last block: the top is 4 blocks, then 1 block higher up
    g = E.raster(np.array([[0.0, 0.0, 150.0, 30.0], [120.0, 30.0, 150.0, 60.0]]), 0.0, 150.0)
    assert sorted(E.top_runs(g)) == [4, 16]


def test_a_box_outside_the_window_is_cut_and_nothing_wraps_around():
    g = E.raster(np.array([[-30.0, 0.0, 15.0, 30.0], [100.0, 0.0, 400.0, 30.0]]), 0.0, 120.0)
    assert g[:2, :4].all() and not g[2:13, :].any() and g[14:, :4].all()
    assert g.shape == (16, E.ROWS)


def test_candidate_shares_count_every_candidate_and_the_first_attempt_per_section():
    row = lambda p, f, a: {"pass": p, "fair": f, "active": a}
    secs = [{"mode": "cube", "attempts": [{"rows": [row(True, True, True), row(True, False, True)]}]},
            {"mode": "cube", "attempts": [{"rows": [row(False, None, None), row(False, None, None)]},
                                          {"rows": [row(True, True, False)] * 4}]},
            {"mode": "ship", "attempts": [{"rows": [row(True, True, False), row(True, True, False)]}]}]
    c = E.candidates(secs)
    assert c["all"]["candidates"] == 10 and c["cube"]["candidates"] == 8 and c["ship"]["sections"] == 1
    assert c["cube"]["pass_rate"] == 0.75 and c["cube"]["fair_pass_rate"] == 0.625
    assert c["cube"]["passes_but_outside_the_band"] == 1 and c["cube"]["sections_needing_the_retry"] == 1
    assert c["cube"]["first_attempt_sections_with_a_fair_pass"] == 0.5
    assert c["ship"]["first_attempt_sections_with_an_active_fair_pass"] == 0.0
