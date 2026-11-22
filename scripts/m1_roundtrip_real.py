"""M1 exit check: round-trip real dataset levels through the LevelIR codec.

For every level in the downloaded yusp48 shards (data/raw/yusp48/*/levels-*.jsonl, see docs/DATASET.md):
1. **Full round trip:** text -> LevelIR -> text, compared semantically (gdmaker/ir/compare.py). Covers every
   object, including decoration and triggers kept as verbatim extra keys.
2. **Supported subset:** keep only allow-listed objects (configs/objects_allowlist.json) -> LevelIR -> text ->
   LevelIR, compared exactly, and check that it passes check_level with no errors except unsupported keys.
3. **Fully supported levels:** the share whose gameplay objects are *all* allow-listed (no dual, mirror,
   teleport, slopes, saws, triggers driving gameplay...), i.e. levels our IR can represent without loss of
   gameplay.

Output: runs/m1_roundtrip/<stamp>/report.json + manifest.json. No level content is written.

Usage:  .venv\\Scripts\\python.exe -I scripts\\m1_roundtrip_real.py [--limit N]
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from gdmaker.ir import LevelIR, check_level, codec, taxonomy  # noqa: E402
from gdmaker.ir.compare import semantic_equal  # noqa: E402
from gdmaker.manifest import new_run_dir, write_manifest  # noqa: E402
from gdmaker.vendor.gdlevelgen.objects import GAMEPLAY_CATEGORIES  # noqa: E402


def iter_levels(paths: list[Path], limit: int | None, sample_per_shard: int | None, seed: int):
    """All levels in order (optionally the first ``limit``), or a seeded random sample of lines per shard."""
    import random
    n = 0
    for path in paths:
        wanted = None
        if sample_per_shard:
            with open(path, "rb") as f:
                n_lines = sum(1 for _ in f)
            rng = random.Random(f"{seed}:{path.name}")
            wanted = set(rng.sample(range(n_lines), min(sample_per_shard, n_lines)))
        with open(path, encoding="utf-8") as f:
            for i, line in enumerate(f):
                if wanted is not None and i not in wanted:
                    continue
                rec = json.loads(line)
                yield path.parent.name, rec.get("level_id"), rec.get("game_version"), rec["level_string"]
                n += 1
                if limit and n >= limit:
                    return


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=None, help="stop after N levels (default: all)")
    ap.add_argument("--sample-per-shard", type=int, default=None,
                    help="seeded random sample of N levels from each shard (default: every level)")
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args()

    shards = sorted((ROOT / "data" / "raw" / "yusp48").glob("*/levels-*.jsonl"))
    if not shards:
        print("No shards under data/raw/yusp48. See docs/DATASET.md section 8.")
        return 1
    allowed = taxonomy.allowlist()
    stats = Counter()
    by_subset = Counter()
    failures: list[dict] = []
    not_allowed_ids = Counter()
    t0 = time.perf_counter()
    for subset, level_id, game_version, encoded in iter_levels(shards, args.limit, args.sample_per_shard, args.seed):
        stats["levels"] += 1
        by_subset[subset] += 1
        try:
            text = codec.decode(encoded)
            level = LevelIR.from_text(text)
        except Exception as e:  # noqa: BLE001 — record and continue
            stats["decode_error"] += 1
            failures.append({"level_id": level_id, "stage": "decode", "error": repr(e)[:200]})
            continue
        stats["objects"] += len(level.objects)

        # 1. full round trip
        out = level.to_text()
        if semantic_equal(text, out) and LevelIR.from_text(out) == level:
            stats["full_ok"] += 1
        else:
            stats["full_mismatch"] += 1
            failures.append({"level_id": level_id, "stage": "full"})

        # 2. allow-listed subset
        sub = LevelIR(settings=level.settings, objects=[o for o in level.objects if o.id in allowed],
                      header_extra=level.header_extra)
        stats["subset_objects"] += len(sub.objects)
        if LevelIR.from_text(sub.to_text()) == sub:
            stats["subset_ok"] += 1
        else:
            stats["subset_mismatch"] += 1
            failures.append({"level_id": level_id, "stage": "subset"})

        # 3. is all of the level's gameplay inside the supported subset?
        gameplay = [o for o in level.objects
                    if taxonomy.category(o.id) in GAMEPLAY_CATEGORIES and taxonomy.category(o.id) != "start_pos"
                    and o.extra_dict().get("121") != "1"]          # no-touch objects are decoration
        outside = [o.id for o in gameplay if o.id not in allowed]
        not_allowed_ids.update(outside)
        sub_errors = [i for i in check_level(sub) if i.severity == "error"]
        if not outside and not sub_errors and not level.settings.start_dual:
            stats["fully_supported"] += 1
            if level.settings.start_mode == "cube" and game_version and int(game_version) >= 21:
                stats["fully_supported_2_1_plus"] += 1
    dt = time.perf_counter() - t0

    n = stats["levels"] or 1
    report = {
        "levels": stats["levels"],
        "by_subset": dict(by_subset),
        "objects": stats["objects"],
        "decode_errors": stats["decode_error"],
        "full_roundtrip_ok": stats["full_ok"],
        "full_roundtrip_rate": round(stats["full_ok"] / n, 6),
        "subset_roundtrip_ok": stats["subset_ok"],
        "subset_roundtrip_rate": round(stats["subset_ok"] / n, 6),
        "subset_objects": stats["subset_objects"],
        "fully_supported_levels": stats["fully_supported"],
        "fully_supported_rate": round(stats["fully_supported"] / n, 4),
        "top_gameplay_ids_outside_allowlist": [
            {"id": i, "category": taxonomy.category(i), "levels_x_objects": c}
            for i, c in not_allowed_ids.most_common(12)],
        "failures_first_20": failures[:20],
        "seconds": round(dt, 1),
    }
    run = new_run_dir("m1_roundtrip")
    (run / "report.json").parent.mkdir(parents=True, exist_ok=True)
    (run / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    write_manifest(run, "m1_roundtrip_real",
                   config={"limit": args.limit, "sample_per_shard": args.sample_per_shard,
                           "shards": [f"{s.parent.name}/{s.name}" for s in shards]},
                   seed=args.seed, inputs=shards)
    print(json.dumps({k: v for k, v in report.items() if k != "failures_first_20"}, indent=2))
    print(f"report: {run / 'report.json'}")
    return 0 if stats["full_mismatch"] == 0 and stats["subset_mismatch"] == 0 and stats["decode_error"] == 0 else 2


if __name__ == "__main__":
    sys.exit(main())
