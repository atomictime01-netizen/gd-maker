"""The third whole-block builder (``gdmaker/learned/whole_block_v3.py``) on the sections of TASK-013 (TASK-014).

Same stage-1 routes as before (same weights, seeds and settings as ``wb_v2_eval.py``, whose helpers are imported and
not changed); what differs is the builder and a stricter pass rule. EXPERIMENTAL: changes no generator default.

    dev      Pixelland sections 2 and 5, the two the builder was developed on   -> <out>/dev/<section>.json
    freeze   SHA-256 of both builders, both runners, weights, requests, music   -> <out>/frozen_manifest.json
    run      the ten held-out sections of HAG-56 and the two development ones, one saved file a section;
             refuses to run when a frozen file changed                          -> <out>/checkpoints/<section>.json

The pass rule: everything ``wb_v2_eval.gates`` asks, and on the builder's own route (the presses on the beats, each
a 4-tick tap): the piece is alive with every press as a 4-tick tap, no press only works held
(``hold_only_press_detected``), no tap has less than 17 ticks of room. A piece that fails is saved with its reasons;
a section without a passing piece has none. There is no flat stand-in.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import wb_v2_eval as E  # noqa: E402

OUT = ROOT / ".agent-workflow" / "deliverables" / "TASK-014"
MUSIC_FROM = ROOT / ".agent-workflow" / "deliverables" / "TASK-013" / "music"    # beats and onsets, read once there
BUILDER = ROOT / "gdmaker" / "learned" / "whole_block_v3.py"
DEV_SECTIONS = E.DEV_SECTIONS
ALL_SECTIONS = E.TEN_SECTIONS + E.DEV_SECTIONS
LEAD_IN_SECTIONS = ("pixelland_s00", "werq_s00")     # content starts 2 s into the song: named apart in every table


def music_files(out: Path) -> None:
    """The songs' beat and onset times, copied from TASK-013's folder (no audio is read here)."""
    (out / "music").mkdir(parents=True, exist_ok=True)
    for song in E.SONG_RUN:
        if not (out / "music" / f"{song}.json").exists():
            shutil.copyfile(MUSIC_FROM / f"{song}.json", out / "music" / f"{song}.json")


def gates(counts: dict, intended: dict, fresh: dict, emitted: list[dict]) -> tuple[dict, list[str]]:
    """v2's rule, then the short-tap rule on the builder's own route."""
    inv, fails = E.gates(counts, intended, fresh, emitted)
    tap = intended.get("short_tap")
    inv["intended_alive_with_4_tick_taps"] = bool(tap) and tap["all_4_tick_taps_status"] == "alive"
    inv["intended_no_hold_only_press"] = bool(tap) and tap["hold_only_presses"] == 0
    inv["intended_no_tap_under_17_ticks"] = bool(tap) and tap["taps_under_17_ticks"] == 0
    if not tap:
        fails.append("intended_route_not_measured")
    else:
        if not inv["intended_alive_with_4_tick_taps"]:
            fails.append(f"intended_4_tick_taps_{tap['all_4_tick_taps_status']}")
        if not inv["intended_no_hold_only_press"]:
            fails.append(f"hold_only_press_detected({tap['hold_only_presses']})")
        if not inv["intended_no_tap_under_17_ticks"]:
            fails.append(f"intended_short_taps_under_17({tap['taps_under_17_ticks']})")
        if not tap["required_cube_presses"]:
            fails.append("intended_route_has_no_required_press")
    return inv, fails


def candidate(ctx: dict, path: dict, prov: dict, r: dict, geo: dict, cid: str) -> tuple[dict, dict | None]:
    from gdmaker import playability
    from gdmaker.ir import taxonomy
    from gdmaker.learned import song_v2 as S
    from gdmaker.learned import whole_block_v3 as WB
    import s7_readability_compare as SRC
    a, b, c0, frame, enter, leave, target = (geo[q] for q in ("a", "b", "c0", "frame", "enter", "leave", "pace_target"))
    ci, tl = prov["candidate_index"], ctx["music"][geo["song"]]
    piece, inputs, audit = WB.build_whole_block_v3(path, dict(r, _pace=target), a, b, c0, frame, tl, enter, leave)
    if piece is None:
        return {"candidate_index": ci, "status": "BUILD_FAILED", "tier1_pass": False,
                "failure_reasons": [audit.get("failure_reason", "unknown_build_failure")],
                "route_provenance": prov, "build_audit": audit, "task014": None}, None

    intended, int_route, loc = E.intended_replay(piece, inputs, frame, enter, leave)
    intended["short_tap"] = E.short_taps(loc, inputs, goal_x=piece["x_clear"] - frame)   # the route as it is tapped
    t0 = time.perf_counter()
    res = S._check(piece, r["mode"], E.SPEED, frame, b, enter, leave, ctx["limits"], E.CHECK_TIME_LIMIT)
    dt = round(time.perf_counter() - t0, 3)
    if res["pass"]:
        fresh_inputs = list(res["inputs"])
        fp = S.play(loc, fresh_inputs)
        fresh_route, fresh_rest = E.route_of(fp["views"], frame), E.rests(fp["views"], leave)
        tap = E.short_taps(loc, fresh_inputs, goal_x=piece["x_clear"] - frame)
        fresh_act = [d for d in E.describe_activated(loc, set(fp["activated"]), frame) if d["category"] in ("orb", "pad")]
    else:
        fresh_inputs, fresh_route, fresh_rest, tap, fresh_act = None, int_route, False, None, []
    case = E.piece_to_case(piece, r["mode"], int_route, cid)
    counts = E.count_piece(piece, case)
    scores = {k: round(float(q[0]), 4) for k, q in SRC.scores_of([case], ctx["frozen"])[1].items()}
    mine = [dict(p) for p in audit["plan_presses"]]
    fresh = {"dt_s": dt, "pass": bool(res["pass"]), "fair": bool(res.get("fair")),
             "active": bool(piece["n_content"]) and S.is_active(r["mode"], res) if res["pass"] else False,
             "resting_at_exit": bool(fresh_rest), "presses": res.get("presses"), "pace_target": round(target, 4),
             "pace_gap": round(abs((res.get("presses") or 0) - target), 4) if res["pass"] else None,
             "min_window_ms": res.get("min_window_ms"), "why": res.get("why"), "unfair": res.get("unfair"),
             "activated_triggers": fresh_act, "short_tap": tap}
    inv, fails = gates(counts, intended, fresh, audit["triggers_emitted"])

    for p, needed in zip(mine, E.leave_one_out(piece, inputs, mine, frame, enter)):
        p["needed"] = needed
    v = taxonomy.UNITS_PER_SECOND[E.SPEED]
    found = [{"tick": s, "ticks_held": e - s, "t": round(frame / v + s / 240.0, 4)}
             for s, e in playability.press_intervals(fresh_inputs or [])]
    of = lambda keep: E.press_music([dict(p) for p in mine if keep(p)], tl, r)
    extra = {
        "layout_sha256": E.layout_hash(piece, c0), "height_diversity": E.height_diversity(piece),
        "shapes": audit["shapes"], "intended_presses": mine, "intended_press_count": len(mine),
        "intended_pace_gap": round(abs(len(mine) - target), 4),
        "intended_presses_needed": sum(bool(p["needed"]) for p in mine),
        "intended_presses_not_needed": sum(p["needed"] is False for p in mine),
        "intended_presses_on_a_beat": sum(p["slot"] == "beat" for p in mine),
        "intended_presses_on_a_half_beat": sum(p["slot"] == "half_beat" for p in mine),
        "music_intended": E.press_music(mine, tl, r),
        "music_intended_beat_fill": of(lambda p: p["source"] == "beat_fill"),
        "music_intended_stage1": of(lambda p: p["source"] == "stage1"),
        "fresh_presses": found, "music_fresh": E.press_music(found, tl, r),
    }
    record = {"candidate_index": ci, "status": "PASS" if not fails else "FAILED_GATES", "tier1_pass": not fails,
              "failure_reasons": fails, "route_provenance": prov, "invariants": inv, "counts": counts, "scores": scores,
              "intended_replay": intended, "fresh_check": fresh, "build_audit": audit, "task014": extra}
    return record, {"piece": piece, "intended_inputs": inputs, "fresh_inputs": fresh_inputs, "case": case,
                    "intended_route": int_route, "fresh_route": fresh_route, "check": res}


def choose(records: list[dict]) -> int | None:
    """Among the passing candidates: the builder's press count nearest the target, then the widest tightest tap
    window on its route, then rule_composite_v1 (v2's order, read on the route that is played)."""
    ok = [c["candidate_index"] for c in records if c["tier1_pass"]]
    if not ok:
        return None
    return max(ok, key=lambda i: (-records[i]["task014"]["intended_pace_gap"],
                                  records[i]["intended_replay"]["short_tap"]["tap_window_min_ms"] or 0.0,
                                  records[i]["scores"].get("rule_composite_v1", 0.0)))


def order(records: list[dict]) -> list[int]:
    """The passing candidates, best first (``choose`` repeated)."""
    left, out = [dict(c) for c in records], []
    while True:
        best = choose(left)
        if best is None:
            return out
        out.append(best)
        left = [dict(c, tier1_pass=False) if c["candidate_index"] == best else c for c in left]


def section(ctx: dict, song: str, k: int, stand: float | None = None, keep: bool = False):
    geo = E.geometry(ctx, song, k, stand)
    r = ctx["requests"][song][k]
    seed = E.BASE_SEED + E.SONG_SEED_OFFSET[song] + k
    records, built = [], []
    for path, prov in E.sample_paths(ctx, r, seed):
        rec, art = candidate(ctx, path, prov, r, geo, f"{E.key_of(song, k)}_wb3_c{prov['candidate_index']}")
        records.append(rec)
        built.append(art)
        x, tap = rec.get("task014") or {}, (rec.get("intended_replay") or {}).get("short_tap") or {}
        print(f"{E.key_of(song, k)} c{rec['candidate_index']}: {rec['status']:12s} presses={x.get('intended_press_count')} "
              f"beats={x.get('intended_presses_on_a_beat')} tapwin={tap.get('tap_window_min_ms')} "
              f"hold={tap.get('hold_only_presses')} shapes={x.get('shapes')} fail={rec['failure_reasons']}", flush=True)
    best = choose(records)
    ok = [c["candidate_index"] for c in records if c["tier1_pass"]]
    rec = {"song": song, "section_index": k, "section_seed": seed, "request": r,
           "pace_target": round(geo["pace_target"], 4), "c0": geo["c0"], "stand": geo["stand"],
           "frame": geo["frame"], "x": [geo["a"], geo["b"]],
           "best_tier1_candidate": best, "tier1_passing_candidates": ok, "tier1_pass_count": len(ok),
           "candidates_evaluated": len(records), "all_candidates": records, "memory_after": E.memory_gb()}
    return rec, (built if keep else None)


def hashes(out: Path) -> dict:
    return {"whole_block_v3_py": E.sha256_file(BUILDER), "wb_v3_eval_py": E.sha256_file(Path(__file__)),
            "whole_block_v2_py": E.sha256_file(E.BUILDER), "wb_v2_eval_py": E.sha256_file(Path(E.__file__)),
            "stage1_weights_npz": E.sha256_file(E.MODEL_DIR / "stage1_weights.npz"),
            "model_config_json": E.sha256_file(E.MODEL_DIR / "model_config.json"),
            "pool_pixelland": E.sha256_file(E.POOL_DIR / "pixelland.json.gz"),
            "pool_werq": E.sha256_file(E.POOL_DIR / "werq.json.gz"),
            "rule_weights_manifest": E.sha256_file(E.WEIGHTS_DIR / "manifest.json"),
            "music_pixelland": E.sha256_file(out / "music" / "pixelland.json"),
            "music_werq": E.sha256_file(out / "music" / "werq.json")}


def settings() -> dict:
    from gdmaker.learned import whole_block_v3 as WB
    return {**E.settings(),
            "selection": "passing candidates only: the builder's press count nearest the target, then the widest "
                         "tightest tap window on its route, then rule_composite_v1",
            "builder": {"margin_ticks": WB.MARGIN_TICKS, "ideal": WB.IDEAL, "gap_s": WB.GAP_S,
                        "gap_step_down_s": WB.GAP_STEP_DOWN_S, "slot_cost": {f"{k[0]}{'+accent' if k[1] else ''}": c
                                                                             for k, c in WB.SLOT_COST.items()},
                        "move_cost": WB.MOVE_COST, "accent_near_s": WB.ACCENT_NEAR_S, "max_height": WB.MAX_HEIGHT}}


def frozen(out: Path) -> dict:
    manifest = json.loads((out / "frozen_manifest.json").read_text(encoding="utf-8"))
    now = hashes(out)
    changed = [k for k, q in manifest["sha256"].items() if now.get(k) != q]
    if changed or manifest["settings"] != json.loads(json.dumps(settings())):
        raise SystemExit(f"frozen files or settings changed: {changed or 'settings'}")
    return manifest


def dev(out: Path) -> int:
    E.need_memory()
    music_files(out)
    ctx = E.context(sorted({s for s, _ in DEV_SECTIONS}), out=out)
    for song, k in DEV_SECTIONS:
        t0 = time.perf_counter()
        rec, _ = section(ctx, song, k)
        rec.update(hashes=hashes(out), seconds=round(time.perf_counter() - t0, 1))
        E.write_json(out / "dev" / f"{E.key_of(song, k)}.json", rec)
        print(f"dev {E.key_of(song, k)}: {rec['tier1_pass_count']}/4 pass, chosen c{rec['best_tier1_candidate']}, "
              f"{rec['seconds']} s", flush=True)
    return 0


def freeze(out: Path) -> int:
    file = out / "frozen_manifest.json"
    if file.exists():
        raise SystemExit(f"{file} exists: a freeze is written once")
    music_files(out)
    manifest = {"schema": "gdmaker.whole_block_v3_freeze/1", "frozen_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                "sha256": hashes(out), "settings": settings(),
                "developed_on": [E.key_of(s, k) for s, k in DEV_SECTIONS],
                "note": "written before the held-out sections ran; `run` refuses to run when one of these changed"}
    E.write_json(file, manifest)
    print(json.dumps(manifest, indent=1), flush=True)
    return 0


def run(out: Path, at_most: int = 0) -> int:
    manifest = frozen(out)
    stamp = hashlib.sha256(json.dumps(manifest["sha256"], sort_keys=True).encode()).hexdigest()
    ctx, made = None, 0
    for song, k in ALL_SECTIONS:
        file = out / "checkpoints" / f"{E.key_of(song, k)}.json"
        if file.exists() and json.loads(file.read_text(encoding="utf-8")).get("frozen_stamp") == stamp:
            continue
        if at_most and made >= at_most:
            print("not complete yet: run the same command again", flush=True)
            return 3
        mem = E.need_memory()
        ctx = ctx or E.context(sorted({s for s, _ in ALL_SECTIONS}), out=out)
        t0 = time.perf_counter()
        rec, _ = section(ctx, song, k)
        frozen(out)
        rec.update(frozen_stamp=stamp, memory_before=mem, seconds=round(time.perf_counter() - t0, 1))
        E.write_json(file, rec)
        made += 1
        print(f"saved {file.name}: {rec['tier1_pass_count']}/4 pass, chosen c{rec['best_tier1_candidate']}, "
              f"{rec['seconds']} s, {rec['memory_after']}", flush=True)
    print("all sections complete", flush=True)
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=("dev", "freeze", "run"))
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--at-most", type=int, default=0, help="run: end after this many new sections")
    args = ap.parse_args(argv)
    if args.command == "dev":
        return dev(args.out)
    if args.command == "freeze":
        return freeze(args.out)
    return run(args.out, args.at_most)


if __name__ == "__main__":
    sys.exit(main())
