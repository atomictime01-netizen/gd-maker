"""Mined steps: what the player does in a real cube section, press by press (creative plan step B1, D-024).

A section of the section dataset (``data/sections/s1``) stores its layout (merged solid rectangles and objects), the
height the player enters at and the presses a comfortable player makes. This module plays those presses through the
simulator again and describes every press as a *step*:

- **action**: ``jump`` (from a floor, also a press made just before landing that jumps on landing) or ``orb:<colour>``
  (the press used an orb, read from the simulator's own list of rings it activated);
- **dh**: change of standing height in blocks between where the player left and where they next stand;
- **gap_s**: seconds to the next press;
- **support**: what the player lands on: ``ground``; ``filled`` (solid down to the ground or at least 4 blocks deep);
  ``pillar`` (the same, but the floor is at most 2.2 blocks wide: pillars and narrow stair steps); ``deck`` (at most
  1.6 blocks thick with air under it), ``bridged`` (a deck with a support that reaches the ground), ``slab`` (at
  most 18 units thick), ``thick_floating`` (thicker, air under it); ``object`` when no rectangle is there;
  ``into_orb`` when the next press uses an orb before any landing; ``onto_pad`` when a pad throws the player on
  before a landing; ``none`` at the section's end;
- **ceiling**: blocks of headroom between the top of the player's path and the lowest solid above it during the step
  (``None``: nothing within 6 blocks), and whether a hazard hangs within 3 blocks above the path;
- **pit**: the floor under the jump drops at least one block below both ends (or there is none), and how many
  hazards lie below the path there.

Pads are not presses; they are listed apart (``pads``) with the height change they cause.

Heights: the simulator's y is the player's centre in world units (105 = standing on the ground). Section layouts use
level units (world y - 90; the ground's top is 0). So a player's feet are at level y = world y - 105.
[VERIFIED scripts/build_copy_index.py replay and within_reach; gd-levelgen collide.py GROUND_Y]

Only normal-size cube sections with normal gravity at the start are labelled. A section whose stored presses die on
replay is reported with ``error`` (the copy index found 685 such sections: presses the comfortable pass dropped
as unneeded were needed after all).
"""
from __future__ import annotations

from gdmaker.ir import taxonomy

BLOCK = 30.0
ORB_COLOUR = {36: "yellow", 84: "blue", 141: "pink", 1333: "red", 1022: "green", 1330: "black",
              1704: "green_dash", 1751: "pink_dash", 3004: "spider"}            # [REPORTED GD wiki; render.py colours]
PAD_COLOUR = {35: "yellow", 140: "pink", 1332: "red", 67: "blue", 3005: "spider"}
GROUND_FEET = 1.0          # feet at or below this level y stand on the ground
SURFACE_TOL = 3.0          # units: a rectangle's top this close to the feet is what the player stands on
MASS_BLOCKS = 4.0          # solid this deep under a floor counts as filled even when the ground is out of the section
CEILING_LOOK = 6.0         # blocks above the path searched for a ceiling
HANG_LOOK = 3.0            # blocks above the path searched for hanging hazards


def feet_y(world_y: float) -> float:
    return world_y - 105.0


# ---------------------------------------------------------------- geometry questions about a layout's rectangles
def covering(rects: list, x: float, slack: float = 1.0) -> list:
    """Rectangles whose x span covers x (``slack`` units each side)."""
    return [r for r in rects if r[0] - slack <= x <= r[2] + slack]


def solid_depth(rects: list, x: float, top: float) -> float:
    """Units of continuous solid straight below level y ``top`` at x (stops at the first air gap or the ground)."""
    cols = sorted(covering(rects, x), key=lambda r: -r[3])
    y = top
    moved = True
    while moved and y > 0.5:
        moved = False
        for r in cols:
            if r[1] < y - 0.5 and r[3] >= y - SURFACE_TOL:
                y = r[1]
                moved = True
    return top - max(0.0, y)


def surface_rect(rects: list, x: float, feet: float):
    """The rectangle whose top the feet stand on at x, or None."""
    # the player is a block wide: it can stand on a floor that ends up to half a block from its centre
    best = [r for r in covering(rects, x, 15.0) if abs(r[3] - feet) <= SURFACE_TOL]
    return max(best, key=lambda r: r[2] - r[0]) if best else None


def surface_span(rects: list, rect) -> tuple[float, float]:
    """x span of the floor ``rect`` belongs to: rectangles with the same top that touch it are the same floor."""
    x0, x1 = rect[0], rect[2]
    grown = True
    while grown:
        grown = False
        for r in rects:
            if abs(r[3] - rect[3]) <= 0.5 and r[0] <= x1 + 0.5 and r[2] >= x0 - 0.5 and (r[0] < x0 or r[2] > x1):
                x0, x1 = min(x0, r[0]), max(x1, r[2])
                grown = True
    return x0, x1


