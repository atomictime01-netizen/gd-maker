"""Check an s7 export before it is trained on or uploaded (docs/LEARNED_DESIGN_PLAN.md §14, TASK-008).

    python -I scripts/pathgrid_export_check.py --data data/learned/s7_v2 --out <report.json>

Local, NumPy only; nothing is uploaded. Exit code 0 means no problem was found. What it checks:
1. Privacy. The folder holds only the files an export writes. Every shard array has a name and a number type that
   dataset_v2.pack writes: no text, no object arrays. No key in a shard or in a JSON file names a level, a creator or
   a player, and no JSON text holds a path or the user name of this PC. (The shards never held creators: the export
   compares them as hashes in memory and writes only the count of creators on both sides of the split, which is read
   here from export_summary.json.)
2. Contract. Conditions inside their classes, pin types inside the vocabulary (so no out-of-vocabulary pin), path
   steps within the height-change range, offsets that match their arrays.
3. Coverage. Examples by mode and band, speed, intensity, cadence and transition for each split, counted again from
   the shards and compared with the export's own summary; empty cells are listed.
4. Loading. kaggle/train_pathgrid_v1.load_split on both splits without PyTorch (PATHGRID_NO_TORCH), the bytes of the
   packed store, the peak the load needed, and one stage-1 batch and one stage-2 chunk of every mask mode from each
   split, with the properties each mask mode promises.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import sys
import time
import tracemalloc
from collections import Counter
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
TRAINER = ROOT / "kaggle" / "train_pathgrid_v1.py"
FORBIDDEN = ("level_id", "level_name", "name", "creator", "player_id", "user", "author")   # as in the export script

FILES = re.compile(r"^(model_config\.json|export_summary\.json|dataset-metadata\.json|(train|val|test)_\d{3}\.npz)$")
PACK_KEYS = {"cond": "i", "yq0": "i", "fix": "u", "s1_off": "i", "s2_off": "i", "dy": "i", "act": "u",
             "solid": "u", "pin": "u", "var": "u", "rot": "u", "fx": "u", "fy": "u", "size": "u"}
MB = 1024 * 1024


def trainer():
    """kaggle/train_pathgrid_v1.py without PyTorch: its loader and batch builders are plain NumPy."""
    os.environ["PATHGRID_NO_TORCH"] = "1"
    spec = importlib.util.spec_from_file_location("train_pathgrid_v1", TRAINER)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def json_keys(node, path=""):
    """Every key of a JSON value, with where it is and what it holds."""
    if isinstance(node, dict):
        for k, v in node.items():
            yield k, f"{path}/{k}", v
            yield from json_keys(v, f"{path}/{k}")
    elif isinstance(node, list):
        for j, v in enumerate(node):
            yield from json_keys(v, f"{path}[{j}]")


def harmless(key: str, where: str, value) -> bool:
    """The two keys with a forbidden word that an export folder may hold: the licence's name in
    dataset-metadata.json, and the export summary's counts of creators per split."""
    if key == "name" and re.search(r"/licenses\[\d+\]/name$", where):
        return True
    return key == "creators" and isinstance(value, dict) and all(type(v) is int for v in value.values())


def privacy(folder: Path, home_name: str | None = None) -> dict:
    """Problems that would put a level's or a person's identity, or this PC's paths, into the folder."""
    home_name = (home_name if home_name is not None else Path.home().name).lower()
    problems, shard_keys = [], Counter()
    for f in sorted(folder.iterdir()):
        if f.is_dir() or not FILES.match(f.name):
            problems.append(f"{f.name}: not a file an export writes")
            continue
        if f.suffix == ".npz":
            with np.load(f) as z:               # allow_pickle is off: an object array cannot be read
                for k in z.files:
                    shard_keys[k] += 1
                    if any(w in k.lower() for w in FORBIDDEN):
                        problems.append(f"{f.name}:{k}: key names an identity")
                    try:
                        kind = z[k].dtype.kind
                    except ValueError:
                        problems.append(f"{f.name}:{k}: object array")
                        continue
                    if k not in PACK_KEYS:
                        problems.append(f"{f.name}:{k}: not an array of dataset_v2.pack")
                    elif kind not in "iu":
                        problems.append(f"{f.name}:{k}: type {z[k].dtype}, expected whole numbers")
        else:
            text = f.read_text(encoding="utf-8")
            for k, where, v in json_keys(json.loads(text)):
                if any(w in k.lower() for w in FORBIDDEN) and not harmless(k, where, v):
                    problems.append(f"{f.name}{where}: key names an identity")
            low = text.lower()
            if re.search(r"[a-z]:\\+|[a-z]:/|/users/|\\+users\\+|/home/", low):
                problems.append(f"{f.name}: holds an absolute path")
            # as a whole word: the Kaggle account in dataset-metadata.json may contain it
            if len(home_name) > 2 and re.search(r"(?<![a-z0-9])" + re.escape(home_name) + r"(?![a-z0-9])", low):
                problems.append(f"{f.name}: holds this PC's user name")
    return {"problems": problems, "shard_keys": dict(sorted(shard_keys.items())),
            "files": sorted(f.name for f in folder.iterdir())}


