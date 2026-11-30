r"""Build the M5a pattern library: cut chunks out of real levels, then measure each one in the simulator.

    mine      read the static-gameplay training levels of a dataset (data\processed\<dataset>\train.jsonl.gz),
              keep those 30-300 s long with at least 100 gameplay objects, cut their cube stretches into chunks
              (gdmaker.data.chunks) and count how many levels and creators use each distinct chunk.
              Also measures the shape statistics of real cube stretches on the validation split (the reference
              for the human-likeness measure).
              Also keeps the *runs*: series of consecutive usable chunks of one level, in order, with the
              change of floor height after each and the length of the flat floor that follows (terrain mode).
              -> data\patterns\<name>\chunks.json.gz, runs.json.gz, reference.json
    measure   simulate every distinct chunk alone (gdmaker.generate.patterns.measure) and keep the ones that are
              playable (easy) -> data\patterns\<name>\library.json (+ manifest.json, rejected.json)
    prune     strip from every pattern the object groups that have no gameplay purpose (measured without them:
              same presses, windows and landing; for no-press patterns: same path of the cube), merge patterns
              that become identical -> data\patterns\<name>\library_purpose.json, prune_map.json
    stats     print what is in the library
    margin    re-check the no-press patterns of an existing library with the safety margin
    export-tokens       write the training file for the chunk model (M5b, Kaggle): every chunk as a list of
              integers plus the vocabulary; NO level IDs, creators or counts per level
              -> data\patterns\<name>\kaggle\chunk_tokens.json
    measure-generated   decode the chunks a trained model produced (generated_chunks.json from Kaggle), measure
              each one in the simulator and report the model's pass rate
              -> data\patterns\<name>\kaggle\generated_library.json

Everything under data\ is git-ignored and never redistributed: the library is derived from dataset levels.

Usage:
    .venv\Scripts\python.exe -I scripts\m5_patterns.py mine --dataset v1 --name v1
    .venv\Scripts\python.exe -I scripts\m5_patterns.py measure --name v1 --workers 4
    .venv\Scripts\python.exe -I scripts\m5_patterns.py stats --name v1
"""
from __future__ import annotations

import argparse
import gzip
import json
import random
import sys
import time
from collections import Counter
from multiprocessing import Pool
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

MIN_S, MAX_S, MIN_OBJECTS = 30.0, 300.0, 100      # quality filter (DATASET.md section 12)
MAX_SOURCES = 20


SOURCES = {"static_only": True, "min_stars": 0, "min_downloads": 0}      # set from the command line in main()


def usable(rec: dict) -> bool:
    """Which levels pieces may be cut from.

    Default (library v1): fully static gameplay, any rating. With --min-stars / --min-downloads / --allow-moving
    (library r1, developer 2026-11-26: "verified and popular levels" only): rated and downloaded often enough;
    levels that move some objects are allowed, because pieces with a moved object are rejected one by one in
    the cutter; levels in dual mode or with triggers that change the player or the rules are still left out.
    """
    fl = rec["flags"]
    if SOURCES["static_only"]:
        ok = fl["static_gameplay"]
    else:
        ok = not fl["dual"] and not fl["gameplay_triggers"] and len(rec.get("columns", [])) > 8
    return (ok and rec["stars"] >= SOURCES["min_stars"] and rec.get("downloads", 0) >= SOURCES["min_downloads"]
            and MIN_S <= rec["duration_s"] <= MAX_S and len(rec["objects"]) >= MIN_OBJECTS)


def static_records(path: Path, limit: int | None = None):
    n = 0
    with gzip.open(path, "rt", encoding="utf-8") as f:
        for line in f:
            if SOURCES["static_only"] and '"static_gameplay":true' not in line \
                    and '"static_gameplay": true' not in line:                 # cheap test before parsing
                continue
            rec = json.loads(line)
            if usable(rec):
                yield rec
                n += 1
                if limit and n >= limit:
                    return


