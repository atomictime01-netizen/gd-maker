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


def cmd_report(args) -> int:
    from gdmaker.data.steps import summarise

    rows = defaultdict(list)
    outcomes = Counter()
    for line in gzip.open(OUT, "rt", encoding="utf-8"):
        r = json.loads(line)
        outcomes[(r.get("split"), r.get("error", "ok"))] += 1
        if r.get("split") != "train" or "error" in r:
            continue
        rows["all"].append(r)
        if r["band"] in BANDS:
            rows[r["band"]].append(r)
    rep = {"outcomes": {f"{a}/{b}": n for (a, b), n in sorted(outcomes.items(), key=lambda kv: -kv[1])},
           "bands": {key: summarise(rows[key]) for key in BANDS + ["all"] if rows[key]}}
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
