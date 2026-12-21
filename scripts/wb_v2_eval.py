"""The whole-block builder (``gdmaker/learned/whole_block_v2.py``) run inside the repository (TASK-013).

The builder is the HAG-60 pilot's file, copied byte for byte from ``desktop-evidence/HAG-60/`` (its function is
still called ``build_whole_block_v1``). It draws one cube section straight from a stage-1 route of the s7 v2 model:
whole 30-unit blocks, standard spikes (object 8) standing on the ground or on a block, and jumps placed on a
half-beat lattice of the section. No stage-2 grid, no snapping afterwards, no flat stretch when it fails.

This script is the pilot's runner (``pilot_hag60.py``, ``run_hag56.py``) with its paths inside the repository and
the helper functions of ``pilot_hag45.py`` it used written out here. Nothing in it changes a generator default.

    repro    Pixelland sections 2 and 5 with the pilot's settings, compared value by value with
             desktop-evidence/HAG-60/metrics.json        -> <out>/hag60_repro_metrics.json
    freeze   SHA-256 of the builder, this script, the stage-1 weights and the model's config, written once
                                                         -> <out>/frozen_manifest.json
    ten      the ten sections of HAG-56, one saved file a section; refuses to run when a frozen file changed
                                                         -> <out>/checkpoints/<section>.json

``ten`` can be stopped and started again: a section whose file was made with the same frozen files is kept
(``--at-most N`` ends the process after N new sections, which gives the memory back). The comparison with HAG-56
and the joined level are made by ``scripts/wb_v2_report.py`` from the saved files.

What is measured for every candidate beyond the pilot's own gates: the time of every press against the song's
beats, half-beats and strongest onsets (``music``), and whether the level can be finished without a press
(``leave_one_out``). A press count close to the target says nothing about either.
"""
from __future__ import annotations

import argparse
import ctypes
import gzip
import hashlib
import json
import math
import os
import sys
import time
from collections import Counter
from dataclasses import replace
from pathlib import Path

os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import numpy as np  # noqa: E402

OUT = ROOT / ".agent-workflow" / "deliverables" / "TASK-013"
POOL_DIR = ROOT / ".agent-workflow" / "deliverables" / "TASK-012" / "matched_candidates"   # the sections' requests
WEIGHTS_DIR = ROOT / ".agent-workflow" / "deliverables" / "TASK-012" / "frozen_ranker"     # rule_composite_v1 lives here
MODEL_DIR = ROOT / "runs" / "s7_v2" / "trained"
EVIDENCE = ROOT / "desktop-evidence"
GENERATED = ROOT / "artifacts" / "generated"
BUILDER = ROOT / "gdmaker" / "learned" / "whole_block_v2.py"

B = 30.0
SPEED = "1x"
BAND = "sm"
CHECK_TIME_LIMIT = 20.0
CANDIDATES = 4
BASE_SEED = 20261219
SONG_SEED_OFFSET = {"pixelland": 0, "werq": 100}
STAGE1_TEMPERATURE, STAGE1_TOP_P = 1.0, 1.0
MIN_FREE_COMMIT_GB = 2.0

DEV_SECTIONS = [("pixelland", 2), ("pixelland", 5)]                       # HAG-60's two sections
TEN_SECTIONS = [("pixelland", 0), ("pixelland", 1), ("pixelland", 3), ("pixelland", 4), ("pixelland", 6),
                ("pixelland", 7), ("werq", 0), ("werq", 1), ("werq", 2), ("werq", 3)]   # HAG-56's ten
SONG_RUN = {"pixelland": "pixelland_s7_direct_v2", "werq": "werq_s7_direct_v2"}        # where each song's analysis is named
WINDOWS_S = (0.035, 0.070)
ACCENT_REACH_S, ACCENT_PERCENTILE = 4.0, 100 * 2 / 3
SHOWN = ("big_piece_share", "top_run_3b_share", "notches_per_10", "speck_share", "slivers_per_10",
         "hazard_grounded_share", "hazard_near_sliver_share", "hazard_gap_unclear_share", "land_2b_share",
         "route_land_min", "ship_framed_share", "levels", "pins_per_10", "solid_per_10")


def key_of(song: str, k: int) -> str:
    return f"{song}_s{k:02d}"


def sha256_file(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=1, default=float), encoding="utf-8")
    tmp.replace(path)


def memory_gb() -> dict:
    """Free RAM and free commit memory. Long jobs died on this PC when commit ran out (CLAUDE.md)."""
    class Status(ctypes.Structure):
        _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
    ms = Status()
    ms.dwLength = ctypes.sizeof(ms)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(ms))
    return {"free_ram_gb": round(ms.ullAvailPhys / 2**30, 2), "free_commit_gb": round(ms.ullAvailPageFile / 2**30, 2)}


def need_memory() -> dict:
    mem = memory_gb()
    if mem["free_commit_gb"] < MIN_FREE_COMMIT_GB:
        print(f"not started: {mem['free_commit_gb']} GB of commit memory free, {MIN_FREE_COMMIT_GB} needed", flush=True)
        raise SystemExit(77)
    return mem


