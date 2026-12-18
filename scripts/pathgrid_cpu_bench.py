"""CPU timing of the pure-NumPy two-stage s7 inference (TASK-003), with random weights of the real sizes.

    python -I scripts/pathgrid_cpu_bench.py [--config data/learned/s7_smoke/model_config.json]
        [--out .agent-workflow/deliverables/TASK-003/cpu_bench.json]

Measures (median of --repeats): stage 1 for one section of 128 steps; one stage-2 MaskGIT chunk (40 x 128, 8 steps)
with each decoder (legacy; v2 with pins drawn jointly; v2 with pins after the terrain: TASK-007), with the number of
forward passes each needs; one stage-2 forward pass; a whole two-chunk section; and one end-to-end Best-of-N
generation (assembly into a layout and the simulator check), which with random weights shows that the bridge works,
not that the levels are good. ``--weights <trained folder>`` times a real checkpoint instead of random weights.
Times are wall-clock: run it on a quiet PC, or read ``chunk_in_forward_passes_of_its_round`` (each decoder is timed
right after a single forward pass, so that figure does not depend on the PC's load) and ``chunk_seconds_best``.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import statistics
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def _timed(fn, repeats):
    out, ts = None, []
    for _ in range(repeats):
        t0 = time.perf_counter()
        out = fn()
        ts.append(time.perf_counter() - t0)
    return round(statistics.median(ts), 3), out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=str(ROOT / "data" / "learned" / "s7_smoke" / "model_config.json"))
    ap.add_argument("--out", default=str(ROOT / ".agent-workflow" / "deliverables" / "TASK-003" / "cpu_bench.json"))
    ap.add_argument("--repeats", type=int, default=3)
    ap.add_argument("--weights", default="", help="a trained folder (model_config.json + weights) instead of random")
    ap.add_argument("--note", default="", help="kept in the result, e.g. what else was running on the PC")
    args = ap.parse_args()
    from gdmaker.learned import assemble_v2 as A
    from gdmaker.learned import contract_v2 as C
    from gdmaker.learned import infer_v2 as I

    if args.weights:
        cfg, s1, s2, pins = I.load_models(args.weights)
    else:
        cfg = json.loads(Path(args.config).read_text(encoding="utf-8"))
        pins = C.PinIndex(cfg["pins"])
        s1 = I.Stage1(cfg["stage1"], I.Weights(I.init_random_weights(I.stage1_spec(cfg["stage1"]), 0)))
        s2 = I.Stage2(cfg["stage2"], I.Weights(I.init_random_weights(I.stage2_spec(cfg["stage2"]), 1)), pins)
    cond = dict(zip(C.COND_FIELDS, [0, 1, 2, 0, 0, 2, 1, 0, 0, 8]))
    rng = np.random.default_rng(0)
    res = {"note": ("weights of " + args.weights if args.weights else "random weights of the real sizes")
                   + "; times in seconds (wall clock), median of repeats",
           "machine": {"cpu": platform.processor(), "cores": os.cpu_count(), "numpy": np.__version__,
                       "python": platform.python_version()},
           "params": {"stage1": int(sum(np.prod(s) for s in I.stage1_spec(cfg["stage1"]).values())),
                      "stage2": int(sum(np.prod(s) for s in I.stage2_spec(cfg["stage2"]).values()))}}
    res["stage1_section_128_steps"], path = _timed(lambda: s1.sample(cond, 2, 128, rng), args.repeats)
    col_yq = C.column_rows(path["yq"], C.W)
    x = s2.inputs(np.full((1, C.H, C.W), 2), np.full((1, C.H, C.W), pins.n_type + 1), C.hitbox_mask(C.W)[None],
                  C.ground_mask(col_yq)[None], np.zeros((1, C.H, C.W), int))
    cs = s2.cond_vector(cond)[None]
    res["stage2_one_forward"], _ = _timed(lambda: s2.forward(x, cs), args.repeats)
    passes = []
    forward = s2.forward
    s2.forward = lambda *a, **k: (passes.append(1), forward(*a, **k))[1]        # count the passes of each decoder
    chunk = lambda **k: s2.decode_chunk(cond, col_yq, path["act"][:64].repeat(2), np.ones(C.W, bool), steps=8,  # noqa: E731
                                        rng=rng, **k)
    res["stage2_chunk_40x128_8_steps"], _ = _timed(chunk, args.repeats)         # the default decoder
    # Each decoder is timed in rounds, a single forward pass first in every round: the PC's load changes from one
    # minute to the next, and a chunk's time in forward passes of the same round does not depend on it.
    kinds = (("legacy", dict(mode="legacy")), ("v2_pins_joint", dict(mode="v2", options={"pins": "joint"})),
             ("v2_pins_after", dict(mode="v2", options={"pins": "after"})))
    times = {name: [] for name, _ in kinds}
    ratio = {name: [] for name, _ in kinds}
    last = {}
    for _ in range(args.repeats):
        for name, kw in kinds:
            t0 = time.perf_counter()
            forward(x, cs)
            one = time.perf_counter() - t0
            passes.clear()
            t0 = time.perf_counter()
            r = chunk(**kw)
            dt = time.perf_counter() - t0
            times[name].append(dt)
            ratio[name].append(dt / one)
            last[name] = (len(passes), int(r["solid"].sum()), int((r["pin"] > 0).sum()))
    res["decoders"] = {
        name: {"chunk_seconds": round(statistics.median(times[name]), 3),
               "chunk_seconds_best": round(min(times[name]), 3),
               "chunk_in_forward_passes_of_its_round": round(statistics.median(ratio[name]), 2),
               "forward_passes": last[name][0], "solid_cells": last[name][1], "pins": last[name][2]}
        for name, _ in kinds}
    res["default_decoder"] = {"mode": "v2", "options": dict(I.DECODE_V2), "trained": s2.trained}
    res["stage2_chunk_40x128_8_steps_batch_6"], _ = _timed(
        lambda: s2.decode_chunk(cond, col_yq, path["act"][:64].repeat(2), np.ones(C.W, bool), batch=6, steps=8,
                                rng=rng), 1)
    res["stage2_section_2_chunks_8_steps"], _ = _timed(
        lambda: I.decode_section(s2, cond, path["yq"][:100], path["act"][:100], 200, steps=8, rng=rng), 1)
    t0 = time.perf_counter()
    g = A.generate(s1, s2, cond, 2, 40, n=3, fix=(True, True), rng=rng, steps=8)
    res["end_to_end_best_of_3_40_steps"] = {
        "seconds": round(time.perf_counter() - t0, 2), "best": g["best"],
        "candidates": [{"rects": len(c["layout"]["rects"]), "objects": len(c["layout"]["objects"]),
                        "pass": bool(c["result"].get("pass"))} for c in g["candidates"]]}
    res["target_per_chunk_s"] = 5.0
    # what a chunk costs on the quiet dev PC, where a forward pass takes 0.19-0.23 s (TASK-003 to TASK-005)
    res["chunk_seconds_at_quiet_forward_0.228"] = {
        k: round(d["chunk_in_forward_passes_of_its_round"] * 0.228, 3) for k, d in res["decoders"].items()}
    if args.note:
        res["run_note"] = args.note
    res["chunk_meets_target"] = {k: {"as_measured": d["chunk_seconds"] < 5.0, "best_round": d["chunk_seconds_best"] < 5.0}
                                 for k, d in res["decoders"].items()}
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(res, indent=1), encoding="utf-8")
    print(json.dumps(res, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
