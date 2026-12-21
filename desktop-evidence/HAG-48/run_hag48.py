"""HAG-48 generalization test: run HAG-46 rules UNCHANGED on the remaining 10 TASK-012 cached
baseline cube sections (6 Pixelland + 4 Werq, excluding Pixelland s02 & s05).

Imports canonicalization rules verbatim from scratch/HAG-45/pilot_hag45.py and
scratch/HAG-46/pilot_hag46.py and verifies their exact pre-run SHA-256 hashes before executing.

Read-only against gd-maker, TASK-012 cached pools, and HAG-42/45/46 scratch.
Writes outputs ONLY to C:/Users/atomi/HarnessAgents/hive/agents/mira-mxtw2kso/scratch/HAG-48/.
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

GD_ROOT = Path(r"C:\Users\atomi\OneDrive\Documents\ClaudeCodePro\sonora-root\gd-maker")
HAG45_DIR = Path(r"C:\Users\atomi\HarnessAgents\hive\agents\mira-mxtw2kso\scratch\HAG-45")
HAG46_DIR = Path(r"C:\Users\atomi\HarnessAgents\hive\agents\mira-mxtw2kso\scratch\HAG-46")
OUT_DIR = Path(r"C:\Users\atomi\HarnessAgents\hive\agents\mira-mxtw2kso\scratch\HAG-48")

EXPECTED_RULE_HASHES = {
    "pilot_hag45.py": "e70959e0a4bb84a5d987b73842aec858086c99a6ae14c88e4ca382f88fb95e3f",
    "pilot_hag46.py": "2edbe42b25b5e4bf46d8096cab897950a47311006974a46b5a0b47f80eadda82",
}

sys.path.insert(0, str(GD_ROOT))
sys.path.insert(0, str(GD_ROOT / "scripts"))
sys.path.insert(0, str(HAG45_DIR))
sys.path.insert(0, str(HAG46_DIR))

from gdmaker import boundaries, playability, sim
from gdmaker.ir import taxonomy
from gdmaker.learned import song_v2 as S
import pilot_hag45 as P45
import pilot_hag46 as P46
import s7_readability_compare as SRC
import s7_readability_ranker as RR

B = P45.B
SPEED = P45.SPEED
BAND = P45.BAND
CHECK_TIME_LIMIT = 20.0  # Matches TASK-012 s7_readability_compare.judge()

HELD_OUT_TARGETS = [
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


def verify_hashes_before_run() -> dict:
    hashes = {
        "pilot_hag45.py": sha256_file(HAG45_DIR / "pilot_hag45.py"),
        "pilot_hag46.py": sha256_file(HAG46_DIR / "pilot_hag46.py"),
        "run_hag48.py": sha256_file(Path(__file__)),
        "pixelland.json.gz": sha256_file(P45.POOL_DIR / "pixelland.json.gz"),
        "werq.json.gz": sha256_file(P45.POOL_DIR / "werq.json.gz"),
        "pixelland_judged.json": sha256_file(P45.POOL_DIR / "steps" / "pixelland_judged.json"),
        "werq_judged.json": sha256_file(P45.POOL_DIR / "steps" / "werq_judged.json"),
    }
    for name, expected in EXPECTED_RULE_HASHES.items():
        if hashes[name] != expected:
            raise SystemExit(f"ABORT: {name} hash mismatch! expected={expected}, got={hashes[name]}")
    return hashes


def main():
    t_start = time.perf_counter()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    png_dir = OUT_DIR / "pngs"
    png_dir.mkdir(parents=True, exist_ok=True)

    hashes = verify_hashes_before_run()
    mem0 = P45.memory_info_gb()
    print(f"[HAG-48] Verified unchanged HAG-45/HAG-46 hashes. Start RAM={mem0}, simcore_dll={sim.simcore_dll()}", flush=True)
    if mem0["free_gb"] < 0.35:
        raise SystemExit(f"ABORT: free RAM too low ({mem0['free_gb']} GB)")

    pools = {}
    judgeds = {}
    for song in ("pixelland", "werq"):
        with gzip.open(P45.POOL_DIR / f"{song}.json.gz", "rt", encoding="utf-8") as f:
            pools[song] = json.load(f)
        judgeds[song] = json.loads((P45.POOL_DIR / "steps" / f"{song}_judged.json").read_text(encoding="utf-8"))["result"]

    frozen = RR.load_frozen(P45.WEIGHTS_DIR)
    v = taxonomy.UNITS_PER_SECOND[SPEED]
    first = S.start_x(SPEED)
    limits = boundaries.load(BAND)

    summary = {
        "schema": "hag48.generalization_10_heldout_cubes/1",
        "hashes_verified": hashes,
        "ram_start": mem0,
        "simcore_dll": str(sim.simcore_dll()),
        "check_time_limit_s": CHECK_TIME_LIMIT,
        "sections": {},
    }

    for song, k, expected_cidx in HELD_OUT_TARGETS:
        sec_key = f"{song}_s{k:02d}"
        cache = pools[song]
        judged = judgeds[song]
        reqs = cache["requests"]
        r = reqs[k]
        jsec = judged[k]
        cidx = jsec["order"]["baseline"][0]
        assert cidx == expected_cidx, f"Baseline index mismatch on {sec_key}: {cidx} vs {expected_cidx}"
        lay = cache["candidates"][k][cidx]
        jrow = jsec["rows"][cidx]

        enter, leave = P45.ends(reqs, k)
        a, b = v * r["start"], v * r["end"]
        stand = max(first, a - S.LEAD)
        c0 = math.ceil(max(a, stand + S.LEAD, v * 2.0 if k == 0 else 0.0) / B - 1e-9) * B
        frame = stand - first
        target_p = P45.pace_target(r["cond"], (b - a) / v)

        orig_piece = S.build_piece(lay, r["mode"], a, b, c0, enter, leave)
        assert orig_piece is not None, f"build_piece returned None on {sec_key}"

        # 1. Recover exact baseline inputs via S._check (matching TASK-012 judge())
        t0 = time.perf_counter()
        orig_res = S._check(orig_piece, r["mode"], SPEED, frame, b, enter, leave, limits, CHECK_TIME_LIMIT)
        orig_dt = round(time.perf_counter() - t0, 3)

        orig_local = S._level([replace(o, x=o.x - frame) for o in orig_piece["objects"]], SPEED, enter)
        if not orig_res["pass"]:
            summary["sections"][sec_key] = {
                "song": song, "section_index": k, "baseline_candidate": cidx,
                "error": f"Original baseline unexpectedly failed _check (why={orig_res.get('why')})",
            }
            print(f"[HAG-48] {sec_key}: ERROR orig _check failed!", flush=True)
            continue

        orig_inputs = list(orig_res["inputs"])
        orig_play = S.play(orig_local, orig_inputs)
        orig_route = [[float(vw[0]) + frame, float(vw[1]), 1.0 if vw[6] else 0.0] for vw in orig_play["views"]]
        orig_activated = sorted(int(x) for x in orig_play["activated"])
        orig_case = P45.piece_to_case(orig_piece, r["mode"], orig_route, f"{sec_key}_orig")
        orig_counts = P45.count_piece_raw(orig_piece, orig_case)
        orig_tap = P45.verify_short_taps(orig_local, orig_inputs, goal_x=orig_piece["x_clear"] - frame)

        # 2. Apply UNCHANGED HAG-45 + HAG-46 canonicalization rules
        hag45_piece, hag45_audit = P45.canonicalize_piece_retained_landings(orig_piece, orig_route, r["mode"])
        hag45_eval = P46.eval_same_input(hag45_piece, orig_inputs, orig_route, frame, enter, leave)
        hag45_eval.pop("route")
        hag45_eval.pop("local")

        hag46_piece, same_eval, minimal_edits = P46.apply_minimal_route_preserving_edits(
            hag45_piece, hag45_audit, orig_inputs, orig_route, frame, enter, leave
        )

        h45_haz = sum(1 for o in hag45_piece["objects"] if taxonomy.category(o.id) == "hazard")
        h46_haz = sum(1 for o in hag46_piece["objects"] if taxonomy.category(o.id) == "hazard")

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

        # 3. Independent fresh song_v2._check on HAG-46 piece
        t1 = time.perf_counter()
        canon_res = S._check(hag46_piece, r["mode"], SPEED, frame, b, enter, leave, limits, CHECK_TIME_LIMIT)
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

        canon_case = P45.piece_to_case(hag46_piece, r["mode"], canon_route, f"{sec_key}_hag46")
        canon_counts = P45.count_piece_raw(hag46_piece, canon_case)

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
            "activated_oids": orig_activated,
            "short_tap": orig_tap,
            "matches_cached_judged": (
                orig_res.get("presses") == jrow.get("presses")
                and orig_res.get("min_window_ms") == jrow.get("min_window_ms")
                and bool(orig_res.get("fair")) == bool(jrow.get("fair"))
            ),
        }

        # 4. Equal-scale matched PNGs (clean + annotated stacked sheets per section)
        x0_view = float(orig_case["x0"]) - B
        x1_view = float(orig_case["x1"]) + B

        t_orig = (
            f"1. ORIGINAL | {song} s{k:02d} c{cidx} | "
            f"1x1: {orig_counts['solid_objects_whole_1x1']}/{orig_counts['solid_objects_total']} | "
            f"oid=8: {orig_counts['hazards_std_30x30_oid8']}/{orig_counts['hazards_total']} "
            f"(saws={orig_counts['hazards_saws']})"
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
            f"3. HAG-46 | 1x1:{canon_counts['solid_objects_whole_1x1']}/{canon_counts['solid_objects_total']} "
            f"oid8:{canon_counts['hazards_std_30x30_oid8']}/{canon_counts['hazards_total']} | {same_tag} | {fresh_tag}"
        )

        im1_c = P45.render_original_preview(orig_case, t_orig, x0_view, x1_view, notes=False)
        im2_c = P45.render_shape_correct(orig_piece, orig_case, t_shape, x0_view, x1_view, notes=False)
        im3_c = P45.render_shape_correct(hag46_piece, canon_case, t_canon, x0_view, x1_view, notes=False)
        assert im1_c.size == im2_c.size == im3_c.size
        P45.stack_vertical([im1_c, im2_c, im3_c]).save(png_dir / f"{sec_key}_compare_clean.png")

        im1_a = P45.render_original_preview(orig_case, t_orig, x0_view, x1_view, notes=True)
        im2_a = P45.render_shape_correct(orig_piece, orig_case, t_shape, x0_view, x1_view, notes=True)
        im3_a = P45.render_shape_correct(hag46_piece, canon_case, t_canon, x0_view, x1_view, notes=True, extra_route=orig_route)
        assert im1_a.size == im2_a.size == im3_a.size
        P45.stack_vertical([im1_a, im2_a, im3_a]).save(png_dir / f"{sec_key}_compare_annotated.png")

        summary["sections"][sec_key] = {
            "song": song,
            "section_index": k,
            "baseline_candidate": cidx,
            "mode": r["mode"],
            "time_span": [r["start"], r["end"]],
            "panel_size_px_clean": list(im1_c.size),
            "panel_size_px_annotated": list(im1_a.size),
            "original": {
                "counts": orig_counts,
                "scores": orig_scores,
                "check": orig_check_verdict,
            },
            "hag45_intermediate_same_input": hag45_eval,
            "hag46_canonicalized": {
                "empty_guard_ok": bool(hag45_audit["empty_guard_ok"]),
                "minimal_edits_over_hag45": minimal_edits,
                "further_hazards_removed_vs_hag45": h45_haz - h46_haz,
                "counts": canon_counts,
                "scores": canon_scores,
                "same_input_replay": same_eval,
                "check": canon_check_verdict,
                "hazards_removed_count": hag45_audit["hazards_removed_count"],
                "hazard_dropped_reasons": hag45_audit["hazard_dropped_reasons"],
                "hazards_removed": hag45_audit["hazards_removed"],
            },
        }

        print(
            f"[HAG-48] {sec_key:13s} c{cidx}: 1x1 {orig_counts['solid_objects_whole_1x1']}/{orig_counts['solid_objects_total']}->"
            f"{canon_counts['solid_objects_whole_1x1']}/{canon_counts['solid_objects_total']} "
            f"haz {orig_counts['hazards_total']}->{canon_counts['hazards_total']} "
            f"(lost {hag45_audit['hazards_removed_count']}: {hag45_audit['hazard_dropped_reasons']}) "
            f"| {same_tag} | {fresh_tag} "
            f"taps<17={canon_tap['taps_under_17_ticks'] if canon_tap else None} "
            f"edits={len(minimal_edits)} RAM={P45.memory_info_gb()['free_gb']:.2f}GB",
            flush=True,
        )

    # Aggregate summary
    secs = list(summary["sections"].values())
    n = len(secs)
    summary["aggregate"] = {
        "total_heldout_sections": n,
        "whole_1x1_100pct": sum(1 for s in secs if s["hag46_canonicalized"]["counts"]["solid_objects_subblock_scaled"] == 0),
        "all_hazards_grounded_oid8": sum(
            1 for s in secs
            if s["hag46_canonicalized"]["counts"]["hazards_std_30x30_oid8"] == s["hag46_canonicalized"]["counts"]["hazards_total"]
            and s["hag46_canonicalized"]["counts"]["hazards_strictly_grounded"] == s["hag46_canonicalized"]["counts"]["hazards_total"]
        ),
        "empty_guard_ok": sum(1 for s in secs if s["hag46_canonicalized"]["empty_guard_ok"]),
        "same_input_alive": sum(1 for s in secs if s["hag46_canonicalized"]["same_input_replay"]["alive_full_inputs"]),
        "same_input_alive_and_resting": sum(
            1 for s in secs
            if s["hag46_canonicalized"]["same_input_replay"]["alive_full_inputs"]
            and s["hag46_canonicalized"]["same_input_replay"]["resting_at_exit"]
        ),
        "fresh_check_pass": sum(1 for s in secs if s["hag46_canonicalized"]["check"]["pass"]),
        "fresh_check_fair": sum(1 for s in secs if s["hag46_canonicalized"]["check"]["fair"]),
        "fresh_check_active": sum(1 for s in secs if s["hag46_canonicalized"]["check"]["active"]),
        "fresh_check_pass_fair_active": sum(
            1 for s in secs
            if s["hag46_canonicalized"]["check"]["pass"]
            and s["hag46_canonicalized"]["check"]["fair"]
            and s["hag46_canonicalized"]["check"]["active"]
        ),
        "fresh_taps_zero_under_17": sum(
            1 for s in secs
            if s["hag46_canonicalized"]["check"]["short_tap"] is not None
            and s["hag46_canonicalized"]["check"]["short_tap"]["taps_under_17_ticks"] == 0
        ),
        "rule_a_triggered": sum(
            1 for s in secs
            if any(e["rule"] == "buffer_jump_ceil_snap" for e in s["hag46_canonicalized"]["minimal_edits_over_hag45"])
        ),
        "rule_b_triggered": sum(
            1 for s in secs
            if any(e["rule"] == "exit_phase_upstream_align" for e in s["hag46_canonicalized"]["minimal_edits_over_hag45"])
        ),
        "total_orig_hazards": sum(s["original"]["counts"]["hazards_total"] for s in secs),
        "total_kept_hazards": sum(s["hag46_canonicalized"]["counts"]["hazards_total"] for s in secs),
        "total_lost_hazards": sum(s["hag46_canonicalized"]["hazards_removed_count"] for s in secs),
    }

    summary["ram_end"] = P45.memory_info_gb()
    summary["elapsed_s"] = round(time.perf_counter() - t_start, 2)
    (OUT_DIR / "metrics.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"[HAG-48] COMPLETE in {summary['elapsed_s']}s. Aggregate: {summary['aggregate']}", flush=True)


if __name__ == "__main__":
    main()
