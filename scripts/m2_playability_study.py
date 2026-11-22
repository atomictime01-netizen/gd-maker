"""Measure what real rated levels do, by difficulty, to set human-playability boundaries.

Why: the M1 test level passed the simulator but was unplayable for a human (playtests/2026-11-22_m1_test.md).
"A path exists" is not enough; we need limits that real, rated levels respect, starting with the easy ones.

Two parts, per rated non-platformer level in the downloaded yusp48 2026 shards:
1. **Structure** (gdmaker.metrics): hazard runs per mode (width in ms at the local speed; unassisted vs with
   an orb or pad), mode share, mode changes, speeds, object counts. Every easy level (stars 2-3), plus a seeded
   sample of the other bands.
2. **Simulation** (gdmaker.sim + gdmaker.playability), for easy and hard levels that the simulator models:
   find a path, then each required input's timing window (how early/late it can be pressed). Skipped when the
   level uses mechanics the simulator doesn't model (dual, gameplay triggers, triggers moving collidable objects).

Difficulty bands from `stars`: auto 1, easy 2, normal 3, hard 4-5, harder 6-7, insane 8-9, demon 10
[REPORTED GDDocs level.md; VERIFIED stars == 10 <=> demon in this subset, docs/research/datasets.md].

Output: runs/m2_playability_study/<stamp>/ levels.jsonl (numbers only, no level content), summary.json,
summary.md, manifest.json.

Usage:  .venv\\Scripts\\python.exe -I scripts\\m2_playability_study.py [--per-band 150] [--sim-hard 60] [--workers 5]
"""
from __future__ import annotations

import argparse
import json
import random
import sys
import time
from multiprocessing import Pool
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

BANDS = {2: "easy", 3: "normal", 4: "hard", 5: "hard", 6: "harder", 7: "harder", 8: "insane", 9: "insane",
         10: "demon"}

# Triggers that change gameplay in ways gd-levelgen's simulator does not model, by ID. Names from the object
# table's frames and docs/research/datasets.md §7.1. [ASSUMPTION: list is name-based; err on the side of skipping]
# Player/level-wide or logic triggers: skip the level if present at all.
GAMEPLAY_TRIGGERS = {
    2066, 1935, 1932, 2900, 1917, 2899, 3022, 3600,          # gravity, time warp, player ctrl, rotate gameplay, reverse, options, teleport, end
    1812, 1595, 1815, 1611, 1811, 1817, 1912, 2068, 3607,   # on death, touch, collision, count, inst count, pickup, random x2, sequence
}
# Object movers the simulator does NOT model: skip only if they target a group holding gameplay objects (the
# rule gd-levelgen's build_level uses to drop driven objects, sim/level.py `APPROX_TRIGGER_IDS`).
MOVER_TRIGGERS = {1346, 1347, 1814, 2067, 3006, 3007, 3008, 3016, 3033}
# Move/toggle/spawn/stop (901/1049/1268/1616) are simulated [VERIFIED gd-levelgen triggers.py], except for the
# approximated variants: touch-triggered (key 11), move lock-to-player-Y (59) and move-to-target (100).
APPROX_KEYS = {"11", "59", "100"}
ENGINE_TRIGGERS = {901, 1049, 1268, 1616}


def sim_friendly(level) -> tuple[bool, str]:
    from gdmaker.ir import taxonomy
    if level.settings.start_dual:
        return False, "dual-start"
    collidable_groups: set[str] = set()
    trigger_targets: set[str] = set()
    for o in level.objects:
        cat = taxonomy.category(o.id)
        if o.id == 286:
            return False, "dual-portal"
        if o.id in GAMEPLAY_TRIGGERS:
            return False, f"trigger-{o.id}"
        extra = o.extra_dict()
        if o.id in MOVER_TRIGGERS and extra.get("51"):
            trigger_targets.add(extra["51"])
        if o.id in ENGINE_TRIGGERS and extra.get("51") and any(extra.get(k) not in (None, "", "0") for k in APPROX_KEYS):
            trigger_targets.add(extra["51"])
        if cat in ("solid", "slope", "hazard", "orb", "pad", "portal_mode", "portal_gravity", "portal_size", "speed",
                   "teleport") and extra.get("57") and extra.get("121") != "1":
            collidable_groups.update(extra["57"].split("."))
    if trigger_targets & collidable_groups:
        return False, "moving-gameplay"
    return True, ""


