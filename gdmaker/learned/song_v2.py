"""A whole level drawn by the two-stage s7 model, section by section (TASK-009; docs/LEARNED_DESIGN_PLAN.md §15).

``generate_song`` takes a music timeline and its plan (cube and ship segments), asks the model for each bounded
section (``music_v2.requests``), and joins the sections into one level. Nothing here comes from the design
generator: every solid, hazard, orb and pad is the model's; the stitcher adds only the portals at the joins.

How sections are joined (and why):

- **Every join goes through a rest state:** a cube running on the ground or, between two ship sections of the
  same plan segment, a ship lying on the floor of its corridor (normal gravity, normal size, the song's speed). A
  section's content is cut to its own stretch of the song; then come the portals that undo what the section may
  have done (normal gravity, normal size, and the cube portal when a ship stretch ends), each a stack over every
  height the player can be at, then free ground on which the player comes to rest. The next section's content
  starts at least two blocks after the tick where the simulator saw the player resting. A ship segment that the
  model draws in several sections (they are at most 50 blocks long) is one ship stretch in the level: band sm
  allows 10 mode changes and counts every portal (configs/playability_sm.json).
- **Each candidate is played alone, from the rest state it is entered in,** in its own frame (the C++ search
  cannot start from a given state). It must also keep what the band asks of a single stretch (tap windows, room
  for a ship), or one section would cost the whole level its verdict. The chosen one is then replayed inside the
  level built so far with every input so far, so the inputs of the sections, one after the other, are an input
  sequence for the whole level (``stitched``). The verdict "playable" is still the validator's own search over
  the whole level with the band's limits (CLAUDE.md: a stretch that passes alone can fail inside the whole
  level); a section it faults is laid flat and counted.
- **Sync:** the level's x is speed x time. Sections keep their place in the song; a landing that runs past a
  section's end shortens the next section's content, it never moves it. The model's own speed portals and mode
  portals are left out for the same reason (the plan owns speed and mode), as are dual, mirror and teleport
  portals, which the simulator does not model (CLAUDE.md). What was left out is counted in the log.
- **Solids are laid as ordinary blocks** (``tile_rects``): ``pathgrid.decode`` merges solid cells into large
  rectangles, and a block stretched beyond a block is not solid in the game far from its centre (CLAUDE.md,
  playtests/2026-11-30_copy_mode.md). The simulator checks the tiled level, the one that is written.
- **A section nobody can pass is not hidden:** one retry with new samples and two more candidates, then a flat
  stretch that holds only the join's portals, counted in ``fallback_bridges``.

Units: level units (one block = 30, the ground's top is y = 0); ticks are 1/240 s.
"""
from __future__ import annotations

import math
from collections import Counter
from dataclasses import replace

import numpy as np

from gdmaker.ir import taxonomy
from gdmaker.ir.model import LevelIR, LevelObject, default_header_extra, new_level_settings
from gdmaker.learned import contract_v2 as C

BLOCK = 30.0
COLUMN = 36.0              # the room a join's portal gets along x: the widest portal box is 34 units
LEAD = 60.0                # flat ground between the place the player stands and the next section's content
RESERVE = 60.0             # kept free at the end of a section's stretch, after its exit portals
MIN_CONTENT = 120.0        # a stretch with less room than this for content becomes a flat stretch
SPILL_MAX = 600.0          # how far past its stretch a section's landing may reach (20 blocks)
STACK_TOP_MAX = 900.0      # no exit stack reaches higher than 30 blocks
REST_TICKS = 4             # ticks in a row the cube must stand on the ground to count as standing
REST_Y = 15.0              # the centre of a cube standing on the ground, and of a ship lying on it (level y)
FRAMED_REACH = 120.0       # ship: a solid within 4 blocks above and below the path (scripts/s7_sample_eval.py)
FRAMED_SHARE = 0.3

CUBE_PORTAL, SHIP_PORTAL, GRAVITY_NORMAL, SIZE_NORMAL = 12, 13, 10, 99
SHIP_PORTAL_Y = 45.0       # a portal on the ground must be at row 1 to touch a running cube (CLAUDE.md)
CORRIDOR_TOP = 300.0       # a ship portal on the ground fixes the 10 blocks above the ground (CLAUDE.md)
# pins of the model the stitcher leaves out, by the object table's category
LEFT_OUT = {"portal_mode": "the plan decides the mode", "speed": "the song decides the speed",
            "portal_dual": "not simulated", "portal_mirror": "not simulated", "teleport": "not simulated"}
