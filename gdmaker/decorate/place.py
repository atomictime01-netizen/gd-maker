"""Dress a bare level according to a design: the placer of ``gdmaker.decorate``.

What it does, in the order of the code:

1. **Shapes.** The hitboxes of all solid blocks are merged into their true outline: touching blocks become one
   shape with one edge around it (``outline_of``), so a platform built from 40 blocks is drawn as one platform.
2. **Structure.** Every shape gets a fill in the block colour's deep tone, the full block colour falling in from
   its top as a gradient, a faint line at every block seam, a bright line just inside its edge and a glow outside
   its edges. A shape that is thin all the way through is drawn as one bar instead. What is drawn is exactly the
   hitbox: the look never promises a floor that is not there.
3. **Around the structure.** Supports under floating platforms (left out where the player passes underneath) and
   a warning glow where a hazard stands on a surface.
4. **Background.** A band of the glow colour along the horizon; the design's shapes for each part of the song:
   rows of silhouettes on the ground, large shapes on the bars of the music, small things scattered. Bright ones
   keep away from the player's path.
5. **Colour and beat.** Colour triggers change every channel when the music moves to another section; pulse
   triggers flash the glow (and, in loud parts, the blocks and the background) on the beats; a flash marks each
   drop.

It never adds, moves or removes anything the player can touch: solids only get a colour and a drawing layer,
every added object is of type Decoration or a colour/pulse trigger (checked at the end), and
``same_play`` replays the validated presses on the decorated level to prove that nothing changed.

Units: 30 units = 1 block; the ground's top is y = 0. Object keys are cited in configs/decoration_d2.json.
"""
from __future__ import annotations

import json
import math
import random
from dataclasses import replace
from functools import lru_cache
from pathlib import Path

import numpy as np

from gdmaker import metrics
from gdmaker.data.sections import merge_rectangles
from gdmaker.decorate import design as D
from gdmaker.ir import LevelIR, taxonomy
from gdmaker.ir.model import LevelObject

TILE = 30.0
Box = tuple[float, float, float, float]            # x0, y0, x1, y1
OBJECT_TABLE = Path(__file__).resolve().parents[1] / "vendor" / "gdlevelgen" / "data" / "objects_2.2081.json"


@lru_cache(maxsize=1)
def _sprite_sizes() -> dict[int, tuple[float, float]]:
    """Sprite size in units of every object [vendored object table, field sprite_size]."""
    table = json.loads(OBJECT_TABLE.read_text(encoding="utf-8"))["objects"]
    rows = table.values() if isinstance(table, dict) else table
    return {int(o["id"]): tuple(o["sprite_size"]) for o in rows if o.get("sprite_size")}


# ---- geometry ------------------------------------------------------------------------------------------------

def boxes_of(level: LevelIR, category: str) -> list[Box]:
    """Hitboxes (x0, y0, x1, y1) of the level's objects of one category ('solid' or 'hazard')."""
    out = []
    for o in level.objects:
        info = taxonomy.info(o.id)
        if info is None or info.category != category:
            continue
        hb = metrics._hitbox(o)
        if hb is None:
            continue
        x0, x1, y0, y1 = hb
        if x1 - x0 > 0.2 and y1 - y0 > 0.2:
            out.append((round(x0, 2), round(y0, 2), round(x1, 2), round(y1, 2)))
    return out


def clusters(boxes: list[Box]) -> list[list[Box]]:
    """Boxes grouped into runs along x with no gap between them (each group is outlined on its own)."""
    out: list[list[Box]] = []
    end = -math.inf
    for b in sorted(boxes):
        if b[0] > end + 0.01:
            out.append([])
        out[-1].append(b)
        end = max(end, b[2])
    return out


def _runs(mask: np.ndarray) -> list[tuple[int, int]]:
    """[start, stop) of every run of True in a 1-d mask."""
    edges = np.flatnonzero(np.diff(np.concatenate(([0], mask.astype(np.int8), [0]))))
    return [(int(edges[k]), int(edges[k + 1])) for k in range(0, len(edges), 2)]