# ---------------------------------------------------------------- the song's beats and onsets
def timeline(song: str, folder: Path = OUT) -> dict:
    """Beats, downbeats and onsets of a song as gd-maker's music adapter gives them, kept in ``<folder>/music`` so
    that the audio is read once. {"beats", "onset_times", "onset_strength", "accents" (the strongest quarter of the
    onsets), "half_beats" (beats and the middle between two), "beat_period", ...}, times in seconds."""
    file = folder / "music" / f"{song}.json"
    if not file.exists():
        from gdmaker.music import build_timeline
        run = GENERATED / SONG_RUN[song]
        rep = json.loads((run / "report.json").read_text(encoding="utf-8"))
        audio = json.loads((run / "manifest.json").read_text(encoding="utf-8"))["inputs"][0]["path"]
        tl = build_timeline(rep["music"]["source"]["result"], audio)
        write_json(file, {"song": song, "result": rep["music"]["source"]["result"], "audio_sha256": sha256_file(audio),
                          "tempo_bpm": tl.tempo_bpm, "beat_period": tl.beat_period, "beat_offset_ms": tl.beat_offset_ms,
                          "beats": [round(float(x), 4) for x in tl.beats],
                          "downbeats": [round(float(x), 4) for x in tl.downbeats],
                          "onset_times": [round(float(x), 4) for x in tl.onset_times],
                          "onset_strength": [round(float(x), 5) for x in tl.onset_strength]})
    doc = json.loads(file.read_text(encoding="utf-8"))
    return music_grids(doc["beats"], doc["onset_times"], doc["onset_strength"], doc)


def music_grids(beats, onset_times, onset_strength, facts: dict | None = None) -> dict:
    beats = np.asarray(beats, float)
    on, strength = np.asarray(onset_times, float), np.asarray(onset_strength, float)
    half = np.sort(np.concatenate([beats, (beats[1:] + beats[:-1]) / 2])) if len(beats) > 1 else beats
    # an accent: an onset in the strongest third of the onsets within ACCENT_REACH_S of it. Judged against its own
    # surroundings, because a quiet intro has no onset in the strongest part of the whole song
    keep = np.array([s >= np.percentile(strength[np.abs(on - t) <= ACCENT_REACH_S], ACCENT_PERCENTILE)
                     for t, s in zip(on, strength)], bool) if len(on) else np.zeros(0, bool)
    return {**(facts or {}), "beats": beats, "half_beats": half, "onset_times": on, "onset_strength": strength,
            "accents": on[keep]}


def offsets(times, grid, span: tuple[float, float], windows=WINDOWS_S) -> dict:
    """How far each time is from the nearest point of ``grid`` (signed: positive = after it), and how often a time
    chosen at random in ``span`` would be as close. Without the chance number a share means nothing: a quarter of
    the taps of an unsynced level have a beat in their window anyway (CLAUDE.md)."""
    times, grid = np.asarray(times, float), np.sort(np.asarray(grid, float))
    out = {"n": int(len(times)), "signed_ms": [], "median_abs_ms": None, "mean_abs_ms": None}
    if len(grid) and len(times):
        i = np.searchsorted(grid, times)
        lo, hi = grid[np.clip(i - 1, 0, len(grid) - 1)], grid[np.clip(i, 0, len(grid) - 1)]
        d = np.where(np.abs(times - lo) <= np.abs(hi - times), times - lo, times - hi)
        out.update(signed_ms=[round(float(x) * 1000, 1) for x in d],
                   median_abs_ms=round(float(np.median(np.abs(d))) * 1000, 1),
                   mean_abs_ms=round(float(np.mean(np.abs(d))) * 1000, 1))
    else:
        d = np.zeros(0)
    t0, t1 = span
    for w in windows:
        name = f"{int(round(w * 1000))}_ms"
        covered, end = 0.0, t0
        for g in grid:                                               # the union of [g - w, g + w] inside the span
            a, b = max(g - w, end, t0), min(g + w, t1)
            if b > a:
                covered, end = covered + b - a, b
        out[f"share_within_{name}"] = round(float((np.abs(d) <= w).mean()), 3) if len(d) and len(grid) else None
        out[f"chance_within_{name}"] = round(covered / (t1 - t0), 3) if t1 > t0 else None
    return out


def press_music(presses: list[dict], tl: dict | None, r: dict) -> dict | None:
    """``presses``: [{"t": seconds into the song, ...}]. Each press against the beats, the half-beats, the song's
    strongest onsets and the lattice the builder itself aims at (sixteenths of the section's own length)."""
    if tl is None:
        return None
    span = (float(r["start"]), float(r["end"]))
    lattice = [span[0] + i * (span[1] - span[0]) / 16 for i in range(17)]
    times = [p["t"] for p in presses]
    grids = {"beat": tl["beats"], "half_beat": tl["half_beats"], "onset": tl["onset_times"], "accent": tl["accents"],
             "builder_lattice": lattice}
    out = {name: offsets(times, g, span) for name, g in grids.items()}
    for i, p in enumerate(presses):
        for name in grids:
            p[f"{name}_ms"] = out[name]["signed_ms"][i] if out[name]["signed_ms"] else None
    # how far the builder's lattice itself lies from the song's half-beats in this section
    out["lattice_to_half_beat"] = {k: v for k, v in offsets(lattice[:-1], tl["half_beats"], span).items()
                                   if k in ("median_abs_ms", "mean_abs_ms", "signed_ms")}
    return out


# ---------------------------------------------------------------- helpers of the pilots (pilot_hag45.py)
def ends(reqs: list, k: int) -> tuple[str, str]:
    """song_v2's rule: ship sections of one plan segment are joined as a ship, everything else as a cube."""
    def joined(i: int) -> bool:
        return (0 <= i < len(reqs) - 1 and reqs[i]["mode"] == reqs[i + 1]["mode"] == "ship"
                and reqs[i]["segment"] == reqs[i + 1]["segment"])
    return ("ship" if joined(k - 1) else "cube"), ("ship" if joined(k) else "cube")


