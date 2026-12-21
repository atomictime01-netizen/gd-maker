"""HAG-54 isolated implementation of Mira's HAG-52/DESIGN.md:
Direct 30-unit whole-block & grounded oid=8 spike synthesis directly from Stage-1 routes
(zero Stage-2 decoding, zero post-hoc snapping, zero fallback to HAG-50 or EMPTY).
"""
from __future__ import annotations

import math
from collections import Counter
from dataclasses import replace

from gdmaker import playability
from gdmaker.ir import LevelObject, taxonomy
from gdmaker.learned import contract_v2 as C
from gdmaker.learned import song_v2 as S

B = 30.0
SPEED = "1x"
NY = 12
SPIKE_OID = 8

PAD_ACT_TO_OID = {
    "pad_yellow": 35,
    "pad_pink": 140,
    "pad_red": 1332,
}
ORB_ACT_TO_OID = {
    "orb_yellow": 36,
    "orb_pink": 141,
    "orb_red": 1333,
}
UNSUPPORTED_TRIGGER_ACTS = {
    "pad_blue", "pad_other",
    "orb_blue", "orb_green", "orb_black", "orb_dash", "orb_other",
    "grav_flip", "size_flip", "speed_change",
}


def rects_from_grid(grid: list[list[bool]], c0: float) -> list[tuple[float, float, float, float]]:
    """Merge occupied whole-block cells into exact 30u-aligned rectangles (zero sub-block remainders)."""
    nx = len(grid)
    ny = len(grid[0])
    rects_out: list[tuple[float, float, float, float]] = []
    for by in range(ny):
        bx = 0
        while bx < nx:
            if not grid[bx][by]:
                bx += 1
                continue
            s = bx
            while bx < nx and grid[bx][by]:
                bx += 1
            rects_out.append((c0 + s * B, by * B, c0 + bx * B, (by + 1) * B))
    rects_out.sort(key=lambda r: (r[0], r[2], r[1]))
    merged: list[tuple[float, float, float, float]] = []
    for r in rects_out:
        if (
            merged
            and abs(merged[-1][0] - r[0]) < 1e-6
            and abs(merged[-1][2] - r[2]) < 1e-6
            and abs(merged[-1][3] - r[1]) < 1e-6
        ):
            prev = merged[-1]
            merged[-1] = (prev[0], prev[1], prev[2], r[3])
        else:
            merged.append(r)
    return merged


def build_piece_from_parts(
    grid: list[list[bool]],
    non_solids: list[LevelObject],
    a: float,
    b: float,
    c0: float,
    c1_grid: float,
    enter: str = "cube",
    leave: str = "cube",
) -> dict:
    """Build an exact song_v2 piece directly from whole-block grid and active objects."""
    rects = rects_from_grid(grid, c0)
    blocks = S.tile_rects(rects)
    clear = c1_grid + B / 2.0
    cats = Counter(taxonomy.category(o.id) for o in non_solids)
    return {
        "objects": blocks + list(non_solids),
        "rects": rects,
        "content": (c0, c1_grid),
        "x_cut": c1_grid,
        "x_clear": clear,
        "left_out": {},
        "exit_portals": [],
        "empty": len(rects) == 0 and len(non_solids) == 0,
        "n_content": len(rects) + len(non_solids),
        "ship_portal_x": None,
        "counts": {
            "solid_rectangles": len(rects),
            "solid_blocks": len(blocks),
            "solid_area_blocks": round(sum((r[2] - r[0]) * (r[3] - r[1]) for r in rects) / 900.0, 1),
            "hazards": cats.get("hazard", 0),
            "orbs": cats.get("orb", 0),
            "pads": cats.get("pad", 0),
            "other_pins": sum(n for c, n in cats.items() if c not in ("hazard", "orb", "pad")),
        },
    }