# object types (gd-levelgen's object table) after which gravity or size may differ from the start state
TURNS_GRAVITY = {"InverseGravityPortal", "GravityTogglePortal", "GravityRing", "GreenRing", "GravityDashRing",
                 "GravityPad"}
MAKES_MINI = {"MiniSizePortal"}
SCALE_KEYS = ("32", "128", "129")


# ---------------------------------------------------------------- solids and clipping
def tile_rects(rects) -> list[LevelObject]:
    """Solid rectangles as ordinary blocks: a grid of 1 x 1 blocks per rectangle, the last column and the top row
    scaled *down* to what is left, so no block is larger than a block (``copy.rect_objects``, the helper copy
    mode has used since the developer fell through stretched floors). Rectangles are (x0, y0, x1, y1)."""
    from gdmaker.generate.copy import rect_objects
    out: list[LevelObject] = []
    for x0, y0, x1, y1 in rects:
        out.extend(rect_objects(float(x0), float(y0), float(x1), float(y1)))
    return out


def scales(o: LevelObject) -> tuple[float, float]:
    """(scale x, scale y) of an object from its keys 32 (both), 128 and 129."""
    d = o.extra_dict()
    both = float(d.get("32", 1.0))
    return float(d.get("128", both)), float(d.get("129", both))


def _half_width(oid: int, extra) -> float:
    """Half of the widest side of an object's box, with its size key: how close its centre may come to a seam."""
    info = taxonomy.info(oid)
    size = 1.0
    for k, v in extra or ():
        if str(k) in SCALE_KEYS:
            size = max(size, float(v))
    if info is None:
        return 15.0 * size
    side = 2.0 * info.radius if info.radius else max(info.width or 30.0, info.height or 30.0)
    return 0.5 * side * size


def clip_content(layout: dict, shift: float, lo: float, hi: float) -> tuple[list, list[LevelObject], Counter]:
    """A section's layout in level coordinates, cut to [lo, hi): (rectangles, objects, what was left out).

    Rectangles are cut at the two edges. An object is kept only if its whole box lies inside, so nothing reaches
    across a seam; an object the stitcher never takes from the model (LEFT_OUT) is counted under its category."""
    rects = []
    for x0, y0, x1, y1 in layout["rects"]:
        a, b, y0 = max(float(x0) + shift, lo), min(float(x1) + shift, hi), max(float(y0), 0.0)
        if b - a >= 0.25 and float(y1) - y0 >= 0.25:
            rects.append((a, y0, b, float(y1)))
    objects, out = [], Counter()
    for o in layout["objects"]:
        oid = int(o[0])
        cat = taxonomy.category(oid)
        if cat in LEFT_OUT or cat == "unknown":
            out[cat] += 1
            continue
        x, half = float(o[1]) + shift, _half_width(oid, o[6])
        if x + half <= lo or x - half >= hi:
            continue                                           # wholly in another stretch of the song
        if x - half < lo or x + half > hi:
            out["across a seam"] += 1
            continue
        objects.append(LevelObject(oid, x, float(o[2]), float(o[3]), bool(o[4]), bool(o[5]),
                                   tuple((str(k), str(v)) for k, v in o[6])))
    return rects, objects, out


def resets_needed(objects: list[LevelObject]) -> tuple[bool, bool]:
    """(gravity, size): does the content hold anything that can leave the player upside down or mini?"""
    types = {i.type for i in (taxonomy.info(o.id) for o in objects) if i is not None}
    return bool(types & TURNS_GRAVITY), bool(types & MAKES_MINI)


def stack(oid: int, x: float, top: float) -> list[LevelObject]:
    """Portals one above the other, box touching box, from the ground to ``top``: the player meets one at any
    height, whatever path it took. The lowest starts 2 units above the ground (a cube portal then sits at y = 45,
    the height at which a portal touches a running cube: CLAUDE.md). The validator's density limit counts every
    portal of a stack (metrics.summary), so a stack is as few portals as cover the height."""
    h = float(taxonomy.info(oid).height)
    n = max(1, math.ceil((min(top, STACK_TOP_MAX) - 2.0) / h))
    return [LevelObject(oid, x, 2.0 + h / 2 + h * i) for i in range(n)]


def _level(objects: list[LevelObject], speed: str, start_mode: str = "cube") -> LevelIR:
    settings = new_level_settings(start_speed=speed)
    if start_mode != "cube":
        settings = replace(settings, start_mode=start_mode)
    return LevelIR(settings=settings, objects=sorted(objects, key=lambda o: (o.x, o.y, o.id)),
                   header_extra=default_header_extra())