def pace_target(cond: dict, seconds: float) -> float:
    """The number of presses assemble_v2._score aims at, read from the function itself."""
    from gdmaker.learned import assemble_v2
    return float(-assemble_v2._score({"pass": True, "presses": 0}, cond, seconds)[2])


def piece_to_case(piece: dict, mode: str, route: list, cid: str) -> dict:
    from gdmaker.ir import taxonomy
    from gdmaker.learned import readability as R
    lay = {"rects": [list(q) for q in piece["rects"]],
           "objects": [[o.id, o.x, o.y, o.rotation, o.flip_x, o.flip_y, [list(q) for q in o.extra]]
                       for o in piece["objects"] if taxonomy.category(o.id) in ("hazard", "orb", "pad")],
           "length": 0.0}
    case = R.case_from_layout(lay, mode, SPEED, route, cid)
    case.update(x0=float(piece["content"][0]), x1=float(piece["content"][1]))
    return case


def count_piece(piece: dict, case: dict) -> dict:
    """What the piece is made of: blocks at their own size, spikes of the standard kind, spikes that stand on
    something (the ground, or the top of a block). The pilots' gates read these numbers."""
    from gdmaker.ir import taxonomy
    from gdmaker.learned import readability as R
    from gdmaker.learned import song_v2 as S
    solids = [o for o in piece["objects"] if o.id == 1]
    whole = sum(1 for o in solids if all(abs(q - 1.0) <= 1e-6 for q in S.scales(o)))
    scale_hist = Counter("%.2fx%.2f" % S.scales(o) for o in solids)
    rects = piece["rects"]
    sub30 = sum(1 for q in rects if (q[2] - q[0]) < 30.0 - 1e-6 or (q[3] - q[1]) < 30.0 - 1e-6)
    whole_mult = sum(1 for q in rects
                     if abs(((q[2] - q[0]) / 30.0) - round((q[2] - q[0]) / 30.0)) < 1e-5
                     and abs(((q[3] - q[1]) / 30.0) - round((q[3] - q[1]) / 30.0)) < 1e-5
                     and (q[2] - q[0]) >= 29.9 and (q[3] - q[1]) >= 29.9)
    hazards = [o for o in piece["objects"] if taxonomy.category(o.id) == "hazard"]
    std = saws = other = sideways = grounded = 0
    oid_hist = Counter()
    for o in hazards:
        info = taxonomy.info(o.id)
        oid_hist[str(o.id)] += 1
        rot = int(round(o.rotation)) % 360
        sideways += rot in (90, 270)
        if info is not None and info.radius is not None:
            saws += 1
            continue
        if o.id == 8 and rot in (0, 180) and S.scales(o) == (1.0, 1.0):
            std += 1
        else:
            other += 1
        sx, sy = S.scales(o)
        w, h = (info.width or 30.0) * sx, (info.height or 30.0) * sy
        if rot in (90, 270):
            w, h = h, w
        y0, y1 = o.y - h / 2.0, o.y + h / 2.0
        on_floor = rot == 0 and abs(y0) < 2.0
        on_solid = rot == 0 and any(q[0] - 1.0 <= o.x <= q[2] + 1.0 and abs(q[3] - y0) < 2.0 for q in rects)
        under_solid = rot == 180 and any(q[0] - 1.0 <= o.x <= q[2] + 1.0 and abs(q[1] - y1) < 2.0 for q in rects)
        grounded += bool(on_floor or on_solid or under_solid)
    feats = R.features(case)
    lab, ncomp = R.label(R.raster(case["solids"], case["x0"], case["x1"]))
    sizes = np.bincount(lab.ravel(), minlength=ncomp + 1)
    return {
        "solid_rects": len(rects), "solid_rects_sub30": sub30, "solid_rects_whole_mult": whole_mult,
        "solid_objects_total": len(solids), "solid_objects_whole_1x1": whole,
        "solid_objects_subblock_scaled": len(solids) - whole,
        "solid_whole_1x1_pct": round(100.0 * whole / max(1, len(solids)), 1),
        "solid_area_blocks": round(sum((q[2] - q[0]) * (q[3] - q[1]) for q in rects) / 900.0, 2),
        "solid_scale_hist": dict(scale_hist.most_common()),
        "solid_components_total": int(ncomp),
        "solid_speck_components_lt1blk": int(np.sum((sizes[1:] > 0) & (sizes[1:] < R.AREA))),
        "hazards_total": len(hazards), "hazards_std_30x30_oid8": std, "hazards_saws": saws,
        "hazards_non30_rect": other, "hazards_sideways_90_270": sideways, "hazards_strictly_grounded": grounded,
        "hazards_oid_hist": dict(oid_hist.most_common()),
        "orbs_count": sum(1 for o in piece["objects"] if taxonomy.category(o.id) == "orb"),
        "pads_count": sum(1 for o in piece["objects"] if taxonomy.category(o.id) == "pad"),
        "readability_features": {k: round(float(feats[k]), 4) for k in (*SHOWN, "flat")},
    }


