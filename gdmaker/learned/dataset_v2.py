"""Training examples for the two-stage s7 model (docs/LEARNED_DESIGN_PLAN.md §11, TASK-003).

One played rated section (cube, or ship flown from its own portal) becomes
- a stage-1 sequence: per 15-unit step the height change ``dy`` of the player's centre (7.5-unit rows) and an action;
- a stage-2 grid: 40 path-relative rows x all the section's s7 columns, with solid cells and canonical pins.

Conditions are the section's mode, speed, band, size, gravity, entry height and length, plus three audio-free music
proxies computed the same way at generation time (§7.3):
- INT 1-5: the section's activity (required presses per second + hazards near the path per second) ranked within its
  own level (one section: 3; at generation, loudness ranked within the song);
- CAD: the median gap between press starts (burst < 0.30 s, busy < 0.46 s, steady < 1.30 s, else sparse; the B1 gap
  buckets of gdmaker.data.steps; fewer than two presses: sparse);
- TR: activity against the level's previous section (x1.6 or more: drop, x1.15: build, x0.6 or less: break, else
  steady; a speed-up turns steady into build; no previous section: steady).
  The cut-offs are an [ASSUMPTION] to be compared with sonora's section changes at generation.

The split is by creator (a stable hash of the creator field: one in ten creators is validation), so no creator is in
both. Level IDs, names and creators are never part of an example.
"""
from __future__ import annotations

import hashlib
import math
from collections import Counter

import numpy as np

from gdmaker.learned import contract_v2 as C

SHIP_PORTAL = 13


# ---------------------------------------------------------------- which sections
def cube_candidates(lvl: dict):
    """Cube sections the section build played (they carry their own spawn height), with geometry."""
    for sec in lvl.get("sections") or []:
        if sec.get("mode") == "cube" and sec.get("sim") == "pass" and "spawn_y" in sec and sec.get("rects") is not None:
            yield sec, float(sec["spawn_y"])


def ship_candidates(lvl: dict):
    """Ship sections that start at their own (not free-mode) portal, 2-50 blocks long, with their spawn height
    (portal height + 90, as build_mode_index flies them)."""
    for sec in lvl.get("sections") or []:
        if sec.get("mode") != "ship" or not sec.get("rects") and not sec.get("objects"):
            continue
        portal = [o for o in sec.get("objects", []) if int(o[0]) == SHIP_PORTAL and o[1] <= 1.0]
        if not portal or any(str(k) == "111" and str(v) == "1" for k, v in portal[0][6]):
            continue
        if not (60.0 <= sec["length"] <= 1500.0):
            continue
        yield sec, portal[0][2] + 90.0


def fix_flags(lvl: dict) -> tuple[bool, bool]:
    s = lvl.get("settings") or {}
    return bool(s.get("fix_gravity_bug")), bool(s.get("fix_radius_collision"))


def layout_of(sec: dict, spawn_y: float) -> dict:
    return {"rects": sec.get("rects", []), "objects": sec.get("objects", []), "spawn_y": spawn_y,
            "length": sec["length"]}


def creator_split(creator) -> str:
    """'val' for one creator in ten (stable hash), else 'train'."""
    h = int(hashlib.sha1(str(creator or "").encode("utf-8")).hexdigest()[:8], 16)
    return "val" if h % 10 == 0 else "train"


# ---------------------------------------------------------------- playing a section
def _built(layout, mode, speed, fix, mini, upside_down):
    from gdmaker import sim
    from gdmaker.data.sections import layout_level
    _c, _fast, lvl, _s = sim._gdgen()
    sub = layout_level(layout, mode, speed, mini, upside_down, fix_gravity_bug=fix[0], fix_radius_collision=fix[1])
    header, objs = sub.sim_input()
    built = lvl.build_level(header, objs, triggers=False)
    built.spawn_y = layout["spawn_y"]
    return sub, built


