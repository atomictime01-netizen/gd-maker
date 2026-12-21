"""HAG-45 isolated visual & physics pilot: testing the HAG-42 REPORT landing-mask correction
on Pixelland s02 (cand 7) and s05 (cand 0) ONLY.

Read-only against gd-maker, TASK-012 cached pools, and HAG-42 frozen scratch.
Writes outputs ONLY to C:/Users/atomi/HarnessAgents/hive/agents/mira-mxtw2kso/scratch/HAG-45/.
"""
from __future__ import annotations

import ctypes
import gzip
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
OUT_DIR = Path(r"C:\Users\atomi\HarnessAgents\hive\agents\mira-mxtw2kso\scratch\HAG-45")
HAG42_METRICS = Path(r"C:\Users\atomi\HarnessAgents\hive\agents\mira-mxtw2kso\scratch\HAG-42\metrics.json")
POOL_DIR = GD_ROOT / ".agent-workflow" / "deliverables" / "TASK-012" / "matched_candidates"
WEIGHTS_DIR = GD_ROOT / ".agent-workflow" / "deliverables" / "TASK-012" / "frozen_ranker"

sys.path.insert(0, str(GD_ROOT))
sys.path.insert(0, str(GD_ROOT / "scripts"))

import numpy as np
from PIL import Image, ImageDraw

from gdmaker import boundaries, playability, sim
from gdmaker.ir import LevelObject, taxonomy
from gdmaker.learned import readability as R
from gdmaker.learned import song_v2 as S
from gdmaker.render import _font
import s7_readability_compare as SRC
import s7_readability_ranker as RR
import s7_tap_windows as T

B = 30.0
PX = 0.75
TALL = 12 * B
SPEED = "1x"
BAND = "sm"

TARGETS = [
    ("s02", 2, 7),
    ("s05", 5, 0),
]

SHOWN = (
    "big_piece_share", "top_run_3b_share", "notches_per_10", "speck_share",
    "slivers_per_10", "hazard_grounded_share", "hazard_near_sliver_share",
    "hazard_gap_unclear_share", "land_2b_share", "route_land_min",
    "ship_framed_share", "levels", "pins_per_10", "solid_per_10",
)


def memory_info_gb() -> dict:
    class MEMSTAT(ctypes.Structure):
        _fields_ = [
            ("dwLength", ctypes.c_ulong),
            ("dwMemoryLoad", ctypes.c_ulong),
            ("ullTotalPhys", ctypes.c_ulonglong),
            ("ullAvailPhys", ctypes.c_ulonglong),
            ("ullTotalPageFile", ctypes.c_ulonglong),
            ("ullAvailPageFile", ctypes.c_ulonglong),
            ("ullTotalVirtual", ctypes.c_ulonglong),
            ("ullAvailVirtual", ctypes.c_ulonglong),
            ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
        ]

    ms = MEMSTAT()
    ms.dwLength = ctypes.sizeof(ms)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(ms))
    return {
        "free_gb": round(ms.ullAvailPhys / 1e9, 3),
        "total_gb": round(ms.ullTotalPhys / 1e9, 3),
        "load_pct": int(ms.dwMemoryLoad),
    }


def ends(reqs: list, k: int) -> tuple[str, str]:
    def joined(i: int) -> bool:
        return (
            0 <= i < len(reqs) - 1
            and reqs[i]["mode"] == reqs[i + 1]["mode"] == "ship"
            and reqs[i]["segment"] == reqs[i + 1]["segment"]
        )

    return ("ship" if joined(k - 1) else "cube"), ("ship" if joined(k) else "cube")


def pace_target(cond: dict, seconds: float) -> float:
    from gdmaker.learned import assemble_v2
    return float(-assemble_v2._score({"pass": True, "presses": 0}, cond, seconds)[2])


def played_route(local_level, inputs: list[bool], frame: float) -> list[list[float]]:
    views = S.play(local_level, inputs)["views"]
    return [[float(v[0]) + frame, float(v[1]), 1.0 if v[6] else 0.0] for v in views]


def piece_to_case(piece: dict, mode: str, route: list, cid: str) -> dict:
    lay2 = {
        "rects": [list(r) for r in piece["rects"]],
        "objects": [
            [o.id, o.x, o.y, o.rotation, o.flip_x, o.flip_y, [list(q) for q in o.extra]]
            for o in piece["objects"]
            if taxonomy.category(o.id) in ("hazard", "orb", "pad")
        ],
        "length": 0.0,
    }
    case = R.case_from_layout(lay2, mode, SPEED, route, cid)
    case.update(x0=float(piece["content"][0]), x1=float(piece["content"][1]))
    return case