def short_taps(local_level, inputs: list[bool], goal_x: float) -> dict:
    """scripts/s7_tap_windows.py on one piece: every cube press as a 4-tick tap swept in time (pass: 17 ticks)."""
    import s7_tap_windows as T
    m = T.measure(local_level, inputs, goal_x=goal_x)
    s = m["summary"]
    return {"all_4_tick_taps_status": m["baseline"]["status"],
            **{k: s.get(k) for k in ("required_cube_presses", "optional_cube_presses", "ordinary_taps_compared",
                                     "tap_window_min_ms", "tap_window_median_ms", "taps_under_17_ticks",
                                     "share_under_17_ticks", "hold_only_presses")},
            "per_press": [{"index": row["index"], "tick": row["tick"], "x_local": row["x"], "required": row["required"],
                           "class": row["class"], "tap_ms": row.get("tap_ms"),
                           "own_obstacle_ms": row.get("own_obstacle_ms"), "passes": row.get("passes")}
                          for row in m.get("rows", [])]}


def describe_activated(local_level, activated, frame: float) -> list[dict]:
    from gdmaker.ir import taxonomy
    out = []
    for idx in sorted(activated):
        if 0 <= idx < len(local_level.objects):
            o = local_level.objects[idx]
            info = taxonomy.info(o.id)
            out.append({"oid": int(o.id), "category": taxonomy.category(o.id), "type": info.type if info else "Unknown",
                        "x_world": round(float(o.x) + frame, 2), "y": round(float(o.y), 2)})
    return out


def layout_hash(piece: dict, c0: float) -> str:
    """The same for two pieces with the same blocks and objects, wherever they lie along the level (run_hag56.py)."""
    rects = sorted((round(float(q[0]) - c0, 1), round(float(q[1]), 1), round(float(q[2]) - c0, 1), round(float(q[3]), 1))
                   for q in piece["rects"])
    objs = sorted((int(o.id), round(float(o.x) - c0, 1), round(float(o.y), 1), round(float(o.rotation), 1))
                  for o in piece["objects"] if o.id != 1)
    return hashlib.sha256(json.dumps({"rects": rects, "objects": objs}, separators=(",", ":")).encode()).hexdigest()[:16]


def height_diversity(piece: dict) -> dict:
    tops = sorted({int(round(float(q[3]) / B)) for q in piece["rects"] if float(q[3]) > 0.5})
    return {"max_solid_height_blocks": max(tops) if tops else 0, "unique_top_heights_blocks": tops,
            "unique_elevated_levels_count": len(tops)}


# ---------------------------------------------------------------- one candidate
def local_level(piece: dict, frame: float, enter: str):
    from gdmaker.learned import song_v2 as S
    return S._level([replace(o, x=o.x - frame) for o in piece["objects"]], SPEED, enter)


def route_of(views, frame: float) -> list:
    return [[float(v[0]) + frame, float(v[1]), 1.0 if v[6] else 0.0] for v in views]


def rests(views, leave: str) -> bool:
    from gdmaker.learned import song_v2 as S
    return bool(views) and len(views) >= S.REST_TICKS and all(S.resting(v, SPEED, leave) for v in views[-S.REST_TICKS:])


def intended_replay(piece: dict, inputs: list[bool], frame: float, enter: str, leave: str):
    """The builder's own presses played on the finished piece, apart from the fresh search of ``S._check``."""
    from gdmaker import playability
    from gdmaker.learned import song_v2 as S
    loc = local_level(piece, frame, enter)
    sp = S.play(loc, inputs, max_ticks=len(inputs) + 1200)
    vws = sp["views"]
    last_x = float(vws[-1][0]) + frame if vws else frame
    alive = (not sp["dead"]) and last_x >= piece["x_clear"] - 1.0
    com_info = None
    if alive:
        com = playability.comfortable(loc, inputs, goal_x=piece["x_clear"] - frame + 1.0)
        if com is not None:
            cm_inp, tr, cm_ok = com
            wins = [round((p.early_ticks + p.late_ticks + 1) * 1000.0 / 240.0, 1) for p in tr.presses if p.required]
            com_info = {"ok": bool(cm_ok), "required_presses": len(wins),
                        "min_required_window_ms": min(wins) if wins else None, "required_windows_ms": wins,
                        "short_tap": short_taps(loc, cm_inp, goal_x=piece["x_clear"] - frame)}
    return {"alive_full_inputs": bool(alive), "reached_clear": bool(alive), "resting_at_exit": rests(vws, leave),
            "last_x_world": round(last_x, 2), "dead": bool(sp["dead"]),
            "activated_triggers": [d for d in describe_activated(loc, set(sp["activated"]), frame)
                                   if d["category"] in ("orb", "pad")],
            "comfortable_on_intended_inputs": com_info}, route_of(vws, frame), loc


def intended_presses(audit: dict) -> list[dict]:
    """The builder's presses in order, each with the event it belongs to: a jump the stage-1 route asked for
    ("press_start"), one the builder added to reach the press count ("beat_fill"), or a press on an orb."""
    out, plan = [], list(audit["plan_presses"])
    i = 0
    for ev in audit["events_used"]:
        n = {"jump": 1, "jump_orb": 2, "pad": 0}[ev["kind"]]
        for p in plan[i:i + n]:
            out.append({"tick": p.get("resolved_tick"), "type": p["type"], "x_world": p["x_world"],
                        "source": "beat_fill" if ev["act"] == "beat_fill" else "stage1", "event": ev["act"],
                        "moved_blocks": None if ev.get("source_bx") is None else ev["bx"] - ev["source_bx"]})
        i += n
    return out


