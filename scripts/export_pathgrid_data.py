"""Export training examples for the two-stage s7 model (docs/LEARNED_DESIGN_PLAN.md §11, TASK-003).

    python -I scripts/export_pathgrid_data.py --max-levels 200 --workers 4 --out data/learned/s7_smoke
        --summary .agent-workflow/deliverables/TASK-003/smoke_export_summary.json

Reads the section dataset (data/sections/s1, rated parts), plays every cube section the build played and every ship
section that starts at its own portal, and writes into --out (git-ignored, local only; nothing is uploaded):
    model_config.json         schema, conditions, pin vocabulary, model sizes (gdmaker.learned.contract_v2)
    train_000.npz, val_000.npz ...   examples (gdmaker.learned.dataset_v2.pack): no level IDs, names or creators
    export_summary.json       counts, distributions, checks
The split is by creator; the summary checks that no creator is on both sides.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import re
import sys
import time
from collections import Counter
from multiprocessing import Pool
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
SECTIONS = ROOT / "data" / "sections" / "s1"
VOCAB = ROOT / "runs" / "learned" / "pin_vocab_s7.json"
FORBIDDEN = ("level_id", "level_name", "name", "creator", "player_id", "user", "author")

_W: dict = {}


def _init(vocab_json, modes, time_limit, cap_per_level=None, keep_zero_press_cube=False, zero_press_rate=0.0,
          smooth_intensity=False, reserve_test=False):
    from gdmaker.learned import contract_v2 as C
    from gdmaker.learned import pathgrid as pg
    v = pg.Vocab(vocab_json)
    _W["smooth"] = smooth_intensity
    _W["reserve"] = reserve_test
    _W.update(vocab=v, pins=C.PinIndex.from_vocab(v), modes=modes, time_limit=time_limit,
              cap_per_level=cap_per_level, keep_zero_press_cube=keep_zero_press_cube, zero_press_rate=zero_press_rate)


def _work(line: str):
    from gdmaker.learned import dataset_v2 as D
    lvl = json.loads(line)
    ex, why = D.level_examples(lvl, _W["vocab"], _W["pins"], modes=_W["modes"], time_limit=_W["time_limit"],
                               cap_per_level=_W["cap_per_level"], keep_zero_press_cube=_W["keep_zero_press_cube"],
                               zero_press_cube_keep_rate=_W["zero_press_rate"], smooth_intensity=_W["smooth"])
    creator = str(lvl.get("creator") or "")
    # the creator leaves the worker only as a hash, for the overlap check; it is never written
    split = D.creator_split(creator)
    if _W["reserve"] and split == "train" and D.keep_by_hash("test:" + creator, 1 / 9):
        split = "test"
    return split, hashlib.sha1(creator.encode()).hexdigest()[:16], ex, why


BAND_RE = re.compile(r'"band"\s*:\s*"([^"]*)"')


def band_of(line: str) -> str | None:
    """The level's band, read from the start of its JSON line without parsing the sections."""
    m = BAND_RE.search(line, 0, 400) or BAND_RE.search(line)
    return m.group(1) if m else None


