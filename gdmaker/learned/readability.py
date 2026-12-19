"""How readable is the structure of a section? Interpretable numbers and two fixed rules (TASK-012;
docs/LEARNED_DESIGN_PLAN.md §18). Pure Python + NumPy, reads only.

Why: a player of Pixelland s7 v2 said that jagged, uneven fragments make hazards and safe landings unpredictable
(2026-12-19). The numbers here describe that: whole platforms or shreds, loose slivers, hazards that stand on
something or sit in clutter, room to land, a ship corridor with two sides, and whether there is any design left at all.
They say nothing about physics: whether a section can be played, and how hard, is decided elsewhere and first.

**One internal form.** Every input becomes a *case* (the published cases schema v1 plus ``pins``)::

    {"id", "mode": "cube"|"ship", "speed", "x0", "x1",
     "solids": [[x0, y0, x1, y1]], "hazards": [[x0, y0, x1, y1]] (the drawn box, not the hitbox),
     "pins": [[x, y]] (orbs and pads; optional), "route": [[x, y, standing]] or None}

in level units: 30 = one block, the floor's top is y = 0, the route is the player's centre (a cube on the floor: 15).
``case_from_layout`` makes one from a section layout, ``check_case`` accepts a v1 case. One function, ``features``,
then serves both, so the same geometry gives the same numbers whichever way it came in.

A layout's ``spawn_y`` is a *world* height (level y + 90, as everywhere in the project) while its rectangles and
objects are in level units. ``trace_xy`` is always in level units too and is never moved: 105 is a common ship height
there, so a guess from ``spawn_y`` would push a right trace into the floor. Its standing flags are derived (``standing_of``) unless the trace has a third column. Without any
trace no landing is made up: the two landing numbers then describe the shortest standable surface, clutter is counted
over all columns, and a ship's line is taken as the middle of each column's widest gap.
"""
from __future__ import annotations

import numpy as np

CASES_SCHEMA = "gdmaker.readability_cases/1"
FEATURE_SCHEMA_VERSION = "gdmaker.readability_features/3"
CELL, BLOCK, ROWS = 7.5, 30.0, 160              # grid of scripts/s7_direct_eval.py; 40 blocks high
PER_BLOCK = int(BLOCK / CELL)                   # cells along one block
AREA = PER_BLOCK ** 2                           # cells in one block
WORLD = 90.0
FRAME_REACH = 4 * PER_BLOCK                     # ship: a solid within 4 blocks above and below (song_v2.FRAMED_REACH)
LAND_CAP, CLEAR_CAP = 6.0, 4.0

