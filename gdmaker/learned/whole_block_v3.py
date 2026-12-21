"""Whole-block cube builder, third version (TASK-014). EXPERIMENTAL: nothing imports it but its own runner and tests.

Like ``whole_block_v2`` it draws one cube section straight from a stage-1 route of the s7 model: ordinary 30-unit
blocks and standard spikes (object 8) that stand on the ground or on a block. Two things are different.

1. **The press is placed, not the obstacle.** v2 put the obstacle's column on sixteenths of the section, and the
   press fell wherever that left it: measured, no closer to the song than chance (LEARNED_DESIGN_PLAN §19.4). Here
   every jump gets a moment of the song first (a beat, or the middle between two beats), and the blocks are then
   laid around the place the player is at that moment. The player moves at a fixed speed, so "the player is at x at
   time t" needs no search: x = start + speed * t.
2. **Every press must work as a short tap with room on both sides.** A spike is only kept if the level still plays
   with each nearby press ``MARGIN_TICKS`` earlier and ``MARGIN_TICKS`` later, all presses being 4-tick taps. A
   press the level can be finished without is taken out of the route again.

Where a press may lie in front of each shape was measured in the simulator at 1x (2026-12-20, a 4-tick tap swept
over the take-off; x of the tap relative to the start of the take-off column ``bx``):

    step up one block (wall at bx+2)            -76 .. +45   flight  89 ticks
    one spike on the ground at bx+2             -28 .. +45   flight 103 ticks
    gap of two columns between decks            -63 .. +45   flight 103 ticks
    one block down over a spike at bx+2         -45 .. +45   flight 114 ticks
    two blocks down over spikes                 not a required press: walking off clears them

``IDEAL`` is the middle of each range, so a press anywhere in a column is at least 21 units (16 ticks) inside it.
Two blocks down is not built for that reason. Functions that are the same as v2's are imported from it.
"""
from __future__ import annotations

import math

from gdmaker.ir import LevelObject, taxonomy
from gdmaker.learned import contract_v2 as C
from gdmaker.learned import song_v2 as S
from gdmaker.learned import whole_block_v2 as V2

B = V2.B
SPEED = V2.SPEED
NY = V2.NY
SPIKE_OID = V2.SPIKE_OID
TAP_TICKS = 4
MARGIN_TICKS = 10            # every press also works this much earlier and later (10 ticks = 42 ms)
ACCENT_NEAR_S = 0.035        # a beat "has an accent" when a strong onset lies this close
MAX_HEIGHT = 3

IDEAL = {"step_up": -16.0, "ground_spikes": 8.0, "deck_gap": -9.0, "step_down": 0.0}
# seconds from one press to the next: the flight, the margin, two ticks of standing
GAP_S = {"jump": 0.48, "pad_pink": 0.60, "pad": 0.78, "jump_orb": 0.97}
GAP_STEP_DOWN_S = 0.53       # a step down flies 114 ticks; with less room the deck goes on at its height
SPAN_COLS = {"jump": 6, "pad_pink": 6, "pad": 8, "jump_orb": 10}     # room a kind needs before the exit (as v2)
SLOT_COST = {("beat", True): 0.0, ("beat", False): 0.25, ("half_beat", True): 0.6, ("half_beat", False): 1.0}
MOVE_COST = 0.25             # a route jump moved by one half-beat costs this much, by two four times as much


def press_x(t: float, speed: str = SPEED) -> float:
    """Where the player is at song time ``t`` (seconds): the cube never changes its speed along x."""
    return S.start_x(speed) + taxonomy.UNITS_PER_SECOND[speed] * t


def tick_of(t: float, frame: float, speed: str = SPEED) -> int:
    """The tick of a piece's own replay (tick 0 = the player at ``frame`` + start) that song time ``t`` falls on."""
    v = taxonomy.UNITS_PER_SECOND[speed]
    return int(round((v * t - frame) * 240.0 / v))


def slots(music: dict, x_lo: float, x_hi: float) -> list[dict]:
    """The moments a press may get: every beat and every middle between two beats at which the player is between
    ``x_lo`` and ``x_hi``. ``music``: {"beats": [...], "accents": [...]} in seconds."""
    beats = sorted(float(t) for t in music["beats"])
    accents = [float(t) for t in music.get("accents", [])]
    points = [(t, "beat") for t in beats] + [((p + q) / 2.0, "half_beat") for p, q in zip(beats, beats[1:])]
    out = []
    for t, kind in sorted(points):
        x = press_x(t)
        if x_lo <= x <= x_hi:
            accent = any(abs(q - t) <= ACCENT_NEAR_S for q in accents)
            out.append({"t": t, "x": x, "kind": kind, "accent": accent, "cost": SLOT_COST[(kind, accent)]})
    return out


