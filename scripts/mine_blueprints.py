"""Mine gameplay design knowledge from the rated levels of the section dataset (creative plan, D-024).

Step B1 (this file so far): label every press of every played cube section as a step (``gdmaker.data.steps``) and
report, per star band, what rated levels actually do: actions, gaps between presses, height changes, what the player
lands on, ceilings, pits, pads. The phrase blueprints of step B2 are built from the same steps file later.

    python -I scripts/mine_blueprints.py steps  [--workers 4] [--limit-parts N]   -> data/blueprints/s1_steps.jsonl.gz
    python -I scripts/mine_blueprints.py report                                     -> runs/blueprints/b1_report.json

The steps file keeps level IDs and creators (needed for the "seen in at least 3 creators' levels" rule of B2); it is
under data/ and never committed or uploaded. The report holds counts and shares only.
"""
from __future__ import annotations

import argparse
import gzip
import json
import statistics
import sys
import time
from collections import Counter, defaultdict
from multiprocessing import Pool
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

SECTIONS = ROOT / "data" / "sections" / "s1"
OUT = ROOT / "data" / "blueprints" / "s1_steps.jsonl.gz"
REPORT = ROOT / "runs" / "blueprints" / "b1_report.json"
BANDS = ["easy", "normal", "hard", "harder", "insane", "demon"]
# gaps between presses, seconds (BLUEPRINT_MINING_SPEC §2.2)
GAP_BUCKETS = [("burst", 0.30), ("tight", 0.46), ("beat", 0.75), ("space", 1.30), ("long", float("inf"))]


def gap_bucket(g: float) -> str:
    for name, hi in GAP_BUCKETS:
        if g < hi:
            return name
    return "long"


def mine_part(part: str) -> list[dict]:
    """Every played cube section with presses in one part file, labelled."""
    from gdmaker.data.steps import replay_steps
    out = []
    with gzip.open(part, "rt", encoding="utf-8") as f:
        for line in f:
            lvl = json.loads(line)
            if "error" in lvl or lvl.get("subset") != "2026_50k_rated":
                continue
            fix = (bool(lvl["settings"]["fix_gravity_bug"]), bool(lvl["settings"]["fix_radius_collision"]))
            for sec in lvl.get("sections") or []:
                if sec.get("mode") != "cube" or sec.get("sim") != "pass" or not sec.get("presses"):
                    continue
                row = {"level_id": int(lvl["level_id"]), "creator": lvl.get("creator"), "band": lvl["band"],
                       "stars": lvl["stars"], "featured": bool(lvl.get("featured")), "epic": bool(lvl.get("epic")),
                       "split": lvl.get("split"), "i": sec["i"], "speed": sec["speed"], "mini": bool(sec["mini"]),
                       "seconds": sec["seconds"]}
                try:
                    row.update(replay_steps(sec, fix))
                except Exception as e:  # one broken section must not stop a part
                    row["error"] = f"exception: {type(e).__name__}"
                out.append(row)
    return out


def cmd_steps(args) -> int:
    parts = sorted(str(p) for p in SECTIONS.glob("part-2026_50k_rated-*.jsonl.gz"))
    if args.limit_parts:
        parts = parts[: args.limit_parts]
    OUT.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUT.with_suffix(".tmp")
    t0 = time.perf_counter()
    n, errors = 0, Counter()
    with gzip.open(tmp, "wt", encoding="utf-8") as f, Pool(args.workers) as pool:
        for k, rows in enumerate(pool.imap_unordered(mine_part, parts), 1):
            for row in rows:
                f.write(json.dumps(row, separators=(",", ":")) + "\n")
                n += 1
                errors[row.get("error", "ok")] += 1
            print(f"PROGRESS {k}/{len(parts)} parts, {n} sections, {time.perf_counter() - t0:.0f} s", flush=True)
    tmp.replace(OUT)
    print(json.dumps({"sections": n, "outcomes": dict(errors), "seconds": round(time.perf_counter() - t0)}, indent=1))
    return 0


def share(counter: Counter) -> dict:
    tot = sum(counter.values())
    return {k: round(v / tot, 3) for k, v in counter.most_common()} if tot else {}


