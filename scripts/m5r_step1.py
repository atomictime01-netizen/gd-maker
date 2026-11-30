r"""M5 redesign, step 1: three measurements on rated levels before any model is trained (docs/M5_REDESIGN.md §9).

  (a) What share of the sections of rated, popular levels is eligible, with and without settling moved objects?
  (b) What share of the eligible cube sections can the simulator play, so that a jump list exists?
  (c) Does a level drawn back from its half-block collision grid still play the same? How many tokens does a
      section take?

Sample: ``--per-shard`` levels from each of ``--shards`` files of 2026_50k_rated (chosen by a seeded hash), with
at least 1 star and 10,000 downloads, classic mode.

Per level: cut into sections (gdmaker.data.sections), settle moved objects with gd-levelgen's trigger engine,
judge each section, draw collision maps, then (unless --no-sim) search the original level and the redrawn one
in the simulator and count the *required* presses per section on both.

Bars fixed in the redesign: (a) and (b) together must leave about 20,000 cube sections with a jump list over
the whole rated set; (c) at least 90% of redrawn sections keep the same number of presses.

Usage:  .venv\Scripts\python.exe -I scripts\m5r_step1.py --shards 8 --per-shard 30 --workers 4 --time-limit 45
Output: runs\m5r_step1\<time>\sections.jsonl, summary.json (+ manifest)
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

MIN_STARS, MIN_DOWNLOADS = 1, 10_000
BANDS = {1: "auto", 2: "easy", 3: "normal", 4: "hard", 5: "hard", 6: "harder", 7: "harder", 8: "insane", 9: "insane",
         10: "demon"}


def pick(shards: list[Path], per_shard: int, seed: int) -> list[dict]:
    tasks = []
    for path in shards:
        cands = []
        with open(path, "rb") as f:
            while True:
                offset = f.tell()
                line = f.readline()
                if not line:
                    break
                r = json.loads(line)
                stars = int(r.get("stars") or 0)
                if stars < MIN_STARS or int(r.get("downloads") or 0) < MIN_DOWNLOADS or int(r.get("length") or 0) == 5:
                    continue
                h = hashlib.sha256(f"{seed}:{r['level_id']}".encode()).hexdigest()
                cands.append((h, {"path": str(path), "offset": offset, "level_id": int(r["level_id"]), "stars": stars,
                                  "downloads": int(r["downloads"])}))
        tasks += [t for _, t in sorted(cands, key=lambda c: c[0])[:per_shard]]
    return tasks


def required_presses(level, inputs: list[bool]) -> list[float]:
    """x of every press of ``inputs`` that the level needs: leaving it out kills the player before the next
    press. (The same test as gdmaker.playability.timing_windows, without measuring the windows.)"""
    from gdmaker import playability
    eng = playability._Engine(level, "auto")
    states, xs = [], []
    st = eng.initial()
    for hold in inputs:
        states.append(st)
        xs.append(eng.info(st)[0])
        st = eng.step(st, hold)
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
            out.append(xs[a])
    return out


def analyse(task: dict) -> dict:
    from gdmaker import sim
    from gdmaker.data import sections as S
    from gdmaker.ir import LevelIR
    out = {"level_id": task["level_id"], "stars": task["stars"], "band": BANDS.get(task["stars"], "?"), "sections": []}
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
        out["objects"] = {k: sum(1 for s in settled if s.state == k) for k in ("static", "settled", "absent", "moving")}
        out["dropped_by_simulator"] = built.dynamic_skipped
        rows = []
        for sec in secs:
            row = {"x0": round(sec.x0, 1), "x1": round(sec.x1, 1), "mode": sec.mode, "speed": sec.speed,
                   "seconds": round(sec.seconds, 2), "reasons": sec.reasons, "reasons_static": sec.reasons_static}
            if not sec.reasons and sec.seconds >= 1.0:
                cm = S.collision_map(sec, settled)
                plain, merged = cm.tokens()
                row.update(tokens=plain, tokens_merged=merged, hazards=len(cm.hazards), specials=len(cm.specials),
                           solid_cells=int(cm.solid.sum()), above=cm.above)
            rows.append(row)
        out["sections"] = rows
        if task["time_limit"] > 0:
            t0 = time.perf_counter()
            orig = sim.search(level, time_limit=task["time_limit"])
            redrawn = S.redraw(level, built, settled)
            new = sim.search(redrawn, time_limit=task["time_limit"])
            out["search"] = {"original": [orig.verdict, round(orig.max_x), round(orig.goal_x)],
                             "redrawn": [new.verdict, round(new.max_x), round(new.goal_x)],
                             "seconds": round(time.perf_counter() - t0, 1)}
            need_o, need_r = required_presses(level, orig.inputs), required_presses(redrawn, new.inputs)
            for row in rows:
                row["played"] = row["x1"] <= orig.max_x - 60
                row["played_redrawn"] = row["x1"] <= new.max_x - 60
                row["presses"] = sum(1 for x in need_o if row["x0"] <= x < row["x1"])
                row["presses_redrawn"] = sum(1 for x in need_r if row["x0"] <= x < row["x1"])
    except Exception as e:  # noqa: BLE001 - one odd level must not stop the measurement; it is counted
        out["error"] = f"{type(e).__name__}: {e}"[:200]
    return out


def summarise(results: list[dict], total_rated: int) -> dict:
    secs = [dict(s, band=r["band"]) for r in results if "error" not in r for s in r["sections"] if s["seconds"] >= 1.0]
    n = len(secs)
    levels = sum(1 for r in results if "error" not in r)

    def share(rows, cond) -> float:
        return round(sum(1 for s in rows if cond(s)) / max(1, len(rows)), 3)

    by_mode = Counter(s["mode"] for s in secs)
    why = Counter(w for s in secs for w in s["reasons"])
    why_static = Counter(w for s in secs for w in s["reasons_static"])
    elig = [s for s in secs if not s["reasons"]]
    cube = [s for s in elig if s["mode"] == "cube"]
    out = {
        "levels": levels, "errors": sum(1 for r in results if "error" in r), "sections": n,
        "seconds_of_gameplay": round(sum(s["seconds"] for s in secs)),
        "sections_by_mode": dict(by_mode),
        "a_eligible_share_settled": share(secs, lambda s: not s["reasons"]),
        "a_eligible_share_static_only": share(secs, lambda s: not s["reasons_static"]),
        "a_eligible_by_mode_settled": {m: share([s for s in secs if s["mode"] == m], lambda s: not s["reasons"]) for m in by_mode},
        "a_reasons_settled": dict(why.most_common()), "a_reasons_static_only": dict(why_static.most_common()),
        "a_only_reason_settled": dict(Counter(s["reasons"][0] for s in secs if len(s["reasons"]) == 1).most_common()),
        "a_eligible_seconds_share": round(sum(s["seconds"] for s in elig) / max(1e-9, sum(s["seconds"] for s in secs)), 3),
        "a_eligible_cube_seconds_per_level": round(sum(s["seconds"] for s in cube) / max(1, levels), 1),
        "a_eligible_cube_sections_per_level": round(len(cube) / max(1, levels), 2),
    }
    tok = sorted(s["tokens"] for s in elig if "tokens" in s)
    tokm = sorted(s["tokens_merged"] for s in elig if "tokens_merged" in s)
    if tok:
        dur = sum(s["seconds"] for s in elig if "tokens" in s)
        out["c_tokens_per_section"] = {"median": tok[len(tok) // 2], "p90": tok[int(0.9 * len(tok))],
                                       "median_merged": tokm[len(tokm) // 2], "p90_merged": tokm[int(0.9 * len(tokm))],
                                       "per_second_merged": round(sum(tokm) / dur, 1)}
    if any("played" in s for s in secs):
        simmed = [r for r in results if "search" in r]
        out["b_levels_searched"] = len(simmed)
        out["b_search_verdicts"] = dict(Counter(r["search"]["original"][0] for r in simmed))
        out["b_share_of_level_reached"] = round(sum(min(1.0, r["search"]["original"][1] / max(1, r["search"]["original"][2]))
                                                    for r in simmed) / max(1, len(simmed)), 3)
        c = [s for s in cube if "played" in s]
        out["b_eligible_cube_played_share"] = share(c, lambda s: s["played"])
        out["b_eligible_cube_played_by_band"] = {b: [sum(1 for s in c if s["band"] == b),
                                                      share([s for s in c if s["band"] == b], lambda s: s["played"])]
                                                 for b in sorted({s["band"] for s in c})}
        with_list = [s for s in c if s["played"]]
        per_level = len(with_list) / max(1, len(simmed))
        out["b_cube_sections_with_jump_list_per_level"] = round(per_level, 2)
        out["b_extrapolated_to_rated_set"] = {"rated_popular_levels": total_rated,
                                              "cube_sections_with_jump_list": round(per_level * total_rated)}
        out["b_presses_per_played_cube_section"] = {"median": sorted(s["presses"] for s in with_list)[len(with_list) // 2]
                                                    if with_list else None}
        both = [s for s in elig if s.get("played") and s.get("played_redrawn") and s["mode"] in ("cube", "ball", "robot", "spider", "ufo")]
        out["c_sections_compared"] = len(both)
        out["c_same_presses_share"] = share(both, lambda s: s["presses"] == s["presses_redrawn"])
        out["c_within_one_press_share"] = share(both, lambda s: abs(s["presses"] - s["presses_redrawn"]) <= 1)
        out["c_redrawn_reached_at_least_as_far"] = round(sum(1 for r in simmed if r["search"]["redrawn"][1] >= 0.95 * r["search"]["original"][1])
                                                         / max(1, len(simmed)), 3)
        played_o = [s for s in elig if s.get("played")]
        out["c_played_in_original_also_played_redrawn"] = share(played_o, lambda s: s.get("played_redrawn"))
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--shards", type=int, default=8)
    ap.add_argument("--per-shard", type=int, default=30)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--time-limit", type=float, default=45.0, help="seconds per simulator search; 0 = no simulation")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--near-s", type=float, default=0.75, help="a moved object must be still this long around the player")
    ap.add_argument("--tolerance", type=float, default=0.0, help="units an object may shift and still count as settled")
    ap.add_argument("--rated-popular-levels", type=int, default=0,
                    help="how many levels the full set has after the same filter (for the extrapolation)")
    args = ap.parse_args()
    from gdmaker.manifest import new_run_dir, write_manifest
    files = sorted((ROOT / "data" / "raw" / "yusp48" / "2026_50k_rated").glob("levels-*.jsonl"))
    order = sorted(files, key=lambda p: hashlib.sha256(f"{args.seed}:{p.name}".encode()).hexdigest())[: args.shards]
    t0 = time.perf_counter()
    tasks = [dict(t, time_limit=args.time_limit, near_s=args.near_s, tolerance=args.tolerance)
             for t in pick(sorted(order), args.per_shard, args.seed)]
    print(f"{len(tasks)} levels from {len(order)} files, picked in {time.perf_counter() - t0:.0f} s", flush=True)
    out = new_run_dir("m5r_step1")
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
    write_manifest(out, "m5r_step1", config=vars(args), seed=args.seed, inputs=[])
    print(json.dumps(summary, indent=1))
    print("->", out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
