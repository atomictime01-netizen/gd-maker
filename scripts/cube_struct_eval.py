"""Do the structure words of gdmaker/learned/cube_struct.py keep a real cube section playable? (TASK-015 parts 2 and 3;
docs/LEARNED_DESIGN_PLAN.md §21.) Local, one process, no training.

    .venv\\Scripts\\python.exe -I scripts\\cube_struct_eval.py types      # object types, from training sections
    ... study_routes --minutes 60  # training only: one fresh route for each study section; repeat until complete
    ... study ; ... study_report # every coordinate setting on the same routes -> resolution_study.json
    ... freeze                   # -> frozen_manifest.json with the twelve sample sections, BEFORE any validation run
    ... val --minutes 200        # standard validation first, then the rest; one line a section; repeat until complete

This file is hashed in the manifest; ``val`` refuses to run once it, the extractor or the data changed. Summaries and
pictures are in scripts/cube_struct_report.py, which measures nothing.

Every section is played once on its own geometry: a search, then ``playability.comfortable``. Those inputs are THE
route. They are replayed tick for tick on the rebuilt section. No search is ever run on a rebuilt section, so a new
way through can't hide a lost one.
"""
from __future__ import annotations

import argparse
import ctypes
import gzip
import hashlib
import json
import math
import sys
import time
from collections import Counter
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import cube_struct_audit as A  # noqa: E402
from gdmaker.learned import cube_struct as CS  # noqa: E402

OUT = A.OUT
CHECK = OUT / "checkpoints"
TYPES = A.DATA / "types.json"
BANDS = A.BANDS
CORRIDOR = 150.0              # measured this far above and below the route (5 blocks)
MATCH = 7.5                   # a hazard is the same one within this distance
TAP = 4
EXIT_TOL = 15.0               # compatible exit: same mode, gravity, size and speed, height within half a block
SEARCH_S = 60.0               # wall clock for the one search of a section
VARIANTS = {"unsnapped": CS.Settings(step=None), "unsnapped_uncleaned": CS.Settings(step=None, clean=0.0),
            "g30": CS.Settings(step=30.0), "g15": CS.Settings(step=15.0),
            "g30_fine2": CS.Settings(step=30.0, fine=True, fine_tol=2.0),
            "g15_fine2": CS.Settings(step=15.0, fine=True, fine_tol=2.0),
            "g30_fine1": CS.Settings(step=30.0, fine=True, fine_tol=1.0),
            "g15_fine1": CS.Settings(step=15.0, fine=True, fine_tol=1.0),
            "g30_fine0": CS.Settings(step=30.0, fine=True, fine_tol=0.0)}
COARSE_FIRST = ("g30", "g15", "g30_fine2", "g15_fine2", "g30_fine1", "g15_fine1", "g30_fine0")
# written before the study ran: what "faithful" means on the tune half (30 sections a band, so one miss is 3.3%)
FAITHFUL = {"same_route_survival": (0.97, 0.93), "short_tap_retention": (0.97, 0.93), "solid_iou": (0.93, 0.90),
            "hazard_f1": (0.93, 0.90)}
BARS = {"fresh_source_route": (0.90, 0.85), "same_route_survival": (0.95, 0.90), "short_tap_retention": (0.95, 0.90),
        "solid_iou": (0.90, 0.85), "hazard_f1": (0.90, 0.85)}