# ---------------------------------------------------------------- playing
def play(level: LevelIR, inputs, hold_until_x: float | None = None, stop=None, max_ticks: int | None = None) -> dict:
    """Step ``level`` tick by tick. ``inputs`` are used while the player is left of ``hold_until_x`` (always, if
    None), nothing is pressed after that. ``stop(views)`` may end the run. Returns {"views": one per state,
    "holds": the inputs applied, "dead", "activated"}; a view is (x, centre y, mode, upside down, mini, speed,
    on ground)."""
    from gdmaker import playability, sim
    eng = playability._Engine(level, "auto")
    s = eng.initial()
    views, holds, seen = [], [], set()
    limit = (len(inputs) if max_ticks is None else max_ticks) + 1
    dead = False
    for k in range(limit):
        v = eng.view(s)
        if v["dead"]:
            dead = True
            break
        seen |= set(v["activated"])
        views.append((float(v["x"]), float(v["y"]) - 90.0, str(v["mode"]), bool(v["upside_down"]), bool(v["mini"]),
                      sim.speed_name(float(v["speed"])), bool(v["on_ground"])))
        if (stop is not None and stop(views)) or k == limit - 1:
            break
        hold = bool(k < len(inputs) and inputs[k] and (hold_until_x is None or views[-1][0] < hold_until_x))
        holds.append(hold)
        s = eng.step(s, hold)
    return {"views": views, "holds": holds[:max(len(views) - 1, 0)], "dead": dead, "activated": seen}


def run_to_end(level: LevelIR, inputs) -> tuple[bool, tuple | None]:
    """(alive after every input, the last view): ``play`` without a view per tick, for long replays."""
    from gdmaker import playability, sim
    eng = playability._Engine(level, "auto")
    s = eng.initial()
    for hold in inputs:
        s = eng.step(s, bool(hold))
        if eng.info(s)[1]:
            return False, None
    v = eng.view(s)
    return True, (float(v["x"]), float(v["y"]) - 90.0, str(v["mode"]), bool(v["upside_down"]), bool(v["mini"]),
                  sim.speed_name(float(v["speed"])), bool(v["on_ground"]))


def resting(view, speed: str, mode: str = "cube") -> bool:
    """The state every join goes through: the player on the ground (a cube running, or a ship lying on the floor
    of its corridor), normal gravity, normal size, the song's speed. Both rest with their centre at y = 15
    [VERIFIED 2026-12-19 simulator; a ship pressed against the corridor's ceiling is "on ground" too, at 261.7]."""
    x, y, m, upside, mini, spd, ground = view
    return ground and m == mode and not upside and not mini and spd == speed and abs(y - REST_Y) < 1e-3


def start_x(speed: str) -> float:
    """Where the simulator puts the player at tick 0."""
    return play(_level([], speed), [], max_ticks=0)["views"][0][0]


def find_inputs(level: LevelIR, goal: float, mode: str, time_limit: float):
    """Inputs of a run that is alive at ``goal``, or None. Cube: one wide search with the input free at every
    tick. Ship: the narrow search first, then a wider one (CLAUDE.md "Ship searches"; dataset_v2._search)."""
    from gdmaker import sim
    tries = ([(4000, 1, time_limit)] if mode == "cube" else
             [(1000, 4, time_limit), (4000, 2, 1.5 * time_limit)])
    out = None
    for frontier, period, limit in tries:
        out = sim.search(level, goal_x=goal, max_frontier=frontier, time_limit=limit, input_period=period)
        if out.passed:
            return list(out.inputs), out
    return None, out


def framed_share(rects, views, lo: float, hi: float) -> float:
    """Share of the block columns in [lo, hi) with a solid within 4 blocks above and below the flown path."""
    if hi - lo < BLOCK or not rects or len(views) < 2:
        return 0.0
    xs, ys = np.array([v[0] for v in views]), np.array([v[1] for v in views])
    r = np.asarray(rects, float)
    hits = 0
    cols = np.arange(lo, hi - BLOCK + 1e-6, BLOCK)
    for a in cols:
        y = float(np.interp(a + BLOCK / 2, xs, ys))
        here = r[(r[:, 0] < a + BLOCK) & (r[:, 2] > a)]
        above = ((here[:, 1] >= y) & (here[:, 1] <= y + FRAMED_REACH)).any()
        below = ((here[:, 3] <= y) & (here[:, 3] >= y - FRAMED_REACH)).any()
        hits += bool(above and below)
    return hits / len(cols)


