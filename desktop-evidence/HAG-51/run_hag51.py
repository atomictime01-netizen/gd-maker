"""HAG-51 regression check on the 3 flagged HAG-50 cases (pixelland_s00, werq_s00, werq_s03)
testing 4 general, non-hardcoded boundary & step-off variants per case (<= 4 variants each).

Read-only against gd-maker, TASK-012 cached pools, and HAG-45/46/48/50 scratch.
Writes outputs ONLY to C:/Users/atomi/HarnessAgents/hive/agents/mira-mxtw2kso/scratch/HAG-51/.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import math
import os
import sys
import time
from collections import Counter
from dataclasses import replace
from pathlib import Path

os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")

GD_ROOT = Path(r"C:\Users\atomi\OneDrive\Documents\ClaudeCodePro\sonora-root\gd-maker")
HAG45_DIR = Path(r"C:\Users\atomi\HarnessAgents\hive\agents\mira-mxtw2kso\scratch\HAG-45")
HAG46_DIR = Path(r"C:\Users\atomi\HarnessAgents\hive\agents\mira-mxtw2kso\scratch\HAG-46")
HAG50_DIR = Path(r"C:\Users\atomi\HarnessAgents\hive\agents\mira-mxtw2kso\scratch\HAG-50")
OUT_DIR = Path(r"C:\Users\atomi\HarnessAgents\hive\agents\mira-mxtw2kso\scratch\HAG-51")

sys.path.insert(0, str(GD_ROOT))
sys.path.insert(0, str(GD_ROOT / "scripts"))
sys.path.insert(0, str(HAG45_DIR))
sys.path.insert(0, str(HAG46_DIR))
sys.path.insert(0, str(HAG50_DIR))

import numpy as np

from gdmaker import boundaries, playability, sim
from gdmaker.ir import LevelObject, taxonomy
from gdmaker.learned import readability as R
from gdmaker.learned import song_v2 as S
import pilot_hag45 as P45
import pilot_hag46 as P46
import run_hag50 as P50
import s7_readability_compare as SRC
import s7_readability_ranker as RR

B = P45.B
SPEED = P45.SPEED
BAND = P45.BAND
CHECK_TIME_LIMIT = 20.0

FLAGGED_CASES = [
    ("pixelland", 0, 4),
    ("werq", 0, 1),
    ("werq", 3, 7),
]

VARIANTS = [
    ("V1_top_backed", dict(top_backed=True, no_upstream_ext=True, overhang_trim=False, buffer_center_col=False)),
    ("V2_overhang_trim", dict(top_backed=False, no_upstream_ext=False, overhang_trim=True, buffer_center_col=False)),
    ("V3_v1_plus_v2", dict(top_backed=True, no_upstream_ext=True, overhang_trim=True, buffer_center_col=False)),
    ("V4_v3_plus_bufcol", dict(top_backed=True, no_upstream_ext=True, overhang_trim=True, buffer_center_col=True)),
]


def canonicalize_variant(
    piece: dict,
    orig_inputs: list[bool],
    orig_route: list[list[float]],
    orig_activated_objs: list[dict],
    frame: float,
    enter: str,
    leave: str,
    *,
    top_backed: bool,
    no_upstream_ext: bool,
    overhang_trim: bool,
    buffer_center_col: bool,
) -> tuple[dict, dict, dict]:
    """General HAG-50 canonicalizer parameterized by boundary/step-off variant flags (zero hardcoded fixes)."""
    c0, c1 = float(piece["content"][0]), float(piece["content"][1])
    c1_grid = math.floor(c1 / B + 1e-9) * B
    nx = int(round((c1_grid - c0) / B))
    ny = 12

    orig_rects = [tuple(float(v) for v in r) for r in piece["rects"]]
    orig_hazards = [o for o in piece["objects"] if taxonomy.category(o.id) == "hazard"]
    orig_orbs = [o for o in piece["objects"] if taxonomy.category(o.id) == "orb"]
    orig_pads = [o for o in piece["objects"] if taxonomy.category(o.id) == "pad"]
    orig_portals = [
        o for o in piece["objects"]
        if o.id != 1 and taxonomy.category(o.id) not in ("hazard", "orb", "pad")
    ]
    orig_active_keys = {(d["oid"], d["x_world"], d["y"]) for d in orig_activated_objs}

    # 1. 7.5u solid raster + speck prune protecting standing supports
    cell = 7.5
    sub_nx, sub_ny = nx * 4, ny * 4
    sub_grid = np.zeros((sub_nx, sub_ny), dtype=bool)
    for x0, y0, x1, y1 in orig_rects:
        ix0 = max(0, int(math.floor((x0 - c0) / cell + 1e-6)))
        ix1 = min(sub_nx, int(math.ceil((x1 - c0) / cell - 1e-6)))
        iy0 = max(0, int(math.floor(y0 / cell + 1e-6)))
        iy1 = min(sub_ny, int(math.ceil(y1 / cell - 1e-6)))
        if ix1 > ix0 and iy1 > iy0:
            sub_grid[ix0:ix1, iy0:iy1] = True

    lab, ncomp = R.label(sub_grid)
    sizes = np.bincount(lab.ravel(), minlength=ncomp + 1)
    protected_comps: set[int] = set()
    for rx, ry, st in orig_route:
        if st > 0.5 and ry > 16.0:
            iy = int(math.floor((ry - 15.0 - 2.0) / cell))
            if 0 <= iy < sub_ny:
                for dx in (-12.0, 0.0, 12.0):
                    ix = int(math.floor((rx + dx - c0) / cell))
                    if 0 <= ix < sub_nx and lab[ix, iy] > 0:
                        protected_comps.add(int(lab[ix, iy]))

    pruned_sub = np.zeros_like(sub_grid)
    for cid in range(1, ncomp + 1):
        if sizes[cid] >= 16 or cid in protected_comps:
            pruned_sub[lab == cid] = True

    occ = np.zeros((nx, ny), dtype=float)
    top_half_occ = np.zeros((nx, ny), dtype=float)
    right_half_occ = np.zeros((nx, ny), dtype=float)
    for bx in range(nx):
        for by in range(ny):
            block = pruned_sub[bx * 4:(bx + 1) * 4, by * 4:(by + 1) * 4]
            occ[bx, by] = float(np.mean(block))
            top_half_occ[bx, by] = float(np.mean(block[:, 2:4]))
            right_half_occ[bx, by] = float(np.mean(block[2:4, :]))

    # 2. Extract standing runs
    segs = []
    in_st = False
    s0 = 0
    for i, (_rx, _ry, st) in enumerate(orig_route):
        if st > 0.5 and not in_st:
            s0 = i
            in_st = True
        elif st <= 0.5 and in_st:
            segs.append((s0, i - 1))
            in_st = False
    if in_st:
        segs.append((s0, len(orig_route) - 1))

    raw_runs = []
    for i0, i1 in segs:
        cur_y = round((orig_route[i0][1] - 15.0) / 7.5) * 7.5
        run_i0 = i0
        for idx in range(i0 + 1, i1 + 1):
            yr = round((orig_route[idx][1] - 15.0) / 7.5) * 7.5
            if abs(yr - cur_y) >= 1e-3:
                if cur_y >= 15.0:
                    raw_runs.append((run_i0, idx - 1, cur_y))
                cur_y = yr
                run_i0 = idx
        if cur_y >= 15.0:
            raw_runs.append((run_i0, i1, cur_y))

    solid_forbidden = np.zeros((nx, ny), dtype=bool)
    for rx, ry, _st in orig_route:
        px0, px1 = rx - 14.5, rx + 14.5
        py0, py1 = ry - 14.2, ry + 14.5
        bx0 = max(0, int(math.floor((px0 - c0) / B)))
        bx1 = min(nx - 1, int(math.floor((px1 - c0) / B)))
        by0 = max(0, int(math.floor(py0 / B)))
        by1 = min(ny - 1, int(math.floor(py1 / B)))
        for bx in range(bx0, bx1 + 1):
            for by in range(by0, by1 + 1):
                if P45._boxes_overlap(c0 + bx * B, by * B, c0 + (bx + 1) * B, (by + 1) * B, px0, py0, px1, py1):
                    solid_forbidden[bx, by] = True

    active_pad_reserved = np.zeros((nx, ny), dtype=bool)
    for o in orig_pads:
        if P50.obj_key(o) in orig_active_keys:
            bx = int(math.floor((o.x - c0) / B))
            by = int(math.floor(o.y / B))
            if 0 <= bx < nx and 0 <= by < ny:
                active_pad_reserved[bx, by] = True
    floor_pad_reserved = np.zeros((nx, ny), dtype=bool)
    for o in orig_pads:
        if o.y <= 10.0:
            bx = int(math.floor((o.x - c0) / B))
            if 0 <= bx < nx:
                floor_pad_reserved[bx, 0] = True
    pad_reserved = active_pad_reserved | floor_pad_reserved
    can_fill = (~solid_forbidden) & (~pad_reserved)

    def landing_cell_clear(bx: int, by: int, exempt_ticks: set[int]) -> bool:
        if not (0 <= bx < nx and 0 <= by < ny) or pad_reserved[bx, by]:
            return False
        cx0, cy0, cx1, cy1 = c0 + bx * B, by * B, c0 + (bx + 1) * B, (by + 1) * B
        for t, (rx, ry, _st) in enumerate(orig_route):
            if t in exempt_ticks:
                continue
            if P45._boxes_overlap(cx0, cy0, cx1, cy1, rx - 14.5, ry - 14.2, rx + 14.5, ry + 14.5):
                return False
        return True

    def snap_up_cell_clear(bx: int, by_up: int, run_i0: int, run_i1: int, exempt_ticks: set[int]) -> bool:
        if not (0 <= bx < nx and 0 <= by_up < ny) or pad_reserved[bx, by_up]:
            return False
        cx0, cy0, cx1, cy1 = c0 + bx * B, by_up * B, c0 + (bx + 1) * B, (by_up + 1) * B
        for t, (rx, ry, _st) in enumerate(orig_route):
            if t in exempt_ticks:
                continue
            if P45._boxes_overlap(cx0, cy0, cx1, cy1, rx - 5.0, ry - 5.0, rx + 5.0, ry + 5.0):
                return False
            if t < run_i0 - 12 or t > run_i1 + 24:
                if P45._boxes_overlap(cx0, cy0, cx1, cy1, rx - 14.5, ry - 14.2, rx + 14.5, ry + 14.5):
                    return False
        return True

    parsed_runs = []
    for run_i0, run_i1, y_top in raw_runs:
        rx0 = float(orig_route[run_i0][0])
        rx1 = float(orig_route[run_i1][0])
        stepoff_ticks: set[int] = set()
        prev_y = float(orig_route[run_i1][1])
        for t in range(run_i1 + 1, len(orig_route)):
            rx, ry, st = orig_route[t]
            if st > 0.5 or ry > prev_y + 1e-6 or rx > rx1 + B:
                break
            stepoff_ticks.add(t)
            prev_y = float(ry)
        if y_top < 22.5 and len(stepoff_ticks) > 0:
            continue
        raw_right = rx1
        for x0, y0, x1, y1 in orig_rects:
            if x1 >= rx0 - 15.0 and x0 <= rx1 + 15.0 and abs(y1 - y_top) <= 8.0:
                raw_right = max(raw_right, x1)
        parsed_runs.append({
            "i0": run_i0, "i1": run_i1, "y_top": y_top,
            "rx0": rx0, "rx1": rx1, "raw_right": raw_right,
            "stepoff_ticks": stepoff_ticks,
        })

    # Pre-identify floor hazard columns for Option 1 + V2 overhang check
    floor_hazard_open_cols: set[int] = set()
    floor_hazard_all_cols: set[int] = set()
    for o in orig_hazards:
        info = taxonomy.info(o.id)
        rot = int(round(o.rotation)) % 360
        if info is not None and info.radius is not None:
            continue
        if rot == 0 and o.y <= 25.0:
            bx = int(math.floor((o.x - c0) / B))
            if 0 <= bx < nx:
                floor_hazard_all_cols.add(bx)
                if occ[bx, 0] < 0.50:
                    floor_hazard_open_cols.add(bx)

    grid = np.zeros((nx, ny), dtype=bool)
    landing_cells: set[tuple[int, int]] = set()
    retained_support_exemptions: dict[tuple[int, int], set[int]] = {}
    landing_snap_notes = []

    for run in parsed_runs:
        y_top = run["y_top"]
        rx0, rx1 = run["rx0"], run["rx1"]
        exempt = run["stepoff_ticks"]

        by_floor = max(0, int(math.floor((y_top + 0.5) / B)) - 1)
        rem = y_top % B
        want_snap_up = (y_top >= 30.0) and (rem >= 20.0) and (rem <= 29.5)
        by_up = int(math.ceil(y_top / B)) - 1 if want_snap_up else by_floor

        bx_lo = max(0, int(math.floor((rx0 - 12.0 - c0) / B)))
        bx_hi = min(nx - 1, int(math.floor((rx1 + 12.0 - c0) / B)))
        span_cols = list(range(bx_lo, bx_hi + 1))

        def pick_backed(by_target: int, allow_floor_fallback: bool) -> list[int]:
            if top_backed:
                # V1: require raw solid reaching upper half of by_target (or top half of by_floor when snapping up!)
                if allow_floor_fallback:
                    cols = [bx for bx in span_cols if top_half_occ[bx, by_target] > 0.0 or top_half_occ[bx, by_floor] > 0.0]
                else:
                    cols = [bx for bx in span_cols if top_half_occ[bx, by_target] > 0.0]
                if cols:
                    return cols
            if allow_floor_fallback:
                cols = [bx for bx in span_cols if occ[bx, by_target] > 0.0 or occ[bx, by_floor] > 0.0]
            else:
                cols = [bx for bx in span_cols if occ[bx, by_target] > 0.0]
            if cols:
                return cols
            bx_mid = max(0, min(nx - 1, int(math.floor((0.5 * (rx0 + rx1) - c0) / B))))
            return [bx_mid]

        backed_up = pick_backed(by_up, allow_floor_fallback=True)
        used_snap_up = False
        if want_snap_up and by_up < ny and any(snap_up_cell_clear(bx, by_up, run["i0"], run["i1"], exempt) for bx in backed_up):
            by = by_up
            used_snap_up = True
            backed_cols = backed_up
        else:
            by = by_floor
            backed_cols = pick_backed(by_floor, allow_floor_fallback=False)

        # V2 overhang trim (general pre-placement check): if the rightmost backed_col has ZERO occupancy in its
        # right half (raw solid ended >=15u before the block's right edge) AND either (a) len(backed_cols) >= 2
        # with a downstream floor hazard immediately at bx_right+1 (bridging over a spike!), trim bx_right.
        overhang_trimmed_cols = []
        if overhang_trim and len(backed_cols) >= 2:
            bx_r = max(backed_cols)
            if right_half_occ[bx_r, by] == 0.0 and (bx_r + 1) in floor_hazard_all_cols:
                backed_cols = [b for b in backed_cols if b != bx_r]
                overhang_trimmed_cols.append(bx_r)

        is_low_buffer = y_top < 22.5
        placed_cols = []
        retained_via_exemption = []
        for bx in backed_cols:
            ok = (
                landing_cell_clear(bx, by, exempt) if is_low_buffer
                else (snap_up_cell_clear(bx, by, run["i0"], run["i1"], exempt) if used_snap_up else landing_cell_clear(bx, by, exempt))
            )
            if ok:
                grid[bx, by] = True
                landing_cells.add((bx, by))
                placed_cols.append(bx)
                if solid_forbidden[bx, by]:
                    retained_via_exemption.append(bx)
                    own_ticks = set(range(run["i0"], run["i1"] + 1)) if used_snap_up else set()
                    retained_support_exemptions[(bx, by)] = exempt | own_ticks

        # Extend 1-block landing to 2 blocks wide (V1: never protrude upstream bx-1 into an unbacked column!)
        if len(placed_cols) == 1 and not is_low_buffer:
            bx = placed_cols[0]
            ext_dirs = (bx + 1,) if (no_upstream_ext and used_snap_up) else (bx + 1, bx - 1)
            for cand_bx in ext_dirs:
                if no_upstream_ext and cand_bx < bx and occ[cand_bx, by] == 0.0:
                    continue
                if overhang_trim and cand_bx > bx and (cand_bx + 1) in floor_hazard_all_cols and right_half_occ[cand_bx, by] == 0.0:
                    continue
                ok = (
                    snap_up_cell_clear(cand_bx, by, run["i0"], run["i1"], exempt)
                    if used_snap_up else landing_cell_clear(cand_bx, by, exempt)
                )
                if ok:
                    grid[cand_bx, by] = True
                    landing_cells.add((cand_bx, by))
                    placed_cols.append(cand_bx)
                    if solid_forbidden[cand_bx, by]:
                        retained_via_exemption.append(cand_bx)
                        own_ticks = set(range(run["i0"], run["i1"] + 1)) if used_snap_up else set()
                        retained_support_exemptions[(cand_bx, by)] = exempt | own_ticks
                    break

        landing_snap_notes.append({
            "orig_y_top": round(y_top, 2),
            "snapped_y_top": float((by + 1) * B),
            "delta_y": round((by + 1) * B - y_top, 2),
            "used_snap_up_fix1": used_snap_up,
            "is_low_buffer_fix3": is_low_buffer,
            "rx_span": [round(rx0, 1), round(rx1, 1)],
            "raw_right": round(run["raw_right"], 1),
            "backed_cols": backed_cols,
            "placed_cols": sorted(placed_cols),
            "overhang_trimmed_cols": overhang_trimmed_cols,
            "stepoff_ticks_count": len(exempt),
        })

    # Majority fill + Option 1 hazard-aware cohesion fill
    for bx in range(nx):
        for by in range(ny):
            if occ[bx, by] >= 0.50 and can_fill[bx, by]:
                grid[bx, by] = True

    for bx in range(nx):
        for by in (1, 2, 3):
            if grid[bx, by]:
                if bx in floor_hazard_open_cols:
                    continue
                exempt = retained_support_exemptions.get((bx, by), set())
                if all(landing_cell_clear(bx, y_sub, exempt) for y_sub in range(0, by)):
                    for y_sub in range(0, by):
                        grid[bx, y_sub] = True

    for bx in range(nx):
        for by in range(1, ny):
            if not grid[bx, by] or (bx, by) in landing_cells:
                continue
            nbrs = sum(
                1 for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1))
                if 0 <= bx + dx < nx and 0 <= by + dy < ny and grid[bx + dx, by + dy]
            )
            if nbrs == 0:
                grid[bx, by] = False

    # Fix 2: Orbs & Pads
    canon_orbs = [replace(o) for o in orig_orbs]
    canon_pads: list[LevelObject] = []
    dormant_pad_changes: list[dict] = []
    for o in [p for p in orig_pads if P50.obj_key(p) in orig_active_keys]:
        info = taxonomy.info(o.id)
        pad_h = info.height if (info and info.height) else 4.0
        bx = max(0, min(nx - 1, int(math.floor((o.x - c0) / B))))
        new_y = o.y
        by_pad = int(math.floor(o.y / B))
        if 0 <= by_pad < ny and grid[bx, by_pad]:
            top_by = by_pad
            while top_by + 1 < ny and grid[bx, top_by + 1] and (top_by + 1) * B - o.y <= 15.0:
                top_by += 1
            cand_y = (top_by + 1) * B + pad_h / 2.0
            if abs(cand_y - o.y) <= 18.0:
                new_y = cand_y
        canon_pads.append(replace(o, y=new_y))
    for o in [p for p in orig_pads if P50.obj_key(p) not in orig_active_keys]:
        bx = int(math.floor((o.x - c0) / B))
        by = int(math.floor(o.y / B))
        if any(abs(o.x - p.x) < 25.0 and abs(o.y - p.y) < 20.0 for p in canon_pads):
            dormant_pad_changes.append({"oid": o.id, "pos": [round(o.x, 2), round(o.y, 2)], "action": "dropped_dormant_duplicate"})
            continue
        if 0 <= bx < nx and 0 <= by < ny and grid[bx, by]:
            dormant_pad_changes.append({"oid": o.id, "pos": [round(o.x, 2), round(o.y, 2)], "action": "dropped_dormant_buried_in_solid"})
            continue
        canon_pads.append(replace(o))

    # Option 2: Grounded 30x30 oid=8 spikes
    def spike_hurtbox_clear(sx: float, sy: float) -> bool:
        for rx, ry, _st in orig_route:
            if P45._boxes_overlap(sx - 3.5, sy - 6.5, sx + 3.5, sy + 6.5, rx - 14.8, ry - 14.8, rx + 14.8, ry + 14.8):
                return False
        return True

    def grounded_cands_center(bx: int, rot: int, orig_y: float) -> list[float]:
        cands = []
        if rot == 0:
            if not grid[bx, 0]:
                cands.append(15.0)
            for by in range(0, ny - 1):
                if grid[bx, by] and not grid[bx, by + 1]:
                    cands.append((by + 1) * B + 15.0)
        else:
            for by in range(2, ny):
                if grid[bx, by] and not grid[bx, by - 1]:
                    cands.append(by * B - 15.0)
        cands = [y for y in cands if abs(y - orig_y) <= 32.0]
        cands.sort(key=lambda y: abs(y - orig_y))
        return cands

    merged_rects_init = P46.rects_from_grid(grid.tolist(), c0)
    base_non_haz = S.tile_rects(merged_rects_init) + canon_orbs + canon_pads + orig_portals
    base_local = S._level([replace(o, x=o.x - frame) for o in base_non_haz], SPEED, enter)
    base_play = S.play(base_local, orig_inputs)
    base_ticks_ok = len(base_play["views"])
    base_alive = (not base_play["dead"]) and len(base_play["views"]) == len(orig_inputs) + 1

    def spike_ok(sx: float, sy: float, rot: int) -> bool:
        if not spike_hurtbox_clear(sx, sy):
            if base_alive or (base_play["views"] and (base_play["views"][-1][0] + frame) > sx + 45.0):
                sp_obj = LevelObject(8, sx - frame, sy, float(rot))
                test_lvl = S._level([replace(o, x=o.x - frame) for o in base_non_haz] + [sp_obj], SPEED, enter)
                tp = S.play(test_lvl, orig_inputs)
                return (not tp["dead"] and len(tp["views"]) == len(orig_inputs) + 1) if base_alive else (len(tp["views"]) >= base_ticks_ok)
            return False
        if base_alive:
            sp_obj = LevelObject(8, sx - frame, sy, float(rot))
            test_lvl = S._level([replace(o, x=o.x - frame) for o in base_non_haz] + [sp_obj], SPEED, enter)
            tp = S.play(test_lvl, orig_inputs)
            if tp["dead"] or len(tp["views"]) < len(orig_inputs) + 1:
                return False
        return True

    canon_hazards: list[LevelObject] = []
    dropped_reasons = Counter()
    for o in orig_hazards:
        info = taxonomy.info(o.id)
        rot = int(round(o.rotation)) % 360
        if info is not None and info.radius is not None:
            dropped_reasons["saw"] += 1
            continue
        if rot not in (0, 180):
            dropped_reasons["sideways"] += 1
            continue
        bx_near = max(0, min(nx - 1, int(round((o.x - c0 - 15.0) / B))))
        placed = None
        fail_reason = "ungrounded"
        for dbx in (0, -1, 1):
            bx = bx_near + dbx
            if not (0 <= bx < nx):
                continue
            sx = c0 + bx * B + 15.0
            if abs(sx - o.x) > 32.0:
                continue
            y_cands = grounded_cands_center(bx, rot, o.y)
            if not y_cands:
                continue
            if fail_reason == "ungrounded":
                fail_reason = "clearance_blocked"
            for sy in y_cands:
                if any(abs(sx - p.x) < 28.0 and abs(sy - p.y) < 28.0 for p in canon_pads):
                    continue
                if any(abs(sx - h.x) < 29.0 and abs(sy - h.y) < 15.0 for h in canon_hazards):
                    fail_reason = "duplicate_overlap"
                    continue
                if spike_ok(sx, sy, rot):
                    placed = LevelObject(8, sx, sy, float(rot))
                    break
            if placed is not None:
                break
        if placed is not None:
            canon_hazards.append(placed)
        else:
            dropped_reasons[fail_reason] += 1

    def build_from_parts(g_arr: np.ndarray, pads_list: list[LevelObject], haz_list: list[LevelObject]) -> dict:
        m_rects = P46.rects_from_grid(g_arr.tolist(), c0)
        blks = S.tile_rects(m_rects)
        objs = blks + haz_list + canon_orbs + pads_list + orig_portals
        cats = Counter(taxonomy.category(o.id) for o in (haz_list + canon_orbs + pads_list))
        return {
            **piece, "objects": objs, "rects": m_rects, "empty": False,
            "n_content": len(m_rects) + len(haz_list) + len(canon_orbs) + len(pads_list),
            "counts": {
                "solid_rectangles": len(m_rects), "solid_blocks": len(blks),
                "solid_area_blocks": round(sum((r[2] - r[0]) * (r[3] - r[1]) for r in m_rects) / 900.0, 1),
                "hazards": cats.get("hazard", 0), "orbs": cats.get("orb", 0), "pads": cats.get("pad", 0), "other_pins": 0,
            },
        }

    cur_piece = build_from_parts(grid, canon_pads, canon_hazards)

    # Fix 2 runtime check: drop any newly activated dormant pad
    cur_local = S._level([replace(o, x=o.x - frame) for o in cur_piece["objects"]], SPEED, enter)
    cur_play = S.play(cur_local, orig_inputs)
    newly_act = P50.describe_activated(cur_local, cur_play["activated"], frame)
    bad_dormant = [d for d in newly_act if d["category"] == "pad" and (d["oid"], d["x_world"], d["y"]) not in orig_active_keys]
    if bad_dormant:
        bad_keys = {(d["oid"], d["x_world"], d["y"]) for d in bad_dormant}
        kept_pads = []
        for p in canon_pads:
            if P50.obj_key(p) in bad_keys:
                dormant_pad_changes.append({"oid": p.id, "pos": [round(p.x, 2), round(p.y, 2)], "action": "dropped_dormant_newly_activated"})
            else:
                kept_pads.append(p)
        canon_pads = kept_pads
        cur_piece = build_from_parts(grid, canon_pads, canon_hazards)

    non_solids = [o for o in cur_piece["objects"] if o.id != 1]
    cur_eval = P46.eval_same_input(cur_piece, orig_inputs, orig_route, frame, enter, leave)
    minimal_edits: list[dict] = []

    def col_supports_spike(bx: int, by_top: int) -> bool:
        top_y = (by_top + 1) * B
        cx0, cx1 = c0 + bx * B, c0 + (bx + 1) * B
        return any(
            taxonomy.category(o.id) == "hazard" and cx0 - 1.0 <= o.x <= cx1 + 1.0 and abs((o.y - 15.0) - top_y) < 2.0
            for o in non_solids
        )

    # Post-pass 1 (V2 boundary overhang trim on bx==0 thin entry sliver when same_input dies downstream!)
    if overhang_trim and not cur_eval["alive_full_inputs"]:
        death_x = cur_eval["last_x_world"]
        for snap in landing_snap_notes:
            if snap["rx_span"][0] >= death_x or not snap["placed_cols"]:
                continue
            bx_r = max(snap["placed_cols"])
            by_top = int(round(snap["snapped_y_top"] / B)) - 1
            if bx_r == 0 and right_half_occ[0, by_top] == 0.0 and occ[0, by_top] < 0.50 and not col_supports_spike(0, by_top):
                # Step down overhanging thin boundary sliver (0, by_top) -> False (keeping lower support)
                cand_grid = grid.copy()
                cand_grid[0, by_top] = False
                cand_piece = build_from_parts(cand_grid, canon_pads, canon_hazards)
                cand_eval = P46.eval_same_input(cand_piece, orig_inputs, orig_route, frame, enter, leave)
                if (cand_eval["alive_full_inputs"] and cand_eval["resting_at_exit"]) or cand_eval["last_x_world"] > cur_eval["last_x_world"] + 30.0:
                    minimal_edits.append({
                        "rule": "v2_boundary_sliver_stepdown",
                        "reason": f"bx=0 thin sliver (occ={occ[0,by_top]:.2f}, right_half=0) caused death@{death_x:.1f}",
                        "blocks_removed": [[0, by_top]],
                        "blocks_added": [],
                    })
                    grid = cand_grid
                    cur_piece = cand_piece
                    cur_eval = cand_eval
                    break

    # Post-pass 2 (Rule A buffer catch — V4 also checks player-center column bx_center!)
    if not cur_eval["alive_full_inputs"]:
        death_x = cur_eval["last_x_world"]
        for snap in landing_snap_notes:
            if snap["stepoff_ticks_count"] != 0 or snap["rx_span"][0] >= death_x:
                continue
            cand_rows = []
            if snap["is_low_buffer_fix3"]:
                cand_rows.append(0)
            elif snap["delta_y"] < 0:
                by_ceil = int(round(snap["snapped_y_top"] / B))
                if by_ceil < ny:
                    cand_rows.append(by_ceil)
            cand_cols = list(snap["backed_cols"])
            if buffer_center_col:
                bx_c = max(0, min(nx - 1, int(math.floor((snap["rx_span"][0] - c0) / B))))
                if bx_c not in cand_cols:
                    cand_cols.append(bx_c)
            for by_try in cand_rows:
                for bx in cand_cols:
                    if grid[bx, by_try] or not P46.cell_free_of_objects(bx, by_try, c0, non_solids):
                        continue
                    cand_grid = grid.copy()
                    cand_grid[bx, by_try] = True
                    for ys in range(0, by_try):
                        if not cand_grid[bx, ys] and P46.cell_free_of_objects(bx, ys, c0, non_solids):
                            cand_grid[bx, ys] = True
                    cand_piece = build_from_parts(cand_grid, canon_pads, canon_hazards)
                    cand_eval = P46.eval_same_input(cand_piece, orig_inputs, orig_route, frame, enter, leave)
                    if cand_eval["alive_full_inputs"] and cand_eval["resting_at_exit"]:
                        minimal_edits.append({
                            "rule": "buffer_catch_snap" + ("_centercol" if bx not in snap["backed_cols"] else ""),
                            "reason": f"same_input died at x={death_x:.1f} after y_top={snap['orig_y_top']}",
                            "blocks_added": [[bx, by_try]],
                            "blocks_removed": [],
                        })
                        grid = cand_grid
                        cur_piece = cand_piece
                        cur_eval = cand_eval
                        break
                if cur_eval["alive_full_inputs"]:
                    break
            if cur_eval["alive_full_inputs"]:
                break

    # Post-pass 3 (Rule B mid-section / exit upstream align)
    if (not cur_eval["alive_full_inputs"]) or (cur_eval["reached_x_clear"] and not cur_eval["resting_at_exit"]):
        is_exit = cur_eval["alive_full_inputs"]
        limit_x = cur_eval["x_clear_world"] if is_exit else cur_eval["last_x_world"]
        for snap in reversed(landing_snap_notes):
            if snap["rx_span"][0] >= limit_x or not snap["placed_cols"]:
                continue
            by_top = int(round(snap["snapped_y_top"] / B)) - 1
            bx_right = max(snap["placed_cols"])
            overhang = (c0 + (bx_right + 1) * B) - snap["raw_right"]
            if (not is_exit) and overhang <= 15.0:
                continue
            bx_up = bx_right - 1
            if bx_up not in snap["backed_cols"] or bx_up < 0 or grid[bx_up, by_top]:
                continue
            if col_supports_spike(bx_right, by_top):
                continue
            if not P46.cell_free_of_objects(bx_up, by_top, c0, non_solids):
                continue
            if not P46.cell_clear_of_inner_crash_box(bx_up, by_top, c0, orig_route):
                continue
            cand_grid = grid.copy()
            cand_grid[bx_right, by_top] = False
            cand_grid[bx_up, by_top] = True
            cand_piece = build_from_parts(cand_grid, canon_pads, canon_hazards)
            cand_eval = P46.eval_same_input(cand_piece, orig_inputs, orig_route, frame, enter, leave)
            if cand_eval["alive_full_inputs"] and cand_eval["resting_at_exit"]:
                minimal_edits.append({
                    "rule": "phase_upstream_align",
                    "reason": f"{'exit' if is_exit else f'death@{limit_x:.1f}'} overhang={overhang:.1f}u",
                    "blocks_added": [[bx_up, by_top]],
                    "blocks_removed": [[bx_right, by_top]],
                })
                grid = cand_grid
                cur_piece = cand_piece
                cur_eval = cand_eval
                break

    audit = {
        "c0": c0, "c1_grid": c1_grid,
        "dormant_pad_changes": dormant_pad_changes,
        "minimal_edits": minimal_edits,
        "hazards_removed_count": len(orig_hazards) - len(canon_hazards),
        "hazard_dropped_reasons": dict(dropped_reasons),
        "empty_guard_ok": len(cur_piece["rects"]) > 0 and len(canon_hazards) > 0,
    }
    return cur_piece, cur_eval, audit


def main():
    t_start = time.perf_counter()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    png_dir = OUT_DIR / "pngs"
    png_dir.mkdir(parents=True, exist_ok=True)

    run_sha = P50.sha256_file(Path(__file__))
    mem0 = P45.memory_info_gb()
    print(f"[HAG-51] run_hag51.py SHA256={run_sha}, Start RAM={mem0}", flush=True)
    if mem0["free_gb"] < 0.35:
        raise SystemExit(f"ABORT: free RAM too low ({mem0['free_gb']} GB)")

    hag50_m = json.loads((HAG50_DIR / "metrics.json").read_text(encoding="utf-8"))
    pools, judgeds = {}, {}
    for song in ("pixelland", "werq"):
        with gzip.open(P45.POOL_DIR / f"{song}.json.gz", "rt", encoding="utf-8") as f:
            pools[song] = json.load(f)
        judgeds[song] = json.loads((P45.POOL_DIR / "steps" / f"{song}_judged.json").read_text(encoding="utf-8"))["result"]

    frozen = RR.load_frozen(P45.WEIGHTS_DIR)
    v = taxonomy.UNITS_PER_SECOND[SPEED]
    first = S.start_x(SPEED)
    limits = boundaries.load(BAND)

    summary = {
        "schema": "hag51.three_regressions_variants/1",
        "run_hag51_sha256": run_sha,
        "ram_start": mem0,
        "variants_tested": [name for name, _ in VARIANTS],
        "cases": {},
    }

    for song, k, cidx in FLAGGED_CASES:
        sec_key = f"{song}_s{k:02d}"
        cache = pools[song]
        reqs = cache["requests"]
        r = reqs[k]
        lay = cache["candidates"][k][cidx]

        enter, leave = P45.ends(reqs, k)
        a, b = v * r["start"], v * r["end"]
        stand = max(first, a - S.LEAD)
        c0 = math.ceil(max(a, stand + S.LEAD, v * 2.0 if k == 0 else 0.0) / B - 1e-9) * B
        frame = stand - first
        target_p = P45.pace_target(r["cond"], (b - a) / v)

        orig_piece = S.build_piece(lay, r["mode"], a, b, c0, enter, leave)
        orig_res = S._check(orig_piece, r["mode"], SPEED, frame, b, enter, leave, limits, CHECK_TIME_LIMIT)
        assert orig_res["pass"]
        orig_local = S._level([replace(o, x=o.x - frame) for o in orig_piece["objects"]], SPEED, enter)
        orig_inputs = list(orig_res["inputs"])
        orig_play = S.play(orig_local, orig_inputs)
        orig_route = [[float(vw[0]) + frame, float(vw[1]), 1.0 if vw[6] else 0.0] for vw in orig_play["views"]]
        orig_act_objs = P50.describe_activated(orig_local, orig_play["activated"], frame)
        orig_case = P45.piece_to_case(orig_piece, r["mode"], orig_route, f"{sec_key}_orig")
        orig_counts = P45.count_piece_raw(orig_piece, orig_case)
        orig_active_op = [d for d in orig_act_objs if d["category"] in ("orb", "pad")]

        h50_s = hag50_m["sections"][sec_key]
        h48_pb = h50_s["prior_baseline_summary"]
        h50_ck = h50_s["hag50"]["check"]
        h50_sr = h50_s["hag50"]["same_input_replay"]
        h50_cnt = h50_s["hag50"]["counts"]

        case_doc = {
            "song": song, "section_index": k, "baseline_candidate": cidx,
            "orig_presses": orig_res["presses"], "pace_target": round(target_p, 4),
            "orig_pace_gap": round(abs(orig_res["presses"] - target_p), 4),
            "orig_min_window_ms": orig_res["min_window_ms"],
            "orig_hazards": orig_counts["hazards_total"],
            "orig_active_triggers": orig_active_op,
            "hag48_ref": {
                "hazards": h48_pb["hazards_total"],
                "same_alive_rest": h48_pb["same_in_alive"] and h48_pb["same_in_rest"],
                "presses": h48_pb["fresh_presses"], "pace_gap": h48_pb["fresh_pace_gap"],
                "min_win_ms": h48_pb["fresh_min_window_ms"], "taps_under_17": h48_pb["fresh_taps_under_17"],
            },
            "hag50_ref": {
                "hazards": h50_cnt["hazards_total"],
                "same_alive_rest": h50_sr["alive_full_inputs"] and h50_sr["resting_at_exit"],
                "presses": h50_ck["presses"], "pace_gap": h50_ck["pace_gap"],
                "min_win_ms": h50_ck["min_window_ms"],
                "taps_under_17": h50_ck["short_tap"]["taps_under_17_ticks"],
            },
            "variants": {},
        }

        x0_view = float(orig_case["x0"]) - B
        x1_view = float(orig_case["x1"]) + B
        panels_clean = [
            P45.render_shape_correct(
                orig_piece, orig_case,
                f"ORIG (shape-correct) | {sec_key} c{cidx} | haz={orig_counts['hazards_total']} p={orig_res['presses']} win={orig_res['min_window_ms']}ms",
                x0_view, x1_view, notes=False,
            )
        ]
        panels_annot = [
            P45.render_shape_correct(
                orig_piece, orig_case,
                f"ORIG (shape-correct) | {sec_key} c{cidx} | haz={orig_counts['hazards_total']} p={orig_res['presses']} win={orig_res['min_window_ms']}ms",
                x0_view, x1_view, notes=True,
            )
        ]

        print(f"\n=== {sec_key} (orig p={orig_res['presses']} gap={case_doc['orig_pace_gap']:.2f} haz={orig_counts['hazards_total']} | HAG-50 p={h50_ck['presses']} gap={h50_ck['pace_gap']:.2f} haz={h50_cnt['hazards_total']} t17={h50_ck['short_tap']['taps_under_17_ticks']}) ===", flush=True)

        for vname, vflags in VARIANTS:
            canon_piece, same_eval, audit = canonicalize_variant(
                orig_piece, orig_inputs, orig_route, orig_act_objs, frame, enter, leave, **vflags
            )
            same_route = same_eval.pop("route")
            canon_local = same_eval.pop("local")
            same_act = P50.describe_activated(canon_local, set(same_eval["activated_oids"]), frame)
            same_eval["activated_triggers"] = same_act

            same_cm = None
            if same_eval["alive_full_inputs"]:
                cm_inp, tr, cm_ok = playability.comfortable(canon_local, orig_inputs, goal_x=canon_piece["x_clear"] - frame)
                req_wins = [round((p.early_ticks + p.late_ticks + 1) * 1000.0 / 240.0, 1) for p in tr.presses if p.required]
                same_cm = {
                    "ok": bool(cm_ok),
                    "min_required_window_ms": min(req_wins) if req_wins else None,
                    "taps_under_17": P45.verify_short_taps(canon_local, cm_inp, goal_x=canon_piece["x_clear"] - frame)["taps_under_17_ticks"],
                }

            canon_res = S._check(canon_piece, r["mode"], SPEED, frame, b, enter, leave, limits, CHECK_TIME_LIMIT)
            if canon_res["pass"]:
                canon_inputs = list(canon_res["inputs"])
                canon_play = S.play(canon_local, canon_inputs)
                canon_route = [[float(vw[0]) + frame, float(vw[1]), 1.0 if vw[6] else 0.0] for vw in canon_play["views"]]
                canon_tap = P45.verify_short_taps(canon_local, canon_inputs, goal_x=canon_piece["x_clear"] - frame)
                canon_act = P50.describe_activated(canon_local, canon_play["activated"], frame)
                canon_rest = bool(canon_play["views"]) and S.resting(canon_play["views"][-1], SPEED, leave)
            else:
                canon_route = same_route
                canon_tap = None
                canon_act = []
                canon_rest = False

            canon_case = P45.piece_to_case(canon_piece, r["mode"], canon_route, f"{sec_key}_{vname}")
            canon_counts = P45.count_piece_raw(canon_piece, canon_case)
            _, sc_c = SRC.scores_of([canon_case], frozen)

            canon_trig_keys = {(o.id, round(o.x, 1)) for o in canon_piece["objects"] if taxonomy.category(o.id) in ("orb", "pad")}
            active_ok = all((d["oid"], round(d["x_world"], 1)) in canon_trig_keys for d in orig_active_op)
            fresh_gap = round(abs((canon_res.get("presses") or 0) - target_p), 4) if canon_res["pass"] else None
            fresh_t17 = canon_tap["taps_under_17_ticks"] if canon_tap else None

            # Check ALL 6 required HAG-51 criteria simultaneously!
            checks = {
                "whole_1x1_and_oid8": (
                    canon_counts["solid_objects_subblock_scaled"] == 0
                    and canon_counts["hazards_std_30x30_oid8"] == canon_counts["hazards_total"]
                    and canon_counts["hazards_strictly_grounded"] == canon_counts["hazards_total"]
                ),
                "spikes_preserved_ge_hag50": canon_counts["hazards_total"] >= h50_cnt["hazards_total"],
                "active_triggers_preserved": active_ok,
                "orig_replay_alive_and_rest": bool(same_eval["alive_full_inputs"] and same_eval["resting_at_exit"]),
                "cadence_le_orig_gap": (fresh_gap is not None and fresh_gap <= case_doc["orig_pace_gap"] + 1e-6),
                "fresh_pass_fair_active": bool(canon_res["pass"] and canon_res.get("fair") and S.is_active(r["mode"], canon_res)),
                "ordinary_taps_ge_70ms": (fresh_t17 == 0),
            }
            all_criteria_met = all(checks.values())

            vdoc = {
                "flags": vflags,
                "all_criteria_met": all_criteria_met,
                "criteria": checks,
                "solids_1x1": f"{canon_counts['solid_objects_whole_1x1']}/{canon_counts['solid_objects_total']}",
                "hazards_oid8": canon_counts["hazards_total"],
                "hazards_lost": audit["hazards_removed_count"],
                "hazard_dropped_reasons": audit["hazard_dropped_reasons"],
                "same_input": {
                    "alive": same_eval["alive_full_inputs"],
                    "resting_at_exit": same_eval["resting_at_exit"],
                    "last_x": same_eval["last_x_world"],
                    "last_y": same_eval["last_y_world"],
                    "max_abs_dy": same_eval["max_abs_dy_on_shared_ticks"],
                    "activated": same_act,
                    "comfortable": same_cm,
                },
                "fresh_check": {
                    "pass": bool(canon_res["pass"]),
                    "fair": bool(canon_res.get("fair")),
                    "active": bool(canon_res["pass"] and S.is_active(r["mode"], canon_res)),
                    "resting_at_exit": canon_rest,
                    "presses": canon_res.get("presses"),
                    "pace_gap": fresh_gap,
                    "min_window_ms": canon_res.get("min_window_ms"),
                    "taps_under_17": fresh_t17,
                    "tap_min_ms": canon_tap["tap_window_min_ms"] if canon_tap else None,
                    "all_4_tick_taps": canon_tap["all_4_tick_taps_status"] if canon_tap else None,
                    "activated": canon_act,
                },
                "rule_composite_v1": round(float(sc_c["rule_composite_v1"][0]), 4),
                "dormant_pad_changes": audit["dormant_pad_changes"],
                "minimal_edits": audit["minimal_edits"],
            }
            case_doc["variants"][vname] = vdoc

            same_s = "ALIVE+REST" if checks["orig_replay_alive_and_rest"] else (
                "ALIVE/NR" if same_eval["alive_full_inputs"] else f"DEAD@{int(round(same_eval['last_x_world']))}"
            )
            title = (
                f"{vname} | 1x1:{canon_counts['solid_objects_whole_1x1']} oid8:{canon_counts['hazards_total']} | "
                f"orig:{same_s} | _check:p={canon_res.get('presses')} {canon_res.get('min_window_ms')}ms t<17={fresh_t17} "
                f"| ALL={'YES' if all_criteria_met else 'NO'}"
            )
            panels_clean.append(P45.render_shape_correct(canon_piece, canon_case, title, x0_view, x1_view, notes=False))
            panels_annot.append(P45.render_shape_correct(canon_piece, canon_case, title, x0_view, x1_view, notes=True, extra_route=orig_route))

            failed_list = [ck for ck, val in checks.items() if not val]
            print(
                f"  {vname:18s}: 1x1={vdoc['solids_1x1']:5s} haz={canon_counts['hazards_total']:2d} "
                f"orig={same_s:10s} fresh:p={canon_res.get('presses')} gap={fresh_gap:.2f} win={canon_res.get('min_window_ms')}ms "
                f"t<17={fresh_t17} 4t={vdoc['fresh_check']['all_4_tick_taps']} edits={len(audit['minimal_edits'])} "
                f"ALL={all_criteria_met} fails={failed_list}",
                flush=True,
            )

        P45.stack_vertical(panels_clean).save(png_dir / f"{sec_key}_variants_clean.png")
        P45.stack_vertical(panels_annot).save(png_dir / f"{sec_key}_variants_annotated.png")
        summary["cases"][sec_key] = case_doc

    summary["ram_end"] = P45.memory_info_gb()
    summary["elapsed_s"] = round(time.perf_counter() - t_start, 2)
    (OUT_DIR / "metrics.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"\n[HAG-51] COMPLETE in {summary['elapsed_s']}s, RAM_end={summary['ram_end']}", flush=True)


if __name__ == "__main__":
    main()