def _search(built, goal, mode, time_limit):
    """Inputs of a passing run, or None. Cube: one wide search, input every tick (steplang.play). Ship: the narrow
    search first (1,000 states, input every 4 ticks; CLAUDE.md), then a wider one (4,000, every 2)."""
    from gdmaker import sim
    from gdmaker.learned import steplang as sl
    collide, fast, _lvl, search_mod = sim._gdgen()
    tries = ([(4000, 1, time_limit, int(goal) + 2400)] if mode == "cube" else
             [(1000, 4, time_limit, int(goal / 1.2) + 2400), (4000, 2, 1.5 * time_limit, int(goal / 1.2) + 2400)])
    for frontier, period, tl, max_ticks in tries:
        if sl._engine_name() == "cpp":
            res = fast.FastSimulator(built).find_path(goal_x=goal, max_ticks=max_ticks, input_period=period,
                                                      max_frontier=frontier, time_limit=tl, bucket=True)
        else:
            ps = collide.Simulator(built)
            res = search_mod.find_path(ps.initial_state(), ps.step, goal_x=goal, max_ticks=max_ticks,
                                       input_period=period, max_frontier=frontier, key=ps.key, time_limit=tl,
                                       bucket=ps.bucket)
        if res.passed:
            return list(res.inputs)
    return None


def trace(layout: dict, mode: str, speed: str, fix, mini: bool = False, upside_down: bool = False,
          time_limit: float = 20.0) -> dict | None:
    """Play a section and replay it tick by tick: {"x", "y" (centre, level units), "held", "events": [(x, act)]};
    cube inputs are made comfortable first (playability.comfortable). None when it cannot be played."""
    from gdmaker import playability
    from gdmaker.learned import steplang as sl
    sub, built = _built(layout, mode, speed, fix, mini, upside_down)
    goal = layout["length"]
    inputs = _search(built, goal, mode, time_limit)
    if inputs is None:
        return None
    if mode == "cube":
        com = playability.comfortable(sub, inputs, goal_x=goal, engine=sl.ENGINE, built=built)
        if com is None:
            return None
        inputs = com[0]
    eng = playability._Engine(sub, sl.ENGINE, built=built)
    s = eng.initial()
    xs, ys, held, events = [], [], [], []
    seen: set = set()
    prev = None
    for k in range(len(inputs) + 4800):
        v = eng.view(s)
        x, press = float(v["x"]), bool(k < len(inputs) and inputs[k])
        xs.append(x)
        ys.append(float(v["y"]) - 90.0)
        held.append(press)
        for u in sorted(set(v["activated"]) - seen):
            if u < len(built.objects):
                events.append((x, _object_act(int(built.objects[u].id))))
        seen |= set(v["activated"])
        if prev is not None:
            if bool(v["upside_down"]) != prev[0]:
                events.append((x, "grav_flip"))
            if bool(v["mini"]) != prev[1]:
                events.append((x, "size_flip"))
            if float(v["speed"]) != prev[2]:
                events.append((x, "speed_change"))
        prev = (bool(v["upside_down"]), bool(v["mini"]), float(v["speed"]))
        if v["dead"]:
            return None
        if x >= goal:
            break
        s = eng.step(s, press)
    else:
        return None
    return {"x": np.array(xs), "y": np.array(ys), "held": np.array(held, bool), "events": events}


def _object_act(oid: int) -> str:
    from gdmaker.ir import taxonomy
    if oid in C.ORB_ACT:
        return C.ORB_ACT[oid]
    if oid in C.PAD_ACT:
        return C.PAD_ACT[oid]
    cat = taxonomy.category(oid)
    return "orb_other" if cat == "orb" else "pad_other" if cat == "pad" else "none"