def count_piece_raw(piece: dict, case: dict) -> dict:
    solids = [o for o in piece["objects"] if o.id == 1]
    whole_1x1 = 0
    subblock_scaled = 0
    scale_hist = Counter()
    for o in solids:
        sx, sy = S.scales(o)
        if abs(sx - 1.0) <= 1e-6 and abs(sy - 1.0) <= 1e-6:
            whole_1x1 += 1
        else:
            subblock_scaled += 1
        scale_hist[f"{sx:.2f}x{sy:.2f}"] += 1

    rect_sub30 = sum(1 for r in piece["rects"] if (r[2] - r[0]) < 30.0 - 1e-6 or (r[3] - r[1]) < 30.0 - 1e-6)
    rect_whole_mult = sum(
        1
        for r in piece["rects"]
        if abs(((r[2] - r[0]) / 30.0) - round((r[2] - r[0]) / 30.0)) < 1e-5
        and abs(((r[3] - r[1]) / 30.0) - round((r[3] - r[1]) / 30.0)) < 1e-5
        and (r[2] - r[0]) >= 29.9
        and (r[3] - r[1]) >= 29.9
    )

    hazards = [o for o in piece["objects"] if taxonomy.category(o.id) == "hazard"]
    orbs = [o for o in piece["objects"] if taxonomy.category(o.id) == "orb"]
    pads = [o for o in piece["objects"] if taxonomy.category(o.id) == "pad"]

    h_std_oid8 = 0
    h_saws = 0
    h_non30_rect = 0
    h_sideways = 0
    h_oid_hist = Counter()
    for o in hazards:
        info = taxonomy.info(o.id)
        h_oid_hist[str(o.id)] += 1
        rot = int(round(o.rotation)) % 360
        if rot in (90, 270):
            h_sideways += 1
        if info is not None and info.radius is not None:
            h_saws += 1
        elif o.id == 8 and rot in (0, 180) and S.scales(o) == (1.0, 1.0):
            h_std_oid8 += 1
        else:
            h_non30_rect += 1

    grounded_hazards = 0
    for o in hazards:
        info = taxonomy.info(o.id)
        if info is None or info.radius is not None:
            continue
        sx, sy = S.scales(o)
        w = (info.width or 30.0) * sx
        h = (info.height or 30.0) * sy
        rot = int(round(o.rotation)) % 360
        if rot in (90, 270):
            w, h = h, w
        y0, y1 = o.y - h / 2.0, o.y + h / 2.0
        on_floor = rot == 0 and abs(y0) < 2.0
        on_solid = rot == 0 and any(r[0] - 1.0 <= o.x <= r[2] + 1.0 and abs(r[3] - y0) < 2.0 for r in piece["rects"])
        under_solid = rot == 180 and any(r[0] - 1.0 <= o.x <= r[2] + 1.0 and abs(r[1] - y1) < 2.0 for r in piece["rects"])
        if on_floor or on_solid or under_solid:
            grounded_hazards += 1

    feats = R.features(case)
    g = R.raster(case["solids"], case["x0"], case["x1"])
    lab, ncomp = R.label(g)
    sizes = np.bincount(lab.ravel(), minlength=ncomp + 1)
    speck_components = int(np.sum((sizes[1:] > 0) & (sizes[1:] < R.AREA)))

    return {
        "solid_rects": len(piece["rects"]),
        "solid_rects_sub30": rect_sub30,
        "solid_rects_whole_mult": rect_whole_mult,
        "solid_objects_total": len(solids),
        "solid_objects_whole_1x1": whole_1x1,
        "solid_objects_subblock_scaled": subblock_scaled,
        "solid_whole_1x1_pct": round(100.0 * whole_1x1 / max(1, len(solids)), 1),
        "solid_area_blocks": round(sum((r[2] - r[0]) * (r[3] - r[1]) for r in piece["rects"]) / 900.0, 2),
        "solid_scale_hist": dict(scale_hist.most_common()),
        "solid_components_total": int(ncomp),
        "solid_speck_components_lt1blk": speck_components,
        "hazards_total": len(hazards),
        "hazards_std_30x30_oid8": h_std_oid8,
        "hazards_saws": h_saws,
        "hazards_non30_rect": h_non30_rect,
        "hazards_sideways_90_270": h_sideways,
        "hazards_strictly_grounded": grounded_hazards,
        "hazards_oid_hist": dict(h_oid_hist.most_common()),
        "orbs_count": len(orbs),
        "pads_count": len(pads),
        "readability_features": {k: round(float(feats[k]), 4) for k in (*SHOWN, "flat")},
    }


def _boxes_overlap(a0, a1, a2, a3, b0, b1, b2, b3) -> bool:
    return a0 < b2 and b0 < a2 and a1 < b3 and b1 < a3