FEATURES = {
    # platform continuity
    "big_piece_share": "share of the solid area in connected pieces of 4 blocks or more",
    "top_run_3b_share": "share of the top surface in level runs of 3 blocks or more",
    "top_run_median": "median length of a level top run, blocks, at most 8",
    "top_run_p90": "90th percentile of the same, at most 16",
    "notches_per_10": "steps of less than one block along the surfaces that face the player, per 10 blocks, at most 20",
    "thickness_regular": "share of neighbouring columns of one surface that are equally thick",
    # slivers and specks
    "speck_share": "share of the solid area in pieces under one block",
    "slivers_per_10": "loose thin pieces (under a block of area, or one cell thin and 4 or more long) that do not touch the floor, per 10 blocks, at most 20",
    "thin_stack_share": "share of columns with two or more thin separate layers (at most 2 cells each) within 4 blocks of the player",
    "path_clutter_share": "share of the route with a loose piece under 2 blocks of area within 1.5 blocks (without a route: share of columns that hold one)",
    # hazards
    "hazard_grounded_share": "share of hazards that touch the floor or a surface at least 2 blocks long",
    "hazard_near_sliver_share": "share of hazards with a speck within 1 block",
    "hazard_sliver_clear_min": "distance from a hazard to the nearest speck, smallest, blocks, at most 4",
    "hazard_gap_unclear_share": "share of gaps between neighbouring hazards (less than 4 blocks apart in height) that overlap by more than a quarter block or leave 0.2 to 2 blocks",
    # landing space and ship framing
    "land_2b_share": "share of standable surfaces (by count) at least 2 blocks long",
    "land_3b_share": "the same for 3 blocks",
    "headroom_share": "share of the standable surface with 3 clear blocks above it",
    "route_land_min": "unbroken surface under a landing of the route, shortest, blocks, at most 6 (without a route: shortest standable surface)",
    "route_ahead_min": "clear surface ahead of a landing to an edge, a wall or a hazard, shortest, blocks, at most 6 (without a route: equal to route_land_min)",
    "ship_framed_share": "ship: share of columns where the flight line is in the open with a solid within 4 blocks above and below; cube: 0",
    "ship_frame_run": "ship: longest unbroken framed stretch as a share of the length; cube: 0",
    # deliberate variation, against empty and flat
    "has_content": "1 when there is any solid, hazard, orb or pad",
    "levels": "different heights of surfaces at least 2 blocks long (ship: of the floor and of the roof), at most 4",
    "pins_per_10": "hazards, orbs and pads per 10 blocks, at most 10",
    "flat": "1 when nothing is built: no hazard, orb or pad, and no solid or one unbroken height (under half a block of difference; ship: floor and roof)",
    "solid_per_10": "solid area in blocks per 10 blocks of length, at most 40",
    "is_ship": "1 for a ship section (equal on both sides of a pair)",
}
FEATURE_NAMES = tuple(FEATURES)
INDEX = {k: i for i, k in enumerate(FEATURE_NAMES)}


# ---------------------------------------------------------------- inputs
def _boxes(rows, name: str, width: int = 4) -> np.ndarray:
    a = np.asarray(list(rows or []), float).reshape(-1, width)
    if not np.isfinite(a).all():
        raise ValueError(f"{name} holds a value that is not a number")
    return a


def check_case(case: dict) -> dict:
    """A case with arrays in place of lists; ValueError says what is wrong with it."""
    cid = case.get("id")
    mode = case.get("mode", "cube")
    if mode not in ("cube", "ship"):
        raise ValueError(f"{cid}: mode {mode!r} is not supported (cube, ship)")
    x0, x1 = float(case["x0"]), float(case["x1"])
    if not x1 - x0 >= BLOCK:
        raise ValueError(f"{cid}: the stretch must be at least one block long")
    route = case.get("route")
    if route is not None:
        route = _boxes(route, f"{cid}: route", 3)
        route = route[(route[:, 0] >= x0) & (route[:, 0] <= x1)]
        route = route if len(route) >= 2 else None
    out = {"id": cid, "mode": mode, "speed": case.get("speed", "1x"), "x0": x0, "x1": x1, "route": route,
           "pins": _boxes(case.get("pins"), f"{cid}: pins", 2)}
    for k in ("solids", "hazards"):
        a = _boxes(case.get(k), f"{cid}: {k}")
        if len(a) and ((a[:, 2] <= a[:, 0]) | (a[:, 3] <= a[:, 1])).any():
            raise ValueError(f"{cid}: a box of {k} has no area (want x0, y0, x1, y1)")
        out[k] = a[(a[:, 2] > x0) & (a[:, 0] < x1)]
    out["pins"] = out["pins"][(out["pins"][:, 0] >= x0) & (out["pins"][:, 0] < x1)]
    return out


def standing_of(xy: np.ndarray, solids) -> np.ndarray:
    """1 where the height does not change to a neighbouring point AND the floor or a solid's top is right under the
    cube. Both are needed: two samples on either side of a jump's highest point are equally high too."""
    same = np.abs(np.diff(xy[:, 1])) < 0.01
    level = np.r_[False, same] | np.r_[same, False]
    s = np.asarray(solids, float).reshape(-1, 4)
    held = [abs(y - 15) < 1 or bool(((s[:, 0] < x + 15) & (s[:, 2] > x - 15) & (np.abs(s[:, 3] - y + 15) < 1)).any())
            for x, y in xy[:, :2]]
    return (level & np.array(held, bool)).astype(float)