def check_piece(objects: list[LevelObject], mode: str, speed: str, x_cut: float, x_clear: float, x_stand: float,
                x_limit: float, enter: str = "cube", leave: str = "cube", limits: dict | None = None,
                time_limit: float = 20.0, rects=None, span=None) -> dict:
    """Play one section alone, from the rest state it is entered in (``enter``: a cube standing, or a ship lying
    on its corridor's floor) at the level's start; all x here are in the piece's own frame. The search has to
    get past ``x_clear`` (content and exit portals); nothing is pressed from ``x_cut`` on; the run is followed
    until the player rests as ``leave`` at or after ``x_stand``, at most to ``x_limit``.

    With ``limits`` (a playability band, ``boundaries.load``) the piece is also held against what the band asks
    of a single stretch: every required cube tap tolerates the band's time, a ship never has less room than the
    band's narrowest gap. {"pass", "fair" and when it passes: "inputs" (one per tick up to the resting tick),
    "stand_x", "presses", "min_window_ms" (cube), "orbs", "pads", "framed_share" (ship)}; else "why"."""
    from gdmaker import boundaries, playability
    level = _level(objects, speed, enter)
    inputs, out = find_inputs(level, x_clear + 1.0, mode, time_limit)
    if inputs is None:
        return {"pass": False, "why": f"search {out.verdict}", "max_x": round(float(out.max_x), 1)}
    presses = window = None
    if mode == "cube":
        com = playability.comfortable(level, inputs, goal_x=x_clear + 1.0)
        if com is not None:
            inputs, report = list(com[0]), com[1]
            req = report.required()
            presses, window = len(req), min((q.window_ms for q in req), default=None)

    def landed(views) -> bool:
        if views[-1][0] > x_limit:
            return True
        return (views[-1][0] >= x_stand and len(views) >= REST_TICKS
                and all(resting(v, speed, leave) for v in views[-REST_TICKS:]))

    run = play(level, inputs, hold_until_x=x_cut, stop=landed, max_ticks=len(inputs) + 4800)
    if run["dead"]:
        return {"pass": False, "why": "dies with nothing pressed after the content"}
    last = run["views"][-1]
    if (last[0] > x_limit or last[0] < x_stand or len(run["views"]) < REST_TICKS
            or not all(resting(v, speed, leave) for v in run["views"][-REST_TICKS:])):
        return {"pass": False, "why": f"does not come to rest as a {leave} after the section"}
    holds = run["holds"]
    if mode == "ship":
        h = np.array(holds, bool)
        presses = int((h[1:] & ~h[:-1]).sum() + h[0]) if len(h) else 0
    cats = Counter(taxonomy.category(level.objects[u].id) for u in run["activated"] if u < len(level.objects))
    res = {"pass": True, "fair": True, "inputs": holds, "stand_x": last[0], "presses": presses,
           "min_window_ms": None if window is None else round(window, 1),
           "orbs": cats.get("orb", 0), "pads": cats.get("pad", 0)}
    if mode == "ship" and rects is not None and span is not None:
        res["framed_share"] = round(framed_share(rects, run["views"], *span), 3)
    if limits is not None:
        unfair = []
        if mode == "cube" and window is not None and window < limits["timing"]["min_tap_window_ms"]:
            unfair.append(f"a tap tolerates {window:.0f} ms (limit {limits['timing']['min_tap_window_ms']})")
        if mode == "ship":
            # flying_gaps measures from a ship portal; a piece entered as a ship has none of its own
            probe = level if enter == "cube" else _level(
                objects + [LevelObject(SHIP_PORTAL, (span[0] if span else 0.0) - COLUMN / 2, SHIP_PORTAL_Y)], speed)
            unfair += [str(v) for v in boundaries.check_flying(probe, limits)][:1]
        if unfair:
            res["fair"], res["unfair"] = False, unfair[0]
    return res


def is_active(mode: str, result: dict) -> bool:
    """Does the candidate ask anything of the player? Cube: at least one required press. Ship: solids above and
    below the flown path in at least 30% of its columns (a row of lumps under the ship does not count)."""
    if mode == "cube":
        return (result.get("presses") or 0) >= 1
    return result.get("framed_share", 0.0) >= FRAMED_SHARE