def extract_route_events(path: dict, a: float, c0: float, nx: int) -> tuple[list[dict], list[dict]]:
    """Parse Stage-1 path {yq, dy, act} into spaced, reachable 30u grid events + ignored tokens log."""
    yq = [int(v) for v in path["yq"]]
    act_ids = [int(v) for v in path["act"]]
    T = len(act_ids)

    bx_lo = 2          # keep entry >= c0 + 60u (zero c0 boundary slivers)
    bx_hi = nx - 7     # reserve >= 6 blocks at exit for clean descent & ground rest

    def step_bx(t: int) -> int:
        xw = a + C.X0 + C.STEP * t + 7.5
        return int(round((xw - c0) / B))

    def step_h(t: int) -> int:
        feet = max(0.0, (yq[t] - 2) * C.CELL)
        return max(0, min(4, int(round(feet / B))))

    raw_events: list[dict] = []
    ignored_tokens: list[dict] = []

    for t in range(T):
        aname = C.ACTS[act_ids[t]]
        bx = step_bx(t)
        h_here = step_h(t)
        # Look ahead 4..8 steps (~60..120u) for target elevation after jump/trigger
        h_after = step_h(min(T - 1, t + 6))
        if aname == "none" or aname == "press_hold":
            continue
        if aname in UNSUPPORTED_TRIGGER_ACTS:
            ignored_tokens.append({"step": t, "bx": bx, "act": aname, "reason": "unsupported_in_cube_whole_block_v1"})
            continue
        if bx < bx_lo or bx > bx_hi:
            ignored_tokens.append({"step": t, "bx": bx, "act": aname, "reason": "outside_safe_margin"})
            continue
        if aname == "press_start":
            raw_events.append({"kind": "jump", "step": t, "bx": bx, "h_here": h_here, "h_after": h_after, "act": aname})
        elif aname in PAD_ACT_TO_OID:
            raw_events.append({"kind": "pad", "step": t, "bx": bx, "oid": PAD_ACT_TO_OID[aname], "h_here": h_here, "h_after": h_after, "act": aname})
        elif aname in ORB_ACT_TO_OID:
            raw_events.append({"kind": "orb", "step": t, "bx": bx, "oid": ORB_ACT_TO_OID[aname], "h_here": h_here, "h_after": h_after, "act": aname})

    # Merge jump + nearby orb (1..4 blocks ahead) into compound `jump_orb` event
    merged: list[dict] = []
    i = 0
    while i < len(raw_events):
        ev = raw_events[i]
        if (
            ev["kind"] == "jump"
            and i + 1 < len(raw_events)
            and raw_events[i + 1]["kind"] == "orb"
            and 1 <= raw_events[i + 1]["bx"] - ev["bx"] <= 4
        ):
            orb_ev = raw_events[i + 1]
            merged.append({
                "kind": "jump_orb",
                "step": ev["step"],
                "bx": ev["bx"],
                "orb_oid": orb_ev["oid"],
                "orb_act": orb_ev["act"],
                "h_after": orb_ev["h_after"],
                "act": f"press_start+{orb_ev['act']}",
            })
            i += 2
        elif ev["kind"] == "orb":
            # Standalone Stage-1 orb: synthesize takeoff 2 blocks earlier if inside margin
            takeoff_bx = max(bx_lo, ev["bx"] - 2)
            merged.append({
                "kind": "jump_orb",
                "step": ev["step"],
                "bx": takeoff_bx,
                "orb_oid": ev["oid"],
                "orb_act": ev["act"],
                "h_after": ev["h_after"],
                "act": f"synth_jump+{ev['act']}",
            })
            i += 1
        else:
            merged.append(ev)
            i += 1

    # Enforce physical minimum spacing so every landing has >= 2 blocks width and >= 120ms tap window
    spaced: list[dict] = []
    min_next_bx = bx_lo
    for ev in merged:
        if ev["bx"] < min_next_bx:
            ignored_tokens.append({"step": ev["step"], "bx": ev["bx"], "act": ev["act"], "reason": f"too_close_to_prev(min_bx={min_next_bx})"})
            continue
        # Ensure enough room before exit margin for the event's flight + landing
        span_needed = 10 if ev["kind"] == "jump_orb" else (8 if ev["kind"] == "pad" and ev["oid"] != 140 else 6)
        if ev["bx"] + span_needed > nx - 2:
            ignored_tokens.append({"step": ev["step"], "bx": ev["bx"], "act": ev["act"], "reason": "insufficient_exit_runway"})
            continue
        spaced.append(ev)
        min_next_bx = ev["bx"] + span_needed

    return spaced, ignored_tokens