def object_box(oid: int, x: float, y: float, rot: float = 0.0, extra=()) -> list[float]:
    """The drawn box of an object: its size in the object table times its scale keys (32, or 128 and 129)."""
    from gdmaker.ir import taxonomy
    info = taxonomy.info(int(oid))
    if info is None:
        raise ValueError(f"object {oid} is not in the object table")
    d = {str(k): v for k, v in extra or ()}
    both = float(d.get("32", 1.0))
    w, h = info.width * float(d.get("128", both)) / 2, info.height * float(d.get("129", both)) / 2
    if round(float(rot)) % 180 == 90:
        w, h = h, w
    return [x - w, y - h, x + w, y + h]


def case_from_layout(layout: dict, mode: str, speed: str = "1x", trace_xy=None, cid=None) -> dict:
    """The case of a section layout ``{"rects", "objects", "spawn_y", "length"}`` (module docstring)."""
    from gdmaker.ir import taxonomy
    solids = [list(map(float, r)) for r in layout.get("rects") or []]
    hazards, pins = [], []
    for o in layout.get("objects") or []:
        cat = taxonomy.category(int(o[0]))
        rot, extra = (o[3] if len(o) > 3 else 0.0), (o[6] if len(o) > 6 else ())
        if cat == "solid":
            solids.append(object_box(o[0], float(o[1]), float(o[2]), rot, extra))
        elif cat == "hazard":
            hazards.append(object_box(o[0], float(o[1]), float(o[2]), rot, extra))
        elif cat in ("orb", "pad"):
            pins.append([float(o[1]), float(o[2])])
    trace_xy = layout.get("trace_xy") if trace_xy is None else trace_xy
    route = None
    if trace_xy is not None and len(trace_xy) >= 2:
        t = np.asarray(trace_xy, float)
        if t.ndim != 2 or t.shape[1] not in (2, 3):
            raise ValueError(f"{cid}: trace_xy must be [[x, y], ...]")
        route = t if t.shape[1] == 3 else np.c_[t, standing_of(t, solids)]
    return {"id": cid, "mode": mode, "speed": speed, "x0": 0.0, "x1": float(layout["length"]), "solids": solids,
            "hazards": hazards, "pins": pins, "route": None if route is None else route.tolist()}


def extract_span_layout(level, x0: float, x1: float, mode: str, speed: str, trace=None) -> dict:
    """The stretch [x0, x1) of a finished level as a layout of its own, x from 0. The level is not changed.
    Solids are cut at the edges. ``trace``: a ``sim.Trace`` or rows [x, y] or [x, y, standing] in level units."""
    from gdmaker.ir import taxonomy
    rects, objects = [], []
    for o in level.objects:
        cat = taxonomy.category(o.id)
        if cat not in ("solid", "hazard", "orb", "pad"):
            continue
        b = object_box(o.id, o.x, o.y, o.rotation, o.extra)
        if b[2] <= x0 or b[0] >= x1:
            continue
        if cat == "solid":
            rects.append([max(b[0], x0) - x0, b[1], min(b[2], x1) - x0, b[3]])
        else:
            objects.append([o.id, o.x - x0, o.y, o.rotation, o.flip_x, o.flip_y, [list(p) for p in o.extra]])
    out = {"rects": rects, "objects": objects, "spawn_y": 105.0, "length": x1 - x0, "mode": mode, "speed": speed}
    if trace is not None:
        rows = [[p.x, p.y] for p in trace.points] if hasattr(trace, "points") else [list(p) for p in trace]
        rows = [[r[0] - x0, *r[1:]] for r in rows if x0 <= r[0] < x1]
        out["trace_xy"] = rows or None
        if rows:
            out["spawn_y"] = rows[0][1] + WORLD
    return out


# ---------------------------------------------------------------- grid helpers
def raster(boxes: np.ndarray, x0: float, x1: float) -> np.ndarray:
    """Cells [column, row] whose centre area a box covers at least half way along each side."""
    cols = max(1, int(np.ceil((x1 - x0) / CELL - 1e-9)))
    g = np.zeros((cols, ROWS), bool)
    q = np.floor((boxes - np.array([x0, 0.0, x0, 0.0])) / CELL + 0.5).astype(int)
    for a, b, c, d in np.clip(q, 0, [cols, ROWS, cols, ROWS]):
        g[a:c, b:d] = True
    return g


