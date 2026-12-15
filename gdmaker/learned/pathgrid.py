"""Path-windowed 2D grid: the representation of the proposed two-stage model, tested before any training
(docs/LEARNED_DESIGN_PLAN.md §9, "L1-grid").

A section is written as
- the player's path (the simulator's comfortable run through the original), which stage 1 of the model would write;
- solid cells of a grid inside a window of ±5 blocks above and below the path in each column (everything outside the
  window is dropped: scenery far from the player);
- pins: every hazard, orb, pad and portal as its object ID, quarter turns, flips and a size class, at the grid point
  nearest to its position less the ID's usual offset inside a cell (``pin_offsets``).

``decode`` draws the grid back (solid cells merged into rectangles) and ``compare`` measures what the redrawn section
keeps near the original path. Three ways of turning real blocks into cells are compared (``VARIANTS``):
- ``c15``: 15-unit cells, solid if blocks cover more than 5% of the cell (the outside review's proposal);
- ``s15``: 15-unit cells, block edges rounded to the grid, a piece thinner than a cell kept one cell thick;
- ``s7``: the same with 7.5-unit cells (for comparison).

Canonical pins (``Vocab``, TASK-002): many object IDs are the same thing to the simulator. A hazard is only a box
(width x height) or a circle (radius) at its position (gd-levelgen sim/level.py ``make_phys_object``; flips do not
change a hazard's hitbox), so hazard skins with the same hitbox are one type. Saws are one type whose variant is the
radius; orbs, pads, the portal families (mode, gravity, size, speed, mirror, dual, teleport) and slopes are one
type each whose variant is the exact object, so every orb, pad and portal stays exactly what it was. A pin is then (type, variant, quarter turns, flip x, flip y,
size class) and is drawn with the most common object of its (type, variant): the hitbox is identical, only the skin
may change. Types outside the vocabulary are kept exactly and counted (``oov``), so a training exporter can leave
those sections out.

Units: level units (the ground's top is 0, one block is 30); the path is the player's centre, level y = world y - 90.
"""
from __future__ import annotations

import math
from collections import Counter

import numpy as np

from gdmaker.data.sections import merge_rectangles
from gdmaker.ir import taxonomy

WINDOW = 150.0            # kept above and below the path (5 blocks)
NEAR = 75.0               # "near the path" for the measures (2.5 blocks)
SIZES = (0.5, 0.75, 1.0, 1.25, 1.5, 2.0)
VARIANTS = {"c15": (15.0, "cover"), "s15": (15.0, "snap"), "s7": (7.5, "snap")}
X_START = -60.0


# ---------------------------------------------------------------- pins
def pin_offsets(sections, cell: float) -> dict[int, tuple[float, float]]:
    """The usual position of each object ID inside a grid cell (the most common x and y remainders, to 0.5 units),
    counted over ``sections`` (rated sections outside the sample)."""
    counts: dict[int, Counter] = {}
    for sec in sections:
        for o in sec["objects"]:
            key = (round((o[1] % cell) * 2) / 2 % cell, round((o[2] % cell) * 2) / 2 % cell)
            counts.setdefault(int(o[0]), Counter())[key] += 1
    return {oid: c.most_common(1)[0][0] for oid, c in counts.items()}


def _size(extra) -> float | None:
    d = {str(k): v for k, v in (extra or [])}
    s = d.get("32") or d.get("128") or d.get("129")
    if s is None:
        return None
    try:
        v = float(s)
    except ValueError:
        return None
    return min(SIZES, key=lambda q: abs(q - v))


def pin_class(o) -> tuple:
    """(ID, quarter turns, flip x, flip y, size class): what a model would choose for a pin."""
    return (int(o[0]), int(round(float(o[3]) / 90.0)) % 4, int(bool(o[4])), int(bool(o[5])), _size(o[6]))


# ---------------------------------------------------------------- canonical pins
FAMILIES = ("orb", "pad", "portal_mode", "portal_gravity", "portal_size", "speed", "portal_mirror", "portal_dual",
            "teleport", "slope")      # one type each; the variant is the exact object
MAX_TYPES = 40


def canonical_key(oid: int) -> tuple[str, float | int]:
    """(type, variant) of an object ID: what the simulator sees, not the skin."""
    info = taxonomy.object_table().get(int(oid))
    if info is None:
        return (f"unknown:{oid}", 0)
    if info.category == "hazard":
        if info.radius:
            return ("saw", round(float(info.radius), 2))
        w, h = info.hitbox
        return (f"hazard:{round(w, 2):g}x{round(h, 2):g}", 0)
    if info.category in FAMILIES:
        return (info.category, int(oid))
    return (f"{info.category}:{int(oid)}", 0)


