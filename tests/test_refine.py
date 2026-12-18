from types import SimpleNamespace as NS

import pytest

from gdmaker.generate.design.refine import accents, approach
from gdmaker.generate.templates import obj


def test_entry_preserves_exact_portal_time_and_elevates_landing():
    x = 30981.46555
    objects = approach(1016, 3, x, 4, 5)
    portals = [o for o in objects if o.id == 13]
    assert [(o.x, o.y) for o in portals] == [(x, 135)]
    assert len({(o.x, o.y) for o in objects}) == len(objects)
    assert all(o.x < x + 60 for o in objects)
    with pytest.raises(ValueError):
        approach(1030, 3, x, 4, 5)


@pytest.mark.parametrize("row,rotation", [(1, 0), (8, 180)])
def test_flat_faces_respect_flight_clearance_and_direction(row, rotation):
    blocks = [obj("block", c * 30 + 15, row) for c in range(12, 17)]
    trace = NS(points=[NS(mode="ship", x=435, y=150)])
    added = accents(blocks, trace, [(0, 900)], [435])
    assert len(added) == 1 and added[0].rotation == rotation
    trace.points[0].y = added[0].y
    assert not accents(blocks, trace, [(0, 900)], [435])
    assert not accents(blocks[:2], trace, [(0, 900)], [435])
