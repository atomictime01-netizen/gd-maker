"""A small helper for writing levels by hand (test levels, fixtures, templates).

Positions are given on the editor grid: column ``col`` and row ``row`` put an object's centre at
x = 15 + 30*col, y = 15 + 30*row (row 0 sits on the ground). Fractional columns/rows are allowed.
Objects the editor snaps off-centre (pads, half and small spikes) get their allow-list ``snap_y`` instead of 15,
mirrored when the object is upside down (rotation 180 or flip_y), so hand-made levels look like editor levels.

Example::

    b = LevelBuilder()
    b.add("spike", col=12)
    b.fill("block", cols=range(20, 30), row=3)       # a ceiling
    b.add("ship_portal", col=40, row=1)              # mode portals at row 1 touch a running cube
    level = b.build()
"""
from __future__ import annotations

from collections.abc import Iterable

from gdmaker.ir import taxonomy
from gdmaker.ir.model import LevelIR, LevelObject, LevelSettings, default_header_extra, new_level_settings

GRID = 30.0     # units per editor grid block [VERIFIED gd-levelgen levelstring.py docstring + fixtures]


def cell_x(col: float) -> float:
    return GRID / 2 + GRID * col


def cell_y(row: float) -> float:
    return GRID / 2 + GRID * row


class LevelBuilder:
    def __init__(self, settings: LevelSettings | None = None):
        self.settings = settings or new_level_settings()
        self.objects: list[LevelObject] = []

    def add(self, what: str | int, col: float, row: float = 0, rotation: float = 0.0,
            flip_x: bool = False, flip_y: bool = False) -> "LevelBuilder":
        """Place one allow-listed object (by name like ``"yellow_orb"`` or by ID) at a grid cell."""
        object_id = taxonomy.id_of(what) if isinstance(what, str) else int(what)
        entry = taxonomy.allowlist().get(object_id)
        snap = entry.snap_y if entry else GRID / 2
        upside_down = (round(rotation) % 360 == 180) != flip_y
        y = GRID * row + (GRID - snap if upside_down else snap)
        self.objects.append(LevelObject(object_id, cell_x(col), y, rotation, flip_x, flip_y))
        return self

    def fill(self, what: str | int, cols: Iterable[float], row: float = 0, **kw) -> "LevelBuilder":
        """The same object in several columns of one row (floors, ceilings, spike runs)."""
        for c in cols:
            self.add(what, c, row, **kw)
        return self

    def column(self, what: str | int, col: float, rows: Iterable[float], **kw) -> "LevelBuilder":
        """The same object in several rows of one column (walls, pillars)."""
        for r in rows:
            self.add(what, col, r, **kw)
        return self

    def build(self) -> LevelIR:
        return LevelIR(settings=self.settings, objects=list(self.objects), header_extra=default_header_extra())
