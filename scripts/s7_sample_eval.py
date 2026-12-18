"""Free generation from trained s7 checkpoints, played in the simulator and drawn next to real sections (TASK-006;
decoder choice and the ship corridor measure: TASK-007). CPU only, pure NumPy; nothing leaves the machine.

    python -I scripts/s7_sample_eval.py
        [--checkpoint pilot=runs/astra/trained --checkpoint pin16=runs/astra/trained16]
        [--n 4] [--seed 20261218] [--workers 4] [--data data/learned/s7_v1]
        [--out .agent-workflow/deliverables/TASK-007] [--reuse] [--tag decode_v2]
        [--decode-mode legacy] [--decode-options '{"nms_r": 2}'] [--stage1-top-p 0.95]

What it does, per checkpoint (``infer_v2.check_parity`` must pass first):
  * the condition grid: cube and ship x easy, hard, insane, demon x 1x, 2x, 3x = 24 conditions; cube 80 steps from the
    ground (yq0 2), ship 64 steps from yq0 6; INT 3, CAD steady (easy, hard) or busy (insane, demon), TR steady;
  * ``--n`` candidates a condition, generated the way ``assemble_v2.generate`` does it (stage-1 path, stage-2 grid,
    ``assemble``) and played with ``assemble_v2.verify``. The random seed of a condition is the same for every
    checkpoint, so the comparison is paired by condition;
  * a failed candidate is played again without its hazards, then without any object, to say what stops it;
  * counts per candidate: objects by kind, how much of it lies within 2.5 blocks of the path, presses, tightest
    press, what stage 1 asked for;
  * ``--path-samples`` stage-1 paths a condition without stage 2 or the simulator (cheap, so many): how often the
    path has no press, presses a second, height range.
``--stage1-top-p`` is the nucleus cut of the stage-1 sampler (1.0 = no cut, the default since TASK-007; TASK-006's
first arm was 0.95), ``--decode-mode`` / ``--decode-options`` choose the stage-2 decoder (v2 by default; "legacy"
with ``--stage1-top-p 1.0`` repeats TASK-006's second arm), and ``--tag`` adds a suffix to every output name, so
one arm does not overwrite another.
Ship sections: ``ship_corridor_rate`` = candidates with a solid cell within 4 blocks of the path in at least 30%
of their columns; ``ship_framed_rate`` asks for a solid above and below the path in those columns. The summary
gives the same two rates for the real sections.
Output: ``s7_eval_summary.json`` (rates and means by mode, band and speed, the difficulty trend, failure causes,
the same counts for the real training sections), ``s7_eval_candidates_<label>.json`` (every candidate with its
layout; ``--reuse`` draws from these without generating again), ``s7_cube_samples.png``, ``s7_ship_samples.png``
(a real validation section, the best candidate of each checkpoint; bands x 1x and 2x) and ``s7_failures.png``.
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from collections import Counter, defaultdict
from multiprocessing import Pool
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from gdmaker.ir.taxonomy import UNITS_PER_SECOND  # noqa: E402
from gdmaker.learned import assemble_v2 as A  # noqa: E402
from gdmaker.learned import contract_v2 as C  # noqa: E402

MODES = ("cube", "ship")
BANDS = ("easy", "hard", "insane", "demon")
SPEEDS = ("1x", "2x", "3x")
STEPS = {"cube": 80, "ship": 64}
YQ0 = {"cube": 2, "ship": 6}
INT = 3                                     # 1..5 as in the plan; stored as INT - 1
CAD = {"easy": "steady", "hard": "steady", "insane": "busy", "demon": "busy"}
SHEET_SPEEDS = ("1x", "2x")
ORB_PAD = {i for i, a in enumerate(C.ACTS) if a.startswith(("orb_", "pad_"))}
NEAR = 10                                   # rows either side of the path's centre row = 2.5 blocks
REACH = 16                                  # rows either side of the centre row = 4 blocks (corridor measure)
CORRIDOR_SHARE = 0.30                       # share of a section's columns that must hold such a solid
NUMBERS = ("presses", "min_window_ms", "hazards", "hazards_near_path", "solids", "solid_cells",
           "solid_cells_near_path", "orbs", "pads", "portals", "vertical_blocks", "s1_presses")


# ---------------------------------------------------------------- the condition grid
def conditions(modes=MODES, bands=BANDS, speeds=SPEEDS) -> list[dict]:
    out = []
    for mode in modes:
        for band in bands:
            for speed in speeds:
                steps, yq0 = STEPS[mode], YQ0[mode]
                cond = dict(mode=C.MODES.index(mode), speed=C.SPEEDS.index(speed), band=C.BANDS.index(band), mini=0,
                            upside=0, int=INT - 1, cad=C.CADS.index(CAD[band]), tr=C.TRS.index("steady"),
                            entry=C.entry_class(yq0), length=C.length_class(steps))
                out.append(dict(index=len(out), mode=mode, band=band, speed=speed, steps=steps, yq0=yq0, cond=cond))
    return out


def seconds_of(steps: int, speed: str) -> float:
    return A.section_length(steps) / UNITS_PER_SECOND[speed]


# ---------------------------------------------------------------- one candidate in numbers
def kind(pin_type: str) -> str:
    return "hazard" if pin_type.startswith("hazard:") else pin_type


def oid_kinds(pins: C.PinIndex) -> dict[int, str]:
    return {int(oid): kind(t) for (t, _v), (oid, _ox, _oy) in pins.draw.items()}


BLOCK_CELLS = 16                            # a whole block is 4 x 4 cells


def texture(solid) -> dict:
    """How the solid cells of a [columns, rows] grid hang together: pieces (cells joined by an edge), the share of
    solid cells in pieces of at least one block's area, the share with at most one solid neighbour (specks and
    hair-thin ends) and the empty cells closed in by three or four solid ones (pinholes)."""
    solid = np.asarray(solid) > 0
    pad = np.pad(solid, 1).astype(np.int8)
    n = pad[:-2, 1:-1] + pad[2:, 1:-1] + pad[1:-1, :-2] + pad[1:-1, 2:]
    total = int(solid.sum())
    seen = np.zeros(solid.shape, bool)
    sizes = []
    for x0, y0 in zip(*np.nonzero(solid)):
        if seen[x0, y0]:
            continue
        seen[x0, y0] = True
        stack, size = [(int(x0), int(y0))], 0
        while stack:
            x, y = stack.pop()
            size += 1
            for a, b in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                if 0 <= a < solid.shape[0] and 0 <= b < solid.shape[1] and solid[a, b] and not seen[a, b]:
                    seen[a, b] = True
                    stack.append((a, b))
        sizes.append(size)
    return {"solid_pieces": len(sizes),
            "solid_cells_in_big_pieces": int(sum(v for v in sizes if v >= BLOCK_CELLS)),
            "solid_specks": int((solid & (n <= 1)).sum()), "pinholes": int((~solid & (n >= 3)).sum()),
            "solid_big_share": None if not total else round(sum(v for v in sizes if v >= BLOCK_CELLS) / total, 3),
            "solid_speck_share": None if not total else round(float((solid & (n <= 1)).sum()) / total, 3)}


def describe(mode: str, speed: str, yq0: int, dy, act, grid: dict, pins: C.PinIndex, n_rects: int) -> dict:
    """Counts that need no simulator: the same for a generated candidate and a real training section."""
    dy, act = np.asarray(dy), np.asarray(act)
    pin = np.asarray(grid["pin"])
    types = Counter(pins.types[i - 1] for i in pin[pin > 0].tolist() if 0 < i <= pins.n_type)
    kinds = Counter()
    for t, n in types.items():
        kinds[kind(t)] += n
    events = int(sum(1 for t in range(len(act)) if int(act[t]) in ORB_PAD and (t == 0 or act[t - 1] != act[t])))
    yq = np.concatenate([[yq0], C.path_rows(yq0, dy)])
    solid = np.asarray(grid["solid"]) > 0
    near = slice(C.CENTRE - NEAR, C.CENTRE + NEAR)
    deadly = [i for t, i in pins.type_id.items() if kind(t) in ("hazard", "saw")]
    # corridor measure (TASK-007): columns with a solid cell within 4 blocks of the path, and columns with one
    # both above and below it (the hitbox rows themselves never hold a solid)
    below = solid[:, C.CENTRE - REACH:C.HITBOX_ROWS[0]].any(1)
    above = solid[:, C.HITBOX_ROWS[-1] + 1:C.CENTRE + REACH + 1].any(1)
    ncol = max(len(solid), 1)
    free = int((~C.ground_mask(C.column_rows(C.path_rows(yq0, dy), len(solid)))).sum())     # cells above the ground
    return {"seconds": round(seconds_of(len(dy), speed), 3), "free_cells": free,
            **texture(solid),
            "corridor_cols_share": round(float((below | above).sum()) / ncol, 3),
            "framed_cols_share": round(float((below & above).sum()) / ncol, 3),
            "hazards": kinds["hazard"] + kinds["saw"], "solids": n_rects,
            "hazards_near_path": int(np.isin(pin[:, near], deadly).sum()),
            "solid_cells": int(solid.sum()), "solid_cells_near_path": int(solid[:, near].sum()),
            "orbs": kinds["orb"], "pads": kinds["pad"],
            "slopes": kinds["slope"],
            "portals": sum(n for k, n in kinds.items() if k.startswith("portal") or k in ("speed", "teleport")),
            "pin_types": dict(sorted(types.items())), "pin_kinds": dict(sorted(kinds.items())),
            "s1_presses": int((act == C.ACT_ID["press_start"]).sum()), "s1_orb_pad_events": events,
            "vertical_blocks": float(np.ptp(yq)) / 4}


def stop_x(layout: dict, mode: str, speed: str, fix, time_limit: float) -> float | None:
    """How far the widest search gets (dataset_v2._search's last try). None without the C++ core."""
    from gdmaker import sim
    from gdmaker.learned import dataset_v2 as D
    from gdmaker.learned import steplang as sl
    if sl._engine_name() != "cpp":
        return None
    _c, fast, _l, _s = sim._gdgen()
    _sub, built = D._built(layout, mode, speed, fix, False, False)
    goal = layout["length"]
    frontier, period, ticks = (4000, 1, int(goal) + 2400) if mode == "cube" else (4000, 2, int(goal / 1.2) + 2400)
    res = fast.FastSimulator(built).find_path(goal_x=goal, max_ticks=ticks, input_period=period,
                                              max_frontier=frontier, time_limit=time_limit, bucket=True)
    return round(float(res.max_x), 1)


def diagnose(layout: dict, mode: str, speed: str, fix, kinds_of: dict, result: dict, time_limit: float) -> dict:
    """Why a candidate fails: play it again without hazards, then with solids only."""
    hazard = lambda o: kinds_of.get(int(o[0])) in ("hazard", "saw")       # noqa: E731
    stop = result.get("max_x") if mode == "cube" else stop_x(layout, mode, speed, fix, time_limit)
    out = {"stop_x": stop, "stop_share": None if stop is None else round(min(1.0, stop / layout["length"]), 3)}
    if stop is not None:
        out["hazards_near_stop"] = sum(1 for o in layout["objects"] if hazard(o) and stop - 60 <= o[1] <= stop + 120)
    other = [o for o in layout["objects"] if not hazard(o)]
    if len(other) < len(layout["objects"]) and A.verify(dict(layout, objects=other), mode, speed, fix,
                                                        time_limit=time_limit).get("pass"):
        out["cause"] = "hazards"
    elif other and A.verify(dict(layout, objects=[]), mode, speed, fix, time_limit=time_limit).get("pass"):
        out["cause"] = "other objects"
        out["other_kinds"] = dict(Counter(kinds_of.get(int(o[0]), "?") for o in other))
    else:
        out["cause"] = "solids"
    return out


def active(mode: str, row: dict) -> bool:
    """Real play, not an empty pass: cube needs a press; ship needs a hazard or two solid rectangles. (TASK-006's
    rule, kept so that numbers compare; for ship read ``corridor`` instead.)"""
    if mode == "cube":
        return (row.get("presses") or 0) >= 1
    return row["hazards"] >= 1 or row["solids"] >= 2


def corridor(row: dict) -> bool:
    """A solid within 4 blocks of the path in at least 30% of the columns (TASK-007's ship measure)."""
    return row["corridor_cols_share"] >= CORRIDOR_SHARE


def framed(row: dict) -> bool:
    """Stricter: a solid above and a solid below the path, both within 4 blocks, in at least 30% of the columns."""
    return row["framed_cols_share"] >= CORRIDOR_SHARE


def measure(spec: dict, layout: dict, dy, act, grid: dict, pins: C.PinIndex, fix, time_limit: float) -> dict:
    mode, speed = spec["mode"], spec["speed"]
    row = {k: spec[k] for k in ("index", "mode", "band", "speed", "steps", "yq0")}
    row.update(describe(mode, speed, spec["yq0"], dy, act, grid, pins, len(layout["rects"])))
    res = A.verify(layout, mode, speed, fix, time_limit=time_limit)
    row["pass"] = bool(res.get("pass"))
    row["presses"] = res.get("presses")
    row["min_window_ms"] = None if res.get("min_window_ms") is None else round(float(res["min_window_ms"]), 1)
    row["orbs_used"], row["pads_used"] = res.get("orbs"), res.get("pads")
    if not row["pass"]:
        row.update(diagnose(layout, mode, speed, fix, oid_kinds(pins), res, time_limit))
    row["active"] = row["pass"] and active(mode, row)
    row["corridor"], row["framed"] = corridor(row), framed(row)
    if mode == "cube":
        presses = row["presses"] if row["pass"] and row["presses"] is not None else row["s1_presses"]
        row["empty_flat"] = row["vertical_blocks"] == 0 or presses == 0
    row["layout"] = {"rects": [[float(v) for v in r] for r in layout["rects"]],
                     "objects": [[int(o[0]), float(o[1]), float(o[2]), float(o[3]), bool(o[4]), bool(o[5]), o[6]]
                                 for o in layout["objects"]],
                     "spawn_y": float(layout["spawn_y"]), "length": float(layout["length"])}
    row["dy"], row["act"] = np.asarray(dy).tolist(), np.asarray(act).tolist()
    return row


# ---------------------------------------------------------------- generation (worker processes)
_MODELS: dict = {}


def _models(folder: str):
    if folder not in _MODELS:
        from gdmaker.learned import infer_v2 as I
        _cfg, stage1, stage2, pins = I.load_models(folder)      # stage 2 knows the loss weight it was trained with
        _MODELS[folder] = (stage1, stage2, pins)
    return _MODELS[folder]


def generate_condition(job) -> list[dict]:
    """``n`` candidates of one condition, in assemble_v2.generate's order: all paths first, then each grid."""
    folder, spec, seed, n, time_limit, top_p, decode_mode, decode_options = job
    from gdmaker.learned import infer_v2 as I
    stage1, stage2, pins = _models(folder)
    rng = np.random.default_rng([seed, spec["index"]])
    paths = [stage1.sample(spec["cond"], spec["yq0"], spec["steps"], rng, top_p=top_p) for _ in range(n)]
    rows = []
    for k, p in enumerate(paths):
        g = I.decode_section(stage2, spec["cond"], p["yq"], p["act"], 2 * spec["steps"], batch=1, rng=rng,
                             mode=decode_mode, options=decode_options)
        grid = {key: v[0] for key, v in g.items()}
        layout = A.assemble(grid, spec["yq0"], p["dy"], pins)
        row = measure(spec, layout, p["dy"], p["act"], grid, pins, (True, True), time_limit)
        row["candidate"] = k
        rows.append(row)
    return rows


def path_condition(job) -> dict:
    """``n`` stage-1 paths of one condition, no stage 2 and no simulator."""
    folder, spec, seed, n, top_p = job
    stage1, _stage2, _pins = _models(folder)
    rng = np.random.default_rng([seed, 1000 + spec["index"]])
    sec = seconds_of(spec["steps"], spec["speed"])
    presses, height, events = [], [], []
    for _ in range(n):
        p = stage1.sample(spec["cond"], spec["yq0"], spec["steps"], rng, top_p=top_p)
        act = np.asarray(p["act"])
        presses.append(int((act == C.ACT_ID["press_start"]).sum()))
        height.append(float(np.ptp(np.concatenate([[spec["yq0"]], p["yq"]]))) / 4)
        events.append(int(sum(1 for t in range(len(act)) if int(act[t]) in ORB_PAD and (t == 0 or act[t - 1] != act[t]))))
    return dict({k: spec[k] for k in ("index", "mode", "band", "speed")}, paths=n, seconds=round(sec, 3),
                presses=presses, vertical_blocks=height, orb_pad_events=events)


def path_summary(rows: list[dict]) -> dict:
    """Stage 1 alone, per mode by band and by speed: the share of paths with no press, with no height change,
    presses a second, height range in blocks, orb and pad events a path."""
    def group(rs):
        presses = [v for r in rs for v in r["presses"]]
        rate = [v / r["seconds"] for r in rs for v in r["presses"]]
        height = [v for r in rs for v in r["vertical_blocks"]]
        events = [v for r in rs for v in r["orb_pad_events"]]
        return {"paths": len(presses), "zero_press_share": round(sum(v == 0 for v in presses) / len(presses), 3),
                "flat_share": round(sum(v == 0 for v in height) / len(height), 3),
                "presses_per_second": _mean(rate), "vertical_blocks": _mean(height),
                "orb_pad_events_per_path": _mean(events)}
    out = {}
    for mode in sorted({r["mode"] for r in rows}):
        mine = [r for r in rows if r["mode"] == mode]
        bands = {b: group([r for r in mine if r["band"] == b]) for b in BANDS if any(r["band"] == b for r in mine)}
        out[mode] = {"all": group(mine), "by_band": bands,
                     "by_speed": {sp: group([r for r in mine if r["speed"] == sp]) for sp in SPEEDS
                                  if any(r["speed"] == sp for r in mine)},
                     "rank_correlation_with_band_order": {
                         k: spearman([bands[b][k] for b in BANDS if b in bands])
                         for k in ("zero_press_share", "presses_per_second", "vertical_blocks")}}
    return out


# ---------------------------------------------------------------- summaries
def _mean(xs):
    xs = [x for x in xs if x is not None]
    return None if not xs else round(float(np.mean(xs)), 3)


def _median(xs):
    xs = [x for x in xs if x is not None]
    return None if not xs else round(float(statistics.median(xs)), 3)


def rates(rows: list[dict]) -> dict:
    """Pass rates of a group of candidates. ``best_of_n`` counts conditions, the rest count candidates."""
    if not rows:
        return {"candidates": 0}
    by_cond = defaultdict(list)
    for r in rows:
        by_cond[r["index"]].append(r)
    cube = [r for r in rows if r["mode"] == "cube"]
    out = {"candidates": len(rows), "conditions": len(by_cond),
           "raw_pass_rate": round(sum(r["pass"] for r in rows) / len(rows), 3),
           "best_of_n_pass_rate": round(sum(any(r["pass"] for r in c) for c in by_cond.values()) / len(by_cond), 3),
           "active_pass_rate": round(sum(r["active"] for r in rows) / len(rows), 3),
           "best_of_n_active_pass_rate": round(sum(any(r["active"] for r in c) for c in by_cond.values())
                                               / len(by_cond), 3)}
    if cube:
        out["empty_flat_rate"] = round(sum(r["empty_flat"] for r in cube) / len(cube), 3)
    ship = [r for r in rows if r["mode"] == "ship"]
    if ship and "corridor" in ship[0]:
        for name in ("corridor", "framed"):
            out[f"ship_{name}_rate"] = round(sum(r[name] for r in ship) / len(ship), 3)
            out[f"ship_{name}_pass_rate"] = round(sum(r[name] and r["pass"] for r in ship) / len(ship), 3)
    # every candidate, passing or not: what the model draws
    for k in ("solid_cells", "solid_cells_near_path", "hazards", "hazards_near_path", "solid_pieces", "pinholes"):
        if k in rows[0]:
            out[f"all.{k}_per_second"] = _mean([r[k] / r["seconds"] for r in rows])
    if "solid_specks" in rows[0]:
        cells = max(sum(r["solid_cells"] for r in rows), 1)
        out["all.solid_share_of_free_cells"] = round(sum(r["solid_cells"] for r in rows)
                                                     / max(sum(r["free_cells"] for r in rows), 1), 4)
        out["all.solid_big_share"] = round(sum(r["solid_cells_in_big_pieces"] for r in rows) / cells, 3)
        out["all.solid_speck_share"] = round(sum(r["solid_specks"] for r in rows) / cells, 3)
    return out


def play_stats(rows: list[dict]) -> dict:
    """Means and medians over the active passing candidates of a group, and their pins by kind and type."""
    good = [r for r in rows if r["active"]]
    out = {"active_passing": len(good)}
    for k in NUMBERS:
        out[k] = {"mean": _mean([r.get(k) for r in good]), "median": _median([r.get(k) for r in good])}
    out["presses_per_second"] = _mean([r["presses"] / r["seconds"] for r in good if r.get("presses") is not None])
    for k in ("hazards", "hazards_near_path", "solid_cells", "solid_cells_near_path"):
        out[f"{k}_per_second"] = _mean([r[k] / r["seconds"] for r in good])
    for name in ("pin_kinds", "pin_types"):
        total = Counter()
        for r in good:
            total.update(r.get(name) or {})
        out[name] = dict(total.most_common())
    out["orbs_used"] = sum(r.get("orbs_used") or 0 for r in good)
    out["pads_used"] = sum(r.get("pads_used") or 0 for r in good)
    return out


def spearman(values: list) -> float | None:
    """Rank correlation of a list with its own order (1 = rises all the way, -1 = falls). None if a value is missing
    or all are equal."""
    if any(v is None for v in values) or len(set(values)) < 2:
        return None
    rank = np.argsort(np.argsort(values)).astype(float)
    for v in set(values):                                   # ties share their mean rank
        idx = [i for i, x in enumerate(values) if x == v]
        rank[idx] = np.mean(rank[idx])
    order = np.arange(len(values), dtype=float)
    return round(float(np.corrcoef(order, rank)[0, 1]), 2)


def difficulty(rows: list[dict], bands=BANDS) -> dict:
    """Does a harder band asked for give harder play? Per mode, the band means in the order asked, and the rank
    correlation of each with that order. ``all`` = every candidate, ``passing`` = active passing ones."""
    out = {}
    for mode in sorted({r["mode"] for r in rows}):
        table, mine = {}, [r for r in rows if r["mode"] == mode]
        for band in bands:
            rs = [r for r in mine if r["band"] == band]
            good = [r for r in rs if r["active"]]
            table[band] = {
                "all.s1_presses_per_second": _mean([r["s1_presses"] / r["seconds"] for r in rs]),
                "all.hazards_per_second": _mean([r["hazards"] / r["seconds"] for r in rs]),
                "all.hazards_near_path_per_second": _mean([r["hazards_near_path"] / r["seconds"] for r in rs]),
                "all.solid_cells_per_second": _mean([r["solid_cells"] / r["seconds"] for r in rs]),
                "all.solid_cells_near_path_per_second": _mean([r["solid_cells_near_path"] / r["seconds"]
                                                               for r in rs]),
                "all.vertical_blocks": _mean([r["vertical_blocks"] for r in rs]),
                "all.raw_pass_rate": _mean([float(r["pass"]) for r in rs]),
                "passing.presses_per_second": _mean([r["presses"] / r["seconds"] for r in good
                                                     if r.get("presses") is not None]),
                "passing.hazards_per_second": _mean([r["hazards"] / r["seconds"] for r in good]),
                "passing.min_window_ms_median": _median([r.get("min_window_ms") for r in good])}
        keys = list(next(iter(table.values())))
        out[mode] = {"by_band": table,
                     "rank_correlation_with_band_order": {k: spearman([table[b][k] for b in bands]) for k in keys}}
    return out


def failures(rows: list[dict]) -> dict:
    bad = [r for r in rows if not r["pass"]]
    out = {"failed": len(bad), "causes": dict(Counter(r.get("cause", "?") for r in bad).most_common()),
           "by_mode": {m: dict(Counter(r.get("cause", "?") for r in bad if r["mode"] == m).most_common())
                       for m in sorted({r["mode"] for r in bad})},
           "mean_stop_share": _mean([r.get("stop_share") for r in bad]),
           "mean_hazards_near_stop": _mean([r.get("hazards_near_stop") for r in bad]),
           "other_object_kinds": dict(sum((Counter(r.get("other_kinds", {})) for r in bad), Counter()))}
    cube = [r for r in rows if r["mode"] == "cube"]
    out["stage1_vs_stage2_cube"] = {
        "what": "stage 1 asks, stage 2 draws: orb or pad events on the path against orbs and pads drawn, and "
                "against orbs and pads the simulator's own path used (passing candidates)",
        "s1_orb_pad_events": sum(r["s1_orb_pad_events"] for r in cube),
        "orbs_and_pads_drawn": sum(r["orbs"] + r["pads"] for r in cube),
        "orbs_and_pads_used": sum((r.get("orbs_used") or 0) + (r.get("pads_used") or 0) for r in cube)}
    return out


def summarise(rows: list[dict]) -> dict:
    slim = [{k: v for k, v in r.items() if k not in ("layout", "dy", "act", "pin_types")} for r in rows]
    out = {"overall": dict(rates(rows), **play_stats(rows)), "by_mode": {}, "by_band": {}, "by_speed": {}}
    for mode in sorted({r["mode"] for r in rows}):
        mine = [r for r in rows if r["mode"] == mode]
        out["by_mode"][mode] = dict(rates(mine), **play_stats(mine))
        out["by_band"][mode] = {b: dict(rates(rs), **play_stats(rs)) for b in BANDS
                                if (rs := [r for r in mine if r["band"] == b])}
        out["by_speed"][mode] = {s: rates(rs) for s in SPEEDS if (rs := [r for r in mine if r["speed"] == s])}
    out["difficulty"] = difficulty(rows)
    out["failures"] = failures(rows)
    out["candidates"] = slim
    return out


# ---------------------------------------------------------------- the real sections
def _shards(data: Path, split: str | None = None):
    from gdmaker.learned import dataset_v2 as D
    for f in sorted(data.glob("*.npz")):
        if split and not f.name.startswith(split):
            continue
        with np.load(f) as z:
            arr = {k: z[k] for k in z.files}
        for j in range(len(arr["yq0"])):
            yield f.name, j, D.unpack(arr, j)


def reference(data: Path, pins: C.PinIndex) -> dict:
    """The same simulator-free counts for the exported real sections (train and val), per mode and band."""
    groups = defaultdict(list)
    for _name, _j, e in _shards(data):
        c = dict(zip(C.COND_FIELDS, e["cond"]))
        mode, speed = C.MODES[c["mode"]], C.SPEEDS[c["speed"]]
        d = describe(mode, speed, e["yq0"], e["dy"], e["act"], e["grid"], pins, 0)
        groups[(mode, C.BANDS[c["band"]])].append(d)
    out = {"what": "exported real sections, train and val, counted from their labels (no simulator; presses are "
                   "the press starts on the played path; solids are cells, not rectangles). The export kept only "
                   "15% of the cube sections without a press, so zero_press_share is that of the training set, "
                   "not of rated levels"}
    for mode in MODES:
        out[mode] = {}
        for band in C.BANDS:
            ds = groups.get((mode, band), [])
            if not ds:
                continue
            kinds = Counter()
            for d in ds:
                kinds.update(d["pin_kinds"])
            out[mode][band] = {
                "sections": len(ds), "presses_per_second": _mean([d["s1_presses"] / d["seconds"] for d in ds]),
                "hazards_per_second": _mean([d["hazards"] / d["seconds"] for d in ds]),
                "zero_press_share": round(sum(d["s1_presses"] == 0 for d in ds) / len(ds), 3),
                "hazards_near_path_per_second": _mean([d["hazards_near_path"] / d["seconds"] for d in ds]),
                "solid_cells_per_second": _mean([d["solid_cells"] / d["seconds"] for d in ds]),
                "solid_cells_near_path_per_second": _mean([d["solid_cells_near_path"] / d["seconds"] for d in ds]),
                "vertical_blocks": _mean([d["vertical_blocks"] for d in ds]),
                "solid_share_of_free_cells": round(sum(d["solid_cells"] for d in ds)
                                                   / max(sum(d["free_cells"] for d in ds), 1), 4),
                "solid_pieces_per_second": _mean([d["solid_pieces"] / d["seconds"] for d in ds]),
                "pinholes_per_second": _mean([d["pinholes"] / d["seconds"] for d in ds]),
                "solid_big_share": round(sum(d["solid_cells_in_big_pieces"] for d in ds)
                                         / max(sum(d["solid_cells"] for d in ds), 1), 3),
                "solid_speck_share": round(sum(d["solid_specks"] for d in ds)
                                           / max(sum(d["solid_cells"] for d in ds), 1), 3),
                "corridor_rate": round(sum(corridor(d) for d in ds) / len(ds), 3),
                "framed_rate": round(sum(framed(d) for d in ds) / len(ds), 3),
                "orbs_per_section": _mean([d["orbs"] for d in ds]), "pads_per_section": _mean([d["pads"] for d in ds]),
                "portals_per_section": _mean([d["portals"] for d in ds]),
                "pin_kinds": dict(kinds.most_common())}
        asked = [b for b in BANDS if b in out[mode]]
        out[mode]["rank_correlation_with_band_order"] = {
            k: spearman([out[mode][b][k] for b in asked]) for k in ("presses_per_second", "hazards_per_second")}
    return out


def real_pick(data: Path, pins: C.PinIndex, mode: str, band: str, speed: str, time_limit: float) -> dict | None:
    """One validation section of that mode and band, cut to the grid's length: that speed if there is one, with
    presses and hazards in the part shown, as close to the grid's length as possible; the first of the six best
    that the simulator passes after the cut."""
    want, found = STEPS[mode], []
    for name, j, e in _shards(data, "val"):
        c = dict(zip(C.COND_FIELDS, e["cond"]))
        if C.MODES[c["mode"]] != mode or C.BANDS[c["band"]] != band or c["mini"] or c["upside"]:
            continue
        n = min(want, len(e["dy"]))
        pressed = int((np.asarray(e["act"][:n]) == C.ACT_ID["press_start"]).sum()) >= 1
        drawn = int((np.asarray(e["grid"]["pin"][:2 * n]) > 0).sum()) >= 1
        found.append(((C.SPEEDS[c["speed"]] != speed, not pressed, not drawn, len(e["dy"]) < want,
                       abs(len(e["dy"]) - want), name, j), e, c))
    first = None
    for _key, e, c in sorted(found, key=lambda f: f[0])[:6]:
        n = min(want, len(e["dy"]))
        grid = {k: v[:2 * n] for k, v in e["grid"].items()}
        layout = A.assemble(grid, e["yq0"], e["dy"][:n], pins)
        real_speed = C.SPEEDS[c["speed"]]
        row = describe(mode, real_speed, e["yq0"], e["dy"][:n], e["act"][:n], grid, pins, len(layout["rects"]))
        res = A.verify(layout, mode, real_speed, e["fix"], time_limit=time_limit)
        row.update({"pass": bool(res.get("pass")), "presses": res.get("presses"),
                    "min_window_ms": res.get("min_window_ms"), "speed": real_speed, "layout": layout,
                    "note": f"first {n} of {len(e['dy'])} steps" if n < len(e["dy"]) else f"{n} steps"})
        if row["pass"]:
            return row
        row["cause"] = "the cut"
        first = first or row
    return first


# ---------------------------------------------------------------- pictures
def _title(who: str, band: str, speed: str, r: dict | None) -> tuple[str, str]:
    if r is None:
        return f"{who} | {band} {speed}", "nothing to show"
    win = "-" if r.get("min_window_ms") is None else f"{r['min_window_ms']:.0f} ms"
    state = "PASS" if r.get("pass") else f"FAIL ({r.get('cause', '?')}; the search stops at x={r.get('stop_x')})"
    return (f"{who} | {band} {speed} | {state}" + (f" | {r['note']}" if r.get("note") else ""),
            f"presses {r.get('presses')}, hazards {r['hazards']} ({r['hazards_near_path']} within 2.5 blocks of the "
            f"path), solids {r['solids']}, orbs {r['orbs']}, pads {r['pads']}, min window {win}")


def best_candidate(rows: list[dict], spec: dict) -> dict | None:
    """The candidate assemble_v2.generate would keep; an active one first; if none passes, the one that got furthest."""
    mine = [r for r in rows if r["index"] == spec["index"]]
    passing = [r for r in mine if r["pass"]]
    if passing:
        sec = seconds_of(spec["steps"], spec["speed"])
        return max(passing, key=lambda r: (r["active"], A._score(r, spec["cond"], sec)))
    return max(mine, key=lambda r: r.get("stop_share") or 0, default=None)


def tile_width(mode: str) -> int:
    return int(A.section_length(STEPS[mode]) * 0.5) + 170


def _tile(layout: dict | None, mode: str, speed: str, title: tuple[str, str], path: Path, marks=None):
    """A picture of one section on a canvas of the grid's full width, so an empty section looks empty, not short."""
    from PIL import Image, ImageDraw

    from gdmaker.data.sections import layout_level
    from gdmaker.render import render_level
    width = tile_width(mode)
    if layout is None:
        img = Image.new("RGB", (width, 34), (255, 255, 255))
    else:
        render_level(layout_level(layout, mode, speed), path, scale=0.5, row_width_px=width, marks=marks)
        drawn = Image.open(path).convert("RGB")
        drawn.load()
        path.unlink()
        img = Image.new("RGB", (max(width, drawn.width), drawn.height + 34), (255, 255, 255))
        img.paste(drawn, (0, 34))
        if drawn.width < width - 4:                                 # nothing was drawn to the right of here
            ImageDraw.Draw(img).text((drawn.width + 8, 34 + drawn.height // 2), "(empty to the end)",
                                     fill=(150, 150, 150))
    d = ImageDraw.Draw(img)
    d.text((4, 2), title[0], fill=(0, 0, 0) if "FAIL" not in title[0] else (170, 0, 0))
    d.text((4, 17), title[1], fill=(70, 70, 70))
    return img


def sample_sheet(mode: str, specs: list[dict], runs: dict, reals: dict, out: Path, name: str, note: str = "") -> None:
    from PIL import Image, ImageDraw
    cells = {}
    for band in BANDS:
        for speed in SHEET_SPEEDS:
            spec = next(s for s in specs if (s["mode"], s["band"], s["speed"]) == (mode, band, speed))
            tiles, k = [], 0
            real = reals.get((mode, band, speed))
            entries = [("real section (validation)", real, real["speed"] if real else speed)]
            entries += [(f"generated: {label}", best_candidate(rows, spec), speed) for label, rows in runs.items()]
            for who, r, sp in entries:
                marks = None if r is None or r.get("pass", True) or r.get("stop_x") is None else [(r["stop_x"],
                                                                                                    "stops")]
                tiles.append(_tile(None if r is None else r["layout"], mode, sp, _title(who, band, sp, r),
                                   out / f"_tile_{mode}_{band}_{speed}_{k}.png", marks))
                k += 1
            cells[(band, speed)] = tiles
    col_w = max(t.width for ts in cells.values() for t in ts) + 16
    row_h = {b: max(sum(t.height + 6 for t in cells[(b, s)]) for s in SHEET_SPEEDS) + 18 for b in BANDS}
    sheet = Image.new("RGB", (col_w * len(SHEET_SPEEDS) + 8, sum(row_h.values()) + 44), (255, 255, 255))
    d = ImageDraw.Draw(sheet)
    per = max(1, len(next(iter(runs.values()))) // len(specs)) if runs else 0
    d.text((8, 8), f"s7 free generation, {mode}. Per band (rows) and speed (columns): a real validation "
                   f"section, then the best of {per} candidates of each checkpoint.{note}", fill=(0, 0, 0))
    d.text((8, 22), "Generated: stage-1 path -> stage-2 grid -> assembled -> played by the simulator. "
                    "FAIL = no candidate of that condition passed; the one that got furthest is shown.",
           fill=(0, 0, 0))
    y = 44
    for band in BANDS:
        for i, speed in enumerate(SHEET_SPEEDS):
            yy = y
            for t in cells[(band, speed)]:
                sheet.paste(t, (8 + i * col_w, yy))
                yy += t.height + 6
        y += row_h[band]
        d.line([(0, y - 10), (sheet.width, y - 10)], fill=(190, 190, 190))
    sheet.save(out / name)


def failure_sheet(runs: dict, out: Path, name: str, per_run: int = 6) -> None:
    from PIL import Image, ImageDraw
    tiles = []
    for label, rows in runs.items():
        bad = sorted((r for r in rows if not r["pass"]), key=lambda r: (r["mode"], r.get("cause", ""), r["index"]))
        seen, picked = Counter(), []
        for r in bad:                                    # at most two a cause and mode, so every cause is shown
            key = (r["mode"], r.get("cause"))
            if seen[key] < 2 and len(picked) < per_run:
                seen[key] += 1
                picked.append(r)
        for k, r in enumerate(picked):
            marks = None if r.get("stop_x") is None else [(r["stop_x"], "stops")]
            tiles.append(_tile(r["layout"], r["mode"], r["speed"], _title(f"{label} {r['mode']}", r["band"],
                               r["speed"], r), out / f"_fail_{label}_{k}.png", marks))
    if not tiles:
        return
    sheet = Image.new("RGB", (max(t.width for t in tiles) + 16, sum(t.height + 8 for t in tiles) + 30),
                      (255, 255, 255))
    ImageDraw.Draw(sheet).text((8, 8), "s7 free generation: failed candidates. Cause = what had to be removed for the "
                                       "simulator to pass (hazards; other objects; or solids alone block).",
                               fill=(0, 0, 0))
    y = 30
    for t in tiles:
        sheet.paste(t, (8, y))
        y += t.height + 8
    sheet.save(out / name)


# ---------------------------------------------------------------- main
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--checkpoint", action="append", metavar="LABEL=FOLDER",
                    help="default: pilot=runs/astra/trained and pin16=runs/astra/trained16")
    ap.add_argument("--n", type=int, default=4, help="candidates a condition")
    ap.add_argument("--path-samples", type=int, default=50, help="stage-1 paths a condition, no simulator; 0 = skip")
    ap.add_argument("--seed", type=int, default=20261218)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--time-limit", type=float, default=20.0, help="seconds a simulator search may take")
    ap.add_argument("--data", default=str(ROOT / "data" / "learned" / "s7_v1"))
    ap.add_argument("--out", default=str(ROOT / ".agent-workflow" / "deliverables" / "TASK-007"),
                    help="TASK-006's own results are in deliverables/TASK-006 and were made with the legacy decoder")
    ap.add_argument("--reuse", action="store_true", help="read s7_eval_candidates_<label>.json instead of generating")
    ap.add_argument("--stage1-top-p", type=float, default=1.0,
                    help="nucleus cut of the stage-1 sampler (1.0 = none, infer_v2's default since TASK-007; "
                         "TASK-006's first arm used 0.95)")
    ap.add_argument("--decode-mode", default="v2", choices=("v2", "legacy"),
                    help="stage-2 decoder (infer_v2.Stage2.decode_chunk); legacy = TASK-006's")
    ap.add_argument("--decode-options", default="", help='JSON over infer_v2.DECODE_V2, e.g. {"nms_r": 2}')
    ap.add_argument("--tag", default="", help="suffix for every output name, e.g. topp1")
    args = ap.parse_args(argv)
    from gdmaker.learned import infer_v2 as I
    pairs = args.checkpoint or ["pilot=runs/astra/trained", "pin16=runs/astra/trained16"]
    checkpoints = {p.split("=", 1)[0]: str((ROOT / p.split("=", 1)[1]).resolve()) for p in pairs}
    out, data = Path(args.out), Path(args.data)
    out.mkdir(parents=True, exist_ok=True)
    if not (out / ".gitignore").exists():
        (out / ".gitignore").write_text("*\n", encoding="utf-8")
    specs = conditions()
    t0 = time.time()
    tag = f"_{args.tag}" if args.tag else ""
    decode_options = json.loads(args.decode_options) if args.decode_options else None
    if decode_options and (args.decode_mode != "v2" or set(decode_options) - set(I.DECODE_V2)):
        ap.error(f"--decode-options are those of the v2 decoder: {sorted(I.DECODE_V2)}")       # before any work
    summary = {"task": "TASK-007", "what": "free generation from trained s7 checkpoints, local CPU",
               "stage1_top_p": args.stage1_top_p, "decode_mode": args.decode_mode,
               "decode_options": (dict(I.DECODE_V2, **(decode_options or {})) if args.decode_mode == "v2" else None),
               "seed": args.seed, "candidates_per_condition": args.n, "time_limit_s": args.time_limit,
               "grid": {"modes": MODES, "bands": BANDS, "speeds": SPEEDS, "steps": STEPS, "yq0": YQ0, "INT": INT,
                        "CAD": CAD, "TR": "steady"},
               "definitions": {
                   "raw_pass_rate": "candidates the simulator can finish / all candidates",
                   "best_of_n_pass_rate": "conditions with at least one passing candidate / conditions",
                   "active_pass_rate": "passing candidates with real play / all candidates (cube: at least one "
                                       "required press; ship: at least one hazard or two solid rectangles)",
                   "empty_flat_rate": "cube candidates whose path never changes height or that have no press "
                                      "(the simulator's presses if it passed, else stage 1's) / cube candidates",
                   "ship_corridor_rate": "ship candidates with a solid cell within 4 blocks of the path in at "
                                         "least 30% of their columns / ship candidates (pass or not); "
                                         "ship_corridor_pass_rate counts only those that also pass",
                   "ship_framed_rate": "the same with a solid above AND below the path in those columns",
                   "all.*_per_second": "mean over every candidate of the group, passing or not",
                   "solid_share_of_free_cells": "solid cells / cells above the ground in the path's window (does "
                                                "not depend on how high the path runs, unlike cells a second)",
                   "solid_big_share": "solid cells in pieces of at least 16 cells (one block) / solid cells; "
                                      "solid_speck_share: solid cells with at most one solid neighbour / solid cells",
                   "failure causes": "hazards = passes once hazards and saws are removed; other objects = passes "
                                     "with solids only; solids = fails with solids only"},
               "checkpoints": {}}
    runs, pins = {}, None
    for label, folder in checkpoints.items():
        parity = I.check_parity(folder)
        if not parity["ok"]:
            raise SystemExit(f"{label}: local inference does not match the trainer ({parity}); not evaluated")
        cfg = json.loads((Path(folder) / "model_config.json").read_text(encoding="utf-8"))
        pins = C.PinIndex(cfg["pins"])
        cache = out / f"s7_eval_candidates_{label}{tag}.json"
        t1 = time.time()
        if args.reuse and cache.exists():
            rows = json.loads(cache.read_text(encoding="utf-8"))
        else:
            jobs = [(folder, s, args.seed, args.n, args.time_limit, args.stage1_top_p, args.decode_mode,
                     decode_options) for s in specs]
            rows = []
            with Pool(args.workers) as pool:
                for k, part in enumerate(pool.imap_unordered(generate_condition, jobs), 1):
                    rows += part
                    print(f"{label}: condition {k}/{len(jobs)} ({part[0]['mode']} {part[0]['band']} "
                          f"{part[0]['speed']}: {sum(r['pass'] for r in part)}/{len(part)} pass)", flush=True)
            rows.sort(key=lambda r: (r["index"], r["candidate"]))
            cache.write_text(json.dumps(rows), encoding="utf-8")
        runs[label] = rows
        summary["checkpoints"][label] = dict(folder=str(Path(folder).relative_to(ROOT)).replace("\\", "/"),
                                             parity=parity, trained=I.training_of(folder),
                                             seconds=round(time.time() - t1), **summarise(rows))
        if args.path_samples:
            pcache = out / f"s7_eval_paths_{label}{tag}.json"
            if args.reuse and pcache.exists():
                prow = json.loads(pcache.read_text(encoding="utf-8"))
            else:
                with Pool(args.workers) as pool:
                    prow = pool.map(path_condition, [(folder, s, args.seed, args.path_samples, args.stage1_top_p)
                                                     for s in specs])
                pcache.write_text(json.dumps(prow), encoding="utf-8")
            summary["checkpoints"][label]["stage1_paths_alone"] = dict(
                what=f"{args.path_samples} stage-1 paths a condition, no stage 2, no simulator", **path_summary(prow))
        o = summary["checkpoints"][label]["overall"]
        print(f"{label}: raw pass {o['raw_pass_rate']}, best of {args.n} {o['best_of_n_pass_rate']}, "
              f"active pass {o['active_pass_rate']}", flush=True)
    labels = list(runs)
    summary["paired_by_condition"] = [
        dict({k: s[k] for k in ("mode", "band", "speed")},
             **{f"{lb}_passes": sum(r["pass"] for r in runs[lb] if r["index"] == s["index"]) for lb in labels},
             **{f"{lb}_active": sum(r["active"] for r in runs[lb] if r["index"] == s["index"]) for lb in labels})
        for s in specs]
    reals = {}
    if data.is_dir() and pins is not None:
        summary["reference_real_sections"] = reference(data, pins)
        reals = {(m, b, s): real_pick(data, pins, m, b, s, args.time_limit)
                 for m in MODES for b in BANDS for s in SHEET_SPEEDS}
        summary["real_sections_shown"] = {
            f"{m} {b} {s}": None if r is None else {k: v for k, v in r.items() if k not in ("layout", "pin_types")}
            for (m, b, s), r in reals.items()}
    else:
        summary["reference_real_sections"] = None
    summary["seconds"] = round(time.time() - t0)
    (out / f"s7_eval_summary{tag}.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    note = f" Stage-1 top_p = {args.stage1_top_p}; stage-2 decoder: {args.decode_mode}."
    for mode in MODES:
        sample_sheet(mode, specs, runs, reals, out, f"s7_{mode}_samples{tag}.png", note)
    failure_sheet(runs, out, f"s7_failures{tag}.png")
    print(f"done in {round(time.time() - t0)} s -> {out}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
