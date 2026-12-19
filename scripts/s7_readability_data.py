"""Pairs "clear against unclear" for the readability ranker, from geometry drawn here (TASK-012, part B;
docs/LEARNED_DESIGN_PLAN.md §18).

    .venv\\Scripts\\python.exe -I scripts\\s7_readability_data.py --out <folder> [--per-family 60] [--seed 20261219]

Writes ``pairs.json.gz`` (every case, its numbers, every pair) and ``dataset_manifest.json``. One thread.

**Where the geometry comes from.** Only from the small grammars below and a seeded random generator. No level, dataset,
generator run or game file is read. A source is ``"<family>:<seed>"``.

**The labels are synthetic proxies** (``label_kind: "synthetic_proxy"``): this script decides that a clean layout is
clearer than a copy it damaged. No player has judged these pairs.

**Physics.** Cube: a clean layout is kept when the simulator finds a route, and a damaged copy only when THE SAME PRESSES
still reach the end at nearly the same heights, so both sides share presses and timing and differ in shape. Empty and
flattened copies have a route of their own. Ship: the flight line is drawn, not flown; damage is kept away from the
ship on that line. Nothing is claimed about how hard these corridors are.

**Splits** are decided from the source's number, before any copy is made: 70% train, 15% val, 15% internal_test. Two
whole families (``halfstep``, ``ship_islands``) are in none of them: ``held_out_family``, reported on its own.
"""
from __future__ import annotations

import os
for _v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(_v, "1")

import argparse  # noqa: E402
import gzip  # noqa: E402
import hashlib  # noqa: E402
import json  # noqa: E402
import sys  # noqa: E402
import time  # noqa: E402
from collections import Counter  # noqa: E402
from pathlib import Path  # noqa: E402

import numpy as np  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from gdmaker.learned import readability as R  # noqa: E402

SEED = 20261219
LABEL = "synthetic_proxy"
DATA_SCHEMA = "gdmaker.readability_pairs/2"
B = R.BLOCK
LEAD, BODY, TAIL = 8, 32, 8                    # blocks: run-up, the judged stretch, run-out
X0, X1, GOAL = LEAD * B, (LEAD + BODY) * B, (LEAD + BODY + TAIL - 2) * B
CUBE = ("ground", "stairs", "pillars", "floating", "corridor", "halfstep")
SHIP = ("ship_steps", "ship_pillars", "ship_islands")
HELD_OUT = ("halfstep", "ship_islands")
SPLITS = ("train", "val", "internal_test", "held_out_family")
CATEGORIES = ("fragmentation", "slivers", "hazard_separation", "landing_space", "deliberate_variation",
              "anti_empty_flat", "hard_negative_density")
SPIKE, SMALL_SPIKE, ORB = 8, 39, 36
EMPTY = {"solids": [], "spikes": [], "pins": []}


def split_of(family: str, i: int) -> str:
    if family in HELD_OUT:
        return "held_out_family"
    k = i % 20
    return "train" if k < 14 else "val" if k < 17 else "internal_test"


# ---------------------------------------------------------------- clean layouts
# {"solids": [[x0, y0, x1, y1]], "spikes": [(id, centre x, base y, hangs)], "pins": [(id, x, y)]}

def _b(c0, r0, c1, r1):
    return [c0 * B, r0 * B, c1 * B, r1 * B]


def _spikes(col, n, row=0.0, kind=SPIKE, hangs=False):
    return [(kind, (col + k + 0.5) * B, row * B, hangs) for k in range(n)]


