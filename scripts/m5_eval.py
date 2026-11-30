r"""M5a evaluation: the pre-registered measures (docs/MODEL_DESIGN.md) for generated levels, side by side.

Reads finished generation folders (artifacts\generated\<folder>\ with report.json and the .gdlvl) and prints one
row per level: playability, sync, empty stretches, variety, human-likeness against the real-level reference
(data\patterns\<library>\reference.json), originality (from the library's source records) and cost.

Usage:
    .venv\Scripts\python.exe -I scripts\m5_eval.py --library v1 ^
        --baseline raizhell_v4_s0 werq_v4_s0 ... --model raizhell_p1_s0 werq_p1_s0 ...
Output: runs\m5_eval\<time>\eval.json and eval.md
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

UPS = 311.58           # units per second at 1x (gdmaker.ir.taxonomy.UNITS_PER_SECOND)


def js_distance(p: list[float], q: list[float]) -> float:
    """Jensen-Shannon distance (square root of the divergence, base 2): 0 = same shape, 1 = nothing in common."""
    def kl(a, b):
        return sum(x * math.log2(x / y) for x, y in zip(a, b) if x > 0)
    m = [(x + y) / 2 for x, y in zip(p, q)]
    return math.sqrt(max(0.0, 0.5 * kl(p, m) + 0.5 * kl(q, m)))


def evaluate(folder: Path, ref: dict, by_pid: dict) -> dict:
    from gdmaker import metrics
    from gdmaker.data.chunks import cube_profile
    from gdmaker.data.extract import gameplay_record
    from gdmaker.export import read_gdlvl
    rep = json.loads((folder / "report.json").read_text(encoding="utf-8"))
    _, level = read_gdlvl(next(folder.glob("*.gdlvl")))
    cube = [s for s in rep["segments"] if s["mode"] == "cube"]
    # scenery (patterns that need no press) is counted apart: measure 4 is about obstacles
    kinds = [k for s in cube for k in s.get("kinds", ["accent"] * len(s["templates"]))]
    names = [n for s in cube for n, k in zip(s["templates"], s.get("kinds", ["accent"] * len(s["templates"])))
             if k != "scenery"]
    scenery = [n for s in cube for n, k in zip(s["templates"], s.get("kinds", [])) if k == "scenery"]
    counts = Counter(names)
    total = sum(counts.values())
    entropy = -sum(c / total * math.log2(c / total) for c in counts.values()) if total else 0.0
    prof = cube_profile(gameplay_record(level))
    empty = metrics.empty_stretches(level)        # recomputed: older reports don't carry it
    rows = [h / max(1, sum(prof["rows"])) for h in prof["rows"]]
    rows8 = [h / max(1, sum(prof["rows"][:9])) for h in prof["rows"][:9]]
    ref8 = [h / sum(ref["row_share"][:9]) for h in ref["row_share"][:9]]
    offs = [abs(t["offset_ms"]) for t in (rep["sync"] or {}).get("taps", [])]
    before = rep.get("segments_playable_before_repair")

    # originality: chunks that can be traced to one or two training levels
    per_source: Counter = Counter()
    longest, run_src, run_t0, run_end = 0.0, frozenset(), 0.0, 0.0
    for s in cube:
        for pid, t in zip(s.get("patterns", [None] * len(s["templates"])), s["targets_s"]):
            pat = by_pid.get(pid) if pid else None
            src = frozenset(pat.sources) if pat and pat.n_levels <= 2 else frozenset()
            for lv in src:
                per_source[lv] += 1
            if not src:
                run_src = frozenset()
                continue
            p0 = pat.presses[0] if pat.presses else pat.left
            end = t + (pat.length - p0) / UPS
            start = t - (p0 - min(pat.left, p0)) / UPS
            if src & run_src:                              # the same training level twice in a row
                run_src, run_end = src & run_src, end
            else:
                run_src, run_t0, run_end = src, start, end
            longest = max(longest, run_end - run_t0)
    return {
        "level": rep["name"], "folder": folder.name,
        "playable": rep["playable"], "verdict": rep["validation"]["verdict"],
        "segments_playable_before_repair": (f"{sum(before)}/{len(before)}" if before else "not recorded"),
        "repairs": sum(len([r for r in s["repairs"] if "reused" not in r]) for s in rep["segments"]),
        "synced": rep["synced"], "required_taps": len(offs),
        "median_offset_ms": rep["sync"]["median_abs_offset_ms"] if rep["sync"] else None,
        "max_offset_ms": rep["sync"]["max_abs_offset_ms"] if rep["sync"] else None,
        "share_within_30ms": round(sum(o <= 30 for o in offs) / len(offs), 3) if offs else None,
        "longest_empty_s": (empty[0][0] if empty else 0.0),
        "obstacles": total, "distinct_patterns": len(counts), "entropy_bits": round(entropy, 2),
        "fills": kinds.count("fill") or sum(s.get("filled", 0) for s in cube), "scenery": len(scenery), "distinct_scenery": len(set(scenery)),
        "objects_per_100_blocks": round(100.0 * prof["objects"] / max(1, prof["blocks"]), 1),
        "row_js_distance": round(js_distance(rows, ref["row_share"]), 3),
        "row_js_distance_rows0to8_posthoc": round(js_distance(rows8, ref8), 3),
        "max_chunks_from_one_level": max(per_source.values(), default=0),
        "longest_stretch_from_one_level_s": round(longest, 2),
        "seconds": rep["seconds"],
    }


def main() -> int:
    from datetime import datetime

    from gdmaker.generate.patterns import load_library
    ap = argparse.ArgumentParser()
    ap.add_argument("--library", default="v1")
    ap.add_argument("--baseline", nargs="+", required=True)
    ap.add_argument("--model", nargs="+", required=True)
    args = ap.parse_args()
    lib_dir = ROOT / "data" / "patterns" / args.library
    ref = json.loads((lib_dir / "reference.json").read_text(encoding="utf-8"))
    by_pid = {p.pid: p for p in load_library(lib_dir / "library.json")}
    gen = ROOT / "artifacts" / "generated"
    rows = {"baseline": [evaluate(gen / f, ref, by_pid) for f in args.baseline],
            "model": [evaluate(gen / f, ref, by_pid) for f in args.model]}

    def mean(group: str, key: str) -> float:
        vals = [r[key] for r in rows[group] if r[key] is not None]
        return round(sum(vals) / len(vals), 3) if vals else float("nan")

    keys = ["playable", "segments_playable_before_repair", "repairs", "synced", "required_taps", "median_offset_ms",
            "max_offset_ms", "share_within_30ms", "longest_empty_s", "obstacles", "distinct_patterns", "entropy_bits",
            "fills", "scenery", "distinct_scenery",
            "objects_per_100_blocks", "row_js_distance", "row_js_distance_rows0to8_posthoc",
            "max_chunks_from_one_level", "longest_stretch_from_one_level_s", "seconds"]
    lines = ["| Level | " + " | ".join(keys) + " |", "|---|" + "---:|" * len(keys)]
    for group in ("baseline", "model"):
        for r in rows[group]:
            lines.append(f"| {r['level']} | " + " | ".join(str(r[k]) for k in keys) + " |")
    summary = {
        "reference": {"objects_per_100_blocks": ref["objects_per_100_blocks"], "levels": ref["levels"]},
        "mean_objects_per_100_blocks": {g: mean(g, "objects_per_100_blocks") for g in rows},
        "mean_row_js_distance": {g: mean(g, "row_js_distance") for g in rows},
        "mean_row_js_distance_rows0to8_posthoc": {g: mean(g, "row_js_distance_rows0to8_posthoc") for g in rows},
        "mean_distinct_patterns": {g: mean(g, "distinct_patterns") for g in rows},
    }
    out = ROOT / "runs" / "m5_eval" / datetime.now().strftime("%Y%m%d-%H%M%S")
    out.mkdir(parents=True, exist_ok=True)
    (out / "eval.json").write_text(json.dumps({"args": vars(args), "rows": rows, "summary": summary}, indent=1),
                                   encoding="utf-8")
    (out / "eval.md").write_text("\n".join(lines) + "\n\n" + json.dumps(summary, indent=1) + "\n", encoding="utf-8")
    print("\n".join(lines))
    print(json.dumps(summary, indent=1))
    print("->", out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