def _runs(line: np.ndarray) -> np.ndarray:
    """[start, end) of every unbroken run of True."""
    d = np.diff(np.r_[0, line.astype(np.int8), 0])
    return np.c_[np.flatnonzero(d == 1), np.flatnonzero(d == -1)]


def label(g: np.ndarray) -> tuple[np.ndarray, int]:
    """4-connected pieces of a grid: (labels 1..n, n). Runs of each column, joined to the runs they touch."""
    parent = [0]

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    lab = np.zeros(g.shape, int)
    prev: list = []
    for c in range(g.shape[0]):
        now = []
        for a, b in _runs(g[c]) if g[c].any() else ():
            me = len(parent)
            parent.append(me)
            for pa, pb, pid in prev:
                if pa < b and a < pb:
                    parent[find(pid)] = find(me)
            now.append((a, b, me))
            lab[c, a:b] = me
        prev = now
    roots = np.array([find(i) for i in range(len(parent))])
    ids = np.unique(roots[1:]) if len(parent) > 1 else np.zeros(0, int)
    remap = np.zeros(len(parent), int)
    remap[ids] = np.arange(1, len(ids) + 1)
    return remap[roots][lab], len(ids)


def _under(S: np.ndarray, x: float, base: float):
    """The unbroken surface of height ``base`` under a player at x: (from, to), or None. Gaps up to 1 unit close."""
    iv = S[np.abs(S[:, 3] - base) < 1.0][:, [0, 2]]
    best, cur = None, None
    for a, b in iv[np.argsort(iv[:, 0])]:
        if cur is not None and a <= cur[1] + 1.0:
            cur[1] = max(cur[1], b)
        else:
            cur = [a, b]
        share = min(cur[1], x + 15.0) - max(cur[0], x - 15.0)
        if share > 0 and (best is None or share >= best[0]):
            best = (share, cur)
    return None if best is None else tuple(best[1])