def _simulate(piece: dict, inputs: list[bool], frame: float, enter: str, leave: str, hold_until_x: float | None = None) -> dict:
    loc = S._level([replace(o, x=o.x - frame) for o in piece["objects"]], SPEED, enter)
    sp = S.play(loc, inputs, hold_until_x=hold_until_x, max_ticks=len(inputs) + 1200)
    vws = sp["views"]
    last_x = float(vws[-1][0]) + frame if vws else frame
    alive = (not sp["dead"]) and last_x >= piece["x_clear"] - 1.0
    rest = bool(vws) and len(vws) >= S.REST_TICKS and all(S.resting(v, SPEED, leave) for v in vws[-S.REST_TICKS:])
    return {"play": sp, "local": loc, "alive": alive, "resting": rest, "last_x": last_x, "views": vws}


def _build_intended_inputs(
    piece: dict,
    plan_presses: list[dict],
    frame: float,
    enter: str,
    leave: str,
) -> tuple[list[bool], dict]:
    """Deterministically generate the intended 4-tick tap sequence from planned takeoff/orb x positions
    by rolling the unchanged simulator forward (no sim.search!)."""
    loc = S._level([replace(o, x=o.x - frame) for o in piece["objects"]], SPEED, enter)
    goal_local = piece["x_clear"] - frame + 180.0
    # Estimate total ticks needed to pass clear + settle on ground
    total_ticks = int(math.ceil(goal_local / (taxonomy.UNITS_PER_SECOND[SPEED] / 240.0))) + 180
    inputs = [False] * total_ticks

    # Sort planned presses left-to-right; replay iteratively to lock each press's exact tick
    for pe in plan_presses:
        sp = S.play(loc, inputs, max_ticks=total_ticks)
        vws = sp["views"]
        if not vws:
            break
        target_x_local = pe["x_world"] - frame
        # Find the first tick where player reaches >= target_x_local
        best_t = None
        if pe["type"] == "orb":
            # Pick tick closest in 2D to orb center (within orb hitbox radius ~32u)
            ox_l = pe["x_world"] - frame
            oy = pe["y"]
            best_d2 = 1e18
            for ti, vw in enumerate(vws):
                dx = float(vw[0]) - ox_l
                dy = float(vw[1]) - oy
                d2 = dx * dx + dy * dy
                if d2 < best_d2:
                    best_d2 = d2
                    best_t = ti
            if best_t is None or best_d2 > 34.0 * 34.0:
                best_t = None
        else:
            for ti, vw in enumerate(vws):
                if float(vw[0]) >= target_x_local:
                    best_t = ti
                    break
        if best_t is not None:
            # Release 2 ticks before press if adjacent, then hold 4 ticks (clean standard tap)
            for dt in range(4):
                if best_t + dt < total_ticks:
                    inputs[best_t + dt] = True
            pe["resolved_tick"] = best_t

    sim_res = _simulate(piece, inputs, frame, enter, leave)
    return inputs, sim_res


