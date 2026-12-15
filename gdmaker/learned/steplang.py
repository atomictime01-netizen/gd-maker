"""The step language of the learned design generator (docs/LEARNED_DESIGN_PLAN.md §4, step L1).

A cube section is written as the steps the player makes along their path, everything relative to where the player
is, on the clean 30-unit grid. One step is twelve tokens:

    DX:<columns since the last step>   ACT:<jump|fall|orb_<colour>|pad_<colour>>
    LAND:<half blocks up or down to where the player next stands, or air>
    LDX:<columns from the step to the column the player lands in, or -1: the builder finds it>
    SURF:<what they land on>   PIT:<0|1>   HAZ:<hazards under the jump, 0-4>
    CEIL:<rows of headroom over the jump, 0-5, or none>   HANG:<0|1>
    THR:<none|spike|wall>  TDX:<columns to it>  TH:<its height, half blocks from the floor>: what the press saves
        the player from (the section replayed without that press: where they die). A step is only needed if
        something kills the player without it; the threat is that something.

after a prefix ``MODE SPEED BAND MINI GRAV E:<entry height, half blocks> ES:<entry surface>``. Heights are
counted in half blocks (15 units): a floor's top is always on the editor's half-block grid.

**encode** reads a played section of the section dataset: its stored presses are replayed (``data.steps``), every
press becomes a step, and so do the two things the player meets without a press: walking off a ledge (``fall``) and
a pad. What the player never comes near (scenery, block art) is not described.

**decode** builds the section back from its steps. Positions come from the simulator, not from tables: for each step
the section built so far is played with the presses so far (a jump is held until the cube leaves the floor, as a
player holding the button does), the path shows where the player comes down to the landing height, and the landing
floor is put in the column where that happens. Hazards go where the path clears them, an orb where the player is when
the step presses, a ceiling above the path's top, the threat where the press's new path clears it, and spikes
under every gap (on a deck under a high gap) so that falling in kills. So the builder never draws an unreachable
floor, whatever a model
writes; whether the result is fair is still the simulator's call (``fidelity`` here, ``design.check`` later).

Heights: level units (the ground's top is 0); a row is 30 units; the player's feet at level y = world y - 105.

Out of reach for now (``encode`` says so and the section is skipped): sections that start mini or upside down,
gravity flips (blue orbs and pads, the upside-down portal), size/dual/mirror portals inside, dash and spider orbs,
height changes over six blocks, and sections whose stored presses die on replay (a fault of the stored presses).
"""
from __future__ import annotations

import math

from gdmaker.data import steps as st
from gdmaker.ir import taxonomy

BLOCK = 30.0
HALF = 15.0             # heights are counted in half blocks: rated floors often sit at half-block heights
SPIKE = 8
ORB_ID = {"yellow": 36, "pink": 141, "red": 1333, "green": 1022, "black": 1330, "blue": 84}
PAD_ID = {"yellow": 35, "pink": 140, "red": 1332, "blue": 67}
PAD_Y = {"yellow": 2.0, "pink": 2.0, "red": 2.5, "blue": 3.0}     # above the floor (CLAUDE.md, editor snapping)
SURFACES = ["ground", "solid", "deck", "slab", "thick", "none"]
MAX_HAZ = 4
MAX_CEIL = 5
MAX_DX = 40
MAX_TDX = 12             # columns from a press to what it saves the player from
MAX_LDX = 12             # columns from a press to the column the player lands in
MAX_LAND = 12           # half blocks
STEP_TOKENS = 12
SPIKE_CLEAR = 22.0       # feet must be this far above a spike's floor where the player passes over it (hitbox top 21)
HANG_CLEAR = 24.0        # a hanging spike's cell starts this far above the highest feet under it


def surface_of(support: str | None, feet: float) -> str:
    """B1's support labels folded into the language's surfaces."""
    if feet <= st.GROUND_FEET:
        return "ground"
    return {"filled": "solid", "pillar": "solid", "deck": "deck", "bridged": "deck", "slab": "slab",
            "thick_floating": "thick"}.get(support or "", "deck")