def support_at(rects: list, x: float, feet: float) -> str:
    """What a player standing with feet at level y ``feet`` at x stands on (see the module docstring)."""
    if feet <= GROUND_FEET:
        return "ground"
    rect = surface_rect(rects, x, feet)
    if rect is None:
        return "object"
    x = min(max(x, rect[0] + 1.0), rect[2] - 1.0)
    depth = solid_depth(rects, x, rect[3])
    x0, x1 = surface_span(rects, rect)
    if depth >= rect[3] - 0.5 or depth >= MASS_BLOCKS * BLOCK:
        return "pillar" if x1 - x0 <= 2.2 * BLOCK else "filled"
    if depth <= 18.0:
        return "slab"
    if depth <= 1.6 * BLOCK:
        # a deck held up somewhere along its length by solid that reaches the ground is a bridge (the supports are
        # often merged with the deck into one rectangle, so look down from the deck's top every half block)
        xs = x0 + 15.0
        while xs < x1:
            if solid_depth(rects, xs, rect[3]) >= rect[3] - 0.5:
                return "bridged"
            xs += 15.0
        return "deck"
    return "thick_floating"


def headroom(rects: list, objects: list, x0: float, x1: float, path_top: float) -> tuple[float | None, bool]:
    """(blocks between ``path_top`` (level y of the top of the player's path) and the lowest solid above it over
    [x0, x1], or None when there is none within CEILING_LOOK blocks; a hazard within HANG_LOOK blocks above)."""
    low = None
    for r in rects:
        if r[2] > x0 and r[0] < x1 and r[1] >= path_top - 0.5 and r[1] - path_top <= CEILING_LOOK * BLOCK:
            low = r[1] if low is None else min(low, r[1])
    hang = any(taxonomy.category(o[0]) == "hazard" and x0 - 15.0 <= o[1] <= x1 + 15.0
               and 0.0 <= o[2] - 15.0 - path_top <= HANG_LOOK * BLOCK for o in objects)
    return (None if low is None else round((low - path_top) / BLOCK, 2)), hang


def floor_below(rects: list, x: float, below: float) -> float:
    """Level y of the highest solid top at x that is not above ``below`` (0 = the ground)."""
    tops = [r[3] for r in covering(rects, x) if r[3] <= below + SURFACE_TOL]
    return max(tops, default=0.0)


