"""Finished levels of any generator side by side, from their written files: the model-drawn ``--s7-direct`` levels
next to the Flow and Hybrid levels (TASK-010; docs/LEARNED_DESIGN_PLAN.md §16).

    .venv\\Scripts\\python.exe -I scripts\\s7_benchmarks.py <run folder> ... --out <file.json>
        [--previews <folder>] [--rows 1 4] [--group pixelland=<folder>,<folder> --group werq=...]

Reads only: each folder's ``.gdlvl``, its ``report.json`` (or ``validation.json``) and the song's sonora result named
in the report. Nothing is written into a run folder. Per level:

- **export:** the file read back from disk and the saved presses replayed in the simulator (alive, end x, route);
  largest block scale;
- **fairness:** the validator's verdict as saved, presses and presses a second, tap windows of the saved sync
  measurement (``sync.measure`` times taps on the search's own path, which is harsher than the validator's
  comfortable path that decides the band: read "under 70 ms" as "tight on the raw path", not as a failed band);
- **mix:** object counts by kind, hazards / orbs and pads / portals a second, mode shares;
- **terrain:** connected pieces of solid cells (7.5-unit cells) over the whole level: share of the solid area in
  specks (under one block), in small fragments (1 to 3 blocks), in pieces of 4 blocks or more; lengths of top
  surfaces (platform runs); how much of the cube's standing time is on blocks; free height around the path;
- **music:** taps on a beat and their offset (saved), press rate in the loudest against the quietest third of the
  song (required taps; sonora's loudness curve), mode changes against sonora's section boundaries and drops;
- **time:** seconds as saved (the s7 runs do not split model time from simulator time).

``--previews``: for every level a picture with the path (and section starts for s7 runs) and one without anything
drawn over it, same scale; ``--group`` + ``--rows`` stack the same rows (the same 267 blocks of the level) of
several levels into one sheet each, annotated and clean.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import s7_direct_eval as E  # noqa: E402

SCALE, ROW_PX = 0.25, 2000
ROW_UNITS = ROW_PX / SCALE
BLOCK = 30.0


def load(folder: Path) -> dict:
    from gdmaker.export import read_gdlvl
    rep = json.loads((folder / "report.json").read_text(encoding="utf-8"))
    val = rep.get("validation")
    if val is None and (folder / "validation.json").exists():
        val = json.loads((folder / "validation.json").read_text(encoding="utf-8"))
        val = val.get("validation", val)
    file = next(folder.glob("*.gdlvl"))
    top, level = read_gdlvl(file)
    return {"folder": folder, "report": rep, "validation": val or {}, "file": file, "level": level,
            "song_id": int(top["k45"]) if str(top.get("k45") or "").lstrip("-").isdigit() else None}


def inputs_of(val: dict) -> list[bool]:
    out = [False] * int(val.get("ticks") or 0)
    for a, b in val.get("presses") or []:
        out[a:b] = [True] * (b - a)
    return out


def music_of(rep: dict, known: dict) -> dict | None:
    """The sonora result of the level's song: named in the report, or the one a level of the same song named."""
    src = ((rep.get("music") or {}).get("source") or {}).get("result")
    if src and Path(src).exists():
        return json.loads(Path(src).read_text(encoding="utf-8"))
    return known.get("result")


def piece_shares(level) -> dict:
    boxes = E.solid_boxes(level)
    if not len(boxes):
        return {}
    g = E.raster(boxes, 0.0, float(boxes[:, 2].max()) + E.CELL)
    sizes = np.array(E.components(g), float) * (E.CELL / BLOCK) ** 2          # blocks of area
    runs = np.array(E.top_runs(g), float) * E.CELL / BLOCK                    # blocks of length
    area = float(sizes.sum()) or 1.0
    length_blocks = (float(boxes[:, 2].max()) - float(boxes[:, 0].min())) / BLOCK
    return {"solid_area_blocks": round(area, 1), "pieces": int(len(sizes)),
            "solid_area_blocks_per_100_blocks_of_level": round(100 * area / max(1.0, length_blocks), 1),
            "share_in_specks_under_1_block": round(float(sizes[sizes < 1].sum()) / area, 3),
            "share_in_small_fragments_1_to_3_blocks": round(float(sizes[(sizes >= 1) & (sizes <= 3)].sum()) / area, 3),
            "share_in_pieces_of_4_blocks_or_more": round(float(sizes[sizes >= 4].sum()) / area, 3),
            "platform_runs": {"count": int(len(runs)),
                              "median_blocks": round(float(np.median(runs)), 2) if len(runs) else None,
                              "p90_blocks": round(float(np.percentile(runs, 90)), 2) if len(runs) else None,
                              "longest_blocks": round(float(runs.max()), 1) if len(runs) else None,
                              "runs_of_3_blocks_or_more": int((runs >= 3).sum()),
                              "top_surface_share_in_runs_of_3_blocks_or_more":
                                  round(float(runs[runs >= 3].sum() / runs.sum()), 3) if len(runs) else None}}


