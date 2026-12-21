"""Cube sections as an ordered sequence of structures (TASK-015; docs/LEARNED_DESIGN_PLAN.md §21).

A rated cube section becomes a list of words, read from left to right: first the entry state, then one short phrase
per structure (a pillar, a platform, a floating stone, a beam overhead, a bed of spikes, a pad, an orb, a portal).
``render`` draws a level from the words ALONE. It never sees the source section, adds nothing of its own and fails on
a sentence it can't read, so what the words lose is really lost and can be measured (scripts/cube_struct_eval.py).

Design:

- **The grid belongs to the level, not to the section.** Sections are cut at portals, usually half a block off the
  block grid. The entry state carries where the section starts inside a block (``PHASE``).
- **Position is coarse, size is not.** A structure's anchor is a grid cell (``Settings.step``: 30 or 15 units, or
  None for the unsnapped control). Its width and height are written to 0.5 units whatever the step. The anchor is
  whichever edge (left or right, bottom or top) lies nearer to a grid line, so an outline block with a 10-unit rim
  keeps its true side on the grid. A structure that touches an earlier one says so (``ABUT``) and gets no gap.
- **Fine offsets only where they matter.** With ``Settings.fine``, an anchor more than ``fine_tol`` units off the
  grid adds one word with what is left.
- **Hazards are collision shapes, not skins.** Type = the box or radius the simulator uses
  (``pathgrid.canonical_key``); orbs, pads and portals keep their exact object. Each type knows its usual place inside
  a block (a ground spike sits 4 units above the floor), learnt from training sections only.
- **Left and right edges closer together than ``Settings.clean`` units are one edge.** Outline blocks overlap by a
  unit and leave slivers one unit wide; they are the same wall to a player. Heights stay as they are.

What the words do NOT hold: presses, the route, timing windows, pass or fail. The route is used in one place, offline:
``extract(near=...)`` leaves out what lies more than ``NEAR`` units above or below it (scenery), as the s7 grid did.

Merged rectangles lose the original objects' edges. A width here is the width of a collision surface, never a claim
about the scale of a source block (``SOURCE_SCALE = "unknown"``).

Units: level units (ground 0, a block is 30). ``spawn_y`` is a world height (level y + 90).
"""
from __future__ import annotations

import math
from collections import Counter
from dataclasses import asdict, dataclass

from gdmaker.data.sections import layout_level, merge_rectangles
from gdmaker.ir import taxonomy
from gdmaker.learned.pathgrid import canonical_key

BLOCK = 30.0
UNIT = 0.5                    # the stored layouts' own rounding; sizes and fine offsets are whole numbers of it
NEAR = 180.0                  # kept this far above and below the route: the measured corridor (150) and a block more
NEAR_X = 45.0                 # the route is looked at this far to either side of a structure
ROT_STEP = 5                  # degrees
MIN_TYPE_COUNT = 5            # a type seen less often in training is not in the vocabulary
ABUT_BACK = 12                # how many structures back ``ABUT`` may point
SOURCE_SCALE = "unknown"
VERIFIED_IDS = frozenset({1, 8, 35, 36, 140})     # checked in the game, 2.2091 (configs/objects_allowlist.json, playtests/)
FLAG_KEYS = ("99", "111", "134")                  # multi-activate, free mode, passable: on when "1"
TELEPORT_KEYS = ("51", "54", "345", "346", "347", "348", "349", "350", "351", "352", "353", "354", "443")
SOLID_KINDS = ("pillar", "platform", "stone", "deck", "ledge", "overhead")
NARROW = 2.2 * BLOCK          # a pillar or stone is at most this wide (as gdmaker.data.steps)
SPEEDS = ("0.5x", "1x", "2x", "3x", "4x")


@dataclass(frozen=True)
class Settings:
    step: float | None = 15.0       # grid of anchors; None: unsnapped source coordinates (the control)
    fine: bool = False              # add an offset word where the anchor is off the grid
    fine_tol: float = 2.0           # ... by more than this
    clean: float = 1.5              # left and right edges this close are one edge

    def to_json(self) -> dict:
        return asdict(self)