# ---------------------------------------------------------------- threats: what a press saves the player from
def threats(sec: dict, fix: tuple[bool, bool]) -> list[dict | None]:
    """For every stored press: replay the section with that press left out and see what kills the player before
    they get three blocks past the next press. {"kind": "spike"|"wall", "x": where, "top": the spike's floor or
    the wall's top (level y)}, or None when nothing does (the press only saves a later one, or nothing)."""
    from gdmaker import playability, sim
    from gdmaker.data.sections import layout_level
    _collide, _fast, lvl, _search = sim._gdgen()
    sub = layout_level(sec, "cube", sec["speed"], fix_gravity_bug=fix[0], fix_radius_collision=fix[1])
    header, objects = sub.sim_input()
    built = lvl.build_level(header, objects, triggers=False)
    built.spawn_y = sec["spawn_y"]
    eng = playability._Engine(sub, ENGINE, built=built)
    presses = sorted(sec["presses"])
    hazards = [o for o in sec["objects"] if taxonomy.category(int(o[0])) == "hazard"]
    out: list[dict | None] = []
    for k in range(len(presses)):
        rest = presses[:k] + presses[k + 1:]
        stop = presses[k + 1][0] + 3 * BLOCK if k + 1 < len(presses) else sec["length"]
        stt = eng.initial()
        j, hold, found = 0, 0, None
        for _tick in range(int(sec["length"]) * 2 + 4000):
            v = eng.view(stt)
            x, feet = v["x"], v["y"] - 105.0
            if v["dead"]:
                near = [o for o in hazards if abs(o[1] - x) <= 30.0 and abs(o[2] - (feet + 15.0)) <= 30.0]
                if near:
                    o = min(near, key=lambda q: abs(q[1] - x) + abs(q[2] - feet - 15.0))
                    found = {"kind": "spike", "x": o[1], "top": o[2] - BLOCK / 2}
                else:
                    walls = [r for r in sec["rects"] if r[0] - 1.0 <= x + 16.0 and r[2] >= x and r[1] < feet + BLOCK - 1.0
                             and r[3] > feet + 1.0]
                    top = max((r[3] for r in walls), default=feet + BLOCK)
                    found = {"kind": "wall", "x": x + 15.0, "top": top}
                break
            if x >= stop:
                break
            if hold == 0 and j < len(rest) and x >= rest[j][0] - 0.01:
                hold = max(1, int(rest[j][1]))
                j += 1
            stt = eng.step(stt, hold > 0)
            hold = max(0, hold - 1)
        out.append(found)
    return out


