"""Ceilings and hanging spikes over a composed cube stretch (phase A, D-024; docs/CREATIVE_PLAN.md).

Rated levels put a ceiling within 3 blocks above the top of a fifth of their easy-to-hard jumps, and a hazard hanging
within 3 blocks above about as many (step B1, CREATIVE_PLAN §8); slice 1b had none. This module adds them to a stretch
whose floors and presses are already fixed, without moving any press:

1. **Where the player goes.** The stretch is played three times from its start: every required press on its hit,
   every press ``spread_ms`` early, every press ``spread_ms`` late (kept inside its window by ``EDGE_INSET``). The
   on-hit run must live (else no ceilings for this stretch); an early or late run that dies is left out (with every
   press off by the same amount a chain can drift out of its windows; the validator judges the result anyway).
2. **Ceilings.** Each floor at least ``min_blocks`` wide gets a ceiling with probability ``share`` (seeded per
   floor): one row of plain blocks over the floor's grid columns, as low as the three runs allow with
   ``clearance_units`` between the player's top and the ceiling, but never lower than ``min_rows_above`` rows over the
   floor; columns that would need it higher than ``max_rows_above`` are left open (the longest run of the rest is
   kept). No ceiling block goes into a cell something else uses.
3. **Hanging spikes.** Under a ceiling, where the player runs on the floor in all three runs (no jump within
   ``HANG_REACH`` units either side), a spike turned upside down hangs from the ceiling, in groups of at most
   ``hang_max`` with probability ``hang_share`` per place. Never within 7 blocks after a pad (bar T7) and never with
   less than a block between the spike and the top of a standing player.
4. **Check.** The three runs are played again with the new objects; if one dies the hanging spikes go, then the
   ceilings. The stretch is validated as a whole afterwards (``generator.py``), as before.
"""
from __future__ import annotations

import math
import random

from gdmaker.generate.templates import GRID
from gdmaker.generate.trajectory.chain import ChainSim, MAX_TICKS
from gdmaker.generate.trajectory.terrain import Course
from gdmaker.ir import taxonomy

EDGE_INSET = 1.5          # units inside a window's edge, as the chain jitter check uses
HANG_REACH = 45.0         # no airborne point within this many units of a hanging spike's centre
PLAYER = 30.0             # the cube is one block


def runs(course: Course, presses: list[list[float]], x_start: float, x_end: float, speed: str) -> list | None:
    """Play the stretch once per press list; per run the (x, feet y, on ground) of every tick, or None if one dies."""
    objs = course.objects()
    out = []
    for xs in presses:
        cs = ChainSim(objs, x_start, 0, x_end, 0, speed)
        s, pend, pts = cs.eng.initial(), sorted(x + cs.shift for x in xs), []
        for _ in range(MAX_TICKS * 8):
            x, y, dead, mode, ground = cs._peek(s)
            if dead or mode != "cube":
                return None
            pts.append((x - cs.shift, y - GRID / 2, ground))
            if x - cs.shift >= x_end - GRID:
                break
            press = bool(pend) and x >= pend[0]
            if press:
                pend.pop(0)
            s = cs.eng.step(s, press)
        else:
            return None
        out.append(pts)
    return out


def press_sets(pieces, spread: float) -> list[list[float]]:
    """On the hit, ``spread`` units early, ``spread`` units late, each inside its window (pads need no press)."""
    ps = [q for q in pieces if q.how != "pad"]
    return [[q.hit_x for q in ps],
            [max(q.early_x + EDGE_INSET, q.hit_x - spread) for q in ps],
            [min(q.late_x - EDGE_INSET, q.hit_x + spread) for q in ps]]