def cube_source(rng, family: str) -> dict:
    S, H = [], []
    c, end = float(LEAD + rng.integers(1, 4)), LEAD + BODY - 1

    def I(a, b):
        return int(rng.integers(a, b + 1))

    if family == "ground":                     # spikes on the floor between low platforms
        while c < end - 4:
            if rng.random() < .5:
                n = int(rng.choice([1, 2, 3], p=[.45, .4, .15]))
                H += _spikes(c, n, kind=SMALL_SPIKE if n == 3 else SPIKE)
                c += n + I(5, 8)
            else:
                w = I(4, 8)
                S.append(_b(c, 0, c + w, 1))
                if w >= 7 and rng.random() < .6:
                    H += _spikes(c + w // 2, 1, 1)
                c += w + I(4, 6)
    elif family == "stairs":                   # terraces up and down
        h, up = 0, True
        while c < end - 4:
            h = h + 1 if up else h - 1
            w = I(3, 6)
            if h > 0:
                S.append(_b(c, 0, c + w, h))
                if w >= 6 and rng.random() < .5:
                    H += _spikes(c + 3, 1, h)
            c += w
            if h >= I(2, 4):
                up = False
            if h <= 0:
                up = True
                H += _spikes(c, I(1, 2)) if rng.random() < .6 else []
                c += I(4, 6)
    elif family == "pillars":                  # a regular row of pillars over small spikes
        w, gap = I(1, 2), I(2, 3)
        while c < end - 4:
            h, start, mine = 1, c, []
            for _ in range(I(3, 5)):
                mine.append(_b(c, 0, c + w, h))
                c += w + gap
                h = int(np.clip(h + I(-1, 1), 1, 3))
            for k in range(int(start) + w, int(c) - gap):
                if not any(s[0] < (k + 1) * B and s[2] > k * B for s in mine):
                    H += _spikes(k, 1, kind=SMALL_SPIKE)
            S += mine
            c += I(3, 6)
    elif family == "floating":                 # slabs in the air
        h, thick = 1, float(rng.choice([0.5, 1.0]))
        while c < end - 5:
            w = I(4, 8)
            S.append(_b(c, h - thick, c + w, h))
            if w >= 7 and rng.random() < .6:
                H += _spikes(c + w - 3, 1, h)
            if h >= 2 and rng.random() < .6:
                H += _spikes(c + 1, I(1, min(4, w - 2)))
            c += w + I(1, 3)
            h = int(np.clip(h + I(-1, 1), 1, 4))
    elif family == "corridor":                 # floor and roof with steps
        base, roof = I(0, 1), I(4, 6)
        while c < end - 6:
            w = int(min(I(8, 14), end - c))
            if base:
                S.append(_b(c, 0, c + w, base))
            S.append(_b(c + 1, base + roof, c + w, base + roof + I(1, 3)))
            k = c + I(4, 5)
            while k < c + w - 3:
                if rng.random() < .5:
                    H += _spikes(k, I(1, 2), base)
                else:
                    S.append(_b(k, base, k + 2, base + 1))
                k += I(6, 8)
            c += w + I(3, 5)
    elif family == "halfstep":                 # deliberate half-block rhythm, mixed widths; held out
        h, widths, i = .5, [I(2, 6) for _ in range(3)], 0
        while c < end - 4:
            w = widths[i % 3]
            S.append(_b(c, 0, c + w, h))
            if i % 3 == 2:
                S.append(_b(c, h + 4, c + w, h + 4.5))
                H += _spikes(c + w + 1, 1)
                c += 3
            c += w + (i % 2)
            h = float(np.clip(h + rng.choice([-.5, .5, 1.0]), .5, 3))
            i += 1
    else:
        raise ValueError(family)
    return {"solids": S, "spikes": [s for s in H if s[1] < X1 - 15], "pins": []}


def ship_source(rng, family: str) -> tuple[dict, list]:
    """(layout, flight line): a floor and a roof in whole blocks around a line that rises and falls."""
    def I(a, b):
        return int(rng.integers(a, b + 1))

    S, H, way = [], [], [(0.0, 5.0 * B)]
    c, mid, half = LEAD, 5.0, I(2, 3)
    while c < LEAD + BODY:
        w = min(I(3, 8), LEAD + BODY - c)
        lo, hi = int(max(1, round(mid - half))), int(min(9, round(mid + half)))
        if family == "ship_steps":             # a stepped tunnel
            S += [_b(c, 0, c + w, lo), _b(c, hi, c + w, 10)]
        elif family == "ship_pillars":         # gates: pillars from floor and roof
            S += [_b(c, 0, c + w, 1), _b(c, 9, c + w, 10)]
            p = I(1, 2)
            S += [_b(c, 1, c + p, lo)] * (lo > 1) + [_b(c, hi, c + p, 9)] * (hi < 9)
        else:                                  # big floating slabs above and below; held out
            S += [_b(c, max(0, lo - 2), c + w, lo), _b(c, hi, c + w, min(10, hi + 2))]
        if w >= 5 and family != "ship_pillars" and rng.random() < .5:
            H += _spikes(c + w // 2, I(1, 2), lo) if rng.random() < .5 else _spikes(c + w // 2, 1, hi, hangs=True)
        way.append(((c + w / 2) * B, (lo + hi) / 2 * B))
        c += w
        mid = float(np.clip(mid + I(-1, 1), 3.5, 6.5))
    way.append((GOAL, way[-1][1]))
    xs = np.arange(0, GOAL, 311.58 / 60)
    ys = np.interp(xs, *np.array(way).T)
    ys = np.convolve(np.pad(ys, 12, mode="edge"), np.ones(25) / 25, "valid")
    return {"solids": S, "spikes": H, "pins": []}, [(float(x), float(y), 0.0) for x, y in zip(xs, ys)]


# ---------------------------------------------------------------- simulator (cube)
def level_of(lay: dict, speed: str):
    from gdmaker.generate.copy import rect_objects
    from gdmaker.ir import taxonomy
    from gdmaker.ir.model import LevelIR, LevelObject, default_header_extra, new_level_settings
    out = [o for s in lay["solids"] for o in rect_objects(*s)]
    for kind, x, base, hangs in lay["spikes"]:
        snap = taxonomy.allowlist()[kind].snap_y
        out.append(LevelObject(kind, x, base - snap if hangs else base + snap, 180.0 if hangs else 0.0))
    out += [LevelObject(k, x, y) for k, x, y in lay["pins"]]
    return LevelIR(new_level_settings(start_speed=speed), out, default_header_extra())


def _run(eng, inputs):
    """The presses played once: (x, y, standing) per tick up to the goal, or None when the player dies."""
    st, out = eng.initial(), []
    for h in inputs:
        v = eng.view(st)
        if v["dead"]:
            return None
        out.append((float(v["x"]), float(v["y"]) - 90.0, float(bool(v["on_ground"]))))
        if v["x"] >= GOAL:
            return out
        st = eng.step(st, h)
    return None


def solve(lay: dict, speed: str):
    """(inputs, route) with every press that is not needed taken out, or None."""
    from gdmaker import sim
    from gdmaker.playability import _Engine, press_intervals
    lev = level_of(lay, speed)
    res = sim.search(lev, goal_x=GOAL, max_frontier=2000, time_limit=30.0)
    if not res.passed:
        return None
    eng = _Engine(lev, "auto")
    inputs = list(res.inputs) + [False] * 240
    route = _run(eng, inputs)
    if route is None:
        return None
    for a, b in press_intervals(inputs):
        trial = list(inputs)
        trial[a:b] = [False] * (b - a)
        got = _run(eng, trial)
        if got is not None:
            inputs, route = trial, got
    return inputs, route


def same_play(lay: dict, speed: str, inputs, route, tol: float = 12.0):
    """The route of the same presses on another layout; None if it dies or leaves the first route by more than tol."""
    from gdmaker.playability import _Engine
    r = _run(_Engine(level_of(lay, speed), "auto"), inputs)
    if r is None or len(r) != len(route) or max(abs(p[1] - q[1]) for p, q in zip(r, route)) > tol:
        return None
    return r


def case_of(lay: dict, route, mode: str, speed: str, cid: str) -> dict:
    hazards = []
    for kind, x, base, hangs in lay["spikes"]:
        _x, _y, w, half = R.object_box(kind, 0, 0)
        tall = 2 * half
        hazards.append([x - w, base - tall if hangs else base, x + w, base if hangs else base + tall])

    def near(rows):
        return [[round(float(v), 2) for v in q] for q in rows]

    return {"id": cid, "mode": mode, "speed": speed, "x0": X0, "x1": X1, "solids": near(lay["solids"]),
            "hazards": near(hazards), "pins": near([p[1:] for p in lay["pins"]]),
            "route": near(route[::4] if mode == "cube" else route)}


# ---------------------------------------------------------------- damage
def cut(solids, hole):
    """The rectangles with one rectangular hole taken out."""
    a, b, c, d = hole
    out = []
    for x0, y0, x1, y1 in solids:
        if x1 <= a or x0 >= c or y1 <= b or y0 >= d:
            out.append([x0, y0, x1, y1])
            continue
        if x0 < a:
            out.append([x0, y0, a, y1])
        if x1 > c:
            out.append([c, y0, x1, y1])
        m0, m1 = max(x0, a), min(x1, c)
        if y0 < b:
            out.append([m0, y0, m1, b])
        if y1 > d:
            out.append([m0, d, m1, y1])
    return out


def touches(box, route, margin: float) -> bool:
    """Does the player's 30-unit box, grown by a margin, meet this box anywhere on the route?"""
    r, m = np.asarray(route)[:, :2], 15.0 + margin
    return bool(((r[:, 0] + m > box[0]) & (r[:, 0] - m < box[2]) & (r[:, 1] + m > box[1]) & (r[:, 1] - m < box[3])).any())


def _area(rows) -> float:
    return sum((c - a) * (d - b) for a, b, c, d in rows)


def damage(rng, lay: dict, route, kind: str, sev: float, ship: bool) -> dict:
    """One damaged copy; ``sev`` 0 to 1 says how much of the stretch is touched."""
    S, H = [list(s) for s in lay["solids"]], list(lay["spikes"])
    U = rng.uniform
    pts = [p for p in route if X0 < p[0] < X1]
    px, py = [p[0] for p in pts], [p[1] for p in pts]

    def at():
        return pts[int(rng.integers(len(pts)))]

    if kind == "notches":                                        # slits in the faces the player sees
        for x0, y0, x1, y1 in lay["solids"]:
            mid = np.interp((x0 + x1) / 2, px, py)
            x = x0 + U(8, 30)
            while x < x1 - 12:
                if rng.random() < .25 + .65 * sev:
                    deep, w = U(6, 30), U(7.5, 17)
                    S = cut(S, [x, y0 - .1, x + w, y0 + deep] if y0 > mid else [x, y1 - deep, x + w, y1 + .1])
                x += U(22, 60) - 14 * sev
    elif kind == "eaten_body":                                   # holes inside that leave shreds
        for x0, y0, x1, y1 in lay["solids"]:
            for _ in range(int(round((x1 - x0) / 30 * (y1 - y0) / 30 * (.6 + 1.8 * sev)))):
                x, y = U(x0 - 5, x1 - 5), U(y0 - 5, max(y0, y1 - 14))
                S = cut(S, [x, y, x + U(8, 34), min(y1 - 7.5, y + U(7, 26))])
    elif kind == "bits":                                         # loose slivers and specks around the route
        for _ in range(int(round(3 + 15 * sev))):
            p = at()
            w, h = (U(8, 28), U(7.5, 14)) if rng.random() < .6 else (U(7.5, 12), U(10, 34))
            x, y = p[0] + U(-40, 40), p[1] + rng.choice([-1, 1]) * U(24, 70)
            if y > 1 and not touches([x, y, x + w, y + h], route, 5.0):
                S.append([x, y, x + w, y + h])
    elif kind == "layers":                                       # bodies drawn as shifted thin layers
        for s in lay["solids"]:
            if rng.random() > .35 + .65 * sev:
                continue
            S.remove(list(s))
            x0, y0, x1, y1 = s
            x = x0
            while x < x1 - 4:
                w = min(x1 - x, U(18, 70))
                y = y1
                while y > y0 + 4:
                    h = min(y - y0, U(7.5, 12))
                    a, b = (0, 0) if y == y1 else (U(0, w * .5 * sev + 2), U(0, w * .5 * sev + 2))
                    if w - a - b > 6:
                        S.append([x + a, y - h, x + w - b, y])
                    y -= h + (U(3, 9) if rng.random() < .5 else 0)
                x += w + (U(4, 12) if rng.random() < .5 else 0)
    elif kind == "crowded":                                      # more spikes, at unclear distances
        for _ in range(int(round(2 + 8 * sev))):
            if H and rng.random() < .5:
                k, x, base, hangs = H[int(rng.integers(len(H)))]
                x += rng.choice([-1, 1]) * U(14, 75)
            else:
                p = at()
                tops = [s[3] for s in S if s[0] < p[0] - 12 and s[2] > p[0] + 12 and s[3] <= p[1] + 60] + [0.0]
                k, x, base, hangs = int(rng.choice([SPIKE, SMALL_SPIKE])), p[0], float(rng.choice(tops)), False
            tall = 30.0 if k == SPIKE else 14.0
            low = base - tall if hangs else base
            if not touches([x - 4, low + .2 * tall, x + 4, low + .8 * tall], route, 3.0):
                H.append((k, x, base, hangs))
    elif kind == "bits_at_hazards":                              # slivers right beside the spikes
        for _k, x, base, hangs in lay["spikes"]:
            for _ in range(int(rng.integers(1, 3 + int(3 * sev)))):
                w, h = U(7.5, 22), U(7.5, 16)
                bx, by = x + U(-48, 34), base + (-1 if hangs else 1) * U(2, 48)
                if by > 1 and not touches([bx, by, bx + w, by + h], route, 4.0):
                    S.append([bx, by, bx + w, by + h])
    elif kind == "bumpy_landings":                               # the surfaces that are landed on, torn and trimmed
        st = np.array([p[2] for p in route]) > .5
        spots = [route[i] for i in np.flatnonzero(st[1:] & ~st[:-1]) + 1]
        for s in lay["solids"]:
            x0, y0, x1, y1 = s
            here = [p for p in spots if x0 - 15 < p[0] < x1 + 15 and abs(p[1] - 15 - y1) < 1]
            if not here and not ship:
                continue
            x, mid = x0 + U(0, 10), np.interp((x0 + x1) / 2, px, py)
            while x < x1 - 6:
                if rng.random() < .35 + .6 * sev:
                    w, deep = U(9, 22), U(8, 40)
                    S = cut(S, [x, y0 - .1, x + w, y0 + deep] if y0 > mid else [x, y1 - deep, x + w, y1 + .1])
                x += U(20, 42)
    elif kind == "lumps":                                        # ship: most of the frame gone, lumps left
        S = []
        for x0, y0, x1, y1 in lay["solids"]:
            x = x0
            while x < x1 - 10:
                w = min(x1 - x, U(20, 75))
                if rng.random() > .3 + .5 * sev:
                    t = y0 + U(0, max(1.0, (y1 - y0) * .5))
                    S.append([x, t, x + w * U(.5, 1), min(y1, t + U(12, 60))])
                x += w
    elif kind == "noise_mass":                                   # ragged extra mass: more solid than the clean one
        S = damage(rng, lay, route, "notches", sev, ship)["solids"]
        want = _area(lay["solids"]) * U(1.02, 1.3) + 1800
        for _ in range(400):
            if _area(S) >= want:
                break
            p = at()
            x, y = p[0] + U(-60, 60), max(0.0, p[1] + rng.choice([-1, 1]) * U(30, 150))
            w, h = U(10, 70), U(8, 34)
            if not touches([x, y, x + w, y + h], route, 5.0) and not any(
                    x < s[2] and x + w > s[0] and y < s[3] and y + h > s[1] for s in S):
                S.append([x, y, x + w, y + h])
    else:
        raise ValueError(kind)
    return {"solids": [s for s in S if s[2] - s[0] > .5 and s[3] - s[1] > .5], "spikes": H, "pins": list(lay["pins"])}


def variation(rng, lay: dict, route, ship: bool) -> dict:
    """A tidy change on purpose: whole supports under floating slabs, whole roof blocks, an orb as an accent."""
    S, pins = [list(s) for s in lay["solids"]], list(lay["pins"])
    for s in lay["solids"]:
        k = rng.random()
        if ship:
            if k < .4 and s[2] - s[0] >= 4 * B:                  # a whole-block step into the wall, away from the ship
                if not any(s[0] + B - 15 < h[1] < s[0] + 3 * B + 15 for h in lay["spikes"]):      # no spike loses its wall
                    S = cut(S, [s[0] + B, s[3] - B, s[0] + 3 * B, s[3] + .1] if s[1] < 1 else
                            [s[0] + B, s[1] - .1, s[0] + 3 * B, s[1] + B])
        elif k < .4 and s[1] > 0:
            S.append([s[0] + B, 0, min(s[2], s[0] + 2 * B), s[1]])
        elif k < .8:
            top = s[3] + B * int(rng.integers(5, 7))
            S.append([s[0], top, s[2], top + B * int(rng.integers(1, 3))])
    air = [p for p in route if X0 + 60 < p[0] < X1 - 60 and not p[2]]
    if air and not ship:
        p = air[int(rng.integers(len(air)))]
        pins.append((ORB, p[0], p[1]))
    return {"solids": S, "spikes": list(lay["spikes"]), "pins": pins}


def flattened(lay: dict) -> dict:
    """Every platform gone, lone spikes on the floor at least 8 blocks apart."""
    out, last = [], -1e9
    for _k, x, _base, hangs in sorted(lay["spikes"], key=lambda s: s[1]):
        if not hangs and x - last >= 8 * B:
            out.append((SPIKE, x, 0.0, False))
            last = x
    return {"solids": [], "spikes": out, "pins": []}


def slab(ship: bool) -> dict:
    """One even slab over the whole stretch and nothing else (ship: an even, empty corridor)."""
    S = [_b(LEAD, 0, LEAD + BODY, 1)] + ([_b(LEAD, 9, LEAD + BODY, 10)] if ship else [])
    return {"solids": S, "spikes": [], "pins": []}


# ---------------------------------------------------------------- the data
PLAN = {"fragmentation": ("notches", "eaten_body"), "slivers": ("bits", "layers"),
        "hazard_separation": ("crowded", "bits_at_hazards"), "landing_space": ("bumpy_landings",),
        "hard_negative_density": ("noise_mass",)}


def source_rows(family: str, i: int, seed: int, log: Counter) -> tuple[list, list]:
    """(cases, pairs) of one source: pairs are (better case index, worse case index, category, what was done)."""
    ship = family in SHIP
    mode = "ship" if ship else "cube"
    rng = np.random.default_rng([seed, (CUBE + SHIP).index(family), i])
    speed = "2x" if rng.random() < .35 else "1x"
    if ship:
        lay, route = ship_source(rng, family)
        sol = None
    else:
        lay = cube_source(rng, family)
        sol = solve(lay, speed)
        if sol is None:
            log["sources_without_a_route"] += 1
            return [], []
        route = sol[1]
    sid = f"{family}:{i}"
    cases, pairs, made = [], [], {}

    def put(name, layout, r) -> None:
        made[name] = len(cases)
        cases.append(case_of(layout, r, mode, speed, f"{sid}/{name}"))

    def hurt(name, kind, sev, base=lay) -> bool:
        for _ in range(6):
            log["copies_tried"] += 1
            bad = damage(rng, base, route, kind, sev, ship)
            if (bad["solids"], bad["spikes"]) == (base["solids"], base["spikes"]):
                continue
            r = route if ship else same_play(bad, speed, *sol)
            if r is not None:
                put(name, bad, r)
                return True
        log["copies_dropped"] += 1
        return False

    def pair(better, worse, category, what) -> None:
        if better in made and worse in made:
            pairs.append((made[better], made[worse], category, what))

    put("clean", lay, route)
    for category, kinds in PLAN.items():
        for kind in kinds + (("lumps",) if ship and category == "landing_space" else ()):
            for level, sev in (("mild", .3), ("strong", .9)):
                if hurt(f"{kind}-{level}", kind, sev):
                    pair("clean", f"{kind}-{level}", category, f"{kind}, {level}")
            pair(f"{kind}-mild", f"{kind}-strong", category, f"{kind}, mild over strong")
    for name, layout in (("empty", EMPTY), ("flat", flattened(lay)), ("slab", slab(ship))):
        if name == "flat" and (ship or not lay["solids"] or not layout["spikes"]):
            continue
        if ship:
            put(name, layout, route)
        else:
            s2 = solve(layout, speed)
            if s2 is None:
                continue
            put(name, layout, s2[1])
        if lay["solids"] or name == "empty":                     # spikes on bare floor are not richer than a slab
            pair("clean", name, "anti_empty_flat", f"clean over {name}")
            pair("notches-mild", name, "anti_empty_flat", f"mildly damaged over {name}")
    if lay["solids"]:
        var = variation(rng, lay, route, ship)
        r = route if ship else same_play(var, speed, *sol)
        if r is not None and var["solids"] != lay["solids"]:
            put("variation", var, r)
            for kind in ("notches", "layers"):
                if hurt(f"variation-{kind}", kind, .6, var):
                    pair("variation", f"variation-{kind}", "deliberate_variation", f"variation over its own {kind}")
            for name in ("flat", "slab"):
                pair("variation", name, "deliberate_variation", f"variation over {name}")
    return cases, pairs


def family_part(family: str, per_family: int, seed: int) -> dict:
    """The cases and pairs of one family; pairs point at cases by their number inside the family."""
    log, rows, pairs = Counter(), [], []
    for i in range(per_family):
        split = split_of(family, i)                              # before anything is drawn
        cases, got = source_rows(family, i, seed, log)
        first = len(rows)
        for c in cases:
            rows.append({"case": c, "source_id": f"{family}:{i}", "family": family, "mode": c["mode"],
                         "split": split, "x": R.vector(c).round(8).tolist(),
                         "x_no_route": R.vector({**c, "route": None}).round(8).tolist()})
        for a, b, category, what in got:
            if rows[first + a]["x"] == rows[first + b]["x"]:
                log["pairs_with_equal_numbers_dropped"] += 1
                continue
            pairs.append({"better": first + a, "worse": first + b, "category": category, "what": what,
                          "mode": rows[first]["mode"], "split": split, "source_id": f"{family}:{i}",
                          "label_kind": LABEL})
    return {"rows": rows, "pairs": pairs, "log": dict(log)}


def saved_part(parts: Path | None, family: str, per_family: int, seed: int) -> dict:
    """``family_part``, kept in ``parts`` so that a stopped build carries on. The file name holds a hash of the code
    and the settings: a part made by other code is never used. Every source has its own seed, so a build in pieces
    gives the same bytes as a build in one go."""
    if parts is None:
        return family_part(family, per_family, seed)
    code = b"".join(Path(f).read_bytes().replace(b"\r\n", b"\n") for f in (__file__, R.__file__))
    key = hashlib.sha256(code + f"{family}/{per_family}/{seed}".encode()).hexdigest()[:16]
    f = parts / f"{family}_{key}.json.gz"
    if not f.exists():
        parts.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(".tmp")
        tmp.write_bytes(gzip.compress(json.dumps(family_part(family, per_family, seed)).encode(), mtime=0))
        tmp.replace(f)
    return json.loads(gzip.decompress(f.read_bytes()))


def build(per_family: int, seed: int, families=CUBE + SHIP, parts: Path | None = None, pack: bool = False) -> dict:
    """Every case with its numbers (with and without its route) and every pair, in random a/b order. ``pack`` keeps
    each drawn case as its JSON text (about a tenth of the memory); ``write_data`` writes both forms alike."""
    log, rows, pairs, t0 = Counter(), [], [], time.time()
    for family in families:
        part, first = saved_part(parts, family, per_family, seed), len(rows)
        log.update(part["log"])
        rows += [{**r, "case": json.dumps(r["case"])} for r in part["rows"]] if pack else part["rows"]
        pairs += [{**p, "better": p["better"] + first, "worse": p["worse"] + first} for p in part["pairs"]]
        print(f"{family}: {len(rows)} cases, {len(pairs)} pairs, {time.time() - t0:.0f} s", flush=True)
    # balanced slots: half of the pairs, drawn at random, have the better side in "a"
    flip = np.random.default_rng([seed, 99]).permutation(len(pairs)) % 2
    for k, (p, swap) in enumerate(zip(pairs, flip)):
        p["pair_id"] = f"syn-{k:05d}"
        p["a"], p["b"] = (p["worse"], p["better"]) if swap else (p["better"], p["worse"])
        p["preferred"] = "b" if swap else "a"
        del p["better"], p["worse"]
    seconds = round(time.time() - t0)
    return {"schema": DATA_SCHEMA, "feature_schema_version": R.FEATURE_SCHEMA_VERSION,
            "feature_names": list(R.FEATURE_NAMES), "seed": seed, "per_family": per_family, "label_kind": LABEL,
            "log": dict(log), "rows": rows, "pairs": pairs}, seconds


def write_data(target: Path, d: dict) -> None:
    """``json.dumps(d)``, gzipped, row by row: the whole text is never in memory."""
    def row(r):
        case = r["case"] if isinstance(r["case"], str) else json.dumps(r["case"])
        return '{"case": ' + case + ", " + json.dumps({k: v for k, v in r.items() if k != "case"})[1:]

    tmp = target.with_suffix(".tmp")
    with open(tmp, "wb") as f, gzip.GzipFile(filename="", mode="wb", fileobj=f, mtime=0) as z:
        for n, (k, v) in enumerate(d.items()):
            z.write((("{" if n == 0 else ", ") + json.dumps(k) + ": ").encode())
            if k in ("rows", "pairs"):
                for i, one in enumerate(v):
                    z.write((("[" if i == 0 else ", ") + (row(one) if k == "rows" else json.dumps(one))).encode())
                z.write(b"]" if v else b"[]")
            else:
                z.write(json.dumps(v).encode())
        z.write(b"}")
    tmp.replace(target)


def manifest(d: dict, digest: str | None = None) -> dict:
    groups = {s: {r["source_id"] for r in d["rows"] if r["split"] == s} for s in SPLITS}
    overlap = {f"{a} & {b}": len(groups[a] & groups[b]) for k, a in enumerate(SPLITS) for b in SPLITS[k + 1:]}
    if any(overlap.values()):
        raise AssertionError(f"a source is in two splits: {overlap}")
    if any(p["label_kind"] != LABEL for p in d["pairs"]):
        raise AssertionError("a pair without the proxy label")
    by = {s: dict(sorted(Counter(f'{p["category"]}/{p["mode"]}' for p in d["pairs"] if p["split"] == s).items()))
          for s in SPLITS}
    return {"schema": "gdmaker.readability_dataset_manifest/1", "data_sha256": digest, "seed": d["seed"],
            "per_family": d["per_family"], "label_kind": LABEL,
            "label_meaning": "the script that damaged a layout says the undamaged one is clearer; no player judged a pair",
            "geometry": "drawn by scripts/s7_readability_data.py; no level, dataset, generator run or game file was read",
            "optional_s7_v2_corpus": "not used", "feature_schema_version": d["feature_schema_version"],
            "physics": {"cube": "same presses replayed in the simulator on both sides of every damage pair",
                        "ship": "drawn flight line, not flown"},
            "split_rule": "from the source number, before any copy: 14 of 20 train, 3 val, 3 internal_test; held-out families apart",
            "held_out_families": list(HELD_OUT), "sources": {s: len(g) for s, g in groups.items()},
            "source_ids": {s: sorted(g) for s, g in groups.items()}, "source_overlap": overlap,
            "cases": dict(Counter(r["split"] for r in d["rows"])), "pairs": dict(Counter(p["split"] for p in d["pairs"])),
            "pairs_by_category_and_mode": by, "preferred": dict(Counter(p["preferred"] for p in d["pairs"])),
            "log": d["log"]}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--per-family", type=int, default=60)
    ap.add_argument("--seed", type=int, default=SEED)
    a = ap.parse_args(argv)
    target = a.out / "pairs.json.gz"
    if target.exists():
        raise SystemExit(f"{target} exists; nothing is overwritten")
    a.out.mkdir(parents=True, exist_ok=True)
    d, seconds = build(a.per_family, a.seed, parts=a.out / "parts", pack=True)
    write_data(target, d)
    m = {**manifest(d, hashlib.sha256(target.read_bytes()).hexdigest()), "seconds": seconds}
    (a.out / "dataset_manifest.json").write_text(json.dumps(m, indent=1), encoding="utf-8")
    print(json.dumps({k: m[k] for k in ("sources", "pairs", "preferred", "source_overlap", "log", "seconds")}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
