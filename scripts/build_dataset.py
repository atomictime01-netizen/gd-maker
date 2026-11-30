r"""Build the gameplay training dataset from the downloaded yusp48 shards (M4, level side).

Sources (both subsets, whatever shards are on disk): data\raw\yusp48\2026_50k_rated\levels-*.jsonl (rated)
and data\raw\yusp48\2024_300k\levels-*.jsonl (mostly unrated, older, far more static gameplay; band "unrated"
when stars = 0). The subsets overlap: a level ID is taken once, from the rated subset first.

For every non-platformer level:
  decode -> LevelIR -> flags (gdmaker.data.filters) -> gameplay-only record (gdmaker.data.extract)
plus labels from the metadata (stars, band, game version, song ID, creator) and cheap measured ones
(duration, objects per category per second, mode share).

Splits: by **creator** (player_id), so one creator's levels (often near-duplicates or series) never straddle
train/validation/test; a copy (copied_id) goes with its original's creator when the original is in the data.
The split of a creator is a hash of the ID, so it is stable across rebuilds (90 / 5 / 5).
Exact duplicates (same gameplay objects) are dropped, keeping the lowest level ID.

Output (data\processed\<name>\, git-ignored; never redistributed):
  train.jsonl.gz, val.jsonl.gz, test.jsonl.gz   one level per line
  dev.jsonl.gz                                  the first 200 static-gameplay training levels
  stats.json                                    the numbers for docs/DATASET.md
  manifest.json                                 inputs with sha256, config, code commit

Usage:  .venv\Scripts\python.exe -I scripts\build_dataset.py [--name v0] [--workers 5] [--limit N]
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import sys
import time
from collections import Counter
from multiprocessing import Pool
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

BANDS = {0: "unrated", 1: "auto", 2: "easy", 3: "normal", 4: "hard", 5: "hard", 6: "harder", 7: "harder", 8: "insane",
         9: "insane", 10: "demon"}
SPLITS = (("train", 90), ("val", 5), ("test", 5))


def split_of(group: str) -> str:
    h = int(hashlib.sha256(group.encode()).hexdigest()[:8], 16) % 100
    acc = 0
    for name, share in SPLITS:
        acc += share
        if h < acc:
            return name
    return "train"


def process(task: dict) -> dict:
    from gdmaker import metrics
    from gdmaker.data.extract import gameplay_record
    from gdmaker.data.filters import level_flags
    from gdmaker.ir import LevelIR
    meta = task["meta"]
    try:
        # The level text is read here, in the worker, from its place in the shard file: holding every level
        # string in the parent process needed more memory than the dev PC has once all 39 rated shards were used.
        with open(task["path"], "rb") as fh:
            fh.seek(task["offset"])
            level = LevelIR.from_text(json.loads(fh.readline())["level_string"])
        rec = gameplay_record(level)
        flags = level_flags(level)
        segs = metrics.segments(level)
    except Exception as e:  # noqa: BLE001
        return {"level_id": meta["level_id"], "error": repr(e)[:200]}
    end = level.length_x or 1.0
    mode_len: dict[str, float] = {}
    for i, s in enumerate(segs):
        x0, x1 = max(0.0, s.x0), (segs[i + 1].x0 if i + 1 < len(segs) else end)
        if x1 > x0:
            mode_len[s.mode] = mode_len.get(s.mode, 0.0) + x1 - x0
    dur = rec["duration_s"] or 1.0
    rec.update(meta)
    rec["flags"] = flags.to_dict()
    rec["labels"] = {
        "mode_share": {m: round(v / end, 3) for m, v in mode_len.items()},
        "mode_changes": sum(1 for a, b in zip(segs, segs[1:]) if a.mode != b.mode),
        "per_s": {k: round(v / dur, 3) for k, v in rec["counts"].items()},
        "total_objects": len(level.objects),
    }
    rec["gameplay_hash"] = hashlib.sha256(json.dumps(
        [[r[1], r[2], r[3], r[5], r[6]] for r in rec["objects"]]).encode()).hexdigest()[:20]
    return rec


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", default="v0")
    ap.add_argument("--workers", type=int, default=5)
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--dev-size", type=int, default=200)
    ap.add_argument("--subsets", nargs="+", default=["2026_50k_rated", "2024_300k"])
    ap.add_argument("--min-stars", type=int, default=0, help="1 = rated levels only")
    ap.add_argument("--only-shards", nargs="+", default=None, help="file names to use (default: all on disk)")
    args = ap.parse_args()
    from gdmaker.manifest import write_manifest
    raw = ROOT / "data" / "raw" / "yusp48"
    shards = [p for sub in args.subsets for p in sorted((raw / sub).glob("levels-*.jsonl"))
              if not args.only_shards or p.name in args.only_shards]
    out = ROOT / "data" / "processed" / args.name
    out.mkdir(parents=True, exist_ok=True)

    tasks, creator_of = [], {}
    skipped = Counter()
    seen_ids: set[int] = set()
    for path in shards:
        subset = path.parent.name
        with open(path, "rb") as f:
            while True:
                offset = f.tell()
                line = f.readline()
                if not line:
                    break
                r = json.loads(line)
                stars, length = int(r.get("stars") or 0), int(r.get("length") or 0)
                if length == 5:
                    skipped["platformer"] += 1
                    continue
                if stars not in BANDS:
                    skipped["bad_stars"] += 1
                    continue
                if stars < args.min_stars:
                    skipped["unrated"] += 1
                    continue
                if int(r["level_id"]) in seen_ids:
                    skipped["duplicate_level_id"] += 1
                    continue
                seen_ids.add(int(r["level_id"]))
                meta = {"level_id": int(r["level_id"]), "stars": stars, "band": BANDS[stars],
                        "game_version": int(r.get("game_version") or 0), "length": length,
                        "creator": str(r.get("player_id") or ""), "copied_id": int(r.get("copied_id") or 0),
                        "custom_song_id": int(r.get("custom_song_id") or 0),
                        "official_song": int(r.get("official_song") or 0), "shard": path.name, "subset": subset,
                        # popularity, for "rated and popular levels only" (developer, 2026-11-26)
                        "downloads": int(r.get("downloads") or 0), "likes": int(r.get("likes") or 0),
                        "featured": int(r.get("feature_score") or 0) > 0, "epic": int(r.get("epic") or 0)}
                creator_of[meta["level_id"]] = meta["creator"]
                tasks.append({"meta": meta, "path": str(path), "offset": offset})
                if args.limit and len(tasks) >= args.limit:
                    break
        if args.limit and len(tasks) >= args.limit:
            break
    print(f"{len(tasks)} levels to process from {len(shards)} shards; skipped {dict(skipped)}", flush=True)

    files = {name: gzip.open(out / f"{name}.jsonl.gz", "wt", encoding="utf-8") for name, _ in SPLITS}
    dev = gzip.open(out / "dev.jsonl.gz", "wt", encoding="utf-8")
    stats = Counter()
    by_split, by_band, reasons = Counter(), Counter(), Counter()
    by_subset, static_by_subset = Counter(), Counter()
    static_by_band, seen_hash = Counter(), {}
    songs, n_dev, objs = set(), 0, 0
    t0 = time.perf_counter()
    with Pool(args.workers) as pool:
        results = pool.imap(process, tasks, chunksize=4)            # ordered: the build is deterministic
        for i, rec in enumerate(results, 1):
            if "error" in rec:
                stats["decode_error"] += 1
                continue
            if not rec["objects"]:
                stats["no_gameplay_objects"] += 1
                continue
            if rec["gameplay_hash"] in seen_hash:
                stats["duplicate_gameplay"] += 1
                continue
            seen_hash[rec["gameplay_hash"]] = rec["level_id"]
            group = creator_of.get(rec["copied_id"]) or rec["creator"] or f"level-{rec['level_id']}"
            split = split_of(group)
            rec["split"] = split
            files[split].write(json.dumps(rec, separators=(",", ":")) + "\n")
            stats["kept"] += 1
            by_split[split] += 1
            by_band[rec["band"]] += 1
            by_subset[rec["subset"]] += 1
            reasons[rec["flags"]["reason"] or "sim_friendly"] += 1
            objs += len(rec["objects"])
            if rec["flags"]["static_gameplay"]:
                stats["static_gameplay"] += 1
                static_by_band[rec["band"]] += 1
                static_by_subset[rec["subset"]] += 1
                if rec["custom_song_id"] > 0:
                    stats["static_with_custom_song"] += 1
                if split == "train" and n_dev < args.dev_size:
                    dev.write(json.dumps(rec, separators=(",", ":")) + "\n")
                    n_dev += 1
            if rec["flags"]["sim_friendly"]:
                stats["sim_friendly"] += 1
            if rec["custom_song_id"] > 0:
                stats["with_custom_song"] += 1
                songs.add(rec["custom_song_id"])
            if i % 500 == 0:
                print(f"  {i}/{len(tasks)}  {time.perf_counter() - t0:.0f} s", flush=True)
    for f in list(files.values()) + [dev]:
        f.close()
    summary = {
        "name": args.name, "source_levels": len(tasks), "skipped_before_decode": dict(skipped), **dict(stats),
        "by_split": dict(by_split), "by_band": dict(by_band), "static_gameplay_by_band": dict(static_by_band),
        "by_subset": dict(by_subset), "static_gameplay_by_subset": dict(static_by_subset),
        "first_blocker": dict(reasons.most_common()), "distinct_custom_songs": len(songs),
        "gameplay_objects": objs, "dev_levels": n_dev,
        "bytes": {p.name: p.stat().st_size for p in sorted(out.glob("*.jsonl.gz"))},
        "seconds": round(time.perf_counter() - t0, 1),
    }
    (out / "stats.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    write_manifest(out, "build_dataset", config={k: v for k, v in vars(args).items()}, inputs=shards,
                   extra={"source": "hf://datasets/yusp48/geometry-dash-levels@e85bb2c", "subsets": args.subsets,
                          "splits": dict(SPLITS)})
    print(json.dumps(summary, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
