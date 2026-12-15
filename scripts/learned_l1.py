"""Step L1 of the learned design generator (docs/LEARNED_DESIGN_PLAN.md §5): can the step language describe rated
cube sections well enough that, rebuilt from their steps, they play the same?

    python -I scripts/learned_l1.py fidelity [--per-part 60] [--parts 12] [--workers 4] [--seed N] [--out F]
                                                                                          -> runs/learned/l1_fidelity.json
    python -I scripts/learned_l1.py pictures [--n 12]                                     -> runs/learned/l1_pictures/

``fidelity`` draws a seeded sample of played cube sections from each rated part file (every speed and band), encodes
each one, writes it as tokens, reads the tokens back, rebuilds the section and plays it (``gdmaker.learned.steplang``).
A section passes when the rebuilt one is beatable, needs the same number of presses (one more or one fewer allowed,
but at least one if the original needs any) and uses the same number of orbs and pads.

``pictures`` draws the original above the rebuilt section for sections picked at random (seeded) before anyone looks.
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

SECTIONS = ROOT / "data" / "sections" / "s1"
OUT = ROOT / "runs" / "learned" / "l1_fidelity.json"
PICS = ROOT / "runs" / "learned" / "l1_pictures"
BAR = 0.70


def sample_part(args) -> list[dict]:
    part, per_part, seed = args
    from gdmaker.learned.steplang import fidelity
    secs = []
    with gzip.open(part, "rt", encoding="utf-8") as f:
        for line in f:
            lvl = json.loads(line)
            if "error" in lvl or lvl.get("subset") != "2026_50k_rated":
                continue
            fix = (bool(lvl["settings"]["fix_gravity_bug"]), bool(lvl["settings"]["fix_radius_collision"]))
            for s in lvl.get("sections") or []:
                if s.get("mode") == "cube" and s.get("sim") == "pass" and s.get("presses"):
                    secs.append((int(lvl["level_id"]), s, fix, lvl["band"]))
    random.Random(seed).shuffle(secs)
    out = []
    for level_id, s, fix, band in secs[:per_part]:
        try:
            r = fidelity(s, fix, band)
        except Exception as e:  # one broken section must not stop a part
            r = {"skip": f"exception: {type(e).__name__}: {e}"[:120]}
        r["level_id"], r["i"], r["part"] = level_id, s["i"], Path(part).name
        r.pop("layout", None)
        out.append(r)
    return out


def cmd_fidelity(args) -> int:
    parts = sorted(str(p) for p in SECTIONS.glob("part-2026_50k_rated-*.jsonl.gz"))[: args.parts]
    t0 = time.time()
    with Pool(args.workers) as pool:
        rows = [r for chunk in pool.imap_unordered(sample_part, [(p, args.per_part, args.seed) for p in parts])
                for r in chunk]
    tried = [r for r in rows if "skip" not in r]
    ok = [r for r in tried if r.get("ok")]
    why = Counter(r["why"] for r in tried)
    skip = Counter(r["skip"] for r in rows if "skip" in r)

    def share(rs, key):
        c = Counter(r[key] for r in rs)
        k = Counter(r[key] for r in rs if r.get("ok"))
        return {v: {"n": c[v], "ok": round(k[v] / c[v], 3)} for v in sorted(c)}
    summary = {
        "sections_sampled": len(rows), "encoded": len(tried), "passed": len(ok),
        "pass_rate": round(len(ok) / max(1, len(tried)), 3), "bar": BAR,
        "verdict": "met" if len(ok) / max(1, len(tried)) >= BAR else "not met",
        "encoded_share": round(len(tried) / max(1, len(rows)), 3),
        "failures": dict(why.most_common()), "not_encoded": dict(skip.most_common()),
        "by_speed": share(tried, "speed"), "by_band": share(tried, "band"),
        "tokens_median": sorted(r["tokens"] for r in tried)[len(tried) // 2] if tried else None,
        "seconds": round(time.time() - t0), "parts": len(parts), "per_part": args.per_part, "seed": args.seed,
    }
    out = Path(args.out) if args.out else OUT
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"summary": summary, "rows": rows}, indent=1), encoding="utf-8")
    print(json.dumps(summary, indent=1))
    return 0


def cmd_pictures(args) -> int:
    from PIL import Image

    from gdmaker.data.sections import layout_level
    from gdmaker.learned.steplang import fidelity
    from gdmaker.render import render_level
    rows = json.loads((Path(args.src) if args.src else OUT).read_text(encoding="utf-8"))["rows"]
    tried = [r for r in rows if "skip" not in r]
    picks = random.Random(args.seed).sample(range(len(tried)), min(args.n, len(tried)))
    PICS.mkdir(parents=True, exist_ok=True)
    for n, k in enumerate(picks):
        r = tried[k]
        with gzip.open(SECTIONS / r["part"], "rt", encoding="utf-8") as f:
            for line in f:
                lvl = json.loads(line)
                if int(lvl.get("level_id", -1)) == r["level_id"]:
                    break
        sec = next(s for s in lvl["sections"] if s["i"] == r["i"])
        fix = (bool(lvl["settings"]["fix_gravity_bug"]), bool(lvl["settings"]["fix_radius_collision"]))
        got = fidelity(sec, fix, lvl["band"])
        tiles = []
        # a section high above the ground is drawn lowered (both versions by the same whole number of blocks), so
        # the picture is not mostly empty sky; the title says by how much
        drop = max(0.0, (min(sec["spawn_y"] - 105.0, sec.get("exit_y", sec["spawn_y"]) - 105.0) - 4 * 30.0) // 30 * 30)
        for name, lay in (("rated section", sec), ("rebuilt from its steps", got.get("layout"))):
            if not lay:
                continue
            if drop:
                lay = dict(lay, rects=[[r[0], r[1] - drop, r[2], r[3] - drop] for r in lay["rects"] if r[3] - drop > 0],
                           objects=[[o[0], o[1], o[2] - drop] + list(o[3:]) for o in lay["objects"] if o[2] - drop > 0])
            f = PICS / f"_{n}_{len(tiles)}.png"
            note = f", drawn {int(drop // 30)} blocks lower" if drop else ""
            render_level(layout_level(lay, "cube", sec["speed"]), f, scale=0.8, row_width_px=int(sec["length"] * 0.8) + 160,
                         title=f"{n + 1}. {name} ({sec['speed']}, {lvl['band']}; {got.get('why', got.get('skip'))}{note})")
            tiles.append(Image.open(f))
        w = max(t.width for t in tiles)
        img = Image.new("RGB", (w, sum(t.height for t in tiles) + 12), (255, 255, 255))
        y = 0
        for t in tiles:
            img.paste(t, (0, y))
            y += t.height + 12
        img.save(PICS / f"pair_{n + 1:02d}.png")
        for t in tiles:
            t.close()
        for f in PICS.glob(f"_{n}_*.png"):
            f.unlink()
    print(len(picks), "pictures ->", PICS)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fidelity")
    f.add_argument("--per-part", type=int, default=60)
    f.add_argument("--parts", type=int, default=12)
    f.add_argument("--workers", type=int, default=4)
    f.add_argument("--seed", type=int, default=20261215)
    f.add_argument("--out", default="", help="result file (default runs/learned/l1_fidelity.json)")
    p = sub.add_parser("pictures")
    p.add_argument("--n", type=int, default=12)
    p.add_argument("--src", default="", help="a fidelity result file (default runs/learned/l1_fidelity.json)")
    p.add_argument("--seed", type=int, default=20261215)
    args = ap.parse_args()
    return {"fidelity": cmd_fidelity, "pictures": cmd_pictures}[args.cmd](args)


if __name__ == "__main__":
    raise SystemExit(main())