def canonicalize_piece_retained_landings(piece: dict, route: list[list[float]], mode: str) -> tuple[dict, dict]:
    """HAG-45 landing-mask-corrected HAG-40 canonicalizer.

    Two general physics-preserving corrections over HAG-42:
    1. Trailing-edge step-off exemption for verified elevated landings: ticks immediately after an
       elevated standing run (t > i_end, airborne, monotonically descending within <=30u past rx_end)
       do NOT forbid the snapped whole-block cell (bx, by) supporting that landing (approach ticks
       t <= i_start and rising/ceiling ticks remain strictly forbidden!).
    2. Occupancy-backed landing column selection: for an elevated standing run, anchor placed columns
       on cells that actually contain original solid support (occ[bx, by] > 0, or nearest to landing
       center if none) before extending to 2 blocks wide (preferring downstream bx+1 first), preventing
       phantom walls protruding 30u upstream into the incoming jump arc.
    """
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

    # 1. Build 7.5u raw solid raster over [c0, c1_grid] x [0, 360] to prune <1-block stray specks first
    cell = 7.5
    sub_nx = nx * 4
    sub_ny = ny * 4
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
    for rx, ry, st in route:
        if st > 0.5 and ry > 16.0:
            y_below = ry - 15.0 - 2.0
            iy = int(math.floor(y_below / cell))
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

    # 2. Extract standing sub-runs first so we know exact elevated landing runs and their step-off ticks
    segs = []
    in_st = False
    s0 = 0
    for i, (_rx, _ry, st) in enumerate(route):
        if st > 0.5 and not in_st:
            s0 = i
            in_st = True
        elif st <= 0.5 and in_st:
            segs.append((s0, i - 1))
            in_st = False
    if in_st:
        segs.append((s0, len(route) - 1))

    elevated_runs = []  # (i_start, i_end, y_top, rx0, rx1, by_snap, stepoff_tick_set)
    for i0, i1 in segs:
        cur_y = round((route[i0][1] - 15.0) / 7.5) * 7.5
        run_i0 = i0
        for idx in range(i0 + 1, i1 + 1):
            yr = round((route[idx][1] - 15.0) / 7.5) * 7.5
            if abs(yr - cur_y) >= 1e-3:
                if cur_y >= 22.5:
                    elevated_runs.append((run_i0, idx - 1, cur_y))
                cur_y = yr
                run_i0 = idx
        if cur_y >= 22.5:
            elevated_runs.append((run_i0, i1, cur_y))

    # For each elevated run, identify its immediate monotonic step-off descent ticks (strictly after i_end,
    # airborne, monotonically descending, within <= 30u past rx_end)
    parsed_runs = []
    for run_i0, run_i1, y_top in elevated_runs:
        by_snap = max(0, int(math.floor((y_top + 0.5) / B)) - 1)
        rx0 = float(route[run_i0][0])
        rx1 = float(route[run_i1][0])
        stepoff_ticks: set[int] = set()
        # Only trace step-off if the next tick is airborne (not stepping up onto another standing surface)
        prev_y = float(route[run_i1][1])
        for t in range(run_i1 + 1, len(route)):
            rx, ry, st = route[t]
            if st > 0.5:
                break
            if ry > prev_y + 1e-6:
                break  # player jumped/rose -> NOT a passive step-off descent!
            if rx > rx1 + B:
                break  # beyond 1 block past the standing end
            stepoff_ticks.add(t)
            prev_y = float(ry)
        parsed_runs.append({
            "i0": run_i0,
            "i1": run_i1,
            "y_top": y_top,
            "by": by_snap,
            "rx0": rx0,
            "rx1": rx1,
            "stepoff_ticks": stepoff_ticks,
        })

    # 3. Build strict global solid_forbidden mask (for general majority-fill / non-landing cells)
    solid_forbidden = np.zeros((nx, ny), dtype=bool)
    for rx, ry, _st in route:
        px0, px1 = rx - 14.5, rx + 14.5
        py0, py1 = ry - 14.2, ry + 14.5
        bx0 = max(0, int(math.floor((px0 - c0) / B)))
        bx1 = min(nx - 1, int(math.floor((px1 - c0) / B)))
        by0 = max(0, int(math.floor(py0 / B)))
        by1 = min(ny - 1, int(math.floor(py1 / B)))
        for bx in range(bx0, bx1 + 1):
            for by in range(by0, by1 + 1):
                if _boxes_overlap(
                    c0 + bx * B, by * B, c0 + (bx + 1) * B, (by + 1) * B,
                    px0, py0, px1, py1,
                ):
                    solid_forbidden[bx, by] = True

    pad_reserved = np.zeros((nx, ny), dtype=bool)
    for o in orig_pads:
        bx = int(math.floor((o.x - c0) / B))
        by = int(math.floor(o.y / B))
        if 0 <= bx < nx and 0 <= by < ny:
            pad_reserved[bx, by] = True

    can_fill = (~solid_forbidden) & (~pad_reserved)

    def landing_cell_clear(bx: int, by: int, exempt_ticks: set[int]) -> bool:
        """True iff cell (bx, by) does NOT overlap any non-exempt tick (approach, rising, or unrelated)
        and is not pad-reserved."""
        if not (0 <= bx < nx and 0 <= by < ny) or pad_reserved[bx, by]:
            return False
        cx0, cy0, cx1, cy1 = c0 + bx * B, by * B, c0 + (bx + 1) * B, (by + 1) * B
        for t, (rx, ry, _st) in enumerate(route):
            if t in exempt_ticks:
                continue
            if _boxes_overlap(cx0, cy0, cx1, cy1, rx - 14.5, ry - 14.2, rx + 14.5, ry + 14.5):
                return False
        return True

    # 4. Compute 30x30 occupancy from pruned 7.5u solids
    occ = np.zeros((nx, ny), dtype=float)
    for bx in range(nx):
        for by in range(ny):
            occ[bx, by] = float(np.mean(pruned_sub[bx * 4:(bx + 1) * 4, by * 4:(by + 1) * 4]))

    grid = np.zeros((nx, ny), dtype=bool)
    landing_cells: set[tuple[int, int]] = set()
    retained_support_exemptions: dict[tuple[int, int], set[int]] = {}
    landing_snap_notes = []

    # 4a. Landing-preserving quantization with trailing-edge exemption & occupancy-backed column anchoring
    for run in parsed_runs:
        y_top = run["y_top"]
        by = run["by"]
        rx0, rx1 = run["rx0"], run["rx1"]
        exempt = run["stepoff_ticks"]

        bx_lo = max(0, int(math.floor((rx0 - 12.0 - c0) / B)))
        bx_hi = min(nx - 1, int(math.floor((rx1 + 12.0 - c0) / B)))
        span_cols = list(range(bx_lo, bx_hi + 1))

        # Anchor on columns with real original solid support at row by (or below), avoiding phantom upstream walls
        backed_cols = [bx for bx in span_cols if occ[bx, by] > 0.0]
        if not backed_cols:
            cx_mid = 0.5 * (rx0 + rx1)
            bx_mid = max(0, min(nx - 1, int(math.floor((cx_mid - c0) / B))))
            backed_cols = [bx_mid]

        placed_cols = []
        retained_via_exemption = []
        for bx in backed_cols:
            if landing_cell_clear(bx, by, exempt):
                grid[bx, by] = True
                landing_cells.add((bx, by))
                placed_cols.append(bx)
                if solid_forbidden[bx, by]:
                    retained_via_exemption.append(bx)
                    retained_support_exemptions[(bx, by)] = exempt

        # Extend 1-block landings to >= 2 blocks wide where clear (prefer downstream bx+1 so we don't shift wall left!)
        if len(placed_cols) == 1:
            bx = placed_cols[0]
            for cand_bx in (bx + 1, bx - 1):
                if landing_cell_clear(cand_bx, by, exempt):
                    grid[cand_bx, by] = True
                    landing_cells.add((cand_bx, by))
                    placed_cols.append(cand_bx)
                    if solid_forbidden[cand_bx, by]:
                        retained_via_exemption.append(cand_bx)
                        retained_support_exemptions[(cand_bx, by)] = exempt
                    break

        landing_snap_notes.append({
            "orig_y_top": round(y_top, 2),
            "snapped_y_top": float((by + 1) * B),
            "delta_y": round((by + 1) * B - y_top, 2),
            "rx_span": [round(rx0, 1), round(rx1, 1)],
            "backed_cols": backed_cols,
            "placed_cols": sorted(placed_cols),
            "retained_via_stepoff_exemption": sorted(retained_via_exemption),
            "stepoff_ticks_count": len(exempt),
        })

    # 4b. Majority-fill rule (occ >= 0.50, strict global clearance-safe)
    for bx in range(nx):
        for by in range(ny):
            if occ[bx, by] >= 0.50 and can_fill[bx, by]:
                grid[bx, by] = True

    # 4c. Grounded support cohesion pass for low/medium platforms (by in 1..2)
    # Allow filling directly below a retained landing cell using the SAME step-off exemption
    # (if the player stepped off (bx, by), they don't pass through (bx, y_sub < by) either when carried on top!)
    for bx in range(nx):
        for by in (1, 2):
            if grid[bx, by]:
                exempt = retained_support_exemptions.get((bx, by), set())
                if all(landing_cell_clear(bx, y_sub, exempt) for y_sub in range(0, by)):
                    for y_sub in range(0, by):
                        grid[bx, y_sub] = True

    # 4d. Drop isolated floating 1x1 specks (by >= 1, zero 4-neighbors, not a landing cell)
    dropped_floating_blocks = 0
    for bx in range(nx):
        for by in range(1, ny):
            if not grid[bx, by] or (bx, by) in landing_cells:
                continue
            nbrs = 0
            for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                nx_, ny_ = bx + dx, by + dy
                if 0 <= nx_ < nx and 0 <= ny_ < ny and grid[nx_, ny_]:
                    nbrs += 1
            if nbrs == 0:
                grid[bx, by] = False
                dropped_floating_blocks += 1

    # Merge grid cells into whole-block rectangles (exact multiples of 30u)
    rects_out: list[tuple[float, float, float, float]] = []
    for by in range(ny):
        bx = 0
        while bx < nx:
            if not grid[bx, by]:
                bx += 1
                continue
            start_bx = bx
            while bx < nx and grid[bx, by]:
                bx += 1
            rects_out.append((c0 + start_bx * B, by * B, c0 + bx * B, (by + 1) * B))

    rects_out.sort(key=lambda r: (r[0], r[2], r[1]))
    merged_rects: list[tuple[float, float, float, float]] = []
    for r in rects_out:
        if (
            merged_rects
            and abs(merged_rects[-1][0] - r[0]) < 1e-6
            and abs(merged_rects[-1][2] - r[2]) < 1e-6
            and abs(merged_rects[-1][3] - r[1]) < 1e-6
        ):
            prev = merged_rects[-1]
            merged_rects[-1] = (prev[0], prev[1], prev[2], r[3])
        else:
            merged_rects.append(r)

    # 5. Canonicalize hazards -> strictly grounded 30x30 oid=8 spikes (rot in {0, 180})
    def spike_clear_of_route(sx: float, sy: float) -> bool:
        for rx, ry, _st in route:
            if _boxes_overlap(sx - 8.0, sy - 10.0, sx + 8.0, sy + 10.0, rx - 14.5, ry - 14.5, rx + 14.5, ry + 14.5):
                return False
        return True

    def grounded_candidates(bx: int, rot: int, orig_y: float) -> list[float]:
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

    canon_hazards: list[LevelObject] = []
    hazard_audit: list[dict] = []
    dropped_reasons = Counter()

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
        placed = None
        fail_reason = "ungrounded"
        for dbx in (0, -1, 1):
            bx = bx_near + dbx
            if not (0 <= bx < nx):
                continue
            sx = c0 + bx * B + 15.0
            if abs(sx - o.x) > 32.0:
                continue
            y_cands = grounded_candidates(bx, rot, o.y)
            if not y_cands:
                continue
            fail_reason = "clearance_blocked"
            for sy in y_cands:
                if any(abs(sx - p.x) < 28.0 and abs(sy - p.y) < 28.0 for p in orig_pads):
                    continue
                if any(abs(sx - h.x) < 29.0 and abs(sy - h.y) < 15.0 for h in canon_hazards):
                    fail_reason = "duplicate_overlap"
                    continue
                if spike_clear_of_route(sx, sy):
                    placed = LevelObject(8, sx, sy, float(rot))
                    break
            if placed is not None:
                break

        if placed is not None:
            canon_hazards.append(placed)
            rec["action"] = "canonicalized_oid8"
            rec["new_pos"] = [round(placed.x, 2), round(placed.y, 2)]
            rec["new_rot"] = int(placed.rotation)
        else:
            rec["action"] = f"dropped_{fail_reason}"
            dropped_reasons[fail_reason] += 1
        hazard_audit.append(rec)

    canon_orbs = [replace(o) for o in orig_orbs]
    canon_pads = [replace(o) for o in orig_pads]

    blocks = S.tile_rects(merged_rects)
    all_objects = blocks + canon_hazards + canon_orbs + canon_pads + orig_portals
    cats = Counter(taxonomy.category(o.id) for o in (canon_hazards + canon_orbs + canon_pads))
    empty_guard_ok = len(blocks) > 0 and len(canon_hazards) > 0

    new_piece = {
        **piece,
        "objects": all_objects,
        "rects": merged_rects,
        "empty": False,
        "n_content": len(merged_rects) + len(canon_hazards) + len(canon_orbs) + len(canon_pads),
        "counts": {
            "solid_rectangles": len(merged_rects),
            "solid_blocks": len(blocks),
            "solid_area_blocks": round(sum((r[2] - r[0]) * (r[3] - r[1]) for r in merged_rects) / 900.0, 1),
            "hazards": cats.get("hazard", 0),
            "orbs": cats.get("orb", 0),
            "pads": cats.get("pad", 0),
            "other_pins": 0,
        },
    }
    audit = {
        "c0": c0,
        "c1_orig": round(c1, 3),
        "c1_grid": c1_grid,
        "grid_cols": nx,
        "pruned_raw_speck_components": pruned_speck_comps,
        "dropped_floating_1x1_blocks": dropped_floating_blocks,
        "landing_snaps": landing_snap_notes,
        "hazards_removed_count": len(orig_hazards) - len(canon_hazards),
        "hazard_dropped_reasons": dict(dropped_reasons),
        "hazards_removed": [h for h in hazard_audit if h["action"] != "canonicalized_oid8"],
        "hazard_audit": hazard_audit,
        "empty_guard_ok": empty_guard_ok,
    }
    return new_piece, audit


