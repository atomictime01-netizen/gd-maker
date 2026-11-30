r"""M5 redesign, step 1b: play every eligible section on its own (docs/M5_REDESIGN.md §13).

Step 1 searched whole levels and got through a tenth of each, because rated levels nearly always contain
something we exclude early on. Here each eligible section becomes a small level of its own
(gdmaker.data.sections.sub_level), started at a plausible entry height (spawn_heights), and is given to the
simulator three times:

  original   objects at their settled places
  grid       drawn back from the half-block collision map (hazards snapped to the 15-unit grid)
  grid+exact the same with hazards kept at their exact places

Answers:
  (b) how many eligible sections can the simulator play, and how many of those need at least one press
      (a jump list worth learning from)? Bar: about 20,000 such cube sections over the whole rated set.
  (c) of the sections it can play, in how many does the redrawn version need the same number of presses?
      Bar: 90%. Also: do the original's own inputs survive on the redrawn version?

Same sample as step 1 (same seed). Tap modes only (cube, ball, robot, spider, UFO); ship and wave have no
discrete presses.

Usage:  .venv\Scripts\python.exe -I scripts\m5r_step1b.py --shards 8 --per-shard 30 --workers 4 --rated-popular-levels 44172
Output: runs\m5r_step1b\<time>\sections.jsonl, summary.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from collections import Counter
from multiprocessing import Pool
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

TAP_MODES = ("cube", "ball", "robot", "spider", "ufo")
MIN_SECONDS = 1.0


def play(sub, spawn: float, goal: float, time_limit: float):
    """Search one sub-level from a given spawn height. Returns (passed, inputs, built level)."""
    from gdmaker import sim
    _collide, fast, lvl, _search = sim._gdgen()
    header, objects = sub.sim_input()
    built = lvl.build_level(header, objects, triggers=False)
    built.spawn_y = spawn
    simulator = fast.FastSimulator(built)
    max_ticks = int(goal / (0.7 * 5.98 * 0.25)) + 240
    res = simulator.find_path(goal_x=goal, max_ticks=max_ticks, input_period=1, max_frontier=4000,
                              time_limit=time_limit, bucket=True)
    return bool(res.passed), list(res.inputs), built


def needed(sub, built, inputs: list[bool], goal: float) -> tuple[list[float], bool]:
    """(x of every press the sub-level needs, does the input sequence survive to the goal on this level?)."""
    from gdmaker import playability
    eng = playability._Engine(sub, "auto", built=built)
    states, xs = [], []
    st = eng.initial()
    alive = True
    for hold in inputs:
        x, dead, _ = eng.info(st)
        if dead:
            alive = False
            break
        states.append(st)
        xs.append(x)
        st = eng.step(st, hold)
    if alive:
        x, dead, _ = eng.info(st)
        alive = not dead and (x >= goal - 30.0 or len(xs) == len(inputs))
    if not alive:
        return [], False
    presses = playability.press_intervals(inputs)
    out = []
    for i, (a, _b) in enumerate(presses):
        until = presses[i + 1][0] if i + 1 < len(presses) else len(inputs)
        s, dead = states[a], False
        for _t in range(a, min(until + 1, len(inputs))):
            s = eng.step(s, False)
            if eng.info(s)[1]:
                dead = True
                break
        if dead:
            out.append(round(xs[a], 1))
    return out, True


def analyse(task: dict) -> dict:
    from gdmaker import sim
    from gdmaker.data import sections as S
    from gdmaker.ir import LevelIR
    out = {"level_id": task["level_id"], "stars": task["stars"], "sections": []}
    try:
        with open(task["path"], "rb") as fh:
            fh.seek(task["offset"])
            level = LevelIR.from_text(json.loads(fh.readline())["level_string"])
        _collide, _fast, lvl, _search = sim._gdgen()
        from gdgen.sim.triggers import x_step
        header, objects = level.sim_input()
        built = lvl.build_level(header, objects)
        timeline = built.engine.timeline(S.speed_log_of(level, built, x_step))
        settled = S.settle(built, timeline, task["near_s"], task["tolerance"])
        secs = S.cut_sections(level)
        S.judge_sections(level, secs, built, settled, lvl.dynamic_groups(objects, lvl.APPROX_TRIGGER_IDS))
        out["all_sections"] = sum(1 for s in secs if s.seconds >= MIN_SECONDS)
        for sec in secs:
            if sec.reasons or sec.seconds < MIN_SECONDS or sec.mode not in TAP_MODES:
                continue
            goal = sec.x1 - sec.x0
            row = {"mode": sec.mode, "speed": sec.speed, "seconds": round(sec.seconds, 2), "x0": round(sec.x0),
                   "played": False}
            original = S.sub_level(level, sec, settled)
            for k, spawn in enumerate(S.spawn_heights(level, sec, settled)):
                ok, inputs, b = play(original, spawn, goal, task["time_limit"])
                if not ok:
                    continue
                presses, _ = needed(original, b, inputs, goal)
                row.update(played=True, spawn_rank=k, presses=len(presses))
                for name, exact in (("grid", False), ("grid_exact", True)):
                    redrawn = S.sub_level(level, sec, settled, grid=True, exact_hazards=exact)
                    ok2, inputs2, b2 = play(redrawn, spawn, goal, task["time_limit"])
                    row[name + "_played"] = ok2
                    row[name + "_presses"] = len(needed(redrawn, b2, inputs2, goal)[0]) if ok2 else None
                    _collide2, _fast2, lvl2, _ = sim._gdgen()
                    h2, o2 = redrawn.sim_input()
                    b3 = lvl2.build_level(h2, o2, triggers=False)
                    b3.spawn_y = spawn
                    row[name + "_same_inputs_survive"] = needed(redrawn, b3, inputs, goal)[1]
                break
            out["sections"].append(row)
    except Exception as e:  # noqa: BLE001 - one odd level must not stop the measurement; it is counted
        out["error"] = f"{type(e).__name__}: {e}"[:200]
    return out


def summarise(results: list[dict], total: int) -> dict:
    levels = sum(1 for r in results if "error" not in r)
    secs = [dict(s, stars=r["stars"]) for r in results if "error" not in r for s in r["sections"]]

    def share(rows, cond) -> float | None:
        return round(sum(1 for s in rows if cond(s)) / len(rows), 3) if rows else None

    out = {"levels": levels, "errors": sum(1 for r in results if "error" in r),
           "eligible_tap_sections": len(secs), "by_mode": dict(Counter(s["mode"] for s in secs))}
    played = [s for s in secs if s["played"]]
    out["b_played_share"] = share(secs, lambda s: s["played"])
    out["b_played_share_by_mode"] = {m: share([s for s in secs if s["mode"] == m], lambda s: s["played"])
                                     for m in sorted({s["mode"] for s in secs})}
    out["b_spawn_rank_used"] = dict(sorted(Counter(s["spawn_rank"] for s in played).items()))
    out["b_presses_in_played"] = dict(sorted(Counter(min(s["presses"], 8) for s in played).items()))
    cube = [s for s in played if s["mode"] == "cube"]
    cube_jl = [s for s in cube if s["presses"] >= 1]
    out["b_cube"] = {
        "eligible": sum(1 for s in secs if s["mode"] == "cube"), "played": len(cube), "played_with_presses": len(cube_jl),
        "per_level_played": round(len(cube) / max(1, levels), 2),
        "per_level_with_presses": round(len(cube_jl) / max(1, levels), 2),
        "seconds_with_presses_per_level": round(sum(s["seconds"] for s in cube_jl) / max(1, levels), 1),
        "median_seconds_with_presses": sorted(s["seconds"] for s in cube_jl)[len(cube_jl) // 2] if cube_jl else None,
        "extrapolated_sections_with_presses": round(len(cube_jl) / max(1, levels) * total),
        "extrapolated_hours_with_presses": round(sum(s["seconds"] for s in cube_jl) / max(1, levels) * total / 3600, 1),
        "by_stars_with_presses": dict(sorted(Counter(min(s["stars"], 10) for s in cube_jl).items())),
    }
    with_presses = [s for s in played if s["presses"] >= 1]
    for name in ("grid", "grid_exact"):
        out["c_" + name] = {
            "sections_played_in_original": len(played),
            "redrawn_played": share(played, lambda s: s[name + "_played"]),
            "same_presses": share(played, lambda s: s[name + "_played"] and s[name + "_presses"] == s["presses"]),
            "within_one_press": share(played, lambda s: s[name + "_played"] and abs(s[name + "_presses"] - s["presses"]) <= 1),
            "same_inputs_survive": share(played, lambda s: s[name + "_same_inputs_survive"]),
            "same_presses_where_original_needs_presses": share(
                with_presses, lambda s: s[name + "_played"] and s[name + "_presses"] == s["presses"]),
            "same_inputs_survive_where_original_needs_presses": share(with_presses, lambda s: s[name + "_same_inputs_survive"]),
        }
    return out


def main() -> int:
    from m5r_step1 import pick
    ap = argparse.ArgumentParser()
    ap.add_argument("--shards", type=int, default=8)
    ap.add_argument("--per-shard", type=int, default=30)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--time-limit", type=float, default=10.0, help="seconds per section search")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--near-s", type=float, default=0.5)
    ap.add_argument("--tolerance", type=float, default=7.5)
    ap.add_argument("--rated-popular-levels", type=int, default=0)
    args = ap.parse_args()
    from gdmaker.manifest import new_run_dir, write_manifest
    files = sorted((ROOT / "data" / "raw" / "yusp48" / "2026_50k_rated").glob("levels-*.jsonl"))
    order = sorted(files, key=lambda p: hashlib.sha256(f"{args.seed}:{p.name}".encode()).hexdigest())[: args.shards]
    t0 = time.perf_counter()
    tasks = [dict(t, time_limit=args.time_limit, near_s=args.near_s, tolerance=args.tolerance)
             for t in pick(sorted(order), args.per_shard, args.seed)]
    print(f"{len(tasks)} levels from {len(order)} files, picked in {time.perf_counter() - t0:.0f} s", flush=True)
    out = new_run_dir("m5r_step1b")
    out.mkdir(parents=True, exist_ok=True)
    results = []
    with Pool(args.workers) as pool, open(out / "sections.jsonl", "w", encoding="utf-8") as f:
        for i, res in enumerate(pool.imap_unordered(analyse, tasks), 1):
            results.append(res)
            f.write(json.dumps(res) + "\n")
            if i % 20 == 0:
                print(f"  {i}/{len(tasks)}  {time.perf_counter() - t0:.0f} s", flush=True)
    summary = summarise(results, args.rated_popular_levels)
    summary["seconds"] = round(time.perf_counter() - t0)
    (out / "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    write_manifest(out, "m5r_step1b", config=vars(args), seed=args.seed, inputs=[])
    print(json.dumps(summary, indent=1))
    print("->", out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