class Vocab:
    """The canonical pin vocabulary: at most ``MAX_TYPES`` types, the most common first, each with its variants,
    the object drawn for each (type, variant) and its usual offset inside a grid cell."""

    def __init__(self, data: dict):
        self.cell = float(data["cell"])
        self.types = list(data["types"])
        self.type_set = set(self.types)
        self.draw = {(t, v): (int(oid), float(ox), float(oy)) for t, v, oid, ox, oy in data["draw"]}
        self.counts = dict(data.get("counts", {}))
        self.coverage = float(data.get("coverage", 0.0))

    @classmethod
    def build(cls, sections, cell: float, max_types: int = MAX_TYPES) -> "Vocab":
        type_n, member_n, offs = Counter(), {}, {}
        for sec in sections:
            for o in sec["objects"]:
                t, v = canonical_key(int(o[0]))
                type_n[t] += 1
                member_n.setdefault((t, v), Counter())[int(o[0])] += 1
                key = (round((o[1] % cell) * 2) / 2 % cell, round((o[2] % cell) * 2) / 2 % cell)
                offs.setdefault((t, v), Counter())[key] += 1
        types = [t for t, _ in type_n.most_common(max_types)]
        total = sum(type_n.values())
        draw = [[t, v, members.most_common(1)[0][0], *offs[(t, v)].most_common(1)[0][0]]
                for (t, v), members in member_n.items() if t in set(types)]
        return cls({"cell": cell, "types": types, "draw": draw, "counts": dict(type_n.most_common()),
                    "coverage": sum(type_n[t] for t in types) / max(1, total)})

    def to_json(self) -> dict:
        return {"cell": self.cell, "types": self.types, "coverage": round(self.coverage, 5), "counts": self.counts,
                "draw": [[t, v, oid, ox, oy] for (t, v), (oid, ox, oy) in sorted(self.draw.items(), key=str)]}

    def heads(self) -> dict:
        """Sizes of the factored output heads a model needs for a pin."""
        variants = Counter(t for t, _v in self.draw)
        return {"type": len(self.types), "variant": max(variants.values(), default=1), "rot_q": 4, "flip_x": 2,
                "flip_y": 2, "size_class": len(SIZES) + 1}

    def pin(self, o) -> tuple | None:
        """The canonical class of an object, or None when its type is outside the vocabulary."""
        t, v = canonical_key(int(o[0]))
        if t not in self.type_set or (t, v) not in self.draw:
            return None
        _oid, rot, fx, fy, size = pin_class(o)
        if t == "saw":                                      # a circle: turns and flips change nothing
            rot, fx, fy = 0, 0, 0
        return (t, v, rot, fx, fy, size)


# ---------------------------------------------------------------- the path and its window
class PathBand:
    """The player's path as a function of x: the lowest and highest centre over a stretch of x."""

    def __init__(self, path_feet: list[tuple[float, float]]):
        pts = sorted((x, f + 15.0) for x, f in path_feet)
        self.x = np.array([p[0] for p in pts])
        self.y = np.array([p[1] for p in pts])

    def bounds(self, xa: float, xb: float) -> tuple[float, float]:
        i0, i1 = np.searchsorted(self.x, xa, "left"), np.searchsorted(self.x, xb, "right")
        if i1 > i0:
            seg = self.y[i0:i1]
            return float(seg.min()), float(seg.max())
        j = int(min(max(i0, 0), len(self.x) - 1))
        return float(self.y[j]), float(self.y[j])


