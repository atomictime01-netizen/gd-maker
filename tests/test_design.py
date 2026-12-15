"""Design-first generator (D-025): pieces are thin, the ship band stays open, phrases pass the simulator."""
import random

import pytest

from gdmaker.generate.design import cube as dcube
from gdmaker.generate.design import ship as dship


def _ctx(energy=0.5, beat_len=4.5):
    return dcube.Context(energy=lambda c: energy, beat_cols=[i * beat_len for i in range(200)], beat_len=beat_len)


def test_pillars_are_one_column_wide_and_rise():
    ph = dcube.build("pillars", 0, 0, {"tops": [1, 2, 3], "d": 4, "lead": 3})
    assert ph is not None and ph.row_out == 3
    blocks = [(c, r) for (c, r), k in ph.cells.items() if k == "block"]
    heights = {}
    for c, r in blocks:
        heights[c] = max(heights.get(c, 0), r + 1)
    # first two pillars one column each, rising by one; the last three wide
    cols = sorted(heights)
    assert [heights[c] for c in cols] == [1, 2, 3, 3, 3]


def test_spike_floor_only_where_nothing_stands():
    ph = dcube.build("slabs", 0, 2, {"widths": [3, 3], "gaps": [2, 2], "drows": [0, 0], "lead": 2})
    standing_cols = {c for (c, r), k in ph.cells.items() if k == "block"}
    ground_spikes = {c for (c, r), k in ph.cells.items() if k == "spike" and r == 0}
    assert ground_spikes and not (ground_spikes & standing_cols)


def test_twist_changes_exactly_one_thing():
    rng = random.Random(1)
    p = {"groups": [1, 1, 2], "d": 5}
    q = dcube._twist("groups", p, rng)
    assert q["d"] == p["d"] and q["groups"] != p["groups"]


def test_ship_band_never_closes():
    rng = random.Random(3)
    des = dship.design(0, 120, 4.5, lambda c: 0.8, rng)
    for c in range(0, 120):
        lo, hi = dship.band(des.line, c, 4)
        free = [r for r in range(lo, hi + 1) if (c, r) not in des.cells]
        assert len(free) >= 4, (c, lo, hi)


def test_ship_kinds_do_not_repeat_back_to_back():
    des = dship.design(0, 200, 4.5, lambda c: 0.8, random.Random(5))
    kinds = [p.kind for p in des.phrases[1:-1]]
    assert all(a != b for a, b in zip(kinds, kinds[1:]))
    assert len(set(kinds)) >= 3


@pytest.mark.sim
def test_composed_stretch_phrases_pass_the_simulator():
    res = dcube.compose(8, 110, _ctx(0.7), random.Random(0))
    assert len(res.phrases) >= 4
    assert all(p.check is not None and p.check.ok for p in res.phrases)
    assert res.phrases[-1].row_out == 0
    assert len({p.pattern for p in res.phrases}) >= 3