# ---------------------------------------------------------------- stage 1
def steps_of(tr: dict, length: float) -> dict:
    """Stage-1 targets: yq0, dy[T] (-8..+8), act[T] (indices), the presses' tick gaps, and how often dy hit its
    clamp. The height of a step is the player's centre at the step's middle x; dy carries the rounding forward
    (each step aims at the true height, so clamped steps catch up later)."""
    T = C.n_steps(length)
    x, y, held = tr["x"], tr["y"], tr["held"]
    centres = C.X0 + C.STEP * (np.arange(T) + 0.5)
    yc = np.interp(centres, x, y)
    yq0 = int(round(y[0] / C.CELL))
    dy = np.zeros(T, np.int8)
    cur, clamps = yq0, 0
    for t in range(T):
        d = int(round(yc[t] / C.CELL)) - cur
        if abs(d) > C.DY_MAX:
            clamps += 1
            d = max(-C.DY_MAX, min(C.DY_MAX, d))
        dy[t] = d
        cur += d
    step_of = lambda xx: int(min(max(math.floor((xx - C.X0) / C.STEP), 0), T - 1))   # noqa: E731
    acts: list[set] = [set() for _ in range(T)]
    starts = [k for k in range(len(held)) if held[k] and (k == 0 or not held[k - 1])]
    for k in starts:
        acts[step_of(x[k])].add("press_start")
    for k in range(len(held)):
        if held[k]:
            acts[step_of(x[k])].add("press_hold")
    for xx, a in tr["events"]:
        if a != "none":
            acts[step_of(xx)].add(a)
    act = np.array([C.ACT_ID[next(a for a in C.ACT_PRIORITY if a in s or a == "none")] for s in acts], np.uint8)
    gaps = [(b - a) / 240.0 for a, b in zip(starts, starts[1:])]
    return {"yq0": yq0, "dy": dy, "act": act, "gaps": gaps, "presses": len(starts), "clamps": clamps}


# ---------------------------------------------------------------- stage 2
def grid_of(sec: dict, layout: dict, tr: dict, st: dict, vocab, pins: C.PinIndex) -> dict | None:
    """Stage-2 targets [ncol, 40] (solid, pin type, variant, turns, flips, size) in path-relative rows, or None when a
    pin is outside the vocabulary. Also counts what the relative window loses against pathgrid's own window."""
    from gdmaker.learned import pathgrid as pg
    band = pg.PathBand([(float(a), float(b) - 15.0) for a, b in zip(tr["x"], tr["y"])])
    g = pg.encode(layout, band, "s7", {}, vocab)
    if g["oov"]:
        return None
    solid = g["solid"]
    ncol, nrow = solid.shape
    T = len(st["dy"])
    col_yq = C.column_rows(C.path_rows(st["yq0"], st["dy"]), ncol)
    if (ncol + 1) // 2 != T:
        raise ValueError(f"columns {ncol} vs steps {T}")
    out = {k: np.zeros((ncol, C.H), np.uint8) for k in ("solid", "pin", "var", "rot", "fx", "fy", "size")}
    rows = col_yq[:, None] + np.arange(C.H)[None, :] - C.CENTRE           # absolute row of each relative cell
    ok = (rows >= 0) & (rows < nrow)
    cc = np.broadcast_to(np.arange(ncol)[:, None], rows.shape)
    out["solid"][ok] = solid[cc[ok], rows[ok]]
    stats = Counter(solid_window=int(solid.sum()), solid_rel=int(out["solid"].sum()))
    for cls, gx, gy in g["pins"]:
        r = gy - int(col_yq[gx]) + C.CENTRE
        if not (0 <= r < C.H):
            stats["pins_outside_rel"] += 1
            continue
        ti, vi, rot, fx, fy, si = pins.encode(cls)
        if out["pin"][gx, r]:
            same = (out["pin"][gx, r], out["var"][gx, r], out["rot"][gx, r], out["fx"][gx, r], out["fy"][gx, r],
                    out["size"][gx, r]) == (ti, vi, rot, fx, fy, si)
            stats["pin_duplicates" if same else "pin_collisions"] += 1
            continue
        out["pin"][gx, r], out["var"][gx, r], out["rot"][gx, r] = ti, vi, rot
        out["fx"][gx, r], out["fy"][gx, r], out["size"][gx, r] = fx, fy, si
        stats["pins"] += 1
    hz = np.isin(out["pin"], pins.hazard_types())
    core = list(C.HITBOX_ROWS)
    stats["hitbox_solid"] = int(out["solid"][:, core].sum())
    stats["hitbox_hazard"] = int(hz[:, core].sum())
    stats["hitbox_cells"] = ncol * len(core)
    stats["hazards_near"] = int(hz.sum())
    out["stats"] = stats
    return out