# ---------------------------------------------------------------- renderers (equal pixel scale)
def render_original_preview(case: dict, title: str, x0_view: float, x1_view: float, notes: bool) -> Image.Image:
    c = R.check_case(case)
    top, foot = 24, 42 if notes else 16
    w_px = int((x1_view - x0_view) * PX) + 2
    h_px = int(TALL * PX) + top + foot
    img = Image.new("RGB", (w_px, h_px), (248, 248, 245))
    d = ImageDraw.Draw(img)

    def at(x: float, y: float):
        return (x - x0_view) * PX, top + (TALL - y) * PX

    d.rectangle([0, at(0, 0)[1], img.width, img.height], fill=(225, 222, 212))
    for a, b, e, f in c["solids"]:
        d.rectangle([*at(a, f), *at(e, b)], fill=(92, 104, 122))
    for a, b, e, f in c["hazards"]:
        m = (a + e) / 2.0
        hangs = (
            any(s[0] <= m <= s[2] and abs(s[1] - f) < 2 for s in c["solids"])
            and b > 2
            and not any(s[0] <= m <= s[2] and abs(s[3] - b) < 2 for s in c["solids"])
        )
        d.polygon([at(a, f), at(m, b), at(e, f)] if hangs else [at(a, b), at(m, f), at(e, b)], fill=(200, 60, 50))
    for x, y in c["pins"]:
        px, py = at(x, y)
        d.ellipse([px - 8, py - 8, px + 8, py + 8], fill=(235, 190, 40), outline=(120, 90, 0))

    d.text((6, 5), title, fill=(30, 30, 30), font=_font(13))
    if notes:
        _draw_annotations(d, img, case, c, at)
    return img


