r"""Do our structural metrics follow the official difficulty ratings? (M2 exit criterion 2)

For every rated, non-platformer level in the downloaded yusp48 2026 shards: gdmaker.metrics.summary (no
simulation). Then, per metric:
- percentiles per difficulty band (auto, easy, normal, hard, harder, insane, demon);
- Spearman rank correlation with stars (1-10);
- AUC for telling easy+normal (2-3 stars) from harder levels (6+ stars): 0.5 = no signal, 1.0 = perfect.
It also gives the flying-gap distribution (narrowest ship/UFO/wave squeeze, in blocks) used for the easy-band
limits.

Output: runs/m2_difficulty_metrics/<stamp>/ levels.jsonl (numbers only), summary.json, manifest.json.
Usage:  .venv\Scripts\python.exe -I scripts\m2_difficulty_metrics.py [--workers 5]
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from multiprocessing import Pool
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

BANDS = {1: "auto", 2: "easy", 3: "normal", 4: "hard", 5: "hard", 6: "harder", 7: "harder", 8: "insane",
         9: "insane", 10: "demon"}
SCALARS = ["duration_s", "hazards_per_s", "orbs_pads_per_s", "portals_per_s", "mode_changes", "fast_speed_share",
           "cube_max_run_unassisted_count", "cube_share", "ship_tightest", "wave_tightest", "ufo_tightest",
           "objects_per_s"]


def analyse(task):
    from gdmaker import metrics
    from gdmaker.ir import LevelIR
    try:
        level = LevelIR.from_text(task.pop("level_string"))
        s = metrics.summary(level)
    except Exception as e:  # noqa: BLE001
        return {**task, "error": repr(e)[:200]}
    fly = s.pop("flying_tightest_blocks")
    row = {**task, **{k: v for k, v in s.items() if not isinstance(v, (dict, list))}}
    row["cube_share"] = s["mode_share"].get("cube", 0.0)
    for m in ("ship", "wave", "ufo"):
        row[f"{m}_tightest"] = fly.get(m)
    row["objects_per_s"] = round(len(level.objects) / s["duration_s"], 2) if s["duration_s"] else None
    return row


def spearman(x, y):
    x, y = np.asarray(x, float), np.asarray(y, float)
    rx, ry = x.argsort().argsort().astype(float), y.argsort().argsort().astype(float)
    return float(np.corrcoef(rx, ry)[0, 1]) if len(x) > 2 else None


def auc(neg, pos):
    """P(random pos > random neg) + 0.5 P(tie): Mann-Whitney AUC."""
    neg, pos = np.asarray(neg, float), np.asarray(pos, float)
    if not len(neg) or not len(pos):
        return None
    allv = np.concatenate([neg, pos])
    ranks = allv.argsort().argsort().astype(float) + 1
    # average ranks for ties
    for v in np.unique(allv):
        m = allv == v
        ranks[m] = ranks[m].mean()
    return float((ranks[len(neg):].sum() - len(pos) * (len(pos) + 1) / 2) / (len(neg) * len(pos)))


def pct(v):
    v = sorted(x for x in v if x is not None)
    if not v:
        return None
    q = lambda p: v[min(len(v) - 1, int(round(p / 100 * (len(v) - 1))))]  # noqa: E731
    return {"n": len(v), "p5": q(5), "p10": q(10), "p25": q(25), "p50": q(50), "p75": q(75), "p90": q(90)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=5)
    args = ap.parse_args()
    from gdmaker.manifest import new_run_dir, write_manifest
    shards = sorted((ROOT / "data" / "raw" / "yusp48" / "2026_50k_rated").glob("levels-*.jsonl"))
    tasks = []
    for path in shards:
        with open(path, encoding="utf-8") as f:
            for line in f:
                r = json.loads(line)
                stars, length = int(r.get("stars") or 0), int(r.get("length") or 0)
                if length != 5 and stars in BANDS:
                    tasks.append({"level_id": r.get("level_id"), "stars": stars, "band": BANDS[stars],
                                  "shard": path.name, "level_string": r["level_string"]})
    print(len(tasks), "rated levels", flush=True)
    run = new_run_dir("m2_difficulty_metrics")
    run.mkdir(parents=True, exist_ok=True)
    rows = []
    t0 = time.perf_counter()
    with Pool(args.workers) as pool, open(run / "levels.jsonl", "w", encoding="utf-8") as f:
        for i, row in enumerate(pool.imap_unordered(analyse, tasks, chunksize=4), 1):
            rows.append(row)
            f.write(json.dumps(row) + "\n")
            if i % 500 == 0:
                print(f"  {i}/{len(tasks)} {time.perf_counter() - t0:.0f} s", flush=True)
    rows = [r for r in rows if "error" not in r]
    summary = {"levels": len(rows), "metrics": {}}
    for m in SCALARS:
        have = [r for r in rows if r.get(m) is not None]
        easy = [r[m] for r in have if r["stars"] in (2, 3)]
        hard = [r[m] for r in have if r["stars"] >= 6]
        summary["metrics"][m] = {
            "spearman_vs_stars": round(spearman([r[m] for r in have], [r["stars"] for r in have]), 3)
            if len(have) > 2 else None,
            "auc_easy_vs_6plus": round(auc(easy, hard), 3) if easy and hard else None,
            "by_band": {b: pct([r[m] for r in have if r["band"] == b])
                        for b in ("auto", "easy", "normal", "hard", "harder", "insane", "demon")},
        }
    (run / "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    write_manifest(run, "m2_difficulty_metrics", config=vars(args), inputs=shards)
    for m, d in summary["metrics"].items():
        med = {b: (v["p50"] if v else None) for b, v in d["by_band"].items()}
        print(f"{m:32s} rho={d['spearman_vs_stars']}  AUC={d['auc_easy_vs_6plus']}  medians={med}")
    print("run:", run)
    return 0


if __name__ == "__main__":
    sys.exit(main())