def analyse(task: dict) -> dict:
    from gdmaker import metrics
    from gdmaker.ir import LevelIR
    out = {k: task[k] for k in ("level_id", "stars", "band", "game_version", "shard")}
    t0 = time.perf_counter()
    try:
        level = LevelIR.from_text(task["level_string"])
    except Exception as e:  # noqa: BLE001
        out["error"] = f"decode: {e!r}"[:200]
        return out
    out["objects"] = len(level.objects)
    out["structure"] = metrics.summary(level)
    out["start_mode"], out["start_speed"] = level.settings.start_mode, level.settings.start_speed
    if task["simulate"]:
        ok, why = sim_friendly(level)
        out["sim_friendly"], out["sim_skip_reason"] = ok, why
        if ok:
            from gdmaker import playability, sim
            res = sim.search(level, time_limit=task["time_limit"])
            out["sim"] = {"verdict": res.verdict, "seconds": round(res.seconds, 1), "max_x": round(res.max_x),
                          "goal_x": round(res.goal_x), "frontier_peak": res.frontier_peak,
                          "duration_s": round(len(res.inputs) / 240.0, 1), "unsupported": res.unsupported}
            # Timing windows need only the part of the best path that survived: every press up to max_x was
            # proven survivable, so measure those even when the whole level was not completed ("unknown").
            if not res.unsupported and res.max_x > 600:
                rep = playability.timing_windows(level, res.inputs, goal_x=res.max_x - 1.0)
                if res.verdict != "pass" and rep.presses:
                    rep.presses = rep.presses[:-1]      # the last press only had to survive to max_x
                req = rep.required(metrics.TAP_MODES)
                out["timing_partial"] = res.verdict != "pass"
                starts = [p.start_tick for p in req]
                gaps = [(b - a) / 0.24 for a, b in zip(starts, starts[1:])]
                out["timing"] = {
                    "presses_total": len(rep.presses),
                    "required_tap": len(req),
                    "required_hold_modes": len(rep.required()) - len(req),
                    "windows_ms_tap": [round(p.window_ms) for p in req],
                    "modes_tap": [p.mode for p in req],
                    "min_gap_ms": round(min(gaps)) if gaps else None,
                    "taps_per_s": round(len(req) / max(1e-9, len(res.inputs) / 240.0), 2),
                    "covered_s": round(len(res.inputs) / 240.0, 1),
                }
    out["seconds"] = round(time.perf_counter() - t0, 1)
    return out


def iter_tasks(shards, per_band: int, sim_hard: int, seed: int, time_limit: float):
    rng = random.Random(seed)
    pools: dict[str, list] = {}
    for path in shards:
        with open(path, encoding="utf-8") as f:
            for line in f:
                r = json.loads(line)
                stars, length = int(r.get("stars") or 0), int(r.get("length") or 0)
                if length == 5 or stars not in BANDS:
                    continue
                pools.setdefault(BANDS[stars], []).append({
                    "level_id": r.get("level_id"), "stars": stars, "band": BANDS[stars],
                    "game_version": r.get("game_version"), "shard": path.name, "level_string": r["level_string"]})
    for band, items in sorted(pools.items()):
        rng.shuffle(items)
        keep = items if band in ("easy", "normal") else items[:per_band]
        n_sim = len(keep) if band in ("easy", "normal") else (sim_hard if band == "hard" else 0)
        for i, t in enumerate(keep):
            t["simulate"] = i < n_sim
            t["time_limit"] = time_limit
            yield t


def pct(values, ps=(5, 10, 25, 50, 75, 90, 95)):
    v = sorted(x for x in values if x is not None)
    if not v:
        return None
    return {f"p{p}": v[min(len(v) - 1, int(round(p / 100 * (len(v) - 1))))] for p in ps} | {"n": len(v), "max": v[-1]}