def contract(store: dict, mcfg: dict, split: str) -> list:
    """Values outside the model's classes."""
    out = []
    s2 = mcfg["stage2"]
    sizes = [mcfg["cond_sizes"][k] for k in mcfg["cond_fields"]]
    cond = store["cond"]
    for j, (k, n) in enumerate(zip(mcfg["cond_fields"], sizes)):
        if cond[:, j].min(initial=0) < 0 or cond[:, j].max(initial=0) >= n:
            out.append(f"{split}: condition {k} outside 0..{n - 1}")
    limits = {"solid": 1, "pin": s2["n_type"], "var": s2["n_variant"], "rot": s2["n_rot"] - 1, "fx": 1, "fy": 1,
              "size": s2["n_size"] - 1, "act": s2["n_act"] - 1}
    for k, top in limits.items():
        if store[k].size and int(store[k].max()) > top:
            out.append(f"{split}: {k} holds {int(store[k].max())}, above {top}"
                       + (" (a pin outside the vocabulary)" if k == "pin" else ""))
    dy_max = mcfg["geometry"]["dy_max"]
    if store["dy"].size and int(np.abs(store["dy"].astype(np.int64)).max()) > dy_max:
        out.append(f"{split}: a path step changes height by more than {dy_max} rows")
    if (np.diff(store["s1_off"]) <= 0).any() or (np.diff(store["s2_off"]) <= 0).any():
        out.append(f"{split}: an example without steps or columns")
    return out


def coverage(store: dict, C) -> dict:
    """Examples by condition, counted from the packed store."""
    col = {k: store["cond"][:, j].astype(np.int64) for j, k in enumerate(C.COND_FIELDS)}
    used_modes = [m for j, m in enumerate(C.MODES) if (col["mode"] == j).any()]
    by = {m: {b: int(((col["mode"] == C.MODES.index(m)) & (col["band"] == j)).sum()) for j, b in enumerate(C.BANDS)}
          for m in used_modes}
    return {"examples": int(len(store["yq0"])), "mode_by_band": by,
            "speed": {s: int((col["speed"] == j).sum()) for j, s in enumerate(C.SPEEDS)},
            "int": {str(j + 1): int((col["int"] == j).sum()) for j in range(C.N_INT)},
            "cad": {s: int((col["cad"] == j).sum()) for j, s in enumerate(C.CADS)},
            "tr": {s: int((col["tr"] == j).sum()) for j, s in enumerate(C.TRS)},
            "mini": int(col["mini"].sum()), "upside": int(col["upside"].sum()),
            "steps": int(len(store["dy"])), "columns": int(len(store["solid"])),
            "chunks_of_128": int(sum(len(C.chunk_starts(int(n))) for n in np.diff(store["s2_off"]))),
            "press_starts_per_100_steps": round(100 * float((store["act"] == C.ACT_ID["press_start"]).mean()), 2),
            "solid_share_of_cells": round(float(store["solid"].mean()), 4),
            "pins": int((store["pin"] > 0).sum())}


def empty_cells(cov: dict, modes=("cube", "ship")) -> list:
    out = [f"{m} x {b}" for m in modes for b, n in cov["mode_by_band"].get(m, {}).items() if n == 0]
    out += [f"mode {m}" for m in modes if m not in cov["mode_by_band"]]
    for k in ("speed", "int", "cad", "tr"):
        out += [f"{k} {v}" for v, n in cov[k].items() if n == 0]
    return out


def sample_checks(t, store: dict, mcfg: dict, split: str, seed: int = 0) -> dict:
    """One stage-1 batch and one stage-2 chunk of every mask mode, with what each must satisfy."""
    n_type = mcfg["stage2"]["n_type"]
    out, problems = {}, []
    cond, dy, act, hh, mask = next(t.stage1_batches(store, t.CFG["s1_tokens_per_batch"], np.random.default_rng(seed)))
    out["stage1_batch"] = {"sections": int(cond.shape[0]), "steps": int(dy.shape[1]), "real_steps": int(mask.sum())}
    if not (mask.any(1).all() and dy.min() >= 0 and dy.max() <= 2 * t.DY_MAX and act.max() < mcfg["stage1"]["n_act"]
            and hh.min() >= 0 and hh.max() < mcfg["stage1"]["n_height"] and cond.shape[1] == len(mcfg["cond_fields"])):
        problems.append(f"{split}: stage-1 batch outside its classes")
    i = int(np.random.default_rng(seed).integers(0, t.n_examples(store)))
    for mode in t.MASK_MODES:
        s = t.stage2_sample(store, i, np.random.default_rng(seed + 1), n_type, True, {mode: 1.0})
        sm, pm, tgt = s["solid_masked"], s["pin_masked"], s["tgt"]
        ok = (s["solid_in"].shape == (t.H, t.W) and t.MASK_MODES[int(s["mode"])] == mode
              and (s["solid_in"][sm] == 2).all() and (s["solid_in"][~sm] == tgt[0][~sm]).all()
              and (s["pin_in"][pm] == n_type + 1).all() and (s["pin_in"][~pm] == tgt[1][~pm]).all()
              and not (s["masked"] & s["ground"]).any() and (s["masked"] == (sm | pm)).all())
        if mode == "joint":
            ok = ok and (sm == pm).all()
        elif mode == "terrain":
            ok = ok and (sm & ~pm).sum() == 0 and pm.sum() >= sm.sum()
        else:
            ok = ok and not sm.any() and pm.any()
        out[f"stage2_chunk_{mode}"] = {"example": i, "solid_cells_hidden": int(sm.sum()), "pin_cells_hidden": int(pm.sum()),
                                       "solid_cells_in_target": int(tgt[0].sum()), "pins_in_target": int((tgt[1] > 0).sum())}
        if not ok:
            problems.append(f"{split}: stage-2 chunk, mask mode {mode}, breaks its rules")
    out["problems"] = problems
    return out