def cmd_mine(args) -> int:
    from gdmaker.data.chunks import cube_profile, runs_of_items, sequences_of_record
    from gdmaker.generate.patterns import chunk_id
    src = ROOT / "data" / "processed" / args.dataset
    out = ROOT / "data" / "patterns" / args.name
    out.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    found: dict[tuple, dict] = {}
    why: Counter = Counter()
    levels = total = with_chunks = 0
    runs = []
    for rec in static_records(src / f"{args.split}.jsonl.gz", args.limit):
        levels += 1
        seqs, w = sequences_of_record(rec)
        chunks = [it.chunk for items in seqs for it in items if it.chunk is not None]
        for items in seqs:
            for run in runs_of_items(items):
                runs.append({"level_id": rec["level_id"], "creator": rec["creator"],
                             "speed": next(it.chunk.speed for it in run if it.chunk),
                             "x": next(it.chunk.x for it in run if it.chunk),
                             "items": [[chunk_id(it.chunk.cells) if it.chunk else None, it.rise, it.rest_cols]
                                       for it in run]})
        why.update(w)
        total += len(chunks)
        with_chunks += bool(chunks)
        for c in chunks:
            e = found.setdefault(c.key, {"cells": [list(x) for x in c.cells], "cols": c.cols, "rise": c.rise, "n": 0,
                                         "levels": set(), "creators": set(), "speeds": Counter()})
            e["n"] += 1
            e["levels"].add(rec["level_id"])
            e["creators"].add(rec["creator"])
            e["speeds"][c.speed] += 1
        if levels % 500 == 0:
            print(f"  {levels} levels, {total} chunks, {len(found)} distinct, {time.perf_counter() - t0:.0f} s", flush=True)
    rows = []
    for e in found.values():
        rows.append({"cells": e["cells"], "cols": e["cols"], "rise": e["rise"], "n": e["n"],
                     "n_levels": len(e["levels"]), "n_creators": len(e["creators"]),
                     "sources": sorted(e["levels"])[:MAX_SOURCES], "speeds": dict(e["speeds"])})
    rows.sort(key=lambda r: (-r["n_creators"], -r["n"], len(r["cells"]), r["cells"]))
    info = {"dataset": args.dataset, "split": args.split, "levels": levels, "levels_with_chunks": with_chunks,
            "chunks": total, "distinct": len(rows), "rejected": dict(why),
            "filter": dict(SOURCES, min_s=MIN_S, max_s=MAX_S, min_objects=MIN_OBJECTS),
            "seconds": round(time.perf_counter() - t0, 1)}
    info["runs"] = len(runs)
    info["chunks_in_runs"] = sum(1 for r in runs for it in r["items"] if it[0])
    with gzip.open(out / "chunks.json.gz", "wt", encoding="utf-8") as f:
        json.dump({"info": info, "chunks": rows}, f)
    with gzip.open(out / "runs.json.gz", "wt", encoding="utf-8") as f:
        json.dump({"info": info, "runs": runs}, f)
    print(json.dumps(info, indent=1))

    # reference for the human-likeness measure: real cube stretches of the validation split
    blocks = objects = n_val = 0
    hist = [0] * 10
    for rec in static_records(src / "val.jsonl.gz"):
        p = cube_profile(rec)
        n_val += 1
        blocks += p["blocks"]
        objects += p["objects"]
        hist = [a + b for a, b in zip(hist, p["rows"])]
    ref = {"dataset": args.dataset, "split": "val", "levels": n_val, "blocks": blocks, "objects": objects,
           "objects_per_100_blocks": round(100.0 * objects / max(1, blocks), 2),
           "row_share": [round(h / max(1, sum(hist)), 4) for h in hist]}
    (out / "reference.json").write_text(json.dumps(ref, indent=1), encoding="utf-8")
    print("reference:", json.dumps(ref))
    return 0


def _measure(task: tuple) -> tuple[int, dict]:
    i, cells, speed, band = task
    from gdmaker.generate.patterns import measure
    try:
        return i, measure(tuple(tuple(c) for c in cells), speed, band)
    except Exception as e:  # noqa: BLE001 - one odd chunk must not stop the run; it is recorded as rejected
        return i, {"ok": False, "reason": f"error: {type(e).__name__}: {e}"[:120]}