def leave_one_out(piece: dict, inputs: list[bool], presses: list[dict], frame: float, enter: str) -> list[bool | None]:
    """For each of the builder's presses: does the player die without it? None: the press was never placed."""
    from gdmaker.learned import song_v2 as S
    loc, out = local_level(piece, frame, enter), []
    for p in presses:
        if p["tick"] is None:
            out.append(None)
            continue
        without = list(inputs)
        without[p["tick"]:p["tick"] + 4] = [False] * len(without[p["tick"]:p["tick"] + 4])
        sp = S.play(loc, without, max_ticks=len(without) + 1200)
        last = float(sp["views"][-1][0]) + frame if sp["views"] else frame
        out.append(bool(sp["dead"] or last < piece["x_clear"] - 1.0))
    return out


def gates(counts: dict, intended: dict, fresh: dict, emitted: list[dict]) -> tuple[dict, list[str]]:
    """The pilot's pass rule (pilot_hag60.py), unchanged: every block whole, every spike a grounded standard spike,
    the builder's own presses survive and end at rest, a fresh search passes within band sm with a required
    press and ends at rest, no ordinary tap under 17 ticks, and every orb and pad is used on both routes."""
    keys = lambda rows: {(d["oid"], round(d["x_world"], 1)) for d in rows}
    tap = fresh["short_tap"]
    inv = {"whole_1x1_100pct": counts["solid_objects_subblock_scaled"] == 0,
           "all_hazards_grounded_oid8": (counts["hazards_total"] > 0
                                         and counts["hazards_std_30x30_oid8"] == counts["hazards_total"]
                                         and counts["hazards_strictly_grounded"] == counts["hazards_total"]),
           "no_dormant_triggers_intended": keys(emitted).issubset(keys(intended["activated_triggers"])),
           "no_dormant_triggers_fresh": keys(emitted).issubset(keys(fresh["activated_triggers"])) if fresh["pass"] else False}
    taps_u17 = tap["taps_under_17_ticks"] if tap else None
    fails = []
    if not inv["whole_1x1_100pct"]:
        fails.append("subblock_scaled_solids_present")
    if not inv["all_hazards_grounded_oid8"]:
        fails.append("hazards_not_100pct_grounded_oid8")
    if not (intended["alive_full_inputs"] and intended["resting_at_exit"]):
        fails.append("intended_replay_failed_or_not_resting")
    if not inv["no_dormant_triggers_intended"]:
        fails.append("dormant_trigger_on_intended_replay")
    if not fresh["pass"]:
        fails.append(f"fresh_check_failed({fresh['why']})")
    elif not fresh["fair"]:
        fails.append(f"fresh_check_unfair({fresh['unfair']})")
    if fresh["pass"] and not fresh["active"]:
        fails.append("fresh_check_inactive")
    if fresh["pass"] and not fresh["resting_at_exit"]:
        fails.append("fresh_check_not_resting_at_exit")
    if taps_u17 is None or taps_u17 > 0:
        fails.append(f"fresh_short_taps_under_17({taps_u17})")
    if fresh["pass"] and not inv["no_dormant_triggers_fresh"]:
        fails.append("dormant_or_skipped_trigger_on_fresh_check")
    return inv, fails