CHOSEN = Settings(step=30.0, fine=True, fine_tol=1.0, clean=1.5)     # on training sections (resolution_study.json)


class TokenError(ValueError):
    """A sentence the renderer can't read. It never guesses."""


# ---------------------------------------------------------------- numbers
def q(v: float) -> float:
    return math.floor(v / UNIT + 0.5) * UNIT


def number(v: float) -> list[str]:
    """A non-negative length as two words: whole blocks and what is left, in half units."""
    n = int(round(v / UNIT))
    if n < 0:
        raise ValueError(f"negative length {v}")
    per = int(BLOCK / UNIT)
    return [f"B{n // per}", f"R{n % per}"]


# ---------------------------------------------------------------- solids
def _cluster(values, tol: float) -> dict[float, tuple[float, float]]:
    """Edges at most ``tol`` from the first of their group form a group: edge -> (lowest, highest of its group)."""
    out, group = {}, []
    for v in sorted(values) + [math.inf]:
        if group and v - group[0] > tol:
            out.update({g: (group[0], group[-1]) for g in group})
            group = []
        group.append(v)
    return out


def clean_rects(rects, tol: float) -> tuple[list[tuple[float, float, float, float]], Counter]:
    """Rectangles whose left and right edges nearly agree made equal, merged again. Nothing below the ground line is
    kept. Edges only move outwards, so a surface may grow by up to ``tol`` and never shrinks, and HEIGHTS are never
    touched: a top one unit higher puts a player who starts on it inside the block, and one half a unit lower changes
    the next jump (both lost training routes when tried)."""
    log: Counter = Counter()
    boxes = []
    for a, b, c, d in rects:
        if d <= 0 or c <= a:
            log["solid_below_ground"] += 1
            continue
        boxes.append((float(a), max(0.0, float(b)), float(c), float(d)))
    if not boxes:
        return [], log
    if tol > 0:
        mx = _cluster({v for r in boxes for v in (r[0], r[2])}, tol)
        boxes = [(mx[a][0], b, mx[c][1], d) for a, b, c, d in boxes]
    out = [tuple(r) for r in merge_rectangles(boxes)]
    log["rectangles_merged_away"] = max(0, len(rects) - log["solid_below_ground"] - len(out))
    return out, log


