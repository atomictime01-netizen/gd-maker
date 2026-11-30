r"""Build the section dataset for the learned generator (M5 redesign, step 3; docs/M5_REDESIGN.md §16).

For every rated, popular level (at least 1 star and 10,000 downloads, no platformer levels):

1. cut it into sections (one mode, speed, size and gravity; at most 8 s) and judge each one
   (gdmaker.data.sections: dual, rule-changing triggers, slopes, objects the simulator cannot follow, objects
   still moving while the player is near);
2. for every eligible section store its **layout**: solids merged into rectangles on a 0.5-unit grid, hazards,
   pads, orbs and portals as objects (sections.section_layout);
3. for eligible sections in a tap mode (cube, ball, robot, spider, UFO) of at least 1 s, play the layout in the
   simulator from a few likely entry heights. If it can be played, store the **jump list**: where a comfortable
   player presses, how long, and how much timing error each press tolerates (playability.comfortable).

The jump list is measured on the stored layout itself, not on the original objects, so it is exactly true for
what the model will be trained to write. [VERIFIED step 1c: 90.7% of sections that need presses keep their
number of presses when drawn this way.]

Sources: data\raw\yusp48\2026_50k_rated\*.jsonl first, then the rated levels of the 2024_300k files on disk.
Selection uses the metadata-only files (fast); a level ID is taken once.
Splits: by creator, same rule as build_dataset.py (a copy goes with its original's creator when known).

Output (data\sections\<name>\, git-ignored; never redistributed):
  part-<subset>-<shard>.jsonl.gz   one level per line; a finished part is skipped on the next run (resumable)
  manifest.json, stats.json        written when every part is done (or with --stats)

Usage:  .venv\Scripts\python.exe -I scripts\build_sections.py --name s1 --workers 4            # about a day
        .venv\Scripts\python.exe -I scripts\build_sections.py --name s1 --stats                # numbers so far
        .venv\Scripts\python.exe -I scripts\build_sections.py --name ref --ids 6508283 4454123 # chosen levels
        .venv\Scripts\python.exe -I scripts\build_sections.py --name ref --files <level.txt> ...   # level files
"""
from __future__ import annotations

import argparse
import gzip
import json
import sys
import time
from collections import Counter
from multiprocessing import Pool
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

RAW = ROOT / "data" / "raw" / "yusp48"
SUBSETS = ("2026_50k_rated", "2024_300k")
SCHEMA = "gdmaker.sections/1"
TAP_MODES = ("cube", "ball", "robot", "spider", "ufo")
MIN_SIM_SECONDS = 1.0
REST_SEARCH_S = 1.5           # a section may end up to this much early, where the player stands on something
BANDS = {1: "auto", 2: "easy", 3: "normal", 4: "hard", 5: "hard", 6: "harder", 7: "harder", 8: "insane", 9: "insane",
         10: "demon"}


def play_layout(sub, spawn: float, goal: float, time_limit: float):
    """Search one section from a given entry height. Returns ("pass" | "fail" | "unknown", inputs, built level).
    "unknown" = the search ran out of time, which says nothing about the section (CLAUDE.md)."""
    from gdmaker import sim
    _collide, fast, lvl, _search = sim._gdgen()
    header, objects = sub.sim_input()
    built = lvl.build_level(header, objects, triggers=False)
    built.spawn_y = spawn
    simulator = fast.FastSimulator(built)
    max_ticks = int(goal / (0.7 * 5.98 * 0.25)) + 240
    t0 = time.perf_counter()
    res = simulator.find_path(goal_x=goal, max_ticks=max_ticks, input_period=1, max_frontier=4000,
                              time_limit=time_limit, bucket=True)
    if res.passed:
        return "pass", list(res.inputs), built
    return ("unknown" if time.perf_counter() - t0 >= 0.95 * time_limit else "fail"), [], built