def _lines(parts, max_levels, per_band=None, bands=(), seen=None):
    """Level lines in part order. With per_band, a level is passed on only while its band (one of bands) has fewer
    than per_band levels, and reading stops once every band is full. seen (a Counter) gets the levels per band."""
    n = 0
    seen = seen if seen is not None else Counter()
    for part in parts:
        with gzip.open(part, "rt", encoding="utf-8") as f:
            for line in f:
                if max_levels is not None and n >= max_levels:
                    return
                if per_band is not None:
                    b = band_of(line)
                    if b not in bands or seen[b] >= per_band:
                        continue
                    seen[b] += 1
                n += 1
                yield line
                if per_band is not None and all(seen[b] >= per_band for b in bands):
                    return


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--modes", nargs="+", default=["cube", "ship"])
    ap.add_argument("--max-levels", type=int, default=None)
    ap.add_argument("--max-sections", type=int, default=None, help="stop after this many examples")
    ap.add_argument("--parts", nargs="+", default=None, help="part file names (default: every rated part)")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--time-limit", type=float, default=20.0)
    ap.add_argument("--cap-per-level", type=int, default=None,
                    help="at most this many candidate sections per level, picked evenly over the level")
    ap.add_argument("--keep-zero-press-cube", action="store_true",
                    help="keep every cube section that needs no press (same as --zero-press-cube-keep-rate 1)")
    ap.add_argument("--zero-press-cube-keep-rate", type=float, default=0.15,
                    help="share of no-press cube sections kept, chosen by a hash of level and section (0 drops all)")
    ap.add_argument("--max-levels-per-band", type=int, default=None,
                    help="at most this many levels of each band (easy ... demon); other bands are skipped")
    ap.add_argument("--shard-size", type=int, default=5000)
    ap.add_argument("--bands", nargs="+", help="only these difficulty bands (requires --max-levels-per-band)")
    ap.add_argument("--smooth-intensity", action="store_true", help="shrink within-mode activity comparisons")
    ap.add_argument("--reserve-test", action="store_true",
                    help="for new models only: withhold about one ninth of training creators for a final test")
    ap.add_argument("--out", default=str(ROOT / "data" / "learned" / "s7_full"))
    ap.add_argument("--summary", default=None, help="also copy the summary here")
    args = ap.parse_args()
    from gdmaker.learned import contract_v2 as C
    from gdmaker.learned import dataset_v2 as D
    from gdmaker.learned import pathgrid as pg

    out = Path(args.out)
    if args.max_levels_per_band is not None and args.max_levels_per_band < 1:
        ap.error("--max-levels-per-band must be positive")
    if args.bands and (not args.max_levels_per_band or set(args.bands) - set(C.BANDS)):
        ap.error("use valid --bands with a positive --max-levels-per-band")
    if any(out.glob("*.npz")):
        ap.error("choose a new output folder to avoid mixing shards")
    out.mkdir(parents=True, exist_ok=True)
    vocab_json = json.loads(VOCAB.read_text(encoding="utf-8"))
    pins = C.PinIndex.from_vocab(pg.Vocab(vocab_json))
    (out / "model_config.json").write_text(json.dumps(C.model_config(pins), indent=1), encoding="utf-8")
    parts = ([SECTIONS / p for p in args.parts] if args.parts else
             sorted(SECTIONS.glob("part-2026_50k_rated-*.jsonl.gz")))

    buf = {"train": [], "val": []}
    if args.reserve_test:
        buf["test"] = []
    shard = Counter()
    creators = {s: set() for s in buf}
    levels = Counter()
    why = Counter()
    dist = {k: Counter() for k in ("mode", "int", "cad", "tr", "band", "speed", "act", "dy")}
    st = Counter()
    n_ex = 0

    def flush(split, force=False):
        if buf[split] and (force or len(buf[split]) >= args.shard_size):
            arrays = D.pack(buf[split])
            if args.smooth_intensity:
                arrays["activity"] = np.array([e["activity"] for e in buf[split]], np.float32)
                arrays["transition_source"] = np.array([e["transition_source"] for e in buf[split]])
            np.savez_compressed(out / f"{split}_{shard[split]:03d}.npz", **arrays)
            shard[split] += 1
            buf[split] = []

    band_seen = Counter()
    t0 = time.time()
    with Pool(args.workers, initializer=_init, initargs=(vocab_json, tuple(args.modes), args.time_limit, args.cap_per_level,
                                                       args.keep_zero_press_cube, args.zero_press_cube_keep_rate,
                                                       args.smooth_intensity, args.reserve_test)) as pool:
        for split, chash, ex, w in pool.imap(_work, _lines(parts, args.max_levels, args.max_levels_per_band, args.bands or C.BANDS, band_seen),
                                                   chunksize=1):
            why.update(w)
            levels[split] += 1
            if sum(levels.values()) % 100 == 0:
                print(f"{sum(levels.values())} levels read, {n_ex} previous examples, "
                      f"{time.time() - t0:.0f} seconds", file=sys.stderr, flush=True)
            if not ex:
                continue
            creators[split].add(chash)
            for e in ex:
                buf[split].append(e)
                n_ex += 1
                c = dict(zip(C.COND_FIELDS, e["cond"]))
                dist["mode"][C.MODES[c["mode"]]] += 1
                dist["int"][c["int"] + 1] += 1
                dist["cad"][C.CADS[c["cad"]]] += 1
                dist["tr"][C.TRS[c["tr"]]] += 1
                dist["band"][C.BANDS[c["band"]]] += 1
                dist["speed"][C.SPEEDS[c["speed"]]] += 1
                dist["act"].update(C.ACTS[a] for a in e["act"].tolist())
                dist["dy"].update(e["dy"].tolist())
                st.update(e["stats"])
                st["steps"] += len(e["dy"])
                st["dy_clamped"] += e["clamps"]
                st["columns"] += e["grid"]["solid"].shape[0]
                st["chunks"] += len(C.chunk_starts(e["grid"]["solid"].shape[0]))
            flush(split)
            if args.max_sections is not None and n_ex >= args.max_sections:
                pool.terminate()
                break
    for split in buf:
        flush(split, force=True)

    # checks on what was written
    leaks = []
    for f in sorted(out.glob("*.npz")):
        with np.load(f) as z:
            leaks += [f"{f.name}:{k}" for k in z.files if any(w in k.lower() for w in FORBIDDEN)]
    meta_text = (out / "model_config.json").read_text(encoding="utf-8").lower()
    leaks += [f"model_config.json:{w}" for w in ("level_id", "creator", "level_name") if w in meta_text]
    n_split = Counter()
    for f in sorted(out.glob("*.npz")):
        with np.load(f) as z:
            n_split[f.name.split("_")[0]] += len(z["yq0"])
    summary = {
        "schema": C.SCHEMA, "seconds": round(time.time() - t0), "args": {k: v for k, v in vars(args).items()},
        "parts_read": [p.name for p in parts][:3] + (["..."] if len(parts) > 3 else []),
        "levels_read": dict(levels), "examples": dict(n_split), "levels_passed_per_band": dict(band_seen),
        "creators": {**{s: len(c) for s, c in creators.items()},
                     "overlap": sum(len(c) for c in creators.values()) - len(set.union(*creators.values()))},
        "what_happened": dict(sorted(why.items())),
        "distributions": {k: dict(sorted(v.items(), key=lambda kv: str(kv[0]))) for k, v in dist.items()},
        "checks": {
            "oov_examples_written": 0,                      # dataset_v2.grid_of returns None for any oov pin
            "leaked_fields": leaks,
            "dy_clamped_share": round(st["dy_clamped"] / max(1, st["steps"]), 5),
            "solid_cells_kept_in_relative_window": round(st["solid_rel"] / max(1, st["solid_window"]), 4),
            "pins_outside_relative_window": st["pins_outside_rel"],
            "pin_collisions_in_a_cell": st["pin_collisions"],
            "pin_exact_duplicates_merged": st["pin_duplicates"],
            "pins_written": st["pins"],
            "hitbox_core_cells_solid": [st["hitbox_solid"], st["hitbox_cells"]],
            "hitbox_core_cells_with_hazard": [st["hitbox_hazard"], st["hitbox_cells"]],
        },
        "size": {"steps": st["steps"], "columns": st["columns"], "chunks_of_128": st["chunks"]},
    }
    (out / "export_summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    if args.summary:
        Path(args.summary).parent.mkdir(parents=True, exist_ok=True)
        Path(args.summary).write_text(json.dumps(summary, indent=1), encoding="utf-8")
    print(json.dumps(summary, indent=1))
    return 0 if not leaks and summary["creators"]["overlap"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
