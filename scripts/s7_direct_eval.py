"""What a level drawn by ``scripts/generate_level.py --s7-direct`` is like, measured from its run folder (TASK-010).

    .venv\\Scripts\\python.exe -I scripts\\s7_direct_eval.py <run folder> [<run folder> ...] --out <file.json>
        [--clean-previews]   also writes preview_clean.png into each folder: the level alone, no path, no marks

Reads report.json and the written .gdlvl of each folder; nothing is generated and no weights are loaded. For each
run it reports:

- **physics and fairness:** the validator's verdict, the read-back check, the candidates' pass / within-the-band /
  active shares (all candidates, and per section "at least one of the first N"), the tightest required tap on the
  validated whole-level path;
- **fallback:** sections laid flat, and the share of the song's time they cover;
- **terrain:** the solids rasterised on the model's 7.5-unit cells: share of solid cells in pieces smaller than
  one block ("specks") and in pieces of four blocks or more, top surfaces in runs of three blocks or more, and
  the share of the cube's standing time spent on blocks instead of the level's floor;
- **ship framing:** solids above and below the flown path (``song_v2.framed_share``) of the chosen ship sections;
- **repetition:** every model section's solids on a block grid, compared with every other section of its mode
  (Jaccard); the mean of each section's closest match, and the share of sections with a match of 0.5 or more;
- **music:** required taps whose window holds a beat (``gdmaker.sync.measure``), next to what windows of that
  width would hold by chance. No press of this generator is aimed at a beat, so this is a report, not a bar;
- **time:** seconds for the run, per section and per second of song.

None of this says whether the level is good to play. Look at the preview.
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
from collections import deque
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

CELL = 7.5              # the model's grid (contract_v2)
BLOCK = 30.0
FLOOR_Y = 15.0          # centre of a cube standing on the level's floor
ROWS = 160              # 40 blocks: everything above is ignored


def solid_boxes(level) -> np.ndarray:
    """(x0, y0, x1, y1) of every solid object, with its scale keys."""
    from gdmaker.ir import taxonomy
    from gdmaker.learned.song_v2 import scales
    out = []
    for o in level.objects:
        if taxonomy.category(o.id) != "solid":
            continue
        sx, sy = scales(o)
        out.append((o.x - 15.0 * sx, o.y - 15.0 * sy, o.x + 15.0 * sx, o.y + 15.0 * sy))
    return np.asarray(out, float).reshape(-1, 4)


def raster(boxes: np.ndarray, x0: float, x1: float, cell: float = CELL, rows: int = ROWS) -> np.ndarray:
    """Cells [column, row] at least half covered by a box; columns from x0."""
    cols = max(1, int(np.ceil((x1 - x0) / cell)))
    g = np.zeros((cols, rows), bool)
    for a, b, c, d in boxes:
        i0, i1 = int(np.floor((a - x0) / cell + 0.5)), int(np.floor((c - x0) / cell + 0.5))
        j0, j1 = int(np.floor(b / cell + 0.5)), int(np.floor(d / cell + 0.5))
        g[max(i0, 0):max(min(i1, cols), 0), max(j0, 0):max(min(j1, rows), 0)] = True
    return g


def components(g: np.ndarray) -> list[int]:
    """Sizes of the 4-connected pieces of a boolean grid."""
    seen = np.zeros_like(g)
    sizes = []
    for i, j in zip(*np.nonzero(g)):
        if seen[i, j]:
            continue
        seen[i, j] = True
        q, n = deque([(i, j)]), 0
        while q:
            a, b = q.popleft()
            n += 1
            for c, d in ((a + 1, b), (a - 1, b), (a, b + 1), (a, b - 1)):
                if 0 <= c < g.shape[0] and 0 <= d < g.shape[1] and g[c, d] and not seen[c, d]:
                    seen[c, d] = True
                    q.append((c, d))
        sizes.append(n)
    return sizes


def top_runs(g: np.ndarray) -> list[int]:
    """Lengths (in cells) of the horizontal runs of top surfaces: solid cells with nothing right above."""
    top = g.copy()
    top[:, :-1] &= ~g[:, 1:]
    runs = []
    for j in range(top.shape[1]):
        col = np.flatnonzero(top[:, j])
        if not len(col):
            continue
        cut = np.flatnonzero(np.diff(col) > 1)
        runs += [len(p) for p in np.split(col, cut + 1)]
    return runs


def terrain(level, sections: list[dict]) -> dict:
    boxes = solid_boxes(level)
    spans = [s["chosen"]["content_x"] for s in sections if not s["bridge"] and s.get("chosen")]
    if not len(boxes) or not spans:
        return {"solid_cells": 0}
    sizes, runs, cells = [], [], 0
    for lo, hi in spans:                                   # section by section: pieces never cross a seam
        g = raster(boxes[(boxes[:, 2] > lo) & (boxes[:, 0] < hi)], lo, hi)
        sizes += components(g)
        runs += top_runs(g)
        cells += int(g.sum())
    block = (BLOCK / CELL) ** 2
    s, r = np.asarray(sizes), np.asarray(runs)
    width = sum(hi - lo for lo, hi in spans)
    return {"solid_cells": cells, "pieces": len(sizes),
            "solid_area_blocks_per_100_blocks_of_level": round(cells / block / (width / BLOCK) * 100, 1),
            "speck_share": round(float(s[s < block].sum() / cells), 3),
            "big_piece_share": round(float(s[s >= 4 * block].sum() / cells), 3),
            "median_piece_blocks": round(float(np.median(s)) / block, 2),
            "largest_piece_blocks": round(float(s.max()) / block, 1),
            "top_surface_in_runs_of_3_blocks_share": round(float(r[r >= 3 * BLOCK / CELL].sum() / r.sum()), 3),
            "longest_top_run_blocks": round(float(r.max()) * CELL / BLOCK, 1),
            "definitions": "cells of 7.5 units inside the model sections; speck = piece smaller than one block; "
                           "big = piece of 4 blocks of area or more; top run = cells with nothing right above, "
                           "side by side in one row"}


def standing(level, inputs) -> dict:
    """Where the cube stands along the validated path: the level's floor, or something the level holds."""
    from gdmaker import sim
    tr = sim.replay(level, inputs)
    floor = blocks = 0
    prev = None
    for p in tr.points:
        if p.mode == "cube" and prev is not None and prev.mode == "cube" and abs(p.y - prev.y) < 1e-6:
            if abs(p.y - FLOOR_Y) < 0.01:
                floor += 1
            else:
                blocks += 1
        prev = p
    n = floor + blocks
    return {"cube_standing_ticks": n, "on_blocks_share": round(blocks / n, 3) if n else None,
            "note": "ticks in cube mode with an unchanged height; on blocks = not at the level floor's height"}