def add_ceilings(course: Course, pieces, x_start: float, x_end: float, speed: str, cc: dict, salt: float) -> dict:
    """Add ceilings and hanging spikes to ``course`` in place; returns what was done (for the log)."""
    info = {"ceiling_blocks": 0, "hanging_spikes": 0, "note": ""}
    if not cc or not cc.get("share"):
        return info
    v_units = taxonomy.UNITS_PER_SECOND[speed]
    sets = press_sets(pieces, cc.get("spread_ms", 25.0) / 1000.0 * v_units)
    if runs(course, sets[:1], x_start, x_end, speed) is None:
        info["note"] = "the on-hit run died before ceilings"
        return info
    sets = [sets[0]] + [ps for ps in sets[1:] if runs(course, [ps], x_start, x_end, speed) is not None]
    info["runs"] = len(sets)
    traces = runs(course, sets, x_start, x_end, speed)
    pts = [p for tr in traces for p in tr]
    used = {(math.floor(o.x / GRID), math.floor(o.y / GRID)) for o in course.objects()}
    pad_x = [x for name, x, _ in course.extras if name.endswith("_pad")]
    ceilings: list[tuple[float, int]] = []
    hanging: list[tuple[float, int]] = []
    for f in sorted(course.floors, key=lambda f: f.x0):
        rng = random.Random(int(round(f.x0 * 10)) * 7_919 + int(salt * 1e9))
        if f.width < GRID * cc.get("min_blocks", 4) or rng.random() >= cc["share"]:
            continue
        c0, c1 = math.ceil(f.x0 / GRID - 1e-9), math.floor(f.x1 / GRID + 1e-9)
        need: dict[int, int] = {}
        for c in range(c0, c1):
            cx = c * GRID + GRID / 2
            near = [p for p in pts if abs(p[0] - cx) < (GRID + PLAYER) / 2]
            if not near:
                continue
            top = max(p[1] for p in near) + PLAYER + cc.get("clearance_units", 12.0)
            need[c] = max(math.ceil(top / GRID - 1e-9), f.row + cc.get("min_rows_above", 4))
        cols = [c for c in range(c0, c1) if c in need and need[c] <= f.row + cc.get("max_rows_above", 6)]
        best: list[int] = []
        cur: list[int] = []
        for c in cols:
            cur = cur + [c] if cur and c == cur[-1] + 1 else [c]
            if len(cur) > len(best):
                best = list(cur)
        if len(best) < cc.get("min_blocks", 4):
            continue
        row = max(need[c] for c in best)
        best = [c for c in best if (c, row) not in used]
        if len(best) < cc.get("min_blocks", 4):
            continue
        ceilings += [(c * GRID + GRID / 2, row) for c in best]
        # hanging spikes: where every run is on the floor around the column, and the spike is a block above the head
        if row - 1 < f.row + 2:
            continue
        ok = []
        for c in best:
            cx = c * GRID + GRID / 2
            near = [p for p in pts if abs(p[0] - cx) <= HANG_REACH]
            if (near and all(p[2] and abs(p[1] - GRID * f.row) < 1.0 for p in near)
                    and not any(px < cx <= px + GRID * 7 for px in pad_x) and (c, row - 1) not in used):
                ok.append(c)
        k = 0
        while k < len(ok):
            group = [ok[k]]
            while len(group) < cc.get("hang_max", 3) and k + len(group) < len(ok) and ok[k + len(group)] == group[-1] + 1:
                group.append(ok[k + len(group)])
            if rng.random() < cc.get("hang_share", 0.0):
                n = rng.randint(1, len(group))
                hanging += [(c * GRID + GRID / 2, row - 1) for c in group[:n]]
            k += len(group) + 1          # leave a free column between groups
    if not ceilings:
        return info
    for keep_hanging in (True, False):
        course.ceilings, course.hanging = ceilings, (hanging if keep_hanging else [])
        if runs(course, sets, x_start, x_end, speed) is not None:
            info.update(ceiling_blocks=len(ceilings), hanging_spikes=len(course.hanging),
                        note="" if keep_hanging or not hanging else "hanging spikes removed: a run died")
            return info
    course.ceilings, course.hanging = [], []
    info["note"] = "ceilings removed: a run died"
    return info
