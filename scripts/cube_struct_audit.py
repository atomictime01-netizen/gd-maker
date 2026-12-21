"""Audit of the screened casual-cube sections (TASK-015 part 1; docs/LEARNED_DESIGN_PLAN.md §21).

    .venv\\Scripts\\python.exe -I scripts\\cube_struct_audit.py index       # join with s1, signatures, neighbours (minutes)
    ... duplicates   # near-duplicate clusters, validation first; training rows that match are quarantined
    ... clutter      # local difficulty and the advisory clutter flag on references and an independent sample
    (then scripts\\cube_struct_report.py audit -> .agent-workflow\\deliverables\\TASK-015\\dataset_audit.json)

Reads ``runs/astra/cube_audit/`` and ``data/sections/s1/`` and writes neither. Level geometry is kept in
``data/learned/cube_struct_v1/`` (git-ignored, never redistributed); the deliverables folder gets numbers only.
No training, no network.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import re
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

SCREENED = ROOT / "runs" / "astra" / "cube_audit" / "screened.jsonl"
S1 = ROOT / "data" / "sections" / "s1"
DATA = ROOT / "data" / "learned" / "cube_struct_v1"
OUT = ROOT / ".agent-workflow" / "deliverables" / "TASK-015"
INDEX = DATA / "sections.jsonl.gz"
BANDS = ("easy", "normal", "hard")
EASY_A, EASY_B = (9227843, 6), (84592, 5)


# ---------------------------------------------------------------- joining
def signature(sec: dict, level: dict) -> str:
    """The exact formula of runs/astra/cube_audit/inventory.py."""
    from gdmaker.learned import dataset_v2 as D
    return hashlib.sha256(json.dumps([D.layout_of(sec, float(sec["spawn_y"])), sec["speed"], sec.get("mini"),
                                      sec.get("upside_down"), D.fix_flags(level)], sort_keys=True).encode()).hexdigest()


def screened() -> list[dict]:
    with open(SCREENED, encoding="utf-8") as f:
        return [json.loads(line) for line in f]


def neighbour(sec: dict | None, here: dict, side: int, kept: set) -> dict:
    """What the dataset knows about the section before (side -1) or after (+1). ``state`` is ``none`` (the level
    starts or ends here), ``quiet`` (a played cube section without a required press: a real rest), ``active``
    (played, with presses) or ``unknown`` (never played or not passed: NOT a rest)."""
    if sec is None:
        return {"state": "none"}
    played = sec.get("sim") == "pass" and sec.get("mode") == "cube"
    state = "unknown" if not played or "presses" not in sec else "active" if sec["presses"] else "quiet"
    a, b = (sec, here) if side < 0 else (here, sec)
    gap = round(b["x0"] - (a["x0"] + a["length"]), 2)
    out = {"i": sec["i"], "state": state, "mode": sec.get("mode"), "speed": sec.get("speed"), "mini": sec.get("mini"),
           "upside_down": sec.get("upside_down"), "x0": sec["x0"], "length": sec["length"],
           "seconds": sec.get("seconds"), "sim": sec.get("sim"), "reasons": sec.get("reasons") or [],
           "geometry_stored": "rects" in sec, "spawn_y": sec.get("spawn_y"), "exit_y": sec.get("exit_y"),
           "in_screened": sec["i"] in kept, "x_gap": gap}
    # the state handed over: exit height of the earlier section against the entry height of the later one
    if a.get("exit_y") is None or b.get("spawn_y") is None:
        out["hand_over"] = "unknown"
    else:
        out["hand_over"] = "continuous" if abs(a["exit_y"] - b["spawn_y"]) <= 15.0 and abs(gap) < 0.5 else "discontinuous"
    return out


def index() -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    rows = screened()
    want: dict[int, dict[int, dict]] = defaultdict(dict)
    for r in rows:
        want[r["id"]][r["i"]] = r
    t0, seen, stats = time.time(), set(), Counter()
    bad: list = []
    pat = re.compile(rb'"level_id":\s*(\d+)')
    tmp = INDEX.with_suffix(".tmp")
    with gzip.open(tmp, "wt", encoding="utf-8") as out:
        for f in sorted(S1.glob("part-*.jsonl.gz")):
            with gzip.open(f) as fh:
                for line in fh:
                    m = pat.search(line[:400])
                    if m is None or int(m.group(1)) not in want:
                        continue
                    lvl = json.loads(line)
                    if lvl.get("sections") is None:
                        stats["records_without_sections"] += 1
                        continue
                    secs = sorted(lvl["sections"], key=lambda s: s["i"])
                    at = {s["i"]: k for k, s in enumerate(secs)}
                    if len(at) != len(secs):
                        stats["levels_with_repeated_section_numbers"] += 1
                    kept = want[lvl["level_id"]]
                    for i, r in kept.items():
                        key = (r["id"], i)
                        if i not in at or key in seen:
                            stats["missing_or_repeated_key"] += 1
                            continue
                        k = at[i]
                        s = secs[k]
                        ok = signature(s, lvl) == r["sig"]
                        stats["signature_ok" if ok else "signature_wrong"] += 1
                        same = (str(lvl.get("creator") or "") == r["creator"] and lvl["band"] == r["band"]
                                and len(s.get("presses", [])) == r["n"] and len(s["rects"]) == r["rects"])
                        stats["fields_ok" if same else "fields_wrong"] += 1
                        if not (ok and same):
                            bad.append(key)
                            continue
                        seen.add(key)
                        before = secs[k - 1] if k > 0 else None
                        after = secs[k + 1] if k + 1 < len(secs) else None
                        rec = {"id": r["id"], "i": i, "band": r["band"], "stars": lvl.get("stars"),
                               "creator": str(r["creator"]), "split": r["split"], "standard": r["standard"],
                               "copied_id": lvl.get("copied_id") or 0, "sig": r["sig"], "ms": r["ms"], "part": f.name,
                               "fix": [bool((lvl.get("settings") or {}).get(x)) for x in
                                       ("fix_gravity_bug", "fix_radius_collision")],
                               "speed": s["speed"], "mini": s.get("mini"), "upside_down": s.get("upside_down"),
                               "x0": s["x0"], "length": s["length"], "seconds": s.get("seconds"),
                               "spawn_y": s["spawn_y"], "spawn_rank": s.get("spawn_rank"), "exit_y": s.get("exit_y"),
                               "cut_at_rest": s.get("cut_at_rest"), "retimed": s.get("retimed"),
                               "counts": s.get("counts"), "rects": s["rects"], "objects": s["objects"],
                               "presses": s.get("presses", []),
                               "sections_in_level": len(secs),
                               "prev": neighbour(before, s, -1, set(kept)), "next": neighbour(after, s, 1, set(kept))}
                        out.write(json.dumps(rec, separators=(",", ":")) + "\n")
            print(f.name, len(seen), round(time.time() - t0), flush=True)
    tmp.replace(INDEX)
    creators = {sp: {r["creator"] for r in rows if r["split"] == sp} for sp in ("train", "val")}
    from gdmaker.learned.dataset_v2 import creator_split
    res = {"rows": len(rows), "unique_keys": len({(r["id"], r["i"]) for r in rows}), "joined": len(seen),
           "stats": dict(stats), "bad_keys": bad[:50], "seconds": round(time.time() - t0),
           "creator_field_types": dict(Counter(type(r["creator"]).__name__ for r in rows)),
           "missing_creator": sum(not r["creator"] for r in rows),
           "shared_train_val_creators": len(creators["train"] & creators["val"]),
           "creators": {k: len(v) for k, v in creators.items()},
           "split_matches_creator_hash": sum(creator_split(r["creator"]) == r["split"] for r in rows),
           "screened_sha256": hashlib.sha256(SCREENED.read_bytes()).hexdigest()}
    (DATA / "index_report.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
    print(json.dumps(res, indent=1))


def load_index() -> list[dict]:
    with gzip.open(INDEX, "rt", encoding="utf-8") as f:
        return [json.loads(line) for line in f]


# ---------------------------------------------------------------- near-duplicates
WINDOW = 3                  # blocks in one window of a section's picture
MIN_CONTENT = 3             # a window with fewer marks than this says nothing
SAME = 0.6                  # share of windows two sections have in common (of all the windows of either)
INSIDE, INSIDE_MIN = 0.8, 8          # or: this much of the shorter one lies in the longer one, by at least 8 DIFFERENT windows
COMMON = 400                # a window found in more sections than this is everybody's (flat floor with a spike)


def windows(r: dict) -> Counter:
    """What is seen in every run of three blocks: solid half-cells and objects by collision type. The place along the
    section is left out, so the same piece further along, or cut elsewhere, gives the same windows."""
    from gdmaker.learned.cube_struct import object_class
    phase = r["x0"] % 30
    n = int(-(-(r["length"] + phase) // 30))
    cols: list[set] = [set() for _ in range(n)]
    for a, b, c, d in r["rects"]:
        if d <= 0:
            continue
        for i in range(max(0, int((a + phase + 3) // 30)), min(n, int(-(-(c + phase - 3) // 30)))):
            for j in range(int((max(b, 0) + 3) // 15), min(40, int(-(-(d - 3) // 15)))):
                cols[i].add(("s", j))
    for o in r["objects"]:
        i = int((o[1] + phase) // 30)
        if 0 <= i < n and o[2] < 600:
            cols[i].add((object_class(o)[0], int(o[2] // 15)))
    frozen = [frozenset(c) for c in cols]
    out: Counter = Counter()
    for i in range(n - WINDOW + 1):
        w = tuple(frozen[i:i + WINDOW])
        if sum(map(len, w)) >= MIN_CONTENT:
            out[w] += 1
    return out


def alike(x: Counter, y: Counter) -> tuple[float, float, int]:
    """(share of all windows in common, share of the shorter one's, different windows in common)."""
    both = x & y
    i = sum(both.values())
    return i / max(1, sum((x | y).values())), i / max(1, min(sum(x.values()), sum(y.values()))), len(both)


def is_near_duplicate(x: Counter, y: Counter) -> bool:
    same, inside, different = alike(x, y)
    return (same >= SAME and different >= 2) or (inside >= INSIDE and different >= INSIDE_MIN)


def clusters(n: int, pairs) -> list[int]:
    """The cluster number (its lowest member) of each of n sections."""
    up = list(range(n))

    def root(i):
        while up[i] != i:
            up[i] = up[up[i]]
            i = up[i]
        return i

    for a, b in pairs:
        ra, rb = root(a), root(b)
        up[max(ra, rb)] = min(ra, rb)
    return [root(i) for i in range(n)]


def quarantine(splits: list[str], cluster: list[int]) -> list[int]:
    """Validation first: the TRAINING sections that share a cluster with any validation section. A validation section
    is never given up."""
    held = {c for c, s in zip(cluster, splits) if s == "val"}
    return [i for i, (c, s) in enumerate(zip(cluster, splits)) if s == "train" and c in held]


def duplicates() -> None:
    rows = load_index()
    seen = [windows(r) for r in rows]
    where: dict = defaultdict(list)
    for i, w in enumerate(seen):
        for h in w:
            where[h].append(i)
    near: set = set()
    for v in where.values():
        if len(v) <= COMMON:
            near.update((a, b) for k, a in enumerate(v) for b in v[k + 1:])
    pairs = [(a, b) for a, b in near if is_near_duplicate(seen[a], seen[b])]
    cl = clusters(len(rows), pairs)
    splits = [r["split"] for r in rows]
    out = quarantine(splits, cl)
    direct = {a if splits[a] == "train" else b for a, b in pairs if splits[a] != splits[b]}
    val_ids = {r["id"] for r in rows if r["split"] == "val"}
    val_sources = {r["copied_id"] for r in rows if r["split"] == "val" and r["copied_id"]}
    linked = [i for i, r in enumerate(rows) if r["split"] == "train"
              and (r["copied_id"] in val_ids or r["id"] in val_sources or (r["copied_id"] and r["copied_id"] in val_sources))]
    size = Counter(cl)
    q = set(out)

    def by_band(idx, standard=None):
        return {b: sum(rows[i]["band"] == b and (standard is None or rows[i]["standard"] == standard) for i in idx)
                for b in BANDS}

    train = [i for i, s in enumerate(splits) if s == "train"]
    per_cluster: dict = defaultdict(set)
    for i in train:
        if i not in q:
            per_cluster[cl[i]].add(i)
    res = {"method": {"window_blocks": WINDOW, "min_marks_in_a_window": MIN_CONTENT, "same_share": SAME,
                      "inside_share": INSIDE, "inside_min_different_windows": INSIDE_MIN,
                      "windows_ignored_for_finding_pairs_if_in_more_sections_than": COMMON,
                      "not_found": "mirrored or re-scaled copies, and copies whose blocks were moved by more than "
                                   "half a cell"},
           "pairs": len(pairs), "pairs_in_one_level": sum(rows[a]["id"] == rows[b]["id"] for a, b in pairs),
           "pairs_across_splits": sum(splits[a] != splits[b] for a, b in pairs),
           "clusters_of_two_or_more": sum(v > 1 for v in size.values()), "largest_cluster": max(size.values()),
           "sections_in_clusters": sum(v for v in size.values() if v > 1),
           "clusters_across_splits": len({cl[i] for i in out}),
           "training_rows": {"all": by_band(train), "standard": by_band(train, True)},
           "quarantined": {"all": by_band(out), "standard": by_band(out, True), "total": len(out),
                           "directly_like_a_validation_section": len(direct)},
           "training_rows_left": {"all": by_band([i for i in train if i not in q]),
                                  "standard": by_band([i for i in train if i not in q], True)},
           "training_rows_left_if_one_per_cluster": len(per_cluster),
           "validation_rows_dropped": 0,
           "copied_id_links": {"training_rows_whose_level_is_a_copy_related_to_a_validation_level": len(linked),
                               "of_these_quarantined_by_geometry": len(set(linked) & q), "by_band": by_band(linked),
                               "note": "a link between levels, not a near-duplicate by itself; reported, not removed"}}
    (DATA / "duplicates.json").write_text(json.dumps({
        "summary": res, "quarantined": sorted([rows[i]["id"], rows[i]["i"]] for i in out),
        "cluster": {f"{r['id']}/{r['i']}": cl[i] for i, r in enumerate(rows) if size[cl[i]] > 1}}), encoding="utf-8")
    print(json.dumps(res, indent=1))


# ---------------------------------------------------------------- local difficulty
def local_difficulty(r: dict) -> dict:
    """Plain counts of one stored section. ``ms`` is the dataset's own smallest window: rounded, measured once, and it
    may need the button held; it is not a short-tap window."""
    from gdmaker.ir import taxonomy
    t = max(0.1, float(r["seconds"] or 0))
    kinds = Counter(taxonomy.category(int(o[0])) for o in r["objects"])
    tops = [d for a, b, c, d in r["rects"] if d > 0]
    return {"presses_per_s": len(r["presses"]) / t, "hazards_per_s": kinds["hazard"] / t, "pads_per_s": kinds["pad"] / t,
            "orbs_per_s": kinds["orb"] / t, "top_span_blocks": (max(tops) - min(tops + [0.0])) / 30 if tops else 0.0,
            "entry_to_exit_blocks": abs(r["exit_y"] - r["spawn_y"]) / 30 if r["exit_y"] is not None else None,
            "stored_ms": r["ms"]}


def spread(values) -> dict:
    v = sorted(x for x in values if x is not None)
    if not v:
        return {"n": 0}
    return {"n": len(v), **{f"p{p}": round(float(v[min(len(v) - 1, int(p / 100 * len(v)))]), 2) for p in (10, 50, 90)}}


# ---------------------------------------------------------------- advisory clutter flag
SMALL = 90.0                # a floating piece narrower than three blocks may be called idle; a longer one is framing
CLOSE = 45.0                # an idle piece this close to a place where the player leaves or lands blurs it; so does a
                            # floor there that is level for less than a block
JUMP = 3.0                  # width or height differs by this factor from one small piece to the next
# every one of the three must be reached. Set once as the 75th percentile of the "tune" half of the study sections,
# but never lower than these floors
FLOORS = {"scatter": 0.5, "size_jumps": 0.25, "unclear": 0.25}


def stands(path_x, path_feet, rects) -> list[tuple[float, float, float]]:
    """(first x, last x, height) of every stay on a surface."""
    from gdmaker.data.steps import surface_rect
    out: list = []
    for x, f in zip(path_x, path_feet):
        r = surface_rect(rects, x, f) if f > 0.5 else None
        if f > 0.5 and (r is None or abs(r[3] - f) > 0.6):                       # in the air, or not quite down yet
            continue
        if out and abs(out[-1][2] - f) <= 2.0 and x - out[-1][1] <= 15.0:        # a seam between two blocks is no jump
            out[-1][1] = x
        else:
            out.append([x, x, f])
    return [tuple(s) for s in out]


def pieces(rects) -> list[tuple[float, float, float, float]]:
    """Bounding boxes of the solids that touch each other."""
    n, left = len(rects), set(range(len(rects)))
    out = []
    while left:
        todo, group = [left.pop()], []
        while todo:
            i = todo.pop()
            group.append(rects[i])
            a, b, c, d = rects[i]
            hit = [j for j in left if rects[j][0] <= c + 0.6 and rects[j][2] >= a - 0.6 and rects[j][1] <= d + 0.6
                   and rects[j][3] >= b - 0.6]
            left.difference_update(hit)
            todo += hit
        out.append((min(r[0] for r in group), min(r[1] for r in group), max(r[2] for r in group),
                    max(r[3] for r in group)))
    assert n or not out
    return sorted(out)


def clutter_measures(rects, path_x, path_feet, x_from: float, x_to: float) -> dict:
    """Three numbers about the solids within five blocks of the route. Hazards are not looked at, sizes and heights
    cost nothing by themselves, and a piece the player uses, that stands on the ground or that frames the route
    (three blocks or longer) never counts as idle."""
    from gdmaker.learned.cube_struct import clean_rects
    stay = [s for s in stands(path_x, path_feet, rects) if s[1] >= x_from and s[0] <= x_to]
    lo, hi = min(path_feet), max(path_feet)
    boxes, _ = clean_rects(rects, 1.5)
    ps = [p for p in pieces(boxes) if p[2] >= x_from and p[0] <= x_to and p[3] >= lo - 150 and p[1] <= hi + 180]

    def used(p):
        return any(abs(s[2] - d) <= 3 and s[1] >= a - 15 and s[0] <= c + 15
                   for s in stay for a, b, c, d in boxes if a >= p[0] - 1 and c <= p[2] + 1 and b >= p[1] - 1 and d <= p[3] + 1)

    small = [p for p in ps if p[1] > 1.0 and p[2] - p[0] < SMALL]
    idle = [p for p in small if not used(p)]
    ratio = [max((b[2] - b[0]) / (a[2] - a[0]), (a[2] - a[0]) / (b[2] - b[0]),
                 (b[3] - b[1]) / (a[3] - a[1]), (a[3] - a[1]) / (b[3] - b[1])) for a, b in zip(small, small[1:])]

    def floor_length(x, f):
        """Length of the level floor under a place: touching tops within two units of each other are one floor."""
        runs: list = []
        for r in sorted(r for r in boxes if abs(r[3] - f) <= 2.0):
            if runs and r[0] <= runs[-1][1] + 1.0:
                runs[-1][1] = max(runs[-1][1], r[2])
            else:
                runs.append([r[0], r[2]])
        return max((q - p for p, q in runs if p - 15.5 <= x <= q + 15.5), default=0.0)

    ends = [(x, s[2]) for s in stay for x in s[:2]]
    blurred = sum((f > 1.0 and floor_length(x, f) < 30.0)
                  or any(p[0] - CLOSE <= x <= p[2] + CLOSE and p[1] <= f + 30 + CLOSE and p[3] >= f + 2 for p in idle)
                  for x, f in ends)
    return {"scatter": round(len(idle) / max(1.0, (x_to - x_from) / 300.0), 3),      # idle pieces per ten blocks
            "size_jumps": round(sum(v >= JUMP for v in ratio) / len(ratio), 3) if len(ratio) >= 2 else 0.0,
            "unclear": round(blurred / len(ends), 3) if ends else 0.0,
            "small_floating_pieces": len(small), "idle_pieces": len(idle), "places": len(ends)}


def clutter_flag(m: dict, limits: dict) -> bool:
    """Advisory only, for a person to look at: all three at once."""
    return all(m[k] >= limits[k] for k in FLOORS)


def clutter() -> None:
    import cube_struct_eval as E
    by = {(r["id"], r["i"]): r for r in load_index()}
    got = []
    for row in E.lines(E.STUDY):
        if row["status"] != "verified":
            continue
        sec = by[(row["id"], row["i"])]
        run = E.replayed(sec, row)["run"]
        m = clutter_measures(sec["rects"], run["x"], [y - 15 for y in run["y"]], 0.0, float(sec["length"]))
        got.append({"id": row["id"], "i": row["i"], "band": row["band"], "part_of": row["part_of"], **m})
    tune = [g for g in got if g["part_of"] == "tune"]
    limits = {k: max(f, sorted(g[k] for g in tune)[int(0.75 * len(tune))]) for k, f in FLOORS.items()}
    for g in got:
        g["flag"] = clutter_flag(g, limits)
    conf = [g for g in got if g["part_of"] == "confirm"]

    def share(gs):
        return {"sections": len(gs), "flagged": sum(g["flag"] for g in gs),
                **{f"{k}_over_its_limit": sum(g[k] >= limits[k] for g in gs) for k in FLOORS}}

    res = {"status": "advisory, for review only; rejects nothing and is used by nothing",
           "limits": limits, "limits_from": "75th percentile of the tune half of the study sections, floors " + str(FLOORS),
           "references": [g for g in got if g["part_of"] == "reference"],
           "independent_training_sample": {"all": share(conf), **{b: share([g for g in conf if g["band"] == b]) for b in BANDS}},
           "flagged_examples": [[g["id"], g["i"], g["band"]] for g in conf if g["flag"]][:12],
           "s7_direct_v1_opening": s7_opening(limits)}
    (DATA / "clutter.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
    print(json.dumps(res, indent=1))


def s7_opening(limits: dict, seconds: float = 30.0) -> dict:
    """The cube part of the first 30 s of the level the s7 model drew, measured the same way: as a whole and in
    stretches of a usual section's length."""
    import s7_benchmarks as B
    import s7_direct_eval as SE
    from gdmaker import playability
    from gdmaker.sim import _build
    lv = B.load(ROOT / "artifacts" / "generated" / "pixelland_s7_direct_v1")
    rects = [tuple(float(v) for v in b) for b in SE.solid_boxes(lv["level"])]
    eng = playability._Engine(lv["level"], "cpp", built=_build(lv["level"]))
    s, xs, feet, pads = eng.initial(), [], [], []
    for hold in B.inputs_of(lv["validation"]):
        v = eng.view(s)
        if str(v["mode"]) != "cube" or v["dead"] or len(xs) > seconds * 240:
            break
        xs.append(float(v["x"]))
        feet.append(float(v["y"]) - 105.0)
        s = eng.step(s, bool(hold))
    near = [r for r in rects if r[0] <= xs[-1] + 60]
    whole = clutter_measures(near, xs, feet, 0.0, xs[-1])
    parts = []
    for k in range(int(xs[-1] // 450) + 1):                    # every 15 blocks, so nothing is cut in two unseen
        a, b = k * 450.0, min(xs[-1], k * 450.0 + 900.0)
        if b - a < 300:
            continue
        idx = [i for i, x in enumerate(xs) if a <= x <= b]
        m = clutter_measures([r for r in near if r[2] >= a - 60 and r[0] <= b + 60], xs[idx[0]:idx[-1] + 1],
                             feet[idx[0]:idx[-1] + 1], a, b)
        parts.append({"x": [a, round(b)], **m, "flag": clutter_flag(m, limits)})
    return {"cube_part_ends_at_x": round(xs[-1]), "seconds": round(len(xs) / 240, 1), "whole": whole,
            "flag": clutter_flag(whole, limits), "stretches_of_30_blocks": parts}


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=("index", "duplicates", "clutter"))
    sys.path.insert(0, str(ROOT / "scripts"))
    globals()[ap.parse_args().command]()