def repetition(level, sections: list[dict]) -> dict:
    boxes = solid_boxes(level)
    sigs = {}
    for s in sections:
        if s["bridge"] or not s.get("chosen"):
            continue
        lo, hi = s["chosen"]["content_x"]
        g = raster(boxes[(boxes[:, 2] > lo) & (boxes[:, 0] < hi)], lo, hi, cell=BLOCK, rows=ROWS // 4)
        sigs[s["index"]] = (s["mode"], set(zip(*np.nonzero(g))))
    best, pairs = [], []
    for i, (mi, a) in sigs.items():
        top = 0.0
        for j, (mj, b) in sigs.items():
            if i == j or mi != mj or not (a or b):
                continue
            v = len(a & b) / len(a | b)
            top = max(top, v)
            if j == i + 1:
                pairs.append(v)
        best.append(top)
    if not best:
        return {"sections_compared": 0}
    return {"sections_compared": len(best), "mean_closest_match": round(float(np.mean(best)), 3),
            "share_with_a_match_of_half": round(float(np.mean([v >= 0.5 for v in best])), 3),
            "mean_match_with_the_next_section": round(float(np.mean(pairs)), 3) if pairs else None,
            "note": "Jaccard of the solid cells on a block grid, each section from its own content start; "
                    "0 = nothing in common, 1 = the same blocks"}


def candidates(sections: list[dict]) -> dict:
    out = {}
    for mode in ("all", "cube", "ship"):
        secs = [s for s in sections if mode in ("all", s["mode"])]
        rows = [r for s in secs for a in s["attempts"] for r in a["rows"]]
        first = [s["attempts"][0]["rows"] for s in secs if s["attempts"]]
        if not rows:
            continue
        unfair = [r for r in rows if r.get("pass") and not r.get("fair")]
        out[mode] = {
            "sections": len(secs), "candidates": len(rows),
            "pass_rate": round(float(np.mean([bool(r.get("pass")) for r in rows])), 3),
            "fair_pass_rate": round(float(np.mean([bool(r.get("pass") and r.get("fair")) for r in rows])), 3),
            "active_fair_pass_rate": round(float(np.mean([bool(r.get("pass") and r.get("fair") and r.get("active"))
                                                          for r in rows])), 3),
            "passes_but_outside_the_band": len(unfair),
            "first_attempt_sections_with_a_fair_pass": round(float(np.mean(
                [any(r.get("pass") and r.get("fair") for r in rr) for rr in first])), 3),
            "first_attempt_sections_with_an_active_fair_pass": round(float(np.mean(
                [any(r.get("pass") and r.get("fair") and r.get("active") for r in rr) for rr in first])), 3),
            "sections_needing_the_retry": sum(len(s["attempts"]) > 1 for s in secs)}
    return out


def one(folder: Path, clean: bool) -> dict:
    from gdmaker.export import read_gdlvl
    rep = json.loads((folder / "report.json").read_text(encoding="utf-8"))
    log = rep["s7_direct_log"]
    secs = log["sections"]
    level = read_gdlvl(next(folder.glob("*.gdlvl")))[1]
    span = lambda s: s["t"][1] - s["t"][0]
    total_t = sum(span(s) for s in secs)
    flat = [s for s in secs if s["bridge"]]
    chosen = [s for s in secs if not s["bridge"] and s.get("chosen")]

    def row_of(s):
        c = s["chosen"]
        return s["attempts"][c["attempt"]]["rows"][c["candidate"]] if c.get("attempt") is not None else {}
    crow = {s["index"]: row_of(s) for s in chosen}
    cube = [crow[s["index"]] for s in chosen if s["mode"] == "cube"]
    ship = [crow[s["index"]] for s in chosen if s["mode"] == "ship"]
    wins = [r["min_window_ms"] for r in cube if r.get("min_window_ms") is not None]
    val = rep.get("validation") or {}
    sync = rep.get("sync")
    out = {
        "folder": str(folder).replace("\\", "/"), "name": rep["name"], "weights": (log.get("model") or {}).get("run"),
        "weights_sha256": ((log.get("model") or {}).get("weights_sha256") or "")[:16],
        "band_asked": log["band"], "validate_band": log["validate_band"], "seed": log["seed"],
        "candidates_per_section": log["candidates_per_section"],
        "song_s": rep["music"]["duration"], "tempo_bpm": rep["music"]["tempo_bpm"],
        "plan": [f'{p["mode"]} {p["t0"]:.0f}-{p["t1"]:.0f}' for p in rep["plan"]],
        "playable_sm_simulator": bool(rep["playable"]), "validator": log["validator"],
        "written_file": rep["written_file"], "modes_as_planned": log["modes_as_planned"],
        "sections": {"total": len(secs), "cube": sum(s["mode"] == "cube" for s in secs),
                     "ship": sum(s["mode"] == "ship" for s in secs),
                     "with_model_content": log["sections_with_model_content"]},
        "fallback": {"flat_sections": len(flat), "flat_share_of_sections": round(len(flat) / len(secs), 3),
                     "flat_share_of_song_time": round(sum(span(s) for s in flat) / total_t, 3) if total_t else None,
                     "by_mode": {m: sum(s["mode"] == m for s in flat) for m in ("cube", "ship")},
                     "after_whole_level_check": len(log.get("repairs") or []),
                     "reasons": [str(s["bridge"])[:110] for s in flat][:12]},
        "candidates": candidates(secs),
        "chosen": {"sections": len(chosen),
                   "active_share": round(float(np.mean([bool(crow[s["index"]].get("active")) for s in chosen])), 3)
                   if chosen else None,
                   "cube_presses_per_section_median": statistics.median([r.get("presses") or 0 for r in cube]) if cube else None,
                   "cube_tightest_tap_ms": min(wins) if wins else None,
                   "cube_median_tightest_tap_ms": round(statistics.median(wins), 1) if wins else None,
                   "orbs_used": sum(r.get("orbs") or 0 for r in cube), "pads_used": sum(r.get("pads") or 0 for r in cube)},
        "ship_framing": {"chosen_ship_sections": len(ship),
                         "mean_framed_share": round(float(np.mean([r.get("framed_share") or 0 for r in ship])), 3) if ship else None,
                         "sections_framed_30pct": round(float(np.mean([(r.get("framed_share") or 0) >= 0.3 for r in ship])), 3) if ship else None,
                         "sections_framed_60pct": round(float(np.mean([(r.get("framed_share") or 0) >= 0.6 for r in ship])), 3) if ship else None,
                         "tightest_gap_blocks": (val.get("metrics") or {}).get("flying_tightest_blocks")},
        "terrain": terrain(level, secs),
        "repetition": repetition(level, secs),
        "density": {k: (val.get("metrics") or {}).get(k) for k in ("hazards_per_s", "orbs_pads_per_s", "portals_per_s", "mode_changes")},
        "objects": log["objects"],
        "pending_object_classes": log["pending_object_classes"],
        "seconds": rep["seconds"], "seconds_per_section": round(rep["seconds"] / len(secs), 1),
        "seconds_per_song_second": round(rep["seconds"] / rep["music"]["duration"], 2),
    }
    if sync:
        period = 60.0 / rep["music"]["tempo_bpm"]
        taps = sync["taps"]
        out["music"] = {
            "required_taps": sync["required_taps"],
            "taps_per_beat": round(sync["required_taps"] / max(1, rep["music"]["beats"]), 3),
            "share_with_a_beat_in_the_window": round(sync["on_beat"] / sync["required_taps"], 3) if taps else None,
            "share_expected_by_chance": round(float(np.mean([min(1.0, t["window_ms"] / 1000.0 / period) for t in taps])), 3) if taps else None,
            "median_abs_offset_ms": sync["median_abs_offset_ms"],
            "median_expected_by_chance_ms": round(period * 250.0, 1),
            "tightest_required_tap_ms": min((t["window_ms"] for t in taps), default=None),
            "note": "offset = centre of the tap's window to the nearest beat; by chance it would be a quarter "
                    "of the beat period at the median"}
    else:
        out["music"] = None
    ticks = (val.get("presses"), val.get("ticks"))
    if val.get("verdict") == "pass" and ticks[0] is not None and ticks[1]:
        inputs = [False] * int(ticks[1])
        for p in ticks[0]:
            a, b = (p["start_tick"], p["end_tick"]) if isinstance(p, dict) else (p[0], p[1])
            for k in range(int(a), min(int(b), len(inputs))):
                inputs[k] = True
        out["terrain"]["standing"] = standing(level, inputs)
    if clean:
        from gdmaker.render import render_level
        render_level(level, folder / "preview_clean.png", None, scale=0.25, row_width_px=2000)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("folders", nargs="+", type=Path)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--clean-previews", action="store_true")
    args = ap.parse_args(argv)
    res = [one(f, args.clean_previews) for f in args.folders]
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(res, indent=1, default=str), encoding="utf-8")
    for r in res:
        print(json.dumps({k: r[k] for k in ("name", "weights", "playable_sm_simulator", "sections", "fallback",
                                            "chosen", "ship_framing", "repetition", "music", "seconds")},
                         default=str))
        print("  candidates:", json.dumps(r["candidates"]))
        print("  terrain:", json.dumps(r["terrain"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