def analyse_level(text: str, meta: dict, time_limit: float, near_s: float, tolerance: float) -> dict:
    """Everything this dataset stores about one level. ``text``: raw or compressed level string."""
    from gdmaker import playability, sim
    from gdmaker.data import sections as S
    from gdmaker.ir import LevelIR, taxonomy
    out = dict(meta, schema=SCHEMA, sections=[])
    level = LevelIR.from_text(text)
    _collide, _fast, lvl, _search = sim._gdgen()
    from gdgen.sim.triggers import x_step
    header, objects = level.sim_input()
    built = lvl.build_level(header, objects)
    timeline = built.engine.timeline(S.speed_log_of(level, built, x_step))
    settled = S.settle(built, timeline, near_s, tolerance)
    secs = S.cut_sections(level)
    S.judge_sections(level, secs, built, settled, lvl.dynamic_groups(objects, lvl.APPROX_TRIGGER_IDS))
    fix = {"fix_gravity_bug": level.settings.fix_gravity_bug, "fix_radius_collision": level.settings.fix_radius_collision}
    out["settings"] = fix
    exit_y = None                                    # (x, world height) where the last played section was left
    for idx, sec in enumerate(secs):
        row = {"i": idx, "mode": sec.mode, "speed": sec.speed, "mini": sec.mini, "upside_down": sec.upside_down,
               "x0": round(sec.x0, 1), "length": round(sec.x1 - sec.x0, 1), "seconds": round(sec.seconds, 3),
               "reasons": sec.reasons}
        out["sections"].append(row)
        if sec.reasons:
            continue
        layout = S.section_layout(level, sec, settled)
        row.update(layout)
        if sec.mode not in TAP_MODES or sec.seconds < MIN_SIM_SECONDS:
            continue
        goal = sec.x1 - sec.x0
        sub = S.layout_level(layout, sec.mode, sec.speed, sec.mini, sec.upside_down, **fix)
        row["sim"] = "fail"
        # Entry heights to try: where the player left the section before (when that one was played and ends
        # where this one starts), then the guesses of spawn_heights.
        heights = ([exit_y[1]] if exit_y and abs(exit_y[0] - sec.x0) < 1.0 else []) + S.spawn_heights(level, sec, settled)
        heights = list({round(h): h for h in reversed(heights)}.values())[::-1]      # each height once, order kept
        for rank, spawn in enumerate(heights):
            verdict, inputs, b = play_layout(sub, spawn, goal, time_limit)
            if verdict == "unknown":
                row["sim"] = "unknown"
            if verdict != "pass":
                continue
            row.update(sim="pass", spawn_y=round(spawn, 1), spawn_rank=rank)
            # UFO taps have no window worth the name (CLAUDE.md): its presses are stored as the search made them.
            res = playability.comfortable(sub, inputs, goal_x=goal, built=b) if sec.mode != "ufo" else None
            if res is None:
                rep, row["retimed"] = playability.timing_windows(sub, inputs, goal_x=goal, built=b), False
            else:
                rep, row["retimed"] = res[1], True
            row["presses"] = [[round(p.x, 1), p.end_tick - p.start_tick, round(p.window_ms), p.early_ticks, p.late_ticks]
                              for p in rep.presses if p.mode == sec.mode and (p.required or sec.mode == "ufo")]
            # Where does the player leave? If the stretch goes on in the next section, end this one at the
            # last moment the player stands on something: the next section then starts from a state that is
            # known exactly (standing, at that height) instead of a guess in mid-air.
            eng = playability._Engine(sub, "auto", built=b)
            st, rest, per_s = eng.initial(), None, taxonomy.UNITS_PER_SECOND[sec.speed]
            for hold in (res[0] if res is not None and res[2] else inputs):
                x = eng.info(st)[0]
                if x >= goal:
                    break
                if x >= max(MIN_SIM_SECONDS * per_s, goal - REST_SEARCH_S * per_s) and eng.on_ground(st):
                    rest = (x, float(eng.s.view(st)["y"]))
                st = eng.step(st, hold)
            if eng.info(st)[1]:
                break
            exit_y = (sec.x1, float(eng.s.view(st)["y"]))
            nxt = secs[idx + 1] if idx + 1 < len(secs) else None
            if (rest and rest[0] < goal - 1.0 and nxt is not None and not nxt.reasons and abs(nxt.x0 - sec.x1) < 0.01
                    and (nxt.mode, nxt.speed, nxt.mini, nxt.upside_down) == (sec.mode, sec.speed, sec.mini, sec.upside_down)):
                sec.x1 = nxt.x0 = sec.x0 + round(rest[0] * 2) / 2
                row.update(S.section_layout(level, sec, settled), length=round(sec.x1 - sec.x0, 1),
                           seconds=round(sec.seconds, 3), cut_at_rest=True)
                row["presses"] = [p for p in row["presses"] if p[0] < sec.x1 - sec.x0]
                exit_y = (sec.x1, rest[1])
            row["exit_y"] = round(exit_y[1], 1)
            break
        if row["sim"] != "pass":
            row["heights"] = [round(h, 1) for h in heights]      # so that a later pass can try again, longer
    return out