def solid_kind(r, rects, hazards) -> str:
    """What a rectangle is, from geometry alone (no route): see SOLID_KINDS. ``overhead`` means: floating, not
    touching anything, with a floor free of hazards 1.5 to 7 blocks beneath most of it."""
    a, b, c, d = r
    narrow = c - a <= NARROW
    if b <= 1.0:
        return "pillar" if narrow else "platform"
    if any(o is not r and (abs(o[2] - a) < 0.1 or abs(o[0] - c) < 0.1) and o[1] < d and o[3] > b for o in rects):
        return "ledge"
    n, safe = max(1, int((c - a) // 15)), 0
    for k in range(n):
        x = a + (k + 0.5) * (c - a) / n
        top = max([o[3] for o in rects if o is not r and o[0] <= x <= o[2] and o[3] <= b] + [0.0])
        hot = any(abs(h[0] - x) <= 15 and top - 5 <= h[1] <= top + 30 for h in hazards)
        safe += (not hot) and 45.0 <= b - top <= 7 * BLOCK
    if safe > n / 2:
        return "overhead"
    return "stone" if narrow else "deck"


# ---------------------------------------------------------------- objects
def _scale(extra) -> tuple[float, float]:
    d = {str(k): v for k, v in (extra or [])}
    both = float(d.get("32", 1.0))
    return float(d.get("128", both)), float(d.get("129", both))


def object_class(o) -> tuple[str, int, float, float, int, int]:
    """(type word, turn in degrees, scale x, scale y, flip x, flip y) of a stored object. A circle has no turn;
    a hazard's flips do not change its box (pathgrid docstring)."""
    t, v = canonical_key(int(o[0]))
    name = t if not v else f"{t}:{v:g}" if isinstance(v, float) else f"{t}:{v}"
    rot = int(round((float(o[3]) % 360) / ROT_STEP)) * ROT_STEP % 360
    fx, fy = int(bool(o[4])), int(bool(o[5]))
    if t == "saw":
        rot = 0
    if taxonomy.category(int(o[0])) == "hazard":
        fx = fy = 0
    sx, sy = _scale(o[6])
    return name, rot, sx, sy, fx, fy


class Types:
    """The object types seen in training sections: which object draws each, and where it usually sits in a block."""

    def __init__(self, data: dict):
        self.data = data
        self.table = data["types"]

    @classmethod
    def build(cls, records, min_count: int = MIN_TYPE_COUNT) -> "Types":
        n, ids, rest = Counter(), {}, {}
        for r in records:
            if r["split"] != "train":
                raise ValueError("types are learnt from training sections only")
            for o in r["objects"]:
                name, rot, *_ = object_class(o)
                n[name] += 1
                ids.setdefault(name, Counter())[int(o[0])] += 1
                rest.setdefault((name, rot // 90 * 90), Counter())[(q((o[1] + r["x0"]) % BLOCK) % BLOCK,
                                                                   q(o[2] % BLOCK) % BLOCK)] += 1
        table = {}
        for name, count in n.most_common():
            if count < min_count:
                continue
            members = ids[name]
            # one collision shape, many skins: draw the one checked in the game, else an allow-listed one, else the
            # most common
            oid = max(members, key=lambda i: (i in VERIFIED_IDS, taxonomy.is_allowed(i), members[i], -i))
            table[name] = {"count": count, "draw": oid, "verified": oid in VERIFIED_IDS,
                           "allow_listed": taxonomy.is_allowed(oid),
                           "place": {str(t): list(rest[(name, t)].most_common(1)[0][0]) for t in (0, 90, 180, 270)
                                     if (name, t) in rest}}
        return cls({"schema": "gdmaker.cube_struct_types/1", "min_count": min_count, "types": table,
                    "left_out": {k: v for k, v in n.items() if v < min_count}})

    def place(self, name: str, rot: int, step: float) -> tuple[float, float]:
        p = self.table[name]["place"]
        x, y = p.get(str(rot // 90 * 90)) or next(iter(p.values()))
        return x % step, y % step


# ---------------------------------------------------------------- words
class _Writer:
    def __init__(self, st: Settings):
        self.st, self.words, self.cell = st, [], 0
        self.off: list[float] = []          # error left by snapping, per coordinate

    def add(self, *w):
        self.words.extend(w)

    def axis(self, axis: str, v: float, base: float = 0.0) -> float:
        """Write coordinate ``v`` (grid lines at ``base`` + whole steps); returns what the reader will get."""
        st = self.st
        if st.step is None:
            n = int(round(v / UNIT))
            if axis == "X":
                self.add(f"X={n}")
            else:
                self.add(f"Y={n}")
            return n * UNIT
        k = int(math.floor((v - base) / st.step + 0.5))
        got = base + k * st.step
        if axis == "X":
            self.add(f"DX{k - self.cell}")
            self.cell = k
        else:
            self.add(f"Y{k}")
        left = q(v - got)
        if st.fine and abs(left) > st.fine_tol:
            self.add(f"{axis}+{int(round(left / UNIT))}")
            got += left
        self.off.append(round(v - got, 2))
        return got


def _near(near, xa: float, xb: float, ya: float, yb: float) -> bool:
    lo, hi = near.bounds(xa - NEAR_X, xb + NEAR_X)
    return yb >= lo - NEAR and ya <= hi + NEAR


def extract(sec: dict, types: Types, st: Settings, near=None, band: str | None = None) -> dict:
    """{"tokens": [...], "structures": [...], "lost": {...}} of a stored section (cube_struct_audit's record).
    ``near``: the route as a ``pathgrid.PathBand`` (level heights of the centre), only to leave scenery out."""
    lost: Counter = Counter()
    phase = q(sec["x0"] % BLOCK) % BLOCK
    w = _Writer(st)
    w.add("START", f"BAND:{band or sec['band']}", f"SPEED:{sec['speed']}", f"MINI:{int(bool(sec.get('mini')))}",
          f"FLIP:{int(bool(sec.get('upside_down')))}", f"FIX:{int(bool(sec['fix'][0]))}{int(bool(sec['fix'][1]))}",
          f"PHASE:{int(phase / UNIT)}", "SPAWN", *number(sec["spawn_y"] - 90.0), "LENGTH", *number(sec["length"]))
    if abs(q(sec["spawn_y"] - 90.0) - (sec["spawn_y"] - 90.0)) > 1e-6:
        lost["spawn_height_rounded"] += 1

    # --- what there is, in the level grid's own x
    rects, log = clean_rects(sec["rects"], st.clean)
    lost.update(log)
    rects = [(a + phase, b, c + phase, d) for a, b, c, d in rects]
    objs = []
    for o in sec["objects"]:
        name, rot, sx, sy, fx, fy = object_class(o)
        if name not in types.table:
            lost[f"type_not_in_vocabulary:{name}"] += 1
            continue
        x, y = float(o[1]) + phase, float(o[2])
        if near is not None and not _near(near, x - phase, x - phase, y, y):
            lost["object_far_from_route"] += 1
            continue
        d = {str(k): str(v) for k, v in (o[6] or [])}
        flags = tuple(k for k in FLAG_KEYS if d.get(k) == "1")
        tele = None
        if any(k in d for k in TELEPORT_KEYS):
            try:
                tele = int(round(float(d["54"]) / UNIT)) if "54" in d else None
            except ValueError:
                tele = None
            for k in d:
                if k in TELEPORT_KEYS and not (k == "54" and tele is not None):
                    lost[f"key_{k}_dropped"] += 1
        turn = abs((float(o[3]) - rot + 180) % 360 - 180)
        if turn > 0.01 and not name.startswith("saw"):
            lost["turn_rounded"] += 1
        objs.append({"type": name, "x": x, "y": y, "rot": rot, "sx": sx, "sy": sy, "fx": fx, "fy": fy,
                     "flags": flags, "tele": tele})
    kept = []
    for r in rects:
        if near is not None and not _near(near, r[0] - phase, r[2] - phase, r[1], r[3]):
            lost["solid_far_from_route"] += 1
            continue
        kept.append(r)
    hz = [(o["x"], o["y"]) for o in objs if o["type"].startswith(("hazard", "saw"))]
    items = [("solid", r[0], r[1], r) for r in kept]
    for g in _beds(objs):
        items.append(("object", g[0]["x"], g[0]["y"], g))
    items.sort(key=lambda t: (t[1], t[2], t[0]))

    # --- one phrase each
    done: list[tuple] = []           # (source rectangle, decoded right edge) of the solids written so far
    structures = []
    for what, _x, _y, it in items:
        begin = len(w.words)
        if what == "solid":
            a, b, c, d = it
            kind = solid_kind(it, kept, hz)
            w.add(f"S:{kind}")
            width, height = max(UNIT, q(c - a)), max(UNIT, q(d - b))
            abut = next((j + 1 for j, (s, _r) in enumerate(reversed(done[-ABUT_BACK:]))
                         if abs(s[2] - a) < 1e-6 and s[1] < d and s[3] > b), None)
            if abut is not None:
                w.add(f"ABUT{abut}")
                left = done[-abut][1]
            elif st.step is None or _off(a, st.step) <= _off(c, st.step):
                w.add("L")
                left = w.axis("X", a)
            else:
                w.add("RT")
                left = w.axis("X", c) - width
            if b <= 1.0:
                w.add("GROUND")
                height = max(UNIT, q(d))
            elif st.step is None or _off(d, st.step) <= _off(b, st.step):
                w.add("TOP")
                w.axis("Y", d)
            else:
                w.add("BOT")
                w.axis("Y", b)
            w.add("W", *number(width), "H", *number(height))
            done.append((it, left + width))
            structures.append({"kind": kind, "words": len(w.words) - begin})
        else:
            o = it[0]
            w.add(f"O:{o['type']}")
            if o["rot"]:                      # before the position: a type's usual place depends on its turn
                w.add(f"TURN{o['rot']}")
            px, py = (0.0, 0.0) if st.step is None else types.place(o["type"], o["rot"], st.step)
            w.axis("X", o["x"], px)
            w.axis("Y", o["y"], py)
            if (o["sx"], o["sy"]) != (1.0, 1.0):
                w.add(f"SX{round(o['sx'] * 20)}", f"SY{round(o['sy'] * 20)}")
            if o["fx"] or o["fy"]:
                w.add(f"FLIP{o['fx']}{o['fy']}")
            for k in o["flags"]:
                w.add(f"KEY{k}")
            if o["tele"] is not None:
                w.add(f"TELE{o['tele']}")
            if len(it) > 1:
                w.add(f"TIMES{len(it)}", "EVERY", *number(it[1]["x"] - o["x"]))
            structures.append({"kind": "bed" if len(it) > 1 else o["type"].split(":")[0], "type": o["type"],
                               "n": len(it), "words": len(w.words) - begin,
                               "verified": types.table[o["type"]]["verified"]})
    w.add("END")
    if st.step is not None:
        lost["anchor_moved_over_2_units"] = sum(abs(v) > 2.0 for v in w.off)
        lost["anchor_moved_over_5_units"] = sum(abs(v) > 5.0 for v in w.off)
    return {"tokens": w.words, "structures": structures, "lost": {k: v for k, v in lost.items() if v}}


def _off(v: float, step: float) -> float:
    return abs(v - math.floor(v / step + 0.5) * step)


def _beds(objs: list[dict]) -> list[list[dict]]:
    """Runs of the same hazard at the same height and an even distance of at most 1.5 blocks, as one structure."""
    out, rows = [], {}
    for o in objs:
        if o["type"].startswith(("hazard", "saw")) and not o["flags"] and o["tele"] is None:
            rows.setdefault((o["type"], o["y"], o["rot"], o["sx"], o["sy"]), []).append(o)
        else:
            out.append([o])
    for row in rows.values():
        row.sort(key=lambda o: o["x"])
        run = [row[0]]
        for o in row[1:]:
            gap = o["x"] - run[-1]["x"]
            if UNIT <= gap <= 1.5 * BLOCK and (len(run) == 1 or abs(gap - (run[1]["x"] - run[0]["x"])) < 0.01):
                run.append(o)
            else:
                out.append(run)
                run = [o]
        out.append(run)
    return out


# ---------------------------------------------------------------- the renderer: words in, level out
class _Reader:
    def __init__(self, words, st: Settings):
        self.w, self.i, self.st, self.cell = list(words), 0, st, 0

    def peek(self) -> str:
        return self.w[self.i] if self.i < len(self.w) else ""

    def take(self, *starts: str) -> str:
        t = self.peek()
        if not t or (starts and not t.startswith(starts)):
            raise TokenError(f"word {self.i}: {t!r}, expected one of {starts}")
        self.i += 1
        return t

    def whole(self, text: str) -> int:
        try:
            return int(text)
        except ValueError as e:
            raise TokenError(f"word {self.i - 1}: not a number: {text!r}") from e

    def number(self) -> float:
        b, r = self.whole(self.take("B")[1:]), self.whole(self.take("R")[1:])
        return b * BLOCK + r * UNIT

    def axis(self, axis: str, base: float = 0.0) -> float:
        if self.st.step is None:
            return self.whole(self.take(f"{axis}=")[2:]) * UNIT
        if axis == "X":
            self.cell += self.whole(self.take("DX")[2:])
            v = base + self.cell * self.st.step
        else:
            v = base + self.whole(self.take("Y")[1:]) * self.st.step
        if self.st.fine and self.peek().startswith(f"{axis}+"):
            v += self.whole(self.take(f"{axis}+")[2:]) * UNIT
        return v


def render(tokens, types: Types, st: Settings) -> dict:
    """The section the words describe, as a stored layout ({"rects", "objects", "spawn_y", "length", "speed", "mini",
    "upside_down", "fix", "band"}). Reads nothing else."""
    r = _Reader(tokens, st)
    r.take("START")
    out = {"band": r.take("BAND:")[5:], "speed": r.take("SPEED:")[6:], "mini": r.take("MINI:")[5:] == "1",
           "upside_down": r.take("FLIP:")[5:] == "1"}
    if out["speed"] not in SPEEDS:
        raise TokenError(f"unknown speed {out['speed']}")
    fix = r.take("FIX:")[4:]
    out["fix"] = [fix[:1] == "1", fix[1:] == "1"]
    phase = r.whole(r.take("PHASE:")[6:]) * UNIT
    r.take("SPAWN")
    out["spawn_y"] = r.number() + 90.0
    r.take("LENGTH")
    out["length"] = r.number()
    rects, objects, rights = [], [], []
    while r.peek() != "END":
        t = r.take("S:", "O:")
        if t.startswith("S:"):
            if t[2:] not in SOLID_KINDS:
                raise TokenError(f"unknown solid {t}")
            how = r.take("ABUT", "L", "RT")
            if how.startswith("ABUT"):
                j = r.whole(how[4:])
                if not 1 <= j <= len(rights):
                    raise TokenError(f"{how} points before the first solid")
                x, right = rights[-j], False
            else:
                x, right = r.axis("X"), how == "RT"
            side = r.take("GROUND", "TOP", "BOT")
            y = 0.0 if side == "GROUND" else r.axis("Y")
            r.take("W")
            width = r.number()
            r.take("H")
            height = r.number()
            a = x - width if right else x
            b = y - height if side == "TOP" else y
            rights.append(a + width)
            rects.append([a - phase, b, a + width - phase, b + height])
        else:
            name = t[2:]
            if name not in types.table:
                raise TokenError(f"unknown object type {name}")
            turn = r.whole(r.take()[4:]) if r.peek().startswith("TURN") else 0
            px, py = (0.0, 0.0) if st.step is None else types.place(name, turn, st.step)
            x, y = r.axis("X", px), r.axis("Y", py)
            extra, fx, fy, n, every = [], 0, 0, 1, 0.0
            if r.peek().startswith("SX"):
                sx, sy = r.whole(r.take("SX")[2:]) / 20, r.whole(r.take("SY")[2:]) / 20
                extra += [["32", f"{sx:.2f}"]] if sx == sy else [["128", f"{sx:.2f}"], ["129", f"{sy:.2f}"]]
            if r.peek().startswith("FLIP"):
                f = r.take()[4:]
                fx, fy = int(f[0]), int(f[1])
            while r.peek().startswith("KEY"):
                extra.append([r.take()[3:], "1"])
            if r.peek().startswith("TELE"):
                extra.append(["54", f"{r.whole(r.take()[4:]) * UNIT:g}"])
            if r.peek().startswith("TIMES"):
                n = r.whole(r.take()[5:])
                r.take("EVERY")
                every = r.number()
            for k in range(n):
                objects.append([types.table[name]["draw"], x + k * every - phase, y, turn, fx, fy, extra])
    r.take("END")
    if r.i != len(r.w):
        raise TokenError("words after END")
    objects.sort(key=lambda o: (o[1], o[2], o[0]))
    out.update(rects=sorted(rects), objects=objects)
    return out


def render_level(tokens, types: Types, st: Settings):
    """The words as a LevelIR (one stretched block per solid: for the simulator, not for the game, CLAUDE.md)."""
    s = render(tokens, types, st)
    return layout_level(s, "cube", s["speed"], s["mini"], s["upside_down"], fix_gravity_bug=s["fix"][0],
                        fix_radius_collision=s["fix"][1])
