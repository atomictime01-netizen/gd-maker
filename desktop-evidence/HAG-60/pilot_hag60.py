"""HAG-60 reproducible isolated pilot: direct 30-unit whole-block & grounded oid=8 spike
synthesis (Mira HAG-52/DESIGN.md) on Pixelland s02 and s05 ONLY, max 4 Stage-1 candidates
per section, serial execution, zero fallback counted as success, zero repo/workflow writes.

Outputs written ONLY to C:/Users/atomi/HarnessAgents/hive/agents/jim-mxuujmdq/scratch/HAG-60/:
  - metrics.json (full route provenance, all 4 candidates per section incl. failures, HAG-50 diff)
  - pngs/pixelland_s02_compare_{clean,annotated}.png (equal-scale Raw / HAG-50 / HAG-60)
  - pngs/pixelland_s05_compare_{clean,annotated}.png (equal-scale Raw / HAG-50 / HAG-60)
"""
from __future__ import annotations

import gzip
import hashlib
import json
import math
import os
import sys
import time
from dataclasses import replace
from pathlib import Path

os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")

os.environ["GDMAKER_SIMCORE_DIR"]=str(Path(__file__).resolve().parent)
GD_ROOT = Path(r"C:\Users\atomi\OneDrive\Documents\ClaudeCodePro\sonora-root\gd-maker")
MIRA_SCRATCH = Path(r"C:\Users\atomi\HarnessAgents\hive\agents\mira-mxtw2kso\scratch")
HAG45_DIR = MIRA_SCRATCH / "HAG-45"
HAG46_DIR = MIRA_SCRATCH / "HAG-46"
HAG50_DIR = MIRA_SCRATCH / "HAG-50"
OUT_DIR = Path(__file__).resolve().parent

sys.path.insert(0, str(OUT_DIR))
sys.path.insert(0, str(GD_ROOT))
sys.path.insert(0, str(GD_ROOT / "scripts"))
sys.path.insert(0, str(HAG45_DIR))
sys.path.insert(0, str(HAG46_DIR))
sys.path.insert(0, str(HAG50_DIR))

import numpy as np

from gdmaker import boundaries, playability, sim
from gdmaker.ir import taxonomy
from gdmaker.learned import contract_v2 as C
from gdmaker.learned import infer_v2 as I
from gdmaker.learned import song_v2 as S
import pilot_hag45 as P45
import run_hag50 as R50
import s7_readability_compare as SRC
import s7_readability_ranker as RR
import whole_block_v2 as WB

B = P45.B
SPEED = P45.SPEED
BAND = P45.BAND
CHECK_TIME_LIMIT = 20.0
MAX_CANDS_PER_SECTION = 4
BASE_SEED = 20261219

# Strictly Pixelland s02 and s05 ONLY
TARGETS = [
    ("pixelland_s02", 2, 7),
    ("pixelland_s05", 5, 0),
]


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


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


def eval_intended_replay(
    piece: dict,
    intended_inputs: list[bool],
    frame: float,
    enter: str,
    leave: str,
) -> tuple[dict, list[list[float]], object]:
    """Evaluate saved/intended Stage-1 press sequence replay & exit resting SEPARATELY from fresh S._check."""
    loc = S._level([replace(o, x=o.x - frame) for o in piece["objects"]], SPEED, enter)
    sp = S.play(loc, intended_inputs, max_ticks=len(intended_inputs) + 1200)
    vws = sp["views"]
    route = [[float(vw[0]) + frame, float(vw[1]), 1.0 if vw[6] else 0.0] for vw in vws]
    last_x = float(vws[-1][0]) + frame if vws else frame
    alive = (not sp["dead"]) and last_x >= piece["x_clear"] - 1.0
    rest = (
        bool(vws)
        and len(vws) >= S.REST_TICKS
        and all(S.resting(v, SPEED, leave) for v in vws[-S.REST_TICKS:])
    )
    act_objs = describe_activated(loc, set(sp["activated"]), frame)

    com_info = None
    if alive:
        com = playability.comfortable(loc, intended_inputs, goal_x=piece["x_clear"] - frame + 1.0)
        if com is not None:
            cm_inp, tr, cm_ok = com
            req_wins = [
                round((p.early_ticks + p.late_ticks + 1) * 1000.0 / 240.0, 1)
                for p in tr.presses if p.required
            ]
            com_info = {
                "ok": bool(cm_ok),
                "required_presses": len(req_wins),
                "min_required_window_ms": min(req_wins) if req_wins else None,
                "required_windows_ms": req_wins,
                "short_tap": P45.verify_short_taps(loc, cm_inp, goal_x=piece["x_clear"] - frame),
            }

    return {
        "alive_full_inputs": bool(alive),
        "reached_clear": bool(alive),
        "resting_at_exit": bool(rest),
        "last_x_world": round(last_x, 2),
        "dead": bool(sp["dead"]),
        "activated_triggers": [d for d in act_objs if d["category"] in ("orb", "pad")],
        "comfortable_on_intended_inputs": com_info,
    }, route, loc