def check(folder: Path, home_name: str | None = None) -> dict:
    from gdmaker.learned import contract_v2 as C
    t = trainer()
    report = {"data": folder.name, "checked_with": "scripts/pathgrid_export_check.py", "problems": []}
    report["privacy"] = privacy(folder, home_name)
    report["problems"] += report["privacy"]["problems"]
    mcfg = json.loads((folder / "model_config.json").read_text(encoding="utf-8"))
    summary_file = folder / "export_summary.json"
    summary = json.loads(summary_file.read_text(encoding="utf-8")) if summary_file.exists() else None
    if summary is None:
        report["problems"].append("export_summary.json is missing: the creator overlap cannot be read")
    else:
        overlap = summary["creators"]["overlap"]
        report["export_summary"] = {"creators": summary["creators"], "leaked_fields": summary["checks"]["leaked_fields"],
                                    "oov_examples_written": summary["checks"]["oov_examples_written"],
                                    "examples": summary["examples"], "seconds": summary.get("seconds")}
        if overlap != 0:
            report["problems"].append(f"{overlap} creators are on both sides of the split")
        if summary["checks"]["leaked_fields"] or summary["checks"]["oov_examples_written"]:
            report["problems"].append("the export's own checks report leaked fields or out-of-vocabulary examples")
    npz = sorted(folder.glob("*.npz"))
    report["disk"] = {"shards": len(npz), "shards_mb": round(sum(f.stat().st_size for f in npz) / MB, 2),
                      "folder_mb": round(sum(f.stat().st_size for f in folder.iterdir() if f.is_file()) / MB, 2)}
    report["splits"], report["load"] = {}, {}
    packed_total = 0
    for split in ("train", "val"):
        tracemalloc.start()
        t0 = time.perf_counter()
        store = t.load_split(str(folder), split)
        seconds = time.perf_counter() - t0
        _, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        packed = sum(a.nbytes for a in store.values())
        packed_total += packed
        report["load"][split] = {"packed_mb": round(packed / MB, 1), "peak_while_loading_mb": round(peak / MB, 1),
                                 "seconds": round(seconds, 1),
                                 "arrays": {k: [str(a.dtype), list(a.shape)] for k, a in store.items()}}
        report["problems"] += contract(store, mcfg, split)
        cov = coverage(store, C)
        cov["empty"] = empty_cells(cov)
        report["splits"][split] = cov
        if summary is not None and summary["examples"].get(split) != cov["examples"]:
            report["problems"].append(f"{split}: {cov['examples']} examples in the shards, "
                                      f"{summary['examples'].get(split)} in the summary")
        samples = sample_checks(t, store, mcfg, split)
        report["problems"] += samples.pop("problems")
        report["load"][split]["samples"] = samples
        del store
    report["load"]["packed_mb_both_splits"] = round(packed_total / MB, 1)
    if report["splits"]["train"]["empty"]:
        report["problems"].append("training split has empty cells: " + ", ".join(report["splits"]["train"]["empty"]))
    report["trainer"] = {"run": t.CFG["run"], "s2_mask_modes": t.CFG["s2_mask_modes"], "pin_weight": t.CFG["pin_weight"],
                         "pin_focal_gamma": t.CFG["pin_focal_gamma"], "torch_imported": t.torch is not None}
    report["ok"] = not report["problems"]
    return report


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", required=True, help="the export folder")
    ap.add_argument("--out", default=None, help="write the report here as JSON")
    args = ap.parse_args()
    report = check(Path(args.data))
    text = json.dumps(report, indent=1)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(text, encoding="utf-8")
    brief = {k: report[k] for k in ("data", "ok", "problems", "disk")}
    brief["load"] = {s: {k: report["load"][s][k] for k in ("packed_mb", "peak_while_loading_mb", "seconds")}
                     for s in ("train", "val")}
    brief["examples"] = {s: report["splits"][s]["examples"] for s in ("train", "val")}
    print(json.dumps(brief, indent=1))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