def clearance(level, trace) -> dict:
    """Free height around the path: at every 8th tick, the gap between the nearest solid above the player's centre
    and the nearest solid (or the level floor) below it, in the player's own column."""
    boxes = E.solid_boxes(level)
    if not len(boxes) or not trace.points:
        return {}
    order = np.argsort(boxes[:, 0])
    b = boxes[order]
    gaps = {"cube": [], "ship": []}
    for p in trace.points[::8]:
        if p.mode not in gaps:
            continue
        lo = np.searchsorted(b[:, 0], p.x - 300.0)
        near = b[lo:lo + 4000]
        col = near[(near[:, 0] <= p.x) & (near[:, 2] >= p.x)]
        below = col[col[:, 3] <= p.y + 1][:, 3]
        above = col[col[:, 1] >= p.y - 1][:, 1]
        floor = float(below.max()) if len(below) else 0.0
        roof = float(above.min()) if len(above) else (300.0 if p.mode == "ship" else np.inf)
        gaps[p.mode].append((roof - floor) / BLOCK)
    out = {}
    for mode, v in gaps.items():
        v = np.array(v, float)
        if len(v):
            finite = v[np.isfinite(v)]
            out[mode] = {"samples": int(len(v)),
                         "share_with_a_solid_above": round(float(np.isfinite(v).mean()), 3) if mode == "cube" else None,
                         "median_free_height_blocks": round(float(np.median(finite)), 2) if len(finite) else None,
                         "p10_free_height_blocks": round(float(np.percentile(finite, 10)), 2) if len(finite) else None}
    return out


def music_part(rep: dict, val: dict, trace, result: dict | None) -> dict:
    s = rep.get("sync") or {}
    taps = s.get("taps") or []
    win = np.array([t["window_ms"] for t in taps if t.get("window_ms") is not None], float)
    out = {"required_taps": s.get("required_taps"), "on_beat": s.get("on_beat"),
           "on_beat_share": round(s["on_beat"] / s["required_taps"], 3) if s.get("required_taps") else None,
           "median_abs_offset_ms": s.get("median_abs_offset_ms"),
           "raw_path_tap_windows": {"tightest_ms": float(win.min()) if len(win) else None,
                                    "median_ms": float(np.median(win)) if len(win) else None,
                                    "share_under_70_ms": round(float((win < 70).mean()), 3) if len(win) else None}}
    if not result:
        return out
    press_t = np.array([sum(t["t_window"]) / 2 for t in taps if t.get("t_window")])
    lc = result.get("loudness_curve") or {}
    vals = np.array(lc.get("values") or [], float)
    if len(vals) and len(press_t):
        hop = float(lc.get("hop_s") or 0.1)
        n = min(len(vals), int(trace.points[-1].tick / 240.0 / hop)) if trace.points else len(vals)
        vals = vals[:n]
        lo, hi = np.percentile(vals, [100 / 3, 200 / 3])
        idx = np.clip((press_t / hop).astype(int), 0, n - 1)
        loud, quiet = vals >= hi, vals <= lo
        rate = lambda m: float(m[idx].sum()) / max(1e-9, float(m.sum()) * hop)
        out["loudness"] = {"required_taps_per_s_in_the_loudest_third": round(rate(loud), 3),
                           "required_taps_per_s_in_the_quietest_third": round(rate(quiet), 3),
                           "loudest_to_quietest_thirds_lufs": [round(float(hi), 1), round(float(lo), 1)],
                           "note": "required taps of the tap modes (ship presses are not taps); a third of the song's 0.1 s frames each"}
    bounds = sorted({round(float(x["start"]), 3) for x in result.get("sections") or []} - {0.0})
    changes = [p.tick / 240.0 for p in trace.transitions]
    drops = (rep.get("music") or {}).get("drops") or []
    if bounds and changes:
        d = [min(abs(t - b) for t in changes) for b in bounds]
        out["sections"] = {"song_section_boundaries": len(bounds), "state_changes_on_the_path": len(changes),
                           "boundaries_with_a_change_within_1_s": int(sum(x <= 1.0 for x in d)),
                           "median_distance_boundary_to_nearest_change_s": round(float(np.median(d)), 2)}
    if drops and changes:
        out["drops"] = [{"t": round(float(t), 2),
                         "nearest_change_s": round(min(abs(t - c) for c in changes), 2)} for t in drops]
    return out