def render_shape_correct(piece: dict, case: dict, title: str, x0_view: float, x1_view: float, notes: bool,
                         extra_route: list | None = None) -> Image.Image:
    c = R.check_case(case)
    top, foot = 24, 42 if notes else 16
    w_px = int((x1_view - x0_view) * PX) + 2
    h_px = int(TALL * PX) + top + foot
    img = Image.new("RGB", (w_px, h_px), (248, 248, 245))
    d = ImageDraw.Draw(img)

    def at(x: float, y: float):
        return (x - x0_view) * PX, top + (TALL - y) * PX

    d.rectangle([0, at(0, 0)[1], img.width, img.height], fill=(225, 222, 212))

    gx = math.floor(x0_view / B) * B
    while gx <= x1_view:
        px, _ = at(gx, 0)
        d.line([(px, top), (px, at(0, 0)[1])], fill=(238, 237, 232), width=1)
        gx += B
    for gy in range(30, int(TALL), 30):
        _, py = at(0, gy)
        d.line([(0, py), (img.width, py)], fill=(238, 237, 232), width=1)

    for o in piece["objects"]:
        if o.id != 1:
            continue
        sx, sy = S.scales(o)
        hw, hh = 15.0 * sx, 15.0 * sy
        p0 = at(o.x - hw, o.y + hh)
        p1 = at(o.x + hw, o.y - hh)
        is_whole = abs(sx - 1.0) <= 1e-6 and abs(sy - 1.0) <= 1e-6
        fill = (92, 104, 122)
        outline = (58, 68, 84) if is_whole else (150, 95, 70)
        d.rectangle([p0[0], p0[1], p1[0], p1[1]], fill=fill, outline=outline)

    for o in piece["objects"]:
        cat = taxonomy.category(o.id)
        info = taxonomy.info(o.id)
        if cat == "hazard":
            sx, sy = S.scales(o)
            if info is not None and info.radius is not None:
                cx, cy = at(o.x, o.y)
                r_hit = max(3.0, info.radius * max(sx, sy) * PX)
                r_vis = max(r_hit + 2.0, 0.5 * max(info.width or 30.0, info.height or 30.0) * max(sx, sy) * PX)
                d.ellipse([cx - r_vis, cy - r_vis, cx + r_vis, cy + r_vis], fill=(232, 165, 155), outline=(175, 45, 40), width=2)
                d.ellipse([cx - r_hit, cy - r_hit, cx + r_hit, cy + r_hit], fill=(200, 60, 50), outline=(120, 25, 25), width=1)
                d.ellipse([cx - 2, cy - 2, cx + 2, cy + 2], fill=(248, 248, 245))
            else:
                w = (info.width if info and info.width else 30.0) * sx
                h = (info.height if info and info.height else 30.0) * sy
                rot = int(round(o.rotation)) % 360
                if rot in (90, 270):
                    w, h = h, w
                a, b, e, f = o.x - w / 2.0, o.y - h / 2.0, o.x + w / 2.0, o.y + h / 2.0
                mx, my = (a + e) / 2.0, (b + f) / 2.0
                if rot == 180:
                    poly = [at(a, f), at(mx, b), at(e, f)]
                elif rot == 90:
                    poly = [at(a, b), at(e, my), at(a, f)]
                elif rot == 270:
                    poly = [at(e, b), at(a, my), at(e, f)]
                else:
                    poly = [at(a, b), at(mx, f), at(e, b)]
                d.polygon(poly, fill=(200, 60, 50), outline=(125, 30, 25))
        elif cat == "pad":
            w = (info.width if info and info.width else 25.0)
            h = max(6.0, (info.height if info and info.height else 4.0))
            p0 = at(o.x - w / 2.0, o.y + h / 2.0)
            p1 = at(o.x + w / 2.0, max(0.0, o.y - h / 2.0))
            d.rectangle([p0[0], p0[1], p1[0], p1[1]], fill=(240, 195, 30), outline=(125, 90, 0))
        elif cat == "orb":
            cx, cy = at(o.x, o.y)
            r_px = max(7.0, 0.5 * (info.width if info and info.width else 30.0) * PX * 0.65)
            d.ellipse([cx - r_px, cy - r_px, cx + r_px, cy + r_px], fill=(245, 205, 50), outline=(125, 90, 0), width=2)
            d.ellipse([cx - r_px * 0.45, cy - r_px * 0.45, cx + r_px * 0.45, cy + r_px * 0.45], fill=(248, 248, 245))

    d.text((6, 5), title, fill=(30, 30, 30), font=_font(13))
    if notes:
        _draw_annotations(d, img, case, c, at, extra_route=extra_route)
    return img