# ---------------------------------------------------------------- one level
def _cad(gaps: list[float]) -> str:
    if len(gaps) < 1:
        return "sparse"
    g = float(np.median(gaps))
    return "burst" if g < 0.30 else "busy" if g < 0.46 else "steady" if g < 1.30 else "sparse"


def static_activity(sec: dict) -> float:
    """Cheap activity of any section, played or not: hazard objects per second. Used for TR when the previous
    section was not exported (another mode, not played, dropped). Stored presses are left out on purpose: only played
    cube sections have them, so counting them would make every played section look busier than an unplayed
    neighbour. It counts every hazard, near the path or not, so it is only compared with the same proxy."""
    from gdmaker.ir import taxonomy
    hz = sum(1 for o in sec.get("objects") or [] if taxonomy.category(int(o[0])) == "hazard")
    velocity = taxonomy.UNITS_PER_SECOND.get(sec.get("speed"), taxonomy.UNITS_PER_SECOND["1x"])
    seconds = float(sec.get("seconds") or 0.0) or float(sec.get("length") or 0.0) / velocity
    return hz / max(seconds, 0.1)


def keep_by_hash(key: str, rate: float) -> bool:
    """Deterministic keep/drop with probability ``rate``: the key's SHA-1 as a number in [0, 1). The same key always
    gives the same answer, in any process (no random generator shared between workers)."""
    if rate >= 1.0:
        return True
    if rate <= 0.0:
        return False
    return int(hashlib.sha1(key.encode("utf-8")).hexdigest()[:8], 16) / 16 ** 8 < rate