# ---------------------------------------------------------------- encode: a played section -> steps
def encode(sec: dict, fix: tuple[bool, bool], band: str) -> dict:
    """Steps of one played cube section, or {"error": ...}."""
    for o in sec.get("objects", []):
        # portals that change the play inside the section (the upside-down gravity portal 11, size, dual and
        # mirror portals) come with the later steps; the ones at a section's ends are where it was cut, and the
        # normal-gravity portal (10) changes nothing for a player already the right way up
        cat = taxonomy.category(int(o[0]))
        flips = cat in ("portal_size", "portal_dual", "portal_mirror") or int(o[0]) == 11
        if flips and 45.0 <= o[1] <= sec["length"] - 45.0:
            return {"error": "gravity, size, dual or mirror portal inside (later steps)"}
    r = st.replay_steps(sec, fix, keep_path=True)
    if "error" in r:
        return r
    thr = threats(sec, fix)
    steps, pads, path = r["steps"], r["pads"], r["path"]
    if any(s.get("flipped") for s in steps) or any(p["pad"] == "blue" for p in pads) \
            or any(s["action"] == "orb:blue" for s in steps):
        return {"error": "gravity flips"}
    feet0 = sec["spawn_y"] - 105.0
    h = int(round(feet0 / HALF))
    entry = surface_of(st.support_at(sec["rects"], 15.0, feet0), feet0)
    events: list[dict] = []
    last_x = 0.0
    pad_i = 0

    def feet_path(x0: float, x1: float):
        return [(x, y - 105.0) for x, y in path if x0 <= x <= x1]

    def fall_to(new_h: int, x_from: float, x_to: float, rect_x: float) -> None:
        nonlocal h, last_x
        edge = None
        for x, f in feet_path(x_from, x_to):
            if f < h * HALF - 3.0:
                edge = x - 15.0
                break
        if edge is None:
            edge = x_from
        feet = new_h * HALF
        events.append({"x": edge, "act": "fall", "land": new_h - h, "ldx": -1,
                       "surf": surface_of(st.support_at(sec["rects"], rect_x, feet), feet),
                       "pit": 0, "haz": 0, "ceil": None, "hang": 0, "thr": "none", "tdx": 0, "th": 0})
        h = new_h
        last_x = edge

    for si, s in enumerate(steps):
        x_take = s.get("x_take", s["x"])
        # pads met before this press
        while pad_i < len(pads) and pads[pad_i]["x"] <= x_take:
            p = pads[pad_i]
            pad_i += 1
            land = "air" if p["dh"] is None else int(round(p["dh"] * 2))
            feet = (h + (0 if land == "air" else land)) * HALF
            # where the pad's throw comes down: the first point of the path past the pad that rests at the new height
            pts = feet_path(p["x"] + BLOCK, x_take + BLOCK)
            xl = next((pts[i][0] for i in range(len(pts) - 1)
                       if abs(pts[i][1] - feet) <= 2.0 and abs(pts[i + 1][1] - pts[i][1]) <= 0.5), None)
            pldx = -1 if xl is None else int(math.floor(xl / BLOCK)) - int(math.floor(p["x"] / BLOCK))
            if not 0 <= pldx <= MAX_LDX or land == "air":
                pldx = -1
            events.append({"x": p["x"], "act": f"pad_{p['pad']}", "land": land, "ldx": pldx,
                           "surf": "none" if land == "air" else surface_of(st.support_at(sec["rects"], x_take, feet), feet),
                           "pit": 1, "haz": 0, "ceil": None, "hang": 0, "thr": "none", "tdx": 0, "th": 0})
            if land != "air":
                h += land
            last_x = p["x"]
        frm = int(round(s["from"] * 2))
        if s["action"] == "jump" and frm < h:
            fall_to(frm, last_x, x_take, x_take)
        act = "jump" if s["action"] == "jump" else "orb_" + str(s["action"].split(":", 1)[1])
        if act.startswith("orb_") and act[4:] not in ORB_ID:
            return {"error": f"orb {act} not in the language"}
        if s.get("to") is not None:
            to = int(round(s["to"] * 2))
            land = to - h
            surf = surface_of(s.get("support"), to * HALF)
        else:
            to, land, surf = None, "air", "none"
        ceil = s.get("ceiling")
        ex = x_take if act == "jump" else s["x"]
        t = thr[si] if si < len(thr) else None
        if t is not None:
            tdx = int(math.floor(t["x"] / BLOCK)) - int(math.floor(ex / BLOCK))
            th = int(round((t["top"] - h * HALF) / HALF))
            if not (0 <= tdx <= MAX_TDX) or abs(th) > MAX_LAND:
                t = None
        ldx = -1                                   # -1: the builder finds the landing column itself
        if to is not None and s.get("x_land") is not None:
            ldx = int(math.floor(s["x_land"] / BLOCK)) - int(math.floor(ex / BLOCK))
            if not 0 <= ldx <= MAX_LDX:
                ldx = -1
        events.append({"x": ex, "act": act, "land": land, "ldx": ldx, "surf": surf,
                       "pit": int(bool(s.get("pit"))), "haz": min(MAX_HAZ, int(s.get("hazards_below") or 0)),
                       "ceil": None if ceil is None else min(MAX_CEIL, int(round(ceil))),
                       "hang": int(bool(s.get("hang_hazard"))),
                       "thr": t["kind"] if t else "none", "tdx": tdx if t else 0, "th": th if t else 0})
        if to is not None:
            h = to
        last_x = s.get("x_land", x_take)
    exit_h = int(round((sec.get("exit_y", sec["spawn_y"]) - 105.0) / HALF))
    # a section that ends in the air (after an orb, say) has no floor to walk off
    if exit_h < h and not (events and events[-1]["land"] == "air"):
        fall_to(exit_h, last_x, sec["length"], sec["length"] - 15.0)
    for e in events:
        if isinstance(e["land"], int) and abs(e["land"]) > MAX_LAND:
            return {"error": "height change beyond the language"}
    # columns: each event in the column its x falls in
    prev = 0
    for e in events:
        c = int(math.floor(e.pop("x") / BLOCK))
        e["dx"] = max(0, c - prev)
        if e["dx"] > MAX_DX:
            return {"error": "step longer than the language"}
        prev = c
    return {"prefix": {"mode": "cube", "speed": r["speed"], "band": band, "mini": 0, "grav": "up", "e": int(round(feet0 / HALF)),
                       "es": entry},
            "events": events, "length": sec["length"], "n_presses": len(sec["presses"]),
            "n_orbs": sum(1 for e in events if e["act"].startswith("orb_")),
            "n_pads": sum(1 for e in events if e["act"].startswith("pad_")),
            "seconds": sec["seconds"]}