def _draw_annotations(d: ImageDraw.ImageDraw, img: Image.Image, case: dict, c: dict, at, extra_route: list | None = None):
    g = R.raster(c["solids"], c["x0"], c["x1"])
    lab, n = R.label(g)
    size = np.bincount(lab.ravel(), minlength=n + 1)
    for i, j in zip(*np.nonzero((lab > 0) & (size[lab] < R.AREA))):
        p, q = at(c["x0"] + i * R.CELL, (j + 1) * R.CELL)
        d.rectangle([p, q, p + R.CELL * PX, q + R.CELL * PX], fill=(240, 140, 30))
    if extra_route is not None and len(extra_route) > 1:
        d.line([at(x, y) for x, y, _s in extra_route], fill=(165, 130, 210), width=1)
    if c["route"] is not None and len(c["route"]) > 1:
        d.line([at(x, y) for x, y, _s in c["route"]], fill=(30, 110, 220), width=2)
        st = c["route"][:, 2] > 0.5
        for i in np.flatnonzero(st[1:] & ~st[:-1]) + 1:
            px, py = at(*c["route"][i, :2])
            d.ellipse([px - 4, py - 4, px + 4, py + 4], outline=(20, 140, 60), width=2)
    f = R.features(case)
    d.text((6, img.height - 35), "  ".join(f"{k} {f[k]:.2f}" for k in SHOWN[:7]), fill=(60, 60, 60), font=_font(11))
    d.text((6, img.height - 19), "  ".join(f"{k} {f[k]:.2f}" for k in SHOWN[7:]), fill=(60, 60, 60), font=_font(11))


def stack_vertical(images: list[Image.Image], gap: int = 8) -> Image.Image:
    w = max(im.width for im in images)
    h = sum(im.height for im in images) + gap * (len(images) - 1)
    out = Image.new("RGB", (w, h), (210, 210, 205))
    y = 0
    for im in images:
        out.paste(im, (0, y))
        y += im.height + gap
    return out


def verify_short_taps(local_level, inputs: list[bool], goal_x: float) -> dict:
    m = T.measure(local_level, inputs, goal_x=goal_x)
    s = m["summary"]
    return {
        "all_4_tick_taps_status": m["baseline"]["status"],
        "required_cube_presses": s.get("required_cube_presses"),
        "optional_cube_presses": s.get("optional_cube_presses"),
        "ordinary_taps_compared": s.get("ordinary_taps_compared"),
        "tap_window_min_ms": s.get("tap_window_min_ms"),
        "tap_window_median_ms": s.get("tap_window_median_ms"),
        "taps_under_17_ticks": s.get("taps_under_17_ticks"),
        "share_under_17_ticks": s.get("share_under_17_ticks"),
        "hold_only_presses": s.get("hold_only_presses"),
        "per_press": [
            {
                "index": row["index"],
                "tick": row["tick"],
                "x_local": row["x"],
                "required": row["required"],
                "class": row["class"],
                "tap_ms": row.get("tap_ms"),
                "own_obstacle_ms": row.get("own_obstacle_ms"),
                "passes": row.get("passes"),
            }
            for row in m.get("rows", [])
        ],
    }