def work(task: dict) -> dict:
    meta = task["meta"]
    try:
        if "file" in task:
            text = Path(task["file"]).read_text(encoding="utf-8").strip()
        else:
            with open(task["path"], "rb") as fh:
                fh.seek(task["offset"])
                text = json.loads(fh.readline())["level_string"]
        t0 = time.perf_counter()
        out = analyse_level(text, meta, task["time_limit"], task["near_s"], task["tolerance"])
        out["build_s"] = round(time.perf_counter() - t0, 1)
        return out
    except Exception as e:  # noqa: BLE001 - one odd level must not stop a day-long build; it is counted
        return dict(meta, schema=SCHEMA, error=f"{type(e).__name__}: {e}"[:200])


# ---- which levels -----------------------------------------------------------------------------------------------

def load_meta(min_stars: int, min_downloads: int) -> dict[int, dict]:
    """Selected levels from the metadata-only files: {level id: labels}. The rated subset wins a repeated ID."""
    from build_dataset import split_of
    rows: dict[int, dict] = {}
    creator: dict[int, str] = {}
    for subset in SUBSETS:
        path = RAW / f"{subset}_nodata" / f"{subset}_nodata.jsonl"
        with open(path, encoding="utf-8") as f:
            for line in f:
                r = json.loads(line)
                lid = int(r["level_id"])
                creator.setdefault(lid, str(r["player_id"]))
                stars, downloads = int(r.get("stars") or 0), int(r.get("downloads") or 0)
                if lid in rows or stars < min_stars or downloads < min_downloads or int(r.get("length") or 0) == 5:
                    continue
                rows[lid] = {"level_id": lid, "stars": stars, "band": BANDS.get(stars, "demon"), "downloads": downloads,
                             "likes": int(r.get("likes") or 0), "featured": int(r.get("feature_score") or 0) > 0,
                             "epic": int(r.get("epic") or 0), "game_version": int(r.get("game_version") or 0),
                             "creator": str(r["player_id"]), "copied_id": int(r.get("copied_id") or 0), "subset": subset}
    for lid, m in rows.items():
        original = m["copied_id"]
        m["split"] = split_of(creator.get(original, m["creator"]) if original and original != lid else m["creator"])
    return rows


def offsets(path: Path) -> dict[int, int]:
    """{level id: byte offset of its line}. Reads only the start of each line (level strings are megabytes)."""
    out, key = {}, b'"level_id":'
    with open(path, "rb") as f:
        while True:
            off = f.tell()
            line = f.readline()
            if not line:
                break
            head = line[:400]
            j = head.find(key)
            if j >= 0:
                out[int(head[j + len(key):].split(b",")[0].strip(b' "'))] = off
    return out