def one(item: dict, known: dict) -> dict:
    from gdmaker import sim
    from gdmaker.learned.song_v2 import scales
    rep, val, level = item["report"], item["validation"], item["level"]
    inputs = inputs_of(val)
    trace = sim.replay(level, inputs)
    goal = (val.get("search") or {}).get("goal_x")
    m = val.get("metrics") or {}
    duration = float(m.get("duration_s") or (trace.points[-1].tick / 240.0 if trace.points else 0.0))
    result = music_of(rep, known)
    if result is not None:
        known["result"] = result
    log = rep.get("s7_direct_log")
    largest = max([max(scales(o)) for o in level.objects] or [1.0])
    out = {"name": rep.get("name") or item["folder"].name, "folder": str(item["folder"]).replace("\\", "/"),
           "file": item["file"].name, "generator": "s7-direct" if log else "design (Flow / Hybrid / Pulse)",
           "song_id": item["song_id"],
           "export": {"objects_in_the_file": len(level.objects), "saved_presses_replayed": "alive" if not trace.dead else "dead",
                      "end_x": round(trace.end.x, 1) if trace.end else None, "goal_x": goal,
                      "past_the_goal": bool(trace.end and goal is not None and not trace.dead and trace.end.x >= goal),
                      "route_as_saved": [list(t[:3]) for t in trace.route()] == [list(t[:3]) for t in val.get("route") or []],
                      "largest_block_scale": round(float(largest), 3)},
           "fairness": {"band": val.get("band"), "verdict": val.get("verdict"), "playable": val.get("playable"),
                        "violations": len(val.get("violations") or []),
                        "presses_on_the_saved_path": len(val.get("presses") or []),
                        "presses_per_s": round(len(val.get("presses") or []) / duration, 3) if duration else None,
                        "flying_tightest_blocks": m.get("flying_tightest_blocks"),
                        "mode_changes": m.get("mode_changes"), "portals_per_s": m.get("portals_per_s")},
           "mix": {"counts": m.get("counts"), "hazards_per_s": m.get("hazards_per_s"),
                   "orbs_pads_per_s": m.get("orbs_pads_per_s"), "mode_share": m.get("mode_share"),
                   "speeds": m.get("speeds"), "duration_s": duration},
           "terrain": piece_shares(level),
           "standing": E.standing(level, inputs),
           "clearance": clearance(level, trace),
           "music": music_part(rep, val, trace, result),
           "seconds": rep.get("seconds") or (rep.get("s7_direct_log") or {}).get("seconds")}
    if log:
        secs = log["sections"]
        total = sum(s["t"][1] - s["t"][0] for s in secs) or 1.0
        flat = [s for s in secs if s["bridge"]]
        out["fallback"] = {"sections": len(secs), "sections_with_model_content": log.get("sections_with_model_content"),
                           "flat_sections": len(flat),
                           "flat_share_of_song_time": round(sum(s["t"][1] - s["t"][0] for s in flat) / total, 3),
                           "flat_at_s": [[round(s["t"][0], 1), round(s["t"][1], 1)] for s in flat],
                           "repairs": len(log.get("repairs") or []),
                           "candidate_pass_rate": log.get("candidate_pass_rate"),
                           "candidate_fair_pass_rate": log.get("candidate_fair_pass_rate"),
                           "candidate_active_pass_rate": log.get("candidate_active_pass_rate")}
        out["repetition"] = E.repetition(level, secs)
        out["pending_object_classes"] = log.get("pending_object_classes")
        out["seconds_per_section"] = round(out["seconds"] / len(secs), 1) if out.get("seconds") else None
    else:
        out["fallback"] = None
    item["trace"] = trace
    return out