def candidate(ctx: dict, path: dict, prov: dict, r: dict, geo: dict, cid: str) -> tuple[dict, dict | None]:
    """Build one stage-1 route into a piece and judge it. (the saved record, {"piece", "intended_inputs",
    "fresh_inputs", ...} or None when nothing was built)."""
    from gdmaker import playability
    from gdmaker.ir import taxonomy
    from gdmaker.learned import song_v2 as S
    from gdmaker.learned import whole_block_v2 as WB
    import s7_readability_compare as SRC
    a, b, c0, frame, enter, leave, target = (geo[q] for q in ("a", "b", "c0", "frame", "enter", "leave", "pace_target"))
    ci = prov["candidate_index"]
    piece, inputs, audit = WB.build_whole_block_v1(path, dict(r, _pace=target), a, b, c0, frame, enter, leave)
    if piece is None:
        return {"candidate_index": ci, "status": "BUILD_FAILED", "tier1_pass": False,
                "failure_reasons": [audit.get("failure_reason", "unknown_build_failure")],
                "route_provenance": prov, "build_audit": audit, "task013": None}, None

    intended, int_route, loc = intended_replay(piece, inputs, frame, enter, leave)
    t0 = time.perf_counter()
    res = S._check(piece, r["mode"], SPEED, frame, b, enter, leave, ctx["limits"], CHECK_TIME_LIMIT)
    dt = round(time.perf_counter() - t0, 3)
    if res["pass"]:
        fresh_inputs = list(res["inputs"])
        fp = S.play(loc, fresh_inputs)
        fresh_route, fresh_rest = route_of(fp["views"], frame), rests(fp["views"], leave)
        tap = short_taps(loc, fresh_inputs, goal_x=piece["x_clear"] - frame)
        fresh_act = [d for d in describe_activated(loc, set(fp["activated"]), frame) if d["category"] in ("orb", "pad")]
    else:
        fresh_inputs, fresh_route, fresh_rest, tap, fresh_act = None, int_route, False, None, []
    case = piece_to_case(piece, r["mode"], fresh_route, cid)
    counts = count_piece(piece, case)
    scores = {k: round(float(v[0]), 4) for k, v in SRC.scores_of([case], ctx["frozen"])[1].items()}
    fresh = {"dt_s": dt, "pass": bool(res["pass"]), "fair": bool(res.get("fair")),
             "active": bool(piece["n_content"]) and S.is_active(r["mode"], res) if res["pass"] else False,
             "resting_at_exit": bool(fresh_rest), "presses": res.get("presses"), "pace_target": round(target, 4),
             "pace_gap": round(abs((res.get("presses") or 0) - target), 4) if res["pass"] else None,
             "min_window_ms": res.get("min_window_ms"), "why": res.get("why"), "unfair": res.get("unfair"),
             "activated_triggers": fresh_act, "short_tap": tap}
    inv, fails = gates(counts, intended, fresh, audit["triggers_emitted"])

    # ---- beyond the pilot: when the presses fall, and whether each is needed
    v = taxonomy.UNITS_PER_SECOND[SPEED]
    at = lambda tick: round(frame / v + tick / 240.0, 4)             # tick 0 of the piece = the player at ``stand``
    mine = intended_presses(audit)
    for p, needed in zip(mine, leave_one_out(piece, inputs, mine, frame, enter)):
        p["needed"] = needed
        p["t"] = None if p["tick"] is None else at(p["tick"])
    placed = [p for p in mine if p["t"] is not None]
    found = [{"tick": s, "ticks_held": e - s, "t": at(s)} for s, e in playability.press_intervals(fresh_inputs or [])]
    tl = ctx["music"].get(geo["song"])
    extra = {
        "layout_sha256": layout_hash(piece, c0), "height_diversity": height_diversity(piece),
        "intended_presses": mine,
        "intended_presses_placed": len(placed), "intended_presses_needed": sum(bool(p["needed"]) for p in placed),
        "intended_presses_not_needed": sum(p["needed"] is False for p in placed),
        "music_intended": press_music(placed, tl, r),
        "music_intended_beat_fill": press_music([dict(p) for p in placed if p["source"] == "beat_fill"], tl, r),
        "music_intended_stage1": press_music([dict(p) for p in placed if p["source"] == "stage1"], tl, r),
        "fresh_presses": found, "music_fresh": press_music(found, tl, r),
    }
    record = {"candidate_index": ci, "status": "PASS" if not fails else "FAILED_GATES", "tier1_pass": not fails,
              "failure_reasons": fails, "route_provenance": prov, "invariants": inv, "counts": counts, "scores": scores,
              "intended_replay": intended, "fresh_check": fresh, "build_audit": audit, "task013": extra}
    return record, {"piece": piece, "intended_inputs": inputs, "fresh_inputs": fresh_inputs, "case": case,
                    "intended_route": int_route, "fresh_route": fresh_route, "check": res}


def choose(records: list[dict]) -> int | None:
    """The pilot's choice among the passing candidates: the press count nearest the target, then the widest
    tightest window, then rule_composite_v1."""
    ok = [c["candidate_index"] for c in records if c["tier1_pass"]]
    if not ok:
        return None
    return max(ok, key=lambda i: (-(records[i]["fresh_check"]["pace_gap"] or 99.0),
                                  records[i]["fresh_check"]["min_window_ms"] or 0.0,
                                  records[i]["scores"].get("rule_composite_v1", 0.0)))


# ---------------------------------------------------------------- one section
def context(songs, music: bool = True, out: Path = OUT, model: bool = True) -> dict:
    """What every section needs. ``model`` False leaves the stage-1 weights out (reports that only read)."""
    from gdmaker import boundaries
    from gdmaker.ir import taxonomy
    from gdmaker.learned import infer_v2 as I
    from gdmaker.learned import song_v2 as S
    import s7_readability_ranker as RR
    stage1 = None
    if model:
        cfg = json.loads((MODEL_DIR / "model_config.json").read_text(encoding="utf-8"))
        with np.load(MODEL_DIR / "stage1_weights.npz") as z:
            stage1 = I.Stage1(cfg["stage1"], I.Weights({k: z[k] for k in z.files}))
    pools = {}
    for song in songs:
        with gzip.open(POOL_DIR / f"{song}.json.gz", "rt", encoding="utf-8") as f:
            pools[song] = json.load(f)["requests"]
    return {"stage1": stage1, "requests": pools, "frozen": RR.load_frozen(WEIGHTS_DIR),
            "limits": boundaries.load(BAND), "v": taxonomy.UNITS_PER_SECOND[SPEED], "first": S.start_x(SPEED),
            "music": {song: timeline(song, out) for song in songs} if music else {}}


def geometry(ctx: dict, song: str, k: int, stand: float | None = None) -> dict:
    """Where the section lies. ``stand`` None: the player rests one lead before the section (every section judged
    from the same fixed start, as the pilots did); else the place the level built so far leaves the player."""
    from gdmaker.learned import song_v2 as S
    reqs, v, first = ctx["requests"][song], ctx["v"], ctx["first"]
    r = reqs[k]
    a, b = v * r["start"], v * r["end"]
    stand = max(first, a - S.LEAD) if stand is None else stand
    c0 = math.ceil(max(a, stand + S.LEAD, v * 2.0 if k == 0 else 0.0) / B - 1e-9) * B
    enter, leave = ends(reqs, k)
    return {"song": song, "k": k, "a": a, "b": b, "stand": stand, "c0": c0, "frame": stand - first, "enter": enter,
            "leave": leave, "pace_target": pace_target(r["cond"], (b - a) / v)}


