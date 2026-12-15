"""Terrain of a cube stretch: floors at several heights, spike beds in the gaps, spikes on floors.

A **floor** is a span [x0, x1) on which the player stands at ``row`` (row 0 = the ground; row r = on top of r
blocks). Under the developer's decision B of 2026-12-15 (docs/TRAJECTORY_PLAN.md §5, option 2) a floor at row
r >= 1 is filled down to the ground: every column holds blocks at rows 0..r-1. The fill is part of the terrace
(the walls of a pit are what the player sees and dies on); nothing else is added for looks.

Floors start and end at any x, because a motif is placed where its press window lands on a hit, which is not a
multiple of 30. Only plain 30 x 30 blocks are used, never a stretched block (copy-mode lesson: players fell through
stretched floors in the game). A floor ``W`` units wide gets ``ceil(W / 30)`` columns: the first starts at x0, the
others follow every 30 units, and the last one is put flush with x1, overlapping its neighbour. So a floor never has
a gap and never a thin sliver.

Every x inside the course that no floor covers is a **gap**: the ground there carries a bed of spikes (row 0), laid
the same way (flush at both ends, overlapping when the width is not a multiple of 30). Gaps are at least 60 units
wide (motifs only make gaps of 2 or more blocks; ``Course.check`` enforces it).

**Phase A (D-024, docs/CREATIVE_PLAN.md):** with ``Course.grid`` set, every floor edge above the ground lies on the
30-unit grid (the composer snaps each motif's anchor), so no block overlaps another; ``check`` enforces it. A floor
has a **kind** (what holds it up), drawn from the mix rated levels use (step B1, CREATIVE_PLAN §8):

    filled    blocks from the ground up to the floor (decision B; a narrow one is a pillar)
    deck      one block thick, floating (row >= 2)
    thick     two blocks thick, floating (row >= 3)
    bridged   a deck with one column under its first block reaching the ground (row >= 2, at least 3 blocks wide)

The ground under anything floating carries the same spike bed as a gap, so a player who misses a floor dies as
before and nobody walks underneath. A **ceiling** is a run of blocks one block thick above a floor (``ceilings``:
centre x, cell row); **hanging spikes** are spikes turned upside down under it (``hanging``), where the player runs
on the floor below and never jumps (``ceiling.py`` decides where, from replays of the stretch).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from gdmaker.generate.templates import GRID, obj
from gdmaker.ir.model import LevelObject

MIN_GAP = 2 * GRID


KINDS = ("filled", "deck", "thick", "bridged")


@dataclass(frozen=True)
class Floor:
    x0: float
    x1: float
    row: int
    kind: str = "filled"

    @property
    def width(self) -> float:
        return self.x1 - self.x0

    @property
    def drawn_kind(self) -> str:
        """The kind as drawn: the ground for row 0; a kind the floor's height or width cannot hold falls back to
        the next simpler one (thick -> deck -> filled, bridged -> deck)."""
        if self.row == 0:
            return "ground"
        k = self.kind
        if k == "thick" and self.row < 3:
            k = "deck"
        if k == "bridged" and (self.row < 2 or self.width < 3 * GRID - 1e-6):
            k = "deck"
        if k == "deck" and self.row < 2:
            k = "filled"
        return k

    def column_rows(self) -> list[tuple[float, list[int]]]:
        """(centre x, rows holding a block) of every column of the floor."""
        k = self.drawn_kind
        if k == "ground":
            return []
        out = []
        for i, cx in enumerate(column_centres(self.x0, self.x1)):
            if k == "filled" or (k == "bridged" and i == 0):
                rows = list(range(self.row))
            elif k == "thick":
                rows = [self.row - 2, self.row - 1]
            else:
                rows = [self.row - 1]
            out.append((cx, rows))
        return out


def column_centres(x0: float, x1: float) -> list[float]:
    """Centres of the 30-unit columns that exactly cover [x0, x1): flush at both ends, the last overlapping."""
    w = x1 - x0
    if w < GRID - 1e-6:
        raise ValueError(f"span [{x0:.1f}, {x1:.1f}) is narrower than a block")
    n = math.ceil(w / GRID - 1e-9)
    xs = [x0 + GRID / 2 + GRID * k for k in range(n - 1)]
    xs.append(x1 - GRID / 2)
    return xs


@dataclass
class Course:
    """Floors (sorted, not overlapping), spikes standing on floors, and the x where the course ends."""
    floors: list[Floor] = field(default_factory=list)
    top_spikes: list[tuple[float, int]] = field(default_factory=list)    # (centre x, row of the floor they sit on)
    extras: list[tuple[str, float, int]] = field(default_factory=list)   # (allow-list name, centre x, cell row): orbs, pads
    ceilings: list[tuple[float, int]] = field(default_factory=list)      # (centre x, cell row) of ceiling blocks
    hanging: list[tuple[float, int]] = field(default_factory=list)       # (centre x, cell row) of upside-down spikes
    grid: bool = False                                                    # phase A: floor edges on the 30-unit grid

    @property
    def x0(self) -> float:
        return self.floors[0].x0

    @property
    def x1(self) -> float:
        return self.floors[-1].x1

    def gaps(self) -> list[tuple[float, float]]:
        fl = sorted(self.floors, key=lambda f: f.x0)
        return [(a.x1, b.x0) for a, b in zip(fl, fl[1:]) if b.x0 > a.x1 + 1e-6]

    def check(self) -> list[str]:
        """Problems that would make the terrain wrong (empty when fine)."""
        out = []
        fl = sorted(self.floors, key=lambda f: f.x0)
        for a, b in zip(fl, fl[1:]):
            if b.x0 < a.x1 - 1e-6:
                out.append(f"floors overlap at x={b.x0:.1f}")
        for f in fl:
            if f.width < GRID - 1e-6:
                out.append(f"floor at x={f.x0:.1f} is {f.width:.1f} units wide")
            if f.row < 0:
                out.append(f"floor at x={f.x0:.1f} below the ground")
        for g0, g1 in self.gaps():
            if g1 - g0 < MIN_GAP - 1e-6:
                out.append(f"gap at x={g0:.1f} is {g1 - g0:.1f} units wide")
        if self.grid:
            for f in fl:
                for e in ((f.x0, f.x1) if f.row else ()):
                    if abs(e / GRID - round(e / GRID)) > 1e-6:
                        out.append(f"floor edge x={e:.1f} is off the grid")
            seen: dict[tuple[int, int], str] = {}
            for o in self.objects():
                cell = (int(math.floor(o.x / GRID)), int(math.floor(o.y / GRID)))
                if o.id in (1, 8) and abs(o.x % GRID - GRID / 2) > 1e-6:
                    out.append(f"object {o.id} at x={o.x:.1f} is off the grid")
                if o.id in (1, 8):
                    if cell in seen:
                        out.append(f"two objects in the cell at x={o.x:.1f}, y={o.y:.1f}")
                    seen[cell] = str(o.id)
        return out

    def row_at(self, x: float) -> int | None:
        for f in self.floors:
            if f.x0 <= x < f.x1:
                return f.row
        return None

    def objects(self) -> list[LevelObject]:
        objs: list[LevelObject] = []
        for f in self.floors:
            for cx, rows in f.column_rows():
                objs += [obj("block", cx, r) for r in rows]
                if 0 not in rows:
                    objs.append(obj("spike", cx, 0))        # the ground under a floating floor: a spike bed
        for g0, g1 in self.gaps():
            objs += [obj("spike", cx, 0) for cx in column_centres(g0, g1)]
        objs += [obj("spike", cx, row) for cx, row in self.top_spikes]
        objs += [obj(name, cx, row) for name, cx, row in self.extras]
        objs += [obj("block", cx, row) for cx, row in self.ceilings]
        objs += [obj("spike", cx, row, rotation=180.0) for cx, row in self.hanging]
        return sorted(objs, key=lambda o: (o.x, o.y))
