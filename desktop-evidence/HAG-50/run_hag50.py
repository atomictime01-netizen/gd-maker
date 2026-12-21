"""HAG-50 validation of HAG-49 Fixes 1-3 and Hazard Retention Options 1-2 across ALL 12
TASK-012 cached baseline cube sections (8 Pixelland + 4 Werq).

Single serial pass, zero tuning, full 1x1 squares and standard grounded 30x30 oid=8 spikes only.
Read-only against gd-maker, TASK-012 cached pools, and HAG-45/46/48/49 scratch.
Writes outputs ONLY to C:/Users/atomi/HarnessAgents/hive/agents/mira-mxtw2kso/scratch/HAG-50/.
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
HAG48_DIR = Path(r"C:\Users\atomi\HarnessAgents\hive\agents\mira-mxtw2kso\scratch\HAG-48")
OUT_DIR = Path(r"C:\Users\atomi\HarnessAgents\hive\agents\mira-mxtw2kso\scratch\HAG-50")

sys.path.insert(0, str(GD_ROOT))
sys.path.insert(0, str(GD_ROOT / "scripts"))
sys.path.insert(0, str(HAG45_DIR))
sys.path.insert(0, str(HAG46_DIR))

import numpy as np

from gdmaker import boundaries, playability, sim
from gdmaker.ir import LevelObject, taxonomy
from gdmaker.learned import readability as R
from gdmaker.learned import song_v2 as S
import pilot_hag45 as P45
import pilot_hag46 as P46
import s7_readability_compare as SRC
import s7_readability_ranker as RR

B = P45.B
SPEED = P45.SPEED
BAND = P45.BAND
CHECK_TIME_LIMIT = 20.0

ALL_12_CUBES = [
    ("pixelland", 0, 4),
    ("pixelland", 1, 1),
    ("pixelland", 2, 7),
    ("pixelland", 3, 1),
    ("pixelland", 4, 1),
    ("pixelland", 5, 0),
    ("pixelland", 6, 3),
    ("pixelland", 7, 5),
    ("werq", 0, 1),
    ("werq", 1, 4),
    ("werq", 2, 0),
    ("werq", 3, 7),
]


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def obj_key(o: LevelObject, x_shift: float = 0.0) -> tuple:
    return (int(o.id), round(float(o.x) + x_shift, 2), round(float(o.y), 2))


def describe_activated(local_level, activated_indices: set[int], frame: float) -> list[dict]:
    out = []
    for idx in sorted(activated_indices):
        if 0 <= idx < len(local_level.objects):
            o = local_level.objects[idx]
            info = taxonomy.info(o.id)
            out.append({
                "oid": int(o.id),
                "category": taxonomy.category(o.id),
                "type": info.type if info else "Unknown",
                "x_world": round(float(o.x) + frame, 2),
                "y": round(float(o.y), 2),
            })
    return out


def canonicalize_hag50(
    piece: dict,
    orig_inputs: list[bool],
    orig_route: list[list[float]],
    orig_activated_objs: list[dict],
    frame: float,
    enter: str,
    leave: str,
) -> tuple[dict, dict]:
    """Implements HAG-49 Fixes 1-3 + Hazard Retention Options 1-2 (100% 1x1 squares, 100% grounded oid=8 spikes)."""
    c0, c1 = float(piece["content"][0]), float(piece["content"][1])
    c1_grid = math.floor(c1 / B + 1e-9) * B
    nx = int(round((c1_grid - c0) / B))
    ny = 12  # 0..360u

    orig_rects = [tuple(float(v) for v in r) for r in piece["rects"]]
    orig_hazards = [o for o in piece["objects"] if taxonomy.category(o.id) == "hazard"]
    orig_orbs = [o for o in piece["objects"] if taxonomy.category(o.id) == "orb"]
    orig_pads = [o for o in piece["objects"] if taxonomy.category(o.id) == "pad"]
    orig_portals = [
        o for o in piece["objects"]
        if o.id != 1 and taxonomy.category(o.id) not in ("hazard", "orb", "pad")
    ]

    orig_active_keys = {(d["oid"], d["x_world"], d["y"]) for d in orig_activated_objs}

    # 1. Build 7.5u raw solid raster to prune <1-block stray specks (protecting standing supports)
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
    pruned_speck_comps = 0
    for cid in range(1, ncomp + 1):
        if sizes[cid] >= 16 or cid in protected_comps:
            pruned_sub[lab == cid] = True
        else:
            pruned_speck_comps += 1

    occ = np.zeros((nx, ny), dtype=float)
    for bx in range(nx):
        for by in range(ny):
            occ[bx, by] = float(np.mean(pruned_sub[bx * 4:(bx + 1) * 4, by * 4:(by + 1) * 4]))

    # 2. Extract standing sub-runs (Fix 3: include >=15.0u when brief/buffer landing stepoff_ticks==0!)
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

    # Build strict global solid_forbidden mask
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
                if P45._boxes_overlap(
                    c0 + bx * B, by * B, c0 + (bx + 1) * B, (by + 1) * B,
                    px0, py0, px1, py1,
                ):
                    solid_forbidden[bx, by] = True

    # Fix 2: pad_reserved protects ACTIVE pads unconditionally; dormant pads only reserve cells if NOT
    # buried beneath an elevated standing roof (so Fix 1 can snap 112.5 -> 120.0 cleanly in werq_s00).
    active_pad_reserved = np.zeros((nx, ny), dtype=bool)
    for o in orig_pads:
        if obj_key(o) in orig_active_keys:
            bx = int(math.floor((o.x - c0) / B))
            by = int(math.floor(o.y / B))
            if 0 <= bx < nx and 0 <= by < ny:
                active_pad_reserved[bx, by] = True

    # Also reserve floor cells for dormant floor pads (y <= 10.0) so we don't bury visible floor pads like s05's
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
        """Fix 1 approach-safety guard for <=10u nearest-grid snap-up:
        - Must never collide with inner 9x9 lethal crash box (+-5.0) on ANY non-exempt tick.
        - Must never collide with outer 30x30 box on unrelated ticks outside [run_i0-12, run_i1+24].
        - Must not overwrite an active/floor pad.
        """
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

    # Parse elevated runs with step-off ticks & Fix 1 / Fix 3 eligibility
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
        # Filter: include y_top >= 22.5 always, and 15.0 <= y_top < 22.5 ONLY when brief buffer jump (stepoff == 0)
        if y_top < 22.5 and len(stepoff_ticks) > 0:
            continue
        # Measure raw solid right edge supporting this run (for Fix 3 overhang check)
        raw_right = rx1
        for x0, y0, x1, y1 in orig_rects:
            if x1 >= rx0 - 15.0 and x0 <= rx1 + 15.0 and abs(y1 - y_top) <= 8.0:
                raw_right = max(raw_right, x1)
        parsed_runs.append({
            "i0": run_i0,
            "i1": run_i1,
            "y_top": y_top,
            "rx0": rx0,
            "rx1": rx1,
            "raw_right": raw_right,
            "stepoff_ticks": stepoff_ticks,
        })

    # 3. Quantize solids onto 30x30 grid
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

        # Choose target row: Fix 1 nearest-grid snap-up (<=10u) if approach-safe on backed cols, else floor-snap
        backed_up = [bx for bx in span_cols if occ[bx, by_up] > 0.0 or occ[bx, by_floor] > 0.0]
        if not backed_up:
            bx_mid = max(0, min(nx - 1, int(math.floor((0.5 * (rx0 + rx1) - c0) / B))))
            backed_up = [bx_mid]

        used_snap_up = False
        if want_snap_up and by_up < ny and any(snap_up_cell_clear(bx, by_up, run["i0"], run["i1"], exempt) for bx in backed_up):
            by = by_up
            used_snap_up = True
            backed_cols = backed_up
        else:
            by = by_floor
            backed_cols = [bx for bx in span_cols if occ[bx, by] > 0.0]
            if not backed_cols:
                bx_mid = max(0, min(nx - 1, int(math.floor((0.5 * (rx0 + rx1) - c0) / B))))
                backed_cols = [bx_mid]

        # Skip placing low 15u buffer step immediately if it violates outer box (Fix 3 Rule A handles it if replay dies!)
        is_low_buffer = y_top < 22.5
        placed_cols = []
        retained_via_exemption = []
        for bx in backed_cols:
            if is_low_buffer:
                ok = landing_cell_clear(bx, by, exempt)
            elif used_snap_up:
                ok = snap_up_cell_clear(bx, by, run["i0"], run["i1"], exempt)
            else:
                ok = landing_cell_clear(bx, by, exempt)
            if ok:
                grid[bx, by] = True
                landing_cells.add((bx, by))
                placed_cols.append(bx)
                if solid_forbidden[bx, by]:
                    retained_via_exemption.append(bx)
                    # Exempt both stepoff ticks and (for snap-up) the run's own ticks for support below
                    own_ticks = set(range(run["i0"], run["i1"] + 1)) if used_snap_up else set()
                    retained_support_exemptions[(bx, by)] = exempt | own_ticks

        # Extend 1-block landing to 2 blocks wide where clear (downstream first)
        if len(placed_cols) == 1 and not is_low_buffer:
            bx = placed_cols[0]
            for cand_bx in (bx + 1, bx - 1):
                ok = (
                    snap_up_cell_clear(cand_bx, by, run["i0"], run["i1"], exempt)
                    if used_snap_up
                    else landing_cell_clear(cand_bx, by, exempt)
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
            "retained_via_stepoff_exemption": sorted(retained_via_exemption),
            "stepoff_ticks_count": len(exempt),
        })

    # 3b. Majority-fill rule (occ >= 0.50, strict global clearance-safe)
    for bx in range(nx):
        for by in range(ny):
            if occ[bx, by] >= 0.50 and can_fill[bx, by]:
                grid[bx, by] = True

    # 3c. Option 1 — Hazard-aware grounded support cohesion pass (by in 1..3)
    # Do NOT solid-fill (bx, 0) under a bridge/platform if an original floor hazard (rot=0, non-saw, y<=25)
    # sits in an open cave (occ[bx, 0] < 0.50) at column bx!
    floor_hazard_open_cols: set[int] = set()
    for o in orig_hazards:
        info = taxonomy.info(o.id)
        rot = int(round(o.rotation)) % 360
        if info is not None and info.radius is not None:
            continue
        if rot == 0 and o.y <= 25.0:
            bx = int(math.floor((o.x - c0) / B))
            if 0 <= bx < nx and occ[bx, 0] < 0.50:
                floor_hazard_open_cols.add(bx)

    cohesion_skipped_for_floor_hazard = 0
    for bx in range(nx):
        for by in (1, 2, 3):
            if grid[bx, by]:
                if bx in floor_hazard_open_cols:
                    cohesion_skipped_for_floor_hazard += 1
                    continue
                exempt = retained_support_exemptions.get((bx, by), set())
                if all(landing_cell_clear(bx, y_sub, exempt) for y_sub in range(0, by)):
                    for y_sub in range(0, by):
                        grid[bx, y_sub] = True

    # 3d. Drop isolated floating 1x1 specks (by >= 1, zero 4-neighbors, not a landing cell)
    dropped_floating_blocks = 0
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
                dropped_floating_blocks += 1

    # 4. Fix 2 — Orbs & Pads preservation + dormant pad deduplication/burial cleanup
    canon_orbs = [replace(o) for o in orig_orbs]
    canon_pads: list[LevelObject] = []
    dormant_pad_changes: list[dict] = []

    # Separate active vs dormant pads; preserve ALL active pads strictly!
    active_pads_raw = [o for o in orig_pads if obj_key(o) in orig_active_keys]
    dormant_pads_raw = [o for o in orig_pads if obj_key(o) not in orig_active_keys]

    for o in active_pads_raw:
        # Seat active pad cleanly if its supporting block top shifted slightly (<=15u)
        info = taxonomy.info(o.id)
        pad_h = info.height if (info and info.height) else 4.0
        bx = max(0, min(nx - 1, int(math.floor((o.x - c0) / B))))
        new_y = o.y
        # Check if pad is buried inside a filled cell; if so seat flush on top of that block
        by_pad = int(math.floor(o.y / B))
        if 0 <= by_pad < ny and grid[bx, by_pad]:
            top_by = by_pad
            while top_by + 1 < ny and grid[bx, top_by + 1] and (top_by + 1) * B - o.y <= 15.0:
                top_by += 1
            cand_y = (top_by + 1) * B + pad_h / 2.0
            if abs(cand_y - o.y) <= 18.0:
                new_y = cand_y
        canon_pads.append(replace(o, y=new_y))

    for o in dormant_pads_raw:
        bx = int(math.floor((o.x - c0) / B))
        by = int(math.floor(o.y / B))
        # Drop duplicate dormant pad within dx < 25, dy < 20 of an already-kept pad
        if any(abs(o.x - p.x) < 25.0 and abs(o.y - p.y) < 20.0 for p in canon_pads):
            dormant_pad_changes.append({
                "oid": o.id, "pos": [round(o.x, 2), round(o.y, 2)], "action": "dropped_dormant_duplicate",
            })
            continue
        # Drop dormant pad buried inside a quantized solid block (e.g. werq_s00 roof snapped 112.5->120.0)
        if 0 <= bx < nx and 0 <= by < ny and grid[bx, by]:
            dormant_pad_changes.append({
                "oid": o.id, "pos": [round(o.x, 2), round(o.y, 2)], "action": "dropped_dormant_buried_in_solid",
            })
            continue
        canon_pads.append(replace(o))

    # 5. Option 2 — Standard grounded 30x30 oid=8 spikes with exact GD hurtbox + S.play verification
    #    and 15u half-block fallback (strictly supported on both halves!).
    def spike_hurtbox_clear_of_route(sx: float, sy: float) -> bool:
        # True GD oid=8 hurtbox is 6x12 (half 3.0 x 6.0); use 3.5 x 6.5 margin vs 15x15 player box
        for rx, ry, _st in orig_route:
            if P45._boxes_overlap(sx - 3.5, sy - 6.5, sx + 3.5, sy + 6.5, rx - 14.8, ry - 14.8, rx + 14.8, ry + 14.8):
                return False
        return True

    def grounded_y_cands_center(bx: int, rot: int, orig_y: float) -> list[float]:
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

    def grounded_y_cands_half(bx_left: int, rot: int, orig_y: float) -> list[float]:
        """Strictly supported 15u half-block seam between bx_left and bx_left+1: BOTH adjacent columns must
        support the spike base and have empty air above/below so the spike never overhangs an edge."""
        bx_right = bx_left + 1
        if not (0 <= bx_left and bx_right < nx):
            return []
        cands = []
        if rot == 0:
            if (not grid[bx_left, 0]) and (not grid[bx_right, 0]):
                cands.append(15.0)
            for by in range(0, ny - 1):
                if grid[bx_left, by] and grid[bx_right, by] and (not grid[bx_left, by + 1]) and (not grid[bx_right, by + 1]):
                    cands.append((by + 1) * B + 15.0)
        else:
            for by in range(2, ny):
                if grid[bx_left, by] and grid[bx_right, by] and (not grid[bx_left, by - 1]) and (not grid[bx_right, by - 1]):
                    cands.append(by * B - 15.0)
        cands = [y for y in cands if abs(y - orig_y) <= 32.0]
        cands.sort(key=lambda y: abs(y - orig_y))
        return cands

    # Helper to verify exact S.play spike clearance when solids alone are already playable (no extra deaths)
    merged_rects_init = P46.rects_from_grid(grid.tolist(), c0)
    solids_blocks_init = S.tile_rects(merged_rects_init)
    base_non_haz = solids_blocks_init + canon_orbs + canon_pads + orig_portals
    base_local = S._level([replace(o, x=o.x - frame) for o in base_non_haz], SPEED, enter)
    base_play = S.play(base_local, orig_inputs)
    base_ticks_ok = len(base_play["views"])
    base_alive = (not base_play["dead"]) and len(base_play["views"]) == len(orig_inputs) + 1

    def spike_passes_exact_play(sx: float, sy: float, rot: int) -> bool:
        if not spike_hurtbox_clear_of_route(sx, sy):
            # If solids-only replay survived past sx, check exact S.play directly!
            if base_alive or (base_play["views"] and (base_play["views"][-1][0] + frame) > sx + 45.0):
                sp_obj = LevelObject(8, sx - frame, sy, float(rot))
                test_lvl = S._level([replace(o, x=o.x - frame) for o in base_non_haz] + [sp_obj], SPEED, enter)
                tp = S.play(test_lvl, orig_inputs)
                return (not tp["dead"] and len(tp["views"]) == len(orig_inputs) + 1) if base_alive else (len(tp["views"]) >= base_ticks_ok)
            return False
        # Even when hurtbox-clear vs orig_route, double-check S.play if base_alive so shifted route doesn't clip spike!
        if base_alive:
            sp_obj = LevelObject(8, sx - frame, sy, float(rot))
            test_lvl = S._level([replace(o, x=o.x - frame) for o in base_non_haz] + [sp_obj], SPEED, enter)
            tp = S.play(test_lvl, orig_inputs)
            if tp["dead"] or len(tp["views"]) < len(orig_inputs) + 1:
                return False
        return True

    canon_hazards: list[LevelObject] = []
    hazard_audit: list[dict] = []
    dropped_reasons = Counter()
    half_block_placements = 0

    for o in orig_hazards:
        info = taxonomy.info(o.id)
        rot = int(round(o.rotation)) % 360
        rec = {
            "orig_oid": o.id,
            "orig_type": None if info is None else info.type,
            "orig_wh": None if info is None else [info.width, info.height],
            "orig_pos": [round(o.x, 2), round(o.y, 2)],
            "orig_rot": rot,
            "orig_radius": None if info is None else info.radius,
        }
        if info is not None and info.radius is not None:
            rec["action"] = "dropped_saw"
            dropped_reasons["saw"] += 1
            hazard_audit.append(rec)
            continue
        if rot not in (0, 180):
            rec["action"] = "dropped_sideways"
            dropped_reasons["sideways"] += 1
            hazard_audit.append(rec)
            continue

        bx_near = max(0, min(nx - 1, int(round((o.x - c0 - 15.0) / B))))
        # Candidate x positions: 30u centers first, then Option 2 15u half-block seam fallbacks
        x_attempts: list[tuple[float, list[float], bool]] = []
        for dbx in (0, -1, 1):
            bx = bx_near + dbx
            if 0 <= bx < nx:
                sx = c0 + bx * B + 15.0
                if abs(sx - o.x) <= 32.0:
                    x_attempts.append((sx, grounded_y_cands_center(bx, rot, o.y), False))
        # Option 2: 15u half-block seams adjacent to bx_near
        for bx_l in (bx_near - 1, bx_near):
            if 0 <= bx_l and bx_l + 1 < nx:
                sx = c0 + (bx_l + 1) * B
                if abs(sx - o.x) <= 24.0:
                    x_attempts.append((sx, grounded_y_cands_half(bx_l, rot, o.y), True))

        placed = None
        placed_half = False
        fail_reason = "ungrounded"
        for sx, y_cands, is_half in x_attempts:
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
                if spike_passes_exact_play(sx, sy, rot):
                    placed = LevelObject(8, sx, sy, float(rot))
                    placed_half = is_half
                    break
            if placed is not None:
                break

        if placed is not None:
            canon_hazards.append(placed)
            if placed_half:
                half_block_placements += 1
            rec["action"] = "canonicalized_oid8_half" if placed_half else "canonicalized_oid8"
            rec["new_pos"] = [round(placed.x, 2), round(placed.y, 2)]
            rec["new_rot"] = int(placed.rotation)
        else:
            rec["action"] = f"dropped_{fail_reason}"
            dropped_reasons[fail_reason] += 1
        hazard_audit.append(rec)

    # Assemble initial HAG-50 piece
    def build_from_parts(g_arr: np.ndarray, pads_list: list[LevelObject], haz_list: list[LevelObject]) -> dict:
        m_rects = P46.rects_from_grid(g_arr.tolist(), c0)
        blks = S.tile_rects(m_rects)
        objs = blks + haz_list + canon_orbs + pads_list + orig_portals
        cats = Counter(taxonomy.category(o.id) for o in (haz_list + canon_orbs + pads_list))
        return {
            **piece,
            "objects": objs,
            "rects": m_rects,
            "empty": False,
            "n_content": len(m_rects) + len(haz_list) + len(canon_orbs) + len(pads_list),
            "counts": {
                "solid_rectangles": len(m_rects),
                "solid_blocks": len(blks),
                "solid_area_blocks": round(sum((r[2] - r[0]) * (r[3] - r[1]) for r in m_rects) / 900.0, 1),
                "hazards": cats.get("hazard", 0),
                "orbs": cats.get("orb", 0),
                "pads": cats.get("pad", 0),
                "other_pins": 0,
            },
        }

    cur_piece = build_from_parts(grid, canon_pads, canon_hazards)

    # 6. Fix 2 runtime check — never allow a previously DORMANT pad to become newly activated!
    cur_local = S._level([replace(o, x=o.x - frame) for o in cur_piece["objects"]], SPEED, enter)
    cur_play = S.play(cur_local, orig_inputs)
    newly_act = describe_activated(cur_local, cur_play["activated"], frame)
    bad_dormant = [
        d for d in newly_act
        if d["category"] == "pad" and (d["oid"], d["x_world"], d["y"]) not in orig_active_keys
    ]
    if bad_dormant:
        bad_keys = {(d["oid"], d["x_world"], d["y"]) for d in bad_dormant}
        kept_pads = []
        for p in canon_pads:
            if obj_key(p) in bad_keys:
                dormant_pad_changes.append({
                    "oid": p.id, "pos": [round(p.x, 2), round(p.y, 2)], "action": "dropped_dormant_newly_activated",
                })
            else:
                kept_pads.append(p)
        canon_pads = kept_pads
        cur_piece = build_from_parts(grid, canon_pads, canon_hazards)

    # 7. Fix 3 — Minimal whole-block route-preserving edits (Rule A: buffer/low-ledge catch, Rule B: mid-section & exit phase)
    non_solids = [o for o in cur_piece["objects"] if o.id != 1]
    cur_eval = P46.eval_same_input(cur_piece, orig_inputs, orig_route, frame, enter, leave)
    minimal_edits: list[dict] = []

    # Rule A (extended for Fix 3: handles both delta_y < 0 buffer landings AND low 15u buffer landings by=0!)
    if not cur_eval["alive_full_inputs"]:
        death_x = cur_eval["last_x_world"]
        for snap in landing_snap_notes:
            if snap["stepoff_ticks_count"] != 0 or snap["rx_span"][0] >= death_x:
                continue
            cand_rows = []
            if snap["is_low_buffer_fix3"]:
                cand_rows.append(0)  # place by=0 (y_top=30) to catch 15u buffer landing
            elif snap["delta_y"] < 0:
                by_ceil = int(round(snap["snapped_y_top"] / B))
                if by_ceil < ny:
                    cand_rows.append(by_ceil)
            for by_try in cand_rows:
                for bx in snap["backed_cols"]:
                    if grid[bx, by_try]:
                        continue
                    if not P46.cell_free_of_objects(bx, by_try, c0, non_solids):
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
                            "rule": "fix3_buffer_catch_snap",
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

    # Rule B (extended for Fix 3: BOTH pre-death mid-section overhang AND descending exit!)
    if (not cur_eval["alive_full_inputs"]) or (cur_eval["reached_x_clear"] and not cur_eval["resting_at_exit"]):
        is_exit = cur_eval["alive_full_inputs"]
        limit_x = cur_eval["x_clear_world"] if is_exit else cur_eval["last_x_world"]
        for snap in reversed(landing_snap_notes):
            if snap["rx_span"][0] >= limit_x:
                continue
            by_top = int(round(snap["snapped_y_top"] / B)) - 1
            placed = snap["placed_cols"]
            backed = snap["backed_cols"]
            if not placed:
                continue
            bx_right = max(placed)
            overhang = (c0 + (bx_right + 1) * B) - snap["raw_right"]
            if (not is_exit) and overhang <= 15.0:
                continue
            bx_up = bx_right - 1
            if bx_up not in backed or bx_up < 0 or grid[bx_up, by_top]:
                continue
            top_y = (by_top + 1) * B
            cx0, cx1 = c0 + bx_right * B, c0 + (bx_right + 1) * B
            supports_spike = any(
                taxonomy.category(o.id) == "hazard"
                and cx0 - 1.0 <= o.x <= cx1 + 1.0
                and abs((o.y - 15.0) - top_y) < 2.0
                for o in non_solids
            )
            if supports_spike:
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
                    "rule": "fix3_phase_upstream_align",
                    "reason": f"{'descending exit' if is_exit else f'mid-section death@{limit_x:.1f}'} overhang={overhang:.1f}u",
                    "blocks_added": [[bx_up, by_top]],
                    "blocks_removed": [[bx_right, by_top]],
                })
                grid = cand_grid
                cur_piece = cand_piece
                cur_eval = cand_eval
                break

    audit = {
        "c0": c0,
        "c1_orig": round(c1, 3),
        "c1_grid": c1_grid,
        "grid_cols": nx,
        "pruned_raw_speck_components": pruned_speck_comps,
        "dropped_floating_1x1_blocks": dropped_floating_blocks,
        "floor_hazard_open_cols": sorted(floor_hazard_open_cols),
        "cohesion_skipped_for_floor_hazard": cohesion_skipped_for_floor_hazard,
        "half_block_spike_placements": half_block_placements,
        "landing_snaps": landing_snap_notes,
        "dormant_pad_changes": dormant_pad_changes,
        "minimal_edits": minimal_edits,
        "hazards_removed_count": len(orig_hazards) - len(canon_hazards),
        "hazard_dropped_reasons": dict(dropped_reasons),
        "hazards_removed": [h for h in hazard_audit if not h["action"].startswith("canonicalized_")],
        "hazard_audit": hazard_audit,
        "empty_guard_ok": len(cur_piece["rects"]) > 0 and len(canon_hazards) > 0,
    }
    return cur_piece, cur_eval, audit


def main():
    t_start = time.perf_counter()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    png_dir = OUT_DIR / "pngs"
    png_dir.mkdir(parents=True, exist_ok=True)

    run_sha = sha256_file(Path(__file__))
    mem0 = P45.memory_info_gb()
    print(f"[HAG-50] run_hag50.py SHA256={run_sha}", flush=True)
    print(f"[HAG-50] Start RAM={mem0}, simcore_dll={sim.simcore_dll()}", flush=True)
    if mem0["free_gb"] < 0.35:
        raise SystemExit(f"ABORT: free RAM too low ({mem0['free_gb']} GB)")

    # Load HAG-46 & HAG-48 saved baselines for direct comparison (zero reruns!)
    hag46_m = json.loads((HAG46_DIR / "metrics.json").read_text(encoding="utf-8"))
    hag48_m = json.loads((HAG48_DIR / "metrics.json").read_text(encoding="utf-8"))
    prior_baselines = {}
    for sid in ("s02", "s05"):
        prior_baselines[f"pixelland_{sid}"] = ("HAG-46", hag46_m["sections"][sid]["hag46_canonicalized"])
    for sk, sdata in hag48_m["sections"].items():
        prior_baselines[sk] = ("HAG-48", sdata["hag46_canonicalized"])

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
        "schema": "hag50.validate_all_12_cubes/1",
        "run_hag50_sha256": run_sha,
        "ram_start": mem0,
        "simcore_dll": str(sim.simcore_dll()),
        "check_time_limit_s": CHECK_TIME_LIMIT,
        "sections": {},
    }

    for song, k, expected_cidx in ALL_12_CUBES:
        sec_key = f"{song}_s{k:02d}"
        cache = pools[song]
        judged = judgeds[song]
        reqs = cache["requests"]
        r = reqs[k]
        jsec = judged[k]
        cidx = jsec["order"]["baseline"][0]
        assert cidx == expected_cidx
        lay = cache["candidates"][k][cidx]
        jrow = jsec["rows"][cidx]

        enter, leave = P45.ends(reqs, k)
        a, b = v * r["start"], v * r["end"]
        stand = max(first, a - S.LEAD)
        c0 = math.ceil(max(a, stand + S.LEAD, v * 2.0 if k == 0 else 0.0) / B - 1e-9) * B
        frame = stand - first
        target_p = P45.pace_target(r["cond"], (b - a) / v)

        orig_piece = S.build_piece(lay, r["mode"], a, b, c0, enter, leave)
        t0 = time.perf_counter()
        orig_res = S._check(orig_piece, r["mode"], SPEED, frame, b, enter, leave, limits, CHECK_TIME_LIMIT)
        orig_dt = round(time.perf_counter() - t0, 3)
        assert orig_res["pass"]

        orig_local = S._level([replace(o, x=o.x - frame) for o in orig_piece["objects"]], SPEED, enter)
        orig_inputs = list(orig_res["inputs"])
        orig_play = S.play(orig_local, orig_inputs)
        orig_route = [[float(vw[0]) + frame, float(vw[1]), 1.0 if vw[6] else 0.0] for vw in orig_play["views"]]
        orig_act_objs = describe_activated(orig_local, orig_play["activated"], frame)
        orig_case = P45.piece_to_case(orig_piece, r["mode"], orig_route, f"{sec_key}_orig")
        orig_counts = P45.count_piece_raw(orig_piece, orig_case)
        orig_tap = P45.verify_short_taps(orig_local, orig_inputs, goal_x=orig_piece["x_clear"] - frame)

        # Canonicalize with HAG-50 (Fixes 1-3 + Options 1-2)
        canon_piece, same_eval, audit = canonicalize_hag50(
            orig_piece, orig_inputs, orig_route, orig_act_objs, frame, enter, leave
        )
        same_route = same_eval.pop("route")
        canon_local = same_eval.pop("local")
        same_act_objs = describe_activated(canon_local, set(same_eval["activated_oids"]), frame)
        same_eval["activated_triggers"] = same_act_objs

        same_eval["comfortable_on_surviving_orig_inputs"] = None
        if same_eval["alive_full_inputs"]:
            cm_inp, tr, cm_ok = playability.comfortable(canon_local, orig_inputs, goal_x=canon_piece["x_clear"] - frame)
            req_wins = [
                round((p.early_ticks + p.late_ticks + 1) * 1000.0 / 240.0, 1)
                for p in tr.presses if p.required
            ]
            same_eval["comfortable_on_surviving_orig_inputs"] = {
                "ok": bool(cm_ok),
                "required_presses": len(req_wins),
                "min_required_window_ms": min(req_wins) if req_wins else None,
                "required_windows_ms": req_wins,
                "short_tap": P45.verify_short_taps(canon_local, cm_inp, goal_x=canon_piece["x_clear"] - frame),
            }

        # Fresh independent S._check
        t1 = time.perf_counter()
        canon_res = S._check(canon_piece, r["mode"], SPEED, frame, b, enter, leave, limits, CHECK_TIME_LIMIT)
        canon_dt = round(time.perf_counter() - t1, 3)

        if canon_res["pass"]:
            canon_inputs = list(canon_res["inputs"])
            canon_play = S.play(canon_local, canon_inputs)
            canon_route = [[float(vw[0]) + frame, float(vw[1]), 1.0 if vw[6] else 0.0] for vw in canon_play["views"]]
            canon_tap = P45.verify_short_taps(canon_local, canon_inputs, goal_x=canon_piece["x_clear"] - frame)
            canon_act_objs = describe_activated(canon_local, canon_play["activated"], frame)
            canon_exit_resting = bool(canon_play["views"]) and S.resting(canon_play["views"][-1], SPEED, leave)
        else:
            canon_inputs = None
            canon_route = same_route
            canon_tap = None
            canon_act_objs = []
            canon_exit_resting = False

        canon_case = P45.piece_to_case(canon_piece, r["mode"], canon_route, f"{sec_key}_hag50")
        canon_counts = P45.count_piece_raw(canon_piece, canon_case)

        # Verify strict invariants
        inv_whole_1x1 = canon_counts["solid_objects_subblock_scaled"] == 0
        inv_all_oid8 = (
            canon_counts["hazards_std_30x30_oid8"] == canon_counts["hazards_total"]
            and canon_counts["hazards_strictly_grounded"] == canon_counts["hazards_total"]
        )
        # Check whether every active orb/pad from orig_route is still present in canon_piece
        canon_trigger_keys = {
            (o.id, round(o.x, 1)) for o in canon_piece["objects"] if taxonomy.category(o.id) in ("orb", "pad")
        }
        orig_active_op = [d for d in orig_act_objs if d["category"] in ("orb", "pad")]
        active_triggers_present = all((d["oid"], round(d["x_world"], 1)) in canon_trigger_keys for d in orig_active_op)

        _, sc_orig = SRC.scores_of([orig_case], frozen)
        _, sc_canon = SRC.scores_of([canon_case], frozen)
        orig_scores = {k_: round(float(v_[0]), 4) for k_, v_ in sc_orig.items()}
        canon_scores = {k_: round(float(v_[0]), 4) for k_, v_ in sc_canon.items()}

        canon_check_verdict = {
            "dt_s": canon_dt,
            "pass": bool(canon_res["pass"]),
            "fair": bool(canon_res.get("fair")),
            "active": bool(canon_piece["n_content"]) and S.is_active(r["mode"], canon_res) if canon_res["pass"] else False,
            "resting_at_exit": canon_exit_resting,
            "presses": canon_res.get("presses"),
            "pace_target": round(target_p, 4),
            "pace_gap": round(abs((canon_res.get("presses") or 0) - target_p), 4) if canon_res["pass"] else None,
            "min_window_ms": canon_res.get("min_window_ms"),
            "why": canon_res.get("why"),
            "activated_triggers": canon_act_objs,
            "short_tap": canon_tap,
        }

        orig_check_verdict = {
            "dt_s": orig_dt,
            "pass": bool(orig_res["pass"]),
            "fair": bool(orig_res.get("fair")),
            "active": bool(orig_piece["n_content"]) and S.is_active(r["mode"], orig_res),
            "presses": orig_res.get("presses"),
            "pace_target": round(target_p, 4),
            "pace_gap": round(abs((orig_res.get("presses") or 0) - target_p), 4),
            "min_window_ms": orig_res.get("min_window_ms"),
            "why": orig_res.get("why"),
            "activated_triggers": orig_act_objs,
            "short_tap": orig_tap,
            "matches_cached_judged": (
                orig_res.get("presses") == jrow.get("presses")
                and orig_res.get("min_window_ms") == jrow.get("min_window_ms")
                and bool(orig_res.get("fair")) == bool(jrow.get("fair"))
            ),
        }

        # Compare against HAG-46/48 prior baseline & flag regressions honestly
        prior_src, pb = prior_baselines[sec_key]
        pb_sr = pb["same_input_replay"]
        pb_ck = pb["check"]
        pb_cnt = pb["counts"]
        pb_taps17 = pb_ck["short_tap"]["taps_under_17_ticks"] if pb_ck.get("short_tap") else None
        cur_taps17 = canon_tap["taps_under_17_ticks"] if canon_tap else None

        regressions = []
        if pb_sr["alive_full_inputs"] and not same_eval["alive_full_inputs"]:
            regressions.append("same_input_alive_regressed")
        if (pb_sr["alive_full_inputs"] and pb_sr["resting_at_exit"]) and not (same_eval["alive_full_inputs"] and same_eval["resting_at_exit"]):
            regressions.append("same_input_resting_regressed")
        if pb_ck["pass"] and not canon_check_verdict["pass"]:
            regressions.append("fresh_pass_regressed")
        if pb_ck["fair"] and not canon_check_verdict["fair"]:
            regressions.append("fresh_fair_regressed")
        if pb_ck["active"] and not canon_check_verdict["active"]:
            regressions.append("fresh_active_regressed")
        if pb_taps17 is not None and cur_taps17 is not None and cur_taps17 > pb_taps17:
            regressions.append(f"taps_under_17_regressed({pb_taps17}->{cur_taps17})")
        if pb_ck["pace_gap"] is not None and canon_check_verdict["pace_gap"] is not None and canon_check_verdict["pace_gap"] > pb_ck["pace_gap"] + 0.5:
            regressions.append(f"pace_gap_widened({pb_ck['pace_gap']:.2f}->{canon_check_verdict['pace_gap']:.2f})")
        if canon_counts["hazards_total"] < pb_cnt["hazards_total"]:
            regressions.append(f"hazards_decreased({pb_cnt['hazards_total']}->{canon_counts['hazards_total']})")

        # Equal-scale matched PNGs
        x0_view = float(orig_case["x0"]) - B
        x1_view = float(orig_case["x1"]) + B

        t_orig = (
            f"1. ORIGINAL | {song} s{k:02d} c{cidx} | "
            f"1x1: {orig_counts['solid_objects_whole_1x1']}/{orig_counts['solid_objects_total']} | "
            f"oid=8: {orig_counts['hazards_std_30x30_oid8']}/{orig_counts['hazards_total']} (saws={orig_counts['hazards_saws']})"
        )
        t_shape = (
            f"2. SHAPE-CORRECT | {song} s{k:02d} c{cidx} | "
            f"sub-blk: {orig_counts['solid_objects_subblock_scaled']}/{orig_counts['solid_objects_total']} | "
            f"saws={orig_counts['hazards_saws']} orbs={orig_counts['orbs_count']} pads={orig_counts['pads_count']}"
        )
        same_tag = (
            "orig:ALIVE+REST" if (same_eval["alive_full_inputs"] and same_eval["resting_at_exit"])
            else ("orig:ALIVE/NO-REST" if same_eval["alive_full_inputs"] else f"orig:DEAD@{int(round(same_eval['last_x_world']))}")
        )
        fresh_tag = (
            f"_check:{'PASS/FAIR' if (canon_check_verdict['pass'] and canon_check_verdict['fair']) else ('PASS/UNFAIR' if canon_check_verdict['pass'] else 'FAIL')}"
            f"(p={canon_check_verdict['presses']},{canon_check_verdict['min_window_ms']}ms)"
        )
        t_canon = (
            f"3. HAG-50 | 1x1:{canon_counts['solid_objects_whole_1x1']}/{canon_counts['solid_objects_total']} "
            f"oid8:{canon_counts['hazards_std_30x30_oid8']}/{canon_counts['hazards_total']} | {same_tag} | {fresh_tag}"
        )

        im1_c = P45.render_original_preview(orig_case, t_orig, x0_view, x1_view, notes=False)
        im2_c = P45.render_shape_correct(orig_piece, orig_case, t_shape, x0_view, x1_view, notes=False)
        im3_c = P45.render_shape_correct(canon_piece, canon_case, t_canon, x0_view, x1_view, notes=False)
        assert im1_c.size == im2_c.size == im3_c.size
        P45.stack_vertical([im1_c, im2_c, im3_c]).save(png_dir / f"{sec_key}_compare_clean.png")

        im1_a = P45.render_original_preview(orig_case, t_orig, x0_view, x1_view, notes=True)
        im2_a = P45.render_shape_correct(orig_piece, orig_case, t_shape, x0_view, x1_view, notes=True)
        im3_a = P45.render_shape_correct(canon_piece, canon_case, t_canon, x0_view, x1_view, notes=True, extra_route=orig_route)
        assert im1_a.size == im2_a.size == im3_a.size
        P45.stack_vertical([im1_a, im2_a, im3_a]).save(png_dir / f"{sec_key}_compare_annotated.png")

        summary["sections"][sec_key] = {
            "song": song,
            "section_index": k,
            "baseline_candidate": cidx,
            "mode": r["mode"],
            "time_span": [r["start"], r["end"]],
            "prior_baseline_source": prior_src,
            "prior_baseline_summary": {
                "whole_1x1": pb_cnt["solid_objects_whole_1x1"],
                "hazards_total": pb_cnt["hazards_total"],
                "hazards_lost": orig_counts["hazards_total"] - pb_cnt["hazards_total"],
                "same_in_alive": pb_sr["alive_full_inputs"],
                "same_in_rest": pb_sr["resting_at_exit"],
                "same_in_last_x": pb_sr["last_x_world"],
                "fresh_pass": pb_ck["pass"],
                "fresh_fair": pb_ck["fair"],
                "fresh_active": pb_ck["active"],
                "fresh_presses": pb_ck["presses"],
                "fresh_pace_gap": pb_ck["pace_gap"],
                "fresh_min_window_ms": pb_ck["min_window_ms"],
                "fresh_taps_under_17": pb_taps17,
            },
            "original": {
                "counts": orig_counts,
                "scores": orig_scores,
                "check": orig_check_verdict,
            },
            "hag50": {
                "invariants": {
                    "whole_1x1_100pct": inv_whole_1x1,
                    "all_hazards_grounded_oid8": inv_all_oid8,
                    "active_triggers_present": active_triggers_present,
                    "empty_guard_ok": audit["empty_guard_ok"],
                },
                "regressions_vs_prior": regressions,
                "counts": canon_counts,
                "scores": canon_scores,
                "same_input_replay": same_eval,
                "check": canon_check_verdict,
                "audit": audit,
            },
        }

        print(
            f"[HAG-50] {sec_key:13s} c{cidx}: 1x1={canon_counts['solid_objects_whole_1x1']}/{canon_counts['solid_objects_total']} "
            f"haz {orig_counts['hazards_total']}->{canon_counts['hazards_total']} (prior {pb_cnt['hazards_total']}, half={audit['half_block_spike_placements']}) "
            f"| {same_tag} | {fresh_tag} taps<17={cur_taps17} "
            f"dormant_chg={len(audit['dormant_pad_changes'])} reg={regressions} RAM={P45.memory_info_gb()['free_gb']:.2f}GB",
            flush=True,
        )

    secs = list(summary["sections"].values())
    n = len(secs)
    summary["aggregate"] = {
        "total_cubes": n,
        "whole_1x1_100pct": sum(1 for s in secs if s["hag50"]["invariants"]["whole_1x1_100pct"]),
        "all_hazards_grounded_oid8": sum(1 for s in secs if s["hag50"]["invariants"]["all_hazards_grounded_oid8"]),
        "active_triggers_present": sum(1 for s in secs if s["hag50"]["invariants"]["active_triggers_present"]),
        "empty_guard_ok": sum(1 for s in secs if s["hag50"]["invariants"]["empty_guard_ok"]),
        "same_input_alive": sum(1 for s in secs if s["hag50"]["same_input_replay"]["alive_full_inputs"]),
        "same_input_alive_and_resting": sum(
            1 for s in secs
            if s["hag50"]["same_input_replay"]["alive_full_inputs"]
            and s["hag50"]["same_input_replay"]["resting_at_exit"]
        ),
        "prior_same_input_alive_and_resting": sum(
            1 for s in secs if s["prior_baseline_summary"]["same_in_alive"] and s["prior_baseline_summary"]["same_in_rest"]
        ),
        "fresh_check_pass_fair_active": sum(
            1 for s in secs
            if s["hag50"]["check"]["pass"] and s["hag50"]["check"]["fair"] and s["hag50"]["check"]["active"]
        ),
        "fresh_taps_zero_under_17": sum(
            1 for s in secs
            if s["hag50"]["check"]["short_tap"] is not None
            and s["hag50"]["check"]["short_tap"]["taps_under_17_ticks"] == 0
        ),
        "total_orig_hazards": sum(s["original"]["counts"]["hazards_total"] for s in secs),
        "prior_total_kept_hazards": sum(s["prior_baseline_summary"]["hazards_total"] for s in secs),
        "hag50_total_kept_hazards": sum(s["hag50"]["counts"]["hazards_total"] for s in secs),
        "hag50_total_lost_hazards": sum(s["hag50"]["audit"]["hazards_removed_count"] for s in secs),
        "mean_pace_gap_orig": round(sum(s["original"]["check"]["pace_gap"] for s in secs) / n, 4),
        "mean_pace_gap_prior": round(sum(s["prior_baseline_summary"]["fresh_pace_gap"] for s in secs) / n, 4),
        "mean_pace_gap_hag50": round(sum(s["hag50"]["check"]["pace_gap"] for s in secs if s["hag50"]["check"]["pace_gap"] is not None) / max(1, sum(1 for s in secs if s["hag50"]["check"]["pace_gap"] is not None)), 4),
        "sections_with_regressions": [k for k, s in summary["sections"].items() if s["hag50"]["regressions_vs_prior"]],
        "total_dormant_pad_changes": sum(len(s["hag50"]["audit"]["dormant_pad_changes"]) for s in secs),
    }

    summary["ram_end"] = P45.memory_info_gb()
    summary["elapsed_s"] = round(time.perf_counter() - t_start, 2)
    (OUT_DIR / "metrics.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"[HAG-50] COMPLETE in {summary['elapsed_s']}s. Aggregate: {summary['aggregate']}", flush=True)


if __name__ == "__main__":
    main()