def sample_paths(ctx: dict, r: dict, seed: int, n: int = CANDIDATES) -> list[tuple[dict, dict]]:
    from gdmaker.learned import contract_v2 as C
    rng, out = np.random.default_rng(seed), []
    for ci in range(n):
        t0 = time.perf_counter()
        path = ctx["stage1"].sample(r["cond"], r["yq"], r["steps"], rng,
                                    temperature=STAGE1_TEMPERATURE, top_p=STAGE1_TOP_P)
        acts = [C.ACTS[int(q)] for q in path["act"]]
        out.append((path, {
            "section_seed": seed, "candidate_index": ci, "stage1_sample_s": round(time.perf_counter() - t0, 3),
            "steps": len(acts), "yq_min": int(path["yq"].min()), "yq_max": int(path["yq"].max()),
            "press_starts": [{"step": i, "yq": int(path["yq"][i])} for i, q in enumerate(acts) if q == "press_start"],
            "trigger_tokens": [{"step": i, "act": q, "yq": int(path["yq"][i])} for i, q in enumerate(acts)
                               if q.startswith("orb_") or q.startswith("pad_") or q.endswith("_flip")]}))
    return out


def section(ctx: dict, song: str, k: int, stand: float | None = None, keep: bool = False):
    """All four candidates of one section. (the saved record, the built things of each candidate when ``keep``)."""
    geo = geometry(ctx, song, k, stand)
    r = ctx["requests"][song][k]
    seed = BASE_SEED + SONG_SEED_OFFSET[song] + k
    records, built = [], []
    for path, prov in sample_paths(ctx, r, seed):
        rec, art = candidate(ctx, path, prov, r, geo, f"{key_of(song, k)}_wb2_c{prov['candidate_index']}")
        records.append(rec)
        built.append(art)
        fc = rec.get("fresh_check") or {}
        print(f"{key_of(song, k)} c{rec['candidate_index']}: {rec['status']:12s} presses={fc.get('presses')} "
              f"gap={fc.get('pace_gap')} win={fc.get('min_window_ms')} fail={rec['failure_reasons']}", flush=True)
    best = choose(records)
    ok = [c["candidate_index"] for c in records if c["tier1_pass"]]
    rec = {"song": song, "section_index": k, "section_seed": seed, "request": r,
           "pace_target": round(geo["pace_target"], 4), "c0": geo["c0"], "stand": geo["stand"],
           "frame": geo["frame"], "x": [geo["a"], geo["b"]],
           "best_tier1_candidate": best, "tier1_passing_candidates": ok, "tier1_pass_count": len(ok),
           "candidates_evaluated": len(records), "all_candidates": records, "memory_after": memory_gb()}
    return rec, (built if keep else None)


# ---------------------------------------------------------------- the frozen files
def hashes() -> dict:
    return {"whole_block_v2_py": sha256_file(BUILDER), "wb_v2_eval_py": sha256_file(Path(__file__)),
            "stage1_weights_npz": sha256_file(MODEL_DIR / "stage1_weights.npz"),
            "model_config_json": sha256_file(MODEL_DIR / "model_config.json"),
            "pool_pixelland": sha256_file(POOL_DIR / "pixelland.json.gz"),
            "pool_werq": sha256_file(POOL_DIR / "werq.json.gz"),
            "rule_weights_manifest": sha256_file(WEIGHTS_DIR / "manifest.json")}


def settings() -> dict:
    return {"base_seed": BASE_SEED, "song_seed_offset": SONG_SEED_OFFSET, "max_candidates_per_section": CANDIDATES,
            "stage1_temperature": STAGE1_TEMPERATURE, "stage1_top_p": STAGE1_TOP_P, "speed": SPEED, "band": BAND,
            "check_time_limit_s": CHECK_TIME_LIMIT, "fallback_counted_as_success": False,
            "selection": "passing candidates only: smallest press-count gap, then widest tightest window, then rule_composite_v1"}


# ---------------------------------------------------------------- repro
def differences(mine, theirs, where: str = "", skip=("dt_s", "stage1_sample_s", "task013")) -> list[str]:
    """Every value of ``theirs`` that ``mine`` does not have the same (numbers: within 1e-6)."""
    if isinstance(theirs, dict):
        if not isinstance(mine, dict):
            return [f"{where}: {type(mine).__name__} instead of a dict"]
        out = []
        for k, v in theirs.items():
            if k in skip:
                continue
            out += [f"{where}/{k}: missing"] if k not in mine else differences(mine[k], v, f"{where}/{k}", skip)
        return out
    if isinstance(theirs, list):
        if not isinstance(mine, list) or len(mine) != len(theirs):
            return [f"{where}: length {len(mine) if isinstance(mine, list) else '?'} instead of {len(theirs)}"]
        return [d for i, (m, t) in enumerate(zip(mine, theirs)) for d in differences(m, t, f"{where}[{i}]", skip)]
    if isinstance(theirs, float) or isinstance(mine, float):
        same = mine is not None and theirs is not None and not isinstance(mine, (str, bool)) \
            and abs(float(mine) - float(theirs)) <= 1e-6
        return [] if same else [f"{where}: {mine!r} instead of {theirs!r}"]
    return [] if mine == theirs else [f"{where}: {mine!r} instead of {theirs!r}"]