def summarise(rows: list[dict]) -> dict:
    out = {}
    for band in ("easy", "normal", "hard", "harder", "insane", "demon"):
        rs = [r for r in rows if r.get("band") == band and "structure" in r]
        if not rs:
            continue
        s = [r["structure"] for r in rs]
        sim_rows = [r for r in rs if "sim" in r]
        timed = [r for r in rs if "timing" in r]
        pooled = [w for r in timed for w in r["timing"]["windows_ms_tap"]]
        out[band] = {
            "levels": len(rs),
            "cube_max_run_unassisted_ms": pct([x["cube_max_run_unassisted_ms"] for x in s]),
            "cube_max_run_unassisted_count": pct([x["cube_max_run_unassisted_count"] for x in s]),
            "cube_max_run_pad_ms": pct([x["cube_max_run_pad_ms"] for x in s if x["cube_max_run_pad_ms"]]),
            "cube_max_run_orb_ms": pct([x["cube_max_run_orb_ms"] for x in s if x["cube_max_run_orb_ms"]]),
            "mode_changes": pct([x["mode_changes"] for x in s]),
            "cube_share": pct([x["mode_share"].get("cube", 0.0) for x in s]),
            "uses_mode": {m: round(sum(1 for x in s if x["mode_share"].get(m, 0) > 0.02) / len(s), 3)
                          for m in ("cube", "ship", "ball", "ufo", "wave", "robot", "spider", "swing")},
            "uses_speed": {sp: round(sum(1 for x in s if sp in x["speeds"]) / len(s), 3)
                           for sp in ("0.5x", "1x", "2x", "3x", "4x")},
            "sim": {
                "attempted": len(sim_rows),
                "skipped_not_friendly": sum(1 for r in rs if r.get("sim_friendly") is False),
                "verdicts": {v: sum(1 for r in sim_rows if r["sim"]["verdict"] == v) for v in ("pass", "fail", "unknown")},
                "timed_levels": len(timed),
                "level_min_window_ms": pct([min(r["timing"]["windows_ms_tap"], default=None) for r in timed]),
                "pooled_window_ms": pct(pooled, ps=(1, 2, 5, 10, 25, 50)),
                "taps_per_s": pct([r["timing"]["taps_per_s"] for r in timed]),
                "min_gap_ms": pct([r["timing"]["min_gap_ms"] for r in timed]),
            },
        }
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--per-band", type=int, default=150, help="structure sample per non-easy band")
    ap.add_argument("--sim-hard", type=int, default=60, help="hard levels to simulate for contrast")
    ap.add_argument("--workers", type=int, default=5)
    ap.add_argument("--time-limit", type=float, default=60.0, help="seconds per path search")
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args()

    from gdmaker.manifest import new_run_dir, write_manifest
    shards = sorted((ROOT / "data" / "raw" / "yusp48" / "2026_50k_rated").glob("levels-*.jsonl"))
    run = new_run_dir("m2_playability_study")
    run.mkdir(parents=True, exist_ok=True)
    tasks = list(iter_tasks(shards, args.per_band, args.sim_hard, args.seed, args.time_limit))
    print(f"{len(tasks)} levels ({sum(t['simulate'] for t in tasks)} to simulate) from {len(shards)} shards", flush=True)
    rows = []
    t0 = time.perf_counter()
    with Pool(args.workers) as pool, open(run / "levels.jsonl", "w", encoding="utf-8") as f:
        for i, row in enumerate(pool.imap_unordered(analyse, tasks, chunksize=1), 1):
            rows.append(row)
            f.write(json.dumps(row) + "\n")
            if i % 50 == 0:
                print(f"  {i}/{len(tasks)} done, {time.perf_counter() - t0:.0f} s", flush=True)
    summary = summarise(rows)
    (run / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    write_manifest(run, "m2_playability_study", config=vars(args), seed=args.seed, inputs=shards,
                   extra={"gameplay_triggers_skipped": sorted(GAMEPLAY_TRIGGERS)})
    print(json.dumps(summary, indent=1))
    print("run:", run)
    return 0


if __name__ == "__main__":
    sys.exit(main())
