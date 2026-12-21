"""HAG-56 frozen 10-section holdout regression of the UNCHANGED HAG-54 direct whole-block
builder (`scratch/HAG-54/whole_block_v1.py`) and selection across the 10 remaining HAG-50
cached cubes (`pixelland s00,s01,s03,s04,s06,s07` + `werq s00,s01,s02,s03`).

Regression only: ZERO tuning, ZERO edits to whole_block_v1.py, ZERO fallback wins,
ZERO sealed material, ZERO repo/workflow writes. Verifies SHA-256 hashes before and after,
runs 4 deterministic Stage-1 candidates per section serially, checkpoints each section,
and writes all outputs ONLY to C:/Users/atomi/HarnessAgents/hive/agents/jim-mxuujmdq/scratch/HAG-56/.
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
MIRA_SCRATCH = Path(r"C:\Users\atomi\HarnessAgents\hive\agents\mira-mxtw2kso\scratch")
HAG45_DIR = MIRA_SCRATCH / "HAG-45"
HAG46_DIR = MIRA_SCRATCH / "HAG-46"
HAG50_DIR = MIRA_SCRATCH / "HAG-50"
HAG54_DIR = Path(r"C:\Users\atomi\HarnessAgents\hive\agents\jim-mxuujmdq\scratch\HAG-54")
OUT_DIR = Path(r"C:\Users\atomi\HarnessAgents\hive\agents\jim-mxuujmdq\scratch\HAG-56")

EXPECTED_WB_SHA256 = "0390c2da0b615180a8a9e812f668825868247d8299fee3095821c5d41d47a6ea"
EXPECTED_S1_SHA256 = "55c724fc56f64fd8041a6d57a0fa70b0b248dd8519d56bc9ba089bc2f746b869"

sys.path.insert(0, str(HAG54_DIR))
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
import whole_block_v1 as WB

B = P45.B
SPEED = P45.SPEED
BAND = P45.BAND
CHECK_TIME_LIMIT = 20.0
MAX_CANDS_PER_SECTION = 4
BASE_SEED = 20261219
SONG_SEED_OFFSET = {"pixelland": 0, "werq": 100}

# Strictly the 10 remaining HAG-50 cubes (excluding dev sections pixelland s02 & s05)
HOLDOUT_10_CUBES = [
    ("pixelland", 0, 4),
    ("pixelland", 1, 1),
    ("pixelland", 3, 1),
    ("pixelland", 4, 1),
    ("pixelland", 6, 3),
    ("pixelland", 7, 5),
    ("werq", 0, 1),
    ("werq", 1, 4),
    ("werq", 2, 0),
    ("werq", 3, 7),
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


def canonical_layout_hash(piece: dict, c0: float) -> str:
    """Shift-invariant SHA-256 of whole-block geometry + non-solid objects to detect repeated layouts."""
    rects_norm = sorted(
        (round(float(r[0]) - c0, 1), round(float(r[1]), 1), round(float(r[2]) - c0, 1), round(float(r[3]), 1))
        for r in piece["rects"]
    )
    objs_norm = sorted(
        (int(o.id), round(float(o.x) - c0, 1), round(float(o.y), 1), round(float(o.rotation), 1))
        for o in piece["objects"]
        if o.id != 1
    )
    payload = json.dumps({"rects": rects_norm, "objects": objs_norm}, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def height_diversity_of(piece: dict) -> dict:
    """Vertical structure metrics directly from whole-block solid rects."""
    top_heights = sorted({int(round(float(r[3]) / B)) for r in piece["rects"] if float(r[3]) > 0.5})
    max_h = max(top_heights) if top_heights else 0
    return {
        "max_solid_height_blocks": max_h,
        "unique_top_heights_blocks": top_heights,
        "unique_elevated_levels_count": len(top_heights),
    }


def eval_intended_replay(
    piece: dict,
    intended_inputs: list[bool],
    frame: float,
    enter: str,
    leave: str,
) -> tuple[dict, list[list[float]], object]:
    """Evaluate intended Stage-1 press sequence replay & resting exit SEPARATELY from fresh S._check."""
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


def write_json_atomic(path: Path, data: dict) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    tmp.replace(path)


def compute_aggregate(sections: dict) -> dict:
    secs = list(sections.values())
    n_sec = len(secs)
    all_cands = [c for s in secs for c in s["all_candidates"]]
    n_cands = len(all_cands)

    # Candidate-level failure & ignored-token tallies
    fail_reason_counts = Counter()
    ignored_reason_counts = Counter()
    ignored_act_counts = Counter()
    cand_layout_hashes = Counter()
    best_layout_hashes = Counter()

    for c in all_cands:
        for fr in c.get("failure_reasons", []):
            fail_reason_counts[fr] += 1
        ba = c.get("build_audit") or {}
        for ig in ba.get("ignored_tokens", []):
            ignored_reason_counts[ig["reason"]] += 1
            ignored_act_counts[ig["act"]] += 1
        if c.get("layout_sha256"):
            cand_layout_hashes[c["layout_sha256"]] += 1

    bests = [s["hag56_best"] for s in secs if s["hag56_best"] is not None]
    for b in bests:
        if b.get("layout_sha256"):
            best_layout_hashes[b["layout_sha256"]] += 1

    # HAG-50 vs HAG-56 cadence & tap comparison over evaluated sections
    h50_gaps = [s["hag50_baseline"]["check"]["pace_gap"] for s in secs if s["hag50_baseline"]["check"].get("pace_gap") is not None]
    h56_gaps = [b["fresh_check"]["pace_gap"] for b in bests if b["fresh_check"].get("pace_gap") is not None]
    h50_wins = [s["hag50_baseline"]["check"]["min_window_ms"] for s in secs if s["hag50_baseline"]["check"].get("min_window_ms") is not None]
    h56_wins = [b["fresh_check"]["min_window_ms"] for b in bests if b["fresh_check"].get("min_window_ms") is not None]

    return {
        "sections_evaluated": n_sec,
        "sections_with_tier1_pass": len(bests),
        "sections_failed_all_candidates": [k for k, s in sections.items() if s["hag56_best"] is None],
        "candidates_evaluated": n_cands,
        "candidates_tier1_pass": sum(1 for c in all_cands if c["tier1_pass"]),
        "candidates_build_failed": sum(1 for c in all_cands if c["status"] == "BUILD_FAILED"),
        "candidates_gate_failed": sum(1 for c in all_cands if c["status"] == "FAILED_GATES"),
        "candidate_failure_reasons": dict(fail_reason_counts),
        "candidates_intended_alive_and_rest": sum(
            1 for c in all_cands
            if c.get("intended_replay")
            and c["intended_replay"]["alive_full_inputs"]
            and c["intended_replay"]["resting_at_exit"]
        ),
        "candidates_fresh_pass_fair_active_rest": sum(
            1 for c in all_cands
            if c.get("fresh_check")
            and c["fresh_check"]["pass"]
            and c["fresh_check"]["fair"]
            and c["fresh_check"]["active"]
            and c["fresh_check"]["resting_at_exit"]
        ),
        "best_sections_intended_alive_and_rest": sum(
            1 for b in bests
            if b["intended_replay"]["alive_full_inputs"] and b["intended_replay"]["resting_at_exit"]
        ),
        "best_sections_fresh_pass_fair_active_rest": sum(
            1 for b in bests
            if b["fresh_check"]["pass"] and b["fresh_check"]["fair"] and b["fresh_check"]["active"] and b["fresh_check"]["resting_at_exit"]
        ),
        "best_sections_zero_taps_under_17": sum(
            1 for b in bests
            if b["fresh_check"]["short_tap"] is not None and b["fresh_check"]["short_tap"]["taps_under_17_ticks"] == 0
        ),
        "best_sections_all_4_tick_taps_alive": sum(
            1 for b in bests
            if b["fresh_check"]["short_tap"] is not None and b["fresh_check"]["short_tap"]["all_4_tick_taps_status"] == "alive"
        ),
        "hag50_sections_orig_alive_and_rest": sum(
            1 for s in secs
            if s["hag50_baseline"]["same_input_replay"]["alive_full_inputs"]
            and s["hag50_baseline"]["same_input_replay"]["resting_at_exit"]
        ),
        "hag50_sections_zero_taps_under_17": sum(
            1 for s in secs
            if s["hag50_baseline"]["check"]["short_tap"] is not None
            and s["hag50_baseline"]["check"]["short_tap"]["taps_under_17_ticks"] == 0
        ),
        "mean_pace_gap_hag50": round(sum(h50_gaps) / len(h50_gaps), 4) if h50_gaps else None,
        "max_pace_gap_hag50": round(max(h50_gaps), 4) if h50_gaps else None,
        "mean_pace_gap_hag56_best": round(sum(h56_gaps) / len(h56_gaps), 4) if h56_gaps else None,
        "max_pace_gap_hag56_best": round(max(h56_gaps), 4) if h56_gaps else None,
        "mean_min_window_ms_hag50": round(sum(h50_wins) / len(h50_wins), 1) if h50_wins else None,
        "mean_min_window_ms_hag56_best": round(sum(h56_wins) / len(h56_wins), 1) if h56_wins else None,
        "best_total_hazards_oid8": sum(b["counts"]["hazards_std_30x30_oid8"] for b in bests),
        "hag50_total_hazards_oid8": sum(s["hag50_baseline"]["counts"]["hazards_std_30x30_oid8"] for s in secs),
        "best_total_triggers_emitted": sum(len(b["build_audit"]["triggers_emitted"]) for b in bests),
        "best_total_triggers_active_intended": sum(len(b["intended_replay"]["activated_triggers"]) for b in bests),
        "best_total_triggers_active_fresh": sum(len(b["fresh_check"]["activated_triggers"]) for b in bests),
        "all_candidates_triggers_emitted": sum(len((c.get("build_audit") or {}).get("triggers_emitted", [])) for c in all_cands),
        "ignored_tokens_by_reason": dict(ignored_reason_counts),
        "ignored_tokens_by_act": dict(ignored_act_counts),
        "repeated_layouts": {
            "all_candidates_unique": len(cand_layout_hashes),
            "all_candidates_with_layout": sum(cand_layout_hashes.values()),
            "all_candidates_duplicate_hashes": {h: cnt for h, cnt in cand_layout_hashes.items() if cnt > 1},
            "best_sections_unique": len(best_layout_hashes),
            "best_sections_total": sum(best_layout_hashes.values()),
            "best_sections_duplicate_hashes": {h: cnt for h, cnt in best_layout_hashes.items() if cnt > 1},
        },
        "height_diversity_best": {
            "max_solid_height_blocks_hist": dict(Counter(b["height_diversity"]["max_solid_height_blocks"] for b in bests)),
            "unique_elevated_levels_hist": dict(Counter(b["height_diversity"]["unique_elevated_levels_count"] for b in bests)),
            "readability_levels_hist": dict(Counter(b["counts"]["readability_features"]["levels"] for b in bests)),
            "min_route_land_min": min((b["counts"]["readability_features"]["route_land_min"] for b in bests), default=None),
        },
    }


def main():
    t_start = time.perf_counter()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    png_dir = OUT_DIR / "pngs"
    ckpt_dir = OUT_DIR / "checkpoints"
    png_dir.mkdir(parents=True, exist_ok=True)
    ckpt_dir.mkdir(parents=True, exist_ok=True)

    wb_path = HAG54_DIR / "whole_block_v1.py"
    run_path = Path(__file__)
    model_dir = GD_ROOT / "runs" / "s7_v2" / "trained"
    w1_path = model_dir / "stage1_weights.npz"
    cfg_path = model_dir / "model_config.json"

    hashes_before = {
        "whole_block_v1_py": sha256_file(wb_path),
        "run_hag56_py": sha256_file(run_path),
        "stage1_weights_npz": sha256_file(w1_path),
        "model_config_json": sha256_file(cfg_path),
    }
    assert hashes_before["whole_block_v1_py"] == EXPECTED_WB_SHA256, (
        f"ABORT: whole_block_v1.py hash drift! {hashes_before['whole_block_v1_py']} != {EXPECTED_WB_SHA256}"
    )
    assert hashes_before["stage1_weights_npz"] == EXPECTED_S1_SHA256, (
        f"ABORT: stage1_weights.npz hash drift! {hashes_before['stage1_weights_npz']} != {EXPECTED_S1_SHA256}"
    )

    mem0 = P45.memory_info_gb()
    print(f"[HAG-56] PRE-RUN HASHES VERIFIED: {hashes_before}", flush=True)
    print(f"[HAG-56] Start RAM={mem0}, simcore_dll={sim.simcore_dll()}", flush=True)
    if mem0["free_gb"] < 0.5:
        raise SystemExit(f"ABORT: free RAM too low ({mem0['free_gb']} GB)")

    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    with np.load(w1_path) as z:
        w1 = I.Weights({k: z[k] for k in z.files})
    stage1 = I.Stage1(cfg["stage1"], w1)

    pools = {}
    for song in ("pixelland", "werq"):
        with gzip.open(P45.POOL_DIR / f"{song}.json.gz", "rt", encoding="utf-8") as f:
            pools[song] = json.load(f)
    hag50_m = json.loads((HAG50_DIR / "metrics.json").read_text(encoding="utf-8"))

    frozen = RR.load_frozen(P45.WEIGHTS_DIR)
    v = taxonomy.UNITS_PER_SECOND[SPEED]
    first = S.start_x(SPEED)
    limits = boundaries.load(BAND)

    summary = {
        "schema": "hag56.holdout_10_regression/1",
        "hashes_before": hashes_before,
        "hashes_after": None,
        "hashes_unchanged": None,
        "provenance": {
            "stage1_folder": str(model_dir),
            "hag50_metrics_source": str(HAG50_DIR / "metrics.json"),
            "simcore_dll": str(sim.simcore_dll()),
            "base_seed": BASE_SEED,
            "song_seed_offset": SONG_SEED_OFFSET,
            "max_candidates_per_section": MAX_CANDS_PER_SECTION,
            "stage1_temperature": 1.0,
            "stage1_top_p": 1.0,
            "fallback_counted_as_success": False,
        },
        "ram_start": mem0,
        "sections": {},
    }

    for song, k, orig_cidx in HOLDOUT_10_CUBES:
        sec_key = f"{song}_s{k:02d}"
        pool = pools[song]
        reqs = pool["requests"]
        r = reqs[k]
        enter, leave = P45.ends(reqs, k)
        a, b = v * r["start"], v * r["end"]
        stand = max(first, a - S.LEAD)
        c0 = math.ceil(max(a, stand + S.LEAD, v * 2.0 if k == 0 else 0.0) / B - 1e-9) * B
        frame = stand - first
        target_p = P45.pace_target(r["cond"], (b - a) / v)

        # Rebuild raw & HAG-50 pieces for equal-scale PNG visual comparison ONLY (never fallback!)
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
        hag50_route = (
            [[float(vw[0]) + frame, float(vw[1]), 1.0 if vw[6] else 0.0] for vw in S.play(hag50_loc, list(hag50_res["inputs"]))["views"]]
            if hag50_res["pass"] else hag50_same["route"]
        )
        hag50_case = P45.piece_to_case(hag50_piece, r["mode"], hag50_route, f"{sec_key}_hag50")

        hag50_saved = hag50_m["sections"][sec_key]["hag50"]
        orig_saved = hag50_m["sections"][sec_key]["original"]

        sec_seed = BASE_SEED + SONG_SEED_OFFSET[song] + k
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
                path, r, a, b, c0, frame, enter, leave
            )

            if piece is None:
                cand_entry = {
                    "candidate_index": ci,
                    "status": "BUILD_FAILED",
                    "tier1_pass": False,
                    "failure_reasons": [build_audit.get("failure_reason", "unknown_build_failure")],
                    "layout_sha256": None,
                    "height_diversity": None,
                    "route_provenance": path_prov,
                    "build_audit": build_audit,
                }
                cand_logs.append(cand_entry)
                cand_artifacts.append(None)
                print(f"[HAG-56] {sec_key:13s} c{ci}: BUILD_FAILED ({cand_entry['failure_reasons']})", flush=True)
                continue

            layout_sha = canonical_layout_hash(piece, c0)
            hdiv = height_diversity_of(piece)

            # 1) Intended Stage-1 replay & exit rest (SEPARATE from fresh S._check!)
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
                fresh_route = intended_route
                fresh_tap = None
                fresh_act_objs = []
                fresh_rest = False

            case = P45.piece_to_case(piece, r["mode"], fresh_route, f"{sec_key}_hag56_c{ci}")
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
                "layout_sha256": layout_sha,
                "height_diversity": hdiv,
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
                f"[HAG-56] {sec_key:13s} c{ci}: {cand_entry['status']:12s} "
                f"1x1={counts['solid_objects_whole_1x1']}/{counts['solid_objects_total']} "
                f"oid8={counts['hazards_std_30x30_oid8']}/{counts['hazards_total']} "
                f"trig={len(emitted_triggers)}(int={len(intended_act_keys)},fr={len(fresh_act_keys)}) "
                f"int={'OK+REST' if (intended_eval['alive_full_inputs'] and intended_eval['resting_at_exit']) else 'FAIL'} "
                f"fr={'PASS/FAIR' if (fresh_verdict['pass'] and fresh_verdict['fair']) else 'FAIL'} "
                f"p={fresh_verdict['presses']}(gap={fresh_verdict['pace_gap']}) "
                f"win={fresh_verdict['min_window_ms']}ms tap<17={taps_u17} "
                f"maxH={hdiv['max_solid_height_blocks']} sha={layout_sha[:8]} fail={failures}",
                flush=True,
            )

        # Exact unchanged HAG-54 selection key: (-pace_gap, min_window_ms, rule_composite_v1)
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

        # Equal-scale before/after PNGs (Raw / HAG-50 / HAG-56 best passing or first built candidate)
        vis_ci = best_ci if best_ci is not None else next(
            (c["candidate_index"] for c in cand_logs if cand_artifacts[c["candidate_index"]] is not None), None
        )
        x0_view = float(orig_case["x0"]) - B
        x1_view = float(orig_case["x1"]) + B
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

        if vis_ci is not None:
            c_vis = cand_logs[vis_ci]
            art_vis = cand_artifacts[vis_ci]
            fc = c_vis["fresh_check"]
            ir = c_vis["intended_replay"]
            gap_s = f"{fc['pace_gap']:.2f}" if fc["pace_gap"] is not None else "None"
            t_h56 = (
                f"3. HAG-56 DIRECT ({c_vis['status']}) | {sec_key} s1_c{vis_ci} | "
                f"1x1:{c_vis['counts']['solid_objects_whole_1x1']}/{c_vis['counts']['solid_objects_total']} "
                f"oid8:{c_vis['counts']['hazards_std_30x30_oid8']}/{c_vis['counts']['hazards_total']} | "
                f"int:{'OK+REST' if (ir['alive_full_inputs'] and ir['resting_at_exit']) else 'FAIL'} | "
                f"p={fc['presses']} gap={gap_s} win={fc['min_window_ms']}ms "
                f"tap<17={fc['short_tap']['taps_under_17_ticks'] if fc['short_tap'] else None} "
                f"landMin={c_vis['counts']['readability_features']['route_land_min']}"
            )
            im1_c = P45.render_original_preview(orig_case, t_orig, x0_view, x1_view, notes=False)
            im2_c = P45.render_shape_correct(hag50_piece, hag50_case, t_h50, x0_view, x1_view, notes=False)
            im3_c = P45.render_shape_correct(art_vis["piece"], art_vis["case"], t_h56, x0_view, x1_view, notes=False)
            assert im1_c.size == im2_c.size == im3_c.size
            P45.stack_vertical([im1_c, im2_c, im3_c]).save(png_dir / f"{sec_key}_compare_clean.png")

            im1_a = P45.render_original_preview(orig_case, t_orig, x0_view, x1_view, notes=True)
            im2_a = P45.render_shape_correct(hag50_piece, hag50_case, t_h50, x0_view, x1_view, notes=True)
            im3_a = P45.render_shape_correct(
                art_vis["piece"], art_vis["case"], t_h56, x0_view, x1_view, notes=True,
                extra_route=art_vis["intended_route"],
            )
            assert im1_a.size == im2_a.size == im3_a.size
            P45.stack_vertical([im1_a, im2_a, im3_a]).save(png_dir / f"{sec_key}_compare_annotated.png")
            png_status = "rendered_3panel"
        else:
            im1_c = P45.render_original_preview(orig_case, t_orig, x0_view, x1_view, notes=False)
            im2_c = P45.render_shape_correct(hag50_piece, hag50_case, t_h50, x0_view, x1_view, notes=False)
            assert im1_c.size == im2_c.size
            P45.stack_vertical([im1_c, im2_c]).save(png_dir / f"{sec_key}_compare_clean.png")
            im1_a = P45.render_original_preview(orig_case, t_orig, x0_view, x1_view, notes=True)
            im2_a = P45.render_shape_correct(hag50_piece, hag50_case, t_h50, x0_view, x1_view, notes=True)
            P45.stack_vertical([im1_a, im2_a]).save(png_dir / f"{sec_key}_compare_annotated.png")
            png_status = "rendered_2panel_all_build_failed"

        sec_record = {
            "song": song,
            "section_index": k,
            "section_seed": sec_seed,
            "request": r,
            "pace_target": round(target_p, 4),
            "c0": c0,
            "png_status": png_status,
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
            "hag56_best": cand_logs[best_ci] if best_ci is not None else None,
            "all_candidates": cand_logs,
            "ram_after_section": P45.memory_info_gb(),
        }
        summary["sections"][sec_key] = sec_record
        summary["aggregate"] = compute_aggregate(summary["sections"])

        # Checkpoint EVERY section atomically
        write_json_atomic(ckpt_dir / f"{sec_key}.json", sec_record)
        write_json_atomic(OUT_DIR / "metrics.json", summary)
        print(
            f"[HAG-56] CHECKPOINT {sec_key:13s}: pass={len(passing_idxs)}/4 best=c{best_ci} "
            f"RAM={sec_record['ram_after_section']['free_gb']:.2f}GB",
            flush=True,
        )

    # Verify hashes AFTER run (proving zero tuning / zero tampering during execution)
    hashes_after = {
        "whole_block_v1_py": sha256_file(wb_path),
        "run_hag56_py": sha256_file(run_path),
        "stage1_weights_npz": sha256_file(w1_path),
        "model_config_json": sha256_file(cfg_path),
    }
    summary["hashes_after"] = hashes_after
    summary["hashes_unchanged"] = hashes_before == hashes_after
    assert summary["hashes_unchanged"], f"POST-RUN HASH MISMATCH: {hashes_before} vs {hashes_after}"

    summary["ram_end"] = P45.memory_info_gb()
    summary["elapsed_s"] = round(time.perf_counter() - t_start, 2)
    write_json_atomic(OUT_DIR / "metrics.json", summary)
    print(f"[HAG-56] POST-RUN HASHES VERIFIED UNCHANGED: {summary['hashes_unchanged']}", flush=True)
    print(f"[HAG-56] COMPLETE in {summary['elapsed_s']}s. RAM_end={summary['ram_end']}", flush=True)
    print(f"[HAG-56] AGGREGATE: {json.dumps(summary['aggregate'])}", flush=True)


if __name__ == "__main__":
    main()