# ---------------------------------------------------------------- encode / decode
def encode(sec: dict, band: PathBand, variant: str, offsets: dict[int, tuple[float, float]],
           vocab: Vocab | None = None) -> dict:
    """{"cell", "x0", "solid": bool array [columns, rows], "pins": [(class, gx, gy)], "draw": {class: (object
    ID, offset x, offset y)}, "dropped": counts, "oov": pins outside the vocabulary}. Without ``vocab`` a class is
    the raw (ID, turns, flip x, flip y, size); with it, the canonical (type, variant, turns, flip x, flip y, size)."""
    cell, how = VARIANTS[variant]
    length = sec["length"]
    x0 = math.floor(X_START / cell) * cell
    ncol = int(math.ceil((length + 60.0 - x0) / cell))
    y_top = max([r[3] for r in sec["rects"]] + [o[2] for o in sec["objects"]] + [float(band.y.max())]) + WINDOW
    nrow = int(math.ceil(y_top / cell)) + 1
    solid = np.zeros((ncol, nrow), bool)
    cover = np.zeros((ncol, nrow)) if how == "cover" else None
    for rx0, ry0, rx1, ry1 in sec["rects"]:
        ry0, ry1 = max(ry0, 0.0), max(ry1, 0.0)
        if ry1 <= ry0 or rx1 <= x0:
            continue
        if how == "cover":
            ca, cb = int(math.floor((rx0 - x0) / cell)), int(math.ceil((rx1 - x0) / cell))
            ra, rb = int(math.floor(ry0 / cell)), int(math.ceil(ry1 / cell))
            for c in range(max(ca, 0), min(cb, ncol)):
                wx = min(rx1, x0 + (c + 1) * cell) - max(rx0, x0 + c * cell)
                for r in range(max(ra, 0), min(rb, nrow)):
                    wy = min(ry1, (r + 1) * cell) - max(ry0, r * cell)
                    if wx > 0 and wy > 0:
                        cover[c, r] += wx * wy / (cell * cell)
        else:
            a, b = round((rx0 - x0) / cell), round((rx1 - x0) / cell)
            if b == a:                                  # thinner than a cell: keep it one cell wide
                b = a + 1 if (rx0 + rx1) / 2 - x0 > a * cell else a
                a = b - 1
            lo, hi = round(ry0 / cell), round(ry1 / cell)
            if hi == lo:                                # thinner than a cell: keep it one cell thick, same side
                if (ry0 + ry1) / 2 > lo * cell:
                    hi = lo + 1
                else:
                    lo = max(lo - 1, 0)
                    hi = lo + 1
            solid[max(a, 0):min(b, ncol), max(lo, 0):min(hi, nrow)] = True
    if how == "cover":
        solid = cover > 0.05
    # the window around the path
    keep = np.zeros_like(solid)
    for c in range(ncol):
        xa = x0 + c * cell
        lo, hi = band.bounds(xa - 30.0, xa + cell + 30.0)
        ra = max(int(math.floor((lo - WINDOW) / cell)), 0)
        rb = min(int(math.ceil((hi + WINDOW) / cell)), nrow)
        keep[c, ra:rb] = True
    dropped = Counter()
    dropped["solid_cells"] = int((solid & ~keep).sum())
    solid &= keep
    pins, draw, oov = [], {}, 0
    for o in sec["objects"]:
        cls = vocab.pin(o) if vocab is not None else None
        if cls is not None:
            oid, ox, oy = vocab.draw[(cls[0], cls[1])]
        else:
            oov += vocab is not None
            cls, oid = pin_class(o), int(o[0])
            ox, oy = offsets.get(oid, (0.0, 0.0))
        gx, gy = round((o[1] - ox - x0) / cell), round((o[2] - oy) / cell)
        lo, hi = band.bounds(x0 + gx * cell - 30.0, x0 + gx * cell + 30.0)
        if not (lo - WINDOW <= gy * cell + oy <= hi + WINDOW) or not (0 <= gx < ncol):
            dropped["pins"] += 1
            continue
        pins.append((cls, int(gx), int(gy)))
        draw[cls] = (oid, ox, oy)
    return {"cell": cell, "x0": x0, "solid": solid, "pins": pins, "draw": draw, "dropped": dict(dropped),
            "oov": oov}


def decode(g: dict, spawn_y: float, length: float) -> dict:
    """A layout {"rects", "objects", "spawn_y", "length"} drawn from the grid."""
    cell, x0 = g["cell"], g["x0"]
    boxes = [(x0 + c * cell, r * cell, x0 + (c + 1) * cell, (r + 1) * cell) for c, r in zip(*np.nonzero(g["solid"]))]
    rects = [list(b) for b in merge_rectangles(boxes)]
    objects = []
    for cls, gx, gy in g["pins"]:
        oid, ox, oy = g["draw"][cls]
        rot, fx, fy, size = cls[-4:]
        extra = [] if size is None else [["32", f"{size:.2f}"]]
        objects.append([oid, x0 + gx * cell + ox, gy * cell + oy, rot * 90, fx, fy, extra])
    return {"rects": rects, "objects": objects, "spawn_y": spawn_y, "length": length}


# ---------------------------------------------------------------- what is kept near the path
def _raster(rects, xs: np.ndarray, ys: np.ndarray) -> np.ndarray:
    m = np.zeros((len(xs), len(ys)), bool)
    for x0, y0, x1, y1 in rects:
        ia, ib = np.searchsorted(xs, x0, "left"), np.searchsorted(xs, x1, "left")
        ja, jb = np.searchsorted(ys, y0, "left"), np.searchsorted(ys, y1, "left")
        m[ia:ib, ja:jb] = True
    return m


def compare(orig: dict, redrawn: dict, band: PathBand, step: float = 3.0) -> dict:
    """Near the original path: solid area kept and added (shares of the original's), and hazards in each."""
    length = orig["length"]
    xs = np.arange(-60.0, length + 60.0, step) + step / 2
    y_top = float(band.y.max()) + NEAR + step
    ys = np.arange(0.0, y_top, step) + step / 2
    near = np.zeros((len(xs), len(ys)), bool)
    for i, x in enumerate(xs):
        lo, hi = band.bounds(x - 15.0, x + 15.0)
        near[i] = (ys >= lo - NEAR) & (ys <= hi + NEAR)
    a = _raster(orig["rects"], xs, ys) & near
    b = _raster(redrawn["rects"], xs, ys) & near

    def hz(lay):
        n = 0
        for o in lay["objects"]:
            if taxonomy.category(int(o[0])) != "hazard":
                continue
            lo, hi = band.bounds(o[1] - 30.0, o[1] + 30.0)
            if lo - NEAR <= o[2] <= hi + NEAR and -60.0 <= o[1] <= length + 60.0:
                n += 1
        return n
    return {"solid_area": int(a.sum()), "solid_kept": int((a & b).sum()), "solid_added": int((b & ~a).sum()),
            "hazards": hz(orig), "hazards_redrawn": hz(redrawn)}