# ---------------------------------------------------------------- the model
def model_sampler(folder, decode_mode: str = "v2", decode_options: dict | None = None):
    """(sampler, facts). The sampler draws n candidates of one section from the weights in ``folder``; the local
    inference must pass the trainer's parity file first (``music_v2.models``)."""
    import hashlib
    import json
    from pathlib import Path
    from gdmaker.learned import assemble_v2, music_v2
    folder = Path(folder)
    stage1, stage2 = music_v2.models(folder)

    def sampler(cond, yq0, n_steps, n, rng):
        got = assemble_v2.generate(stage1, stage2, cond, yq0, n_steps, n=n, rng=rng, top_p=1.0,
                                   decode_mode=decode_mode, decode_options=decode_options, verify_layouts=False)
        return got["candidates"]

    facts = {"folder": folder.as_posix(), "parity": "passed", "stage1_top_p": 1.0,
             "decode_mode": decode_mode, "decode_options": decode_options,
             "weights_sha256": [hashlib.sha256((folder / f"stage{i}_weights.npz").read_bytes()).hexdigest()
                                for i in (1, 2)]}
    metrics = folder / "metrics.json"
    if metrics.is_file():
        facts["run"] = json.loads(metrics.read_text(encoding="utf-8")).get("run")
    return sampler, facts


# ---------------------------------------------------------------- one section
EMPTY = {"rects": [], "objects": []}


def build_piece(layout: dict, mode: str, a: float, b: float, c0: float, enter: str = "cube",
                leave: str = "cube") -> dict | None:
    """One section's objects in level coordinates for the stretch [a, b) whose content may start at c0.

    ``enter`` / ``leave``: the rest state before and after (a ship section between two ship sections of the same
    plan segment is entered and left as a ship lying on the corridor's floor; everything else as a cube). An
    empty ``layout`` gives the flat stretch used when no candidate passes: only the portals of the join.
    None: the stretch has no room for content beside its exit portals."""
    empty = not layout["rects"] and not layout["objects"]
    start = c0 + (COLUMN if mode == "ship" and enter == "cube" else 0.0)  # content starts after the ship portal
    rects, objects, left_out = clip_content(layout, a, start, b - RESERVE)
    gravity, mini = resets_needed(objects)
    columns = [GRAVITY_NORMAL] * gravity + [SIZE_NORMAL] * mini + [CUBE_PORTAL] * (mode == "ship" and leave == "cube")
    c1 = b - RESERVE - COLUMN * len(columns)
    if empty:
        c1 = max(c1, start)
    elif c1 - start < MIN_CONTENT:
        return None
    elif columns:                                              # cut again, to the room the exit portals leave
        rects, objects, left_out = clip_content(layout, a, start, c1)
    blocks = tile_rects(rects)
    top = CORRIDOR_TOP if mode == "ship" else max([0.0] + [r[3] for r in rects] + [o.y for o in objects]) + 90.0
    portals = [LevelObject(SHIP_PORTAL, c0 + COLUMN / 2, SHIP_PORTAL_Y)] if mode == "ship" and enter == "cube" else []
    for i, oid in enumerate(columns):
        portals += stack(oid, c1 + COLUMN / 2 + COLUMN * i, top)
    # the player is clear of the content (and of the last portal's box) from here on
    clear = (c1 + COLUMN * len(columns) + BLOCK) if columns else c1 + BLOCK / 2
    cats = Counter(taxonomy.category(o.id) for o in objects)
    return {"objects": blocks + objects + portals, "rects": rects, "content": (start, c1), "x_cut": c1,
            "x_clear": clear, "left_out": dict(left_out), "exit_portals": columns, "empty": empty,
            "n_content": len(rects) + len(objects),
            "ship_portal_x": c0 + COLUMN / 2 if portals and portals[0].id == SHIP_PORTAL else None,
            "counts": {"solid_rectangles": len(rects), "solid_blocks": len(blocks),
                       "solid_area_blocks": round(sum((r[2] - r[0]) * (r[3] - r[1]) for r in rects) / 900.0, 1),
                       "hazards": cats.get("hazard", 0), "orbs": cats.get("orb", 0), "pads": cats.get("pad", 0),
                       "other_pins": sum(n for c, n in cats.items() if c not in ("hazard", "orb", "pad"))}}


def _check(piece: dict, mode: str, speed: str, frame: float, b: float, enter: str, leave: str, limits, time_limit):
    """check_piece for a piece given in level coordinates; ``frame`` = level x minus the piece's own x."""
    local = [replace(o, x=o.x - frame) for o in piece["objects"]]
    return check_piece(local, mode, speed, piece["x_cut"] - frame, piece["x_clear"] - frame,
                       max(piece["x_clear"], b - LEAD) - frame, max(piece["x_clear"], b) + SPILL_MAX - frame,
                       enter, leave, limits, time_limit,
                       rects=[(x0 - frame, y0, x1 - frame, y1) for x0, y0, x1, y1 in piece["rects"]],
                       span=(piece["content"][0] - frame, piece["content"][1] - frame))