def repro(out: Path) -> int:
    from gdmaker import sim
    mem, t0 = need_memory(), time.perf_counter()
    theirs = json.loads((EVIDENCE / "HAG-60" / "metrics.json").read_text(encoding="utf-8"))
    ctx = context(["pixelland"], out=out)
    doc = {"schema": "gdmaker.whole_block_v2_repro/1", "hashes": hashes(), "settings": settings(),
           "simcore_dll": str(sim.simcore_dll()), "memory_start": mem,
           "compared_with": {"file": "desktop-evidence/HAG-60/metrics.json",
                             "sha256": sha256_file(EVIDENCE / "HAG-60" / "metrics.json"),
                             "their_whole_block_v2_sha256": theirs["provenance"]["whole_block_v2_sha256"],
                             "their_stage1_weights_sha256": theirs["provenance"]["stage1_weights_sha256"],
                             "their_model_config_sha256": theirs["provenance"]["model_config_sha256"]},
           "sections": {}, "parity": {}}
    diffs = []
    for song, k in DEV_SECTIONS:
        key = key_of(song, k)
        rec, _ = section(ctx, song, k)
        doc["sections"][key] = rec
        mine, t = json.loads(json.dumps(rec, default=float)), theirs["sections"][key]
        d = []
        for name in ("pace_target", "c0", "best_tier1_candidate", "tier1_passing_candidates", "tier1_pass_count",
                     "candidates_evaluated", "request", "all_candidates"):
            d += differences(mine[name], t[name], f"{key}/{name}")
        best = mine["all_candidates"][mine["best_tier1_candidate"]]["fresh_check"] if mine["best_tier1_candidate"] is not None else {}
        doc["parity"][key] = {"values_that_differ": d, "passes": f"{mine['tier1_pass_count']}/{mine['candidates_evaluated']}",
                              "best_candidate": mine["best_tier1_candidate"], "best_presses": best.get("presses"),
                              "best_min_window_ms": best.get("min_window_ms"), "best_pace_gap": best.get("pace_gap")}
        diffs += d
    doc["parity"]["same_builder_file"] = doc["hashes"]["whole_block_v2_py"] == theirs["provenance"]["whole_block_v2_sha256"]
    doc["parity"]["same_weights"] = doc["hashes"]["stage1_weights_npz"] == theirs["provenance"]["stage1_weights_sha256"]
    doc["parity"]["same_model_config"] = doc["hashes"]["model_config_json"] == theirs["provenance"]["model_config_sha256"]
    doc["parity"]["every_compared_value_equal"] = not diffs
    doc["parity"]["not_compared"] = ["dt_s and stage1_sample_s (run times)", "the HAG-50 baseline the pilot rebuilt for its pictures"]
    doc["memory_end"], doc["seconds"] = memory_gb(), round(time.perf_counter() - t0, 1)
    write_json(out / "hag60_repro_metrics.json", doc)
    print(json.dumps(doc["parity"], indent=1), flush=True)
    return 0 if not diffs else 1


def freeze(out: Path) -> int:
    file, rep = out / "frozen_manifest.json", out / "hag60_repro_metrics.json"
    if file.exists():
        raise SystemExit(f"{file} exists: a freeze is written once")
    doc = json.loads(rep.read_text(encoding="utf-8"))
    now = hashes()
    if doc["hashes"] != now:
        raise SystemExit("the reproduction was made with other files: run repro again first")
    manifest = {"schema": "gdmaker.whole_block_v2_freeze/1", "frozen_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                "sha256": now, "settings": settings(),
                "reproduction": {"file": rep.name, "every_compared_value_equal": doc["parity"]["every_compared_value_equal"]},
                "note": "written before the ten-section run; `ten` refuses to run when one of these files changed"}
    write_json(file, manifest)
    doc["frozen_manifest"] = manifest
    write_json(rep, doc)
    print(json.dumps(manifest, indent=1), flush=True)
    return 0


def frozen(out: Path) -> dict:
    manifest = json.loads((out / "frozen_manifest.json").read_text(encoding="utf-8"))
    now = hashes()
    changed = [k for k, v in manifest["sha256"].items() if now.get(k) != v]
    if changed or manifest["settings"] != json.loads(json.dumps(settings())):
        raise SystemExit(f"frozen files or settings changed: {changed or 'settings'}")
    return manifest


def ten(out: Path, at_most: int = 0) -> int:
    manifest = frozen(out)
    stamp = hashlib.sha256(json.dumps(manifest["sha256"], sort_keys=True).encode()).hexdigest()
    ctx, made = None, 0
    for song, k in TEN_SECTIONS:
        file = out / "checkpoints" / f"{key_of(song, k)}.json"
        if file.exists() and json.loads(file.read_text(encoding="utf-8")).get("frozen_stamp") == stamp:
            continue
        if at_most and made >= at_most:
            print("not complete yet: run the same command again", flush=True)
            return 3
        mem = need_memory()
        ctx = ctx or context(sorted({s for s, _ in TEN_SECTIONS}), out=out)
        t0 = time.perf_counter()
        rec, _ = section(ctx, song, k)
        frozen(out)                                                   # nothing changed while it ran
        rec.update(frozen_stamp=stamp, memory_before=mem, seconds=round(time.perf_counter() - t0, 1))
        write_json(file, rec)
        made += 1
        print(f"saved {file.name}: {rec['tier1_pass_count']}/4 pass, chosen c{rec['best_tier1_candidate']}, "
              f"{rec['seconds']} s, {rec['memory_after']}", flush=True)
    print("ten sections complete", flush=True)
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=("repro", "freeze", "ten"))
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--at-most", type=int, default=0, help="ten: end after this many new sections")
    args = ap.parse_args(argv)
    if args.command == "repro":
        return repro(args.out)
    if args.command == "freeze":
        return freeze(args.out)
    return ten(args.out, args.at_most)


if __name__ == "__main__":
    sys.exit(main())
