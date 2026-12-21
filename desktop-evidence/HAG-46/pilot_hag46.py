"""HAG-46 isolated visual & physics pilot: preserve original route at walls and exits on
Pixelland s02 (cand 7) and s05 (cand 0) ONLY, with minimal whole-block edits and ZERO further
hazard removal vs HAG-45.

Read-only against gd-maker, TASK-012 cached pools, and HAG-42/HAG-45 frozen scratch.
Writes outputs ONLY to C:/Users/atomi/HarnessAgents/hive/agents/mira-mxtw2kso/scratch/HAG-46/.
"""
from __future__ import annotations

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
HAG45_DIR = Path(r"C:\Users\atomi\HarnessAgents\hive\agents\mira-mxtw2kso\scratch\HAG-45")
OUT_DIR = Path(r"C:\Users\atomi\HarnessAgents\hive\agents\mira-mxtw2kso\scratch\HAG-46")

sys.path.insert(0, str(GD_ROOT))
sys.path.insert(0, str(GD_ROOT / "scripts"))
sys.path.insert(0, str(HAG45_DIR))

from gdmaker import boundaries, playability, sim
from gdmaker.ir import taxonomy
from gdmaker.learned import song_v2 as S
import pilot_hag45 as P45
import s7_readability_compare as SRC
import s7_readability_ranker as RR

B = P45.B
SPEED = P45.SPEED
BAND = P45.BAND


def grid_from_rects(rects: list, c0: float, nx: int, ny: int = 12) -> list[list[bool]]:
    g = [[False] * ny for _ in range(nx)]
    for x0, y0, x1, y1 in rects:
        bx0 = int(round((x0 - c0) / B))
        bx1 = int(round((x1 - c0) / B))
        by0 = int(round(y0 / B))
        by1 = int(round(y1 / B))
        for bx in range(bx0, bx1):
            for by in range(by0, by1):
                if 0 <= bx < nx and 0 <= by < ny:
                    g[bx][by] = True
    return g


def rects_from_grid(grid: list[list[bool]], c0: float) -> list[tuple[float, float, float, float]]:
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