def build_whole_block_v1(
    path: dict,
    req: dict,
    a: float,
    b: float,
    c0: float,
    frame: float,
    enter: str = "cube",
    leave: str = "cube",
) -> tuple[dict | None, list[bool], dict]:
    """Direct 30u whole-block + grounded oid=8 spike layout builder from a Stage-1 route.

    Returns (piece_or_None, intended_inputs, audit_dict). Never falls back to Stage 2 or EMPTY.
    """
    c1 = b - S.RESERVE
    c1_grid = math.floor(c1 / B + 1e-9) * B
    nx = int(round((c1_grid - c0) / B))
    if nx < 10:
        return None, [], {"ok": False, "failure_reason": f"grid_too_narrow(nx={nx})"}

    events, ignored_tokens = extract_route_events(path, a, c0, nx)
    if not events:
        return None, [], {
            "ok": False,
            "failure_reason": "no_usable_stage1_events_in_margin",
            "ignored_tokens": ignored_tokens,
        }

    # Schedule retained events plus supplemental jumps on a half-beat lattice.
    # Dynamic programming minimizes route displacement and off-beat error.
    target = round(req["_pace"])
    extra = max(0, target - sum({"jump":1,"jump_orb":2,"pad":0}[e["kind"]] for e in events))
    half = (b-a)/16
    for n in range(min(extra,nx//6), 0, -1):
        states = {(0,2):(0,[])}
        for k in range(len(events)+n):
            nxt = {}
            for (i,start),(cost,seq) in states.items():
                for add in (False,True):
                    if (add and k-i>=n) or (not add and i>=len(events)):
                        continue
                    ev = dict(kind="jump",act="beat_fill",step=None,h_after=1) if add else events[i]
                    span = 10 if ev["kind"]=="jump_orb" else 8 if ev["kind"]=="pad" and ev["oid"]!=140 else 6
                    for x in range(start,nx-1-span):
                        phase=(c0+B*x+10-a)/half
                        score=cost+4*(phase-round(phase))**2+0.08*(x-ev.get("bx",x))**2
                        key=(i+int(not add),x+span)
                        if key not in nxt or score<nxt[key][0]:
                            nxt[key]=(score,seq+[dict(ev,bx=x,source_bx=ev.get("bx"))])
            states=nxt
        if states:
            events=min(states.values(),key=lambda z:z[0])[1]
            break

    # --- Step 1: Build direct 30u column elevation map & active trigger objects ---
    col_h = [0] * nx           # solid height in blocks (0 = ground only, h >= 1 -> blocks by=0..h-1)
    pit_cols: set[int] = set() # ground columns under gaps/orbs/pads eligible for grounded floor spikes
    triggers: list[LevelObject] = []
    trigger_cols: set[int] = set()
    plan_presses: list[dict] = []
    jump_arcs: list[dict] = []

    cur_h = 0
    cursor_bx = 0
    last_ev_idx = len(events) - 1

    for idx, ev in enumerate(events):
        bx = ev["bx"]
        is_last = idx == last_ev_idx
        # Extend current platform cleanly up to takeoff column `bx`
        for x in range(cursor_bx, bx + 1):
            col_h[x] = cur_h

        if ev["kind"] == "jump":
            # Clamp standard jump step-up to +1 block (wide >=140ms tap windows!), drop up to -2 blocks
            desired_h = ev["h_after"]
            if is_last:
                desired_h = min(desired_h, 1)  # gentle exit descent to ground
            if desired_h > cur_h:
                next_h = min(cur_h + 1, 3)
            elif desired_h < cur_h:
                next_h = max(0, cur_h - min(2, cur_h - desired_h))
            else:
                next_h = cur_h

            # Takeoff at center of column bx (cube x = c0 + bx*30 + 10)
            takeoff_x = c0 + bx * B + 10.0
            plan_presses.append({"type": "jump", "x_world": takeoff_x, "bx": bx, "cur_h": cur_h, "next_h": next_h})

            if next_h > cur_h:
                # Step-up +1 block: platform starts at bx + 2 (dx=50u -> y_feet ~59u > 30u!), >= 3 blocks wide
                gap_cols = [bx + 1] if cur_h > 0 else []
                for gx in gap_cols:
                    col_h[gx] = 0
                    pit_cols.add(gx)
                if cur_h == 0:
                    col_h[bx + 1] = 0
                land_start = bx + 2
                # Ensure >= 3-block landing width (route_land_min >= 2.0)
                land_end = min(nx - 4, land_start + 3)
                for x in range(land_start, land_end):
                    col_h[x] = next_h
                jump_arcs.append({
                    "bx_takeoff": bx, "bx_land": land_start, "cur_h": cur_h, "next_h": next_h,
                    "needs_spike": False,  # +1 solid wall already makes jump physically required!
                    "optional_spike_cols": [bx + 1] if cur_h == 0 else [],
                })
                cur_h = next_h
                cursor_bx = land_end
            elif next_h == cur_h:
                if cur_h == 0:
                    # Ground jump: grounded oid=8 spike(s) directly under apex at bx + 2 (and bx + 3 if room)
                    col_h[bx + 1] = 0
                    col_h[bx + 2] = 0
                    col_h[bx + 3] = 0
                    jump_arcs.append({
                        "bx_takeoff": bx, "bx_land": bx + 4, "cur_h": 0, "next_h": 0,
                        "needs_spike": True,
                        "spike_cols": [bx + 2, bx + 3],
                    })
                    cursor_bx = bx + 4
                else:
                    # Elevated flat jump across a 2-block spiked gap onto >= 3-block landing at cur_h
                    col_h[bx + 1] = 0
                    col_h[bx + 2] = 0
                    pit_cols.update([bx + 1, bx + 2])
                    land_start = bx + 3
                    land_end = min(nx - 4, land_start + 3)
                    for x in range(land_start, land_end):
                        col_h[x] = cur_h
                    jump_arcs.append({
                        "bx_takeoff": bx, "bx_land": land_start, "cur_h": cur_h, "next_h": cur_h,
                        "needs_spike": True,
                        "spike_cols": [bx + 1, bx + 2],
                    })
                    cursor_bx = land_end
            else:
                # Step-down jump (next_h < cur_h): gap + floor spike under apex makes jump required (not passive walk-off!)
                col_h[bx + 1] = next_h
                col_h[bx + 2] = next_h
                land_start = bx + 3
                land_end = min(nx - 4, land_start + 3)
                for x in range(land_start, land_end):
                    col_h[x] = next_h
                jump_arcs.append({
                    "bx_takeoff": bx, "bx_land": land_start, "cur_h": cur_h, "next_h": next_h,
                    "needs_spike": True,
                    "spike_cols": [bx + 1, bx + 2],
                })
                cur_h = next_h
                cursor_bx = land_end

        elif ev["kind"] == "jump_orb":
            # Orb gap >= 6 blocks (180u > 132.4u max flat jump) for Yellow/Red, 5 blocks (150u) for Pink!
            orb_oid = ev["orb_oid"]
            gap_w = 5 if orb_oid == 141 else 6
            for gx in range(bx + 1, min(nx - 4, bx + 1 + gap_w)):
                col_h[gx] = 0
                pit_cols.add(gx)
            orb_bx = bx + 2 if orb_oid == 141 else bx + 3
            orb_x = c0 + orb_bx * B + 15.0
            orb_y = cur_h * B + 66.0  # right on cube jump apex (feet ~62u, center ~77u)
            triggers.append(LevelObject(orb_oid, orb_x, orb_y))
            trigger_cols.add(orb_bx)

            takeoff_x = c0 + bx * B + 10.0
            plan_presses.append({"type": "jump", "x_world": takeoff_x, "bx": bx, "cur_h": cur_h, "next_h": cur_h})
            plan_presses.append({"type": "orb", "x_world": orb_x, "y": orb_y, "bx": orb_bx, "oid": orb_oid})

            # Far landing platform after orb gap (>= 3 blocks wide)
            if orb_oid == 141:
                next_h = min(cur_h + 1, 2) if not is_last else min(cur_h, 1)
            else:
                next_h = min(cur_h + 1, 3) if not is_last else min(cur_h, 1)
            land_start = bx + 1 + gap_w
            land_end = min(nx - 4, land_start + 3)
            for x in range(land_start, land_end):
                col_h[x] = next_h
            jump_arcs.append({
                "bx_takeoff": bx, "bx_land": land_start, "cur_h": cur_h, "next_h": next_h,
                "needs_spike": True,
                "spike_cols": list(range(bx + 1, min(nx - 4, bx + 1 + gap_w))),
            })
            cur_h = next_h
            cursor_bx = land_end

        elif ev["kind"] == "pad":
            pad_oid = ev["oid"]
            pinfo = taxonomy.info(pad_oid)
            pad_x = c0 + bx * B + 15.0
            pad_y = cur_h * B + float(pinfo.height) / 2.0
            triggers.append(LevelObject(pad_oid, pad_x, pad_y))
            trigger_cols.add(bx)

            # Spiked gap after pad into elevated landing strictly inside measured pad arc
            if pad_oid == 140:  # PinkPad (max_dy=1.84b, land_dx=3.23b)
                gap_w, dh = 2, 1
            elif pad_oid == 35:  # YellowPad (max_dy=4.38b, land_dx=5.48b)
                gap_w, dh = 3, (2 if not is_last else 1)
            else:  # RedPad (max_dy=6.87b, land_dx=7.12b)
                gap_w, dh = 4, (3 if not is_last else 2)

            for gx in range(bx + 1, min(nx - 4, bx + 1 + gap_w)):
                col_h[gx] = 0
                pit_cols.add(gx)
            next_h = min(cur_h + dh, 4)
            land_start = bx + 1 + gap_w
            land_end = min(nx - 4, land_start + 3)
            for x in range(land_start, land_end):
                col_h[x] = next_h
            cur_h = next_h
            cursor_bx = land_end

    # Ensure clean exit descent: final 4 columns [nx-4..nx-1] strictly at ground (h = 0)
    for x in range(max(0, nx - 4), nx):
        col_h[x] = 0
        pit_cols.discard(x)

    # Enforce minimum 2-block width on any isolated 1-block elevated column
    for x in range(1, nx - 4):
        if col_h[x] > 0 and col_h[x - 1] < col_h[x] and col_h[x + 1] < col_h[x]:
            if x + 1 < nx - 4 and (x + 1) not in pit_cols and (x + 1) not in trigger_cols:
                col_h[x + 1] = col_h[x]

    # Build grounded whole-block solid grid (by = 0..col_h[bx]-1)
    grid = [[False] * NY for _ in range(nx)]
    for bx in range(nx):
        for by in range(col_h[bx]):
            grid[bx][by] = True

    # --- Step 2: Replay intended press sequence on terrain + triggers (verify alive + 100% active triggers) ---
    base_piece = build_piece_from_parts(grid, triggers, a, b, c0, c1_grid, enter, leave)
    intended_inputs, base_sim = _build_intended_inputs(base_piece, plan_presses, frame, enter, leave)
    if not (base_sim["alive"] and base_sim["resting"]):
        return None, intended_inputs, {
            "ok": False,
            "failure_reason": f"terrain_intended_replay_failed(alive={base_sim['alive']},rest={base_sim['resting']},last_x={base_sim['last_x']:.1f})",
            "events": events,
            "ignored_tokens": ignored_tokens,
        }

    # Verify 100% of emitted triggers are activated on intended_inputs (zero dormant triggers!)
    act_indices = base_sim["play"]["activated"]
    base_loc_objs = base_sim["local"].objects
    activated_trigger_keys = {
        (int(base_loc_objs[idx].id), round(float(base_loc_objs[idx].x) + frame, 1), round(float(base_loc_objs[idx].y), 1))
        for idx in act_indices
        if 0 <= idx < len(base_loc_objs) and taxonomy.category(base_loc_objs[idx].id) in ("orb", "pad")
    }
    dormant_triggers = [
        {"oid": int(o.id), "x_world": round(o.x, 1), "y": round(o.y, 1)}
        for o in triggers
        if (int(o.id), round(o.x, 1), round(o.y, 1)) not in activated_trigger_keys
    ]
    if dormant_triggers:
        return None, intended_inputs, {
            "ok": False,
            "failure_reason": "emitted_trigger_not_activated_on_intended_route",
            "dormant_triggers": dormant_triggers,
            "events": events,
            "ignored_tokens": ignored_tokens,
        }

    # --- Step 3: Place strictly grounded 30x30 oid=8 spikes under jump arcs & pits ---
    # Every spike sits centered on a whole-block column (c0 + bx*30 + 15, col_h[bx]*30 + 15, rot=0),
    # validated by unchanged S.play() + playability.comfortable() (>= 100ms window per required press!).
    hazards: list[LevelObject] = []
    placed_spike_cols: set[int] = set()
    skipped_spike_cols: list[dict] = []

    def try_add_spike(bx: int, min_win_ms: float = 100.0) -> bool:
        if not (1 <= bx <= nx - 5):
            return False
        if bx in placed_spike_cols or bx in trigger_cols:
            return False
        # Do not place a spike immediately on a pad's column or directly touching a +1 vertical step face
        sy = col_h[bx] * B + 15.0
        cand_spk = LevelObject(SPIKE_OID, c0 + bx * B + 15.0, sy, 0.0, False, False, ())
        cand_objs = triggers + hazards + [cand_spk]
        cand_piece = build_piece_from_parts(grid, cand_objs, a, b, c0, c1_grid, enter, leave)
        sim_r = _simulate(cand_piece, intended_inputs, frame, enter, leave)
        if not (sim_r["alive"] and sim_r["resting"]):
            skipped_spike_cols.append({"bx": bx, "reason": "blocks_intended_replay"})
            return False
        # Verify all triggers remain active
        loc_o = sim_r["local"].objects
        act_k = {
            (int(loc_o[idx].id), round(float(loc_o[idx].x) + frame, 1), round(float(loc_o[idx].y), 1))
            for idx in sim_r["play"]["activated"]
            if 0 <= idx < len(loc_o) and taxonomy.category(loc_o[idx].id) in ("orb", "pad")
        }
        if not all((int(o.id), round(o.x, 1), round(o.y, 1)) in act_k for o in triggers):
            skipped_spike_cols.append({"bx": bx, "reason": "breaks_trigger_activation"})
            return False
        # Verify comfortable timing window stays >= min_win_ms (well above 70ms/17-tick short-tap floor!)
        com = playability.comfortable(sim_r["local"], intended_inputs, goal_x=cand_piece["x_clear"] - frame + 1.0)
        if com is None:
            skipped_spike_cols.append({"bx": bx, "reason": "comfortable_none"})
            return False
        req_presses = com[1].required()
        if any(q.window_ms < min_win_ms for q in req_presses):
            min_w = min(q.window_ms for q in req_presses)
            skipped_spike_cols.append({"bx": bx, "reason": f"tightens_window({min_w:.1f}ms<{min_win_ms}ms)"})
            return False
        hazards.append(cand_spk)
        placed_spike_cols.add(bx)
        return True

    # 3a. Place required jump-arc spikes first (apex column first, then optional 2nd spike for cluster)
    for arc in jump_arcs:
        cols_to_try = arc.get("spike_cols", []) + arc.get("optional_spike_cols", [])
        for bx in cols_to_try:
            try_add_spike(bx, min_win_ms=105.0)

    # 3b. Fill remaining pit columns (under pads/orbs/elevated gaps) with grounded floor spikes
    for bx in sorted(pit_cols):
        try_add_spike(bx, min_win_ms=105.0)

    final_piece = build_piece_from_parts(grid, triggers + hazards, a, b, c0, c1_grid, enter, leave)
    if not hazards:
        return None, intended_inputs, {
            "ok": False,
            "failure_reason": "zero_grounded_spikes_placed",
            "events": events,
            "ignored_tokens": ignored_tokens,
            "skipped_spike_cols": skipped_spike_cols,
        }

    # Check beat alignment of planned presses (8-beat phrase grid)
    beat_period_x = (b - a) / 8.0
    beat_offsets_blocks = [
        round(min(abs(pe["x_world"] - (a + i * beat_period_x)) for i in range(9)) / B, 2)
        for pe in plan_presses
    ]

    audit = {
        "ok": True,
        "c0": c0,
        "c1_grid": c1_grid,
        "grid_cols": nx,
        "events_used": events,
        "ignored_tokens": ignored_tokens,
        "plan_presses": plan_presses,
        "beat_offsets_blocks": beat_offsets_blocks,
        "hazards_placed": len(hazards),
        "placed_spike_cols": sorted(placed_spike_cols),
        "skipped_spike_cols": skipped_spike_cols,
        "triggers_emitted": [
            {"oid": int(o.id), "type": taxonomy.info(o.id).type, "x_world": round(o.x, 1), "y": round(o.y, 1)}
            for o in triggers
        ],
    }
    return final_piece, intended_inputs, audit
