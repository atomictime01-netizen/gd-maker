"""gdmaker.timemap: song time <-> level x."""
import pytest

from gdmaker.ir import taxonomy
from gdmaker.timemap import TimeMap


def test_constant_speed_matches_the_baseline_mapping():
    tm = TimeMap.constant("1x")
    v = taxonomy.UNITS_PER_SECOND["1x"]
    for t in (0.0, 0.5, 12.34, 100.0):
        assert tm.x_of_t(t) == pytest.approx(v * t)
        assert tm.t_of_x(v * t) == pytest.approx(t)
    assert tm.speed_at(5.0) == "1x"


def test_piecewise_speeds_are_continuous_and_invertible():
    tm = TimeMap([(0.0, "1x"), (4.0, "2x"), (10.0, "0.5x")])
    v1, v2, vh = (taxonomy.UNITS_PER_SECOND[s] for s in ("1x", "2x", "0.5x"))
    assert tm.x_of_t(4.0) == pytest.approx(4 * v1)
    assert tm.x_of_t(10.0) == pytest.approx(4 * v1 + 6 * v2)
    assert tm.x_of_t(11.0) == pytest.approx(4 * v1 + 6 * v2 + vh)
    for t in (0.3, 3.99, 4.0, 7.5, 10.0, 15.2):
        assert tm.t_of_x(tm.x_of_t(t)) == pytest.approx(t)
    assert tm.speed_at(9.9) == "2x" and tm.speed_at(10.0) == "0.5x"


def test_bad_maps_are_refused():
    with pytest.raises(ValueError):
        TimeMap([(1.0, "1x")])
    with pytest.raises(ValueError):
        TimeMap([(0.0, "1x"), (2.0, "2x"), (2.0, "1x")])