def rebuild_with_grid(base_piece: dict, grid: list[list[bool]], c0: float) -> dict:
    """Rebuilds solid blocks from whole-block grid while preserving EXACT non-solid objects (zero hazard removal)."""
    merged_rects = rects_from_grid(grid, c0)
    blocks = S.tile_rects(merged_rects)
    non_solids = [o for o in base_piece["objects"] if o.id != 1]
    cats = Counter(taxonomy.category(o.id) for o in non_solids)
    return {
        **base_piece,
        "objects": blocks + non_solids,
        "rects": merged_rects,
        "empty": False,
        "n_content": len(merged_rects) + cats.get("hazard", 0) + cats.get("orb", 0) + cats.get("pad", 0),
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


def cell_free_of_objects(bx: int, by: int, c0: float, non_solids: list) -> bool:
    cx0, cy0, cx1, cy1 = c0 + bx * B, by * B, c0 + (bx + 1) * B, (by + 1) * B
    for o in non_solids:
        cat = taxonomy.category(o.id)
        if cat in ("hazard", "pad", "orb"):
            if cx0 + 1.0 < o.x < cx1 - 1.0 and cy0 + 1.0 < o.y < cy1 - 1.0:
                return False
    return True


def cell_clear_of_inner_crash_box(bx: int, by: int, c0: float, route: list[list[float]]) -> bool:
    """GD cube inner crash hitbox is 9x9 ([rx-4.5, rx+4.5] x [ry-4.5, ry+4.5]); checking slightly wider
    (±5.0) avoids wall crashes while permitting harmless outer-box snap-up landings onto top y_top."""
    cx0, cy0, cx1, cy1 = c0 + bx * B, by * B, c0 + (bx + 1) * B, (by + 1) * B
    for rx, ry, _st in route:
        if P45._boxes_overlap(cx0, cy0, cx1, cy1, rx - 5.0, ry - 5.0, rx + 5.0, ry + 5.0):
            return False
    return True


def eval_same_input(piece: dict, orig_inputs: list[bool], orig_route: list[list[float]], frame: float, enter: str, leave: str) -> dict:
    loc = S._level([replace(o, x=o.x - frame) for o in piece["objects"]], SPEED, enter)
    sp = S.play(loc, orig_inputs)
    vws = sp["views"]
    last_x = float(vws[-1][0]) + frame if vws else frame
    last_y = float(vws[-1][1]) if vws else -1.0
    last_ground = bool(vws[-1][6]) if vws else False
    alive = (not sp["dead"]) and len(vws) == len(orig_inputs) + 1
    reached = (not sp["dead"]) and last_x >= piece["x_clear"] - 1.0
    resting = bool(vws) and S.resting(vws[-1], SPEED, leave)
    route = [[float(vw[0]) + frame, float(vw[1]), 1.0 if vw[6] else 0.0] for vw in vws]
    n_cmp = min(len(orig_route), len(route))
    max_dy = round(max((abs(orig_route[i][1] - route[i][1]) for i in range(n_cmp)), default=0.0), 2)
    return {
        "alive_full_inputs": alive,
        "dead": bool(sp["dead"]),
        "reached_x_clear": reached,
        "resting_at_exit": resting,
        "last_x_world": round(last_x, 2),
        "last_y_world": round(last_y, 2),
        "last_on_ground": last_ground,
        "x_clear_world": round(float(piece["x_clear"]), 2),
        "ticks_survived": len(vws),
        "orig_ticks": len(orig_route),
        "max_abs_dy_on_shared_ticks": max_dy,
        "activated_oids": sorted(int(x) for x in sp["activated"]),
        "route": route,
        "local": loc,
    }


def apply_minimal_route_preserving_edits(
    base_piece: dict,
    base_audit: dict,
    orig_inputs: list[bool],
    orig_route: list[list[float]],
    frame: float,
    enter: str,
    leave: str,
) -> tuple[dict, dict, list[dict]]:
    """Minimal whole-block refinement on top of HAG-45 (ZERO hazard changes):
    - Rule A (buffer-jump ceiling-snap fallback): if exact original replay dies, test raising by +1 row
      (ceil(y_top/30)) a single backed_col of any pre-death floor-snapped brief/buffer-jump landing
      (delta_y < 0, stepoff_ticks == 0) that is clear of objects and inner crash box.
    - Rule B (exit-phase upstream shift): if exact original replay survives to x_clear but is still
      descending at exit (resting_at_exit == False), test shifting the last elevated landing block 1 col
      upstream into its backed_col (bx -> bx - 1) where clear of objects and inner crash box.
    """
    c0 = base_audit["c0"]
    nx = base_audit["grid_cols"]
    ny = 12
    non_solids = [o for o in base_piece["objects"] if o.id != 1]
    grid = grid_from_rects(base_piece["rects"], c0, nx, ny)
    cur_piece = base_piece
    cur_eval = eval_same_input(cur_piece, orig_inputs, orig_route, frame, enter, leave)
    edits_applied: list[dict] = []

    # Rule A: fix missed buffer-jump / wall collision via minimal +1 whole block at ceil(y_top / 30)
    if not cur_eval["alive_full_inputs"]:
        death_x = cur_eval["last_x_world"]
        for snap in base_audit["landing_snaps"]:
            if snap["delta_y"] >= 0 or snap["stepoff_ticks_count"] != 0:
                continue
            if snap["rx_span"][0] >= death_x:
                continue
            by_snapped = int(round(snap["snapped_y_top"] / B)) - 1
            by_ceil = by_snapped + 1
            if by_ceil >= ny:
                continue
            for bx in snap["backed_cols"]:
                if grid[bx][by_ceil]:
                    continue
                if not cell_free_of_objects(bx, by_ceil, c0, non_solids):
                    continue
                cand_grid = [col[:] for col in grid]
                cand_grid[bx][by_ceil] = True
                # Keep grounded support under raised block if clear
                for ys in range(0, by_ceil):
                    if not cand_grid[bx][ys] and cell_free_of_objects(bx, ys, c0, non_solids):
                        cand_grid[bx][ys] = True
                cand_piece = rebuild_with_grid(cur_piece, cand_grid, c0)
                cand_eval = eval_same_input(cand_piece, orig_inputs, orig_route, frame, enter, leave)
                if cand_eval["alive_full_inputs"] and cand_eval["resting_at_exit"]:
                    edits_applied.append({
                        "rule": "buffer_jump_ceil_snap",
                        "reason": f"same_input died at x={death_x:.1f} after floor-snapped buffer landing y_top={snap['orig_y_top']}->{snap['snapped_y_top']}",
                        "blocks_added": [[bx, by_ceil]],
                        "blocks_removed": [],
                        "world_box": [c0 + bx * B, by_ceil * B, c0 + (bx + 1) * B, (by_ceil + 1) * B],
                        "net_block_delta": len(cand_piece["objects"]) - len(cur_piece["objects"]),
                    })
                    grid = cand_grid
                    cur_piece = cand_piece
                    cur_eval = cand_eval
                    break
            if cur_eval["alive_full_inputs"]:
                break

    # Rule B: fix descending exit via minimal 1-block upstream alignment to backed_col
    if cur_eval["alive_full_inputs"] and cur_eval["reached_x_clear"] and not cur_eval["resting_at_exit"]:
        for snap in reversed(base_audit["landing_snaps"]):
            by_top = int(round(snap["snapped_y_top"] / B)) - 1
            placed = snap["placed_cols"]
            backed = snap["backed_cols"]
            if not placed:
                continue
            bx_right = max(placed)
            bx_up = bx_right - 1
            if bx_up not in backed or bx_up < 0 or grid[bx_up][by_top]:
                continue
            # Require no hazard resting on (bx_right, by_top) so shifting never ungrounds a spike!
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
            if not cell_free_of_objects(bx_up, by_top, c0, non_solids):
                continue
            if not cell_clear_of_inner_crash_box(bx_up, by_top, c0, orig_route):
                continue
            cand_grid = [col[:] for col in grid]
            cand_grid[bx_right][by_top] = False
            cand_grid[bx_up][by_top] = True
            cand_piece = rebuild_with_grid(cur_piece, cand_grid, c0)
            cand_eval = eval_same_input(cand_piece, orig_inputs, orig_route, frame, enter, leave)
            if cand_eval["alive_full_inputs"] and cand_eval["resting_at_exit"]:
                edits_applied.append({
                    "rule": "exit_phase_upstream_align",
                    "reason": f"same_input survived to x={cur_eval['last_x_world']:.1f} but descending at exit (y={cur_eval['last_y_world']:.1f}, on_ground={cur_eval['last_on_ground']})",
                    "blocks_added": [[bx_up, by_top]],
                    "blocks_removed": [[bx_right, by_top]],
                    "world_box_removed": [c0 + bx_right * B, by_top * B, c0 + (bx_right + 1) * B, (by_top + 1) * B],
                    "world_box_added": [c0 + bx_up * B, by_top * B, c0 + (bx_up + 1) * B, (by_top + 1) * B],
                    "net_block_delta": len(cand_piece["objects"]) - len(cur_piece["objects"]),
                })
                grid = cand_grid
                cur_piece = cand_piece
                cur_eval = cand_eval
                break

    return cur_piece, cur_eval, edits_applied


def main():
    t_start = time.perf_counter()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    mem0 = P45.memory_info_gb()
    print(f"[HAG-46] Start RAM={mem0}, simcore_dll={sim.simcore_dll()}", flush=True)
    if mem0["free_gb"] < 0.35:
        raise SystemExit(f"Aborted: free RAM too low ({mem0['free_gb']} GB)")

    with gzip.open(P45.POOL_DIR / "pixelland.json.gz", "rt", encoding="utf-8") as f:
        cache = json.load(f)
    with open(P45.POOL_DIR / "steps" / "pixelland_judged.json", "r", encoding="utf-8") as f:
        judged = json.load(f)["result"]
    hag45_metrics = json.loads((HAG45_DIR / "metrics.json").read_text(encoding="utf-8"))

    frozen = RR.load_frozen(P45.WEIGHTS_DIR)
    v = taxonomy.UNITS_PER_SECOND[SPEED]
    first = S.start_x(SPEED)
    limits = boundaries.load(BAND)
    reqs = cache["requests"]

    summary = {
        "schema": "hag46.wall_and_exit_preservation_pilot/1",
        "ram_start": mem0,
        "simcore_dll": str(sim.simcore_dll()),
        "sections": {},
    }

    for sid, k, cidx in P45.TARGETS:
        r = reqs[k]
        lay = cache["candidates"][k][cidx]
        jrow = judged[k]["rows"][cidx]
        enter, leave = P45.ends(reqs, k)
        a, b = v * r["start"], v * r["end"]
        stand = max(first, a - S.LEAD)
        c0 = math.ceil(max(a, stand + S.LEAD, v * 2.0 if k == 0 else 0.0) / B - 1e-9) * B
        frame = stand - first
        target_p = P45.pace_target(r["cond"], (b - a) / v)

        orig_piece = S.build_piece(lay, r["mode"], a, b, c0, enter, leave)
        assert orig_piece is not None

        t0 = time.perf_counter()
        orig_res = S._check(orig_piece, r["mode"], SPEED, frame, b, enter, leave, limits, 4.0)
        orig_dt = round(time.perf_counter() - t0, 3)
        assert orig_res["pass"]

        orig_local = S._level([replace(o, x=o.x - frame) for o in orig_piece["objects"]], SPEED, enter)
        orig_inputs = list(orig_res["inputs"])
        orig_route = P45.played_route(orig_local, orig_inputs, frame)
        orig_case = P45.piece_to_case(orig_piece, r["mode"], orig_route, f"{sid}_orig")
        orig_counts = P45.count_piece_raw(orig_piece, orig_case)
        orig_tap = P45.verify_short_taps(orig_local, orig_inputs, goal_x=orig_piece["x_clear"] - frame)

        # Build HAG-45 baseline piece, then apply HAG-46 minimal whole-block route-preserving edits
        hag45_piece, hag45_audit = P45.canonicalize_piece_retained_landings(orig_piece, orig_route, r["mode"])
        hag46_piece, same_eval, minimal_edits = apply_minimal_route_preserving_edits(
            hag45_piece, hag45_audit, orig_inputs, orig_route, frame, enter, leave
        )

        # Hard boundary check: NO further hazard removal vs HAG-45!
        h45_haz = sum(1 for o in hag45_piece["objects"] if taxonomy.category(o.id) == "hazard")
        h46_haz = sum(1 for o in hag46_piece["objects"] if taxonomy.category(o.id) == "hazard")
        assert h46_haz == h45_haz, f"Hazard count changed on {sid}: {h45_haz} -> {h46_haz}"

        same_route = same_eval.pop("route")
        canon_local = same_eval.pop("local")
        same_eval["comfortable_on_surviving_orig_inputs"] = None
        if same_eval["alive_full_inputs"]:
            cm_inp, tr, cm_ok = playability.comfortable(canon_local, orig_inputs, goal_x=hag46_piece["x_clear"] - frame)
            req_wins = [
                round((p.early_ticks + p.late_ticks + 1) * 1000.0 / 240.0, 1)
                for p in tr.presses if p.required
            ]
            same_eval["comfortable_on_surviving_orig_inputs"] = {
                "ok": bool(cm_ok),
                "required_presses": len(req_wins),
                "min_required_window_ms": min(req_wins) if req_wins else None,
                "required_windows_ms": req_wins,
                "short_tap": P45.verify_short_taps(canon_local, cm_inp, goal_x=hag46_piece["x_clear"] - frame),
            }

        # Independent fresh song_v2._check
        t1 = time.perf_counter()
        canon_res = S._check(hag46_piece, r["mode"], SPEED, frame, b, enter, leave, limits, 4.0)
        canon_dt = round(time.perf_counter() - t1, 3)

        if canon_res["pass"]:
            canon_inputs = list(canon_res["inputs"])
            canon_play = S.play(canon_local, canon_inputs)
            canon_route = [[float(vw[0]) + frame, float(vw[1]), 1.0 if vw[6] else 0.0] for vw in canon_play["views"]]
            canon_tap = P45.verify_short_taps(canon_local, canon_inputs, goal_x=hag46_piece["x_clear"] - frame)
            canon_activated = sorted(int(x) for x in canon_play["activated"])
            canon_exit_resting = bool(canon_play["views"]) and S.resting(canon_play["views"][-1], SPEED, leave)
        else:
            canon_inputs = None
            canon_route = same_route
            canon_tap = None
            canon_activated = []
            canon_exit_resting = False

        canon_case = P45.piece_to_case(hag46_piece, r["mode"], canon_route, f"{sid}_hag46")
        canon_counts = P45.count_piece_raw(hag46_piece, canon_case)

        # Verify 100% whole 1x1 squares & 100% grounded oid=8 spikes
        assert canon_counts["solid_objects_subblock_scaled"] == 0
        assert canon_counts["hazards_strictly_grounded"] == canon_counts["hazards_total"]

        _, sc_orig = SRC.scores_of([orig_case], frozen)
        _, sc_canon = SRC.scores_of([canon_case], frozen)
        orig_scores = {k_: round(float(v_[0]), 4) for k_, v_ in sc_orig.items()}
        canon_scores = {k_: round(float(v_[0]), 4) for k_, v_ in sc_canon.items()}

        canon_check_verdict = {
            "dt_s": canon_dt,
            "pass": bool(canon_res["pass"]),
            "fair": bool(canon_res.get("fair")),
            "active": bool(hag46_piece["n_content"]) and S.is_active(r["mode"], canon_res) if canon_res["pass"] else False,
            "resting_at_exit": canon_exit_resting,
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
        same_tag = (
            f"orig-in: {'ALIVE+REST' if (same_eval['alive_full_inputs'] and same_eval['resting_at_exit']) else ('ALIVE/NO-REST' if same_eval['alive_full_inputs'] else 'DEAD@' + str(int(round(same_eval['last_x_world']))))}"
        )
        fresh_tag = (
            f"_check: {'PASS/FAIR' if (canon_check_verdict['pass'] and canon_check_verdict['fair']) else ('PASS/UNFAIR' if canon_check_verdict['pass'] else 'FAIL')} "
            f"(p={canon_check_verdict['presses']}, {canon_check_verdict['min_window_ms']}ms)"
        )
        t_canon = (
            f"3. HAG-46 WALL+EXIT FIX | "
            f"1x1: {canon_counts['solid_objects_whole_1x1']}/{canon_counts['solid_objects_total']} (100%) | "
            f"oid=8: {canon_counts['hazards_std_30x30_oid8']}/{canon_counts['hazards_total']} | {same_tag} | {fresh_tag}"
        )

        im1_c = P45.render_original_preview(orig_case, t_orig, x0_view, x1_view, notes=False)
        im2_c = P45.render_shape_correct(orig_piece, orig_case, t_shape, x0_view, x1_view, notes=False)
        im3_c = P45.render_shape_correct(hag46_piece, canon_case, t_canon, x0_view, x1_view, notes=False)
        assert im1_c.size == im2_c.size == im3_c.size

        im1_c.save(OUT_DIR / f"{sid}_01_original_preview.png")
        im2_c.save(OUT_DIR / f"{sid}_02_shape_correct_preview.png")
        im3_c.save(OUT_DIR / f"{sid}_03_hag46_wall_exit_fix.png")
        P45.stack_vertical([im1_c, im2_c, im3_c]).save(OUT_DIR / f"{sid}_compare_clean.png")

        im1_a = P45.render_original_preview(orig_case, t_orig, x0_view, x1_view, notes=True)
        im2_a = P45.render_shape_correct(orig_piece, orig_case, t_shape, x0_view, x1_view, notes=True)
        im3_a = P45.render_shape_correct(hag46_piece, canon_case, t_canon, x0_view, x1_view, notes=True, extra_route=orig_route)
        assert im1_a.size == im2_a.size == im3_a.size
        P45.stack_vertical([im1_a, im2_a, im3_a]).save(OUT_DIR / f"{sid}_compare_annotated.png")

        h45_c = hag45_metrics["sections"][sid]["hag45_canonicalized"]
        summary["sections"][sid] = {
            "section_index": k,
            "baseline_candidate": cidx,
            "mode": r["mode"],
            "time_span": [r["start"], r["end"]],
            "panel_size_px_clean": list(im1_c.size),
            "panel_size_px_annotated": list(im1_a.size),
            "hag45_prior_summary": {
                "solid_objects_whole_1x1": h45_c["counts"]["solid_objects_whole_1x1"],
                "hazards_total": h45_c["counts"]["hazards_total"],
                "same_input_alive": h45_c["same_input_replay"]["alive_full_inputs"],
                "same_input_resting": h45_c["same_input_replay"]["resting_at_exit"],
                "same_input_last_x": h45_c["same_input_replay"]["last_x_world"],
                "check_pass": h45_c["check"]["pass"],
                "check_fair": h45_c["check"]["fair"],
                "check_presses": h45_c["check"]["presses"],
                "check_min_window_ms": h45_c["check"]["min_window_ms"],
            },
            "original": {
                "counts": orig_counts,
                "scores": orig_scores,
                "check": orig_check_verdict,
            },
            "hag46_canonicalized": {
                "minimal_edits_over_hag45": minimal_edits,
                "further_hazards_removed_vs_hag45": h45_haz - h46_haz,
                "counts": canon_counts,
                "scores": canon_scores,
                "same_input_replay": same_eval,
                "check": canon_check_verdict,
                "hazards_removed_vs_original": hag45_audit["hazards_removed"],
                "hazard_dropped_reasons_vs_original": hag45_audit["hazard_dropped_reasons"],
            },
        }
        print(
            f"[HAG-46] {sid}: whole={canon_counts['solid_objects_whole_1x1']}/{canon_counts['solid_objects_total']} (100%), "
            f"hazards={canon_counts['hazards_total']} (delta_vs_HAG45={h46_haz - h45_haz}), "
            f"same_in: alive={same_eval['alive_full_inputs']} rest={same_eval['resting_at_exit']} last=({same_eval['last_x_world']},{same_eval['last_y_world']}), "
            f"same_cm_win={same_eval['comfortable_on_surviving_orig_inputs']['min_required_window_ms'] if same_eval['comfortable_on_surviving_orig_inputs'] else None}ms, "
            f"fresh _check: pass={canon_check_verdict['pass']} fair={canon_check_verdict['fair']} active={canon_check_verdict['active']} "
            f"p={canon_check_verdict['presses']} win={canon_check_verdict['min_window_ms']}ms taps<17={canon_tap['taps_under_17_ticks'] if canon_tap else None}",
            flush=True,
        )

    summary["ram_end"] = P45.memory_info_gb()
    summary["elapsed_s"] = round(time.perf_counter() - t_start, 2)
    (OUT_DIR / "metrics.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"[HAG-46] Done in {summary['elapsed_s']}s, RAM_end={summary['ram_end']}", flush=True)


if __name__ == "__main__":
    main()
