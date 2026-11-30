r"""Copy mode: the bars fixed in docs/M5_REDESIGN.md §19 (C1-C6), per song and overall.

Reads what generate_level.py wrote for each level (report.json, the .gdlvl); no search is run (older levels are
replayed once from their stored presses for C4):

- C1 playable (band sm) and C2 synced (every press the generator aimed at a hit has the hit inside its timing
  window in the final level) come from the report;
- C3: important beats in the cube stretches that got an aimed press which is on its hit;
- C4: the longest stretch with nothing to react to inside cube parts of the plan (gdmaker.metrics.empty_stretches;
  ship corridors are judged elsewhere);
- C5: share of the cube stretches' length covered by copied pieces;
- C6: share of pieces whose source level is not used by another piece of the same level.

Usage:
    .venv\Scripts\python.exe -I scripts\m5_copy_eval.py artifacts\generated\raizhell_c1_s0 ... [--out runs\m5_copy_eval\c1.json]
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from gdmaker import metrics  # noqa: E402
from gdmaker.export import read_gdlvl  # noqa: E402

# C2 and C4 as the developer set them on 2026-11-30 (before: every aimed press in all five songs; 2.5 s).
C2_MIN_SHARE, C4_MAX_S = 0.80, 4.0
BARS = {"C1": "5/5 playable", "C2": ">= 0.80 of the aimed presses on their hit, every song", "C3": ">= 0.40 (median)",
        "C4": "<= 4.0 s", "C5": ">= 0.85",
        "C6": "1.0"}


def evaluate(folder: Path) -> dict:
    rep = json.loads((folder / "report.json").read_text(encoding="utf-8"))
    level = read_gdlvl(next(folder.glob("*.gdlvl")))[1]
    copy = rep.get("copy") or []
    sync = rep.get("sync") or {}
    missed = {round(t, 3) for t in sync.get("missed", [])}
    important, aimed_ok = [], set()
    covered = room = 0.0
    sources = []
    for seg in copy:
        important += [round(t, 3) for t in seg["important"]]
        for p in seg["pieces"]:
            sources.append(p["source"])
            aimed_ok.update(t for t in p["aimed_t"] if t not in missed)
            covered += p["seconds"]
        room += (seg["x_end"] - seg["x_start"]) / 311.58
    ship = rep.get("ship_copy") or []
    ship_sources = [p["source"] for seg in ship for p in seg["pieces"]]
    sources += ship_sources                      # the mix rule (C6) covers cube and ship pieces together
    got = [t for t in important if any(abs(t - a) < 0.002 for a in aimed_ok)]
    cube = [(p["t0"], p["t1"]) for p in rep["plan"] if p["mode"] == "cube"]
    # Stretches with nothing to react to, judged along the simulated path (metrics.empty_stretches with a trace).
    # Levels made before 2026-11-30 do not carry the list: the path is replayed here from the stored presses.
    all_gaps = rep.get("empty_stretches_on_path_s")
    if all_gaps is None:
        from gdmaker import sim
        inputs = [False] * rep["validation"]["ticks"]
        for a, b in rep["validation"]["presses"]:
            inputs[a:b] = [True] * (b - a)
        all_gaps = metrics.empty_stretches(level, top=None, trace=sim.replay(level, inputs))
    gaps = [(g, end) for g, end in all_gaps if any(t0 <= end - g / 2 <= t1 for t0, t1 in cube)]
    counts = Counter(sources)
    return {
        "name": rep["name"], "seconds": round(rep["music"]["duration"], 1),
        "C1_playable": rep["playable"],
        "C2_synced": bool(sync) and sync.get("hit") == sync.get("targets"),
        "C2_share": round(sync["hit"] / sync["targets"], 3) if sync and sync.get("targets") else None,
        "aimed": sync.get("targets"), "aimed_hit": sync.get("hit"),
        "C3_important_share": round(len(got) / len(important), 3) if important else None,
        "important": len(important), "important_pressed": len(got),
        "C4_longest_empty_cube_s": max((g for g, _ in gaps), default=0.0),
        "C4_where_s": max(gaps, default=(0, None))[1],
        "C5_covered_share": round(covered / room, 3) if room else None,
        "C6_distinct_share": round(sum(1 for s in sources if counts[s] == 1) / len(sources), 3) if sources else None,
        "pieces": len(sources), "distinct_sources": len(counts),
        "ship_stretches": len(ship), "ship_stretches_copied": sum(1 for seg in ship if not seg["fallback"]),
        "ship_pieces": len(ship_sources),
        "modes": [seg.get("mode", "ship") if not seg["fallback"] else "ship corridor (fallback)" for seg in ship],
        "pending_object_classes": (rep.get("playable_parts") or {}).get("pending_object_classes"),
        "stars_of_sources": dict(sorted(Counter(p["stars"] for seg in copy for p in seg["pieces"]).items())),
        "rebuilds": sum(seg["attempts"] - 1 for seg in copy), "cut_stretches": sum(1 for seg in copy if seg["cut"]),
        "generation_s": rep["seconds"],
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("folders", type=Path, nargs="+")
    ap.add_argument("--out", type=Path, default=None)
    args = ap.parse_args()
    rows = [evaluate(f) for f in args.folders]
    c3 = [r["C3_important_share"] for r in rows if r["C3_important_share"] is not None]
    overall = {
        "C1": f"{sum(r['C1_playable'] for r in rows)}/{len(rows)}",
        "C2": min((r["C2_share"] for r in rows if r["C2_share"] is not None), default=None),
        "C3": round(statistics.median(c3), 3) if c3 else None,
        "C4": max(r["C4_longest_empty_cube_s"] for r in rows),
        "C5": min(r["C5_covered_share"] for r in rows if r["C5_covered_share"] is not None),
        "C6": min(r["C6_distinct_share"] for r in rows if r["C6_distinct_share"] is not None),
    }
    passed = {
        "C1": all(r["C1_playable"] for r in rows), "C2": overall["C2"] is not None and overall["C2"] >= C2_MIN_SHARE,
        "C3": overall["C3"] is not None and overall["C3"] >= 0.40, "C4": overall["C4"] <= C4_MAX_S,
        "C5": overall["C5"] >= 0.85, "C6": overall["C6"] == 1.0,
    }
    out = {"bars": BARS, "overall": overall, "passed": passed, "levels": rows}
    for r in rows:
        print(f"{r['name']:<32} C1 {r['C1_playable']!s:<5} C2 {r['aimed_hit']}/{r['aimed']} C3 {r['C3_important_share']} "
              f"C4 {r['C4_longest_empty_cube_s']} s C5 {r['C5_covered_share']} C6 {r['C6_distinct_share']} "
              f"({r['pieces']} pieces, {r['rebuilds']} rebuilds, {r['generation_s']:.0f} s)")
    print("overall:", overall)
    print("passed: ", passed)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(out, indent=1), encoding="utf-8")
        print("->", args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