# ---------------------------------------------------------------- the numbers
def features(case: dict) -> dict:
    """Every entry of FEATURES for one case, in order."""
    c = check_case(case)
    x0, x1, S, H, P, R = c["x0"], c["x1"], c["solids"], c["hazards"], c["pins"], c["route"]
    ship = c["mode"] == "ship"
    tens = (x1 - x0) / BLOCK / 10.0
    f = dict.fromkeys(FEATURE_NAMES, 0.0)
    f.update(thickness_regular=1.0, hazard_grounded_share=1.0, hazard_sliver_clear_min=CLEAR_CAP, is_ship=float(ship))
    g = raster(S, x0, x1)
    ncol = len(g)
    lab, n = label(g)
    size = np.bincount(lab.ravel(), minlength=n + 1).astype(float)
    size[0] = 0.0
    total = size.sum()
    line = None                                                          # the player's row in every column
    if R is not None:
        mid = x0 + (np.arange(ncol) + .5) * CELL
        line = np.clip(np.interp(mid, R[:, 0], R[:, 1]) / CELL, 0, ROWS - 1).astype(int)
    elif ship:                                                           # the widest gap of the column, below 10 blocks
        line = np.zeros(ncol, int)
        for k in range(ncol):
            r = _runs(~g[k, :10 * PER_BLOCK])
            a, b = r[np.argmax(r[:, 1] - r[:, 0])] if len(r) else (0, 0)
            line[k] = (a + b) // 2

    speck = np.flatnonzero((size > 0) & (size < AREA))
    heights = [np.zeros(1, int)]                                         # what the player sees as "the ground"
    surfaces = []                                                        # (length in cells, row above it, start, cut off)
    if n:
        f["big_piece_share"] = float(size[size >= 4 * AREA].sum() / total)
        f["speck_share"] = float(size[speck].sum() / total)
        top = g.copy()
        top[:, :-1] &= ~g[:, 1:]
        clear = even = pairs = 0
        depth = np.zeros(g.shape, int)                                   # solid cells from here straight down
        depth[:, 0] = g[:, 0]
        for j in range(1, ROWS):
            depth[:, j] = (depth[:, j - 1] + 1) * g[:, j]
        for j in np.flatnonzero(top.any(0)):
            for a, b in _runs(top[:, j]):
                surfaces.append((b - a, j + 1, a, a == 0 or b == ncol))
                clear += int((~g[a:b, j + 1:j + 1 + 3 * PER_BLOCK].any(1)).sum())
                d = depth[a:b, j]
                even += int((d[1:] == d[:-1]).sum())
                pairs += b - a - 1
        runs = np.array([s[0] for s in surfaces], float) / PER_BLOCK
        # a surface cut by the edge of the stretch goes on outside it: it is not held to be short
        known = np.array([not s[3] for s in surfaces])
        f["top_run_3b_share"] = float(runs[(runs >= 3) | ~known].sum() / runs.sum())
        f["top_run_median"] = float(min(8.0, np.median(runs)))
        f["top_run_p90"] = float(min(16.0, np.percentile(runs, 90)))
        f["thickness_regular"] = even / pairs if pairs else 1.0
        f["land_2b_share"] = float(((runs >= 2) | ~known).mean())
        f["land_3b_share"] = float(((runs >= 3) | ~known).mean())
        f["headroom_share"] = clear / float(top.sum())
        # steps of less than a block along the surfaces that face the player
        sky = np.where(g.any(1), ROWS - np.argmax(g[:, ::-1], axis=1), 0)
        if line is not None:
            rows = np.arange(ROWS)[None, :]
            low = g & (rows < line[:, None])
            floor = np.where(low.any(1), ROWS - np.argmax(low[:, ::-1], axis=1), 0)
            high = g & (rows >= line[:, None])
            roof = np.where(high.any(1), np.argmax(high, axis=1), ROWS)
            steps = [np.abs(np.diff(floor)), np.abs(np.diff(roof))]
        else:
            steps = [np.abs(np.diff(sky))]
        built = np.flatnonzero(sky)                                      # a pit between two platforms is a height too
        heights = [floor, roof] if ship else [np.array([s[1] for s in surfaces]), sky[built[0]:built[-1] + 1]]
        f["notches_per_10"] = min(20.0, float(sum(((d > 0) & (d < PER_BLOCK)).sum() for d in steps)) / tens)
        # loose thin pieces
        cc, rr = np.nonzero(lab)
        ids = lab[cc, rr]
        lo_c, lo_r = np.full(n + 1, ncol), np.full(n + 1, ROWS)
        hi_c, hi_r = np.zeros(n + 1, int), np.zeros(n + 1, int)
        np.minimum.at(lo_c, ids, cc), np.minimum.at(lo_r, ids, rr)
        np.maximum.at(hi_c, ids, cc), np.maximum.at(hi_r, ids, rr)
        w, h = (hi_c - lo_c + 1)[1:], (hi_r - lo_r + 1)[1:]
        thin = (np.minimum(w, h) == 1) & (np.maximum(w, h) >= 4) & (size[1:] < 4 * AREA)
        loose = (lo_r[1:] > 0) & (lo_c[1:] > 0) & (hi_c[1:] < ncol - 1)
        f["slivers_per_10"] = min(20.0, float((loose & (thin | (size[1:] < AREA))).sum()) / tens)
        # columns of two or more thin layers near the player
        stacked = 0
        for k in range(ncol):
            a, b = (0, ROWS) if line is None else (max(0, line[k] - FRAME_REACH), line[k] + FRAME_REACH + 1)
            r = _runs(g[k, a:b]) if g[k, a:b].any() else np.zeros((0, 2), int)
            stacked += int(((r[:, 1] - r[:, 0]) <= 2).sum() >= 2)
        f["thin_stack_share"] = stacked / ncol
        # loose small pieces where the player is
        small = np.isin(lab, np.flatnonzero((size > 0) & (size < 2 * AREA)))
        if small.any() and R is None:
            f["path_clutter_share"] = float(small.any(1).mean())
        elif small.any():
            hit, k = 0, int(1.5 * PER_BLOCK)
            for x, y, st in R:
                i, j = int((x - x0) / CELL), int(y / CELL)
                box = slice(max(0, i - k), i + k + 1), slice(max(0, j - k), j + k + 1)
                near = set(lab[box][small[box]].tolist())
                if near and st > .5:                                     # not the piece the player stands on
                    under = int(round((y - 15.0) / CELL)) - 1
                    if 0 <= under < ROWS:
                        near -= set(lab[max(0, i - 2):i + 3, under].tolist())
                hit += bool(near)
            f["path_clutter_share"] = hit / len(R)

    if len(H):
        h = H[np.argsort(H[:, 0], kind="stable")]
        if len(h) > 1:
            gaps = []                                                    # a floor and a roof spike are no pair
            for i in range(1, len(h)):
                before = h[:i][np.abs(h[:i, 1] - h[i, 1]) < 4 * BLOCK]
                if len(before):
                    gaps.append((h[i, 0] - before[:, 2].max()) / BLOCK)
            f["hazard_gap_unclear_share"] = sum(g_ < -0.25 or 0.2 <= g_ < 2.0 for g_ in gaps) / len(gaps) if gaps else 0.0
        long_ = [(x0 + a * CELL, x0 + (a + m) * CELL, j * CELL, cut) for m, j, a, cut in surfaces
                 if m >= 2 * PER_BLOCK or cut]
        under = g.copy()                                                 # lower faces, for spikes that hang
        under[:, 1:] &= ~g[:, :-1]
        hang = []
        for j in np.flatnonzero(under.any(0)):
            hang += [(x0 + a * CELL, x0 + b * CELL, j * CELL) for a, b in _runs(under[:, j]) if b - a >= 2 * PER_BLOCK]
        ok = 0
        for a, b, cx, d in h:
            m = (a + cx) / 2
            ok += bool(b < CELL or any(s[0] <= m <= s[1] and abs(b - s[2]) <= CELL for s in long_)
                       or any(s[0] <= m <= s[1] and abs(d - s[2]) <= CELL for s in hang))
        f["hazard_grounded_share"] = ok / len(h)
        if len(speck):
            cc, rr = np.nonzero(np.isin(lab, speck))
            px, py = x0 + (cc + .5) * CELL, (rr + .5) * CELL
            dist = np.array([np.hypot(np.maximum(0, np.maximum(a - px, px - cx)),
                                      np.maximum(0, np.maximum(b - py, py - d))).min() for a, b, cx, d in h]) / BLOCK
            f["hazard_near_sliver_share"] = float((dist < 1.0).mean())
            f["hazard_sliver_clear_min"] = float(min(CLEAR_CAP, dist.min()))

    # landings
    if R is not None and not ship:
        land, ahead = [], []
        st = R[:, 2] > .5
        for i in np.flatnonzero(st[1:] & ~st[:-1]) + 1:
            x, base = R[i, 0], R[i, 1] - 15.0
            wall = S[(S[:, 1] < base + 29) & (S[:, 3] > base + 1) & (S[:, 0] >= x)][:, 0]
            haz = H[(H[:, 1] < base + 29) & (H[:, 3] > base + 1) & (H[:, 0] >= x)][:, 0]
            a, b = -np.inf, np.inf
            if base >= 1.0:
                got = _under(S, x, base)
                if got is None:
                    continue
                a, b = got
            a, b = (-np.inf if a <= x0 + 1 else a), (np.inf if b >= x1 - 1 else b)
            land.append(min(LAND_CAP, (b - a) / BLOCK))
            ahead.append(min(LAND_CAP, max(0.0, min([b, *wall, *haz]) - x) / BLOCK))
        f["route_land_min"] = float(min(land)) if land else LAND_CAP
        f["route_ahead_min"] = float(min(ahead)) if ahead else LAND_CAP
    elif not ship:
        known = [s[0] / PER_BLOCK for s in surfaces if not s[3]]
        f["route_land_min"] = f["route_ahead_min"] = float(min([LAND_CAP, *known]))

    if ship:
        # a line inside a solid is in no corridor: the solid around it is neither floor nor roof
        framed = np.array([bool(not g[k, y] and g[k, max(0, y - FRAME_REACH):y].any() and g[k, y + 1:y + FRAME_REACH + 1].any())
                           for k, y in enumerate(line)])
        f["ship_framed_share"] = float(framed.mean())
        f["ship_frame_run"] = float(max([b - a for a, b in _runs(framed)] or [0]) / ncol)

    pins = len(H) + len(P)
    if ship:
        cut = [np.flatnonzero(np.diff(h)) + 1 for h in heights]
        levels = {(i, int(p[0])) for i, h in enumerate(heights) for p in np.split(h, cut[i]) if len(p) >= 2 * PER_BLOCK}
    else:
        levels = {j for m, j, _a, _cut in surfaces if m >= 2 * PER_BLOCK}
    f["has_content"] = float(bool(n or pins))
    f["levels"] = float(min(4, len(levels)))
    f["pins_per_10"] = min(10.0, pins / tens)
    f["flat"] = float(pins == 0 and (n == 0 or all(np.ptp(h) < PER_BLOCK / 2 for h in heights)))
    f["solid_per_10"] = min(40.0, total / AREA / tens)
    return f