def cmd_measure(args) -> int:
    from gdmaker import sim
    from gdmaker.generate import patterns
    from gdmaker.manifest import write_manifest
    if not sim.engine_available("cpp") and not args.allow_slow:
        raise SystemExit("The C++ simulator core doesn't load. Rebuild it: "
                         "powershell -ExecutionPolicy Bypass -File scripts\\build_simcore.ps1")
    out = ROOT / "data" / "patterns" / args.name
    with gzip.open(out / "chunks.json.gz", "rt", encoding="utf-8") as f:
        data = json.load(f)
    chunks = [c for c in data["chunks"] if c["n_creators"] >= args.min_creators][: args.limit]
    t0 = time.perf_counter()
    kept, rejected, why = [], [], Counter()
    # --reuse: keep the verdicts of the previous run for chunks measured before (same cells = same ID) and only
    # simulate the new ones. A chunk's physics does not change; its counts and sources are taken from the new file.
    old_ok, old_bad = {}, {}
    if args.reuse and (out / "library.json").exists():
        old_ok = {p["pid"]: p for p in json.loads((out / "library.json").read_text(encoding="utf-8"))["patterns"]}
        old_bad = {patterns.chunk_id(tuple(tuple(c) for c in r["cells"])): r["reason"]
                   for r in json.loads((out / "rejected.json").read_text(encoding="utf-8"))}
    tasks = []
    for i, c in enumerate(chunks):
        pid = patterns.chunk_id(tuple(tuple(x) for x in c["cells"]))
        if pid in old_ok:
            o = old_ok[pid]
            kept.append((i, patterns.pattern_from(c, {"presses": o["presses"], "windows_ms": o["windows_ms"],
                                                      "length": o["length"]})))
        elif pid in old_bad:
            why[old_bad[pid].split(":")[0]] += 1
            rejected.append({"cells": c["cells"], "reason": old_bad[pid]})
        else:
            tasks.append((i, c["cells"], args.speed, args.band))
    print(f"{len(chunks)} chunks: {len(kept)} + {len(rejected)} reused, {len(tasks)} to measure", flush=True)
    with Pool(args.workers) as pool:
        for done, (i, m) in enumerate(pool.imap_unordered(_measure, tasks, chunksize=8), start=1):
            if m["ok"]:
                kept.append((i, patterns.pattern_from(chunks[i], m)))
            else:
                reason = m["reason"].split(":")[0]
                why[reason] += 1
                rejected.append({"cells": chunks[i]["cells"], "reason": m["reason"]})
            if done % 500 == 0:
                print(f"  {done}/{len(tasks)} measured, {len(kept)} kept, {time.perf_counter() - t0:.0f} s", flush=True)
    kept.sort()
    lib = {"schema": patterns.SCHEMA, "name": args.name, "speed": args.speed, "band": args.band,
           "mined": data["info"], "measured": len(chunks), "kept": len(kept), "rejected": dict(why),
           "presses": dict(sorted(Counter(len(p.presses) for _, p in kept).items())),
           "patterns": [patterns.to_dict(p) for _, p in kept]}
    (out / "library.json").write_text(json.dumps(lib), encoding="utf-8")
    (out / "rejected.json").write_text(json.dumps(rejected), encoding="utf-8")
    write_manifest(out, "m5_patterns", config=vars(args) | {"func": None}, inputs=[out / "chunks.json.gz"],
                   extra={"library_patterns": len(kept)})
    print(json.dumps({k: v for k, v in lib.items() if k != "patterns"}, indent=1))
    print(f"done in {time.perf_counter() - t0:.0f} s -> {out / 'library.json'}")
    return 0


def _margin(task: tuple) -> tuple[int, bool]:
    i, cells, speed = task
    from gdmaker.generate.patterns import survives_with_margin
    return i, survives_with_margin(tuple(tuple(c) for c in cells), speed)


def cmd_margin(args) -> int:
    """Re-check the no-press patterns of an existing library with the safety margin (added after the first
    measure run of 2026-11-26; a fresh ``measure`` run applies it by itself)."""
    out = ROOT / "data" / "patterns" / args.name
    lib = json.loads((out / "library.json").read_text(encoding="utf-8"))
    pats = lib["patterns"]
    tasks = [(i, p["cells"], lib["speed"]) for i, p in enumerate(pats) if not p["presses"]]
    with Pool(args.workers) as pool:
        ok = dict(pool.imap_unordered(_margin, tasks, chunksize=16))
    drop = {i for i, good in ok.items() if not good}
    lib["patterns"] = [p for i, p in enumerate(pats) if i not in drop]
    lib["kept"] = len(lib["patterns"])
    lib["rejected"]["no-press chunk without a safety margin"] = (
        lib["rejected"].get("no-press chunk without a safety margin", 0) + len(drop))
    lib["presses"] = dict(sorted(Counter(len(p["presses"]) for p in lib["patterns"]).items()))
    (out / "library.json").write_text(json.dumps(lib), encoding="utf-8")
    print(f"no-press patterns checked: {len(tasks)}, dropped: {len(drop)}, library now {lib['kept']} patterns")
    return 0