def _kind(ev: dict) -> str:
    if ev["kind"] == "pad":
        return "pad_pink" if ev["oid"] == 140 else "pad"
    return ev["kind"]


def schedule(events: list[dict], spots: list[dict], fills: int, half_beat: float, col_of, nx: int) -> list[dict] | None:
    """Give every route event and ``fills`` added jumps a slot, in order, at least a flight apart. Cheapest first:
    slots on a beat (with an accent, best), route events close to where the route had them. None: no room."""
    fill = {"kind": "jump", "act": "beat_fill", "step": None, "t": None}
    states = {(0, 0, -1e9): (0.0, [])}
    for s in spots:
        nxt = dict(states)                                           # leaving the slot empty keeps every state
        for (i, f, free), (cost, seq) in states.items():
            if s["t"] < free - 1e-9:
                continue
            options = ([(events[i], False)] if i < len(events) else []) + ([(fill, True)] if f < fills else [])
            for ev, added in options:
                kind = _kind(ev)
                if col_of(s["x"]) + SPAN_COLS[kind] > nx - 2:
                    continue
                moved = 0.0 if added else (s["t"] - ev["t"]) / half_beat
                c = cost + s["cost"] + MOVE_COST * moved * moved
                key = (i + (not added), f + added, round(s["t"] + GAP_S[kind], 6))
                if key not in nxt or c < nxt[key][0]:
                    nxt[key] = (c, seq + [dict(ev, t=s["t"], x=s["x"], slot=s["kind"], accent=s["accent"],
                                               source_t=ev["t"])])
        states = nxt
    done = [v for (i, f, _), v in states.items() if i == len(events) and f == fills]
    return min(done, key=lambda z: z[0])[1] if done else None


def _activated(sim_r: dict, frame: float) -> set:
    objs = sim_r["local"].objects
    return {(int(objs[i].id), round(float(objs[i].x) + frame, 1), round(float(objs[i].y), 1))
            for i in sim_r["play"]["activated"]
            if 0 <= i < len(objs) and taxonomy.category(objs[i].id) in ("orb", "pad")}


def taps(ticks: list[int], n: int) -> list[bool]:
    inputs = [False] * n
    for k in ticks:
        for q in range(max(0, k), min(n, k + TAP_TICKS)):
            inputs[q] = True
    return inputs