# ---------------------------------------------------------------- tokens
def tokens(enc: dict) -> list[str]:
    p = enc["prefix"]
    out = [f"MODE:{p['mode']}", f"SPEED:{p['speed']}", f"BAND:{p['band']}", f"MINI:{p['mini']}",
           f"GRAV:{p['grav']}", f"E:{p['e']}", f"ES:{p['es']}"]
    for k, v in (enc.get("music") or {}).items():
        out.append(f"{k}:{v}")
    for e in enc["events"]:
        out += [f"DX:{e['dx']}", f"ACT:{e['act']}", f"LAND:{e['land']}", f"LDX:{e['ldx']}", f"SURF:{e['surf']}",
                f"PIT:{e['pit']}",
                f"HAZ:{e['haz']}", f"CEIL:{'none' if e['ceil'] is None else e['ceil']}", f"HANG:{e['hang']}",
                f"THR:{e['thr']}", f"TDX:{e['tdx']}", f"TH:{e['th']}"]
    return out


def parse(toks: list[str]) -> dict:
    """Tokens back to an encoding (the inverse of ``tokens``)."""
    kv = [t.split(":", 1) for t in toks]
    prefix, music, events = {}, {}, []
    names = {"MODE": "mode", "SPEED": "speed", "BAND": "band", "MINI": "mini", "GRAV": "grav", "E": "e", "ES": "es"}
    i = 0
    while i < len(kv) and kv[i][0] != "DX":
        k, v = kv[i]
        if k in names:
            prefix[names[k]] = int(v) if k in ("MINI", "E") else v
        else:
            music[k] = v
        i += 1
    while i + STEP_TOKENS <= len(kv):
        d = dict(kv[i:i + STEP_TOKENS])
        land = d["LAND"]
        events.append({"dx": int(d["DX"]), "act": d["ACT"], "land": land if land == "air" else int(land),
                       "ldx": int(d["LDX"]),
                       "surf": d["SURF"], "pit": int(d["PIT"]), "haz": int(d["HAZ"]),
                       "ceil": None if d["CEIL"] == "none" else int(d["CEIL"]), "hang": int(d["HANG"]),
                       "thr": d["THR"], "tdx": int(d["TDX"]), "th": int(d["TH"])})
        i += STEP_TOKENS
    out = {"prefix": prefix, "events": events}
    if music:
        out["music"] = music
    return out


# ---------------------------------------------------------------- decode: steps -> a layout
def floor_rects(surf: str, h: int, x0: float, x1: float) -> list[list[float]]:
    if h <= 0 or x1 <= x0 + 0.5:
        return []
    top = h * HALF
    bottom = {"solid": 0.0, "deck": top - BLOCK, "slab": top - BLOCK / 2, "thick": top - 2 * BLOCK}.get(surf, top - BLOCK)
    return [[x0, max(0.0, bottom), x1, top]]


class _Player:
    """Plays a layout from its start with scripted presses and returns the path."""

    def __init__(self, speed: str, fix: tuple[bool, bool], spawn_y: float):
        self.speed, self.fix, self.spawn_y = speed, fix, spawn_y

    def run(self, rects, objects, presses, x_stop: float, max_ticks: int = 20000):
        """``presses``: [(x, kind)]; kind "jump" holds from x until the cube leaves the floor (at most 0.3 s),
        "tap" holds 2 ticks. Returns [(x, feet, on_ground, dead)] per tick."""
        from gdmaker import playability, sim
        from gdmaker.data.sections import layout_level
        _collide, _fast, lvl, _search = sim._gdgen()
        sub = layout_level({"rects": rects, "objects": objects}, "cube", self.speed,
                           fix_gravity_bug=self.fix[0], fix_radius_collision=self.fix[1])
        header, objs = sub.sim_input()
        built = lvl.build_level(header, objs, triggers=False)
        built.spawn_y = self.spawn_y
        eng = playability._Engine(sub, ENGINE, built=built)
        s = eng.initial()
        trace = []
        k, hold, kind, was_ground = 0, 0, None, True
        for _ in range(max_ticks):
            v = eng.view(s)
            x, feet, ground, dead = v["x"], v["y"] - 105.0, bool(v["on_ground"]), bool(v["dead"])
            trace.append((x, feet, ground, dead))
            if dead or x >= x_stop:
                break
            if hold == 0 and k < len(presses) and x >= presses[k][0]:
                kind = presses[k][1]
                hold = 72 if kind == "jump" else 2
                k += 1
            if kind == "jump" and hold > 0 and was_ground and not ground:
                hold = 0                                    # it took off: let go
            was_ground = ground
            s = eng.step(s, hold > 0)
            hold = max(0, hold - 1)
        return trace