def summarise(levels: list[dict]) -> dict:
    ok = [r for r in levels if "error" not in r]
    secs = [dict(s, band=r["band"]) for r in ok for s in r["sections"]]
    elig = [s for s in secs if not s["reasons"]]
    tried = [s for s in elig if "sim" in s]
    played = [s for s in tried if s["sim"] == "pass"]
    with_presses = [s for s in played if s["presses"]]
    cube = [s for s in with_presses if s["mode"] == "cube"]
    windows = sorted(p[2] for s in cube for p in s["presses"])

    def pct(v, q):
        return v[min(len(v) - 1, int(q * len(v)))] if v else None

    return {
        "levels": len(ok), "errors": len(levels) - len(ok), "sections": len(secs), "eligible": len(elig),
        "why_not": dict(Counter(r for s in secs for r in s["reasons"]).most_common()),
        "eligible_by_mode": dict(Counter(s["mode"] for s in elig)),
        "simulated": len(tried), "sim_verdicts": dict(Counter(s["sim"] for s in tried)),
        "played_by_mode": dict(Counter(s["mode"] for s in played)),
        "with_presses_by_mode": dict(Counter(s["mode"] for s in with_presses)),
        "cube_with_presses": {"sections": len(cube), "hours": round(sum(s["seconds"] for s in cube) / 3600, 2),
                              "by_band": dict(Counter(s["band"] for s in cube)),
                              "presses": len(windows),
                              "window_ms": {"p1": pct(windows, 0.01), "p5": pct(windows, 0.05), "p25": pct(windows, 0.25),
                                            "median": pct(windows, 0.5)},
                              "not_retimed": sum(1 for s in cube if not s.get("retimed", True))},
        "build_core_seconds": round(sum(r.get("build_s", 0) for r in ok)),
    }


def read_parts(out_dir: Path) -> list[dict]:
    rows = []
    for p in sorted(out_dir.glob("part-*.jsonl.gz")):
        with gzip.open(p, "rt", encoding="utf-8") as f:
            for line in f:
                r = json.loads(line)
                for s in r.get("sections", []):               # the layouts are not needed for the numbers
                    s.pop("rects", None)
                    s.pop("objects", None)
                rows.append(r)
    return rows


