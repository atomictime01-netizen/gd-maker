"""L1-grid (docs/LEARNED_DESIGN_PLAN.md §9): rated cube sections written into the path-windowed 2D grid
(gdmaker.learned.pathgrid) and drawn back. Do they play and keep their content like the originals?

    python -I scripts/learned_l1_grid.py offsets               -> runs/learned/pin_offsets.json (rated parts 31-40)
    python -I scripts/learned_l1_grid.py run [--workers 4]     -> runs/learned/l1_grid.json (the §8 held-out sample)
    python -I scripts/learned_l1_grid.py pictures              -> runs/learned/l1_grid_pictures/ (the §8 pairs)
    python -I scripts/learned_l1_grid.py diag [--workers 4]    -> runs/learned/l1_grid_diag.json (search noise; the
                                                                  ±5-block window alone, exact geometry)
    python -I scripts/learned_l1_grid.py vocab                 -> runs/learned/pin_vocab_s7.json (canonical pins,
                                                                  parts 31-39)
    python -I scripts/learned_l1_grid.py canonical-check [--workers 4]   -> runs/learned/l1_grid_canonical.json and
        .agent-workflow/deliverables/TASK-002/ (300 held-out cube + 100 held-out ship sections on the canonical s7
        grid; contact sheet of 6 + 6)

The sample is the 1,800 sections of runs/learned/l1_heldout_s7.json (every speed and band, mini and upside-down
included). Each section is played in its original form first (search, then comfortable timing); only sections the
simulator plays are judged.
"""
from __future__ import annotations

import argparse
import gzip
import json
import random
import sys
import time
from collections import Counter, defaultdict
from multiprocessing import Pool
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

SECTIONS = ROOT / "data" / "sections" / "s1"
HELDOUT = ROOT / "runs" / "learned" / "l1_heldout_s7.json"
OFFSETS = ROOT / "runs" / "learned" / "pin_offsets.json"
OUT = ROOT / "runs" / "learned" / "l1_grid.json"
PICS = ROOT / "runs" / "learned" / "l1_grid_pictures"
BAR = 0.80


def _fix(lvl):
    return (bool(lvl["settings"]["fix_gravity_bug"]), bool(lvl["settings"]["fix_radius_collision"]))


def _played(s):
    return s.get("mode") == "cube" and s.get("sim") == "pass" and s.get("presses")


def cmd_offsets(args) -> int:
    from gdmaker.learned import pathgrid as pg
    parts = sorted(SECTIONS.glob("part-2026_50k_rated-*.jsonl.gz"))[30:40]
    secs = []
    for part in parts:
        with gzip.open(part, "rt", encoding="utf-8") as f:
            for line in f:
                lvl = json.loads(line)
                secs += [s for s in lvl.get("sections") or [] if _played(s)]
    out = {}
    for name, (cell, _how) in pg.VARIANTS.items():
        out[str(cell)] = {str(k): v for k, v in pg.pin_offsets(secs, cell).items()}
    OFFSETS.write_text(json.dumps(out), encoding="utf-8")
    print(len(secs), "sections from", len(parts), "parts ->", OFFSETS)
    return 0


def judge(sec, lvl, offsets) -> dict:
    from gdmaker.learned import pathgrid as pg
    from gdmaker.learned import steplang as sl
    fix = _fix(lvl)
    flags = dict(mini=bool(sec.get("mini")), upside_down=bool(sec.get("upside_down")))
    orig_lay = {"rects": sec["rects"], "objects": sec["objects"], "spawn_y": sec["spawn_y"], "length": sec["length"]}
    o = sl.play(orig_lay, sec["speed"], fix, time_limit=20.0, want_path=True, **flags)
    row = {"speed": sec["speed"], "band": lvl["band"], "mini": flags["mini"], "upside_down": flags["upside_down"]}
    if not o["pass"] or o.get("presses") is None:
        row["skip"] = "original not played" if not o["pass"] else "original: no comfortable timing"
        return row
    row["orig"] = {k: o[k] for k in ("presses", "min_window_ms", "orbs", "pads")}
    band = pg.PathBand(o["path"])
    for name, (cell, _how) in pg.VARIANTS.items():
        g = pg.encode(sec, band, name, {int(k): tuple(v) for k, v in offsets[str(cell)].items()})
        lay = pg.decode(g, sec["spawn_y"], sec["length"])
        r = sl.play(lay, sec["speed"], fix, time_limit=20.0, **flags)
        same = bool(r["pass"] and r.get("presses") is not None
                    and abs(r["presses"] - o["presses"]) <= 1 and (r["presses"] > 0 or o["presses"] == 0)
                    and r["orbs"] == o["orbs"] and r["pads"] == o["pads"])
        cmp_ = pg.compare(orig_lay, lay, band)
        row[name] = {"same": same, "pass": r["pass"], "presses": r.get("presses"), "orbs": r.get("orbs"),
                     "pads": r.get("pads"), "min_window_ms": r.get("min_window_ms"), **cmp_,
                     "cells": int(g["solid"].sum()), "pins": len(g["pins"]), "dropped": g["dropped"],
                     "classes": sorted({str(p[0]) for p in g["pins"]})}
    return row


