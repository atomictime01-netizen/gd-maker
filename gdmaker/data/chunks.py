"""Cut short cube-gameplay chunks out of real levels (M5, pattern library).

Why: the M3 baseline only knows five hand-written obstacles, so its levels look bare. Real levels are mostly
continuous terrain (platforms, pillars, spikes on blocks), not single obstacles on empty ground. This module
cuts that terrain into short pieces that can be put somewhere else.

How a level record (gdmaker.data.extract.gameplay_record) is cut:
1. **Cube regions.** Walk the objects in x order and follow mode, size and gravity through the portals. Only
   stretches in cube mode, normal size, normal gravity are used. After any object that can flip gravity
   (blue pad/orb, green orb, gravity portals ...) gravity counts as unknown until a normal-gravity portal.
   [ASSUMPTION: the player passes every portal in x order, as in extract.time_map.]
2. **Rest spots.** A column (one 30-unit block wide) is *open floor at height h* when a plain block or slab
   has its top at h (or h = 0, the ground) and nothing sits in the 4 rows above it. Three or more such columns
   in a row at one height are a rest spot: a place where the cube can only be running.
3. **Chunks.** Everything between two neighbouring rest spots, at most MAX_COLS wide. Heights are stored
   relative to the entry floor, so a chunk can be put on the ground: what lay below the entry floor is cut
   off (the ground replaces it). If the chunk ends higher than it starts, the exit platform is kept too.
   A column holding a *moved* object (extract's ``moved`` flag) is never a rest spot, and a chunk containing
   one is rejected: we don't know where that object is when the player gets there.
4. **Rejected:** chunks with objects outside ALLOWED (anything the generator may not place yet), scaled
   objects, hazards/orbs/pads below the entry floor (a pit we could not rebuild), blocks cut in half by the
   entry floor, and empty chunks.

**Sequences and runs (terrain mode, 2026-11-26).** ``sequence_of_region`` also keeps the *order*: for every pair
of neighbouring rest spots one item, with the chunk between them (or why there is none), the change of floor
height, and how long the following rest spot is. Two special cases have no columns between the rest spots:
a floor that simply rises (a *step*: the chunk is then just the first columns of the higher floor, the thing the
cube has to jump onto) and a floor that simply ends (a *drop*: no chunk, the cube falls). A *run* is a maximal
series of items that are all usable; it describes a stretch of real terrain: these pieces, in this order, at
these heights.

Whether a chunk is *playable*, and where its presses lie, is not decided here. That is measured in the
simulator (gdmaker.generate.patterns). The rest-spot rule is only a heuristic for good cutting places.
"""
from __future__ import annotations

from dataclasses import dataclass

from gdmaker.ir import taxonomy

GRID = 30.0
REST_COLS = 3            # columns of open floor that make a rest spot
HEADROOM = 120.0         # free height above a rest column (4 rows)
MAX_COLS = 16            # widest chunk (about 1.5 s at 1x)
MAX_HEIGHT = 300.0       # objects higher than 10 rows above the entry floor are dropped
# canonical IDs (extract.canonical_id) a chunk may contain: block, slab, the three spikes, yellow/pink/red
# orbs and pads. All are on the allow-list; none changes gravity or mode.
ALLOWED = frozenset({1, 40, 8, 39, 103, 36, 141, 1333, 35, 140, 1332})
SURFACE_HALF_HEIGHT = {1: 15.0, 40: 7.0}        # block and slab: half of the hitbox height
GRAVITY_UNSURE = frozenset({11, 2926, 67, 84, 1022, 1751, 3004, 3005})
GRAVITY_NORMAL = 10
MINI_PORTAL = 101


@dataclass(frozen=True)
class Chunk:
    cells: tuple[tuple[int, float, float, int, int], ...]   # (canonical id, dx, dy, rotation, flip), sorted
    cols: int               # width of the content in columns
    rise: float             # exit floor height minus entry floor height (units)
    speed: str              # speed of the level at this place
    x: float                # where it was in the source level (left edge of the content)

    @property
    def key(self) -> tuple:
        return self.cells


def _half_height(cid: int) -> float:
    if cid in SURFACE_HALF_HEIGHT:
        return SURFACE_HALF_HEIGHT[cid]
    i = taxonomy.info(cid)
    return (i.height if i else GRID) / 2.0