def retry_errors(out_dir: Path, meta: dict[int, dict], common: dict, workers: int, finish) -> int:
    """Redo the levels whose record in a finished part is an error, and rewrite those parts.

    A record with an error is not a verdict on the level: on 2026-11-26 the PC ran out of memory for a few
    minutes and 134 levels in a row ended as MemoryError. Run this when the build itself is not running.
    """
    with Pool(workers) as pool:
        for part in sorted(out_dir.glob("part-*.jsonl.gz")):
            with gzip.open(part, "rt", encoding="utf-8") as f:
                rows = [json.loads(line) for line in f]
            bad = {int(r["level_id"]) for r in rows if "error" in r and str(r["level_id"]).isdigit()}
            subset = next((s for s in SUBSETS if part.name.startswith(f"part-{s}-")), None)
            if not bad or subset is None:
                continue
            shard = RAW / subset / (part.name[len(f"part-{subset}-"):-len(".jsonl.gz")] + ".jsonl")
            where = offsets(shard)
            tasks = [dict(common, path=str(shard), offset=where[lid], meta=meta[lid])
                     for lid in sorted(bad) if lid in where and lid in meta]
            redone = {int(r["level_id"]): r for r in pool.imap_unordered(work, tasks)}
            still = sum(1 for r in redone.values() if "error" in r)
            tmp = part.with_name(part.name + ".retry.tmp")
            with gzip.open(tmp, "wt", encoding="utf-8") as f:
                for r in rows:
                    r = redone.get(int(r["level_id"]), r) if "error" in r and str(r["level_id"]).isdigit() else r
                    f.write(json.dumps(r, separators=(",", ":")) + "\n")
            tmp.replace(part)
            print(f"{part.name}: {len(tasks)} levels redone, {still} still an error", flush=True)
    finish()
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", default="s1")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--time-limit", type=float, default=3.0, help="seconds per section search (wall clock)")
    ap.add_argument("--near-s", type=float, default=0.5)
    ap.add_argument("--tolerance", type=float, default=7.5)
    ap.add_argument("--min-stars", type=int, default=1)
    ap.add_argument("--min-downloads", type=int, default=10000)
    ap.add_argument("--only-shards", nargs="+", default=None, help="shard file names to do (default: all on disk)")
    ap.add_argument("--ids", type=int, nargs="+", default=None, help="only these level IDs (any stars or downloads)")
    ap.add_argument("--files", type=Path, nargs="+", default=None, help="level files (raw or compressed level string)")
    ap.add_argument("--stats", action="store_true", help="only write stats.json from the parts that exist")
    ap.add_argument("--retry-errors", action="store_true",
                    help="redo the levels that ended in an error in finished parts (e.g. the PC ran out of memory)")
    args = ap.parse_args()
    from gdmaker import sim
    from gdmaker.manifest import write_manifest
    out_dir = ROOT / "data" / "sections" / args.name
    out_dir.mkdir(parents=True, exist_ok=True)
    common = {"time_limit": args.time_limit, "near_s": args.near_s, "tolerance": args.tolerance}

    def finish() -> None:
        stats = summarise(read_parts(out_dir))
        (out_dir / "stats.json").write_text(json.dumps(stats, indent=1), encoding="utf-8")
        write_manifest(out_dir, "build_sections", config={k: (v if not isinstance(v, list) else [str(x) for x in v])
                                                          for k, v in vars(args).items()}, inputs=[])
        print(json.dumps(stats, indent=1))

    if args.stats:
        finish()
        return 0
    if not sim._gdgen()[1].available():
        raise SystemExit("the C++ simulator core is not loaded; run scripts\\build_simcore.ps1 first (CLAUDE.md)")
    t0 = time.perf_counter()
    jobs: list[tuple[str, list[dict]]] = []
    if args.files:
        jobs.append(("part-files", [dict(common, file=str(p), meta={
            "level_id": p.stem, "stars": 0, "band": "official", "downloads": 0, "likes": 0, "featured": False,
            "epic": 0, "game_version": 0, "creator": "file", "copied_id": 0, "subset": "file", "split": "reference"})
            for p in args.files]))
    else:
        meta = load_meta(0 if args.ids else args.min_stars, 0 if args.ids else args.min_downloads)
        if args.ids:
            meta = {i: meta[i] for i in args.ids if i in meta}
        print(f"{len(meta)} levels selected from the metadata, {time.perf_counter() - t0:.0f} s", flush=True)
        if args.retry_errors:
            return retry_errors(out_dir, meta, common, args.workers, finish)
        chosen: list[dict] = []
        for subset in SUBSETS:
            for path in sorted((RAW / subset).glob("levels-*.jsonl")):
                if args.only_shards and path.name not in args.only_shards:
                    continue
                part = f"part-{subset}-{path.stem}"
                if not args.ids and (out_dir / f"{part}.jsonl.gz").exists():
                    continue                                      # done in an earlier run
                tasks = [dict(common, path=str(path), offset=off, meta=meta[lid])
                         for lid, off in offsets(path).items() if lid in meta and meta[lid]["subset"] == subset]
                if args.ids:
                    chosen += tasks
                else:
                    jobs.append((part, tasks))
        if args.ids:
            jobs.append(("part-chosen", chosen))
    with Pool(args.workers) as pool:
        for part, tasks in jobs:
            t1 = time.perf_counter()
            tmp = out_dir / f"{part}.tmp"
            n = errors = 0
            with gzip.open(tmp, "wt", encoding="utf-8") as f:
                for res in pool.imap_unordered(work, tasks):
                    f.write(json.dumps(res, separators=(",", ":")) + "\n")
                    n += 1
                    errors += "error" in res
            tmp.replace(out_dir / f"{part}.jsonl.gz")
            print(f"{part}: {n} levels ({errors} errors) in {time.perf_counter() - t1:.0f} s; "
                  f"total {(time.perf_counter() - t0) / 3600:.2f} h", flush=True)
    finish()
    print("->", out_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