def _takeoff(trace, from_x: float, grounded: bool) -> int | None:
    """Index of the first tick in the air after ``from_x``; with ``grounded`` the player must stand first (a jump
    pressed while still in the air from the last one waits for its landing, and leaves from there)."""
    i = next((i for i, q in enumerate(trace) if q[0] >= from_x and (q[2] or not grounded)), None)
    if i is None:
        return None
    return next((j for j in range(i, len(trace)) if not trace[j][2]), None)


def _crossing(trace, from_x: float, target: float, grounded: bool = True):
    """Where the path comes down to ``target`` feet height (or lands) after it left the floor at or past ``from_x``."""
    i0 = _takeoff(trace, from_x, grounded)
    if i0 is None:
        return None
    for i in range(i0 + 1, len(trace)):
        x, f, g, dead = trace[i]
        if dead:
            return None
        if f <= target + 1.0 and (f < trace[i - 1][1] - 1e-6 or g):
            return x
    return None


def decode(enc: dict, speed: str | None = None, fix: tuple[bool, bool] = (True, True),
           length: float | None = None) -> dict:
    """Layout {"rects", "objects", "spawn_y", "length", "notes"} from an encoding."""
    p = enc["prefix"]
    speed = speed or p["speed"]
    h = int(p["e"])
    spawn_y = 105.0 + h * HALF
    player = _Player(speed, fix, spawn_y)
    rects: list[list[float]] = []
    objects: list[list] = []
    presses: list[tuple[float, str]] = []
    notes: list[str] = []
    surf = p["es"] if h > 0 else "ground"
    floor_start: float | None = -60.0
    gap_start: float | None = None          # where the last floor ended while the player is in the air
    c_prev = 0

    pending: list[tuple[float, dict]] = []   # steps ending in the air: their ceiling and hanging hazard wait for
                                             # the next step, which says where the airborne stretch ends

    def place_threat(x0: float, ev: dict, trace, h_now: int) -> None:
        """What the press saves the player from, where the new path clears it: a spike on the floor the player
        would otherwise run into, or a wall of the measured height."""
        if ev.get("thr", "none") == "none" or ev["pit"]:
            return
        c0 = int(math.floor(x0 / BLOCK)) + ev["tdx"]
        top = max(0.0, (h_now + ev["th"]) * HALF)
        for ct in (c0, c0 + 1, c0 - 1, c0 + 2):
            x_lo, x_hi = ct * BLOCK, (ct + 1) * BLOCK
            if x_lo <= x0 - BLOCK / 2:
                continue
            # the cell the new object takes: a spike sits on `top`, a wall fills the floor up to `top`
            y_lo, y_hi = (top, top + BLOCK) if ev["thr"] == "spike" else (h_now * HALF, top)
            if any(r[0] < x_hi - 0.5 and r[2] > x_lo + 0.5 and r[1] < y_hi - 0.5 and r[3] > y_lo + 0.5
                   for r in rects):
                continue
            if ev["thr"] == "spike":
                sc = ct * BLOCK + BLOCK / 2
                over = [q[1] for q in trace if abs(q[0] - sc) <= 19.0 and q[0] > x0 - BLOCK]
                if over and min(over) >= top + SPIKE_CLEAR:
                    objects.append([SPIKE, sc, top + BLOCK / 2, 0, 0, 0, []])
                    return
            elif ev["th"] > 0:
                over = [q[1] for q in trace if x_lo - 15.0 <= q[0] <= x_hi + 15.0 and q[0] > x0 - BLOCK]
                if over and min(over) >= top + 1.0:
                    rects.append([x_lo, h_now * HALF, x_hi, top])
                    return
        notes.append(f"x {x0:.0f}: no room for its {ev['thr']}")

    def frame(x0: float, x1: float, ev: dict, trace) -> None:
        place_threat(x0, ev, trace, h)
        top = max((q[1] for q in trace if x0 - BLOCK <= q[0] <= x1), default=h * HALF)
        if ev["ceil"] is not None:
            y0 = math.ceil((top + BLOCK + ev["ceil"] * BLOCK) / BLOCK) * BLOCK
            rects.append([math.floor(x0 / BLOCK) * BLOCK, y0, (math.floor(x1 / BLOCK) + 1) * BLOCK, y0 + BLOCK])
        if ev["hang"]:
            yb = math.ceil((top + HANG_CLEAR) / BLOCK) * BLOCK
            hx = math.floor(max(trace, key=lambda q: q[1] if x0 <= q[0] <= x1 else -1e9)[0] / BLOCK) * BLOCK + BLOCK / 2
            objects.append([SPIKE, hx, yb + BLOCK / 2, 180, 0, 0, []])
            rects.append([hx - BLOCK / 2, yb + BLOCK, hx + BLOCK / 2, yb + 2 * BLOCK])

    def pit_base(ev: dict, lo: int) -> float:
        """Height (level y) of the spike bed under a gap whose lower floor is ``lo`` half blocks: where the step's
        threat was, if it lies below; else two blocks under the lower floor (the ground for low floors)."""
        if ev.get("thr", "none") != "none" and ev["th"] < 0:
            return max(0.0, (h + ev["th"]) * HALF)
        return max(0.0, math.floor((lo * HALF - 2 * BLOCK) / HALF) * HALF)

    def spike_floor(x0: float, x1: float, trace, base: float = 0.0) -> None:
        """Spikes under a gap, in every column the path clears: a gap is deadly, so the presses and orbs that cross
        it are needed (rated levels and the design generator do the same). Above the ground the spikes stand on
        a one-block deck."""
        for k in range(int(math.ceil(x0 / BLOCK - 1e-6)), int(math.floor(x1 / BLOCK + 1e-6))):
            sc = k * BLOCK + BLOCK / 2
            over = [q[1] for q in trace if abs(q[0] - sc) <= 19.0]
            if over and min(over) >= base + SPIKE_CLEAR:
                objects.append([SPIKE, sc, base + BLOCK / 2, 0, 0, 0, []])
                if base > 0:
                    rects.append([k * BLOCK, base - BLOCK, (k + 1) * BLOCK, base])

    total = sum(e["dx"] for e in enc["events"])
    length = length or (total + 12) * BLOCK

    for e in enc["events"]:
        c = c_prev + e["dx"]
        c_prev = c
        x = c * BLOCK + BLOCK / 2
        act = e["act"]
        end = (c + 1) * BLOCK if act != "fall" else c * BLOCK
        cur = floor_rects(surf, h, floor_start, end) if floor_start is not None else []
        if act.startswith("orb_"):
            # the orb goes where the player is when they reach it
            tr = player.run(rects + cur, objects, presses, x)
            if not tr or tr[-1][3]:
                notes.append(f"col {c}: dies before the orb")
                return {"error": "dies before an orb", "notes": notes}
            feet = tr[-1][1]
            for px, pe in pending:
                frame(px, x, pe, tr)
            pending.clear()
            row_y = round((feet + 15.0) / HALF) * HALF          # where the player's centre is, on the half grid
            objects.append([ORB_ID[act[4:]], x, row_y, 0, 0, 0, []])
            presses.append((x - 6.0, "tap"))
        elif act.startswith("pad_"):
            colour = act[4:]
            objects.append([PAD_ID[colour], x, h * HALF + PAD_Y[colour], 0, 0, 0, []])
        elif act == "jump":
            presses.append((x, "jump"))
        land = e["land"]
        if land == "air":
            rects += cur
            if floor_start is not None:
                gap_start = end
            floor_start = None
            pending.append((x, e))
            continue
        g = h + int(land)
        new_floor = bool(e["pit"]) or act == "fall" or act.startswith("pad_") or floor_start is None
        # where the player comes down to the landing height; for a jump, the take-off may move a little inside its
        # column (the floors stay on the grid) when no column edge lets the player land without hitting its side
        offsets = (0.0, -10.0, 10.0, -5.0, 5.0, -14.0) if act == "jump" else (0.0,)
        b = xc = tr = None
        why = ""
        placed = False
        if (new_floor or g > h) and e.get("ldx", -1) >= 0:
            # the encoded landing column: try floor starts there (and one column either side) with the press moved
            # inside its column, and keep the first the player lands on alive
            cl = c + e["ldx"]
            for bb in (cl * BLOCK, (cl - 1) * BLOCK, (cl + 1) * BLOCK):
                if bb < end - 0.5 and not new_floor:
                    continue
                for off in offsets:
                    if act == "jump":
                        presses[-1] = (x + off, "jump")
                    under = cur if new_floor else floor_rects(surf, h, floor_start, bb)
                    trial = rects + under + floor_rects(e["surf"] if g > 0 else "ground", g, bb, bb + 4 * BLOCK)
                    t2 = player.run(trial, objects, presses, bb + 5 * BLOCK)
                    x_from = x - BLOCK if act == "fall" or act.startswith("pad_") else x + off - 8.0
                    up = _takeoff(t2, x_from, act == "jump")
                    if up is None:
                        continue
                    down = next((q for q in t2[up:] if q[2] or q[3]), None)
                    if down and not down[3] and abs(down[1] - g * HALF) <= 1.0 and down[0] >= bb - 15.0:
                        b, xc, tr, placed = bb, down[0], t2, True
                        break
                if placed:
                    break
        for off in (() if placed else offsets):
            if act == "jump":
                presses[-1] = (x + off, "jump")
            tr = player.run(rects + cur, objects, presses, x + 40 * BLOCK)
            xc = _crossing(tr, x - BLOCK if act in ("fall",) or act.startswith("pad_") else x + off - 8.0, g * HALF,
                           act == "jump")
            if xc is None:
                why = "never comes down"
                continue
            if not (new_floor or g > h):
                break
            b = math.floor(xc / BLOCK) * BLOCK

            def feet_at(xx):
                return next((q[1] for q in tr if q[0] >= xx), -1e9)
            while b <= xc and feet_at(b - 15.0) < g * HALF - 0.5:
                b += BLOCK
            if b <= xc + 14.0:
                break
            why = "no column to land in"
            b = None
        if xc is None or ((new_floor or g > h) and b is None):
            notes.append(f"col {c}: {act} from {h} to {g} (half blocks, pit {e['pit']}): {why}")
            return {"error": "no landing", "notes": notes}
        for px, pe in pending:
            frame(px, x, pe, tr)
        pending.clear()
        if new_floor or g > h:
            if new_floor:
                rects += cur
                if act == "fall" and not e["pit"] and g < h:
                    b = min(b, end)                       # a terrace step down: the lower floor starts at the edge
                gs = gap_start if floor_start is None and gap_start is not None else end
                if b > gs and (h > 0 or g > 0):
                    spike_floor(gs, b, tr, pit_base(e, min(h, g)))
                gap_start = None
            else:
                rects += floor_rects(surf, h, floor_start, b)     # the floor runs on under the jump to the riser
        elif g < h:
            rects += cur
            b = end                                       # a step down without a pit
        else:
            b = floor_start                               # same height, no pit: the floor runs on
        # hazards under the jump, where the path clears them (never inside the landing floor)
        if e["haz"] and not new_floor:
            last_col = int(math.floor(xc / BLOCK))
            if new_floor or g > h:
                last_col = min(last_col, int(b // BLOCK) - 1)
            ok = []
            for k in range(c + 1, last_col + 1):
                base = 0 if e["pit"] else (g if (g < h or k * BLOCK >= b) and g != h else h)
                sc = k * BLOCK + BLOCK / 2
                over = [q[1] for q in tr if abs(q[0] - sc) <= 19.0 and q[0] > x - BLOCK]
                if over and min(over) >= base * HALF + SPIKE_CLEAR:
                    ok.append((k, base))
            if ok:
                apex = max(tr, key=lambda q: q[1] if x <= q[0] <= xc else -1e9)[0]
                best = None
                for i in range(len(ok)):
                    run = [ok[i]]
                    for j in range(i + 1, len(ok)):
                        if ok[j][0] == run[-1][0] + 1 and ok[j][1] == run[0][1] and len(run) < e["haz"]:
                            run.append(ok[j])
                        else:
                            break
                    score = (len(run), -abs((run[0][0] + run[-1][0]) / 2 * BLOCK + 15 - apex))
                    if best is None or score > best[0]:
                        best = (score, run)
                for k, base in best[1]:
                    objects.append([SPIKE, k * BLOCK + BLOCK / 2, base * HALF + BLOCK / 2, 0, 0, 0, []])
                if len(best[1]) < e["haz"]:
                    notes.append(f"col {c}: {len(best[1])} of {e['haz']} hazards fit")
            else:
                notes.append(f"col {c}: no room for hazards")
        frame(x, xc, e, tr)
        floor_start = b
        surf = e["surf"] if g > 0 else "ground"
        h = g
    if floor_start is not None:
        rects += floor_rects(surf, h, floor_start, length + 2 * BLOCK)
    elif gap_start is not None:
        tr = player.run(rects, objects, presses, length)
        spike_floor(gap_start, length + 2 * BLOCK, tr, pit_base({}, h))
    if pending:                                   # steps that end in the air at the section's end
        tr = player.run(rects, objects, presses, length)
        for px, pe in pending:
            frame(px, length, pe, tr)
    return {"rects": rects, "objects": objects, "spawn_y": spawn_y, "length": length, "notes": notes}


# ---------------------------------------------------------------- fidelity: does the rebuilt section play the same
ENGINE = "auto"     # "auto" (C++ core when it loads, else Python), "cpp" or "python"; tests set "python"


def _engine_name() -> str:
    if ENGINE != "auto":
        return ENGINE
    from gdmaker import sim
    return "cpp" if sim._gdgen()[1].available() else "python"


def play(layout: dict, speed: str, fix: tuple[bool, bool], time_limit: float = 30.0, mini: bool = False,
         upside_down: bool = False, want_path: bool = False) -> dict:
    """Search and re-time a layout: {"pass", "presses", "min_window_ms", "orbs", "pads"}; with ``want_path`` also
    "path": [(x, feet)] of the re-timed run, every tick."""
    from gdmaker import playability, sim
    from gdmaker.data.sections import layout_level
    collide, fast, lvl, search_mod = sim._gdgen()
    sub = layout_level(layout, "cube", speed, mini, upside_down, fix_gravity_bug=fix[0], fix_radius_collision=fix[1])
    header, objs = sub.sim_input()
    built = lvl.build_level(header, objs, triggers=False)
    built.spawn_y = layout["spawn_y"]
    goal = layout["length"]
    max_ticks = int(goal / 1.0) + 2400
    if _engine_name() == "cpp":
        res = fast.FastSimulator(built).find_path(goal_x=goal, max_ticks=max_ticks, input_period=1,
                                                  max_frontier=4000, time_limit=time_limit, bucket=True)
    else:                                       # the same search in Python (slow, identical results)
        ps = collide.Simulator(built)
        res = search_mod.find_path(ps.initial_state(), ps.step, goal_x=goal, max_ticks=max_ticks, input_period=1,
                                   max_frontier=4000, key=ps.key, time_limit=time_limit, bucket=ps.bucket)
    if not res.passed:
        return {"pass": False, "max_x": round(res.max_x, 1)}
    com = playability.comfortable(sub, list(res.inputs), goal_x=goal, engine=ENGINE, built=built)
    if com is None:
        return {"pass": True, "presses": None}
    inputs, report, _replays = com
    req = report.required()
    eng = playability._Engine(sub, ENGINE, built=built)
    s = eng.initial()
    seen: set = set()
    path = []
    for k in range(len(inputs) + 4800):
        v = eng.view(s)
        seen |= set(v["activated"])
        if want_path:
            path.append((v["x"], v["y"] - 105.0))
        if v["dead"] or v["x"] >= goal:
            break
        s = eng.step(s, k < len(inputs) and inputs[k])
    cats = [taxonomy.category(built.objects[u].id) for u in seen if u < len(built.objects)]
    out = {"pass": True, "presses": len(req), "min_window_ms": min((q.window_ms for q in req), default=None),
           "orbs": cats.count("orb"), "pads": cats.count("pad")}
    if want_path:
        out["path"] = path
    return out


def fidelity(sec: dict, fix: tuple[bool, bool], band: str) -> dict:
    """Encode a played section, write it as tokens, read it back, rebuild it and play it."""
    enc = encode(sec, fix, band)
    if "error" in enc:
        return {"skip": enc["error"]}
    toks = tokens(enc)
    back = parse(toks)
    lay = decode(back, enc["prefix"]["speed"], fix, enc["length"])
    out = {"tokens": len(toks), "steps": len(enc["events"]), "presses": enc["n_presses"], "orbs": enc["n_orbs"],
           "pads": enc["n_pads"], "speed": enc["prefix"]["speed"], "band": band}
    if "error" in lay:
        out.update({"ok": False, "why": lay["error"], "notes": lay.get("notes", [])[:3]})
        return out
    got = play(lay, enc["prefix"]["speed"], fix)
    out["rebuilt"] = got
    out["notes"] = lay["notes"][:3]
    if not got["pass"]:
        out.update({"ok": False, "why": "rebuilt section not beatable"})
    elif got.get("presses") is None:
        out.update({"ok": False, "why": "no comfortable timing"})
    else:
        same = (abs(got["presses"] - enc["n_presses"]) <= 1 and (got["presses"] > 0 or enc["n_presses"] == 0)
                and got["orbs"] == enc["n_orbs"] and got["pads"] == enc["n_pads"])
        out.update({"ok": bool(same), "why": "ok" if same else "plays differently"})
    out["layout"] = {"rects": lay["rects"], "objects": lay["objects"], "spawn_y": lay["spawn_y"], "length": lay["length"]}
    return out