def vector(case: dict) -> np.ndarray:
    f = features(case)
    return np.array([f[k] for k in FEATURE_NAMES], float)


# ---------------------------------------------------------------- two rules, fixed before any result was seen
FLAT_PENALTY = 3.0


def rule_single_continuity(x) -> np.ndarray:
    """The existing level measures (s7_benchmarks): long top runs + big pieces - specks, minus 3 when nothing is built."""
    x = np.atleast_2d(x)
    v = lambda k: x[:, INDEX[k]]
    return v("top_run_3b_share") + v("big_piece_share") - v("speck_share") - FLAT_PENALTY * v("flat")


def rule_composite_v1(x) -> np.ndarray:
    """Four axes from 0 to 1 (continuity, no slivers, hazards, landing or ship framing), half an axis for deliberate
    variation, minus 3 when nothing is built. Plain means; no weight was fitted to anything."""
    x = np.atleast_2d(x)
    v = lambda k: x[:, INDEX[k]]
    part = lambda a, full: np.minimum(1.0, a / full)
    ship = v("is_ship") > .5
    continuity = (v("big_piece_share") + v("top_run_3b_share") + 1 - part(v("notches_per_10"), 5) + v("thickness_regular")) / 4
    slivers = (1 - v("speck_share") + 1 - part(v("slivers_per_10"), 3) + 1 - part(v("thin_stack_share"), .5)
               + 1 - v("path_clutter_share")) / 4
    hazards = (v("hazard_grounded_share") + 1 - v("hazard_near_sliver_share") + 1 - v("hazard_gap_unclear_share")) / 3
    landing = np.where(ship, (v("ship_framed_share") + v("ship_frame_run")) / 2,
                       (v("land_2b_share") + v("land_3b_share") + v("headroom_share") + part(v("route_land_min"), 3)) / 4)
    variation = (part(v("levels"), 3) + part(v("pins_per_10"), 3)) / 2
    return continuity + slivers + hazards + landing + .5 * variation - FLAT_PENALTY * v("flat")


RULES = {"rule_single_continuity": rule_single_continuity, "rule_composite_v1": rule_composite_v1}


# ---------------------------------------------------------------- the ranker's forward pass
def rank_scores(weights: dict, scaler: dict, x) -> np.ndarray:
    """Scores of raw feature rows with a frozen model: higher = read as clearer. Only differences between two
    layouts of the same section mean anything."""
    z = np.clip((np.atleast_2d(np.asarray(x, float)) - scaler["mean"]) / scaler["std"], -5.0, 5.0)
    if "w" in weights:
        return z @ weights["w"] + float(weights["b"])
    return np.tanh(z @ weights["W"] + weights["b"]) @ weights["v"]