def spread(items: list, n: int | None) -> list:
    """At most n items picked evenly over the whole list (first and last kept), not the first n."""
    if n is None or len(items) <= n:
        return list(items)
    if n <= 0:
        return []
    if n == 1:
        return [items[len(items) // 2]]
    idx = sorted({int(round(k * (len(items) - 1) / (n - 1))) for k in range(n)})
    return [items[k] for k in idx]


def _tr(act: float, prev: float | None, speed_up: bool) -> str:
    if prev is None:
        return "steady"
    ratio = (act + 1e-6) / (prev + 1e-6)
    tr = "drop" if ratio >= 1.6 else "build" if ratio >= 1.15 else "break" if ratio <= 0.6 else "steady"
    return "build" if tr == "steady" and speed_up else tr


def tr_of(row: dict, prev_row: dict | None, prev_sec: dict | None) -> tuple[str, str]:
    """TR of an exported section against section i-1 of its level. If i-1 was exported too, their measured
    activities are compared; otherwise, if i-1 exists in the level (another mode, not played, dropped), the cheap
    static_activity of both sections. The first section, or one whose i-1 is missing, is "steady".
    Returns (TR, which source decided it)."""
    def speed_up(prev_speed):
        return (prev_speed in C.SPEEDS and row["speed"] in C.SPEEDS
                and C.SPEEDS.index(row["speed"]) > C.SPEEDS.index(prev_speed))
    if prev_row is not None:
        return _tr(row["activity"], prev_row["activity"], speed_up(prev_row["speed"])), "tr: exported neighbour"
    if prev_sec is not None:
        return (_tr(static_activity(row["sec"]), static_activity(prev_sec), speed_up(prev_sec.get("speed"))),
                "tr: static neighbour")
    return "steady", "tr: no neighbour"


def relative_intensities(values):
    """Shrink small samples toward neutral. Equal rates and near ties get similar labels."""
    a = np.asarray(values, dtype=float)
    if not len(a):
        return []
    # A difference of one activity event per second gives one full pairwise vote.
    return [3 + round(2 * float(np.clip(x - a, -1, 1).sum()) / (len(a) + 1)) for x in a]


def level_examples(lvl: dict, vocab, pins: C.PinIndex, modes=("cube", "ship"), time_limit: float = 20.0,
                   max_sections: int | None = None, cap_per_level: int | None = None,
                   keep_zero_press_cube: bool = False,
                   zero_press_cube_keep_rate: float = 0.0, smooth_intensity=False) -> tuple[list[dict], Counter]:
    """All examples of one level, with INT and TR computed among them. Returns (examples, counts of what happened).

    max_sections: only the first n candidates (quick tests). cap_per_level: at most n candidates picked evenly over
    the level, so late drops and climaxes count as much as the opening. Cube sections whose comfortable run needs no
    press are kept at zero_press_cube_keep_rate (0 drops them all, 1 keeps all; keep_zero_press_cube is the same as
    1.0): a few teach which shapes need no press, all of them would flood the set with empty stretches. Which ones
    are kept is decided by keep_by_hash, so every run and every worker keeps the same ones."""
    zp_rate = 1.0 if keep_zero_press_cube else float(zero_press_cube_keep_rate)
    why = Counter()
    band = lvl.get("band")
    if band not in C.BANDS:
        why["band not in schema"] += 1
        return [], why
    fix = fix_flags(lvl)
    cands = []
    if "cube" in modes:
        cands += [("cube", s, sp) for s, sp in cube_candidates(lvl)]
    if "ship" in modes:
        cands += [("ship", s, sp) for s, sp in ship_candidates(lvl)]
    cands.sort(key=lambda c: c[1]["i"])
    if max_sections is not None:
        cands = cands[:max_sections]
    if cap_per_level is not None and len(cands) > cap_per_level:
        why["capped per level"] += len(cands) - cap_per_level
        cands = spread(cands, cap_per_level)
    rows = []
    for mode, sec, spawn in cands:
        why[f"{mode}: candidates"] += 1
        if C.n_steps(sec["length"]) > C.T_MAX:
            why[f"{mode}: longer than {C.T_MAX} steps"] += 1
            continue
        if sec["speed"] not in C.SPEEDS:
            why[f"{mode}: speed not in schema"] += 1
            continue
        lay = layout_of(sec, spawn)
        flags = dict(mini=bool(sec.get("mini")), upside_down=bool(sec.get("upside_down")))
        try:
            tr = trace(lay, mode, sec["speed"], fix, time_limit=time_limit, **flags)
        except Exception as e:  # one broken section must not stop a level
            why[f"{mode}: error {type(e).__name__}"] += 1
            continue
        if tr is None:
            why[f"{mode}: not played"] += 1
            continue
        st = steps_of(tr, sec["length"])
        if mode == "cube" and st["presses"] == 0:
            if not keep_by_hash(f'{lvl.get("level_id")}:{lvl.get("creator")}:{sec["i"]}', zp_rate):
                why["cube: zero presses"] += 1
                continue
            why["cube: zero presses kept"] += 1
        gr = grid_of(sec, lay, tr, st, vocab, pins)
        if gr is None:
            why[f"{mode}: pin outside the vocabulary"] += 1
            continue
        from gdmaker.ir.taxonomy import UNITS_PER_SECOND
        seconds = float(sec.get("seconds") or 0.0) or sec["length"] / UNITS_PER_SECOND[sec["speed"]]
        activity = (st["presses"] + gr["stats"]["hazards_near"]) / max(seconds, 0.1)
        rows.append({"mode": mode, "i": sec["i"], "speed": sec["speed"], "mini": flags["mini"], "sec": sec,
                     "upside": flags["upside_down"], "activity": activity, "st": st, "gr": gr})
        why[f"{mode}: exported"] += 1
    # INT: rank within the level; TR: against the level's previous section
    order = sorted(range(len(rows)), key=lambda j: (rows[j]["activity"], rows[j]["i"]))
    n = len(rows)
    by_i = {r["i"]: r for r in rows}
    all_i = {s_.get("i"): s_ for s_ in lvl.get("sections") or []}
    out = []
    for rank, j in enumerate(order):
        rows[j]["int"] = 3 if n == 1 else 1 + int(round(4 * rank / (n - 1)))
    if smooth_intensity:
        for mode in modes:
            group = [r for r in rows if r["mode"] == mode]
            for r, label in zip(group, relative_intensities([v["activity"] for v in group])):
                r["int"] = label
    for r in rows:
        tr_, why_tr = tr_of(r, by_i.get(r["i"] - 1), all_i.get(r["i"] - 1))
        why[why_tr] += 1
        st = r["st"]
        cond = {"mode": C.MODES.index(r["mode"]), "speed": C.SPEEDS.index(r["speed"]), "band": C.BANDS.index(band),
                "mini": int(r["mini"]), "upside": int(r["upside"]), "int": r["int"] - 1,
                "cad": C.CADS.index(_cad(st["gaps"])), "tr": C.TRS.index(tr_), "entry": C.entry_class(st["yq0"]),
                "length": C.length_class(len(st["dy"]))}
        gr = r["gr"]
        out.append({"mode": r["mode"], "i": r["i"], "cond": [cond[f] for f in C.COND_FIELDS], "yq0": st["yq0"],
                    "dy": st["dy"],
                    "fix": [int(fix[0]), int(fix[1])],
                    "act": st["act"], "clamps": st["clamps"], "presses": st["presses"],
                    "grid": {k: gr[k] for k in ("solid", "pin", "var", "rot", "fx", "fy", "size")},
                    "stats": gr["stats"], "activity": r["activity"], "transition_source": why_tr})
    return out, why


# ---------------------------------------------------------------- writing
GRID_KEYS = ("solid", "pin", "var", "rot", "fx", "fy", "size")


def pack(examples: list[dict]) -> dict:
    """Arrays for one .npz shard: no IDs, no names, no creators."""
    n = len(examples)
    s1_off = np.zeros(n + 1, np.int64)
    s2_off = np.zeros(n + 1, np.int64)
    for j, e in enumerate(examples):
        s1_off[j + 1] = s1_off[j] + len(e["dy"])
        s2_off[j + 1] = s2_off[j] + e["grid"]["solid"].shape[0]
    arr = {"cond": np.array([e["cond"] for e in examples], np.int16).reshape(n, len(C.COND_FIELDS)),
           "yq0": np.array([e["yq0"] for e in examples], np.int16),
           "fix": np.array([e["fix"] for e in examples], np.uint8).reshape(n, 2),       # level physics settings
           "s1_off": s1_off, "s2_off": s2_off,
           "dy": np.concatenate([e["dy"] for e in examples]).astype(np.int8) if n else np.zeros(0, np.int8),
           "act": np.concatenate([e["act"] for e in examples]).astype(np.uint8) if n else np.zeros(0, np.uint8)}
    for k in GRID_KEYS:
        arr[k] = (np.concatenate([e["grid"][k] for e in examples]).astype(np.uint8) if n
                  else np.zeros((0, C.H), np.uint8))
    return arr


def unpack(arr: dict, j: int) -> dict:
    """Example j of a shard: cond, yq0, dy, act, grid arrays [ncol, 40]."""
    a, b = int(arr["s1_off"][j]), int(arr["s1_off"][j + 1])
    c, d = int(arr["s2_off"][j]), int(arr["s2_off"][j + 1])
    return {"cond": arr["cond"][j].tolist(), "yq0": int(arr["yq0"][j]), "fix": tuple(bool(v) for v in arr["fix"][j]),
            "dy": arr["dy"][a:b], "act": arr["act"][a:b],
            "grid": {k: arr[k][c:d] for k in GRID_KEYS}}