def main():
    t_start = time.perf_counter()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    mem0 = memory_info_gb()
    print(f"[HAG-45] Start RAM={mem0}, simcore_dll={sim.simcore_dll()}", flush=True)
    if mem0["free_gb"] < 0.35:
        raise SystemExit(f"Aborted: free RAM too low ({mem0['free_gb']} GB)")

    with gzip.open(POOL_DIR / "pixelland.json.gz", "rt", encoding="utf-8") as f:
        cache = json.load(f)
    with open(POOL_DIR / "steps" / "pixelland_judged.json", "r", encoding="utf-8") as f:
        judged = json.load(f)["result"]
    hag42 = json.loads(HAG42_METRICS.read_text(encoding="utf-8")) if HAG42_METRICS.exists() else None

    frozen = RR.load_frozen(WEIGHTS_DIR)
    v = taxonomy.UNITS_PER_SECOND[SPEED]
    first = S.start_x(SPEED)
    limits = boundaries.load(BAND)
    reqs = cache["requests"]

    summary = {
        "schema": "hag45.retained_landing_supports_pilot/1",
        "ram_start": mem0,
        "simcore_dll": str(sim.simcore_dll()),
        "sections": {},
    }

    for sid, k, cidx in TARGETS:
        r = reqs[k]
        lay = cache["candidates"][k][cidx]
        jrow = judged[k]["rows"][cidx]
        enter, leave = ends(reqs, k)
        a, b = v * r["start"], v * r["end"]
        stand = max(first, a - S.LEAD)
        c0 = math.ceil(max(a, stand + S.LEAD, v * 2.0 if k == 0 else 0.0) / B - 1e-9) * B
        frame = stand - first
        target_p = pace_target(r["cond"], (b - a) / v)

        orig_piece = S.build_piece(lay, r["mode"], a, b, c0, enter, leave)
        assert orig_piece is not None

        t0 = time.perf_counter()
        orig_res = S._check(orig_piece, r["mode"], SPEED, frame, b, enter, leave, limits, 4.0)
        orig_dt = round(time.perf_counter() - t0, 3)
        assert orig_res["pass"]

        orig_local = S._level([replace(o, x=o.x - frame) for o in orig_piece["objects"]], SPEED, enter)
        orig_inputs = list(orig_res["inputs"])
        orig_route = played_route(orig_local, orig_inputs, frame)
        orig_case = piece_to_case(orig_piece, r["mode"], orig_route, f"{sid}_orig")
        orig_counts = count_piece_raw(orig_piece, orig_case)
        orig_tap = verify_short_taps(orig_local, orig_inputs, goal_x=orig_piece["x_clear"] - frame)

        # Canonicalize with HAG-45 retained-landing-supports correction
        canon_piece, canon_audit = canonicalize_piece_retained_landings(orig_piece, orig_route, r["mode"])
        assert canon_audit["empty_guard_ok"], f"Anti-empty guard tripped on {sid}"

        # Same-input replay verdict
        canon_local = S._level([replace(o, x=o.x - frame) for o in canon_piece["objects"]], SPEED, enter)
        same_play = S.play(canon_local, orig_inputs)
        same_views = same_play["views"]
        same_last_x = float(same_views[-1][0]) + frame if same_views else frame
        same_route = [[float(vw[0]) + frame, float(vw[1]), 1.0 if vw[6] else 0.0] for vw in same_views]
        same_alive_all = (not same_play["dead"]) and len(same_views) == len(orig_inputs) + 1
        same_reached_clear = (not same_play["dead"]) and same_last_x >= canon_piece["x_clear"] - 1.0
        same_resting_exit = bool(same_views) and S.resting(same_views[-1], SPEED, leave)
        n_cmp = min(len(orig_route), len(same_route))
        max_abs_dy = round(max((abs(orig_route[i][1] - same_route[i][1]) for i in range(n_cmp)), default=0.0), 2)

        same_input_verdict = {
            "alive_full_inputs": same_alive_all,
            "dead": bool(same_play["dead"]),
            "reached_x_clear": same_reached_clear,
            "resting_at_exit": same_resting_exit,
            "last_x_world": round(same_last_x, 2),
            "x_clear_world": round(float(canon_piece["x_clear"]), 2),
            "ticks_survived": len(same_views),
            "orig_ticks": len(orig_route),
            "max_abs_dy_on_shared_ticks": max_abs_dy,
            "activated_oids": sorted(int(x) for x in same_play["activated"]),
            "comfortable_on_surviving_orig_inputs": None,
        }
        if same_alive_all:
            cm_inp, tr, cm_ok = playability.comfortable(canon_local, orig_inputs, goal_x=canon_piece["x_clear"] - frame)
            req_wins = [
                round((p.early_ticks + p.late_ticks + 1) * 1000.0 / 240.0, 1)
                for p in tr.presses if p.required
            ]
            same_input_verdict["comfortable_on_surviving_orig_inputs"] = {
                "ok": bool(cm_ok),
                "required_presses": len(req_wins),
                "min_required_window_ms": min(req_wins) if req_wins else None,
                "required_windows_ms": req_wins,
                "short_tap": verify_short_taps(canon_local, cm_inp, goal_x=canon_piece["x_clear"] - frame),
            }

        # Independent S._check verdict
        t1 = time.perf_counter()
        canon_res = S._check(canon_piece, r["mode"], SPEED, frame, b, enter, leave, limits, 4.0)
        canon_dt = round(time.perf_counter() - t1, 3)

        if canon_res["pass"]:
            canon_inputs = list(canon_res["inputs"])
            canon_play = S.play(canon_local, canon_inputs)
            canon_route = [[float(vw[0]) + frame, float(vw[1]), 1.0 if vw[6] else 0.0] for vw in canon_play["views"]]
            canon_tap = verify_short_taps(canon_local, canon_inputs, goal_x=canon_piece["x_clear"] - frame)
            canon_activated = sorted(int(x) for x in canon_play["activated"])
        else:
            canon_inputs = None
            canon_route = same_route
            canon_tap = None
            canon_activated = []

        canon_case = piece_to_case(canon_piece, r["mode"], canon_route, f"{sid}_hag45")
        canon_counts = count_piece_raw(canon_piece, canon_case)

        _, sc_orig = SRC.scores_of([orig_case], frozen)
        _, sc_canon = SRC.scores_of([canon_case], frozen)
        orig_scores = {k_: round(float(v_[0]), 4) for k_, v_ in sc_orig.items()}
        canon_scores = {k_: round(float(v_[0]), 4) for k_, v_ in sc_canon.items()}

        canon_check_verdict = {
            "dt_s": canon_dt,
            "pass": bool(canon_res["pass"]),
            "fair": bool(canon_res.get("fair")),
            "active": bool(canon_piece["n_content"]) and S.is_active(r["mode"], canon_res) if canon_res["pass"] else False,
            "presses": canon_res.get("presses"),
            "pace_target": round(target_p, 4),
            "pace_gap": round(abs((canon_res.get("presses") or 0) - target_p), 4) if canon_res["pass"] else None,
            "min_window_ms": canon_res.get("min_window_ms"),
            "why": canon_res.get("why"),
            "activated_oids": canon_activated,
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
            "short_tap": orig_tap,
            "matches_cached_judged": (
                orig_res.get("presses") == jrow.get("presses")
                and orig_res.get("min_window_ms") == jrow.get("min_window_ms")
                and bool(orig_res.get("fair")) == bool(jrow.get("fair"))
            ),
        }

        # Equal-scale matched PNGs (identical x0_view, x1_view, PX, TALL across all 3 panels)
        x0_view = float(orig_case["x0"]) - B
        x1_view = float(orig_case["x1"]) + B

        t_orig = (
            f"1. ORIGINAL PREVIEW | pixelland {sid} cand {cidx} | "
            f"1x1: {orig_counts['solid_objects_whole_1x1']}/{orig_counts['solid_objects_total']} | "
            f"std oid=8: {orig_counts['hazards_std_30x30_oid8']}/{orig_counts['hazards_total']} "
            f"({orig_counts['hazards_saws']} saw as triangle)"
        )
        t_shape = (
            f"2. SHAPE-CORRECT (raw geo) | pixelland {sid} cand {cidx} | "
            f"orange = sub-block ({orig_counts['solid_objects_subblock_scaled']}/{orig_counts['solid_objects_total']}), "
            f"saws=circles ({orig_counts['hazards_saws']}), pads=bars ({orig_counts['pads_count']})"
        )
        verdict_tag = (
            f"same-in: {'ALIVE' if same_alive_all else 'DEAD@' + str(int(round(same_last_x)))} | "
            f"_check: {'PASS/FAIR' if (canon_check_verdict['pass'] and canon_check_verdict['fair']) else ('PASS/UNFAIR' if canon_check_verdict['pass'] else 'FAIL')} "
            f"(p={canon_check_verdict['presses']}, {canon_check_verdict['min_window_ms']}ms)"
        )
        t_canon = (
            f"3. HAG-45 RETAINED LANDINGS | "
            f"1x1: {canon_counts['solid_objects_whole_1x1']}/{canon_counts['solid_objects_total']} (100%) | "
            f"oid=8: {canon_counts['hazards_std_30x30_oid8']}/{canon_counts['hazards_total']} | {verdict_tag}"
        )

        im1_c = render_original_preview(orig_case, t_orig, x0_view, x1_view, notes=False)
        im2_c = render_shape_correct(orig_piece, orig_case, t_shape, x0_view, x1_view, notes=False)
        im3_c = render_shape_correct(canon_piece, canon_case, t_canon, x0_view, x1_view, notes=False)
        assert im1_c.size == im2_c.size == im3_c.size

        im1_c.save(OUT_DIR / f"{sid}_01_original_preview.png")
        im2_c.save(OUT_DIR / f"{sid}_02_shape_correct_preview.png")
        im3_c.save(OUT_DIR / f"{sid}_03_hag45_retained_landings.png")
        stack_vertical([im1_c, im2_c, im3_c]).save(OUT_DIR / f"{sid}_compare_clean.png")

        im1_a = render_original_preview(orig_case, t_orig, x0_view, x1_view, notes=True)
        im2_a = render_shape_correct(orig_piece, orig_case, t_shape, x0_view, x1_view, notes=True)
        im3_a = render_shape_correct(canon_piece, canon_case, t_canon, x0_view, x1_view, notes=True, extra_route=orig_route)
        assert im1_a.size == im2_a.size == im3_a.size
        stack_vertical([im1_a, im2_a, im3_a]).save(OUT_DIR / f"{sid}_compare_annotated.png")

        hag42_ref = None
        if hag42 and sid in hag42.get("sections", {}):
            h42c = hag42["sections"][sid]["canonicalized"]
            hag42_ref = {
                "solid_objects_whole_1x1": h42c["counts"]["solid_objects_whole_1x1"],
                "hazards_total": h42c["counts"]["hazards_total"],
                "same_input_alive": h42c["same_input_replay"]["alive_full_inputs"],
                "same_input_last_x": h42c["same_input_replay"]["last_x_world"],
                "check_pass": h42c["check"]["pass"],
                "check_fair": h42c["check"]["fair"],
                "check_presses": h42c["check"]["presses"],
                "check_min_window_ms": h42c["check"]["min_window_ms"],
            }

        summary["sections"][sid] = {
            "section_index": k,
            "baseline_candidate": cidx,
            "mode": r["mode"],
            "time_span": [r["start"], r["end"]],
            "panel_size_px_clean": list(im1_c.size),
            "panel_size_px_annotated": list(im1_a.size),
            "hag42_prior_summary": hag42_ref,
            "original": {
                "counts": orig_counts,
                "scores": orig_scores,
                "check": orig_check_verdict,
            },
            "hag45_canonicalized": {
                "counts": canon_counts,
                "scores": canon_scores,
                "same_input_replay": same_input_verdict,
                "check": canon_check_verdict,
                "audit": canon_audit,
            },
        }
        print(
            f"[HAG-45] {sid}: whole={canon_counts['solid_objects_whole_1x1']}/{canon_counts['solid_objects_total']} (100%), "
            f"hazards {orig_counts['hazards_total']}->{canon_counts['hazards_total']} (removed={canon_audit['hazards_removed_count']}: {canon_audit['hazard_dropped_reasons']}), "
            f"same_in_alive={same_alive_all} (last_x={same_last_x:.1f}), "
            f"_check pass={canon_check_verdict['pass']} fair={canon_check_verdict['fair']} active={canon_check_verdict['active']} "
            f"presses={canon_check_verdict['presses']} (target={target_p:.2f}) win={canon_check_verdict['min_window_ms']}ms "
            f"taps<17={canon_tap['taps_under_17_ticks'] if canon_tap else None}",
            flush=True,
        )

    summary["ram_end"] = memory_info_gb()
    summary["elapsed_s"] = round(time.perf_counter() - t_start, 2)
    (OUT_DIR / "metrics.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"[HAG-45] Done in {summary['elapsed_s']}s, RAM_end={summary['ram_end']}", flush=True)


if __name__ == "__main__":
    main()