def cmd_export_tokens(args) -> int:
    import hashlib

    from gdmaker.generate import chunk_tokens as ct
    from gdmaker.generate.patterns import chunk_id, load_library
    out = ROOT / "data" / "patterns" / args.name
    lib = {p.pid: p for p in load_library(out / "library.json")}
    with gzip.open(out / "chunks.json.gz", "rt", encoding="utf-8") as f:
        chunks = json.load(f)["chunks"]
    rows = []
    for c in chunks:
        cells = tuple(tuple(x) for x in c["cells"])
        pid = chunk_id(cells)
        p = lib.get(pid)
        rows.append((pid, ct.words_of(cells, c["cols"], p is not None, len(p.presses) if p else None), c["n_creators"]))
    vocab = ct.build_vocab([w for _, w, _ in rows], args.min_count)
    train, weights, val, dropped, too_long = [], [], [], 0, 0
    for pid, words, creators in rows:
        ids = ct.encode(words, vocab)
        if ids is None:
            dropped += 1
        elif len(ids) > args.max_len:
            too_long += 1
        elif int(hashlib.sha256(pid.encode()).hexdigest()[:8], 16) % 20 == 0:      # 5% validation, stable
            val.append(ids)
        else:
            train.append(ids)
            weights.append(round(min(creators, 20) ** 0.5, 3))       # common chunks are drawn more often
    meta = {"library": args.name, "chunks": len(rows), "train": len(train), "val": len(val),
            "dropped_rare_value": dropped, "dropped_too_long": too_long, "min_count": args.min_count,
            "max_len": args.max_len, "playable_in_train": sum(1 for s in train if vocab[s[1]] == "OK")}
    (out / "kaggle").mkdir(exist_ok=True)
    path = out / "kaggle" / "chunk_tokens.json"
    path.write_text(json.dumps({"meta": meta, "vocab": vocab, "types": [ct.token_type(w) for w in vocab],
                                "train": train, "weights": weights, "val": val}), encoding="utf-8")
    print(json.dumps(meta, indent=1))
    print(f"-> {path} ({path.stat().st_size / 1e6:.2f} MB)")
    return 0


def _rare_chunks(name: str, min_creators: int = 3) -> list[frozenset]:
    with gzip.open(ROOT / "data" / "patterns" / name / "chunks.json.gz", "rt", encoding="utf-8") as f:
        chunks = json.load(f)["chunks"]
    return [frozenset(tuple(c) for c in ch["cells"]) for ch in chunks if ch["n_creators"] < min_creators]


