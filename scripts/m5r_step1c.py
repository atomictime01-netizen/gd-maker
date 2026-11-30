r"""M5 redesign, step 1c: does a section written as exact rectangles still play the same? (docs/M5_REDESIGN.md §14)

Step 1b showed that the half-block grid loses gameplay (38-47% of sections that need presses kept their number
of presses; bar 90%). Here the same test is repeated with solids merged into rectangles with their real edges
(gdmaker.data.sections.sub_level_rect), everything rounded to a step of 2.5 units, and again with a step of
5 units to see how much rounding the gameplay tolerates.

Same sample, same per-section method and same bar as step 1b (the functions are imported from it).

Usage:  .venv\Scripts\python.exe -I scripts\m5r_step1c.py --shards 8 --per-shard 30 --workers 4
Output: runs\m5r_step1c\<time>\sections.jsonl, summary.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from multiprocessing import Pool
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

STEPS = (2.5, 5.0)


def analyse(task: dict) -> dict:
    from gdmaker import sim
    from gdmaker.data import sections as S
    from gdmaker.ir import LevelIR
    from m5r_step1b import MIN_SECONDS, TAP_MODES, needed, play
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
        for sec in secs:
            if sec.reasons or sec.seconds < MIN_SECONDS or sec.mode not in TAP_MODES:
                continue
            goal = sec.x1 - sec.x0
            row = {"mode": sec.mode, "seconds": round(sec.seconds, 2), "played": False}
            original = S.sub_level(level, sec, settled)
            for spawn in S.spawn_heights(level, sec, settled):
                ok, inputs, b = play(original, spawn, goal, task["time_limit"])
                if not ok:
                    continue
                row.update(played=True, presses=len(needed(original, b, inputs, goal)[0]))
                for step in task["steps"]:
                    name = f"rect_{step:g}"
                    redrawn, counts = S.sub_level_rect(level, sec, settled, quantum=step)
                    ok2, inputs2, b2 = play(redrawn, spawn, goal, task["time_limit"])
                    row[name + "_played"] = ok2
                    row[name + "_presses"] = len(needed(redrawn, b2, inputs2, goal)[0]) if ok2 else None
                    h2, o2 = redrawn.sim_input()
                    b3 = lvl.build_level(h2, o2, triggers=False)
                    b3.spawn_y = spawn
                    row[name + "_same_inputs_survive"] = needed(redrawn, b3, inputs, goal)[1]
                    row[name + "_counts"] = counts
                break
            out["sections"].append(row)
    except Exception as e:  # noqa: BLE001 - one odd level must not stop the measurement; it is counted
        out["error"] = f"{type(e).__name__}: {e}"[:200]
    return out


def summarise(results: list[dict], steps=STEPS) -> dict:
    secs = [s for r in results if "error" not in r for s in r["sections"]]
    played = [s for s in secs if s["played"]]
    with_presses = [s for s in played if s["presses"] >= 1]

    def share(rows, cond):
        return round(sum(1 for s in rows if cond(s)) / len(rows), 3) if rows else None

    out = {"levels": sum(1 for r in results if "error" not in r), "errors": sum(1 for r in results if "error" in r),
           "eligible_tap_sections": len(secs), "played_in_original": len(played), "of_those_needing_presses": len(with_presses)}
    for step in steps:
        n = f"rect_{step:g}"
        both = [s for s in played if s[n + "_played"]]
        tokens = sorted(s[n + "_counts"]["tokens"] for s in played)
        rects = sorted(s[n + "_counts"]["rectangles"] for s in played)
        solids = sum(s[n + "_counts"]["solids"] for s in played)
        out[n] = {
            "redrawn_played": share(played, lambda s: s[n + "_played"]),
            "same_presses": share(played, lambda s: s[n + "_played"] and s[n + "_presses"] == s["presses"]),
            "same_inputs_survive": share(played, lambda s: s[n + "_same_inputs_survive"]),
            "BAR_same_presses_where_original_needs_presses": share(
                with_presses, lambda s: s[n + "_played"] and s[n + "_presses"] == s["presses"]),
            "within_one_press_where_original_needs_presses": share(
                with_presses, lambda s: s[n + "_played"] and abs(s[n + "_presses"] - s["presses"]) <= 1),
            "same_inputs_survive_where_original_needs_presses": share(with_presses, lambda s: s[n + "_same_inputs_survive"]),
            "mean_presses_original_vs_redrawn": [round(sum(s["presses"] for s in both) / max(1, len(both)), 2),
                                                 round(sum(s[n + "_presses"] for s in both) / max(1, len(both)), 2)],
            "tokens_per_section": {"median": tokens[len(tokens) // 2], "p90": tokens[int(0.9 * len(tokens))]} if tokens else None,
            "tokens_per_second": round(sum(tokens) / max(1e-9, sum(s["seconds"] for s in played)), 1),
            "rectangles_per_section_median": rects[len(rects) // 2] if rects else None,
            "solid_objects_per_rectangle": round(solids / max(1, sum(rects)), 1),
        }
    return out


def main() -> int:
    from m5r_step1 import pick
    ap = argparse.ArgumentParser()
    ap.add_argument("--shards", type=int, default=8)
    ap.add_argument("--per-shard", type=int, default=30)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--time-limit", type=float, default=10.0)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--near-s", type=float, default=0.5)
    ap.add_argument("--tolerance", type=float, default=7.5)
    ap.add_argument("--steps", type=float, nargs="+", default=list(STEPS), help="rounding steps to test, in units")
    args = ap.parse_args()
    from gdmaker.manifest import new_run_dir, write_manifest
    files = sorted((ROOT / "data" / "raw" / "yusp48" / "2026_50k_rated").glob("levels-*.jsonl"))
    order = sorted(files, key=lambda p: hashlib.sha256(f"{args.seed}:{p.name}".encode()).hexdigest())[: args.shards]
    t0 = time.perf_counter()
    tasks = [dict(t, time_limit=args.time_limit, near_s=args.near_s, tolerance=args.tolerance, steps=args.steps)
             for t in pick(sorted(order), args.per_shard, args.seed)]
    print(f"{len(tasks)} levels from {len(order)} files, picked in {time.perf_counter() - t0:.0f} s", flush=True)
    out = new_run_dir("m5r_step1c")
    out.mkdir(parents=True, exist_ok=True)
    results = []
    with Pool(args.workers) as pool, open(out / "sections.jsonl", "w", encoding="utf-8") as f:
        for i, res in enumerate(pool.imap_unordered(analyse, tasks), 1):
            results.append(res)
            f.write(json.dumps(res) + "\n")
            if i % 40 == 0:
                print(f"  {i}/{len(tasks)}  {time.perf_counter() - t0:.0f} s", flush=True)
    summary = summarise(results, args.steps)
    summary["seconds"] = round(time.perf_counter() - t0)
    (out / "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    write_manifest(out, "m5r_step1c", config=vars(args), seed=args.seed, inputs=[])
    print(json.dumps(summary, indent=1))
    print("->", out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
