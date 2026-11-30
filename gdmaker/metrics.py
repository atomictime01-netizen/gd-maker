"""Structural gameplay metrics of a level, computed from its objects (no simulation).

Used for two things:
1. measuring real levels to find what "easy" looks like (scripts/m2_playability_study.py);
2. checking generated levels against those measured boundaries (configs/playability_*.json).

Main idea: a **hazard run** is a row of hazards side by side on the same surface (floor or ceiling), with no
gap a cube could land in. Its width, converted to time at the speed in force there, is how long the player
must stay in the air to clear it. A run is *assisted* when an orb above it or a pad just before it gives the
extra height; otherwise a plain jump has to clear it.

Approximations (ASSUMPTION, refine at M2):
- the game mode and speed at each x come from the portals sorted by x, as if the player passes through every
  portal; decorative or skipped portals break this;
- "adjacent" means centres at most 31 units apart (one grid block plus rounding);
- a hazard counts as on a surface when it sits on the ground (y < 30) or directly on/under a solid block.
"""
from __future__ import annotations

from bisect import bisect_right
from dataclasses import asdict, dataclass

from gdmaker.ir import taxonomy
from gdmaker.ir.model import LevelIR

ADJACENT = 31.0
FLYING_MODES = ("ship", "ufo", "wave")
# Height of the invisible floor-to-ceiling corridor in bounded modes, and how its floor is placed: the portal's
# y minus half the height, rounded down to the grid, never below the ground. [VERIFIED gd-levelgen
# sim/physics.py CORRIDOR_HEIGHT, sim/collide.py _corridor; level y = world y - 90]
CORRIDOR_HEIGHT = {"ship": 300.0, "ufo": 300.0, "wave": 300.0, "swing": 300.0, "ball": 240.0, "spider": 270.0}
TAP_MODES = frozenset({"cube", "ball", "robot", "spider", "ufo"})  # modes where an input is a discrete tap


@dataclass(frozen=True)
class Segment:
    x0: float
    mode: str
    speed: str


@dataclass(frozen=True)
class HazardRun:
    x0: float                 # centre of the first hazard
    x1: float                 # centre of the last hazard
    y: float
    ceiling: bool             # hanging from a ceiling (rotation 180 / flip_y)
    count: int
    mode: str
    speed: str
    assist: str | None        # "orb", "pad" or None

    @property
    def width(self) -> float:
        return self.x1 - self.x0 + 30.0

    @property
    def ms(self) -> float:
        """Time to cross the run at the speed in force there."""
        return self.width / taxonomy.UNITS_PER_SECOND[self.speed] * 1000.0


def segments(level: LevelIR) -> list[Segment]:
    """Piecewise (mode, speed) along x, from the start settings and the portals in x order."""
    mode, speed = level.settings.start_mode, level.settings.start_speed
    segs = [Segment(float("-inf"), mode, speed)]
    for o in sorted(level.objects, key=lambda o: o.x):
        m, s = taxonomy.portal_mode(o.id), taxonomy.portal_speed(o.id)
        if m and m != mode:
            mode = m
            segs.append(Segment(o.x, mode, speed))
        elif s and s != speed:
            speed = s
            segs.append(Segment(o.x, mode, speed))
    return segs


def _at(segs: list[Segment], x: float) -> Segment:
    return segs[bisect_right([s.x0 for s in segs], x) - 1]