def main():
    t_start = time.perf_counter()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    png_dir = OUT_DIR / "pngs"
    png_dir.mkdir(parents=True, exist_ok=True)

    mem0 = P45.memory_info_gb()
    pilot_sha = sha256_file(Path(__file__))
    wb_sha = sha256_file(OUT_DIR / "whole_block_v2.py")
    print(f"[HAG-60] pilot_hag60.py SHA256={pilot_sha}", flush=True)
    print(f"[HAG-60] whole_block_v2.py SHA256={wb_sha}", flush=True)
    print(f"[HAG-60] Start RAM={mem0}, simcore_dll={sim.simcore_dll()}", flush=True)
    if mem0["free_gb"] < 0.5:
        raise SystemExit(f"ABORT: free RAM too low ({mem0['free_gb']} GB)")

    # Load read-only Stage 1 checkpoint (pure NumPy local inference, zero Stage 2 calls!)
    model_dir = GD_ROOT / "runs" / "s7_v2" / "trained"
    w1_path = model_dir / "stage1_weights.npz"
    cfg_path = model_dir / "model_config.json"
    w1_sha = sha256_file(w1_path)
    cfg_sha = sha256_file(cfg_path)
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    with np.load(w1_path) as z:
        w1 = I.Weights({k: z[k] for k in z.files})
    stage1 = I.Stage1(cfg["stage1"], w1)

    # Load read-only Pixelland cached request metadata + HAG-50 saved metrics for direct comparison
    pool_path = P45.POOL_DIR / "pixelland.json.gz"
    with gzip.open(pool_path, "rt", encoding="utf-8") as f:
        pool = json.load(f)
    hag50_m = json.loads((HAG50_DIR / "metrics.json").read_text(encoding="utf-8"))

    frozen = RR.load_frozen(P45.WEIGHTS_DIR)
    v = taxonomy.UNITS_PER_SECOND[SPEED]
    first = S.start_x(SPEED)
    limits = boundaries.load(BAND)

    summary = {
        "schema": "hag60.direct_whole_block_pilot/1",
        "provenance": {
            "pilot_hag60_sha256": pilot_sha,
            "whole_block_v2_sha256": wb_sha,
            "stage1_folder": str(model_dir),
            "stage1_weights_sha256": w1_sha,
            "model_config_sha256": cfg_sha,
            "pool_source": str(pool_path),
            "hag50_metrics_source": str(HAG50_DIR / "metrics.json"),
            "simcore_dll": str(sim.simcore_dll()),
            "base_seed": BASE_SEED,
            "max_candidates_per_section": MAX_CANDS_PER_SECTION,
            "stage1_temperature": 1.0,
            "stage1_top_p": 1.0,
            "fallback_counted_as_success": False,
        },
        "ram_start": mem0,
        "sections": {},
    }

    for sec_key, k, orig_cidx in TARGETS:
        mem=P45.memory_info_gb()
        print(sec_key,mem,flush=True)
        if mem["free_gb"] < 0.5: raise SystemExit("Low RAM")
        reqs = pool["requests"]
        r = reqs[k]
        enter, leave = P45.ends(reqs, k)
        a, b = v * r["start"], v * r["end"]
        stand = max(first, a - S.LEAD)
        c0 = math.ceil(max(a, stand + S.LEAD, v * 2.0 if k == 0 else 0.0) / B - 1e-9) * B
        frame = stand - first
        target_p = P45.pace_target(r["cond"], (b - a) / v)

        # Rebuild original raw & HAG-50 pieces for equal-scale visual comparison only (zero HAG-50 fallback!)
        orig_lay = pool["candidates"][k][orig_cidx]
        orig_piece = S.build_piece(orig_lay, r["mode"], a, b, c0, enter, leave)
        orig_res = S._check(orig_piece, r["mode"], SPEED, frame, b, enter, leave, limits, CHECK_TIME_LIMIT)
        orig_local = S._level([replace(o, x=o.x - frame) for o in orig_piece["objects"]], SPEED, enter)
        orig_inputs = list(orig_res["inputs"])
        orig_play = S.play(orig_local, orig_inputs)
        orig_route = [[float(vw[0]) + frame, float(vw[1]), 1.0 if vw[6] else 0.0] for vw in orig_play["views"]]
        orig_act_objs = describe_activated(orig_local, set(orig_play["activated"]), frame)
        orig_case = P45.piece_to_case(orig_piece, r["mode"], orig_route, f"{sec_key}_orig")

        hag50_piece, hag50_same, _hag50_audit = R50.canonicalize_hag50(
            orig_piece, orig_inputs, orig_route, orig_act_objs, frame, enter, leave
        )
        hag50_res = S._check(hag50_piece, r["mode"], SPEED, frame, b, enter, leave, limits, CHECK_TIME_LIMIT)
        hag50_loc = hag50_same["local"]
        hag50_play = S.play(hag50_loc, list(hag50_res["inputs"]))
        hag50_route = [[float(vw[0]) + frame, float(vw[1]), 1.0 if vw[6] else 0.0] for vw in hag50_play["views"]]
        hag50_case = P45.piece_to_case(hag50_piece, r["mode"], hag50_route, f"{sec_key}_hag50")

        hag50_saved = hag50_m["sections"][sec_key]["hag50"]
        orig_saved = hag50_m["sections"][sec_key]["original"]

        # Deterministic Stage-1 sampling (max 4 candidates)
        sec_seed = BASE_SEED + k
        rng = np.random.default_rng(sec_seed)
        cand_logs = []
        cand_artifacts = []

        for ci in range(MAX_CANDS_PER_SECTION):
            t_c0 = time.perf_counter()
            path = stage1.sample(r["cond"], r["yq"], r["steps"], rng, temperature=1.0, top_p=1.0)
            s1_dt = round(time.perf_counter() - t_c0, 3)

            acts_str = [C.ACTS[int(a_id)] for a_id in path["act"]]
            path_prov = {
                "section_seed": sec_seed,
                "candidate_index": ci,
                "stage1_sample_s": s1_dt,
                "steps": int(len(acts_str)),
                "yq_min": int(path["yq"].min()),
                "yq_max": int(path["yq"].max()),
                "press_starts": [
                    {"step": i, "yq": int(path["yq"][i])}
                    for i, an in enumerate(acts_str) if an == "press_start"
                ],
                "trigger_tokens": [
                    {"step": i, "act": an, "yq": int(path["yq"][i])}
                    for i, an in enumerate(acts_str)
                    if an.startswith("orb_") or an.startswith("pad_") or an.endswith("_flip")
                ],
            }

            piece, intended_inputs, build_audit = WB.build_whole_block_v1(
                path, dict(r, _pace=target_p), a, b, c0, frame, enter, leave
            )

            if piece is None:
                cand_entry = {
                    "candidate_index": ci,
                    "status": "BUILD_FAILED",
                    "tier1_pass": False,
                    "failure_reasons": [build_audit.get("failure_reason", "unknown_build_failure")],
                    "route_provenance": path_prov,
                    "build_audit": build_audit,
                }
                cand_logs.append(cand_entry)
                cand_artifacts.append(None)
                print(f"[HAG-60] {sec_key} c{ci}: BUILD_FAILED ({cand_entry['failure_reasons']})", flush=True)
                continue

            # 1) Saved / intended-route replay & resting exit (SEPARATE from fresh S._check!)
            intended_eval, intended_route, piece_local = eval_intended_replay(
                piece, intended_inputs, frame, enter, leave
            )

            # 2) Fresh independent fairness & playability via unchanged S._check(band="sm")
            t_ck = time.perf_counter()
            fresh_res = S._check(piece, r["mode"], SPEED, frame, b, enter, leave, limits, CHECK_TIME_LIMIT)
            fresh_dt = round(time.perf_counter() - t_ck, 3)

            if fresh_res["pass"]:
                fresh_inputs = list(fresh_res["inputs"])
                fresh_play = S.play(piece_local, fresh_inputs)
                fresh_route = [[float(vw[0]) + frame, float(vw[1]), 1.0 if vw[6] else 0.0] for vw in fresh_play["views"]]
                fresh_tap = P45.verify_short_taps(piece_local, fresh_inputs, goal_x=piece["x_clear"] - frame)
                fresh_act_objs = [
                    d for d in describe_activated(piece_local, set(fresh_play["activated"]), frame)
                    if d["category"] in ("orb", "pad")
                ]
                fresh_rest = (
                    bool(fresh_play["views"])
                    and len(fresh_play["views"]) >= S.REST_TICKS
                    and all(S.resting(v, SPEED, leave) for v in fresh_play["views"][-S.REST_TICKS:])
                )
            else:
                fresh_inputs = None
                fresh_route = intended_route
                fresh_tap = None
                fresh_act_objs = []
                fresh_rest = False

            case = P45.piece_to_case(piece, r["mode"], fresh_route, f"{sec_key}_hag60_c{ci}")
            counts = P45.count_piece_raw(piece, case)
            _, sc = SRC.scores_of([case], frozen)
            scores = {k_: round(float(v_[0]), 4) for k_, v_ in sc.items()}

            fresh_verdict = {
                "dt_s": fresh_dt,
                "pass": bool(fresh_res["pass"]),
                "fair": bool(fresh_res.get("fair")),
                "active": bool(piece["n_content"]) and S.is_active(r["mode"], fresh_res) if fresh_res["pass"] else False,
                "resting_at_exit": bool(fresh_rest),
                "presses": fresh_res.get("presses"),
                "pace_target": round(target_p, 4),
                "pace_gap": round(abs((fresh_res.get("presses") or 0) - target_p), 4) if fresh_res["pass"] else None,
                "min_window_ms": fresh_res.get("min_window_ms"),
                "why": fresh_res.get("why"),
                "unfair": fresh_res.get("unfair"),
                "activated_triggers": fresh_act_objs,
                "short_tap": fresh_tap,
            }

            # Check all strict Tier-1 invariants (NO fallback counted as success!)
            emitted_triggers = build_audit["triggers_emitted"]
            intended_act_keys = {(d["oid"], round(d["x_world"], 1)) for d in intended_eval["activated_triggers"]}
            fresh_act_keys = {(d["oid"], round(d["x_world"], 1)) for d in fresh_act_objs}
            emitted_keys = {(d["oid"], round(d["x_world"], 1)) for d in emitted_triggers}

            inv_whole_1x1 = counts["solid_objects_subblock_scaled"] == 0
            inv_all_oid8 = (
                counts["hazards_total"] > 0
                and counts["hazards_std_30x30_oid8"] == counts["hazards_total"]
                and counts["hazards_strictly_grounded"] == counts["hazards_total"]
            )
            inv_no_dormant_intended = emitted_keys.issubset(intended_act_keys)
            inv_no_dormant_fresh = emitted_keys.issubset(fresh_act_keys) if fresh_verdict["pass"] else False
            taps_u17 = fresh_tap["taps_under_17_ticks"] if fresh_tap else None

            failures = []
            if not inv_whole_1x1:
                failures.append("subblock_scaled_solids_present")
            if not inv_all_oid8:
                failures.append("hazards_not_100pct_grounded_oid8")
            if not (intended_eval["alive_full_inputs"] and intended_eval["resting_at_exit"]):
                failures.append("intended_replay_failed_or_not_resting")
            if not inv_no_dormant_intended:
                failures.append("dormant_trigger_on_intended_replay")
            if not fresh_verdict["pass"]:
                failures.append(f"fresh_check_failed({fresh_verdict['why']})")
            elif not fresh_verdict["fair"]:
                failures.append(f"fresh_check_unfair({fresh_verdict['unfair']})")
            if fresh_verdict["pass"] and not fresh_verdict["active"]:
                failures.append("fresh_check_inactive")
            if fresh_verdict["pass"] and not fresh_verdict["resting_at_exit"]:
                failures.append("fresh_check_not_resting_at_exit")
            if taps_u17 is None or taps_u17 > 0:
                failures.append(f"fresh_short_taps_under_17({taps_u17})")
            if fresh_verdict["pass"] and not inv_no_dormant_fresh:
                failures.append("dormant_or_skipped_trigger_on_fresh_check")

            tier1_pass = len(failures) == 0
            cand_entry = {
                "candidate_index": ci,
                "status": "PASS" if tier1_pass else "FAILED_GATES",
                "tier1_pass": tier1_pass,
                "failure_reasons": failures,
                "route_provenance": path_prov,
                "invariants": {
                    "whole_1x1_100pct": inv_whole_1x1,
                    "all_hazards_grounded_oid8": inv_all_oid8,
                    "no_dormant_triggers_intended": inv_no_dormant_intended,
                    "no_dormant_triggers_fresh": inv_no_dormant_fresh,
                },
                "counts": counts,
                "scores": scores,
                "intended_replay": intended_eval,
                "fresh_check": fresh_verdict,
                "build_audit": build_audit,
            }
            cand_logs.append(cand_entry)
            cand_artifacts.append({"piece": piece, "case": case, "intended_route": intended_route})

            print(
                f"[HAG-60] {sec_key} c{ci}: {cand_entry['status']:12s} "
                f"1x1={counts['solid_objects_whole_1x1']}/{counts['solid_objects_total']} "
                f"oid8={counts['hazards_std_30x30_oid8']}/{counts['hazards_total']} "
                f"trig={len(emitted_triggers)}(int={len(intended_act_keys)},fr={len(fresh_act_keys)}) "
                f"int={'OK+REST' if (intended_eval['alive_full_inputs'] and intended_eval['resting_at_exit']) else 'FAIL'} "
                f"fr={'PASS/FAIR' if (fresh_verdict['pass'] and fresh_verdict['fair']) else 'FAIL'} "
                f"p={fresh_verdict['presses']}(gap={fresh_verdict['pace_gap']}) "
                f"win={fresh_verdict['min_window_ms']}ms tap<17={taps_u17} "
                f"landMin={counts['readability_features']['route_land_min']} "
                f"comp={scores.get('rule_composite_v1')} fail={failures}",
                flush=True,
            )

        # Rank strictly passing Tier-1 candidates per HAG-52 §3: (-pace_gap, min_window_ms, rule_composite_v1)
        passing_idxs = [c["candidate_index"] for c in cand_logs if c["tier1_pass"]]
        if passing_idxs:
            best_ci = max(
                passing_idxs,
                key=lambda i: (
                    -(cand_logs[i]["fresh_check"]["pace_gap"] or 99.0),
                    cand_logs[i]["fresh_check"]["min_window_ms"] or 0.0,
                    cand_logs[i]["scores"].get("rule_composite_v1", 0.0),
                ),
            )
        else:
            best_ci = None

        # Render equal-scale before/after PNGs (Raw / HAG-50 / HAG-60 best passing, or best attempted if none passed)
        vis_ci = best_ci if best_ci is not None else next((c["candidate_index"] for c in cand_logs if cand_artifacts[c["candidate_index"]] is not None), None)
        if vis_ci is not None:
            x0_view = float(orig_case["x0"]) - B
            x1_view = float(orig_case["x1"]) + B
            c_vis = cand_logs[vis_ci]
            art_vis = cand_artifacts[vis_ci]

            t_orig = (
                f"1. RAW STAGE-2 | {sec_key} c{orig_cidx} | "
                f"1x1:{orig_saved['counts']['solid_objects_whole_1x1']}/{orig_saved['counts']['solid_objects_total']} "
                f"oid8:{orig_saved['counts']['hazards_std_30x30_oid8']}/{orig_saved['counts']['hazards_total']} | "
                f"p={orig_saved['check']['presses']} gap={orig_saved['check']['pace_gap']:.2f} "
                f"win={orig_saved['check']['min_window_ms']}ms tap<17={orig_saved['check']['short_tap']['taps_under_17_ticks']}"
            )
            t_h50 = (
                f"2. HAG-50 SNAPPED | {sec_key} c{orig_cidx} | "
                f"1x1:{hag50_saved['counts']['solid_objects_whole_1x1']}/{hag50_saved['counts']['solid_objects_total']} "
                f"oid8:{hag50_saved['counts']['hazards_std_30x30_oid8']}/{hag50_saved['counts']['hazards_total']} | "
                f"p={hag50_saved['check']['presses']} gap={hag50_saved['check']['pace_gap']:.2f} "
                f"win={hag50_saved['check']['min_window_ms']}ms tap<17={hag50_saved['check']['short_tap']['taps_under_17_ticks']} "
                f"landMin={hag50_saved['counts']['readability_features']['route_land_min']}"
            )
            fc = c_vis["fresh_check"]
            ir = c_vis["intended_replay"]
            t_h54 = (
                f"3. HAG-60 DIRECT ({c_vis['status']}) | {sec_key} s1_c{vis_ci} | "
                f"1x1:{c_vis['counts']['solid_objects_whole_1x1']}/{c_vis['counts']['solid_objects_total']} "
                f"oid8:{c_vis['counts']['hazards_std_30x30_oid8']}/{c_vis['counts']['hazards_total']} | "
                f"int:{'OK+REST' if (ir['alive_full_inputs'] and ir['resting_at_exit']) else 'FAIL'} | "
                f"p={fc['presses']} gap={fc['pace_gap']:.2f} win={fc['min_window_ms']}ms "
                f"tap<17={fc['short_tap']['taps_under_17_ticks'] if fc['short_tap'] else None} "
                f"landMin={c_vis['counts']['readability_features']['route_land_min']}"
            )

            im1_c = P45.render_original_preview(orig_case, t_orig, x0_view, x1_view, notes=False)
            im2_c = P45.render_shape_correct(hag50_piece, hag50_case, t_h50, x0_view, x1_view, notes=False)
            im3_c = P45.render_shape_correct(art_vis["piece"], art_vis["case"], t_h54, x0_view, x1_view, notes=False)
            assert im1_c.size == im2_c.size == im3_c.size, f"PNG size mismatch: {im1_c.size}, {im2_c.size}, {im3_c.size}"
            P45.stack_vertical([im1_c, im2_c, im3_c]).save(png_dir / f"{sec_key}_compare_clean.png")

            im1_a = P45.render_original_preview(orig_case, t_orig, x0_view, x1_view, notes=True)
            im2_a = P45.render_shape_correct(hag50_piece, hag50_case, t_h50, x0_view, x1_view, notes=True)
            im3_a = P45.render_shape_correct(
                art_vis["piece"], art_vis["case"], t_h54, x0_view, x1_view, notes=True,
                extra_route=art_vis["intended_route"],
            )
            assert im1_a.size == im2_a.size == im3_a.size
            P45.stack_vertical([im1_a, im2_a, im3_a]).save(png_dir / f"{sec_key}_compare_annotated.png")

        summary["sections"][sec_key] = {
            "section_index": k,
            "request": r,
            "pace_target": round(target_p, 4),
            "c0": c0,
            "best_tier1_candidate": best_ci,
            "tier1_passing_candidates": passing_idxs,
            "tier1_pass_count": len(passing_idxs),
            "candidates_evaluated": len(cand_logs),
            "hag50_baseline": {
                "counts": hag50_saved["counts"],
                "scores": hag50_saved["scores"],
                "same_input_replay": hag50_saved["same_input_replay"],
                "check": hag50_saved["check"],
            },
            "hag60_best": cand_logs[best_ci] if best_ci is not None else None,
            "all_candidates": cand_logs,
        }

    summary["ram_end"] = P45.memory_info_gb()
    summary["elapsed_s"] = round(time.perf_counter() - t_start, 2)
    (OUT_DIR / "metrics.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"[HAG-60] COMPLETE in {summary['elapsed_s']}s. RAM_end={summary['ram_end']}", flush=True)


if __name__ == "__main__":
    main()