def build_whole_block_v3(path: dict, req: dict, a: float, b: float, c0: float, frame: float, music: dict,
                         enter: str = "cube", leave: str = "cube") -> tuple[dict | None, list[bool], dict]:
    """One cube section from a stage-1 route, its presses on the song's beats. ``req["_pace"]`` is the press count
    aimed at; ``music`` as for ``slots``. (piece or None, the intended inputs, an audit). No flat piece on failure."""
    v = taxonomy.UNITS_PER_SECOND[SPEED]
    c1_grid = math.floor((b - S.RESERVE) / B + 1e-9) * B
    nx = int(round((c1_grid - c0) / B))
    if nx < 10:
        return None, [], {"ok": False, "failure_reason": f"grid_too_narrow(nx={nx})"}
    events, ignored = V2.extract_route_events(path, a, c0, nx)
    if not events:
        return None, [], {"ok": False, "failure_reason": "no_usable_stage1_events_in_margin", "ignored_tokens": ignored}

    yq = [int(q) for q in path["yq"]]

    def route_height(x: float) -> int:
        """The route's height in blocks a little after the player passes ``x`` (v2's look-ahead of six steps)."""
        t = int(round((x - a - C.X0 - 7.5) / C.STEP)) + 6
        feet = max(0.0, (yq[max(0, min(len(yq) - 1, t))] - 2) * C.CELL)
        return max(0, min(4, int(round(feet / B))))

    for ev in events:                                               # where the route itself has each event
        ev["x_route"] = c0 + ev["bx"] * B + 10.0
        ev["t"] = (ev["x_route"] - S.start_x(SPEED)) / v
    col_of = lambda x: int(round((x - c0 - 10.0) / B))
    spots = slots(music, c0 + 2 * B, c0 + (nx - 7) * B)
    beats = sorted(float(t) for t in music["beats"])
    gaps = sorted(q - p for p, q in zip(beats, beats[1:]))
    half_beat = gaps[len(gaps) // 2] / 2.0 if gaps else 0.25
    target = int(round(req["_pace"]))
    plan, kept = None, list(events)
    while kept and plan is None:
        need = max(0, target - sum({"jump": 1, "jump_orb": 2, "pad": 0}[e["kind"]] for e in kept))
        for n in range(need, -1, -1):
            plan = schedule(kept, spots, n, half_beat, col_of, nx)
            if plan is not None:
                break
        if plan is None:
            gone = kept.pop()
            ignored.append({"step": gone["step"], "bx": gone["bx"], "act": gone["act"], "reason": "no_musical_slot"})
    if plan is None:
        return None, [], {"ok": False, "failure_reason": "no_musical_slot_for_route_events", "ignored_tokens": ignored,
                          "slots": len(spots)}

    # ---- the terrain, one event after the other, each laid around its press
    col_h = [0] * nx
    pit_cols: set[int] = set()
    triggers: list[LevelObject] = []
    trigger_cols: set[int] = set()
    presses: list[dict] = []
    arcs: list[dict] = []
    used: list[dict] = []
    cur_h, cursor, min_bx = 0, 0, 2

    def note(ev, bx, shape, **more):
        used.append({"kind": ev["kind"], "act": ev["act"], "step": ev["step"], "bx": bx, "shape": shape,
                     "t": round(ev["t"], 4), "slot": ev["slot"], "accent": ev["accent"],
                     "moved_ms": None if ev["source_t"] is None else round((ev["t"] - ev["source_t"]) * 1000, 1), **more})

    def press(ev, kind="jump", **more):
        presses.append({"type": kind, "t": ev["t"], "tick": tick_of(ev["t"], frame), "x_world": ev["x"],
                        "source": "beat_fill" if ev["act"] == "beat_fill" else "stage1", "event": ev["act"],
                        "slot": ev["slot"], "accent": ev["accent"], **more})

    for idx, ev in enumerate(plan):
        nxt_gap = plan[idx + 1]["t"] - ev["t"] if idx + 1 < len(plan) else None
        drop = lambda bx, why: ignored.append({"step": ev["step"], "bx": bx, "act": ev["act"], "reason": why})
        if ev["kind"] == "jump":
            want = ev["h_after"] if ev["act"] != "beat_fill" else route_height(ev["x"])
            if want > cur_h and cur_h < MAX_HEIGHT:
                next_h, shape = cur_h + 1, "step_up"
            elif want < cur_h and (nxt_gap is None or nxt_gap >= GAP_STEP_DOWN_S):
                next_h, shape = cur_h - 1, "step_down"
            else:
                next_h, shape = cur_h, ("ground_spikes" if cur_h == 0 else "deck_gap")
            bx = int(round((ev["x"] - c0 - IDEAL[shape]) / B))
            if bx < min_bx:
                drop(bx, f"no_room_after_previous(min_bx={min_bx})")
                continue
            if bx + 6 > nx - 2:
                drop(bx, "insufficient_exit_runway")
                continue
            for x in range(cursor, bx + 1):
                col_h[x] = cur_h
            if shape == "step_up":
                col_h[bx + 1] = 0
                if cur_h > 0:
                    pit_cols.add(bx + 1)
                land, end = bx + 2, min(nx - 4, bx + 5)
                for x in range(land, end):
                    col_h[x] = next_h
                arcs.append({"spike_cols": [bx + 1] if cur_h == 0 else []})
                cursor, min_bx = end, land + 1
            elif shape == "ground_spikes":
                # one spike under the top of the jump; a second one before or behind it is kept when the taps allow
                arcs.append({"spike_cols": [bx + 2, bx + 3, bx + 1]})
                cursor, min_bx = bx + 4, bx + 5
            elif shape == "deck_gap":
                col_h[bx + 1] = col_h[bx + 2] = 0
                pit_cols.update((bx + 1, bx + 2))
                land, end = bx + 3, min(nx - 4, bx + 6)
                for x in range(land, end):
                    col_h[x] = cur_h
                arcs.append({"spike_cols": [bx + 1, bx + 2]})
                cursor, min_bx = end, land + 1
            else:
                land, end = bx + 1, min(nx - 4, bx + 6)
                for x in range(land, end):
                    col_h[x] = next_h
                arcs.append({"spike_cols": [bx + 2, bx + 1]})        # bx+2 is the one that makes the jump needed
                cursor, min_bx = end, bx + 4
            press(ev, shape=shape, bx=bx)
            note(ev, bx, shape, h_from=cur_h, h_to=next_h)
            cur_h = next_h

        elif ev["kind"] == "jump_orb":
            bx = int(round((ev["x"] - c0 - 10.0) / B))
            orb_oid = ev["orb_oid"]
            gap_w = 5 if orb_oid == 141 else 6
            if bx < min_bx or bx + 10 > nx - 2:
                drop(bx, "no_room_for_orb_jump")
                continue
            for x in range(cursor, bx + 1):
                col_h[x] = cur_h
            pit = list(range(bx + 1, min(nx - 4, bx + 1 + gap_w)))
            for x in pit:
                col_h[x] = 0
            pit_cols.update(pit)
            orb_bx = bx + 2 if orb_oid == 141 else bx + 3
            orb = LevelObject(orb_oid, c0 + orb_bx * B + 15.0, cur_h * B + 66.0)
            triggers.append(orb)
            trigger_cols.add(orb_bx)
            press(ev, shape="orb_jump", bx=bx)
            presses.append({"type": "orb", "t": None, "tick": None, "x_world": orb.x, "y": orb.y, "oid": orb_oid,
                            "source": "stage1", "event": ev["act"], "slot": None, "accent": False, "shape": "orb_jump",
                            "bx": orb_bx})
            next_h = min(cur_h + 1, 2 if orb_oid == 141 else MAX_HEIGHT)
            land, end = bx + 1 + gap_w, min(nx - 4, bx + 4 + gap_w)
            for x in range(land, end):
                col_h[x] = next_h
            arcs.append({"spike_cols": pit})
            note(ev, bx, "orb_jump", h_from=cur_h, h_to=next_h)
            cur_h, cursor, min_bx = next_h, end, land + 1

        else:                                                        # a pad: touched at its slot, not pressed
            oid = ev["oid"]
            bx = int(round((ev["x"] - c0 - 15.0) / B))
            gap_w, dh = {140: (2, 1), 35: (3, 2)}.get(oid, (4, 3))
            if bx < min_bx or bx + SPAN_COLS[_kind(ev)] > nx - 2:
                drop(bx, "no_room_for_pad")
                continue
            for x in range(cursor, bx + 1):
                col_h[x] = cur_h
            triggers.append(LevelObject(oid, c0 + bx * B + 15.0, cur_h * B + float(taxonomy.info(oid).height) / 2.0))
            trigger_cols.add(bx)
            pit = list(range(bx + 1, min(nx - 4, bx + 1 + gap_w)))
            for x in pit:
                col_h[x] = 0
            pit_cols.update(pit)
            next_h = min(cur_h + dh, 4)
            land, end = bx + 1 + gap_w, min(nx - 4, bx + 4 + gap_w)
            for x in range(land, end):
                col_h[x] = next_h
            note(ev, bx, "pad_" + taxonomy.info(oid).type, h_from=cur_h, h_to=next_h)
            cur_h, cursor, min_bx = next_h, end, land + 1

    for x in range(max(0, nx - 4), nx):                              # the last four columns are ground
        col_h[x] = 0
        pit_cols.discard(x)
    for x in range(1, nx - 4):                                       # no platform one block wide
        if col_h[x] > 0 and col_h[x - 1] < col_h[x] and col_h[x + 1] < col_h[x]:
            if x + 1 < nx - 4 and (x + 1) not in pit_cols and (x + 1) not in trigger_cols:
                col_h[x + 1] = col_h[x]
    grid = [[by < col_h[x] for by in range(NY)] for x in range(nx)]
    fail = lambda why, **more: (None, [], {"ok": False, "failure_reason": why, "events_used": used,
                                             "ignored_tokens": ignored, **more})
    if not any(p["type"] == "jump" for p in presses):
        return fail("no_event_could_be_laid")

    # ---- the intended presses: a 4-tick tap at each press's moment; an orb is pressed where the jump passes it
    base = V2.build_piece_from_parts(grid, triggers, a, b, c0, c1_grid, enter, leave)
    n_ticks = int(math.ceil((base["x_clear"] - frame + 180.0) * 240.0 / v)) + 180
    for p in presses:
        if p["type"] != "orb":
            continue
        views = V2._simulate(base, taps([q["tick"] for q in presses if q["tick"] is not None], n_ticks),
                             frame, enter, leave)["views"]
        near = min(range(len(views)), default=None,
                   key=lambda k: (views[k][0] + frame - p["x_world"]) ** 2 + (views[k][1] - p["y"]) ** 2)
        if near is None or math.hypot(views[near][0] + frame - p["x_world"], views[near][1] - p["y"]) > 34.0:
            return fail("orb_not_reached_by_its_jump", orb=p)
        p["tick"], p["t"] = near, (frame + near * v / 240.0 - S.start_x(SPEED)) / v

    def run(objects, ticks):
        piece = V2.build_piece_from_parts(grid, objects, a, b, c0, c1_grid, enter, leave)
        return piece, V2._simulate(piece, taps(ticks, n_ticks), frame, enter, leave)

    def plays(objects, ticks) -> bool:
        _, r = run(objects, ticks)
        want = {(int(o.id), round(o.x, 1), round(o.y, 1)) for o in triggers}
        return bool(r["alive"] and r["resting"] and want <= _activated(r, frame))

    def roomy(objects, ticks, near_x: float | None = None) -> bool:
        """Every press (near ``near_x``, if given) also works MARGIN_TICKS earlier and later."""
        for i, p in enumerate(presses):
            if near_x is not None and abs(p["x_world"] - near_x) > 10 * B:
                continue
            for d in (-MARGIN_TICKS, MARGIN_TICKS):
                if not plays(objects, [t + (d if j == i else 0) for j, t in enumerate(ticks)]):
                    return False
        return True

    ticks = [p["tick"] for p in presses]
    if not plays(triggers, ticks):
        _, r = run(triggers, ticks)
        return fail(f"terrain_intended_replay_failed(alive={r['alive']},rest={r['resting']},last_x={r['last_x']:.1f})")

    # ---- spikes, each kept only if the taps still have their room
    hazards: list[LevelObject] = []
    placed: set[int] = set()
    skipped: list[dict] = []

    def try_spike(bx: int) -> None:
        if not (1 <= bx <= nx - 5) or bx in placed or bx in trigger_cols:
            return
        spike = LevelObject(SPIKE_OID, c0 + bx * B + 15.0, col_h[bx] * B + 15.0, 0.0, False, False, ())
        objects = triggers + hazards + [spike]
        if not plays(objects, ticks):
            skipped.append({"bx": bx, "reason": "blocks_intended_replay"})
        elif not roomy(objects, ticks, spike.x):
            skipped.append({"bx": bx, "reason": f"a_tap_loses_its_{MARGIN_TICKS}_tick_margin"})
        else:
            hazards.append(spike)
            placed.add(bx)

    for arc in arcs:
        for bx in arc["spike_cols"]:
            try_spike(bx)
    for bx in sorted(pit_cols):
        try_spike(bx)
    if not hazards:
        return fail("zero_grounded_spikes_placed", skipped_spike_cols=skipped)

    # ---- a press the piece can be finished without is not a press: take it out of the route
    objects = triggers + hazards
    dropped = []
    for i in range(len(presses) - 1, -1, -1):
        if plays(objects, ticks[:i] + ticks[i + 1:]):
            dropped.append(dict(presses[i], reason="piece_plays_without_it"))
            del presses[i], ticks[i]
    if not presses:
        return fail("no_required_press_left", dropped_presses=dropped, skipped_spike_cols=skipped)
    if not roomy(objects, ticks):
        return fail(f"a_tap_has_under_{MARGIN_TICKS}_ticks_of_margin", dropped_presses=dropped, skipped_spike_cols=skipped)

    piece = V2.build_piece_from_parts(grid, objects, a, b, c0, c1_grid, enter, leave)
    for p in presses:
        p["t"] = round(p["t"], 4)
    return piece, taps(ticks, n_ticks), {
        "ok": True, "c0": c0, "c1_grid": c1_grid, "grid_cols": nx, "events_used": used, "ignored_tokens": ignored,
        "plan_presses": presses, "dropped_presses": dropped, "slots_offered": len(spots),
        "half_beat_s": round(half_beat, 4), "press_count_target": target, "margin_ticks": MARGIN_TICKS,
        "shapes": sorted({e["shape"] for e in used}), "column_heights": col_h,
        "hazards_placed": len(hazards), "placed_spike_cols": sorted(placed), "skipped_spike_cols": skipped,
        "triggers_emitted": [{"oid": int(o.id), "type": taxonomy.info(o.id).type, "x_world": round(o.x, 1),
                              "y": round(o.y, 1)} for o in triggers],
    }