# ---------------------------------------------------------------- pictures
def row_height(level, trace, marks) -> int:
    ys = [o.y for o in level.objects] + ([p.y for p in trace.points] if trace else []) + [120.0]
    return int((max(ys) + 75 + (40 if marks else 0) + 45.0) * SCALE) + 30


def pictures(items: list[dict], out: Path, groups: dict, rows: list[int]) -> list[str]:
    from PIL import Image, ImageDraw
    from gdmaker.render import render_level
    out.mkdir(parents=True, exist_ok=True)
    made, info = [], {}
    for it in items:
        key = it["folder"].name
        log = it["report"].get("s7_direct_log")
        marks = [(float(s["x"][0]), f"{s['index']} {s['mode']}" + (" flat" if s["bridge"] else ""))
                 for s in log["sections"]] if log else None
        for kind, trace, mk in (("annotated", it["trace"], marks), ("clean", None, None)):
            path = out / f"full_{key}_{kind}.png"
            render_level(it["level"], path, trace, scale=SCALE, row_width_px=ROW_PX, marks=mk)
            info[(key, kind)] = (path, row_height(it["level"], trace, mk))
            made.append(path.name)
    for group, keys in groups.items():
        for kind in ("annotated", "clean"):
            for r in rows:
                strips = []
                for key in keys:
                    path, rh = info[(key, kind)]
                    im = Image.open(path)
                    if (r + 1) * rh > im.height + 2:
                        continue
                    strips.append((key, im.crop((0, r * rh, im.width, min(im.height, (r + 1) * rh)))))
                if not strips:
                    continue
                w = max(s.width for _, s in strips)
                sheet = Image.new("RGB", (w, sum(s.height + 22 for _, s in strips)), (255, 255, 255))
                d, y = ImageDraw.Draw(sheet), 0
                a, b = int(r * ROW_UNITS / BLOCK), int((r + 1) * ROW_UNITS / BLOCK)
                for key, s in strips:
                    d.text((6, y + 4), f"{key}   blocks {a} to {b} (about {a * BLOCK / 311.58:.0f} to "
                                       f"{b * BLOCK / 311.58:.0f} s at 1x), {SCALE} px a unit, {kind}", fill=(0, 0, 0))
                    sheet.paste(s, (0, y + 22))
                    y += s.height + 22
                name = f"span_{group}_row{r}_{kind}.png"
                sheet.save(out / name)
                made.append(name)
    return made


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folders", nargs="+", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--previews", type=Path, default=None)
    ap.add_argument("--rows", nargs="*", type=int, default=[1, 4])
    ap.add_argument("--group", action="append", default=[], help="name=<folder name>,<folder name>,...")
    args = ap.parse_args()
    items = [load(f) for f in args.folders]
    known_by_song: dict = {}
    rows = []
    for it in items:
        song = str(it["song_id"] or it["folder"].name.split("_")[0])
        rows.append(one(it, known_by_song.setdefault(song, {})))
        r = rows[-1]
        print(json.dumps({k: r[k] for k in ("name", "export", "fairness", "fallback", "seconds")}))
    doc = {"what": "finished levels side by side, each from its written file (scripts/s7_benchmarks.py)",
           "levels": rows}
    if args.previews:
        groups = {g.split("=")[0]: g.split("=")[1].split(",") for g in args.group}
        doc["pictures"] = pictures(items, args.previews, groups, args.rows)
    args.out.write_text(json.dumps(doc, indent=1), encoding="utf-8")
    print("->", args.out)


if __name__ == "__main__":
    main()