def cube_regions(objects: list, start: dict) -> list[tuple[list, str]]:
    """Split x-sorted object rows into stretches of plain cube play. Returns (rows, speed) per stretch."""
    mode, mini, grav_ok, speed = start["mode"], start["mini"], not start["upside_down"], start["speed"]
    out: list[tuple[list, str]] = []
    cur: list = []
    for row in objects:
        cid, oid = row[3], row[4]
        cat = taxonomy.category(oid)
        if cat.startswith("portal") or cat in ("speed", "teleport") or cid in GRAVITY_UNSURE:
            if cur:
                out.append((cur, speed))
            cur = []
            if cat == "portal_mode":
                mode = taxonomy.portal_mode(oid) or mode
            elif cat == "portal_size":
                mini = oid == MINI_PORTAL
            elif cat == "speed":
                speed = taxonomy.portal_speed(oid) or speed
            if cid == GRAVITY_NORMAL:
                grav_ok = True
            elif cid in GRAVITY_UNSURE or cat == "portal_gravity":
                grav_ok = False
            continue
        if mode == "cube" and not mini and grav_ok:
            cur.append(row)
    if cur:
        out.append((cur, speed))
    return out


def _floor_heights(by_col: dict[int, list], c0: int, c1: int) -> dict[int, float | None]:
    """Lowest open-floor height per column, or None when the column has no open floor."""
    out: dict[int, float | None] = {}
    for c in range(c0, c1 + 1):
        rows = by_col.get(c, [])
        if any(len(r) > 8 and r[8] for r in rows):
            out[c] = None                                     # something here moves: not a place to cut
            continue
        spans = [(r[2] - _half_height(r[3]), r[2] + _half_height(r[3])) for r in rows]
        cands = [0.0]
        for r in rows:
            if r[3] in SURFACE_HALF_HEIGHT and abs((r[1] - 15.0) % GRID) < 1.0 and abs(r[7] - 1.0) < 1e-6:
                cands.append(r[2] + SURFACE_HALF_HEIGHT[r[3]])
        h = None
        for cand in sorted({round(v, 1) for v in cands}):
            if not any(lo < cand + HEADROOM - 0.5 and hi > cand + 0.5 for lo, hi in spans):
                h = cand
                break
        out[c] = h
    return out


@dataclass(frozen=True)
class Item:
    """What lies between two neighbouring rest spots of a cube stretch."""
    chunk: Chunk | None     # None for a drop, and for anything that could not be cut (see ``why``)
    rise: float             # floor height after minus floor height before (units)
    rest_cols: int          # length of the rest spot that follows, in columns
    why: str | None = None  # reason there is no chunk; "drop" = the floor just ends, which is fine

    @property
    def usable(self) -> bool:
        return self.chunk is not None or self.why == "drop"


def chunks_of_region(rows: list, speed: str) -> tuple[list[Chunk], dict[str, int]]:
    """Cut one cube stretch (x-sorted rows) into chunks. Also returns why candidates were rejected."""
    items, why = sequence_of_region(rows, speed)
    return [it.chunk for it in items if it.chunk is not None], why


def runs_of_items(items: list[Item], min_chunks: int = 2) -> list[list[Item]]:
    """Maximal series of usable items with at least ``min_chunks`` chunks; drops at either end are trimmed."""
    out, cur = [], []
    for it in items + [Item(None, 0.0, 0, "end")]:
        if it.usable:
            cur.append(it)
            continue
        while cur and cur[0].chunk is None:
            cur.pop(0)
        while cur and cur[-1].chunk is None:
            cur.pop()
        if sum(1 for c in cur if c.chunk is not None) >= min_chunks:
            out.append(cur)
        cur = []
    return out


