"""Why do the v2 weights draw so little ship terrain? Two checkpoints x two pin schedules on the SAME stage-1 paths
(TASK-011, part B; docs/LEARNED_DESIGN_PLAN.md §17).

    .venv\\Scripts\\python.exe -I scripts\\s7_ship_matrix.py --out .agent-workflow\\deliverables\\TASK-011 [--workers 4]
        [--paths-from runs\\s7_v2\\trained] [--arm pilot=runs\\astra\\trained --arm v2=runs\\s7_v2\\trained]
        [--seed 20261218] [--n 4] [--time-limit 20] [--reuse-paths]

In TASK-010 the pilot and the v2 weights each drew on their own stage-1 paths, and ``pins="auto"`` meant "joint" for
the pilot and "after" for v2 (``infer_v2.Stage2.trained``). Here:

1. **Paths, once.** The 12 ship conditions of ``s7_sample_eval.conditions()`` (indexes 12 to 23, as in TASK-010),
   ``--n`` paths each from the path model of ``--paths-from``, with TASK-010's random numbers
   (``default_rng([seed, index])``, the paths drawn first), saved to ``ship_shared_paths_<label>_s<seed>.npz``.
   Every arm reads the paths from that file.
2. **Arms.** Each ``--arm`` folder with ``pins="joint"`` and with ``pins="after"``, everything else decode v2's
   defaults, and the same random numbers for the same path in every arm (``default_rng([seed, index, 7, k])``).
   The schedule a decode really ran is **observed**, not read back from the options: the decoder thins the pins
   once a pin pass, and makes 8 pin passes a chunk when pins are drawn with the terrain and 3 when they come
   after it (``steps`` and ``pin_steps``). A mismatch with the asked schedule stops the run.
   "after" on weights that were not trained with the terrain and pin masks is a control arm, not a candidate
   (CLAUDE.md: it floods the pilot's grid).
3. **Per candidate.** ``s7_sample_eval.measure``: solid cells, corridor and framed columns, simulator verdict,
   and for a failure its cause (hazards, other objects, solids). "Before pins" is the same decode with the same
   random numbers and every pin refused (``pin_min_p`` above 1): the terrain as it comes out when no pin is fed
   back to the model. With pins "after" it must equal the final terrain (checked); with pins "joint" the
   difference is what the pins drawn along the way do to the terrain that follows.
4. **Training curve.** ``metrics.json`` of the v2 folder, stage 2, epoch by epoch. It describes the early stop;
   it cannot say why ship terrain got sparse.

The simulator's searches have a wall-clock limit (``--time-limit``): run this on a quiet PC.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import s7_sample_eval as E  # noqa: E402
from gdmaker.learned import assemble_v2 as A  # noqa: E402
from gdmaker.learned import contract_v2 as C  # noqa: E402

SCHEDULES = ("joint", "after")
STEPS = 8                                   # decode_section's terrain passes a chunk
NO_PINS = 2.0                               # pin_min_p above 1: no cell may hold a pin
ROW_KEYS = ("index", "candidate", "mode", "band", "speed", "seconds", "pass", "active", "corridor", "framed",
            "corridor_cols_share", "framed_cols_share", "solid_cells", "solid_cells_near_path", "free_cells",
            "solid_pieces", "solid_cells_in_big_pieces", "solid_specks", "pinholes", "hazards", "hazards_near_path",
            "solids", "orbs", "pads", "portals", "pin_kinds", "presses", "cause", "stop_share", "other_kinds")


# ---------------------------------------------------------------- the shared paths
def ship_conditions() -> list[dict]:
    return [s for s in E.conditions() if s["mode"] == "ship"]


def sample_paths(stage1, specs: list[dict], seed: int, n: int, top_p: float = 1.0) -> dict:
    """``n`` paths a condition, drawn as ``s7_sample_eval.generate_condition`` draws them."""
    rows = {k: [] for k in ("index", "candidate", "yq0", "steps", "dy", "act", "yq")}
    for spec in specs:
        rng = np.random.default_rng([seed, spec["index"]])
        for k in range(n):
            p = stage1.sample(spec["cond"], spec["yq0"], spec["steps"], rng, top_p=top_p)
            for key, v in (("index", spec["index"]), ("candidate", k), ("yq0", spec["yq0"]), ("steps", spec["steps"]),
                           ("dy", p["dy"]), ("act", p["act"]), ("yq", p["yq"])):
                rows[key].append(v)
    return {k: np.asarray(v, np.int64) for k, v in rows.items()}


def save_paths(file: Path, paths: dict, meta: dict) -> None:
    file.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(file, meta=np.array(json.dumps(meta)), **paths)


def load_paths(file: Path) -> tuple[dict, dict]:
    with np.load(file) as z:
        meta = json.loads(str(z["meta"]))
        return {k: z[k] for k in z.files if k != "meta"}, meta


# ---------------------------------------------------------------- one decode, watched
class Watch:
    """Counts the decoder's chunks and pin passes on one Stage2 object (nothing in the library is changed: the two
    methods are wrapped on the instance)."""

    def __init__(self, stage2):
        self.chunks = self.thins = 0
        chunk, thin = stage2.decode_chunk, stage2._thin

        def decode_chunk(*a, **k):
            self.chunks += 1
            return chunk(*a, **k)

        def _thin(*a, **k):
            self.thins += 1
            return thin(*a, **k)

        stage2.decode_chunk, stage2._thin = decode_chunk, _thin
        self._undo = lambda: (stage2.__dict__.pop("decode_chunk", None), stage2.__dict__.pop("_thin", None))

    def close(self) -> None:
        self._undo()

    def schedule(self, pin_steps: int) -> str:
        """The schedule the watched decodes ran: pin passes a chunk = STEPS (joint) or ``pin_steps`` (after)."""
        per = self.thins / max(self.chunks, 1)
        if STEPS != pin_steps and per == STEPS:
            return "joint"
        if STEPS != pin_steps and per == pin_steps:
            return "after"
        return f"unknown ({self.thins} pin passes in {self.chunks} chunks)"


def decode(stage2, spec: dict, yq, act, schedule: str, seed: int, k: int, no_pins: bool = False) -> tuple[dict, str]:
    """(grid [ncol, 40] arrays, observed schedule) of one path: same random numbers whatever the arm."""
    from gdmaker.learned import infer_v2 as I
    options = {"pins": schedule}
    if no_pins:
        options["pin_min_p"] = NO_PINS
    watch = Watch(stage2)
    try:
        g = I.decode_section(stage2, spec["cond"], yq, act, 2 * spec["steps"], batch=1,
                             rng=np.random.default_rng([seed, spec["index"], 7, k]), mode="v2", options=options)
    finally:
        watch.close()
    return {key: v[0] for key, v in g.items()}, watch.schedule(I.DECODE_V2["pin_steps"])


def candidate(stage2, pins, spec: dict, path: dict, schedule: str, seed: int, time_limit: float,
              play: bool = True) -> dict:
    k = int(path["candidate"])
    grid, ran = decode(stage2, spec, path["yq"], path["act"], schedule, seed, k)
    if ran != schedule:
        raise RuntimeError(f"asked for pins {schedule!r}, the decoder ran {ran!r}")
    bare, ran_bare = decode(stage2, spec, path["yq"], path["act"], schedule, seed, k, no_pins=True)
    layout = A.assemble(grid, spec["yq0"], path["dy"], pins)
    if play:
        row = E.measure(spec, layout, path["dy"], path["act"], grid, pins, (True, True), time_limit)
    else:                                                   # tests: the counts without the simulator
        row = dict({key: spec[key] for key in ("index", "mode", "band", "speed")},
                   **E.describe(spec["mode"], spec["speed"], spec["yq0"], path["dy"], path["act"], grid, pins,
                                len(layout["rects"])))
        row["corridor"], row["framed"] = E.corridor(row), E.framed(row)
    row["candidate"] = k
    out = {key: row[key] for key in ROW_KEYS if key in row}
    before = E.describe(spec["mode"], spec["speed"], spec["yq0"], path["dy"], path["act"], bare, pins, 0)
    out.update({"resolved_pins": ran, "resolved_pins_before": ran_bare,
                "solid_cells_before_pins": before["solid_cells"],
                "corridor_cols_share_before_pins": before["corridor_cols_share"],
                "framed_cols_share_before_pins": before["framed_cols_share"],
                "pins_in_the_no_pin_decode": int((np.asarray(bare["pin"]) > 0).sum()),
                "terrain_same_with_and_without_pins": bool(np.array_equal(np.asarray(bare["solid"]) > 0,
                                                                         np.asarray(grid["solid"]) > 0)),
                "pin_cells": int((np.asarray(grid["pin"]) > 0).sum())})
    return out


def condition_job(job) -> list[dict]:
    folder, schedule, path_file, index, seed, time_limit = job
    _s1, stage2, pins = E._models(folder)
    paths, _meta = load_paths(Path(path_file))
    spec = next(s for s in E.conditions() if s["index"] == index)
    rows = []
    for j in np.flatnonzero(paths["index"] == index):
        path = {k: v[j] for k, v in paths.items()}
        rows.append(candidate(stage2, pins, spec, path, schedule, seed, time_limit))
    return rows


# ---------------------------------------------------------------- summaries
def arm_summary(rows: list[dict]) -> dict:
    r = E.rates(rows)
    sec = [x["seconds"] for x in rows]
    fails = [x for x in rows if not x["pass"]]
    causes = Counter(x.get("cause") or "unknown" for x in fails)
    other = Counter()
    for x in fails:
        other.update(x.get("other_kinds") or {})
    return {
        "candidates": len(rows), "conditions": r["conditions"],
        "resolved_pins": sorted({x["resolved_pins"] for x in rows}),
        "solid_cells_per_second_before_pins": E._mean([x["solid_cells_before_pins"] / s for x, s in zip(rows, sec)]),
        "solid_cells_per_second_after_pins": r["all.solid_cells_per_second"],
        "solid_cells_near_path_per_second": r["all.solid_cells_near_path_per_second"],
        "candidates_whose_terrain_is_the_same_with_and_without_pins":
            sum(x["terrain_same_with_and_without_pins"] for x in rows),
        "ship_corridor_rate": r["ship_corridor_rate"], "ship_corridor_pass_rate": r["ship_corridor_pass_rate"],
        "ship_framed_rate": r["ship_framed_rate"], "ship_framed_pass_rate": r["ship_framed_pass_rate"],
        "corridor_rate_before_pins": round(sum(x["corridor_cols_share_before_pins"] >= E.CORRIDOR_SHARE
                                               for x in rows) / len(rows), 3),
        "framed_rate_before_pins": round(sum(x["framed_cols_share_before_pins"] >= E.CORRIDOR_SHARE
                                             for x in rows) / len(rows), 3),
        "mean_share_of_columns_framed": E._mean([x["framed_cols_share"] for x in rows]),
        "pass_rate_all_candidates": r["raw_pass_rate"], "pass_rate_best_of_n": r["best_of_n_pass_rate"],
        "failures": len(fails), "failure_causes": dict(sorted(causes.items())),
        "failures_from_other_objects_by_kind": dict(sorted(other.items())),
        "hazards_per_second": r["all.hazards_per_second"],
        "pin_cells_per_candidate": E._mean([x["pin_cells"] for x in rows]),
        "solid_share_of_free_cells": r.get("all.solid_share_of_free_cells"),
        "solid_big_share": r.get("all.solid_big_share"), "solid_speck_share": r.get("all.solid_speck_share"),
        "by_speed": {sp: {"solid_cells_per_second_after_pins":
                          E._mean([x["solid_cells"] / x["seconds"] for x in rows if x["speed"] == sp]),
                          "pass_rate": E._mean([float(x["pass"]) for x in rows if x["speed"] == sp]),
                          "framed_rate": E._mean([float(x["framed"]) for x in rows if x["speed"] == sp])}
                     for sp in E.SPEEDS},
        "by_band": {b: {"solid_cells_per_second_after_pins":
                        E._mean([x["solid_cells"] / x["seconds"] for x in rows if x["band"] == b]),
                        "pass_rate": E._mean([float(x["pass"]) for x in rows if x["band"] == b]),
                        "framed_rate": E._mean([float(x["framed"]) for x in rows if x["band"] == b])}
                    for b in E.BANDS}}


def stage2_curve(folder: Path) -> dict:
    """Stage 2 of a trainer's metrics.json, epoch by epoch."""
    file = folder / "metrics.json"
    if not file.exists():
        return {"file": str(file).replace("\\", "/"), "found": False}
    m = json.loads(file.read_text(encoding="utf-8"))
    hist = m.get("stage2") or []
    if isinstance(hist, dict):
        hist = hist.get("history") or []
    cfg = m.get("cfg") or {}
    keys = ("epoch", "step", "s", "val", "solid", "pin", "aux", "solid_acc", "pin_acc_on_pins",
            "typed_pin_precision", "lr")
    rows = [{k: h[k] for k in keys if k in h} for h in hist]
    for h in rows:
        if "solid" in h and "pin" in h:
            h["solid_plus_pin"] = round(h["solid"] + h["pin"], 4)
    best = lambda key: (min((h for h in rows if h.get(key) is not None), key=lambda h: h[key])["epoch"]  # noqa: E731
                        if any(h.get(key) is not None for h in rows) else None)
    return {"file": str(file).replace("\\", "/"), "found": True, "epochs": len(rows),
            "epoch_numbers": [rows[0]["epoch"], rows[-1]["epoch"]] if rows else None,
            "best_epoch_by_val": best("val"), "best_epoch_by_solid_plus_pin": best("solid_plus_pin"),
            "best_epoch_by_solid": best("solid"), "best_epoch_by_aux": best("aux"),
            "cfg": {k: cfg.get(k) for k in ("aux_weight", "pin_weight", "pin_focal_gamma", "patience",
                                            "stage2_minutes", "s2_mask_modes", "s2_lr", "s2_batch")},
            "val_is": "solid + pin + aux_weight x aux, on validation batches (kaggle/train_pathgrid_v1.py)",
            "table": rows,
            "note": "describes the early stop; cannot by itself show why ship terrain got sparse"}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--paths-from", default="v2=" + str(ROOT / "runs" / "s7_v2" / "trained"), metavar="LABEL=FOLDER")
    ap.add_argument("--arm", action="append", metavar="LABEL=FOLDER",
                    help="default: pilot=runs/astra/trained and v2=runs/s7_v2/trained")
    ap.add_argument("--seed", type=int, default=20261218)
    ap.add_argument("--n", type=int, default=4, help="paths a condition")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--time-limit", type=float, default=20.0, help="seconds a simulator search may take")
    ap.add_argument("--reuse-paths", action="store_true", help="read the saved paths instead of sampling them")
    ap.add_argument("--note", default="", help="what else ran on the PC")
    args = ap.parse_args()
    arms = dict(a.split("=", 1) for a in (args.arm or ["pilot=" + str(ROOT / "runs" / "astra" / "trained"),
                                                       "v2=" + str(ROOT / "runs" / "s7_v2" / "trained")]))
    plabel, pfolder = args.paths_from.split("=", 1)
    out = args.out
    out.mkdir(parents=True, exist_ok=True)
    specs = ship_conditions()
    path_file = out / f"ship_shared_paths_{plabel}_s{args.seed}.npz"
    from gdmaker.learned import infer_v2 as I
    if not (args.reuse_paths and path_file.exists()):
        _cfg, stage1, _s2, _pins = I.load_models(pfolder)
        paths = sample_paths(stage1, specs, args.seed, args.n)
        save_paths(path_file, paths, {"from": plabel, "folder": str(pfolder).replace("\\", "/"), "seed": args.seed,
                                      "paths_per_condition": args.n, "stage1_top_p": 1.0,
                                      "conditions": [{k: s[k] for k in ("index", "mode", "band", "speed", "steps",
                                                                         "yq0", "cond")} for s in specs],
                                      "rng": "numpy default_rng([seed, condition index]), the paths of a condition "
                                             "drawn one after another (s7_sample_eval.generate_condition)"})
    paths, meta = load_paths(path_file)
    vocab = None
    trained = {}
    for label, folder in arms.items():                      # the paths' action ids must mean the same to every arm
        cfg = json.loads((Path(folder) / "model_config.json").read_text(encoding="utf-8"))
        vocab = vocab or cfg["pins"]
        if cfg["pins"] != vocab:
            raise SystemExit(f"{label}: another pin vocabulary than the first arm's")
        trained[label] = I.training_of(folder)
    t0 = time.perf_counter()
    results, seconds = {}, {}
    from multiprocessing import Pool
    with Pool(args.workers) as pool:
        for label, folder in arms.items():
            for sched in SCHEDULES:
                t1 = time.perf_counter()
                jobs = [(str(folder), sched, str(path_file), s["index"], args.seed, args.time_limit) for s in specs]
                rows = [r for rs in pool.map(condition_job, jobs, chunksize=1) for r in rs]
                name = f"{label}_{sched}"
                results[name], seconds[name] = rows, round(time.perf_counter() - t1, 1)
                print(f"{name}: {len(rows)} candidates in {seconds[name]} s", flush=True)
    arms_out = {}
    for label, folder in arms.items():
        auto = "after" if trained[label].get("two_phase") else "joint"
        for sched in SCHEDULES:
            name = f"{label}_{sched}"
            arms_out[name] = {
                "weights": str(folder).replace("\\", "/"), "requested_pins": sched,
                "trained": trained[label], "what_auto_would_run": auto,
                "role": "as trained" if sched == auto else
                        ("CONTROL, not a candidate: these weights were not trained for this schedule"),
                "seconds": seconds[name], **arm_summary(results[name]), "candidates_rows": results[name]}
    report = {
        "what": "ship terrain: checkpoints x pin schedules on one shared set of stage-1 paths (TASK-011 part B)",
        "paths": {"file": path_file.name, "paths": int(len(paths["index"])), **meta},
        "settings": {"seed": args.seed, "decoder": "v2", "decode_options": "defaults but pins",
                     "decode_rng": "numpy default_rng([seed, condition index, 7, candidate]), the same in every arm",
                     "time_limit_s": args.time_limit, "workers": args.workers, "note": args.note,
                     "before_pins": f"the same decode with pin_min_p = {NO_PINS} (no cell may hold a pin)",
                     "resolved_pins": f"observed: pin passes a chunk, {STEPS} = joint, "
                                      f"{I.DECODE_V2['pin_steps']} = after"},
        "definitions": {"ship_corridor_rate": "candidates with a solid cell within 4 blocks of the path in at least "
                                              "30% of their columns / candidates; _pass_rate: those that also pass",
                        "ship_framed_rate": "the same with a solid above AND below the path in those columns",
                        "failure_causes": "hazards: passes without its hazards; other objects: passes with solids "
                                          "only; solids: fails even then (a search that runs out of time counts here)"},
        "arms": arms_out,
        "stage2_training_curve": {label: stage2_curve(Path(folder)) for label, folder in arms.items()},
        "seconds": round(time.perf_counter() - t0, 1)}
    (out / "ship_matrix_report.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    cols = ("resolved_pins", "solid_cells_per_second_before_pins", "solid_cells_per_second_after_pins",
            "ship_corridor_rate", "ship_corridor_pass_rate", "ship_framed_rate", "ship_framed_pass_rate",
            "pass_rate_all_candidates", "pass_rate_best_of_n", "failure_causes", "hazards_per_second")
    lines = ["| arm | " + " | ".join(cols) + " |", "|" + "---|" * (len(cols) + 1)]
    for name, a in arms_out.items():
        lines.append(f"| {name}{' (control)' if a['role'].startswith('CONTROL') else ''} | "
                     + " | ".join(str(a[c]) for c in cols) + " |")
    (out / "ship_matrix_summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    print(f"wrote {out / 'ship_matrix_report.json'} in {report['seconds']} s")


if __name__ == "__main__":
    main()
