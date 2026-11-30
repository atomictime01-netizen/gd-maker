"""Sections of real levels for the learned generator (M5 redesign, docs/M5_REDESIGN.md, step 1).

A *section* is a stretch of a level in one game mode, speed, size, gravity and dual state, at most
MAX_SECTION_S seconds of travel long. Unlike the piece cutter (gdmaker.data.chunks), a level is not thrown away
because one part of it can't be handled: each section is judged on its own.

This module answers three questions about a level:

1. **Which sections are eligible?** A section is dropped when it is in dual mode, when a trigger that changes
   the rules sits in it, when it has slopes, or when it has objects the simulator can't follow (rotate, follow,
   scale, area, keyframe). Objects driven only by move and toggle triggers are *settled* first (below).
2. **Where do moved objects end up?** gd-levelgen's trigger engine gives, for any moment, whether a group is
   switched on and how far it has moved. The player's x depends only on time and speed changes, never on
   button presses [REPORTED gd-levelgen sim/triggers.py docstring], so for each moved object we can find the
   moment the player is level with it and look at the object 0.75 s before and after. Same place and same
   on/off state throughout = *settled* (static there, or absent). Otherwise it moves while the player is near
   and the sections it touches are dropped.
3. **What does a section look like on the collision grid?** Half-block cells (15 units): solid where blocks
   cover at least half the cell; hazards as points on the 15-unit grid with their class; pads, orbs and
   portals as points on a 7.5-unit grid. Also how many tokens a column-by-column description would take.

[ASSUMPTION, as in extract.time_map: the player passes every portal in x order. Gravity changes from blue pads
and orbs are not tracked here; only portals are.]
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from gdmaker.data.filters import COLLIDABLE, GAMEPLAY_TRIGGERS
from gdmaker.ir import taxonomy
from gdmaker.ir.model import LevelIR, LevelObject

CELL = 15.0
MAP_ROWS = 40                 # 600 units = 20 blocks above the ground are drawn; higher objects are counted, not drawn
MAX_SECTION_S = 8.0           # about 16 beats at 120 BPM
NEAR_S = 0.75                 # a moved object must be still this long before and after the player is level with it
LEVEL_Y_OFFSET = 90.0         # world y = level y + 90 [VERIFIED gd-levelgen sim/level.py:35, as in gdmaker.sim]
ON_DEATH_TRIGGER = 1812       # only fires when the player dies: no reason to drop a section of a clean run
RULE_TRIGGERS = GAMEPLAY_TRIGGERS - {ON_DEATH_TRIGGER}
INTERNAL_SPEED = {"0.5x": 0.7, "1x": 0.9, "2x": 1.1, "3x": 1.3, "4x": 1.6}   # gd-levelgen m_playerSpeed values
DUAL_ON, DUAL_OFF, MINI, NORMAL_SIZE = 286, 287, 101, 99
GRAVITY_NORMAL, GRAVITY_INVERSE, GRAVITY_TOGGLE = 10, 11, 2926
FILL_SOLID = 64               # a 15 x 15 solid, used to redraw solid cells [VERIFIED object table: 15 x 15]


@dataclass
class Section:
    x0: float
    x1: float
    mode: str
    speed: str
    mini: bool
    upside_down: bool
    dual: bool
    reasons: list[str] = field(default_factory=list)          # why it is not eligible when moved objects are settled
    reasons_static: list[str] = field(default_factory=list)   # ... when any moved object disqualifies it

    @property
    def seconds(self) -> float:
        return (self.x1 - self.x0) / taxonomy.UNITS_PER_SECOND[self.speed]


def cut_sections(level: LevelIR) -> list[Section]:
    """Split a level at every change of mode, speed, size, gravity or dual, then into pieces of at most 8 s."""
    s = level.settings
    mode, speed, mini, up, dual = s.start_mode, s.start_speed, s.start_mini, s.start_upside_down, s.start_dual
    end = level.length_x
    marks = [(0.0, mode, speed, mini, up, dual)]
    for o in sorted(level.objects, key=lambda o: o.x):
        if "121" in o.extra_dict() and o.extra_dict()["121"] == "1":
            continue
        m, sp = taxonomy.portal_mode(o.id), taxonomy.portal_speed(o.id)
        new = (m or mode, sp or speed,
               True if o.id == MINI else False if o.id == NORMAL_SIZE else mini,
               False if o.id == GRAVITY_NORMAL else True if o.id == GRAVITY_INVERSE else (not up) if o.id == GRAVITY_TOGGLE else up,
               True if o.id == DUAL_ON else False if o.id == DUAL_OFF else dual)
        if new != (mode, speed, mini, up, dual) and o.x > marks[-1][0]:
            mode, speed, mini, up, dual = new
            marks.append((o.x,) + new)
        else:
            mode, speed, mini, up, dual = new
            if o.x <= marks[-1][0]:
                marks[-1] = (marks[-1][0],) + new
    out = []
    for (x0, *state), nxt in zip(marks, marks[1:] + [(end,)]):
        x1 = nxt[0]
        step = MAX_SECTION_S * taxonomy.UNITS_PER_SECOND[state[1]]
        n = max(1, int(np.ceil((x1 - x0) / step))) if x1 > x0 else 0
        for k in range(n):
            out.append(Section(x0 + (x1 - x0) * k / n, x0 + (x1 - x0) * (k + 1) / n, *state))
    return out


@dataclass
class Settled:
    obj: object               # the simulator's PhysObject
    state: str                # "static" (never moved by the engine), "settled", "absent" or "moving"
    dx: float = 0.0
    dy: float = 0.0
    x_lo: float = 0.0         # x range it occupies while the player is near (for "moving")
    x_hi: float = 0.0


def speed_log_of(level: LevelIR, built, x_step) -> tuple:
    """The (tick, x, x per step) breaks the trigger engine needs, from the start speed and the speed portals."""
    from gdmaker import sim
    collide = sim._gdgen()[0]
    x = collide.Simulator(built).initial_state().x
    speed = level.settings.start_speed
    log = [(0, x, x_step(INTERNAL_SPEED[speed]))]
    for o in sorted(level.objects, key=lambda o: o.x):
        sp = taxonomy.portal_speed(o.id)
        if sp is None or sp == speed or o.x <= log[-1][1] or o.extra_dict().get("121") == "1":
            continue
        tick = log[-1][0] + int(round((o.x - log[-1][1]) / log[-1][2]))
        log.append((tick, o.x, x_step(INTERNAL_SPEED[sp])))
        speed = sp
    return tuple(log)


def settle(built, timeline, near_s: float = NEAR_S, tolerance: float = 0.0) -> list[Settled]:
    """Where every collidable object of the simulator's level is when the player is level with it.

    ``tolerance``: an object that shifts by no more than this many units (in x and in y) during the window still
    counts as settled, at the middle of its range. Objects that stay above the drawn height the whole time are
    marked "absent": they are outside the collision map either way.
    """
    engine = built.engine
    driven = engine.driven_groups if engine else set()
    out = []
    for o in built.objects:
        groups = [g for g in o.groups if g in driven] if o.dynamic else []
        if not groups:
            out.append(Settled(o, "static", x_lo=o.x0, x_hi=o.x1))
            continue

        def at(tick: int) -> tuple[bool, float, float]:
            on = all(timeline.group_enabled(g, tick) for g in groups)
            dx = dy = 0.0
            for g in groups:
                ox, oy = timeline.group_offset(g, tick)
                dx, dy = dx + ox, dy + oy
            return on, round(dx, 1), round(dy, 1)

        tick = timeline.tick_at(o.x)
        for _ in range(4):                                   # the object's own x may depend on the moment
            tick = timeline.tick_at(o.x + at(tick)[1])
        span = int(near_s * 240)
        seen = [at(max(0, tick + k * span // 6)) for k in range(-6, 7)]
        xs = [o.x + s[1] for s in seen]
        dxs, dys = [s[1] for s in seen], [s[2] for s in seen]
        if all(o.y0 + dy - LEVEL_Y_OFFSET >= MAP_ROWS * CELL for dy in dys):
            out.append(Settled(o, "absent", x_lo=o.x0, x_hi=o.x1))                 # never comes down into the map
        elif len({s[0] for s in seen}) == 1 and max(dxs) - min(dxs) <= tolerance and max(dys) - min(dys) <= tolerance:
            on = seen[0][0]
            dx, dy = (max(dxs) + min(dxs)) / 2.0, (max(dys) + min(dys)) / 2.0
            out.append(Settled(o, "settled" if on else "absent", dx, dy, o.x0 + dx, o.x1 + dx))
        else:
            out.append(Settled(o, "moving", x_lo=min(xs) - (o.x - o.x0), x_hi=max(xs) + (o.x1 - o.x)))
    return out


def judge_sections(level: LevelIR, sections: list[Section], built, settled: list[Settled],
                   unsimulated_groups: set[int]) -> None:
    """Fill ``reasons`` and ``reasons_static`` of every section."""
    slopes, unsim, rules = [], [], []
    for o in level.objects:
        extra = o.extra_dict()
        if o.id in RULE_TRIGGERS:
            rules.append(o.x)
        if extra.get("121") == "1" or taxonomy.category(o.id) not in COLLIDABLE:
            continue
        if taxonomy.category(o.id) == "slope":
            slopes.append(o.x)
        groups = {int(g) for g in extra.get("57", "").split(".") if g.isdigit()}
        if groups & unsimulated_groups:
            unsim.append(o.x)
    moving = [(s.x_lo, s.x_hi) for s in settled if s.state == "moving"]
    moved_any = [(s.obj.x0, s.obj.x1) for s in settled if s.state != "static"]
    for sec in sections:
        def inside(points):
            return any(sec.x0 <= x < sec.x1 for x in points)

        def overlaps(spans):
            return any(lo < sec.x1 and hi > sec.x0 for lo, hi in spans)

        base = []
        if sec.dual:
            base.append("dual")
        if inside(rules):
            base.append("rule-changing trigger")
        if inside(slopes):
            base.append("slope")
        if inside(unsim):
            base.append("object under rotate/follow/scale/area/keyframe")
        sec.reasons = base + (["object moving while the player is near"] if overlaps(moving) else [])
        sec.reasons_static = base + (["moved object"] if overlaps(moved_any) else [])


@dataclass
class CollisionMap:
    solid: np.ndarray                         # [columns, MAP_ROWS] bool
    hazards: list[tuple[int, int, int, int]]  # (object id, column, row index on the 15-unit grid, rotation)
    specials: list[tuple[int, int, int]]      # (object id, x and y on the 7.5-unit grid)
    above: int = 0                            # objects above the drawn height (not drawn)

    def tokens(self) -> tuple[int, int]:
        """(tokens column by column, tokens when a repeated column costs one token). Per column: 2 per solid
        run (start row, length), 2 per hazard (class, row), 2 per special, 1 to end the column."""
        haz: dict[int, int] = {}
        for _oid, c, _r, _rot in self.hazards:
            haz[c] = haz.get(c, 0) + 1
        spc: dict[int, int] = {}
        for _oid, gx, _gy in self.specials:
            spc[gx // 2] = spc.get(gx // 2, 0) + 1
        plain = merged = 0
        prev = None
        for c in range(self.solid.shape[0]):
            col = self.solid[c]
            runs = int(col[0]) + int(np.count_nonzero(col[1:] & ~col[:-1]))
            n = 2 * runs + 2 * haz.get(c, 0) + 2 * spc.get(c, 0) + 1
            plain += n
            key = (col.tobytes(), haz.get(c, 0), spc.get(c, 0))
            merged += 1 if key == prev and not haz.get(c) and not spc.get(c) else n
            prev = key
        return plain, merged


def collision_map(sec: Section, settled: list[Settled]) -> CollisionMap:
    c0 = int(np.floor(sec.x0 / CELL))
    cols = max(1, int(np.ceil(sec.x1 / CELL)) - c0)
    cover = np.zeros((cols, MAP_ROWS), np.float32)
    hazards, specials, above = [], [], 0
    for s in settled:
        if s.state not in ("static", "settled"):
            continue
        o = s.obj
        x0, x1 = o.x0 + s.dx, o.x1 + s.dx
        if x1 <= sec.x0 or x0 >= sec.x1:
            continue
        y0, y1 = o.y0 + s.dy - LEVEL_Y_OFFSET, o.y1 + s.dy - LEVEL_Y_OFFSET
        xc, yc = o.x + s.dx, o.y + s.dy - LEVEL_Y_OFFSET
        if o.category == "solid":
            if y0 >= MAP_ROWS * CELL:
                above += 1
                continue
            ca, cb = max(0, int(np.floor(x0 / CELL)) - c0), min(cols, int(np.ceil(x1 / CELL)) - c0)
            ra, rb = max(0, int(np.floor(y0 / CELL))), min(MAP_ROWS, int(np.ceil(y1 / CELL)))
            for c in range(ca, cb):
                wx = min(x1, (c0 + c + 1) * CELL) - max(x0, (c0 + c) * CELL)
                for r in range(ra, rb):
                    wy = min(y1, (r + 1) * CELL) - max(y0, r * CELL)
                    if wx > 0 and wy > 0:
                        cover[c, r] += wx * wy / (CELL * CELL)
        elif not (sec.x0 <= xc < sec.x1):
            continue
        elif o.category == "hazard":
            if yc >= MAP_ROWS * CELL:
                above += 1
            else:
                hazards.append((o.id, int(round(xc / CELL)) - c0, int(round(yc / CELL)), int(round(o.rotation / 90.0)) % 4))
        elif o.category != "slope":
            specials.append((o.id, int(round(xc / 7.5)) - 2 * c0, int(round(yc / 7.5))))
    return CollisionMap(cover >= 0.5, hazards, specials, above)


def redraw(level: LevelIR, built, settled: list[Settled]) -> LevelIR:
    """The whole level drawn back from collision maps: solids as 15-unit cells, hazards on the 15-unit grid,
    pads, orbs and portals on the 7.5-unit grid, no triggers, nothing that moves. Slopes are kept as they are
    (their sections are not eligible anyway). Used to test whether the grid changes how a level plays."""
    whole = Section(0.0, max(level.length_x, 1.0) + 60.0, level.settings.start_mode, level.settings.start_speed,
                    level.settings.start_mini, level.settings.start_upside_down, level.settings.start_dual)
    cm = collision_map(whole, settled)
    objs: list[LevelObject] = []
    for c, r in zip(*np.nonzero(cm.solid)):
        objs.append(LevelObject(FILL_SOLID, float(c) * CELL + CELL / 2, float(r) * CELL + CELL / 2))
    for oid, c, r, rot in cm.hazards:
        objs.append(LevelObject(oid, c * CELL, r * CELL, rot * 90.0))
    source = level.objects
    for s in settled:
        o = s.obj
        if s.state not in ("static", "settled") or o.category in ("solid", "hazard"):
            continue
        raw = source[o.source]
        if o.category == "slope":
            objs.append(LevelObject(raw.id, raw.x + s.dx, raw.y + s.dy, raw.rotation, raw.flip_x, raw.flip_y))
            continue
        keep = tuple((k, v) for k, v in raw.extra if k not in ("57", "121"))
        objs.append(LevelObject(raw.id, round((raw.x + s.dx) / 7.5) * 7.5, round((raw.y + s.dy) / 7.5) * 7.5,
                                raw.rotation, raw.flip_x, raw.flip_y, keep))
    objs.sort(key=lambda o: (o.x, o.y, o.id))
    return LevelIR(settings=level.settings, objects=objs, header_extra=level.header_extra)


# ---- one section on its own (step 1b) ---------------------------------------------------------------------------

PLAYER_HALF = 15.0            # half the height of a normal-size player hitbox (30 units)
SPAWN_OFFSET = 105.0          # world y of a cube standing on the ground [VERIFIED gd-levelgen collide.py:165]


def sub_level(level: LevelIR, sec: Section, settled: list[Settled], grid: bool = False,
              exact_hazards: bool = False, tail: float = 60.0) -> LevelIR:
    """The section as a level of its own: objects at their settled places, nothing that moves, no triggers,
    shifted so that the section starts at x = 0, with the section's mode, speed, size and gravity as start state.

    ``grid=True`` draws it back from its collision map instead (solids as 15-unit cells, hazards on the
    15-unit grid unless ``exact_hazards``, pads/orbs/portals on the 7.5-unit grid).
    """
    from dataclasses import replace
    keep = [s for s in settled if s.state in ("static", "settled")
            and s.obj.x1 + s.dx > sec.x0 - 1.0 and s.obj.x0 + s.dx < sec.x1 + tail]
    objs: list[LevelObject] = []
    if grid:
        wide = Section(sec.x0, sec.x1 + tail, sec.mode, sec.speed, sec.mini, sec.upside_down, sec.dual)
        cm = collision_map(wide, keep)
        c0 = int(np.floor(sec.x0 / CELL))
        for c, r in zip(*np.nonzero(cm.solid)):
            objs.append(LevelObject(FILL_SOLID, (c0 + int(c)) * CELL + CELL / 2 - sec.x0, int(r) * CELL + CELL / 2))
        if not exact_hazards:
            for oid, c, r, rot in cm.hazards:
                objs.append(LevelObject(oid, (c0 + c) * CELL - sec.x0, r * CELL, rot * 90.0))
    for s in keep:
        o = s.obj
        if grid and (o.category == "solid" or (o.category == "hazard" and not exact_hazards)):
            continue
        raw = level.objects[o.source]
        x, y = raw.x + s.dx, raw.y + s.dy
        if grid and o.category != "hazard":
            x, y = round(x / 7.5) * 7.5, round(y / 7.5) * 7.5
        extra = tuple((k, v) for k, v in raw.extra if k not in ("57", "121"))
        objs.append(LevelObject(raw.id, x - sec.x0, y, raw.rotation, raw.flip_x, raw.flip_y, extra))
    objs.sort(key=lambda o: (o.x, o.y, o.id))
    settings = replace(level.settings, start_mode=sec.mode, start_speed=sec.speed, start_mini=sec.mini,
                       start_upside_down=sec.upside_down, start_dual=False)
    return LevelIR(settings=settings, objects=objs, header_extra=level.header_extra)


def spawn_heights(level: LevelIR, sec: Section, settled: list[Settled], limit: int = 5) -> list[float]:
    """World heights at which the player may enter the section, most likely first.

    We don't know the player's height where a section starts, so a few are tried: the height of the portal that
    starts the section (the player passes through it), then every floor in the first block of the section that
    has room for the player above it (below it when gravity is flipped), then the ground.
    """
    out: list[float] = []
    for o in level.objects:
        if abs(o.x - sec.x0) < 1.0 and taxonomy.category(o.id).startswith(("portal", "speed")):
            out.append(o.y + LEVEL_Y_OFFSET)
    near = [(s.obj.y0 + s.dy, s.obj.y1 + s.dy) for s in settled
            if s.state in ("static", "settled") and s.obj.category == "solid"
            and s.obj.x0 + s.dx < sec.x0 + 30.0 and s.obj.x1 + s.dx > sec.x0]
    half = PLAYER_HALF * (0.6 if sec.mini else 1.0)
    edges = sorted({(y0 if sec.upside_down else y1) for y0, y1 in near})
    for edge in edges:
        lo, hi = (edge - 2 * half, edge) if sec.upside_down else (edge, edge + 2 * half)
        if not any(y0 < hi - 0.5 and y1 > lo + 0.5 for y0, y1 in near):
            out.append(edge - half if sec.upside_down else edge + half)
    out.append(SPAWN_OFFSET)
    seen, uniq = set(), []
    for y in out:
        if round(y) not in seen:
            seen.add(round(y))
            uniq.append(y)
    return uniq[:limit]


# ---- exact rectangles instead of the cell grid (step 1c) ------------------------------------------------------

def merge_rectangles(boxes: list[tuple[float, float, float, float]]) -> list[tuple[float, float, float, float]]:
    """The union of axis-aligned boxes (x0, y0, x1, y1) as a short list of rectangles that do not overlap.

    The edges of all boxes cut the plane into a coarse grid; every cell of it is either wholly inside the union
    or wholly outside. Going left to right, vertical runs of filled cells that continue unchanged into the next
    column are merged into one rectangle. The result covers exactly the same area as the input.
    """
    if not boxes:
        return []
    xs = sorted({b[0] for b in boxes} | {b[2] for b in boxes})
    ys = sorted({b[1] for b in boxes} | {b[3] for b in boxes})
    xi, yi = {x: i for i, x in enumerate(xs)}, {y: i for i, y in enumerate(ys)}
    filled = np.zeros((len(xs) - 1, len(ys) - 1), bool)
    for x0, y0, x1, y1 in boxes:
        filled[xi[x0]:xi[x1], yi[y0]:yi[y1]] = True
    out, open_runs = [], {}
    for i in range(len(xs) - 1):
        col = filled[i]
        runs, start = set(), None
        for j in range(len(col) + 1):
            on = j < len(col) and col[j]
            if on and start is None:
                start = j
            elif not on and start is not None:
                runs.add((ys[start], ys[j]))
                start = None
        for run in [r for r in open_runs if r not in runs]:
            out.append((open_runs.pop(run), run[0], xs[i], run[1]))
        for run in runs:
            open_runs.setdefault(run, xs[i])
    for run, x_start in open_runs.items():
        out.append((x_start, run[0], xs[-1], run[1]))
    return sorted(out)


QUANTUM = 0.5                 # rounding step of the stored layout, in units [VERIFIED M5_REDESIGN section 15]
TAIL = 60.0                   # objects up to this far past the section's end are kept, so the exit can be played
SCALE_KEYS = ("32", "128", "129")          # scale, scale x, scale y: they change an object's hitbox
SCALE_STEP = 0.05
# The other object keys the simulator reads [VERIFIED gd-levelgen sim/level.py make_phys_object]: multi-activate
# (99), passable (134), free mode of a mode portal (111) and the teleport keys. Colours, layers and the like
# are not stored.
PHYSICS_KEYS = ("99", "134", "111", "51", "54", "345", "346", "347", "348", "349", "350", "351", "352", "353", "354", "443")
HEAD = 30.0                   # ... and objects ending up to this far before its start: the player's hitbox reaches
                              # 15 units back, so the platform it stands on at the start may end just before x = 0


def section_layout(level: LevelIR, sec: Section, settled: list[Settled], quantum: float = QUANTUM,
                   tail: float = TAIL, head: float = HEAD) -> dict:
    """The section the way the dataset stores it and a rectangle-based model writes it.

    - ``rects``: solids as non-overlapping rectangles [x0, y0, x1, y1]: all solid hitboxes rounded to
      ``quantum`` units and merged (merge_rectangles). x counts from the section's start (objects that end
      within ``head`` units before it have a negative x), y is level height (0 = the ground line).
    - ``objects``: hazards, pads, orbs and portals as [id, x, y, rotation, flip_x, flip_y, extra], at the
      nearest ``quantum`` position, rotation in whole degrees. ``extra`` holds only the keys that change
      how the object plays: its scale (rounded to SCALE_STEP) and PHYSICS_KEYS. So everything stored can be
      written as tokens without a second rounding, and what the simulator played is what the tokens say.
    - ``counts``: solids before merging, rectangles, hazards, specials (pads, orbs, portals).
    Everything is static: moved objects are where they are when the player is level with them (settle).
    """
    def q(v: float) -> float:
        return round(v / quantum) * quantum

    keep = [s for s in settled if s.state in ("static", "settled")
            and s.obj.x1 + s.dx > sec.x0 - head and s.obj.x0 + s.dx < sec.x1 + tail]
    boxes, objects, counts = [], [], {"solids": 0, "hazards": 0, "specials": 0}
    for s in keep:
        o = s.obj
        if o.category == "solid":
            x0, x1 = q(o.x0 + s.dx - sec.x0), q(o.x1 + s.dx - sec.x0)
            y0, y1 = q(o.y0 + s.dy - LEVEL_Y_OFFSET), q(o.y1 + s.dy - LEVEL_Y_OFFSET)
            boxes.append((x0, y0, max(x1, x0 + quantum), max(y1, y0 + quantum)))     # never thinner than one step
            counts["solids"] += 1
            continue
        raw = level.objects[o.source]
        extra = []
        for k, v in raw.extra:
            if k in SCALE_KEYS:
                try:
                    extra.append([k, f"{max(SCALE_STEP, round(float(v) / SCALE_STEP) * SCALE_STEP):.2f}"])
                except ValueError:
                    pass
            elif k in PHYSICS_KEYS:
                extra.append([k, v])
        objects.append([raw.id, q(raw.x + s.dx - sec.x0), q(raw.y + s.dy), int(round(raw.rotation)), int(raw.flip_x),
                        int(raw.flip_y), extra])
        counts["hazards" if o.category == "hazard" else "specials"] += 1
    rects = [list(r) for r in merge_rectangles(boxes)]
    objects.sort(key=lambda o: (o[1], o[2], o[0]))
    counts["rectangles"] = len(rects)
    return {"rects": rects, "objects": objects, "counts": counts}


def layout_level(layout: dict, mode: str, speed: str, mini: bool = False, upside_down: bool = False,
                 fix_gravity_bug: bool = False, fix_radius_collision: bool = False) -> LevelIR:
    """A stored section layout as a level of its own. Each rectangle is drawn as one plain block stretched to
    the rectangle's size (scale-x and scale-y keys 128/129, which the simulator applies
    [VERIFIED gd-levelgen sim/level.py:142-144])."""
    from gdmaker.ir.model import LevelSettings
    objs = [LevelObject(int(o[0]), float(o[1]), float(o[2]), float(o[3]), bool(o[4]), bool(o[5]),
                        tuple((k, v) for k, v in o[6])) for o in layout["objects"]]
    for x0, y0, x1, y1 in layout["rects"]:
        objs.append(LevelObject(1, (x0 + x1) / 2.0, (y0 + y1) / 2.0,
                                extra=(("128", f"{(x1 - x0) / 30.0:.6f}"), ("129", f"{(y1 - y0) / 30.0:.6f}"))))
    objs.sort(key=lambda o: (o.x, o.y, o.id))
    settings = LevelSettings(start_mode=mode, start_speed=speed, start_mini=mini, start_upside_down=upside_down,
                             fix_gravity_bug=fix_gravity_bug, fix_radius_collision=fix_radius_collision)
    return LevelIR(settings=settings, objects=objs)


def sub_level_rect(level: LevelIR, sec: Section, settled: list[Settled], quantum: float = 2.5,
                   tail: float = TAIL) -> tuple[LevelIR, dict]:
    """The section as a level of its own, drawn from its stored layout (section_layout, layout_level).
    Returns the level and the counts needed to estimate tokens."""
    layout = section_layout(level, sec, settled, quantum, tail, head=1.0)
    counts = dict(layout["counts"])
    # 4 tokens per rectangle (step right from the previous one, y, width, height), 3 per hazard or special
    # (class, step right, y), 6 for the section's conditions and end
    counts["tokens"] = 4 * counts["rectangles"] + 3 * (counts["hazards"] + counts["specials"]) + 6
    s = level.settings
    return layout_level(layout, sec.mode, sec.speed, sec.mini, sec.upside_down, s.fix_gravity_bug,
                        s.fix_radius_collision), counts