# ---------------------------------------------------------------- replay
def replay_steps(sec: dict, fix: tuple[bool, bool], keep_path: bool = False) -> dict:
    """Steps of one stored cube section (see the module docstring). ``fix``: the level's (fix gravity bug, fix
    radius collision) settings. Returns {"steps": [...], "pads": [...], "seconds": ...} or {"error": "..."}.
    ``keep_path``: also return the player's path, [x, world y] every 4 ticks (for pictures)."""
    from gdmaker import playability, sim
    from gdmaker.data.sections import layout_level

    if sec.get("mode") != "cube" or sec.get("sim") != "pass":
        return {"error": "not a played cube section"}
    if sec.get("mini") or sec.get("upside_down"):
        return {"error": "mini or upside down at the start"}
    if not sec.get("presses"):
        return {"error": "no presses"}
    speed = sec["speed"]
    v = taxonomy.UNITS_PER_SECOND[speed]
    _collide, _fast, lvl, _search = sim._gdgen()
    sub = layout_level(sec, "cube", speed, fix_gravity_bug=fix[0], fix_radius_collision=fix[1])
    header, objects = sub.sim_input()
    built = lvl.build_level(header, objects, triggers=False)
    built.spawn_y = sec["spawn_y"]
    eng = playability._Engine(sub, "auto", built=built)
    if eng.name != "cpp":
        return {"error": "needs the C++ simulator core"}
    st = eng.initial()
    rects, objs = sec["rects"], sec["objects"]
    presses = sorted(sec["presses"])
    goal = sec["length"]

    trace = []                     # (x, world y, on ground, upside down) per tick
    press_ticks = []               # (tick, ticks held)
    used = {}                      # tick -> object ids activated on that tick
    seen: set = set()
    k, hold_left = 0, 0
    for tick in range(int(goal) * 2 + 4000):
        s = eng.view(st)
        if s["dead"]:
            return {"error": "the stored presses die on replay"}
        if s["x"] >= goal:
            break
        act = set(s["activated"])
        new = act - seen
        if new:
            used[tick] = [built.objects[u].id for u in new if u < len(built.objects)]
            seen |= new
        trace.append((s["x"], s["y"], bool(s["on_ground"]), bool(s["upside_down"])))
        if hold_left == 0 and k < len(presses) and s["x"] >= presses[k][0] - 0.01:
            hold_left = max(1, int(presses[k][1]))
            press_ticks.append((tick, hold_left))
            k += 1
        st = eng.step(st, hold_left > 0)
        hold_left = max(0, hold_left - 1)
    else:
        return {"error": "did not reach the end"}
    if k < len(presses):
        return {"error": "not every stored press was used"}

    def landing_after(t0: int, t_stop: int) -> int | None:
        """First tick at or after t0 (before t_stop) where the player stands, after having left the floor."""
        left = False
        for t in range(t0, min(t_stop, len(trace))):
            if not trace[t][2]:
                left = True
            elif left:
                return t
        return None

    # per press: the orb it used (None: a jump) and the tick it leaves from (a jump pressed just before landing
    # leaves from the floor it lands on)
    orbs, takeoffs = [], []
    for t0, held in press_ticks:
        orb = None
        for t in range(t0, min(t0 + held + 1, len(trace))):
            for oid in used.get(t, ()):
                if taxonomy.category(oid) == "orb":
                    orb = oid
        t_take = t0
        if orb is None and not trace[t0][2]:
            for t in range(t0, min(t0 + 60, len(trace))):
                if trace[t][2]:
                    t_take = t
                    break
        orbs.append(orb)
        takeoffs.append(t_take)

    steps = []
    flipped = False
    for i, (t0, held) in enumerate(press_ticks):
        t_next = press_ticks[i + 1][0] if i + 1 < len(press_ticks) else len(trace)
        # a landing counts up to the next press's take-off when that press is a jump (pressed early, it waits for
        # the landing), but only up to the press itself when it uses an orb (in the air)
        t_stop = len(trace) if i + 1 == len(press_ticks) else (takeoffs[i + 1] + 1 if orbs[i + 1] is None else t_next)
        x0, y0, ground0, ud0 = trace[t0]
        flipped = flipped or ud0
        orb, t_take = orbs[i], takeoffs[i]
        xt, yt = trace[t_take][0], trace[t_take][1]
        t_land = landing_after(t_take, t_stop)
        seg = trace[t_take:(t_land if t_land is not None else t_next) + 1]
        top = max(p[1] for p in seg)
        x_end = seg[-1][0]
        step = {
            "x": round(x0, 1),
            "t": round(x0 / v, 3),
            "action": f"orb:{ORB_COLOUR.get(orb, orb)}" if orb is not None else "jump",
            "from": round(feet_y(yt) / BLOCK, 2),
            "x_take": round(xt, 1),          # where the player leaves the floor (or presses, for an orb)
            "gap_s": round((trace[t_next][0] - x0) / v, 3) if t_next < len(trace) else None,
            "flipped": flipped,
        }
        if t_land is not None and not flipped:
            xl, yl = trace[t_land][0], trace[t_land][1]
            step["to"] = round(feet_y(yl) / BLOCK, 2)
            step["dh"] = round((feet_y(yl) - feet_y(yt)) / BLOCK)
            step["support"] = support_at(rects, xl, feet_y(yl))
            step["airtime_s"] = round((xl - xt) / v, 3)
            step["x_land"] = round(xl, 1)
        else:
            step["to"] = None
            step["dh"] = None
            # no landing before the next press: it used an orb in the air, a pad threw the player on, or the
            # section ended (or gravity flipped)
            pad_hit = any(taxonomy.category(oid) == "pad" for t in range(t_take, t_stop) for oid in used.get(t, ()))
            step["support"] = ("into_orb" if i + 1 < len(press_ticks) and orbs[i + 1] is not None
                               else "onto_pad" if pad_hit else "none")
        if not flipped:
            room, hang = headroom(rects, objs, xt, x_end, feet_y(top) + BLOCK)
            step["ceiling"] = room
            step["hang_hazard"] = hang
            lo_end = min(feet_y(yt), feet_y(seg[-1][1]))
            floors = [floor_below(rects, p[0], feet_y(p[1])) for p in seg[len(seg) // 4: 3 * len(seg) // 4 + 1]]
            step["pit"] = bool(floors) and min(floors) <= lo_end - BLOCK + 0.5
            def feet_at(x: float) -> float:
                return feet_y(min(seg, key=lambda p: abs(p[0] - x))[1])

            # hazards the player passes over: centre below the feet where the player is above it, at most 4 blocks
            step["hazards_below"] = sum(1 for o in objs if taxonomy.category(o[0]) == "hazard"
                                        and xt - 15.0 <= o[1] <= x_end + 15.0
                                        and feet_at(o[1]) - 4 * BLOCK <= o[2] < feet_at(o[1]))
        steps.append(step)

    pads = []
    for t, ids in sorted(used.items()):
        for oid in ids:
            if taxonomy.category(oid) == "pad":
                t_land = landing_after(t, len(trace))
                pads.append({"x": round(trace[t][0], 1), "t": round(trace[t][0] / v, 3),
                             "pad": PAD_COLOUR.get(oid, oid),
                             "dh": None if t_land is None else round((trace[t_land][1] - trace[t][1]) / BLOCK)})
    out = {"steps": steps, "pads": pads, "seconds": sec["seconds"], "speed": speed}
    if keep_path:
        out["path"] = [[round(p[0], 1), round(p[1], 1)] for p in trace[::4]]
    return out


# ---- per-band summaries (B1 report, and generated levels measured the same way) -----------------------------------
# gaps between presses, seconds (BLUEPRINT_MINING_SPEC §2.2)
GAP_BUCKETS = [("burst", 0.30), ("tight", 0.46), ("beat", 0.75), ("space", 1.30), ("long", float("inf"))]


def gap_bucket(g: float) -> str:
    for name, hi in GAP_BUCKETS:
        if g < hi:
            return name
    return "long"


def _share(counter) -> dict:
    n = sum(counter.values())
    return {k: round(v / n, 3) for k, v in counter.most_common()} if n else {}


def summarise(rows) -> dict:
    """Shares and quartiles over labelled sections (rows with "steps", "pads", "seconds", "speed", "mini"; rows
    with "error" are skipped): what the B1 report gives per band."""
    import statistics
    from collections import Counter, defaultdict

    c: dict = defaultdict(Counter)
    v: dict = defaultdict(list)
    for r in rows:
        if "error" in r:
            continue
        steps = r["steps"]
        clean = all(s["support"] != "object" for s in steps)
        c["sections"]["clean" if clean else "unclean"] += 1
        c["speed"][r["speed"] + (" mini" if r.get("mini") else "")] += 1
        v["presses_per_s"].append(len(steps) / r["seconds"])
        for s in steps:
            c["action"][s["action"].split(":")[0]] += 1
            if s["action"].startswith("orb"):
                c["orb_colour"][s["action"][4:]] += 1
            if s["gap_s"] is not None:
                c["gap"][gap_bucket(s["gap_s"])] += 1
            if s["dh"] is not None:
                c["dh"][str(max(-4, min(4, s["dh"])))] += 1
            if s["support"] not in ("none",):
                c["support"][s["support"]] += 1
            if s.get("flipped"):
                c["gravity"]["flipped"] += 1
                continue
            c["gravity"]["normal"] += 1
            room = s.get("ceiling")
            c["ceiling"]["none" if room is None else "<=1" if room <= 1 else "1-3" if room <= 3 else "3-6"] += 1
            c["hang_hazard"][str(bool(s.get("hang_hazard")))] += 1
            if s["action"] == "jump":
                c["pit"][str(bool(s.get("pit")))] += 1
                v["hazards_below"].append(s.get("hazards_below") or 0)
        if any(s["dh"] is not None for s in steps):
            hs = [s["from"] for s in steps] + [s["to"] for s in steps if s["to"] is not None]
            v["height_span"].append(max(hs) - min(hs))
        for p in r.get("pads") or []:
            c["pad"][p["pad"]] += 1
        v["pads_per_min"].append(60.0 * len(r.get("pads") or []) / r["seconds"])
        v["orb_presses_per_min"].append(60.0 * sum(s["action"].startswith("orb") for s in steps) / r["seconds"])

    def q(xs):
        if len(xs) <= 3:
            return None
        qs = statistics.quantiles(xs, n=4)
        return {"p25": round(qs[0], 2), "p50": round(statistics.median(xs), 2), "p75": round(qs[2], 2)}

    return {
        "sections": dict(c["sections"]), "speed": _share(c["speed"]),
        "presses_per_s": q(v["presses_per_s"]), "height_span_blocks": q(v["height_span"]),
        "action": _share(c["action"]), "orb_colour": _share(c["orb_colour"]), "gap": _share(c["gap"]),
        "dh": _share(c["dh"]), "support": _share(c["support"]), "ceiling": _share(c["ceiling"]),
        "hang_hazard": _share(c["hang_hazard"]), "pit_under_jump": _share(c["pit"]),
        "hazards_below_jump_mean": round(statistics.mean(v["hazards_below"]), 2) if v["hazards_below"] else None,
        "pad": _share(c["pad"]), "pads_per_min": q(v["pads_per_min"]),
        "orb_presses_per_min": q(v["orb_presses_per_min"]), "gravity": _share(c["gravity"]),
    }