def hazard_runs(level: LevelIR) -> list[HazardRun]:
    segs = segments(level)
    solids = {(round(o.x), round(o.y)) for o in level.objects if taxonomy.category(o.id) == "solid"}
    orbs = [o for o in level.objects if taxonomy.category(o.id) == "orb"]
    pads = [o for o in level.objects if taxonomy.category(o.id) == "pad"]

    def supported(o, ceiling: bool) -> bool:
        cell_y = 30 * (o.y // 30) + 15          # centre of the hazard's grid cell
        if not ceiling and o.y < 30:
            return True                          # on the ground
        below = (round(o.x), round(cell_y + (30 if ceiling else -30)))
        return below in solids

    rows: dict[tuple[float, bool], list] = {}
    for o in level.objects:
        info = taxonomy.info(o.id)
        if not info or info.category != "hazard" or info.radius:      # saws are not runs
            continue
        if "121" in o.extra_dict():                                     # no-touch: decoration
            continue
        ceiling = (round(o.rotation) % 360 == 180) != o.flip_y
        if round(o.rotation) % 180 == 90:
            continue                                                    # wall spikes
        if not supported(o, ceiling):
            continue
        rows.setdefault((30 * (o.y // 30), ceiling), []).append(o)

    runs: list[HazardRun] = []
    for (row_y, ceiling), objs in rows.items():
        objs.sort(key=lambda o: o.x)
        group = [objs[0]]
        for o in objs[1:] + [None]:
            if o is not None and o.x - group[-1].x <= ADJACENT:
                if o.x != group[-1].x:
                    group.append(o)
                continue
            x0, x1 = group[0].x, group[-1].x
            seg = _at(segs, x0)
            assist = None
            if any(x0 - 60 <= b.x <= x1 + 30 and (b.y < row_y if ceiling else b.y > row_y + 15) for b in orbs):
                assist = "orb"
            elif any(x0 - 150 <= p.x < x0 and abs((30 * (p.y // 30)) - row_y) <= 30 for p in pads):
                assist = "pad"
            runs.append(HazardRun(x0, x1, row_y + 15, ceiling, len(group), seg.mode, seg.speed, assist))
            if o is not None:
                group = [o]
    return sorted(runs, key=lambda r: r.x0)


@dataclass(frozen=True)
class FlyingGap:
    mode: str
    x0: float               # section start (portal x)
    x1: float               # section end
    tightest: float         # narrowest largest-free-gap over the section, in units (30 per block)
    at_x: float             # where it is

    @property
    def blocks(self) -> float:
        return self.tightest / 30.0


def _hitbox(o) -> tuple[float, float, float, float] | None:
    info = taxonomy.info(o.id)
    if info is None or info.category not in ("solid", "hazard") or "121" in o.extra_dict():
        return None
    ex = o.extra_dict()
    try:                                       # scale keys, as the simulator applies them (sim/level.py:140-153)
        uni = float(ex.get("32", 1.0)) or 1.0
        sx, sy = abs(float(ex.get("128", uni)) or uni), abs(float(ex.get("129", uni)) or uni)
    except ValueError:
        sx = sy = 1.0
    if info.radius:
        r = info.radius * max(sx, sy)
        return o.x - r, o.x + r, o.y - r, o.y + r
    w, h = info.hitbox
    w, h = w * sx, h * sy
    if round(o.rotation) % 180 == 90:
        w, h = h, w
    return o.x - w / 2, o.x + w / 2, o.y - h / 2, o.y + h / 2


def flying_gaps(level: LevelIR, step: float = 15.0) -> list[FlyingGap]:
    """For each ship/UFO/wave section: the narrowest place, measured as the largest open vertical gap.

    At every column (every ``step`` units) the open space is the corridor minus the hitboxes of solids and
    hazards in that column; the column's gap is its largest open interval. The section's value is the smallest
    column gap: how tight the tightest squeeze is. It ignores how the gaps line up from column to column.
    """
    boxes = sorted(b for b in (_hitbox(o) for o in level.objects) if b)
    # Stretched blocks (copy mode) can be hundreds of units wide; the scan below only looks back 400 boxes, so
    # the wide ones are kept apart and always looked at.
    wide = [b for b in boxes if b[1] - b[0] > 300.0]
    boxes = [b for b in boxes if b[1] - b[0] <= 300.0]
    starts = [b[0] for b in boxes]
    portals = sorted((o for o in level.objects if taxonomy.portal_mode(o.id)), key=lambda o: o.x)
    out = []
    for i, portal in enumerate(portals):
        mode = taxonomy.portal_mode(portal.id)
        if mode not in FLYING_MODES:
            continue
        x0 = portal.x
        x1 = portals[i + 1].x if i + 1 < len(portals) else level.length_x
        h = CORRIDOR_HEIGHT[mode]
        bottom = max(0.0, (((portal.y + 90.0) - h / 2) // 30.0) * 30.0 - 90.0)
        top = bottom + h
        tight, at = h, x0
        x = x0 + step
        while x < x1 - step:
            hi = bisect_right(starts, x)
            near = boxes[max(0, hi - 400):hi] + [b for b in wide if b[0] <= x]
            spans = sorted((max(b[2], bottom), min(b[3], top)) for b in near
                           if b[1] >= x and b[3] > bottom and b[2] < top)
            best, cursor = 0.0, bottom
            for lo, up in spans:
                best = max(best, lo - cursor)
                cursor = max(cursor, up)
            best = max(best, top - cursor)
            if best < tight:
                tight, at = best, x
            x += step
        out.append(FlyingGap(mode, x0, x1, tight, at))
    return out


def empty_stretches(level: LevelIR, top: int = 3, trace=None) -> list[tuple[float, float]]:
    """Longest stretches of play time with nothing to react to: [(seconds, end time in s), ...], longest first.

    "Something to react to" = hazards, orbs, pads, mode portals, solid blocks below row 3 (steps, platforms), and
    any column holding two or more solid blocks (pillars from the floor or the ceiling, exit funnels). A single
    block high up is a ceiling line and doesn't count. Times go through the speed portals
    (gdmaker.data.extract.time_map), level time.
    Added after the developer found 20 s without obstacles in a generated level (backlog B-1, 2026-11-25).
    The stack rule was added on 2026-11-26: without it, ceiling pillars and the exit funnel of a ship section were
    invisible and the end of every ship section looked empty for 4.8 s.

    Meant for generated levels. Real levels with filled ground would count as "never empty".

    ``trace``: the simulated path (gdmaker.sim.Trace). With it, a stretched block (copy mode) counts where one of
    its ends stands in the player's way at that x (its height range overlaps the player's body or the block above
    it), wherever that is. Without it the old rule applies: only rectangles reaching below row 3. Copied pieces
    are often played some blocks up; measured the old way a 6.5 s piece with three presses and its own platforms,
    3 blocks above the ground, counted as 5 s of nothing (Werq c5).
    """
    from collections import Counter

    from gdmaker.data.extract import time_map
    f = time_map(level)
    def stretched(o) -> bool:
        ex = o.extra_dict()
        return "128" in ex or "129" in ex

    path_x = path_y = None
    if trace is not None and getattr(trace, "points", None):
        path_x, path_y = [p.x for p in trace.points], [p.y for p in trace.points]
    if path_x is not None:
        # Along the path: hazards, orbs, pads and mode portals as before; solids as the rectangles they form
        # together (copy mode lays a rectangle as a grid of blocks, or, before 2026-11-30, as one stretched
        # block). A rectangle counts at an end that stands in the player's way there: its height range overlaps
        # the player's body or the block above it.
        from gdmaker.data.sections import merge_rectangles
        xs = {round(o.x) for o in level.objects if taxonomy.category(o.id) in ("hazard", "orb", "pad", "portal_mode")}
        boxes = []
        for o in level.objects:
            if taxonomy.category(o.id) == "solid":
                b = _hitbox(o)
                if b:
                    boxes.append((round(b[0], 2), round(b[2], 2), round(b[1], 2), round(b[3], 2)))   # x0, y0, x1, y1
        for x0, y0, x1, y1 in merge_rectangles(boxes):
            for x in (x0, x1):
                k = min(max(bisect_right(path_x, x) - 1, 0), len(path_y) - 1)
                py = path_y[k]                            # the player's centre there (level y)
                if y1 > py - 14.0 and y0 < py + 45.0:
                    xs.add(round(x))
    else:
        stack = Counter(round(o.x) for o in level.objects if taxonomy.category(o.id) == "solid" and not stretched(o))
        xs = {round(o.x) for o in level.objects
              if taxonomy.category(o.id) in ("hazard", "orb", "pad", "portal_mode")
              or (taxonomy.category(o.id) == "solid" and not stretched(o) and (o.y < 85 or stack[round(o.x)] >= 2))}
        # Stretched blocks (scale keys 128/129) are whole rectangles: their two ends count when the rectangle
        # reaches below row 3 (its bottom, not its centre).
        for o in level.objects:
            if taxonomy.category(o.id) == "solid" and stretched(o):
                ex = o.extra_dict()
                try:
                    w, h = 30.0 * float(ex.get("128", 1.0)), 30.0 * float(ex.get("129", 1.0))
                except ValueError:
                    continue
                if o.y - h / 2 < 85:
                    xs.update((round(o.x - w / 2), round(o.x + w / 2)))
    xs = sorted(xs)
    ts = [0.0] + [f(x) for x in xs]
    gaps = sorted(((b - a, b) for a, b in zip(ts, ts[1:])), reverse=True)
    return [(round(g, 2), round(e, 2)) for g, e in gaps[:top]]


def summary(level: LevelIR) -> dict:
    """Per-level structural numbers used by the playability study and boundary checks."""
    segs = segments(level)
    end = level.length_x
    length_by_mode: dict[str, float] = {}
    for i, s in enumerate(segs):
        x0 = max(0.0, s.x0)
        x1 = segs[i + 1].x0 if i + 1 < len(segs) else end
        if x1 > x0:
            length_by_mode[s.mode] = length_by_mode.get(s.mode, 0.0) + (x1 - x0)
    runs = hazard_runs(level)
    tap = [r for r in runs if r.mode in TAP_MODES]
    gaps = flying_gaps(level)

    def max_ms(rs):
        return round(max((r.ms for r in rs), default=0.0), 1)

    cats: dict[str, int] = {}
    for o in level.objects:
        c = taxonomy.category(o.id)
        cats[c] = cats.get(c, 0) + 1
    # Estimated play time: each segment's length at its speed (ignores the extra distance of flying paths).
    duration = 0.0
    for i, s in enumerate(segs):
        x0 = max(0.0, s.x0)
        x1 = segs[i + 1].x0 if i + 1 < len(segs) else end
        if x1 > x0:
            duration += (x1 - x0) / taxonomy.UNITS_PER_SECOND[s.speed]
    per_s = (lambda n: round(n / duration, 3)) if duration > 0 else (lambda n: 0.0)
    return {
        "length_x": round(end, 1),
        "duration_s": round(duration, 1),
        "hazards_per_s": per_s(cats.get("hazard", 0)),
        "orbs_pads_per_s": per_s(cats.get("orb", 0) + cats.get("pad", 0)),
        "portals_per_s": per_s(cats.get("portal_mode", 0) + cats.get("portal_gravity", 0)
                               + cats.get("portal_size", 0) + cats.get("speed", 0)),
        "fast_speed_share": round(sum(
            (min(segs[i + 1].x0 if i + 1 < len(segs) else end, end) - max(0.0, s.x0))
            for i, s in enumerate(segs) if s.speed in ("3x", "4x")
            and (segs[i + 1].x0 if i + 1 < len(segs) else end) > max(0.0, s.x0)) / end, 3) if end else 0.0,
        "mode_share": {m: round(v / end, 3) for m, v in length_by_mode.items()} if end else {},
        "mode_changes": sum(1 for a, b in zip(segs, segs[1:]) if a.mode != b.mode),
        "speeds": sorted({s.speed for s in segs}),
        "hazard_runs": len(runs),
        "cube_max_run_unassisted_ms": max_ms([r for r in tap if r.mode == "cube" and r.assist is None]),
        "cube_max_run_unassisted_count": max((r.count for r in tap if r.mode == "cube" and r.assist is None), default=0),
        "cube_max_run_pad_ms": max_ms([r for r in tap if r.mode == "cube" and r.assist == "pad"]),
        "cube_max_run_orb_ms": max_ms([r for r in tap if r.mode == "cube" and r.assist == "orb"]),
        "flying_tightest_blocks": {m: round(min(g.blocks for g in gaps if g.mode == m), 2)
                                   for m in FLYING_MODES if any(g.mode == m for g in gaps)},
        "counts": {k: cats.get(k, 0) for k in ("solid", "hazard", "orb", "pad", "portal_mode", "portal_gravity",
                                                "portal_size", "speed", "trigger")},
    }


def runs_as_dicts(level: LevelIR) -> list[dict]:
    return [{**asdict(r), "width": r.width, "ms": round(r.ms, 1)} for r in hazard_runs(level)]