def cells(boxes: list[Box]):
    """The union of the boxes on the grid cut by all their edges: (xs, ys, filled, through_x, through_y).

    ``filled[i, j]`` says whether the cell between xs[i], xs[i + 1] and ys[j], ys[j + 1] is solid;
    ``through_x`` / ``through_y`` give, for a solid cell, how wide / high the solid is through that cell."""
    xs = sorted({b[0] for b in boxes} | {b[2] for b in boxes})
    ys = sorted({b[1] for b in boxes} | {b[3] for b in boxes})
    xi, yi = {x: i for i, x in enumerate(xs)}, {y: i for i, y in enumerate(ys)}
    f = np.zeros((len(xs) - 1, len(ys) - 1), bool)
    for x0, y0, x1, y1 in boxes:
        f[xi[x0]:xi[x1], yi[y0]:yi[y1]] = True
    wx, wy = np.diff(xs), np.diff(ys)
    # how far the solid reaches down from each cell's top, up from its bottom, and to both sides
    down = np.zeros(f.shape)
    for j in range(f.shape[1]):
        down[:, j] = np.where(f[:, j], wy[j] + (down[:, j - 1] if j else 0.0), 0.0)
    up = np.zeros(f.shape)
    for j in range(f.shape[1] - 1, -1, -1):
        up[:, j] = np.where(f[:, j], wy[j] + (up[:, j + 1] if j + 1 < f.shape[1] else 0.0), 0.0)
    right = np.zeros(f.shape)
    for i in range(f.shape[0] - 1, -1, -1):
        right[i] = np.where(f[i], wx[i] + (right[i + 1] if i + 1 < f.shape[0] else 0.0), 0.0)
    left = np.zeros(f.shape)
    for i in range(f.shape[0]):
        left[i] = np.where(f[i], wx[i] + (left[i - 1] if i else 0.0), 0.0)
    return xs, ys, f, (down, up, left, right)


def outline_of(boxes: list[Box]) -> list[tuple[str, float, float, float, float]]:
    """The true edge of the union of the boxes, as segments (side, from, to, at, depth).

    side 'top' / 'bottom': a horizontal piece from x = from to x = to at y = at; 'left' / 'right': a vertical
    piece from y = from to y = to at x = at. The side says where the open space is. depth is how far the solid
    goes on behind the edge (the least over the piece). Edges between two touching boxes are not edges."""
    xs, ys, f, (down, up, left, right) = cells(boxes)
    pad_y = np.zeros((f.shape[0], 1), bool)
    pad_x = np.zeros((1, f.shape[1]), bool)
    top = f & ~np.concatenate((f[:, 1:], pad_y), axis=1)
    bottom = f & ~np.concatenate((pad_y, f[:, :-1]), axis=1)
    lft = f & ~np.concatenate((pad_x, f[:-1]), axis=0)
    rgt = f & ~np.concatenate((f[1:], pad_x), axis=0)
    out = []
    for j in range(f.shape[1]):
        for a, b in _runs(top[:, j]):
            out.append(("top", xs[a], xs[b], ys[j + 1], float(down[a:b, j].min())))
        for a, b in _runs(bottom[:, j]):
            out.append(("bottom", xs[a], xs[b], ys[j], float(up[a:b, j].min())))
    for i in range(f.shape[0]):
        for a, b in _runs(lft[i]):
            out.append(("left", ys[a], ys[b], xs[i], float(right[i, a:b].min())))
        for a, b in _runs(rgt[i]):
            out.append(("right", ys[a], ys[b], xs[i + 1], float(left[i, a:b].min())))
    return out


def thin_rects(boxes: list[Box], rects: list[Box], limit: float) -> list[bool]:
    """For each rectangle of the union: is the *shape* thinner than ``limit`` everywhere inside it?

    The rectangles come from cutting the shape into columns, so an irregular block is cut into many narrow
    rectangles; the width of a rectangle says nothing. (d1 asked the rectangle and painted such blocks as bars.)"""
    xs, ys, f, (down, up, left, right) = cells(boxes)
    xi, yi = {x: i for i, x in enumerate(xs)}, {y: i for i, y in enumerate(ys)}
    wx, wy = np.diff(xs)[:, None], np.diff(ys)[None, :]
    least = np.minimum(left + right - wx, down + up - wy)
    return [bool(least[xi[x0]:xi[x1], yi[y0]:yi[y1]].max() < limit) for x0, y0, x1, y1 in rects]