def _add_similarity(pattern_dicts: list[dict], name: str) -> dict:
    """Mark every generated pattern with its similarity to the nearest one-off real chunk (originality)."""
    from gdmaker.generate.patterns import nearest_rare_similarity
    rare = _rare_chunks(name)
    for d in pattern_dicts:
        d["similarity"] = nearest_rare_similarity(d["cells"], rare)
    sims = sorted(d["similarity"] for d in pattern_dicts)
    return {"median": sims[len(sims) // 2] if sims else None,
            "share_at_most_0.5": round(sum(s <= 0.5 for s in sims) / max(1, len(sims)), 3),
            "share_above_0.8": round(sum(s > 0.8 for s in sims) / max(1, len(sims)), 3)}


def cmd_similarity(args) -> int:
    """Add the similarity field to an existing generated_library.json (no simulation)."""
    path = ROOT / "data" / "patterns" / args.name / "kaggle" / "generated_library.json"
    lib = json.loads(path.read_text(encoding="utf-8"))
    lib["report"]["similarity_to_rare_real_chunks"] = _add_similarity(lib["patterns"], args.name)
    path.write_text(json.dumps(lib), encoding="utf-8")
    print(json.dumps(lib["report"], indent=1))
    return 0


def cmd_measure_generated(args) -> int:
    from gdmaker.generate import chunk_tokens as ct
    from gdmaker.generate import patterns
    out = ROOT / "data" / "patterns" / args.name / "kaggle"
    data = json.loads((out / "generated_chunks.json").read_text(encoding="utf-8"))
    decoded, malformed = {}, 0
    for ids in data["sequences"]:
        d = ct.decode(ids, data["vocab"])
        if d is None or not d["cells"]:
            malformed += 1
        else:
            decoded[d["cells"]] = d
    items = list(decoded.values())
    random.Random(args.seed).shuffle(items)       # the file is ordered by condition: sample across all of them
    items = items[: args.limit]
    tasks = [(i, [list(c) for c in d["cells"]], args.speed, args.band) for i, d in enumerate(items)]
    kept, why, right_presses = [], Counter(), 0
    t0 = time.perf_counter()
    with Pool(args.workers) as pool:
        for i, m in pool.imap_unordered(_measure, tasks, chunksize=8):
            if not m["ok"]:
                why[m["reason"].split(":")[0]] += 1
                continue
            d = items[i]
            right_presses += len(m["presses"]) == d["presses"]
            width = int(max(c[1] for c in d["cells"]) // 30) + 1
            kept.append(patterns.to_dict(patterns.pattern_from(
                {"cells": [list(c) for c in d["cells"]], "cols": width, "rise": 0.0, "n_levels": 0, "n_creators": 0}, m)))
    report = {"sequences": len(data["sequences"]), "malformed": malformed, "distinct_chunks": len(decoded),
              "measured": len(tasks), "playable_easy": len(kept),
              "pass_rate": round(len(kept) / max(1, len(tasks)), 3),
              "asked_presses_matched": round(right_presses / max(1, len(kept)), 3), "rejected": dict(why),
              "seconds": round(time.perf_counter() - t0)}
    report["similarity_to_rare_real_chunks"] = _add_similarity(kept, args.name)
    (out / "generated_library.json").write_text(json.dumps(
        {"schema": patterns.SCHEMA, "name": args.name + "-generated", "speed": args.speed, "band": args.band,
         "report": report, "patterns": kept}), encoding="utf-8")
    print(json.dumps(report, indent=1))
    return 0


def _prune(task: tuple) -> tuple[int, list, dict | None, int]:
    i, cells, speed, band = task
    from gdmaker.generate.patterns import prune
    try:
        rest, m, removed = prune(tuple(tuple(c) for c in cells), speed, band)
        return i, [list(c) for c in rest], m, removed
    except Exception as e:  # noqa: BLE001 - one odd chunk must not stop the run
        return i, cells, {"ok": False, "reason": f"error: {type(e).__name__}: {e}"[:120]}, 0


def cmd_prune(args) -> int:
    from gdmaker.generate import patterns
    out = ROOT / "data" / "patterns" / args.name
    lib = json.loads((out / "library.json").read_text(encoding="utf-8"))
    press = lib["patterns"]                    # all of them: no-press chunks are judged by the cube's path
    tasks = [(i, p["cells"], lib["speed"], lib["band"]) for i, p in enumerate(press)]
    t0 = time.perf_counter()
    merged: dict[str, dict] = {}
    changed = groups_removed = lost = vanished = 0
    raw_to_pruned: dict[str, str] = {}         # raw chunk ID -> ID after pruning ("" = nothing left: flat floor)
    with Pool(args.workers) as pool:
        for done, (i, cells, m, removed) in enumerate(pool.imap_unordered(_prune, tasks, chunksize=8), start=1):
            src = press[i]
            if not m or not m.get("ok"):
                lost += 1
                continue
            changed += removed > 0
            groups_removed += removed
            if not cells:
                vanished += 1
                raw_to_pruned[src["pid"]] = ""
                continue
            xs = [c[1] for c in cells]
            p = patterns.to_dict(patterns.pattern_from(
                {"cells": cells, "cols": int((max(xs) - min(xs)) // 30) + 1, "rise": src["rise"],
                 "n_levels": src["n_levels"], "n_creators": src["n_creators"], "sources": src["sources"]}, m))
            raw_to_pruned[src["pid"]] = p["pid"]
            old = merged.get(p["pid"])
            if old is None or p["n_creators"] > old["n_creators"]:
                if old is not None:                    # two chunks became the same: keep the better-known one
                    p["sources"] = sorted(set(p["sources"]) | set(old["sources"]))[:MAX_SOURCES]
                merged[p["pid"]] = p
            if done % 300 == 0:
                print(f"  {done}/{len(tasks)}, {time.perf_counter() - t0:.0f} s", flush=True)
    pats = sorted(merged.values(), key=lambda p: (-p["n_creators"], -p["n_levels"], len(p["cells"]), p["cells"]))
    info = {"from": "library.json", "patterns_in": len(press), "patterns_with_groups_removed": changed,
            "groups_removed": groups_removed, "no_longer_measurable": lost,
            "nothing_left_flat_floor": vanished, "patterns_out": len(pats),
            "press_patterns_out": sum(1 for p in pats if p["presses"]),
            "no_press_patterns_out": sum(1 for p in pats if not p["presses"]),
            "seconds": round(time.perf_counter() - t0)}
    new = {k: v for k, v in lib.items() if k != "patterns"} | {"name": args.name + "-purpose", "purpose": info,
                                                               "kept": len(pats), "patterns": pats}
    new["presses"] = dict(sorted(Counter(len(p["presses"]) for p in pats).items()))
    (out / "library_purpose.json").write_text(json.dumps(new), encoding="utf-8")
    (out / "prune_map.json").write_text(json.dumps(raw_to_pruned), encoding="utf-8")
    print(json.dumps(info, indent=1))
    return 0


def cmd_stats(args) -> int:
    from gdmaker.generate import patterns
    path = ROOT / "data" / "patterns" / args.name / "library.json"
    lib = patterns.load_library(path)
    info = patterns.library_info(path)
    print(json.dumps(info, indent=1))
    print("patterns:", len(lib))
    for label, f in (("presses", lambda p: len(p.presses)), ("columns", lambda p: p.cols),
                     ("objects", lambda p: min(len(p.cells), 15)), ("creators", lambda p: min(p.n_creators, 5))):
        print(f"  by {label}:", dict(sorted(Counter(f(p) for p in lib).items())))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("mine")
    m.add_argument("--dataset", default="v1")
    m.add_argument("--name", default="v1")
    m.add_argument("--split", default="train")
    m.add_argument("--limit", type=int, default=None)
    m.add_argument("--min-stars", type=int, default=0, help="1 = rated levels only")
    m.add_argument("--min-downloads", type=int, default=0)
    m.add_argument("--allow-moving", action="store_true",
                   help="also use levels that move some objects (needs a dataset built with the 'moved' column)")
    m.set_defaults(func=cmd_mine)
    c = sub.add_parser("measure")
    c.add_argument("--name", default="v1")
    c.add_argument("--speed", default="1x")
    c.add_argument("--band", default="easy")
    c.add_argument("--workers", type=int, default=4)
    c.add_argument("--min-creators", type=int, default=1)
    c.add_argument("--limit", type=int, default=None)
    c.add_argument("--allow-slow", action="store_true")
    c.add_argument("--reuse", action="store_true", help="keep earlier verdicts; only simulate chunks not seen before")
    c.set_defaults(func=cmd_measure)
    g = sub.add_parser("margin")
    g.add_argument("--name", default="v1")
    g.add_argument("--workers", type=int, default=4)
    g.set_defaults(func=cmd_margin)
    e = sub.add_parser("export-tokens")
    e.add_argument("--name", default="v1")
    e.add_argument("--min-count", type=int, default=3)
    e.add_argument("--max-len", type=int, default=128)
    e.set_defaults(func=cmd_export_tokens)
    mg = sub.add_parser("measure-generated")
    mg.add_argument("--name", default="v1")
    mg.add_argument("--speed", default="1x")
    mg.add_argument("--band", default="easy")
    mg.add_argument("--workers", type=int, default=4)
    mg.add_argument("--limit", type=int, default=None)
    mg.add_argument("--seed", type=int, default=0)
    mg.set_defaults(func=cmd_measure_generated)
    sm = sub.add_parser("similarity")
    sm.add_argument("--name", default="v1")
    sm.set_defaults(func=cmd_similarity)
    pr = sub.add_parser("prune")
    pr.add_argument("--name", default="v1")
    pr.add_argument("--workers", type=int, default=4)
    pr.set_defaults(func=cmd_prune)
    s = sub.add_parser("stats")
    s.add_argument("--name", default="v1")
    s.set_defaults(func=cmd_stats)
    args = ap.parse_args()
    if args.cmd == "mine":
        SOURCES.update(static_only=not args.allow_moving, min_stars=args.min_stars, min_downloads=args.min_downloads)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