def run_part(job) -> list[dict]:
    part, wanted, offsets = job
    out = []
    want = {(r["level_id"], r["i"]) for r in wanted}
    with gzip.open(SECTIONS / part, "rt", encoding="utf-8") as f:
        for line in f:
            lvl = json.loads(line)
            lid = int(lvl.get("level_id", -1))
            for sec in lvl.get("sections") or []:
                if (lid, sec.get("i")) in want:
                    try:
                        row = judge(sec, lvl, offsets)
                    except Exception as e:  # one broken section must not stop a part
                        row = {"skip": f"exception: {type(e).__name__}: {e}"[:120]}
                    row.update(level_id=lid, i=sec["i"], part=part)
                    out.append(row)
    return out


def summary(rows) -> dict:
    from gdmaker.learned import pathgrid as pg
    judged = [r for r in rows if "skip" not in r]
    s = {"sampled": len(rows), "judged": len(judged), "skipped": dict(Counter(r["skip"] for r in rows if "skip" in r)),
         "bar": BAR, "variants": {}}
    for name in pg.VARIANTS:
        vs = [r[name] for r in judged]
        area = sum(v["solid_area"] for v in vs)
        hz = sum(v["hazards"] for v in vs)
        same = sum(v["same"] for v in vs) / max(1, len(vs))
        kept = sum(v["solid_kept"] for v in vs) / max(1, area)
        hkept = sum(min(v["hazards_redrawn"], v["hazards"]) for v in vs) / max(1, hz)
        by = defaultdict(list)
        for r in judged:
            by["mini" if r["mini"] else "upside down" if r["upside_down"] else "normal"].append(r[name]["same"])
            by[r["speed"]].append(r[name]["same"])
        classes = Counter(c for v in vs for c in v["classes"])
        s["variants"][name] = {
            "a_same": round(same, 3), "a_beatable": round(sum(v["pass"] for v in vs) / max(1, len(vs)), 3),
            "b_solid_kept": round(kept, 3), "b_solid_added": round(sum(v["solid_added"] for v in vs) / max(1, area), 3),
            "b_hazards_kept": round(hkept, 3),
            "verdict_a_b": "met" if same >= BAR and kept >= BAR and hkept >= BAR else "not met",
            "same_by": {k: {"n": len(v), "same": round(sum(v) / len(v), 3)} for k, v in sorted(by.items())},
            "median_cells": sorted(v["cells"] for v in vs)[len(vs) // 2] if vs else None,
            "median_pins": sorted(v["pins"] for v in vs)[len(vs) // 2] if vs else None,
            "pin_classes": len(classes),
            "pin_classes_for_99pct": _cover(classes, 0.99),
        }
    return s


def _cover(counter: Counter, share: float) -> int:
    tot, run = sum(counter.values()), 0
    for k, (_c, n) in enumerate(counter.most_common(), 1):
        run += n
        if run >= share * tot:
            return k
    return len(counter)


def cmd_run(args) -> int:
    offsets = json.loads(OFFSETS.read_text(encoding="utf-8"))
    rows = json.loads(HELDOUT.read_text(encoding="utf-8"))["rows"]
    by_part = defaultdict(list)
    for r in rows:
        by_part[r["part"]].append(r)
    t0 = time.time()
    with Pool(args.workers) as pool:
        out = [r for chunk in pool.imap_unordered(run_part, [(p, rs, offsets) for p, rs in sorted(by_part.items())])
               for r in chunk]
    s = summary(out)
    s["seconds"] = round(time.time() - t0)
    OUT.write_text(json.dumps({"summary": s, "rows": out}, indent=1), encoding="utf-8")
    print(json.dumps(s, indent=1))
    return 0


def cmd_pictures(args) -> int:
    from PIL import Image

    from gdmaker.data.sections import layout_level
    from gdmaker.learned import pathgrid as pg
    from gdmaker.learned import steplang as sl
    from gdmaker.render import render_level
    offsets = json.loads(OFFSETS.read_text(encoding="utf-8"))
    res = {(r["level_id"], r["i"]): r for r in json.loads(OUT.read_text(encoding="utf-8"))["rows"]}
    # the same 12 sections as runs/learned/l1_pictures (scripts/learned_l1.py pictures, seed 20261215)
    rows = json.loads(HELDOUT.read_text(encoding="utf-8"))["rows"]
    tried = [r for r in rows if "skip" not in r]
    picks = [tried[k] for k in random.Random(20261215).sample(range(len(tried)), min(12, len(tried)))]
    PICS.mkdir(parents=True, exist_ok=True)
    for n, r in enumerate(picks):
        with gzip.open(SECTIONS / r["part"], "rt", encoding="utf-8") as f:
            for line in f:
                lvl = json.loads(line)
                if int(lvl.get("level_id", -1)) == r["level_id"]:
                    break
        sec = next(s for s in lvl["sections"] if s["i"] == r["i"])
        fix = _fix(lvl)
        flags = dict(mini=bool(sec.get("mini")), upside_down=bool(sec.get("upside_down")))
        o = sl.play({"rects": sec["rects"], "objects": sec["objects"], "spawn_y": sec["spawn_y"],
                     "length": sec["length"]}, sec["speed"], fix, time_limit=20.0, want_path=True, **flags)
        band = pg.PathBand(o["path"])
        drop = max(0.0, (sec["spawn_y"] - 105.0 - 4 * 30.0) // 30 * 30)
        res_row = res.get((r["level_id"], r["i"]), {})
        lays = [("rated section", {"rects": sec["rects"], "objects": sec["objects"]}, "")]
        for name in args.variants:
            cell, _how = pg.VARIANTS[name]
            g = pg.encode(sec, band, name, {int(k): tuple(v) for k, v in offsets[str(cell)].items()})
            v = res_row.get(name, {})
            verdict = "same" if v.get("same") else ("plays differently" if v.get("pass") else "not beatable")
            lays.append((f"grid {name}", pg.decode(g, sec["spawn_y"], sec["length"]),
                         f"; {verdict}; solid kept {v.get('solid_kept', 0) / max(1, v.get('solid_area', 1)):.0%}"))
        tiles = []
        for name, lay, note in lays:
            if drop:
                lay = dict(lay, rects=[[q[0], q[1] - drop, q[2], q[3] - drop] for q in lay["rects"] if q[3] - drop > 0],
                           objects=[[q[0], q[1], q[2] - drop] + list(q[3:]) for q in lay["objects"] if q[2] - drop > 0])
            f = PICS / f"_{n}_{len(tiles)}.png"
            low = f", drawn {int(drop // 30)} blocks lower" if drop else ""
            render_level(layout_level(lay, "cube", sec["speed"], **flags), f, scale=0.8,
                         row_width_px=int(sec["length"] * 0.8) + 160,
                         title=f"{n + 1}. {name} ({sec['speed']}, {lvl['band']}{note}{low})")
            tiles.append(Image.open(f))
        w = max(t.width for t in tiles)
        img = Image.new("RGB", (w, sum(t.height for t in tiles) + 12 * len(tiles)), (255, 255, 255))
        y = 0
        for t in tiles:
            img.paste(t, (0, y))
            y += t.height + 12
        img.save(PICS / f"pair_{n + 1:02d}.png")
        for t in tiles:
            t.close()
        for f in PICS.glob(f"_{n}_*.png"):
            f.unlink()
    print(len(picks), "pictures ->", PICS)
    return 0


# ================================================================ TASK-002: canonical pins, ship, diagnostic
VOCAB = ROOT / "runs" / "learned" / "pin_vocab_s7.json"
CANON = ROOT / "runs" / "learned" / "l1_grid_canonical.json"
DIAG = ROOT / "runs" / "learned" / "l1_grid_diag.json"
DELIVER = ROOT / ".agent-workflow" / "deliverables" / "TASK-002"
SHIP_PORTAL = 13
CUBE_BARS = {"beatable": 0.90, "solid_kept": 0.95, "hazards_kept": 0.95}
SHIP_BARS = {"flyable": 0.85, "solid_kept": 0.90, "hazards_kept": 0.90}


def _vocab_parts():
    return sorted(SECTIONS.glob("part-2026_50k_rated-*.jsonl.gz"))[30:40]


def _heldout_parts():
    return sorted({r["part"] for r in json.loads(HELDOUT.read_text(encoding="utf-8"))["rows"]})


def cmd_vocab(args) -> int:
    """The canonical pin vocabulary for the s7 grid, from every eligible section (all modes) of parts 31-39,
    which no held-out sample uses."""
    from gdmaker.learned import pathgrid as pg
    secs = []
    for part in _vocab_parts():
        with gzip.open(part, "rt", encoding="utf-8") as f:
            for line in f:
                secs += [s for s in json.loads(line).get("sections") or [] if s.get("objects")]
    v = pg.Vocab.build(secs, pg.VARIANTS["s7"][0])
    VOCAB.write_text(json.dumps(v.to_json(), indent=1), encoding="utf-8")
    print(len(secs), "sections;", len(v.types), "types cover", f"{v.coverage:.4f}", "of",
          sum(v.counts.values()), "pins; heads", v.heads(), "->", VOCAB)
    return 0


def _replay_path(built, inputs, goal, mode_of_sub):
    """Replay inputs on the C++ engine: path [(x, feet)] and the orbs and pads used."""
    from gdmaker import playability
    from gdmaker.ir import taxonomy
    eng = playability._Engine(mode_of_sub, "auto", built=built)
    s, path, seen = eng.initial(), [], set()
    for k in range(len(inputs) + 4800):
        v = eng.view(s)
        seen |= set(v["activated"])
        path.append((v["x"], v["y"] - 105.0))
        if v["dead"] or v["x"] >= goal:
            break
        s = eng.step(s, k < len(inputs) and inputs[k])
    cats = [taxonomy.category(built.objects[u].id) for u in seen if u < len(built.objects)]
    return path, cats.count("orb"), cats.count("pad")


def fly(layout: dict, speed: str, fix, mini: bool, upside_down: bool, want_path: bool = False,
        time_limit: float = 20.0) -> dict:
    """A ship section flown from its spawn height: narrow search first (1,000 states, input every 4 ticks;
    CLAUDE.md), then a wider one (4,000 states, every 2 ticks) before calling it not flown."""
    from gdmaker import sim
    from gdmaker.data.sections import layout_level
    _c, fast, lvl, _s = sim._gdgen()
    sub = layout_level(layout, "ship", speed, mini, upside_down, fix_gravity_bug=fix[0], fix_radius_collision=fix[1])
    header, objs = sub.sim_input()
    built = lvl.build_level(header, objs, triggers=False)
    built.spawn_y = layout["spawn_y"]
    goal = layout["length"]
    res = None
    for frontier, period, tl in ((1000, 4, time_limit), (4000, 2, 1.5 * time_limit)):
        res = fast.FastSimulator(built).find_path(goal_x=goal, max_ticks=int(goal / 1.2) + 2400, input_period=period,
                                                  max_frontier=frontier, time_limit=tl, bucket=True)
        if res.passed:
            break
    if not res.passed:
        return {"pass": False, "max_x": round(res.max_x, 1)}
    path, orbs, pads = _replay_path(built, list(res.inputs), goal, sub)
    out = {"pass": True, "orbs": orbs, "pads": pads}
    if want_path:
        out["path"] = path
    return out


def _ship_candidates(lvl):
    """Ship sections of a level that start at their own (not free-mode) portal, with their spawn height."""
    for sec in lvl.get("sections") or []:
        if sec.get("mode") != "ship" or not sec.get("rects") and not sec.get("objects"):
            continue
        portal = [o for o in sec.get("objects", []) if int(o[0]) == SHIP_PORTAL and o[1] <= 1.0]
        if not portal or any(str(k) == "111" and str(v) == "1" for k, v in portal[0][6]):
            continue
        if not (60.0 <= sec["length"] <= 1500.0):
            continue
        yield sec, portal[0][2] + 90.0


def _judge_canonical(sec, lvl, vocab, mode, spawn_y=None) -> dict:
    from gdmaker.learned import pathgrid as pg
    from gdmaker.learned import steplang as sl
    fix = _fix(lvl)
    flags = dict(mini=bool(sec.get("mini")), upside_down=bool(sec.get("upside_down")))
    lay = {"rects": sec.get("rects", []), "objects": sec.get("objects", []),
           "spawn_y": spawn_y if spawn_y is not None else sec["spawn_y"], "length": sec["length"]}
    row = {"mode": mode, "speed": sec["speed"], "band": lvl["band"], **flags}
    if mode == "cube":
        o = sl.play(lay, sec["speed"], fix, time_limit=20.0, want_path=True, **flags)
        ok_orig = o["pass"] and o.get("presses") is not None
    else:
        o = fly(lay, sec["speed"], fix, want_path=True, **flags)
        ok_orig = o["pass"]
    if not ok_orig:
        row["skip"] = "original not played" if not o["pass"] else "original: no comfortable timing"
        return row
    row["orig"] = {k: o.get(k) for k in ("presses", "min_window_ms", "orbs", "pads")}
    band = pg.PathBand(o["path"])
    g = pg.encode(sec, band, "s7", {}, vocab)
    red = pg.decode(g, lay["spawn_y"], sec["length"])
    if mode == "cube":
        r = sl.play(red, sec["speed"], fix, time_limit=20.0, **flags)
        same = bool(r["pass"] and r.get("presses") is not None
                    and abs(r["presses"] - o["presses"]) <= 1 and (r["presses"] > 0 or o["presses"] == 0)
                    and r["orbs"] == o["orbs"] and r["pads"] == o["pads"])
    else:
        r = fly(red, sec["speed"], fix, **flags)
        same = bool(r["pass"] and r["orbs"] == o["orbs"] and r["pads"] == o["pads"])
    row["s7c"] = {"same": same, "pass": r["pass"], "presses": r.get("presses"), "orbs": r.get("orbs"),
                  "pads": r.get("pads"), "min_window_ms": r.get("min_window_ms"), **pg.compare(lay, red, band),
                  "pins": len(g["pins"]), "oov": g["oov"], "types": sorted({str(p[0][0]) for p in g["pins"]})}
    return row


def _canonical_part(job):
    part, cube_keys, ship_keys, vocab_json = job
    from gdmaker.learned import pathgrid as pg
    vocab = pg.Vocab(vocab_json)
    out = []
    with gzip.open(SECTIONS / part, "rt", encoding="utf-8") as f:
        for line in f:
            lvl = json.loads(line)
            lid = int(lvl.get("level_id", -1))
            for sec in lvl.get("sections") or []:
                key = (lid, sec.get("i"))
                try:
                    if key in cube_keys:
                        row = _judge_canonical(sec, lvl, vocab, "cube")
                    elif key in ship_keys:
                        spawn = next((sp for s2, sp in _ship_candidates({"sections": [sec]})), None)
                        row = _judge_canonical(sec, lvl, vocab, "ship", spawn)
                    else:
                        continue
                except Exception as e:  # one broken section must not stop a part
                    row = {"mode": "cube" if key in cube_keys else "ship",
                           "skip": f"exception: {type(e).__name__}: {e}"[:120]}
                row.update(level_id=lid, i=sec["i"], part=part)
                out.append(row)
    return out


def _median(xs):
    xs = sorted(x for x in xs if x is not None)
    return round(xs[len(xs) // 2], 1) if xs else None


def _canonical_summary(rows, vocab) -> dict:
    s = {"vocab": {"types": len(vocab.types), "coverage_on_vocab_parts": round(vocab.coverage, 4),
                   "heads": vocab.heads()}}
    pins = sum(r["s7c"]["pins"] for r in rows if "s7c" in r)
    oov = sum(r["s7c"]["oov"] for r in rows if "s7c" in r)
    s["vocab"]["coverage_on_heldout_pins"] = round(1 - oov / max(1, pins), 4)
    s["vocab"]["heldout_sections_with_oov_pins"] = sum(1 for r in rows if "s7c" in r and r["s7c"]["oov"])
    for mode, bars in (("cube", CUBE_BARS), ("ship", SHIP_BARS)):
        rs = [r for r in rows if r.get("mode") == mode]
        j = [r for r in rs if "s7c" in r]
        v = [r["s7c"] for r in j]
        area = sum(x["solid_area"] for x in v)
        hz = sum(x["hazards"] for x in v)
        m = {"sampled": len(rs), "judged": len(j), "skipped": dict(Counter(r["skip"] for r in rs if "skip" in r)),
             "solid_kept": round(sum(x["solid_kept"] for x in v) / max(1, area), 3),
             "solid_added": round(sum(x["solid_added"] for x in v) / max(1, area), 3),
             "hazards_kept": round(sum(min(x["hazards_redrawn"], x["hazards"]) for x in v) / max(1, hz), 3),
             "same": round(sum(x["same"] for x in v) / max(1, len(v)), 3)}
        rate = round(sum(x["pass"] for x in v) / max(1, len(v)), 3)
        m["beatable" if mode == "cube" else "flyable"] = rate
        if mode == "cube":
            b = [r for r in j if r["s7c"]["pass"] and r["s7c"]["presses"] is not None]
            m["difficulty_among_beatable"] = {
                "n": len(b),
                "mean_presses": [round(sum(r["orig"]["presses"] for r in b) / max(1, len(b)), 2),
                                 round(sum(r["s7c"]["presses"] for r in b) / max(1, len(b)), 2)],
                "share_using_an_orb": [round(sum(r["orig"]["orbs"] > 0 for r in b) / max(1, len(b)), 3),
                                       round(sum(r["s7c"]["orbs"] > 0 for r in b) / max(1, len(b)), 3)],
                "mean_orbs": [round(sum(r["orig"]["orbs"] for r in b) / max(1, len(b)), 2),
                              round(sum(r["s7c"]["orbs"] for r in b) / max(1, len(b)), 2)],
                "median_tightest_tap_ms": [_median(r["orig"]["min_window_ms"] for r in b),
                                           _median(r["s7c"]["min_window_ms"] for r in b)],
                "share_still_needing_a_press": round(sum(r["s7c"]["presses"] > 0 for r in b) / max(1, len(b)), 3),
                "note": "pairs are [original, canonical s7 redrawn, played on its own comfortable path]"}
            by = defaultdict(list)
            for r in j:
                by["mini" if r["mini"] else "upside down" if r["upside_down"] else "normal"].append(r["s7c"]["pass"])
                by[r["speed"]].append(r["s7c"]["pass"])
            m["beatable_by"] = {k: {"n": len(x), "rate": round(sum(x) / len(x), 3)} for k, x in sorted(by.items())}
        else:
            by = defaultdict(list)
            for r in j:
                by[r["speed"]].append(r["s7c"]["pass"])
            m["flyable_by_speed"] = {k: {"n": len(x), "rate": round(sum(x) / len(x), 3)} for k, x in sorted(by.items())}
        m["bars"] = {k: {"bar": b_, "value": m[k], "met": m[k] >= b_} for k, b_ in bars.items()}
        s[mode] = m
    return s


def cmd_canonical_check(args) -> int:
    """TASK-002: the canonical s7 grid on 300 held-out cube and 100 held-out ship sections."""
    from gdmaker.learned import pathgrid as pg
    if not VOCAB.exists():
        cmd_vocab(args)
    vocab_json = json.loads(VOCAB.read_text(encoding="utf-8"))
    vocab = pg.Vocab(vocab_json)
    rng = random.Random(args.seed)
    held = [r for r in json.loads(HELDOUT.read_text(encoding="utf-8"))["rows"]]
    cube = rng.sample(held, min(args.cube, len(held)))
    ships = []
    for part in _heldout_parts():
        with gzip.open(SECTIONS / part, "rt", encoding="utf-8") as f:
            for line in f:
                lvl = json.loads(line)
                ships += [(part, int(lvl.get("level_id", -1)), s["i"]) for s, _sp in _ship_candidates(lvl)]
    ships = rng.sample(ships, min(args.ship, len(ships)))
    jobs = defaultdict(lambda: (set(), set()))
    for r in cube:
        jobs[r["part"]][0].add((r["level_id"], r["i"]))
    for part, lid, i in ships:
        jobs[part][1].add((lid, i))
    t0 = time.time()
    with Pool(args.workers) as pool:
        rows = [r for chunk in pool.imap_unordered(_canonical_part, [(p, c, s, vocab_json) for p, (c, s) in
                                                                      sorted(jobs.items())]) for r in chunk]
    s = _canonical_summary(rows, vocab)
    s["seconds"] = round(time.time() - t0)
    s["sample"] = {"seed": args.seed, "cube_from": str(HELDOUT.relative_to(ROOT)), "ship_candidates": len(ships),
                   "parts": "held-out parts 1-30 (vocabulary from parts 31-39)"}
    CANON.write_text(json.dumps({"summary": s, "rows": rows}, indent=1), encoding="utf-8")
    DELIVER.mkdir(parents=True, exist_ok=True)
    (DELIVER / "canonical_s7_summary.json").write_text(json.dumps(s, indent=1), encoding="utf-8")
    print(json.dumps(s, indent=1))
    if not args.no_sheet:
        sheet(rows, vocab)
    return 0


def _layout_of(sec, spawn):
    return {"rects": sec.get("rects", []), "objects": sec.get("objects", []), "spawn_y": spawn, "length": sec["length"]}


def sheet(rows, vocab, n: int = 6):
    """Contact sheet: 6 cube and 6 ship sections, original above canonical s7, picked at random among judged."""
    from PIL import Image, ImageDraw

    from gdmaker.data.sections import layout_level
    from gdmaker.learned import pathgrid as pg
    from gdmaker.learned import steplang as sl
    from gdmaker.render import render_level
    rng = random.Random(20261215)
    tmp = DELIVER / "_tiles"
    tmp.mkdir(parents=True, exist_ok=True)
    strips = []
    for mode in ("cube", "ship"):
        judged = [r for r in rows if r.get("mode") == mode and "s7c" in r]
        for r in rng.sample(judged, min(n, len(judged))):
            with gzip.open(SECTIONS / r["part"], "rt", encoding="utf-8") as f:
                for line in f:
                    lvl = json.loads(line)
                    if int(lvl.get("level_id", -1)) == r["level_id"]:
                        break
            sec = next(s for s in lvl["sections"] if s["i"] == r["i"])
            fix = _fix(lvl)
            flags = dict(mini=bool(sec.get("mini")), upside_down=bool(sec.get("upside_down")))
            spawn = sec["spawn_y"] if mode == "cube" else next(sp for _s, sp in _ship_candidates({"sections": [sec]}))
            lay = _layout_of(sec, spawn)
            o = (sl.play(lay, sec["speed"], fix, time_limit=20.0, want_path=True, **flags) if mode == "cube"
                 else fly(lay, sec["speed"], fix, want_path=True, **flags))
            red = pg.decode(pg.encode(sec, pg.PathBand(o["path"]), "s7", {}, vocab), spawn, sec["length"])
            v = r["s7c"]
            verdict = "same" if v["same"] else ("beaten differently" if v["pass"] else "not beaten")
            low = max(0.0, (min(pt[1] for pt in o["path"]) - 4 * 30.0) // 30 * 30)
            for k, (name, l2, note) in enumerate((("original", lay, ""), ("canonical s7", red, f"; {verdict}; solid kept "
                                                  f"{v['solid_kept'] / max(1, v['solid_area']):.0%}; hazards "
                                                  f"{v['hazards_redrawn']}/{v['hazards']}"))):
                if low:
                    l2 = dict(l2, rects=[[q[0], q[1] - low, q[2], q[3] - low] for q in l2["rects"] if q[3] - low > 0],
                              objects=[[q[0], q[1], q[2] - low] + list(q[3:]) for q in l2["objects"] if q[2] - low > 0])
                f = tmp / f"{mode}_{len(strips)}_{k}.png"
                render_level(layout_level(l2, mode, sec["speed"], **flags), f, scale=0.6,
                             row_width_px=int(min(sec["length"], 1500) * 0.6) + 120,
                             title=f"{mode} {len(strips) % n + 1} {name} ({sec['speed']}, {lvl['band']}"
                                   f"{', mini' if flags['mini'] else ''}{', upside down' if flags['upside_down'] else ''}"
                                   f"{note}{f', drawn {int(low // 30)} blocks lower' if low else ''})")
            strips.append((mode, [tmp / f"{mode}_{len(strips)}_{k}.png" for k in (0, 1)]))
    tiles = [[Image.open(p) for p in ps] for _m, ps in strips]
    colw = max(t.width for pair in tiles for t in pair)
    cells = [sum(t.height for t in pair) + 18 for pair in tiles]
    half = len(tiles) // 2
    h = max(sum(cells[:half]), sum(cells[half:])) + 40
    img = Image.new("RGB", (2 * colw + 30, h), (255, 255, 255))
    d = ImageDraw.Draw(img)
    d.text((10, 8), "TASK-002 canonical s7 grid: left column cube, right column ship; each pair = original above "
                    "canonical s7 redrawn", fill=(0, 0, 0))
    for col, block in enumerate((tiles[:half], tiles[half:])):
        y = 30
        for pair in block:
            for t in pair:
                img.paste(t, (10 + col * (colw + 10), y))
                y += t.height
            y += 18
    out = DELIVER / "canonical_s7_cube_ship.png"
    img.save(out)
    for pair in tiles:
        for t in pair:
            t.close()
    for p in tmp.glob("*.png"):
        p.unlink()
    tmp.rmdir()
    print("contact sheet ->", out)


def _diag_part(job):
    """Every 6th judged section of the L1-grid run: the original searched twice (search noise) and the section
    cropped to the ±5-block window with exact geometry."""
    from gdmaker.learned import pathgrid as pg
    from gdmaker.learned import steplang as sl
    part, want = job
    out = []
    with gzip.open(SECTIONS / part, "rt", encoding="utf-8") as f:
        for line in f:
            lvl = json.loads(line)
            lid = int(lvl.get("level_id", -1))
            for sec in lvl.get("sections") or []:
                if (lid, sec.get("i")) not in want:
                    continue
                fix = _fix(lvl)
                flags = dict(mini=bool(sec.get("mini")), upside_down=bool(sec.get("upside_down")))
                lay = _layout_of(sec, sec["spawn_y"])
                o = sl.play(lay, sec["speed"], fix, time_limit=20.0, want_path=True, **flags)
                if not o["pass"] or o.get("presses") is None:
                    continue
                o2 = sl.play(lay, sec["speed"], fix, time_limit=20.0, **flags)
                band = pg.PathBand(o["path"])

                def inside(x, ya, yb):
                    lo, hi = band.bounds(x - 30.0, x + 30.0)
                    return yb >= lo - pg.WINDOW and ya <= hi + pg.WINDOW
                crop = dict(lay, rects=[r for r in lay["rects"] if any(inside(x, r[1], r[3]) for x in
                                                                      range(int(r[0]), int(r[2]) + 1, 15))],
                            objects=[q for q in lay["objects"] if inside(q[1], q[2], q[2])])
                w = sl.play(crop, sec["speed"], fix, time_limit=20.0, **flags)

                def same(r):
                    return bool(r["pass"] and r.get("presses") is not None and abs(r["presses"] - o["presses"]) <= 1
                                and (r["presses"] > 0 or o["presses"] == 0) and r["orbs"] == o["orbs"]
                                and r["pads"] == o["pads"])
                out.append({"level_id": lid, "i": sec["i"], "replay": same(o2), "window": same(w)})
    return out


def cmd_diag(args) -> int:
    rows = [r for r in json.loads(OUT.read_text(encoding="utf-8"))["rows"] if "skip" not in r][::args.every]
    by = defaultdict(set)
    for r in rows:
        by[r["part"]].add((r["level_id"], r["i"]))
    t0 = time.time()
    with Pool(args.workers) as pool:
        res = [x for chunk in pool.imap_unordered(_diag_part, list(by.items())) for x in chunk]
    n = max(1, len(res))
    s = {"sections": len(res), "seconds": round(time.time() - t0),
         "original_searched_again_same": round(sum(r["replay"] for r in res) / n, 3),
         "window_crop_only_exact_geometry_same": round(sum(r["window"] for r in res) / n, 3)}
    DIAG.write_text(json.dumps(res), encoding="utf-8")
    print(json.dumps(s, indent=1))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("offsets")
    r = sub.add_parser("run")
    r.add_argument("--workers", type=int, default=4)
    p = sub.add_parser("pictures")
    p.add_argument("--variants", nargs="+", default=["c15", "s15"])
    sub.add_parser("vocab")
    c = sub.add_parser("canonical-check")
    c.add_argument("--workers", type=int, default=4)
    c.add_argument("--cube", type=int, default=300)
    c.add_argument("--ship", type=int, default=100)
    c.add_argument("--seed", type=int, default=2)
    c.add_argument("--no-sheet", action="store_true")
    d = sub.add_parser("diag")
    d.add_argument("--workers", type=int, default=4)
    d.add_argument("--every", type=int, default=6)
    args = ap.parse_args()
    return {"offsets": cmd_offsets, "run": cmd_run, "pictures": cmd_pictures, "vocab": cmd_vocab,
            "canonical-check": cmd_canonical_check, "diag": cmd_diag}[args.cmd](args)


if __name__ == "__main__":
    raise SystemExit(main())
