"""Turn a decoded level into a compact gameplay record for training (M4).

What is kept: only gameplay objects (solids, slopes, hazards, orbs, pads, portals, speed portals), without
decoration, triggers or no-touch objects. For each one:

    t      song time in seconds when the player reaches its x (see "Time" below)
    x, y   level units (30 per block)
    cid    canonical object ID (see "Canonical objects")
    oid    original object ID
    rot    rotation in degrees;  flip: 1 = flip x, 2 = flip y, 3 = both;  scale (1 unless key 32 is set)
    moved  1 when the object is in a group that a mover trigger targets (move, toggle, rotate, follow, scale ...):
           its stored position is then not where the player meets it. Added 2026-11-26 so that rated levels,
           nearly all of which move *some* objects, can still be used piece by piece: a piece is fine when none
           of its own objects is moved. Records built before that date have 8 columns and no such flag.

**Canonical objects.** Real levels use hundreds of block and spike IDs that play the same (same category, same
hitbox). ``canonical_id`` maps every object to one representative per (category, type, hitbox) class, preferring
an ID from our allow-list, so a model sees "a 30x30 solid" and not 200 different skins. Orbs, pads and portals
keep their own identity (their type differs). [VERIFIED 2026-11-25: hitboxes from objects_2.2081.json]

**Time.** x -> time uses the level's start speed and its speed portals in x order, with the speed table of
gdmaker.ir.taxonomy (311.58 units/s at 1x ...). Song time = level time + kA13 (song offset).
[ASSUMPTION: the player passes every speed portal; portals placed as decoration or skipped by the route
break this for that level. gd-levelgen's music conditioning makes the same assumption.]
"""
from __future__ import annotations

from bisect import bisect_right
from functools import lru_cache

from gdmaker.ir import taxonomy
from gdmaker.ir.model import LevelIR

GAMEPLAY = frozenset({"solid", "slope", "hazard", "orb", "pad", "portal_mode", "portal_gravity", "portal_size",
                      "portal_mirror", "portal_dual", "teleport", "speed"})


@lru_cache(maxsize=1)
def _canon_table() -> dict[int, int]:
    table = taxonomy.object_table()
    allowed = taxonomy.allowlist()
    classes: dict[tuple, list[int]] = {}
    for oid, info in table.items():
        if info.category not in GAMEPLAY:
            continue
        if info.category in ("solid", "hazard"):
            key = (info.category, info.type, round(info.hitbox[0], 1), round(info.hitbox[1], 1), info.radius or 0)
        else:
            key = (info.category, oid)             # orbs, pads, portals, slopes: identity matters
        classes.setdefault(key, []).append(oid)
    out = {}
    for ids in classes.values():
        rep = min((i for i in ids if i in allowed), default=min(ids))
        for i in ids:
            out[i] = rep
    return out


def canonical_id(object_id: int) -> int | None:
    """Representative ID of the object's gameplay class, or None when it isn't a gameplay object."""
    return _canon_table().get(object_id)


def time_map(level: LevelIR):
    """Return f(x) -> level time in seconds, piecewise linear through the speed portals."""
    speed = level.settings.start_speed
    xs, ts, vs = [0.0], [0.0], [taxonomy.UNITS_PER_SECOND[speed]]
    for o in sorted(level.objects, key=lambda o: o.x):
        s = taxonomy.portal_speed(o.id)
        if s is None or s == speed or o.x <= xs[-1] or "121" in o.extra_dict():
            continue
        ts.append(ts[-1] + (o.x - xs[-1]) / vs[-1])
        xs.append(o.x)
        vs.append(taxonomy.UNITS_PER_SECOND[s])
        speed = s

    def f(x: float) -> float:
        i = max(0, bisect_right(xs, x) - 1)
        return ts[i] + (x - xs[i]) / vs[i]

    return f


def gameplay_record(level: LevelIR) -> dict:
    """Compact gameplay-only record of a level (see the module docstring for the fields)."""
    from gdmaker.data.filters import ENGINE_MOVERS, UNSIMULATED_MOVERS
    f = time_map(level)
    offset = level.settings.song_offset
    rows = []
    cats: dict[str, int] = {}
    targets = {o.extra_dict().get("51") for o in level.objects
               if o.id in UNSIMULATED_MOVERS or o.id in ENGINE_MOVERS} - {None, ""}
    for o in level.objects:
        cid = canonical_id(o.id)
        if cid is None:
            continue
        extra = o.extra_dict()
        if extra.get("121") == "1":                 # no-touch: decoration
            continue
        try:
            scale = float(extra.get("32", 1) or 1)
        except ValueError:
            scale = 1.0
        cat = taxonomy.category(o.id)
        cats[cat] = cats.get(cat, 0) + 1
        moved = int(bool(targets and extra.get("57") and targets.intersection(extra["57"].split("."))))
        rows.append((round(f(o.x) + offset, 3), round(o.x, 2), round(o.y, 2), cid, o.id, round(o.rotation, 1),
                     (1 if o.flip_x else 0) + (2 if o.flip_y else 0), round(scale, 3), moved))
    rows.sort()
    duration = f(level.length_x) if level.objects else 0.0
    return {
        "start": {"mode": level.settings.start_mode, "speed": level.settings.start_speed,
                  "mini": level.settings.start_mini, "upside_down": level.settings.start_upside_down},
        "song_offset": offset,
        "duration_s": round(duration, 2),
        "counts": cats,
        "columns": ["t", "x", "y", "cid", "oid", "rot", "flip", "scale", "moved"],
        "objects": [list(r) for r in rows],
    }