def cmd_report(args) -> int:
    per = defaultdict(lambda: defaultdict(Counter))
    nums = defaultdict(lambda: defaultdict(list))
    outcomes = Counter()
    for line in gzip.open(OUT, "rt", encoding="utf-8"):
        r = json.loads(line)
        outcomes[(r.get("split"), r.get("error", "ok"))] += 1
        if r.get("split") != "train" or "error" in r:
            continue
        band = r["band"]
        for key in (band, "all"):
            if key not in BANDS and key != "all":
                continue
            c, v = per[key], nums[key]
            steps = r["steps"]
            clean = all(s["support"] != "object" for s in steps)
            c["sections"]["clean" if clean else "unclean"] += 1
            c["speed"][r["speed"] + (" mini" if r["mini"] else "")] += 1
            v["presses_per_s"].append(len(steps) / r["seconds"])
            for s in steps:
                c["action"][s["action"].split(":")[0]] += 1
                if s["action"].startswith("orb"):
                    c["orb_colour"][s["action"][4:]] += 1
                if s["gap_s"] is not None:
                    c["gap"][gap_bucket(s["gap_s"])] += 1
                if s["dh"] is not None:
                    c["dh"][str(max(-4, min(4, s["dh"])))] += 1
                if s["support"] not in ("none",):
                    c["support"][s["support"]] += 1
                if s.get("flipped"):
                    c["gravity"]["flipped"] += 1
                    continue
                c["gravity"]["normal"] += 1
                room = s.get("ceiling")
                c["ceiling"]["none" if room is None else "<=1" if room <= 1 else "1-3" if room <= 3 else "3-6"] += 1
                c["hang_hazard"][str(bool(s.get("hang_hazard")))] += 1
                if s["action"] == "jump":
                    c["pit"][str(bool(s.get("pit")))] += 1
                    v["hazards_below"].append(s.get("hazards_below") or 0)
            ups = [s for s in steps if s["dh"] is not None]
            if ups:
                hs = [s["from"] for s in steps] + [s["to"] for s in steps if s["to"] is not None]
                v["height_span"].append(max(hs) - min(hs))
            for p in r.get("pads") or []:
                c["pad"][p["pad"]] += 1
            v["pads_per_min"].append(60.0 * len(r.get("pads") or []) / r["seconds"])
            v["orb_presses_per_min"].append(60.0 * sum(s["action"].startswith("orb") for s in steps) / r["seconds"])
    rep = {"outcomes": {f"{a}/{b}": n for (a, b), n in sorted(outcomes.items(), key=lambda kv: -kv[1])}, "bands": {}}
    for key in BANDS + ["all"]:
        if key not in per:
            continue
        c, v = per[key], nums[key]
        q = lambda xs: {"p25": round(statistics.quantiles(xs, n=4)[0], 2), "p50": round(statistics.median(xs), 2),
                        "p75": round(statistics.quantiles(xs, n=4)[2], 2)} if len(xs) > 3 else None
        rep["bands"][key] = {
            "sections": dict(c["sections"]), "speed": share(c["speed"]),
            "presses_per_s": q(v["presses_per_s"]), "height_span_blocks": q(v["height_span"]),
            "action": share(c["action"]), "orb_colour": share(c["orb_colour"]), "gap": share(c["gap"]),
            "dh": share(c["dh"]), "support": share(c["support"]), "ceiling": share(c["ceiling"]),
            "hang_hazard": share(c["hang_hazard"]), "pit_under_jump": share(c["pit"]),
            "hazards_below_jump_mean": round(statistics.mean(v["hazards_below"]), 2) if v["hazards_below"] else None,
            "pad": share(c["pad"]), "pads_per_min": q(v["pads_per_min"]),
            "orb_presses_per_min": q(v["orb_presses_per_min"]), "gravity": share(c["gravity"]),
        }
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(json.dumps(rep, indent=1), encoding="utf-8")
    print(json.dumps(rep, indent=1))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("steps")
    s.add_argument("--workers", type=int, default=4)
    s.add_argument("--limit-parts", type=int, default=0)
    sub.add_parser("report")
    args = ap.parse_args()
    return cmd_steps(args) if args.cmd == "steps" else cmd_report(args)


if __name__ == "__main__":
    raise SystemExit(main())