# ---------------------------------------------------------------- playing
def memory() -> dict:
    class M(ctypes.Structure):
        _fields_ = [("n", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [(k, ctypes.c_ulonglong) for k in
                    ("ram", "ram_free", "commit", "commit_free", "v", "v_free", "x")]
    m = M()
    m.n = ctypes.sizeof(M)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
    return {"ram_free_gb": round(m.ram_free / 2**30, 2), "commit_free_gb": round(m.commit_free / 2**30, 2)}


def layout(sec: dict) -> dict:
    return {"rects": sec["rects"], "objects": sec["objects"], "spawn_y": sec["spawn_y"], "length": sec["length"]}


def engine_for(s: dict):
    """(level, built, engine) of a section record or of ``cube_struct.render``'s output."""
    from gdmaker import playability
    from gdmaker.learned import dataset_v2 as D
    sub, built = D._built(layout(s), "cube", s["speed"], tuple(s["fix"]), bool(s["mini"]), bool(s["upside_down"]))
    return sub, built, playability._Engine(sub, "cpp", built=built)


def run(eng, built, inputs, goal: float) -> dict:
    """The inputs played from the start to the goal, button up after the last one."""
    from gdmaker.ir import taxonomy
    s, xs, ys, used, order, acts, stood = eng.initial(), [], [], set(), [], [], False
    for k in range(len(inputs) + 4800):
        v = eng.view(s)
        orb = False
        for u in sorted(set(v["activated"]) - used):
            if u < len(built.objects):
                order.append(int(built.objects[u].id))
                orb = orb or taxonomy.category(order[-1]) == "orb"
        # the tick just played: did the button make the cube jump, or fire an orb?
        if 0 < k <= len(inputs) and inputs[k - 1] and (orb or (stood and not v["on_ground"])):
            acts.append(k - 1)
        stood = bool(v["on_ground"])
        used |= set(v["activated"])
        xs.append(float(v["x"]))
        ys.append(float(v["y"]) - 90.0)
        end = {"mode": str(v["mode"]), "upside_down": bool(v["upside_down"]), "mini": bool(v["mini"]),
               "speed": round(float(v["speed"]), 3), "y": round(ys[-1], 2), "x": round(xs[-1], 2),
               "on_ground": bool(v["on_ground"])}
        if v["dead"] or xs[-1] >= goal:
            return {"alive": not v["dead"], "ticks": k, "end": end, "x": xs, "y": ys, "used": order, "acts": acts}
        s = eng.step(s, bool(k < len(inputs) and inputs[k]))
    return {"alive": False, "ticks": k, "end": end, "x": xs, "y": ys, "used": order, "acts": acts, "never_arrived": True}


def cut_taps(inputs) -> list[bool]:
    """Every press cut or lengthened to TAP ticks from its own start (TASK-011's baseline), with a released tick
    before the next one. A press held in the air until the cube lands is lost by this."""
    from gdmaker.playability import press_intervals
    iv = press_intervals(list(inputs))
    out = [False] * (len(inputs) + TAP)
    for i, (a, _b) in enumerate(iv):
        end = a + TAP
        if i + 1 < len(iv):
            end = min(end, iv[i + 1][0] - 1)
        out[a:max(end, a + 1)] = [True] * (max(end, a + 1) - a)
    return out


def acting_taps(r: dict, inputs) -> list[bool] | None:
    """The same route with ordinary taps: one TAP-tick tap where the button really did something on the source run
    ``r`` (a jump from the floor, an orb), starting a tick earlier where the button was already down. A button held
    through two jumps is two taps. None when two of them leave no released tick between them."""
    acts = [k for k in r["acts"] if k < len(inputs) and inputs[k]]
    out, last = [False] * (len(inputs) + TAP), -2
    for k in acts:
        a = k - 1 if k > 0 and inputs[k - 1] and k - 1 > last + 1 else k
        if a <= last + 1 and last >= 0:
            return None
        out[a:a + TAP] = [True] * TAP
        last = a + TAP - 1
    return out


def fresh_route(sec: dict) -> dict:
    """Search the ORIGINAL section once and make the presses comfortable. ``status``: verified, no_route, timeout,
    unsupported or replay_failed."""
    from gdmaker import playability, sim
    _c, fast, _l, _s = sim._gdgen()
    t0 = time.time()
    try:
        sub, built, eng = engine_for(sec)
    except (ValueError, KeyError, OverflowError) as e:
        return {"status": "unsupported", "why": f"{type(e).__name__}: {e}"[:200], "seconds": round(time.time() - t0, 2)}
    goal = float(sec["length"])
    res = fast.FastSimulator(built).find_path(goal_x=goal, max_ticks=int(goal) + 2400, input_period=1,
                                              max_frontier=4000, time_limit=SEARCH_S, bucket=True)
    took = time.time() - t0
    if not res.passed:
        return {"status": "timeout" if took >= SEARCH_S * 0.98 else "no_route", "max_x": round(res.max_x, 1),
                "seconds": round(took, 2)}
    raw = list(res.inputs)
    how, inputs, windows = "search", raw, []
    com = playability.comfortable(sub, raw, goal_x=goal, engine="cpp", built=built)
    if com is not None and com[2]:
        how, inputs = "comfortable", list(com[0])
        windows = [round(p.window_ms, 1) for p in com[1].required()]
    r = run(eng, built, inputs, goal)
    if not r["alive"] and how == "comfortable":
        how, inputs, windows = "search", raw, []
        r = run(eng, built, inputs, goal)
    if not r["alive"]:
        return {"status": "replay_failed", "seconds": round(time.time() - t0, 2)}
    return {"status": "verified", "inputs": inputs, "how": how, "windows_ms": windows, "run": r,
            "seconds": round(time.time() - t0, 2)}


def same_exit(a: dict, b: dict) -> bool:
    return (a["alive"] and b["alive"] and all(a["end"][k] == b["end"][k] for k in ("mode", "upside_down", "mini", "speed"))
            and abs(a["end"]["y"] - b["end"]["y"]) <= EXIT_TOL)


def presses_of(inputs) -> list[tuple[int, int]]:
    from gdmaker.playability import press_intervals
    return press_intervals(list(inputs))


# ---------------------------------------------------------------- measuring
def band_of(r: dict):
    from gdmaker.learned.pathgrid import PathBand
    return PathBand([(x, y - 15.0) for x, y in zip(r["x"], r["y"])])


def corridor(band, length: float):
    """Per 1-unit column of [0, length]: lowest and highest level y measured."""
    n = int(math.ceil(length))
    lo, hi = np.empty(n), np.empty(n)
    for c in range(n):
        a, b = band.bounds(c - 15.0, c + 16.0)
        lo[c], hi[c] = max(0.0, a - CORRIDOR), b + CORRIDOR
    return lo, hi


def raster(rects, lo, hi) -> np.ndarray:
    """Solid cells of 1 x 1 unit (cell centres) inside the corridor."""
    n, top = len(lo), int(math.ceil(hi.max())) + 1
    g = np.zeros((n, top), bool)
    for a, b, c, d in rects:
        i0, i1 = max(0, math.ceil(a - 0.5)), min(n, math.ceil(c - 0.5))
        j0, j1 = max(0, math.ceil(b - 0.5)), min(top, math.ceil(d - 0.5))
        if i1 > i0 and j1 > j0:
            g[i0:i1, j0:j1] = True
    ys = np.arange(top) + 0.5
    return g & (ys[None, :] >= lo[:, None]) & (ys[None, :] <= hi[:, None])


def solid_iou(a_rects, b_rects, lo, hi) -> float | None:
    """Area shared over area covered by either; None when both are empty."""
    a, b = raster(a_rects, lo, hi), raster(b_rects, lo, hi)
    u = int((a | b).sum())
    return None if u == 0 else float((a & b).sum()) / u


def hazard_key(o) -> tuple:
    """(collision type, quarter turns of its box, scale): the turn in whole quarters; a circle has none."""
    from gdmaker.learned.pathgrid import canonical_key
    name, _rot, sx, sy, _fx, _fy = CS.object_class(o)
    turn = 0 if canonical_key(int(o[0]))[0] == "saw" else int(round((float(o[3]) % 360) / 90.0)) % 4
    return name, turn, round(sx, 2), round(sy, 2)


def match_one_to_one(a: list[tuple], b: list[tuple], dist: float = MATCH) -> list[tuple[int, int]]:
    """The largest pairing of (key, x, y) lists in which every pair has the same key and lies within ``dist``; each
    item is used once (augmenting paths, nearest first)."""
    by: dict = {}
    for j, (k, x, y) in enumerate(b):
        by.setdefault(k, []).append((j, x, y))
    near = []
    for k, x, y in a:
        c = [(math.hypot(x - u, y - v), j) for j, u, v in by.get(k, ())]
        near.append([j for d, j in sorted(c) if d <= dist + 1e-9])
    owner: dict[int, int] = {}

    def give(i: int, seen: set) -> bool:
        for j in near[i]:
            if j not in seen:
                seen.add(j)
                if j not in owner or give(owner[j], seen):
                    owner[j] = i
                    return True
        return False

    sys.setrecursionlimit(max(sys.getrecursionlimit(), 5000))
    for i in sorted(range(len(a)), key=lambda i: len(near[i])):
        give(i, set())
    return sorted((i, j) for j, i in owner.items())


def objects_kept(src, new, band, length: float, cats) -> dict:
    """Pairs, misses and extras among objects of categories ``cats`` inside the corridor."""
    from gdmaker.ir import taxonomy

    def pick(objs):
        return [(hazard_key(o), float(o[1]), float(o[2])) for o in objs if taxonomy.category(int(o[0])) in cats]

    def inside(t):
        lo, hi = band.bounds(t[1] - 15.0, t[1] + 15.0)
        return -15.0 <= t[1] <= length + 15.0 and lo - CORRIDOR <= t[2] <= hi + CORRIDOR

    a, b = pick(src), pick(new)
    pairs = match_one_to_one(a, b)
    ia, ib = {i for i, _ in pairs}, {j for _, j in pairs}
    tp = sum(inside(a[i]) or inside(b[j]) for i, j in pairs)
    fn = sum(inside(t) for i, t in enumerate(a) if i not in ia)
    fp = sum(inside(t) for j, t in enumerate(b) if j not in ib)
    return {"paired": tp, "lost": fn, "extra": fp, "f1": None if tp + fn + fp == 0 else 2 * tp / (2 * tp + fn + fp)}


def landings(r: dict, sec: dict) -> list[float]:
    """Heights of the feet where the route stands, one per place (a change of more than 2 units is a new place)."""
    from gdmaker.data.steps import surface_rect
    out = []
    for x, y in zip(r["x"][::4], r["y"][::4]):
        feet = y - 15.0
        if surface_rect(sec["rects"], x, feet) is not None and (not out or abs(out[-1][1] - feet) > 2.0):
            out.append((x, feet))
    return out


def framing(sec: dict, new: dict, r: dict) -> dict:
    """Solid over the route: columns (every 5 units) with a ceiling at most 5 blocks above the player, in the
    original, kept in the rebuilt one, and added by it; kept = its lower edge within 7.5 units."""
    def ceiling(rects, x, top):
        v = [b for a, b, c, _d in rects if a <= x <= c and b >= top - 0.5]
        return min(v) if v and min(v) - top <= CORRIDOR else None

    band, n, kept, added = band_of(r), 0, 0, 0
    for x in np.arange(2.5, sec["length"], 5.0):
        top = band.bounds(x - 2.5, x + 2.5)[1] + 15.0
        a, b = ceiling(sec["rects"], x, top), ceiling(new["rects"], x, top)
        n += a is not None
        kept += a is not None and b is not None and abs(a - b) <= 7.5
        added += a is None and b is not None
    return {"columns": n, "kept": kept, "added": added}


def judge(sec: dict, route: dict, types, st, keep: bool = False) -> dict:
    """One section through words and back, against its one route."""
    src = route["run"]
    band = band_of(src)
    ex = CS.extract(sec, types, st, near=band)
    new = CS.render(ex["tokens"], types, st)
    _sub, built, eng = engine_for(new)
    goal = float(sec["length"])
    again = run(eng, built, route["inputs"], goal)
    row = {"words": len(ex["tokens"]), "structures": dict(Counter(s["kind"] for s in ex["structures"])),
           "lost": ex["lost"], "alive": again["alive"], "survives": same_exit(src, again),
           "end": again["end"], "used_same_pads_and_orbs": again["used"] == src["used"]}
    if not row["survives"]:
        row["how_it_failed"] = "other exit" if again["alive"] else "dies"
    _s0, b0, e0 = engine_for(sec)
    for name, inp in (("tap", acting_taps(src, route["inputs"])), ("cut_tap", cut_taps(route["inputs"]))):
        row[f"{name}_source"] = inp is not None and same_exit(src, run(e0, b0, inp, goal))
        row[f"{name}_rebuilt"] = inp is not None and same_exit(src, run(eng, built, inp, goal))
    lo, hi = corridor(band, goal)
    v = solid_iou(sec["rects"], new["rects"], lo, hi)
    row["solid_iou"] = None if v is None else round(v, 4)
    h = objects_kept(sec["objects"], new["objects"], band, goal, {"hazard"})
    row["hazards"] = h
    row["pads"] = objects_kept(sec["objects"], new["objects"], band, goal, {"pad"})
    row["orbs"] = objects_kept(sec["objects"], new["objects"], band, goal, {"orb"})
    row["portals"] = objects_kept(sec["objects"], new["objects"], band, goal,
                                  {"portal_mode", "portal_gravity", "portal_size", "speed", "teleport", "portal_dual",
                                   "portal_mirror"})
    la = landings(src, sec)
    lb = landings(again, new) if again["alive"] else []
    row["landings"] = {"source": len(la), "kept": sum(any(abs(x - u) <= 30 and abs(y - v) <= 5 for u, v in lb)
                                                     for x, y in la)}
    row["framing"] = framing(sec, new, src)
    if keep:
        row["rendered"], row["tokens"], row["rerun"] = new, ex["tokens"], again
    return row


# ---------------------------------------------------------------- shared files
def load_types() -> CS.Types:
    return CS.Types(json.loads(TYPES.read_text(encoding="utf-8")))


def types() -> None:
    t = CS.Types.build([r for r in A.load_index() if r["split"] == "train"])
    TYPES.write_text(json.dumps(t.data, indent=1), encoding="utf-8")
    print(len(t.table), "types; left out (rare):", t.data["left_out"])


def sha(p: Path) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def lines(path: Path) -> list[dict]:
    if not path.exists():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            pass                                   # a line cut off when the PC stopped: that section is done again
    return out


def pack(inputs) -> list[list[int]]:
    return [[a, b - a] for a, b in presses_of(inputs)]


def unpack(p, n: int) -> list[bool]:
    out = [False] * n
    for a, k in p:
        out[a:a + k] = [True] * k
    return out


def route_row(sec: dict, r: dict) -> dict:
    row = {"id": sec["id"], "i": sec["i"], "band": sec["band"], "split": sec["split"], "standard": sec["standard"],
           "status": r["status"], "search_seconds": r["seconds"]}
    if r["status"] == "verified":
        row.update({"how": r["how"], "presses": pack(r["inputs"]), "ticks": len(r["inputs"]),
                    "windows_ms": r["windows_ms"], "exit": r["run"]["end"], "used": r["run"]["used"]})
    else:
        row.update({k: r[k] for k in ("why", "max_x") if k in r})
    return row


def replayed(sec: dict, row: dict) -> dict:
    """A saved route with its run on the original played again (and checked against what was saved)."""
    if row["status"] != "verified":
        return {"status": row["status"], "seconds": row["search_seconds"]}
    _s, built, eng = engine_for(sec)
    inputs = unpack(row["presses"], row["ticks"])
    r = run(eng, built, inputs, float(sec["length"]))
    if r["end"] != row["exit"]:
        raise SystemExit(f"{sec['id']}/{sec['i']}: the saved route no longer gives the saved exit")
    return {"status": "verified", "inputs": inputs, "how": row["how"], "windows_ms": row["windows_ms"], "run": r,
            "seconds": row["search_seconds"]}


def key(r: dict) -> tuple[int, int]:
    return r["id"], r["i"]


STUDY = CHECK / "study_routes.jsonl"
STUDY_SEED, STUDY_PER_BAND = 20261220, 60


def study_set(rows: list[dict]) -> list[dict]:
    """The two Easy references, then standard TRAINING sections drawn per band (one a level). The first half of each
    band is for choosing settings (``tune``), the second half only confirms them (``confirm``)."""
    import random
    by = {key(r): r for r in rows}
    out = [dict(by[k], part_of="reference") for k in (A.EASY_A, A.EASY_B)]
    used = {r["id"] for r in out}
    for band in BANDS:
        pool = sorted((r for r in rows if r["split"] == "train" and r["standard"] and r["band"] == band), key=key)
        random.Random(f"{STUDY_SEED}:{band}").shuffle(pool)
        n = 0
        for r in pool:
            if r["id"] in used or n >= STUDY_PER_BAND:
                continue
            used.add(r["id"])
            out.append(dict(r, part_of="tune" if n < STUDY_PER_BAND // 2 else "confirm"))
            n += 1
    return out


def study_routes(args) -> None:
    CHECK.mkdir(parents=True, exist_ok=True)
    todo, t0 = study_set(A.load_index()), time.time()
    have = {key(r) for r in lines(STUDY)}
    with open(STUDY, "a", encoding="utf-8") as f:
        for n, sec in enumerate(todo):
            if key(sec) in have:
                continue
            if time.time() - t0 > args.minutes * 60:
                print("stopped at the time given;", n, "of", len(todo), memory())
                return
            f.write(json.dumps({**route_row(sec, fresh_route(sec)), "part_of": sec["part_of"]}) + "\n")
            f.flush()
    rows = lines(STUDY)
    print("study routes complete:", len(rows), Counter(r["status"] for r in rows), memory())


# ---------------------------------------------------------------- the study
def mean(v) -> float | None:
    v = [x for x in v if x is not None]
    return round(sum(v) / len(v), 4) if v else None


def measures(rows: list[dict]) -> dict:
    """The numbers the bars are about, from judged rows (rows without a fresh source route are not in here)."""
    tap = [r for r in rows if r["tap_source"]]
    cut = [r for r in rows if r["cut_tap_source"]]
    return {"sections": len(rows), "survived": sum(r["survives"] for r in rows),
            "same_route_survival": mean([float(r["survives"]) for r in rows]),
            "short_tap_source_successes": len(tap), "short_tap_kept": sum(r["tap_rebuilt"] for r in tap),
            "short_tap_retention": mean([float(r["tap_rebuilt"]) for r in tap]),
            "cut_tap_source_successes": len(cut), "cut_tap_kept": sum(r["cut_tap_rebuilt"] for r in cut),
            "solid_iou": mean([r["solid_iou"] for r in rows]),
            "solid_empty_on_both": sum(r["solid_iou"] is None for r in rows),
            "hazard_f1": mean([r["hazards"]["f1"] for r in rows]),
            "hazard_empty_on_both": sum(r["hazards"]["f1"] is None for r in rows)}


def meets(per: dict, bars: dict) -> bool:
    """``per``: {"all": measures, band: measures}. A bar without a number (empty denominator) is not met."""
    return all(per[g][k] is not None and per[g][k] >= (bar[0] if g == "all" else bar[1])
               for k, bar in bars.items() for g in per)


def grouped(rows: list[dict]) -> dict:
    return {"all": measures(rows), **{b: measures([r for r in rows if r["band"] == b]) for b in BANDS}}


def study(args) -> None:
    """Every variant on every study section that has a route; one line a section."""
    by, tys, t0 = {key(r): r for r in A.load_index()}, load_types(), time.time()
    path = CHECK / "study_variants.jsonl"
    have = {key(r) for r in lines(path)}
    todo = [r for r in lines(STUDY) if r["status"] == "verified" and key(r) not in have]
    with open(path, "a", encoding="utf-8") as f:
        for row in todo:
            if time.time() - t0 > args.minutes * 60:
                print("stopped at the time given;", memory())
                return
            route = replayed(by[key(row)], row)
            out = {k: row[k] for k in ("id", "i", "band", "part_of")}
            out["variants"] = {v: judge(by[key(row)], route, tys, st) for v, st in VARIANTS.items()}
            f.write(json.dumps(out) + "\n")
            f.flush()
    print("study complete:", len(lines(path)), memory())


def study_report(args) -> None:
    rows, routes = lines(CHECK / "study_variants.jsonl"), lines(STUDY)

    def of(variant, part):
        return [{"band": r["band"], **r["variants"][variant]} for r in rows if r["part_of"] == part]

    res: dict = {"split": "train only", "sections": dict(Counter(r["part_of"] for r in rows)),
                 "fresh_routes": dict(Counter(r["status"] for r in routes)), "seed": STUDY_SEED,
                 "faithful_means": {k: {"all": a, "each_band": b} for k, (a, b) in FAITHFUL.items()},
                 "coarse_first": COARSE_FIRST, "variants": {}}
    for v, st in VARIANTS.items():
        refs = {f"{r['id']}/{r['i']}": {k: r["variants"][v][k] for k in
                                        ("survives", "tap_source", "tap_rebuilt", "solid_iou", "hazards", "landings",
                                         "framing", "words")}
                for r in rows if r["part_of"] == "reference"}
        tune, conf = grouped(of(v, "tune")), grouped(of(v, "confirm"))
        every = [r["variants"][v] for r in rows]
        res["variants"][v] = {
            "settings": st.to_json(), "tune": tune, "confirm": conf, "references": refs,
            "references_survive": all(r["survives"] for r in refs.values()),
            "faithful_on_tune": meets(tune, FAITHFUL) and all(r["survives"] for r in refs.values()),
            "confirm_meets_the_validation_bars": meets(conf, {k: b for k, b in BARS.items() if k != "fresh_source_route"}),
            "words_total": sum(r["words"] for r in every),
            "words_median": sorted(r["words"] for r in every)[len(every) // 2],
            "landings_kept": [sum(r["landings"]["kept"] for r in every), sum(r["landings"]["source"] for r in every)],
            "ceiling_columns_kept": [sum(r["framing"]["kept"] for r in every), sum(r["framing"]["columns"] for r in every)],
            "failed": [[r["id"], r["i"], r["band"], r["part_of"], r["variants"][v]["how_it_failed"]] for r in rows
                       if not r["variants"][v]["survives"]]}
    good = [v for v in COARSE_FIRST if res["variants"][v]["faithful_on_tune"]]
    res["chosen"] = good[0] if good else None
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "resolution_study.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
    for v, r in res["variants"].items():
        print(f"{v:20}", "FAITHFUL" if r["faithful_on_tune"] else "-", "confirm ok" if
              r["confirm_meets_the_validation_bars"] else "confirm no", {k: (r["tune"]["all"][k], r["confirm"]["all"][k])
                                                                        for k in FAITHFUL}, "words", r["words_total"])
    print("chosen:", res["chosen"])


# ---------------------------------------------------------------- freezing
MANIFEST = OUT / "frozen_manifest.json"
FROZEN = {"cube_struct.py": ROOT / "gdmaker" / "learned" / "cube_struct.py",
          "cube_struct_eval.py": Path(__file__).resolve(), "screened.jsonl": A.SCREENED, "types.json": TYPES,
          "sections.jsonl.gz": A.INDEX}
SAMPLE_SEED = "TASK-015-val-sheets"


def sample_ids(rows: list[dict], per_band: int = 4) -> dict[str, list[list[int]]]:
    """Four standard validation sections a band, by the order of a hash of their identity: nobody's choice."""
    def rank(r):
        return hashlib.sha256(f"{SAMPLE_SEED}:{r['id']}:{r['i']}".encode()).hexdigest()
    return {b: [[r["id"], r["i"]] for r in sorted((r for r in rows if r["split"] == "val" and r["standard"]
                                                   and r["band"] == b), key=rank)[:per_band]] for b in BANDS}


def freeze(args) -> None:
    if MANIFEST.exists():
        raise SystemExit(f"{MANIFEST} exists: a changed extractor is a new experiment, not a new freeze")
    if (CHECK / "val.jsonl").exists():
        raise SystemExit("validation results exist already: too late to freeze")
    chosen = json.loads((OUT / "resolution_study.json").read_text(encoding="utf-8"))["chosen"]
    if chosen is None:
        raise SystemExit("no variant was faithful on the training study")
    man = {"schema": "gdmaker.cube_struct_freeze/1", "written": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
           "sha256": {k: sha(p) for k, p in FROZEN.items()},
           "chosen_variant": chosen, "settings": VARIANTS[chosen].to_json(),
           "representation": {"near_route_units": CS.NEAR, "near_route_x_units": CS.NEAR_X, "unit": CS.UNIT,
                              "turn_step_degrees": CS.ROT_STEP, "min_type_count": CS.MIN_TYPE_COUNT,
                              "verified_ids": sorted(CS.VERIFIED_IDS), "source_block_scale": CS.SOURCE_SCALE},
           "rules": {"hazard_match": "one to one (largest pairing), same collision type, quarter turn and scale, "
                                     f"centres within {MATCH} units",
                     "corridor_units_above_and_below_the_route": CORRIDOR, "short_tap_ticks": TAP,
                     "short_taps": "a 4-tick tap at each tick where the button acted on the source's route, at the "
                                   "same ticks on both versions; 'cut' taps (each press shortened from its own start) "
                                   "are reported beside it",
                     "compatible_exit": f"alive at the section's end, same mode, gravity, size and speed, height "
                                        f"within {EXIT_TOL} units of the source's",
                     "source_route": f"one search of the source (frontier 4000, every tick, {SEARCH_S:g} s), then "
                                     "playability.comfortable; never a search of the rebuilt section"},
           "bars": {k: {"overall": a, "each_band": b} for k, (a, b) in BARS.items()},
           "visual_samples": sample_ids(A.screened())}
    MANIFEST.write_text(json.dumps(man, indent=1), encoding="utf-8")
    print(json.dumps(man, indent=1))


def frozen() -> dict:
    """The manifest, after checking that nothing it names has changed."""
    if not MANIFEST.exists():
        raise SystemExit("freeze first")
    man = json.loads(MANIFEST.read_text(encoding="utf-8"))
    bad = [k for k, p in FROZEN.items() if sha(p) != man["sha256"][k]]
    if bad:
        raise SystemExit(f"changed since the freeze: {bad}. Validation refuses to run.")
    return man


# ---------------------------------------------------------------- validation
def val_order(rows: list[dict]) -> list[dict]:
    """The 457 standard sections first, then the others; inside each, mixed by hash so that a stopped run is fair."""
    def rank(r):
        return (not r["standard"], hashlib.sha256(f"order:{r['id']}:{r['i']}".encode()).hexdigest())
    return sorted((r for r in rows if r["split"] == "val"), key=rank)


def val(args) -> None:
    man = frozen()
    st, tys, t0 = CS.Settings(**man["settings"]), load_types(), time.time()
    path = CHECK / "val.jsonl"
    have, todo = {key(r) for r in lines(path)}, val_order(A.load_index())
    with open(path, "a", encoding="utf-8") as f:
        for n, sec in enumerate(todo):
            if key(sec) in have:
                continue
            if time.time() - t0 > args.minutes * 60:
                print("stopped at the time given:", n, "of", len(todo), memory())
                return
            route = fresh_route(sec)
            row = route_row(sec, route)
            if route["status"] == "verified":
                try:
                    row["result"] = judge(sec, route, tys, st)
                except (CS.TokenError, ValueError, KeyError) as e:      # counted as a failed reconstruction
                    row["result"] = {"error": f"{type(e).__name__}: {e}"[:200]}
            row["memory"] = memory()
            f.write(json.dumps(row) + "\n")
            f.flush()
            if n % 50 == 0:
                print(n, "of", len(todo), round(time.time() - t0), "s", row["memory"], flush=True)
    print("validation complete:", len(lines(path)), memory())


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=("types", "study_routes", "study", "study_report", "freeze", "val"))
    ap.add_argument("--minutes", type=float, default=8.0)
    args = ap.parse_args()
    types() if args.command == "types" else globals()[args.command](args)