# ---------------------------------------------------------------- the song
def generate_song(tl, plan, folder=None, band: str = "hard", speed: str = "1x", seed: int = 0,
                  candidates_per_section: int = 4, max_seconds: float | None = None, lead_in_s: float = 2.0,
                  validate_band: str = "sm", time_limit: float = 20.0, whole_level_time_limit: float = 900.0,
                  repair_rounds: int = 2, sampler=None, model_facts: dict | None = None,
                  decode_options: dict | None = None, progress=None) -> dict:
    """A level for the whole plan. ``band`` is the difficulty the model is asked for (contract_v2.BANDS);
    ``validate_band`` the playability band the level is judged with (configs/playability_<band>.json), whose
    limits for a single stretch also decide which candidates may be chosen. ``sampler(cond, yq0, n_steps, n,
    rng)`` replaces the model (tests); else ``folder`` holds the weights. ``repair_rounds``: how often a section
    in which the whole-level check finds a fault may be replaced by a flat stretch (counted like any other).

    Returns {"level", "playable", "report" (the validator's), "stitched" (inputs), "extra" (what the validator
    was told to accept beyond the allow-list), "log" (``s7_direct_log``: every section, every candidate, the
    joins, the counts, ``fallback_bridges``)}."""
    import re
    from gdmaker import boundaries, metrics
    from gdmaker.ir.checks import UNSUPPORTED_GAMEPLAY_KEYS
    from gdmaker.learned import assemble_v2, music_v2
    from gdmaker.validate import validate_quick
    if band not in C.BANDS or speed not in C.SPEEDS:
        raise ValueError(f"band {band!r} or speed {speed!r} is not in the model's contract")
    if sampler is None:
        sampler, model_facts = model_sampler(folder, decode_options=decode_options)
    limits = boundaries.load(validate_band)
    v = taxonomy.UNITS_PER_SECOND[speed]
    x_first = start_x(speed)
    reqs = [r for r in music_v2.requests(tl, plan, band, speed) if max_seconds is None or r["start"] < max_seconds]
    ship_next = [i + 1 < len(reqs) and r["mode"] == "ship" and reqs[i + 1]["mode"] == "ship"
                 and reqs[i + 1]["segment"] == r["segment"] for i, r in enumerate(reqs)]
    pieces: list[dict] = []            # the chosen piece of every section, in order
    stitched: list[bool] = []
    stand = x_first                    # level x where the player is known to rest
    sections, modes = [], ["cube"]
    tried = passed = fair = active = 0

    def so_far(extra=()):
        return [o for p in pieces for o in p["objects"]] + list(extra)

    for k, r in enumerate(reqs):
        mode = r["mode"]
        enter = "ship" if k and ship_next[k - 1] else "cube"
        leave = "ship" if ship_next[k] else "cube"
        a, b = v * r["start"], v * (r["end"] if max_seconds is None else min(r["end"], max_seconds))
        c0 = max(a, stand + LEAD, v * lead_in_s if k == 0 else 0.0)
        c0 = math.ceil(c0 / BLOCK - 1e-9) * BLOCK              # content starts on a block line
        cond = dict(r["cond"])
        entry = {"index": k, "segment": r["segment"], "mode": mode, "enter": enter, "leave": leave,
                 "t": [round(r["start"], 3), round(r["end"], 3)], "x": [round(a, 1), round(b, 1)],
                 "transition": r["transition"], "steps": r["steps"],
                 "cond": {f: int(cond[f]) for f in C.COND_FIELDS}, "entered_resting_at_x": round(stand, 2),
                 "attempts": [], "chosen": None, "bridge": None}
        frame = stand - x_first                                # piece x = level x - frame
        seconds = (b - a) / v
        ranked: list[tuple] = []

        def accept(piece, res):
            """The piece inside the level built so far, played with every input so far: the join itself."""
            alive, last = run_to_end(_level(so_far(piece["objects"]), speed), stitched + res["inputs"])
            return last[0] if alive and resting(last, speed, leave) and abs(last[0] - res["stand_x"] - frame) < 1e-3 \
                else None

        chosen = None
        room = b - RESERVE - c0 - (COLUMN if mode == "ship" and enter == "cube" else 0.0) >= MIN_CONTENT
        if not room:
            entry["bridge"] = "no room for content after the previous landing"
        for attempt, n in enumerate((candidates_per_section, candidates_per_section + 2) if room else ()):
            if progress:
                progress(k + 1, len(reqs), f"s7 section {k + 1}/{len(reqs)} ({mode}), attempt {attempt + 1}")
            rng = np.random.default_rng([int(seed), k, attempt])
            rows = []
            for j, cand in enumerate(sampler(cond, r["yq"], r["steps"], n, rng)):
                piece = build_piece(cand["layout"], mode, a, b, c0, enter, leave)
                tried += 1
                if piece is None:
                    rows.append({"pass": False, "why": "no room for content beside its exit portals"})
                    continue
                res = _check(piece, mode, speed, frame, b, enter, leave, limits, time_limit)
                row = {k2: v2 for k2, v2 in res.items() if k2 != "inputs"}
                row.update(piece["counts"], left_out=piece["left_out"], exit_portals=piece["exit_portals"])
                if not piece["n_content"]:
                    row["note"] = "nothing of this candidate lies inside the stretch"
                if res["pass"]:
                    passed += 1
                    row["active"] = is_active(mode, res)
                    row["stand_x"] = round(res["stand_x"] + frame, 2)
                    fair += res["fair"]
                    active += res["fair"] and row["active"]
                    if res["fair"]:
                        key = (row["active"],) + assemble_v2._score(res, cond, seconds)[1:]
                        ranked.append((key, attempt, j, piece, res, row))
                rows.append(row)
            entry["attempts"].append({"candidates": n, "rows": rows})
            for item in sorted(ranked, key=lambda q: q[0], reverse=True):
                got = accept(item[3], item[4])
                if got is not None:
                    chosen = item + (got,)
                    break
                item[5]["pass"], item[5]["why"] = False, "does not replay inside the level built so far"
            ranked = [q for q in ranked if q[5]["pass"]]
            if chosen is not None:
                break
        if chosen is None:
            # the flat stretch: only the portals of the join, checked like any candidate
            entry["bridge"] = entry["bridge"] or "no candidate passed the simulator and the band's limits in two attempts"
            piece = build_piece(EMPTY, mode, a, b, c0, enter, leave)
            res = _check(piece, mode, speed, frame, b, enter, leave, None, time_limit)
            got = accept(piece, res) if res["pass"] else None
            if got is None:
                raise RuntimeError(f"section {k}: even the flat stretch does not join ({res.get('why')})")
            chosen = (None, None, None, piece, res, None, got)
        _key, attempt, j, piece, res, _row, got = chosen
        entry["chosen"] = {"attempt": attempt, "candidate": j, "content_x": [round(z, 1) for z in piece["content"]],
                           "ship_portal_x": piece["ship_portal_x"],
                           "exit_portals": piece["exit_portals"],
                           "exit_portals_x": [round(piece["x_cut"] + COLUMN / 2 + COLUMN * i, 1)
                                              for i in range(len(piece["exit_portals"]))],
                           "rests_at_x": round(got, 2), "ticks": [len(stitched), len(stitched) + len(res["inputs"])]}
        pieces.append(piece)
        stitched += res["inputs"]
        stand = got
        if mode == "ship":
            modes += ["ship"] * (enter == "cube") + ["cube"] * (leave == "cube")
        sections.append(entry)

    # ---- the whole level
    def whole():
        level = _level(so_far(), speed)
        used = Counter(o.id for o in level.objects)
        extra_ids = frozenset(i for i in used if not taxonomy.is_allowed(i))
        extra_keys = frozenset(k2 for o in level.objects for k2, _ in o.extra) & UNSUPPORTED_GAMEPLAY_KEYS
        report = validate_quick(level, band=validate_band, expected_route=None, time_limit=whole_level_time_limit,
                                extra_ids=extra_ids, extra_keys=extra_keys)
        return level, report, extra_ids, extra_keys

    repairs = []
    for round_ in range(repair_rounds + 1):
        if progress:
            progress(len(reqs), len(reqs), "checking the whole level" + (f" (repair {round_})" if round_ else ""))
        if not so_far():
            level, report, extra_ids, extra_keys = _level([], speed), None, frozenset(), frozenset()
            break
        level, report, extra_ids, extra_keys = whole()
        if report.playable or round_ == repair_rounds:
            break
        # where are the faults? every band violation names its x; a death has one. All sections named in this
        # round are laid flat together (a whole song had seven such places; one a round would never end), then
        # the level is checked again: a changed path can show a new one. Without an x nothing can be repaired
        places = []
        for text in report.violations:
            m = re.search(r" at x=(-?\d+)", text)
            if m:
                places.append((float(m.group(1)), text))
        if not places and report.death is not None:
            places.append((float(report.death.x), (report.reasons or ["?"])[0]))
        hit = {}
        for where, reason in places:
            k = next((e["index"] for e in sections if not pieces[e["index"]]["empty"]
                      and e["chosen"]["content_x"][0] - BLOCK <= where <= e["chosen"]["rests_at_x"] + BLOCK), None)
            if k is not None and k not in hit:
                hit[k] = (where, reason)
        if not hit:
            break
        for k, (where, reason) in sorted(hit.items()):
            e, old = sections[k], pieces[k]
            a, b = e["x"]
            c0 = old["content"][0] - (COLUMN if old["ship_portal_x"] is not None else 0.0)
            piece = build_piece(EMPTY, e["mode"], a, b, c0, e["enter"], e["leave"])
            t0, t1 = e["chosen"]["ticks"]
            pieces[k] = piece
            stitched[t0:t1] = [False] * (t1 - t0)
            e["bridge"] = f"whole-level check: {reason}"
            e["chosen"].update(attempt=None, candidate=None, content_x=[round(z, 1) for z in piece["content"]],
                               exit_portals=piece["exit_portals"],
                               exit_portals_x=[round(piece["x_cut"] + COLUMN / 2 + COLUMN * i, 1)
                                               for i in range(len(piece["exit_portals"]))])
            repairs.append({"section": k, "x": where, "reason": reason, "round": round_ + 1})

    alive, last = run_to_end(level, stitched) if level.objects else (True, None)
    route_modes = [] if report is None else [m for i, (m, _u, _s) in enumerate(report.route)
                                             if i == 0 or m != report.route[i - 1][0]]
    modes_ok = report is not None and report.verdict == "pass" and route_modes == modes
    bridges = sum(1 for p in pieces if p["empty"])
    generated = len(pieces) - bridges
    with_content = sum(1 for p in pieces if p["n_content"])
    playable = bool(report is not None and report.playable and modes_ok and with_content > 0)
    cats = Counter(taxonomy.category(o.id) for o in level.objects)
    used = Counter(o.id for o in level.objects)
    allow = taxonomy.allowlist()
    structure = metrics.summary(level) if level.objects else {}

    def row_of(e):
        c = e["chosen"]
        return None if c["attempt"] is None else e["attempts"][c["attempt"]]["rows"][c["candidate"]]

    log = {"model": model_facts, "band": band, "speed": speed, "seed": int(seed), "validate_band": validate_band,
           "candidates_per_section": candidates_per_section, "sections": sections,
           "sections_total": len(sections), "sections_generated": generated, "fallback_bridges": bridges,
           "sections_with_model_content": with_content,
           "repairs": repairs,
           "candidates_tried": tried,
           "candidate_pass_rate": round(passed / tried, 3) if tried else None,
           "candidate_fair_pass_rate": round(fair / tried, 3) if tried else None,
           "candidate_active_pass_rate": round(active / tried, 3) if tried else None,
           "chosen_active": sum(1 for e in sections if row_of(e) and row_of(e)["active"]),
           "objects": {"total": len(level.objects), "solid_blocks": cats.get("solid", 0),
                       "hazards": cats.get("hazard", 0), "orbs": cats.get("orb", 0), "pads": cats.get("pad", 0),
                       "portals": sum(n for c, n in cats.items() if c.startswith("portal") or c == "speed"),
                       "join_portal_columns": sum(len(p["exit_portals"]) + (p["ship_portal_x"] is not None)
                                                  for p in pieces),
                       "portals_per_s": structure.get("portals_per_s"),
                       "orbs_pads_per_s": structure.get("orbs_pads_per_s"),
                       "mode_changes": structure.get("mode_changes"),
                       "largest_block_scale": max([max(scales(o)) for o in level.objects
                                                   if taxonomy.category(o.id) == "solid"], default=None)},
           "stitched_inputs": {"ticks": len(stitched), "alive_to_the_end": alive,
                               "end_x": round(last[0], 1) if last else None},
           "modes_planned": modes, "modes_played": route_modes, "modes_as_planned": modes_ok,
           "validator": report.summary() if report is not None else "not run: the level has no objects",
           # what the level uses that no in-game check has confirmed for the simulator (CLAUDE.md)
           "pending_object_classes": sorted(i for i in used
                                            if i not in allow or not allow[i].parity.startswith("playtest-ok")),
           "accepted_beyond_allowlist": {"ids": sorted(extra_ids), "keys": sorted(extra_keys)},
           "playable": playable,
           "note": ("Playable means: the validator's whole-level search passed with the band's limits, the modes "
                    "came in the planned order and at least one section holds something the model drew. It is "
                    "a simulator verdict; nothing here was played in the game.")}
    return {"level": level, "playable": playable, "report": report, "stitched": stitched,
            "extra": {"extra_ids": extra_ids, "extra_keys": extra_keys}, "log": log}