def sequence_of_region(rows: list, speed: str) -> tuple[list[Item], dict[str, int]]:
    """One cube stretch (x-sorted rows) as the ordered list of items between its rest spots."""
    why: dict[str, int] = {}
    if not rows:
        return [], why
    by_col: dict[int, list] = {}
    for r in rows:
        by_col.setdefault(int(r[1] // GRID), []).append(r)
    c0, c1 = min(by_col), max(by_col)
    if c1 - c0 > 200_000:                  # a stray object billions of units away (DATASET.md section 12)
        return [], {"absurd width": 1}
    heights = _floor_heights(by_col, c0 - REST_COLS, c1 + REST_COLS)
    rests: list[tuple[int, int, float]] = []          # (first column, last column, height)
    c = c0 - REST_COLS
    while c <= c1 + REST_COLS:
        h = heights[c]
        e = c
        while e + 1 <= c1 + REST_COLS and h is not None and heights[e + 1] == h:
            e += 1
        if h is not None and e - c + 1 >= REST_COLS:
            rests.append((c, e, h))
        c = e + 1
    out: list[Item] = []
    for (_a0, a1, ha), (b0, b1, hb) in zip(rests, rests[1:]):
        cols = b0 - a1 - 1
        rise, rest_cols = round(hb - ha, 1), b1 - b0 + 1
        if cols < 1 and hb < ha:
            out.append(Item(None, rise, rest_cols, "drop"))       # the floor just ends: nothing to cut
            continue
        if cols > MAX_COLS:
            why["too wide"] = why.get("too wide", 0) + 1
            out.append(Item(None, rise, rest_cols, "too wide"))
            continue
        last = b0 + REST_COLS - 1 if hb > ha else b0 - 1
        x0 = (a1 + 1) * GRID
        cells, reason, content = [], None, 0
        for col in range(a1 + 1, last + 1):
            for row in by_col.get(col, []):
                _t, x, y, cid, oid, rot, flip, scale = row[:8]
                if len(row) > 8 and row[8]:
                    reason = "moved object"
                    break
                dy = y - ha
                half = _half_height(cid)
                cat = taxonomy.category(oid)
                if dy + half <= 0.5 and cat == "solid":
                    continue                              # support below the entry floor: the ground replaces it
                if dy > MAX_HEIGHT:
                    continue
                if cid not in ALLOWED:
                    reason = "object not allowed"
                elif abs(scale - 1.0) > 1e-6:
                    reason = "scaled object"
                elif dy <= 0 and cat != "solid":
                    reason = "pit below the entry floor"
                elif cat == "solid" and dy - half < -8.0:
                    reason = "block cut by the entry floor"
                if reason:
                    break
                cells.append((cid, round(x - x0, 1), round(dy, 1), int(round(rot)) % 360, int(flip)))
                content += col < b0
            if reason:
                break
        if not reason and content == 0 and cols >= 1:
            reason = "empty"
        if not reason and not cells:
            reason = "empty"
        if reason:
            why[reason] = why.get(reason, 0) + 1
            out.append(Item(None, rise, rest_cols, reason))
            continue
        out.append(Item(Chunk(tuple(sorted(cells)), cols, rise, speed, x0), rise, rest_cols))
    return out, why


def sequences_of_record(record: dict) -> tuple[list[list[Item]], dict[str, int]]:
    """The item sequence of every cube stretch of one dataset record."""
    rows = sorted(record["objects"], key=lambda r: r[1])
    out: list[list[Item]] = []
    why: dict[str, int] = {}
    for region, speed in cube_regions(rows, record["start"]):
        items, w = sequence_of_region(region, speed)
        out.append(items)
        for k, v in w.items():
            why[k] = why.get(k, 0) + v
    return out, why


def chunks_of_record(record: dict) -> tuple[list[Chunk], dict[str, int]]:
    """All cube chunks of one dataset record."""
    seqs, why = sequences_of_record(record)
    return [it.chunk for items in seqs for it in items if it.chunk is not None], why


def cube_profile(record: dict, min_cols: int = 10) -> dict:
    """Simple shape statistics of the cube stretches of a record (human-likeness measure, MODEL_DESIGN M5a).

    Returns {"blocks": columns covered, "objects": gameplay objects, "rows": [count per row 0..9]}; rows are
    absolute heights (row 0 = on the ground). Stretches shorter than ``min_cols`` are ignored.
    """
    blocks = objects = 0
    hist = [0] * 10
    rows = sorted(record["objects"], key=lambda r: r[1])
    for region, _speed in cube_regions(rows, record["start"]):
        cols = {int(r[1] // GRID) for r in region}
        if not cols or max(cols) - min(cols) + 1 < min_cols or max(cols) - min(cols) > 200_000:
            continue
        blocks += max(cols) - min(cols) + 1
        objects += len(region)
        for r in region:
            hist[min(9, max(0, int(r[2] // GRID)))] += 1
    return {"blocks": blocks, "objects": objects, "rows": hist}