class Columns:
    """Rectangles filed by 60-unit column, to ask what solid lies under or over a point."""

    def __init__(self, rects: list[Box]):
        self.cols: dict[int, list[Box]] = {}
        for r in rects:
            for c in range(int(r[0] // 60), int(r[2] // 60) + 1):
                self.cols.setdefault(c, []).append(r)

    def top_below(self, x: float, y: float) -> float:
        """The highest solid top at x that is not above y (0 = the ground)."""
        return max((r[3] for r in self.cols.get(int(x // 60), ()) if r[0] <= x <= r[2] and r[3] <= y + 0.01), default=0.0)

    def bottom_above(self, x: float, y: float) -> float | None:
        return min((r[1] for r in self.cols.get(int(x // 60), ()) if r[0] <= x <= r[2] and r[1] >= y - 0.01), default=None)


def path_band(trace) -> dict[int, tuple[float, float]]:
    """Lowest and highest centre of the player in every 30-unit column of the validated run."""
    band: dict[int, tuple[float, float]] = {}
    for p in (trace.points if trace is not None else ()):
        c = int(p.x // TILE)
        lo, hi = band.get(c, (p.y, p.y))
        band[c] = (min(lo, p.y), max(hi, p.y))
    return band


# ---- objects -------------------------------------------------------------------------------------------------

def _scaled(sx: float, sy: float) -> list[tuple[str, str]]:
    """Scale keys as rated levels write them: key 32 alone for an even scale, keys 128 and 129 (without 32) for
    an uneven one. [VERIFIED 2026-11-30: 60 rated levels, 445,578 objects with 32 only, 102,251 with 128+129]"""
    if abs(sx - sy) < 1e-4:
        return [] if abs(sx - 1.0) < 1e-4 else [("32", f"{sx:.4f}")]
    return [("128", f"{sx:.4f}"), ("129", f"{sy:.4f}")]


def _obj(oid: int, x: float, y: float, channel: int, z: int, order: int, sx: float = 1.0, sy: float = 1.0,
         rotation: float = 0.0, flip_y: bool = False) -> LevelObject:
    extra = [("21", str(channel)), ("24", str(z)), ("25", str(order))] + _scaled(sx, sy)
    return LevelObject(oid, round(x, 3), round(y, 3), float(rotation), False, flip_y, tuple(extra))


def _pieces(a: float, b: float, longest: float) -> list[tuple[float, float]]:
    n = max(1, math.ceil((b - a) / longest - 1e-9))
    step = (b - a) / n
    return [(a + k * step, a + (k + 1) * step) for k in range(n)]


class Placer:
    def __init__(self, level: LevelIR, design: dict, cfg: dict, trace=None, seed: int = 0):
        self.level, self.design, self.cfg = level, design, cfg
        self.kit = cfg["kits"][design["kit"]]
        self.ids, self.ch, self.z = cfg["objects"], cfg["channels"], cfg["z"]
        self.rng = random.Random(f"decorate:{seed}:{design['kit']}")
        self.band = path_band(trace)
        self.out: dict[str, list[LevelObject]] = {k: [] for k in
                                                  ("fill", "light", "grid", "line", "glow", "support", "danger",
                                                   "horizon", "motif", "colour", "pulse")}
        self.longest = cfg["structure"]["max_tile_blocks"] * TILE

    # -- structure --

    def structure(self) -> None:
        st = self.cfg["structure"]
        t = st["outline_units"]
        g_lo, g_hi = st["glow_units"]
        glow_h = g_lo + (g_hi - g_lo) * self.design["glow"] * self.kit["glow"]
        seams = self.kit.get("grid", 0.0) > 0
        solids = boxes_of(self.level, "solid")
        self.rects: list[Box] = []
        for group in clusters(solids):
            rects = merge_rectangles(group)
            self.rects += rects
            for (x0, y0, x1, y1), thin in zip(rects, thin_rects(group, rects, st["thin_units"])):
                for xa, xb in _pieces(x0, x1, self.longest):
                    for ya, yb in _pieces(y0, y1, self.longest):
                        self.out["fill"].append(_obj(self.ids["fill"], (xa + xb) / 2, (ya + yb) / 2,
                                                     self.ch["thin" if thin else "fill"], self.z["structure"], 10,
                                                     (xb - xa) / TILE, (yb - ya) / TILE))
                if thin or not seams:
                    continue
                # a faint line at every block seam, counted from the rectangle's own corner
                x = x0 + TILE
                while x < x1 - 6.0:
                    for ya, yb in _pieces(y0, y1, self.longest):
                        self.out["grid"].append(_obj(self.ids["line"], x, (ya + yb) / 2, self.ch["grid"],
                                                     self.z["structure"], 14, (yb - ya) / TILE, st["grid_units"],
                                                     rotation=90.0))
                    x += TILE
                y = y0 + TILE
                while y < y1 - 6.0:
                    for xa, xb in _pieces(x0, x1, self.longest):
                        self.out["grid"].append(_obj(self.ids["line"], (xa + xb) / 2, y, self.ch["grid"],
                                                     self.z["structure"], 14, (xb - xa) / TILE, st["grid_units"]))
                    y += TILE
            for side, a, b, at, depth in outline_of(group):
                on_ground = side == "bottom" and at <= 0.01
                if on_ground:
                    continue
                horizontal = side in ("top", "bottom")
                inward = {"top": -1, "bottom": 1, "left": 1, "right": -1}[side]
                weak = 1.0 if side == "top" else st["side_glow"]
                for pa, pb in _pieces(a, b, self.longest):
                    mid, length = (pa + pb) / 2, pb - pa
                    if depth >= st["thin_units"]:
                        # the line: a 30 x 1 sprite, as long as the piece, t units thick, just inside the edge
                        if horizontal:
                            self.out["line"].append(_obj(self.ids["line"], mid, at + inward * t / 2, self.ch["outline"],
                                                         self.z["structure"], 20, length / TILE, t))
                        else:
                            self.out["line"].append(_obj(self.ids["line"], at + inward * t / 2, mid, self.ch["outline"],
                                                         self.z["structure"], 20, length / TILE, t, rotation=90.0))
                    # the glow: a 30 x 20 strip, bright at its bottom edge; turned so that it fades away from the solid
                    gh = glow_h * weak
                    turn = {"top": 0.0, "right": 90.0, "bottom": 180.0, "left": 270.0}[side]
                    gx, gy = (mid, at - inward * gh / 2) if horizontal else (at - inward * gh / 2, mid)
                    self.out["glow"].append(_obj(self.ids["glow"], gx, gy, self.ch["glow"], self.z["under"], 5,
                                                 length / TILE, gh / 20.0, rotation=turn))
                    if side == "top" and depth >= st["thin_units"]:
                        # the light: the full block colour at the top edge, fading into the deep tone below
                        lh = min(depth, st["light_blocks"] * TILE)
                        self.out["light"].append(_obj(self.ids["shade"], mid, at - lh / 2, self.ch["shade"],
                                                      self.z["structure"], 12, length / TILE, lh / TILE, flip_y=True))
        self.columns = Columns(self.rects)

    def _path_crosses(self, x: float, y_lo: float, y_hi: float, margin: float = 0.0) -> bool:
        for c in (int(x // TILE) - 1, int(x // TILE), int(x // TILE) + 1):
            if c in self.band:
                lo, hi = self.band[c]
                if lo - margin <= y_hi and hi + margin >= y_lo:
                    return True
        return False

    def supports(self) -> None:
        kind = self.kit["supports"]
        if kind == "none":
            return
        for x0, y0, x1, y1 in self.rects:
            w = x1 - x0
            if y0 < 2 * TILE or w < 1.5 * TILE:
                continue
            for px in ([x0 + 15.0, x1 - 15.0] if w >= 4 * TILE else [(x0 + x1) / 2]):
                below = self.columns.top_below(px, y0 - 0.5)
                h = y0 - below
                if kind == "beam":
                    if not TILE <= h <= 10 * TILE or self._path_crosses(px, below, y0, 15.0):
                        continue
                    self.out["support"].append(_obj(self.ids["fill"], px, below + h / 2, self.ch["support"],
                                                    self.z["support"], 0, 6.0 / TILE, h / TILE))
                elif kind == "chain":                              # object 41: a chain 19.5 x 69.5 units
                    if h < 80.0 or self._path_crosses(px, y0 - 70.0, y0, 15.0):
                        continue
                    self.out["support"].append(_obj(41, px, y0 - 34.75, self.ch["support"], self.z["support"], 0))

    def danger(self) -> None:
        """A warning glow where a hazard stands on a surface (ground, or a solid's top) or hangs under one."""
        for x0, y0, x1, y1 in boxes_of(self.level, "hazard"):
            # a hazard's hitbox is smaller than its picture (a spike's starts well above the floor it stands on),
            # so "stands on" means: a surface within half a block under the hitbox
            xm, w = (x0 + x1) / 2, (x1 - x0) + 12.0
            floor = self.columns.top_below(xm, y0 + 3.0)
            if y0 - floor <= 16.0:
                self.out["danger"].append(_obj(self.ids["glow"], xm, floor + 12.0, self.ch["danger"], self.z["under"], 6,
                                               w / TILE, 24.0 / 20.0))
                continue
            above = self.columns.bottom_above(xm, y1 - 3.0)
            if above is not None and above - y1 <= 16.0:
                self.out["danger"].append(_obj(self.ids["glow"], xm, above - 12.0, self.ch["danger"], self.z["under"], 6,
                                               w / TILE, 24.0 / 20.0, rotation=180.0))

    # -- background --

    def horizon(self, x_end: float) -> None:
        """A band of the glow colour along the ground, fading out upwards."""
        h = self.cfg["background"]["horizon_blocks"] * TILE
        for xa, xb in _pieces(0.0, max(x_end, TILE), self.longest):
            self.out["horizon"].append(_obj(self.ids["glow"], (xa + xb) / 2, h / 2, self.ch["horizon"],
                                            self.z["background"], 0, (xb - xa) / TILE, h / 20.0))

    def _shape(self, m: dict, oid: int, x: float, y: float, s: float, far: bool = False, order: int = 4) -> None:
        bright = m["channel"] == "accent"
        if bright and self._path_crosses(x, y, y, self.cfg["limits"]["path_clear_blocks"] * TILE):
            return
        self.out["motif"].append(_obj(oid, x, y, self.ch["far" if far else m["channel"]], self.z["background"],
                                      order, s, s, rotation=float(self.rng.choice(m.get("turn", [0])))))

    def motifs(self, spans: list[tuple[float, float, int, float]], bars: list[float]) -> None:
        """The design's background shapes, each kind laid out its own way (config 'layouts')."""
        zones = self.cfg["zones"]
        density = self.design["density"]
        stride = 4 if density < 0.34 else 2 if density < 0.75 else 1
        size = _sprite_sizes()
        for x_from, x_to, scene_i, _turn in spans:
            names = self.design["scenes"][scene_i]["motifs"]
            on_bars = [n for n in names if self.cfg["motifs"][n]["layout"] == "bars"]
            for k, x in enumerate(b for b in bars[::stride] if x_from <= b < x_to):
                if not on_bars:
                    break
                m = self.cfg["motifs"][on_bars[k % len(on_bars)]]
                oid = self.rng.choice(m["ids"])
                lo, hi = m["scale"]
                s = round(hi if k % 2 == 0 else (lo + hi) / 2, 2)
                if m["zone"] == "ground":
                    y = size[oid][1] * s / 2.0
                else:
                    z_lo, z_hi = zones[m["zone"]]
                    y = (z_lo + (z_hi - z_lo) * (0.15 if (k // len(on_bars)) % 2 == 0 else 0.85)) * TILE
                self._shape(m, oid, x, y, s)
                if m.get("inner"):
                    self._shape(m, oid, x, y, round(s * m["inner"], 2), far=True, order=5)
                if m.get("ring"):
                    self._shape(m, m["ring"], x, y, round(s * 1.5, 2), far=True, order=3)
            for name in names:
                m = self.cfg["motifs"][name]
                if m["layout"] == "band":
                    x = x_from
                    while x < x_to:
                        oid = self.rng.choice(m["ids"])
                        s = round(self.rng.uniform(*m["scale"]), 2)
                        w, h = size[oid][0] * s, size[oid][1] * s
                        y = h / 2.0 if m["zone"] == "ground" else self.rng.uniform(*zones[m["zone"]]) * TILE
                        self._shape(m, oid, x + w / 2.0, y, s, order=2)
                        x += w * m["spacing"]
                elif m["layout"] == "scatter":
                    step = m["every_blocks"] * TILE / (0.4 + 1.2 * density)
                    x = x_from + self.rng.uniform(0.2, 1.0) * step
                    while x < x_to:
                        lo, hi = zones[m["zone"]]
                        self._shape(m, self.rng.choice(m["ids"]), x, self.rng.uniform(lo, hi) * TILE,
                                    round(self.rng.uniform(*m["scale"]), 2), order=6)
                        x += step * self.rng.uniform(0.65, 1.35)

    # -- colour and beat --

    def channel_colours(self, scene: dict, turn: float = 0.0) -> dict[int, tuple[D.RGB, float, bool]]:
        """{channel: (colour, opacity, blending)} for one scene.

        Vivid blocks on a dark background: the fill is the block colour's deep tone and the light at the top is
        the block colour itself; background shapes are the background lifted towards the glow. Dark blocks on a
        vivid background: the fill is the dark block colour, the light is a tint of the glow, and background
        shapes are a lighter and a darker tone of the background."""
        s = {k: (D.turn_hue(v, turn) if turn else v) for k, v in scene.items() if k in D.COLOUR_KEYS}
        strength = self.design["glow"] * self.kit["glow"]
        glow = min(1.0, 0.3 + 0.7 * strength)
        lo, hi = self.cfg["background"]["horizon_opacity"]
        ch = self.ch
        bg, fill, white, black = s["background"], s["fill"], (255, 255, 255), (0, 0, 0)
        if D.bright_blocks(s):
            h, sat, v = D.to_hsv(fill)
            deep = D.hsv(h, min(1.0, sat + 0.1), v * 0.45)
            light = (fill, 1.0, False)
            # the horizon lights the background up in the background's own hue, so the blocks keep theirs
            bh, bs, _bv = D.to_hsv(bg)
            horizon = D.hsv(bh, max(bs, 0.6), 1.0)
            backdrop, far = D.mix(bg, horizon, 0.28), D.mix(bg, horizon, 0.14)
            support = D.mix(bg, s["outline"], 0.3)
        else:
            deep = fill
            light = (D.mix(fill, s["glow"], 0.4), 0.9, False)
            horizon = s["glow"]
            lo, hi = (v * self.cfg["background"]["horizon_on_vivid"] for v in (lo, hi))
            backdrop, far = D.mix(bg, white, 0.16), D.mix(bg, black, 0.28)
            support = D.mix(bg, black, 0.5)
        thin = s["outline"] if D.contrast(s["outline"], bg) >= D.contrast(fill, bg) else fill
        return {
            ch["background"]: (bg, 1.0, False),
            ch["ground"]: (s["ground"], 1.0, False),
            ch["ground2"]: (s["ground"], 1.0, False),
            ch["line"]: (s["outline"], 1.0, False),
            ch["fill"]: (deep, 1.0, False),
            ch["shade"]: light,
            ch["grid"]: (D.mix(deep, s["outline"], 0.35), round(self.cfg["structure"]["grid_opacity"] * self.kit.get("grid", 0.0), 2), False),
            ch["outline"]: (s["outline"], 1.0, False),
            ch["thin"]: (thin, 1.0, False),
            ch["glow"]: (s["glow"], round(glow, 2), True),
            ch["horizon"]: (horizon, round(lo + (hi - lo) * strength, 2), True),
            # two tones for background shapes, so that some sit further back than others
            ch["backdrop"]: (backdrop, 1.0, False),
            ch["far"]: (far, 1.0, False),
            ch["accent"]: (s["accent"], 0.85, False),
            ch["danger"]: (s["danger"], 0.6, True),
            ch["support"]: (support, 1.0, False),
        }

    def colours(self, spans_t: list[tuple[float, float, int, float]], x_of_t) -> dict:
        """Colour triggers at every change of scene; returns the first scene's colours for the level header."""
        first = None
        fade = self.cfg["scene_fade_s"]
        for k, (t0, _t1, scene_i, turn) in enumerate(spans_t):
            cols = self.channel_colours(self.design["scenes"][scene_i], turn)
            if first is None:
                first = cols
                continue
            x = x_of_t(max(0.0, t0 - fade / 2))
            for row, (channel, ((r, g, b), opacity, blending)) in enumerate(sorted(cols.items())):
                extra = [("7", str(r)), ("8", str(g)), ("9", str(b)), ("10", f"{fade:g}"), ("23", str(channel)),
                         ("35", f"{opacity:g}")] + ([("17", "1")] if blending else [])
                self.out["colour"].append(LevelObject(self.cfg["triggers"]["colour"], round(x, 2), 495.0 + 30.0 * row,
                                                      0.0, False, False, tuple(extra)))
        return first or {}

    def _pulse(self, x: float, row: int, channel: int, colour: D.RGB, fade: float, hold: float) -> None:
        r, g, b = colour
        extra = (("7", str(r)), ("8", str(g)), ("9", str(b)), ("46", f"{hold:g}"), ("47", f"{fade:g}"),
                 ("51", str(channel)))
        self.out["pulse"].append(LevelObject(self.cfg["triggers"]["pulse"], round(x, 2), 915.0 + 30.0 * row, 0.0,
                                             False, False, extra))

    def pulses(self, spans_t: list[tuple[float, float, int, float]], tl, x_of_t) -> None:
        p = self.design["pulse"]
        if p < 0.15:
            return
        pc = self.cfg["pulse"]
        beats = [float(b) for b in tl.beats if 0.0 <= b <= tl.duration]
        accents = [tl.accent(b) for b in beats]
        bar = float(np.quantile(accents, pc["important_quantile"])) if accents else 1.0
        downs = np.asarray(tl.downbeats, float)
        ch = self.ch
        for b, acc in zip(beats, accents):
            span = next((s for s in spans_t if s[0] <= b < s[1]), spans_t[-1])
            scene = self.design["scenes"][span[2]]
            cols = self.channel_colours(scene, span[3])
            down = bool(len(downs)) and float(np.min(np.abs(downs - b))) < 0.03
            x = x_of_t(b)
            energy = scene["energy"]
            if energy == "low" and not down:
                continue
            self._pulse(x, 0, ch["glow"], D.mix(cols[ch["glow"]][0], (255, 255, 255), 0.35 + 0.4 * p), pc["fade_s"][0], pc["hold_s"])
            if (energy == "mid" and down) or energy == "high":
                self._pulse(x, 1, ch["outline"], D.mix(cols[ch["outline"]][0], (255, 255, 255), 0.6), pc["fade_s"][0], pc["hold_s"])
            if energy == "high" and acc >= bar > 0.0:
                self._pulse(x, 4, ch["shade"], D.mix(cols[ch["shade"]][0], (255, 255, 255), 0.25 + 0.4 * p),
                            pc["fade_s"][0], pc["hold_s"])
                self._pulse(x, 2, ch["background"], D.mix(cols[ch["background"]][0], cols[ch["glow"]][0], 0.2 + 0.3 * p),
                            pc["fade_s"][1], pc["hold_s"])
        for t in tl.drops:
            span = next((s for s in spans_t if s[0] <= t < s[1]), spans_t[-1])
            bg = self.channel_colours(self.design["scenes"][span[2]], span[3])[ch["background"]][0]
            self._pulse(x_of_t(t), 3, ch["background"], D.mix(bg, (255, 255, 255), 0.15 + 0.5 * p), pc["drop_fade_s"], 0.05)


def _header(level: LevelIR, first: dict, kit: dict) -> tuple:
    """The level header with our channels' starting colours and the kit's background and ground pictures."""
    def entry(channel: int, colour, opacity: float, blending: bool) -> str:
        r, g, b = colour
        # one entry per colour, in the form of the game's own header (configs/level_header_2.2091.json)
        return (f"1_{r}_2_{g}_3_{b}_11_255_12_255_13_255_4_-1_6_{channel}" + ("_5_1" if blending else "")
                + f"_7_{opacity:g}_15_1_18_0_8_1")
    out = []
    for k, v in level.header_extra:
        if k == "kS38":
            kept = [e for e in v.split("|") if e and not any(f"_6_{c}_" in e + "_" for c in first)]
            v = "|".join(kept + [entry(c, *first[c]) for c in sorted(first)]) + "|"
        elif k == "kA6":
            v = str(kit["background"])
        elif k == "kA7":
            v = str(kit["ground"])
        out.append((k, v))
    return tuple(out)


def decorate(level: LevelIR, tl, x_of_t, design: dict, cfg: dict | None = None, trace=None, seed: int = 0
             ) -> tuple[LevelIR, dict]:
    """The decorated level and a log of what was added. ``x_of_t`` gives the level x of a song time in seconds;
    ``trace`` is the validated run (gdmaker.sim.Trace), used to keep the player's path clear."""
    cfg = cfg or D.load_config()
    p = Placer(level, design, cfg, trace, seed)
    spans_t = D.scene_plan(design, tl.sections, tl.duration)
    spans_x = [(x_of_t(t0), x_of_t(t1), i, turn) for t0, t1, i, turn in spans_t]
    x_end = max((o.x for o in level.objects), default=0.0)
    p.structure()
    p.supports()
    p.danger()
    p.horizon(x_end)
    p.motifs(spans_x, [x_of_t(float(b)) for b in tl.downbeats])
    first = p.colours(spans_t, x_of_t)
    p.pulses(spans_t, tl, x_of_t)

    # nothing after the last object of the bare level: the game ends a level at its last object, and decoration
    # must not make the level longer
    for role in p.out:
        p.out[role] = [o for o in p.out[role] if o.x <= x_end]

    # stay under the object limit: block seams go first, then background shapes
    limit = cfg["limits"]["max_objects"]
    total = sum(len(v) for v in p.out.values())
    for role in ("grid", "motif"):
        if total > limit:
            cut = min(len(p.out[role]), total - limit)
            p.rng.shuffle(p.out[role])
            del p.out[role][:cut]
            total -= cut

    added = [o for objs in p.out.values() for o in objs]
    allowed = {"deco", "trigger"}
    bad = sorted({o.id for o in added if taxonomy.category(o.id) not in allowed})
    if bad:
        raise ValueError(f"decoration tried to add objects that are not decoration: {bad}")
    fill = str(p.ch["fill"])
    objects = []
    for o in level.objects:
        if taxonomy.category(o.id) == "solid" and "21" not in o.extra_dict():
            o = replace(o, extra=o.extra + (("21", fill), ("24", str(p.z["under"]))))    # colour and layer only
        objects.append(o)
    objects = sorted(objects + added, key=lambda o: (o.x, o.y))
    out = LevelIR(settings=level.settings, objects=objects, header_extra=_header(level, first, p.kit))
    log = {"kit": design["kit"], "source": design["source"], "title": design["title"],
           "scenes": [{"from_s": round(t0, 2), "to_s": round(t1, 2), "energy": D.ENERGIES[i], "hue_turn": turn}
                      for t0, t1, i, turn in spans_t],
           "added": {k: len(v) for k, v in p.out.items()}, "added_total": len(added),
           "objects_total": len(objects), "shapes": len(p.rects)}
    return out, log


def same_play(level: LevelIR, decorated: LevelIR, inputs: list[bool]) -> dict:
    """Replay the validated presses on both levels. The decoration is accepted only when the run is the same:
    alive or dead alike, the same route through the modes, the same last position."""
    from gdmaker import sim
    a, b = sim.replay(level, inputs), sim.replay(decorated, inputs)
    same = (a.dead == b.dead and a.route() == b.route() and a.end is not None and b.end is not None
            and abs(a.end.x - b.end.x) < 1e-6 and abs(a.end.y - b.end.y) < 1e-6)
    return {"same": bool(same), "bare_dead": a.dead, "decorated_dead": b.dead,
            "decorated_death_x": None if not b.dead else b.death_x}
