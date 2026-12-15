"""Phase A builder (D-024): floor kinds, the grid check, grid anchors, ceilings."""
import pytest

from gdmaker.generate.templates import GRID
from gdmaker.generate.trajectory.stretch import _Grid, _kind_picker
from gdmaker.generate.trajectory.terrain import Course, Floor


def _cells(course: Course) -> dict:
    return {(round(o.x), int(o.y // GRID)): o.id for o in course.objects()}


def test_floor_kinds_draw_what_they_say():
    f = lambda k: Course([Floor(0, 120, 3, k)], grid=True)  # noqa: E731
    filled, deck, thick, bridged = (_cells(f(k)) for k in ("filled", "deck", "thick", "bridged"))
    assert [filled[(15, r)] for r in range(3)] == [1, 1, 1]
    assert deck[(15, 2)] == 1 and (15, 1) not in deck and deck[(15, 0)] == 8      # floating: spikes on the ground
    assert thick[(45, 1)] == 1 and thick[(45, 2)] == 1 and thick[(45, 0)] == 8
    assert [bridged[(15, r)] for r in range(3)] == [1, 1, 1] and bridged[(45, 0)] == 8


def test_kinds_fall_back_when_too_low():
    assert Floor(0, 90, 1, "deck").drawn_kind == "filled"
    assert Floor(0, 90, 2, "thick").drawn_kind == "deck"
    assert Floor(0, 90, 0, "deck").drawn_kind == "ground"


def test_grid_check_finds_overlaps_and_off_grid_edges():
    assert Course([Floor(0, 120, 2, "deck"), Floor(180, 300, 1)], grid=True).check() == []
    bad = Course([Floor(0, 125, 2), Floor(185, 300, 1)], grid=True).check()
    assert any("off the grid" in p for p in bad)
    c = Course([Floor(0, 120, 2)], grid=True)
    c.ceilings = [(45.0, 1)]                      # inside the filled floor
    assert any("two objects" in p for p in c.check())


def test_grid_anchors_and_margin():
    g = _Grid({"grid": {"on": True, "margin_ms": 25.0}}, 311.58)
    assert g.anchors(100.0) == [90.0, 120.0]
    assert g.anchors(110.0) == [120.0, 90.0]
    assert g.holds(0.0, 40.0, 20.0) and not g.holds(0.0, 40.0, 5.0)      # 25 ms = 7.8 units at 1x
    off = _Grid({}, 311.58)
    assert off.anchors(100.0) == [100.0] and off.holds(0.0, 40.0, 0.0)


def test_kind_picker_is_seeded_and_props_floors_entered_from_the_ground():
    pick = _kind_picker({"topology": {"weights": {"deck": 1.0}}}, 0.5)
    assert pick(300.0, 3, 2) == "deck" and pick(300.0, 3, 2) == pick(300.0, 3, 2)
    assert pick(300.0, 3, 0) == "bridged"
    assert pick(300.0, 0, 2) == "filled"


@pytest.mark.sim
def test_ceiling_over_a_flat_run_leaves_the_jump_alone():
    """A floor with spikes on it: the ceiling goes at least 4 rows up, and the stretch still plays."""
    from types import SimpleNamespace

    from gdmaker.generate.trajectory.ceiling import add_ceilings, runs

    course = Course([Floor(0.0, 900.0, 0)], top_spikes=[(465.0, 0)], grid=True)
    # find a press that clears the spike
    press = next(x for x in range(300, 460, 5) if runs(course, [[float(x)]], 0.0, 900.0, "1x") is not None)
    piece = SimpleNamespace(how="rest", hit_x=float(press), early_x=press - 5.0, late_x=press + 5.0)
    if runs(course, [[press - 3.5], [press + 3.5]], 0.0, 900.0, "1x") is None:
        pytest.skip("the press found has no room either side")
    info = add_ceilings(course, [piece], 0.0, 900.0, "1x",
                        {"share": 1.0, "min_blocks": 4, "hang_share": 1.0, "hang_max": 3}, 0.25)
    assert info["ceiling_blocks"] > 0 and info["note"] == ""
    assert min(r for _, r in course.ceilings) >= 4
    assert course.check() == []
    assert all(abs(x - 465.0) > 45 for x, _ in course.hanging)              # nothing hangs over the jump
