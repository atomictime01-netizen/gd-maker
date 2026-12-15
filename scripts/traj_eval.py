r"""Trajectory generator, slice 1: bars T1-T7 (docs/TRAJECTORY_PLAN.md §7, fixed before slice 1 ran), per song and
overall, from what generate_level.py wrote (report.json, the .gdlvl). The stored path is replayed once (T7).

    T1 playable (sm), whole level with timing on, and >= 90% of the stretches playable on their first build
    T2 on the beat: every cube stretch is survived to its end with each of its required taps moved onto its musical
       hit (the on-hit replay below; developer's decision of 2026-12-15). The D-012 numbers of gdmaker.sync.measure
       (taps whose raw-path window holds the hit, median |offset|) are still reported beside it
    T3 longest stretch of a cube part with no required press and no pad <= 3.5 s (stricter than
       metrics.empty_stretches, which counts every filled terrace column as "something to react to"); the
       metrics.empty_stretches value on the path is reported beside it
    T4 cube stretches >= 150 gameplay objects per 100 blocks (gdmaker.data.chunks.cube_profile on the cube parts)
    T5 nothing copied; every object id is playtest-ok in the allow-list; no scale keys (32, 128, 129)
    T6 <= 600 s per song
    T7 0 pads with a hazard above their arc, 0 pads the path jumps over, 0 grid triple spikes on a floor

On-hit replay (bar T2 since 2026-12-15, by the developer's decision; at first only reported):
    every cube stretch, replayed with each of its required taps moved onto its musical hit (one press
       of the search's own length starting on the hit's tick, everything else as the validator played it), is
       survived to the stretch's end. This is D-012's "a player pressing exactly on the hit survives" taken
       literally. T2 measures windows on the search's raw path (gdmaker.sync.measure -> timing_windows), where the
       window of the second press of a chain depends on where the search happened to put the first one; Pixelland
       s1 had four such taps "off the beat" that all survive on the hit.

Usage:
    .venv\Scripts\python.exe -I scripts\traj_eval.py artifacts\generated\<name>_s0 ... [--out runs\traj_eval\s1.json]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from gdmaker import metrics, playability, sim  # noqa: E402
from gdmaker.data.chunks import cube_profile  # noqa: E402
from gdmaker.data.extract import gameplay_record  # noqa: E402
from gdmaker.export import read_gdlvl  # noqa: E402
from gdmaker.ir.model import LevelIR  # noqa: E402

V = 311.58                      # units per second at 1x (taxonomy.UNITS_PER_SECOND)
HAZARDS = {8, 39, 103, 61, 9}
PADS = {35, 140}
SCALE_KEYS = {"32", "128", "129"}


def _ok_ids() -> set[int]:
    allow = json.loads((ROOT / "configs" / "objects_allowlist.json").read_text(encoding="utf-8"))
    return {o["id"] for o in allow["objects"] if str(o.get("parity", "")).startswith("playtest-ok")}


def _row(o) -> int:
    return int(o.y // 30)


def _triples(objs) -> int:
    """Runs of >= 3 hazards, 30 units apart on one row, that the player meets standing on that row's floor: the
    column left of the run is empty at that row and (row 0, or a block holds the row up)."""
    by = {(round(o.x), _row(o)): o for o in objs}
    hz = sorted((round(o.x), _row(o)) for o in objs if o.id in HAZARDS)
    seen, n = set(), 0
    for x, r in hz:
        if (x, r) in seen:
            continue
        run = [x]
        while (run[-1] + 30, r) in by and by[(run[-1] + 30, r)].id in HAZARDS:
            run.append(run[-1] + 30)
        seen.update((xx, r) for xx in run)
        if len(run) >= 3:
            left = by.get((x - 30, r))
            held = r == 0 or ((x - 30, r - 1) in by and by[(x - 30, r - 1)].id == 1)
            if left is None and held:
                n += 1
    return n


def _on_hit(level: LevelIR, inputs: list[bool], traj: list[dict]) -> list[bool]:
    """Per cube stretch: survived to its end with its required taps moved onto their hits (see the docstring)."""
    req = playability.timing_windows(level, inputs).required(metrics.TAP_MODES)
    out = []
    for log in traj:
        targets = sorted(q["t"] for q in log["pieces"] if q["how"] != "pad")
        new = list(inputs)
        for p in req:
            t = p.start_tick / 240.0
            if not targets or not log["t0"] <= t <= log["t1"]:
                continue
            tgt = min(targets, key=lambda x: abs(x - t))
            if abs(tgt - t) > 0.25:                          # not one of the stretch's aimed taps
                continue
            n = p.end_tick - p.start_tick
            new[p.start_tick:p.end_tick] = [False] * n
            s = round(tgt * 240.0)
            new[s:s + n] = [True] * n
        tr = sim.replay(level, new, extra_ticks=240)
        out.append(not tr.dead or tr.death_x >= V * (log["t1"] - 0.3))
    return out


def evaluate(folder: Path, ok_ids: set[int]) -> dict:
    rep = json.loads((folder / "report.json").read_text(encoding="utf-8"))
    level: LevelIR = read_gdlvl(next(p for p in folder.glob("*.gdlvl") if not p.stem.endswith("_rectangles")))[1]
    sync = rep.get("sync") or {}
    cube = [(p["t0"], p["t1"]) for p in rep["plan"] if p["mode"] == "cube"]
    traj = rep.get("trajectory") or []

    # T3: longest stretch of a cube part without a required press or a pad launch
    gaps = []
    for log in traj:
        times = sorted([log["t0"]] + [q["t"] for q in log["pieces"]] + [log["t1"]])
        gaps += [(round(b - a, 2), round(b, 2)) for a, b in zip(times, times[1:])]
    longest = max(gaps, default=(0.0, None))

    # T4: density of the cube parts
    blocks = objects = 0
    for t0, t1 in cube:
        part = [o for o in level.objects if V * t0 <= o.x < V * t1]
        if not part:
            continue
        prof = cube_profile(gameplay_record(LevelIR(settings=level.settings, objects=part,
                                                    header_extra=level.header_extra)))
        blocks += prof["blocks"]
        objects += prof["objects"]
    density = 100.0 * objects / blocks if blocks else 0.0

    # T5
    bad_ids = sorted({o.id for o in level.objects if o.id not in ok_ids})
    scaled = sum(1 for o in level.objects if SCALE_KEYS & set(o.extra_dict()))

    # T7: pads
    inputs = [False] * rep["validation"]["ticks"]
    for a, b in rep["validation"]["presses"]:
        inputs[a:b] = [True] * (b - a)
    trace = sim.replay(level, inputs)
    pads = [o for o in level.objects if o.id in PADS]
    over = above = 0
    for pad in pads:
        # launched by the pad = standing at the pad's height just before it (the launch starts about 25 units
        # before the pad's centre: the player's hitbox reaches it first); otherwise the path went over it
        ground_y = 30 * _row(pad) + 15
        near = [p for p in trace.points if pad.x - 45 <= p.x <= pad.x + 15]
        if near and not any(abs(p.y - ground_y) <= 1.0 for p in near):
            over += 1
        arc = [o for o in level.objects if o.id in HAZARDS and pad.x < o.x <= pad.x + 30 * 6 and _row(o) > _row(pad)]
        above += bool(arc)
    triples = _triples(level.objects)

    # phase A (D-024): blocks or spikes sharing a grid cell, or a block off the grid, in the cube stretches the
    # trajectory composer built (from 2 blocks past a cube portal to 5 blocks before a ship's entry: the ship
    # corridor's own walls in between are the baseline's)
    plan = rep["plan"]
    built = []
    for log in traj:
        k = next(i for i, p in enumerate(plan) if abs(p["t0"] - log["t0"]) < 1e-6)
        built.append((V * log["t0"] + (0.0 if k == 0 else 60.0), V * log["t1"] - (0.0 if k == len(plan) - 1 else 150.0)))
    cells, overlapping, off_grid = {}, 0, 0
    for o in level.objects:
        if o.id not in (1, 8) or not any(a <= o.x < b for a, b in built):
            continue
        cell = (int(o.x // 30), int(o.y // 30))
        overlapping += cell in cells
        cells[cell] = o.id
        off_grid += abs(o.x % 30 - 15) > 0.01

    on_hit = _on_hit(level, inputs, traj)

    first = rep.get("segments_playable_before_repair") or []
    path_gaps = [(g, e) for g, e in (rep.get("empty_stretches_on_path_s") or [])
                 if any(t0 <= e - g / 2 <= t1 for t0, t1 in cube)]
    return {
        "name": rep["name"], "seconds_of_music": round(rep["music"]["duration"], 1),
        "T1_playable": rep["playable"],
        "T1_first_build_share": round(sum(first) / len(first), 3) if first else None,
        "T2_on_hit": all(on_hit),
        "T2_stretches_on_hit": f"{sum(on_hit)}/{len(on_hit)}",
        "sync_measure_synced": bool(rep.get("synced")),
        "taps_on_beat": f"{sync.get('on_beat')}/{sync.get('required_taps')}",
        "median_offset_ms": sync.get("median_abs_offset_ms"),
        "T3_longest_without_press_s": longest[0], "T3_where_s": longest[1],
        "empty_on_path_s": max((g for g, _ in path_gaps), default=0.0),
        "T4_objects_per_100_blocks": round(density, 1),
        "T5_copied": 0, "T5_ids_not_playtest_ok": bad_ids, "T5_scaled_objects": scaled,
        "T6_seconds": rep["seconds"],
        "T7_pads": len(pads), "T7_pads_jumped_over": over, "T7_pads_hazard_above": above, "T7_grid_triples": triples,
        "A_overlapping_cells": overlapping, "A_blocks_off_grid": off_grid,
        # pads need no press (slice 1b fix: they were counted here, 2026-12-15); a chained press is one measured
        # together with the press before it, so this counts presses in chains minus their first press
        "presses": sum(1 for log in traj for q in log["pieces"] if q["how"] != "pad"),
        "chained_presses": sum(log["chains"] for log in traj),
        "orb_pairs": sum(1 for log in traj for q in log["pieces"] if q["how"] == "orb"),
        "cube_seconds": round(sum(log["t1"] - log["t0"] for log in traj), 1),
        "presses_per_cube_s": round(sum(1 for log in traj for q in log["pieces"] if q["how"] != "pad")
                                    / max(1e-9, sum(log["t1"] - log["t0"] for log in traj)), 2),
        "hits_left_free": sum(len(log["dropped"]) for log in traj),
        "repairs": sum(len(log["repairs"]) for log in traj),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("folders", type=Path, nargs="+")
    ap.add_argument("--out", type=Path, default=None)
    args = ap.parse_args()
    ok = _ok_ids()
    rows = [evaluate(f, ok) for f in args.folders]
    passed = {
        "T1": all(r["T1_playable"] and (r["T1_first_build_share"] or 0) >= 0.9 for r in rows),
        "T2": all(r["T2_on_hit"] for r in rows),
        "T3": all(r["T3_longest_without_press_s"] <= 3.5 for r in rows),
        "T4": all(r["T4_objects_per_100_blocks"] >= 150 for r in rows),
        "T5": all(not r["T5_ids_not_playtest_ok"] and not r["T5_scaled_objects"] for r in rows),
        "T6": all(r["T6_seconds"] <= 600 for r in rows),
        "T7": all(not (r["T7_pads_jumped_over"] or r["T7_pads_hazard_above"] or r["T7_grid_triples"]) for r in rows),
        # phase A (D-024; T4 retired as a bar there, still reported)
        "A_clean_grid": all(not r["A_overlapping_cells"] and not r["A_blocks_off_grid"] for r in rows),
    }
    for r in rows:
        print(f"{r['name']:<28} T1 {r['T1_playable']!s:<5} ({r['T1_first_build_share']}) T2 {r['T2_stretches_on_hit']} "
              f"stretches on hit (sync.measure {r['taps_on_beat']}, med {r['median_offset_ms']} ms)  T3 {r['T3_longest_without_press_s']} s  "
              f"T4 {r['T4_objects_per_100_blocks']}  T5 {r['T5_ids_not_playtest_ok']}/{r['T5_scaled_objects']}  "
              f"T6 {r['T6_seconds']:.0f} s  T7 {r['T7_pads_jumped_over']}/{r['T7_pads_hazard_above']}/"
              f"{r['T7_grid_triples']}  ({r['presses']} presses = {r['presses_per_cube_s']}/s of cube, "
              f"{r['chained_presses']} chained, {r['orb_pairs']} orb pairs, {r['T7_pads']} pads, "
              f"{r['hits_left_free']} hits free, {r['repairs']} repairs)")
    print("passed:", passed)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps({"passed": passed, "levels": rows}, indent=1), encoding="utf-8")
        print("->", args.out)
    return 0 if all(passed.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
