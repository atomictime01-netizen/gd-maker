"""Summaries and pictures of the cube structure study (TASK-015; docs/LEARNED_DESIGN_PLAN.md §21). Reads what
scripts/cube_struct_eval.py and cube_struct_audit.py saved; decides nothing and measures no section again.

    .venv\\Scripts\\python.exe -I scripts\\cube_struct_report.py extract --minutes 60   # words for all 8,554 rows; repeat
    ... audit      # -> dataset_audit.json
    ... summary    # -> reconstruction_val_summary.json and .md
    ... sheets     # -> sheets\\: Easy A, Easy B and the twelve frozen validation sections, original and rebuilt
"""
from __future__ import annotations

import argparse
import gzip
import json
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import cube_struct_audit as A  # noqa: E402
import cube_struct_eval as E  # noqa: E402
from gdmaker.learned import cube_struct as CS  # noqa: E402

OUT, BANDS = E.OUT, E.BANDS
TOKENS = A.DATA / "tokens.jsonl"


# ---------------------------------------------------------------- words for every row
def stored_route(sec: dict):
    """The route of the dataset's own presses (x, hold ticks) as a PathBand, or None when the player dies on it
    (27% of rated cube sections, CLAUDE.md). Only for leaving scenery out of the words."""
    try:
        _sub, _built, eng = E.engine_for(sec)
    except (ValueError, KeyError, OverflowError):
        return None
    s, todo, xs, ys, held = eng.initial(), [list(p) for p in sec["presses"]], [], [], 0
    goal = float(sec["length"])
    for _k in range(int(goal) + 2400):
        x, dead, _mode = eng.info(s)
        if dead:
            return None
        xs.append(x)
        ys.append(float(eng.view(s)["y"]) - 90.0)
        if x >= goal:
            return E.band_of({"x": xs, "y": ys})
        if held == 0 and todo and x >= todo[0][0] - 0.01:
            held = max(1, int(todo[0][1]))
            todo.pop(0)
        s = eng.step(s, held > 0)
        held = max(0, held - 1)
    return None


def extract(args) -> None:
    man = E.frozen()
    st, tys, t0 = CS.Settings(**man["settings"]), E.load_types(), time.time()
    have = {E.key(r) for r in E.lines(TOKENS)}
    with open(TOKENS, "a", encoding="utf-8") as f:
        for n, sec in enumerate(A.load_index()):
            if E.key(sec) in have:
                continue
            if time.time() - t0 > args.minutes * 60:
                print("stopped at the time given:", n, E.memory())
                return
            near = stored_route(sec)
            row = {"id": sec["id"], "i": sec["i"], "band": sec["band"], "split": sec["split"],
                   "standard": sec["standard"], "near_route": near is not None}
            try:
                ex = CS.extract(sec, tys, st, near=near)
                CS.render(ex["tokens"], tys, st)                        # every sentence must be readable
                row.update(ex, structures=dict(Counter(s["kind"] for s in ex["structures"])),
                           objects={"verified": sum(s["n"] for s in ex["structures"] if s.get("verified")),
                                    "unverified": sum(s["n"] for s in ex["structures"] if s.get("verified") is False)})
            except (CS.TokenError, ValueError, KeyError) as e:
                row["error"] = f"{type(e).__name__}: {e}"[:200]
            f.write(json.dumps(row, separators=(",", ":")) + "\n")
            if n % 1000 == 0:
                f.flush()
                print(n, round(time.time() - t0), "s", E.memory(), flush=True)
    print("words complete:", len(E.lines(TOKENS)))


def percentiles(v) -> dict:
    v = sorted(v)
    return {f"p{p}": v[min(len(v) - 1, int(p / 100 * len(v)))] for p in (5, 25, 50, 75, 90, 95, 99)} | {"max": v[-1]} if v else {}


def word_stats() -> dict:
    rows = E.lines(TOKENS)
    if not rows:
        return {}
    good = [r for r in rows if "tokens" in r]
    vocab: Counter = Counter()
    for r in good:
        if r["split"] == "train":
            vocab.update(r["tokens"])
    val = [r for r in good if r["split"] == "val"]
    out = {"rows": len(rows), "written": len(good), "errors": Counter(r["error"].split(":")[0] for r in rows if "error" in r),
           "kept_near_the_stored_route": sum(r["near_route"] for r in good),
           "whole_section_because_the_stored_presses_die": sum(not r["near_route"] for r in good),
           "attrition_by_band": {b: {"rows": sum(r["band"] == b for r in rows),
                                     "written": sum(r["band"] == b for r in good),
                                     "near_route": sum(r["band"] == b and r["near_route"] for r in good)} for b in BANDS},
           "words": {"all": percentiles([len(r["tokens"]) for r in good]),
                     **{b: percentiles([len(r["tokens"]) for r in good if r["band"] == b]) for b in BANDS}},
           "structures": {"all": percentiles([sum(r["structures"].values()) for r in good]),
                          **{b: percentiles([sum(r["structures"].values()) for r in good if r["band"] == b]) for b in BANDS}},
           "objects_of_a_type_checked_in_the_game": [sum(r["objects"]["verified"] for r in good),
                                                     sum(sum(r["objects"].values()) for r in good)],
           "training_vocabulary": len(vocab), "training_words_seen_once": sum(v == 1 for v in vocab.values()),
           "training_words_seen_under_10_times": sum(v < 10 for v in vocab.values()),
           "validation_sections_with_an_unknown_word": sum(any(t not in vocab for t in r["tokens"]) for r in val),
           "validation_sections": len(val),
           "lost_by_band": {b: lost([r["lost"] for r in good if r["band"] == b]) for b in BANDS}}
    return out


def lost(rows: list[dict]) -> dict:
    """Feature losses added up: sections touched and total count, rare object types together."""
    n, total = Counter(), Counter()
    for r in rows:
        m: Counter = Counter()
        for k, v in r.items():
            m["type_not_in_vocabulary" if k.startswith("type_not") else k] += v
        for k, v in m.items():
            n[k] += 1
            total[k] += v
    return {k: {"sections": n[k], "count": total[k]} for k, _ in n.most_common()}


# ---------------------------------------------------------------- dataset audit
def audit(args) -> None:
    rows = A.load_index()
    read = lambda p: json.loads((A.DATA / p).read_text(encoding="utf-8"))  # noqa: E731
    by = {E.key(r): r for r in rows}

    def near(side):
        rs = [r[side] for r in rows]
        return {"state": dict(Counter(x["state"] for x in rs)),
                "hand_over": dict(Counter(x.get("hand_over", "none") for x in rs)),
                "also_in_the_screened_set": sum(bool(x.get("in_screened")) for x in rs)}

    diff = {}
    for b in BANDS:
        d = [A.local_difficulty(r) for r in rows if r["band"] == b and r["split"] == "train" and r["standard"]]
        diff[b] = {k: A.spread([x[k] for x in d]) for k in d[0]}
    sim: dict = {}
    for name, rs in (("training_study", E.lines(E.STUDY)),
                     ("validation_standard", [r for r in E.lines(E.CHECK / "val.jsonl") if r["standard"]])):
        res = {E.key(r): r.get("result") for r in rs}
        if name == "training_study":
            res = {E.key(r): r["variants"]["unsnapped"] for r in E.lines(E.CHECK / "study_variants.jsonl")}
        sim[name] = {b: {"tightest_fresh_window_ms": A.spread([min(r["windows_ms"]) for r in rs if r["band"] == b
                                                               and r.get("windows_ms")]),
                         "fresh_required_presses_per_s": A.spread([len(r["windows_ms"]) / max(0.1, by[E.key(r)]["seconds"])
                                                                   for r in rs if r["band"] == b and "windows_ms" in r]),
                         "plays_with_4_tick_taps": [sum(bool((res[E.key(r)] or {}).get("tap_source")) for r in rs
                                                        if r["band"] == b), sum(r["band"] == b for r in rs)]}
                     for b in BANDS}
    out = {"schema": "gdmaker.cube_struct_audit/1", "reconciliation": read("index_report.json"),
           "counts": {sp: {b: {"standard": sum(r["split"] == sp and r["band"] == b and r["standard"] for r in rows),
                               "other": sum(r["split"] == sp and r["band"] == b and not r["standard"] for r in rows)}
                           for b in BANDS} for sp in ("train", "val")},
           "neighbours_read_before_filtering": {"previous": near("prev"), "next": near("next"),
                                                "note": "unknown = never played or not passed by the dataset build; it is "
                                                        "NOT a rest. Only 'quiet' is a played section without presses."},
           "near_duplicates": read("duplicates.json")["summary"],
           "unknown_source_detail": {"original_block_borders": CS.SOURCE_SCALE, "original_block_scales": CS.SOURCE_SCALE,
                                     "why": "stored rectangles are merged collision surfaces; a rectangle's size is not a block's"},
           "stored_ms": "smallest rounded window measured by the dataset build; may need the button held",
           "local_difficulty_standard_training": diff, "simulated_windows": sim,
           "clutter_flag": read("clutter.json")}
    (OUT / "dataset_audit.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    print("written", OUT / "dataset_audit.json")


# ---------------------------------------------------------------- validation summary
def cohort(rows: list[dict], expected: list[dict]) -> dict:
    out = {}
    for g in ("all", *BANDS):
        rs = [r for r in rows if g in ("all", r["band"])]
        n = sum(g in ("all", r["band"]) for r in expected)
        ok = [r for r in rs if r["status"] == "verified"]
        judged = [r["result"] for r in ok if "error" not in r["result"]]
        broken = len(ok) - len(judged)
        m = E.measures(judged)
        m["same_route_survival"] = round(m["survived"] / len(ok), 4) if ok else None      # an unreadable one is a failure
        m["sections"] = len(ok)
        out[g] = {"rows": n, "tested": len(rs), "untested": n - len(rs), "source_status": dict(Counter(r["status"] for r in rs)),
                  "fresh_source_route": round(len(ok) / n, 4) if n else None, "reconstruction_errors": broken, **m,
                  "how_failed": dict(Counter(r.get("how_it_failed") for r in judged if not r["survives"])),
                  "route_is_the_searchs_own": sum(r["how"] == "search" for r in ok),
                  "mechanics": mechanics(judged), "lost": lost([r["lost"] for r in judged]),
                  "words": percentiles([r["words"] for r in judged])}
    return out


def mechanics(js: list[dict]) -> dict:
    def kept(name):
        p, l, x = (sum(j[name][k] for j in js) for k in ("paired", "lost", "extra"))
        return {"kept": p, "lost": l, "extra": x, "sections_with_any": sum(j[name]["paired"] + j[name]["lost"] > 0 for j in js)}
    live = [j for j in js if j["alive"]]
    return {"hazards": kept("hazards"), "pads": kept("pads"), "orbs": kept("orbs"), "portals": kept("portals"),
            "same_pads_and_orbs_used": [sum(j["used_same_pads_and_orbs"] for j in js), len(js)],
            "landings_kept_where_alive": [sum(j["landings"]["kept"] for j in live), sum(j["landings"]["source"] for j in live)],
            "ceiling_columns": {k: sum(j["framing"][k] for j in js) for k in ("columns", "kept", "added")},
            "sections_with_a_ceiling": sum(j["framing"]["columns"] > 0 for j in js),
            "solids_by_kind": {k: sum(j["structures"].get(k, 0) for j in js) for k in CS.SOLID_KINDS},
            "hazard_beds": sum(j["structures"].get("bed", 0) for j in js)}


def verdicts(c: dict) -> dict:
    out = {}
    for k, (over, each) in E.BARS.items():
        out[k] = {g: {"value": c[g][k], "bar": over if g == "all" else each,
                      "result": "unresolved" if c[g][k] is None else "pass" if c[g][k] >= (over if g == "all" else each)
                      else "fail"} for g in c}
    return out


def summary(args) -> None:
    man = E.frozen()
    rows, idx = E.lines(E.CHECK / "val.jsonl"), [r for r in A.load_index() if r["split"] == "val"]
    res: dict = {"schema": "gdmaker.cube_struct_val/1", "manifest_sha256": E.sha(E.MANIFEST), "settings": man["settings"],
                 "chosen_variant": man["chosen_variant"], "simulator": "gd-levelgen C++ core, 240 Hz",
                 "said_of": "the simulator; nothing here was played in the game"}
    for name, std in (("standard_457", True), ("non_standard_453", False)):
        c = cohort([r for r in rows if r["standard"] == std], [r for r in idx if r["standard"] == std])
        res[name] = {"groups": c, "bars": verdicts(c)}
    res["gate"] = "pass" if all(v["result"] == "pass" for b in res["standard_457"]["bars"].values() for v in b.values()) else "fail"
    res["failed_standard"] = [[r["id"], r["i"], r["band"], r["result"].get("how_it_failed") or r["result"].get("error")]
                              for r in rows if r["standard"] and r["status"] == "verified" and not r["result"].get("survives")]
    mem = [r["memory"] for r in rows]
    res["lowest_free_memory_gb"] = {k: min(m[k] for m in mem) for k in mem[0]}
    res["words_all_rows"] = word_stats()
    (OUT / "reconstruction_val_summary.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
    (OUT / "reconstruction_val_summary.md").write_text(markdown(res), encoding="utf-8")
    print(markdown(res))


NAMES = {"fresh_source_route": "originals with a fresh verified route", "same_route_survival": "same route survives on the rebuilt section",
         "short_tap_retention": "4-tick taps still work", "solid_iou": "solid area IoU", "hazard_f1": "hazard F1 (1:1, 7.5 units)"}


def markdown(res: dict) -> str:
    pc = lambda v: "-" if v is None else f"{100 * v:.1f}%"  # noqa: E731
    out = ["# Held-out reconstruction gate: cube sections written as structures and drawn again (TASK-015)", "",
           f"Setting `{res['chosen_variant']}`, frozen before validation. {res['simulator']}. Statements are about "
           f"{res['said_of']}.", "", f"**Gate on the standard cohort: {res['gate'].upper()}**", ""]
    for name, title in (("standard_457", "Standard validation (457 sections, the gate)"),
                        ("non_standard_453", "Other validation sections (453: other speed, size or gravity; no bar applies)")):
        c, b = res[name]["groups"], res[name]["bars"]
        out += [f"## {title}", "", "| measure | all | easy | normal | hard | bar (all / each band) |", "|---|---|---|---|---|---|"]
        for k, v in b.items():
            cell = [pc(v[g]["value"]) + ("" if name != "standard_457" or v[g]["result"] == "pass" else f" **{v[g]['result']}**")
                    for g in ("all", *BANDS)]
            out.append(f"| {NAMES[k]} | " + " | ".join(cell) + f" | {pc(v['all']['bar'])} / {pc(v['easy']['bar'])} |")
        out += ["", "| count | all | easy | normal | hard |", "|---|---|---|---|---|"]
        line = lambda t, f: out.append(f"| {t} | " + " | ".join(str(f(c[g])) for g in ("all", *BANDS)) + " |")  # noqa: E731
        line("rows (untested)", lambda x: f"{x['rows']} ({x['untested']})")
        line("source search: verified / no route / timeout / unsupported / replay failed", lambda x: " / ".join(
            str(x["source_status"].get(s, 0)) for s in ("verified", "no_route", "timeout", "unsupported", "replay_failed")))
        line("same route survived, of", lambda x: f"{x['survived']} of {x['sections']}")
        line("failures", lambda x: x["how_failed"] or "none")
        line("4-tick taps: kept, of source successes", lambda x: f"{x['short_tap_kept']} of {x['short_tap_source_successes']}")
        line("4-tick taps: source successes, of routes", lambda x: f"{x['short_tap_source_successes']} of {x['sections']}")
        line("presses simply cut to 4 ticks: kept, of source successes", lambda x: f"{x['cut_tap_kept']} of {x['cut_tap_source_successes']}")
        line("no solid / no hazard in the corridor of either", lambda x: f"{x['solid_empty_on_both']} / {x['hazard_empty_on_both']}")
        for k in ("hazards", "pads", "orbs", "portals"):
            line(f"{k}: kept / lost / extra", lambda x, k=k: "{kept} / {lost} / {extra}".format(**x["mechanics"][k]))
        line("sections using the same pads and orbs", lambda x: "{} of {}".format(*x["mechanics"]["same_pads_and_orbs_used"]))
        line("landing places kept (where alive)", lambda x: "{} of {}".format(*x["mechanics"]["landings_kept_where_alive"]))
        line("ceiling columns: kept of source, added", lambda x: "{kept} of {columns}, {added}".format(**x["mechanics"]["ceiling_columns"]))
        line("words a section, median / p95", lambda x: f"{x['words'].get('p50')} / {x['words'].get('p95')}")
        out += ["", "Lost features (sections touched, total count):", "", "| what | easy | normal | hard |", "|---|---|---|---|"]
        keys = [k for k in c["all"]["lost"]]
        for k in keys:
            out.append(f"| {k.replace('_', ' ')} | " + " | ".join(
                "{sections}, {count}".format(**c[g]["lost"].get(k, {"sections": 0, "count": 0})) for g in BANDS) + " |")
        out.append("")
    w = res["words_all_rows"]
    if w:
        out += ["## Words for all rows", "", f"{w['written']} of {w['rows']} rows written; {w['kept_near_the_stored_route']} cut to "
                f"the neighbourhood of the dataset's own route, {w['whole_section_because_the_stored_presses_die']} kept whole "
                "because the stored presses die on replay.", "",
                f"Training vocabulary {w['training_vocabulary']} words ({w['training_words_seen_under_10_times']} seen fewer "
                f"than 10 times); {w['validation_sections_with_an_unknown_word']} of {w['validation_sections']} validation "
                "sections hold a word training never had.", "", "| words a section | p5 | p50 | p90 | p95 | p99 | max |",
                "|---|---|---|---|---|---|---|"]
        out += [f"| {g} | " + " | ".join(str(w["words"][g][p]) for p in ("p5", "p50", "p90", "p95", "p99", "max")) + " |"
                for g in ("all", *BANDS)]
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------- pictures
INK = {"back": "#101b2b", "field": "#182940", "grid": "#2c4058", "solid": "#79aaca", "edge": "#a8d9f2", "hazard": "#ff7968",
       "gold": "#ffda6b", "other": "#c38aff", "ground": "#92bcd2", "text": "#f4f7fa", "dim": "#a6c4dc", "route": "#52e1ba",
       "bad": "#ff9d5c"}


def draw(d, sec: dict, left: int, top: int, scale: float, low: float, high: float, run: dict | None) -> None:
    from gdmaker.ir import taxonomy
    X = lambda v: left + v * scale  # noqa: E731
    Y = lambda v: top + (high - v) * scale  # noqa: E731
    end = float(sec["length"])
    d.rectangle((X(0), top, X(end), Y(low)), fill=INK["field"])
    for k in range(0, int(end), 150):
        d.line((X(k), top, X(k), Y(low)), INK["grid"])
    for a, b, c, e in sec["rects"]:
        if c > 0 and a < end and e > low and b < high:
            d.rectangle((X(max(0, a)), Y(min(high, e)), X(min(c, end)), Y(max(low, b))), fill=INK["solid"], outline=INK["edge"])
    for oid, x, y, rot, *_ in sec["objects"]:
        if not (0 <= x <= end and low <= y <= high):
            continue
        cat, u, w, n = taxonomy.category(int(oid)), X(x), Y(y), 11 * scale
        if cat == "hazard":
            info = taxonomy.info(int(oid))
            if getattr(info, "radius", 0):
                d.ellipse((u - n, w - n, u + n, w + n), outline=INK["hazard"], width=2)
                continue
            q = int(round((rot % 360) / 90)) % 4
            tip, base = {0: ((0, -1), ((-1, 1), (1, 1))), 1: ((1, 0), ((-1, -1), (-1, 1))),
                         2: ((0, 1), ((-1, -1), (1, -1))), 3: ((-1, 0), ((1, -1), (1, 1)))}[q]
            d.polygon([(u + a * n, w + b * n) for a, b in (tip, *base)], INK["hazard"])
        elif cat == "orb":
            d.ellipse((u - n, w - n, u + n, w + n), INK["gold"])
        elif cat == "pad":
            d.rectangle((u - n, w - 3, u + n, w + 3), INK["gold"])
        else:
            d.line((u, w - 2 * n, u, w + 2 * n), INK["other"], 3)
    if run:
        pts = [(X(x), Y(min(high, max(low, y)))) for x, y in zip(run["x"][::3], run["y"][::3]) if 0 <= x <= end]
        if len(pts) > 1:
            d.line(pts, INK["route"], 2)
        if not run["alive"] and pts:
            u, w = pts[-1]
            d.line((u - 8, w - 8, u + 8, w + 8), INK["bad"], 4)
            d.line((u - 8, w + 8, u + 8, w - 8), INK["bad"], 4)
    if low <= 0:
        d.line((X(0), Y(0), X(end), Y(0)), INK["ground"], 2)


def sheet(sec: dict, row: dict, res: dict, title: str, path: Path) -> None:
    from PIL import Image, ImageDraw, ImageFont
    font = lambda n, bold=False: ImageFont.truetype("C:/Windows/Fonts/" + ("arialbd" if bold else "arial") + ".ttf", n)  # noqa: E731
    run = E.replayed(sec, row)["run"]
    new, again = res["rendered"], res["rerun"]
    high, low = max(run["y"]) + 180.0, max(0.0, 30.0 * int((min(run["y"]) - 150.0) / 30))      # the view follows the route
    scale = min(1.6, 1500 / sec["length"], 900 / (high - low))
    h, width = int((high - low) * scale), int(max(1100, sec["length"] * scale + 80))
    im = Image.new("RGB", (width, 2 * h + 250), INK["back"])
    d = ImageDraw.Draw(im)
    d.text((40, 22), title, fill=INK["text"], font=font(28, True))
    d.text((40, 60), "Grid: 5 blocks.  Red: hazard.  Yellow: orb or pad.  Purple: portal.  Green: the ORIGINAL's route, "
                     "same button presses on both.", fill=INK["dim"], font=font(18))
    d.text((40, 96), "Original", fill=INK["text"], font=font(21, True))
    draw(d, sec, 40, 126, scale, low, high, run)
    y2 = 126 + h + 24
    state = ("same route survives" if res["survives"] else f"same route FAILS ({res['how_it_failed']})")
    f1 = res["hazards"]["f1"]
    d.text((40, y2), "Rebuilt from its words alone", fill=INK["text"], font=font(21, True))
    d.text((360, y2 + 2), f"{state}   |   4-tick taps: original {'yes' if res['tap_source'] else 'no'}, rebuilt "
                          f"{'yes' if res['tap_rebuilt'] else 'no'}   |   solid IoU "
                          f"{'-' if res['solid_iou'] is None else format(res['solid_iou'], '.3f')}   |   hazard F1 "
                          f"{'none there' if f1 is None else format(f1, '.3f')}   |   {res['words']} words",
           fill=INK["text"] if res["survives"] else INK["bad"], font=font(18))
    draw(d, new, 40, y2 + 30, scale, low, high, again)
    d.text((40, y2 + 30 + h + 12), "Simulator replay, nobody played these. Scenery more than 6 blocks above or below the route is left "
                                   "out of the rebuilt version.", fill=INK["dim"], font=font(16))
    im.save(path)


def sheets(args) -> None:
    man = E.frozen()
    st, tys, folder = CS.Settings(**man["settings"]), E.load_types(), OUT / "sheets"
    folder.mkdir(parents=True, exist_ok=True)
    by = {E.key(r): r for r in A.load_index()}
    routes = {E.key(r): r for r in E.lines(E.STUDY) + E.lines(E.CHECK / "val.jsonl")}
    jobs = [(A.EASY_A, "easy_a", "Easy A (training reference)"), (A.EASY_B, "easy_b", "Easy B (training reference)")]
    jobs += [(tuple(k), f"val_{b}_{n}", f"Validation {b} {n}") for b in BANDS for n, k in enumerate(man["visual_samples"][b], 1)]
    log = []
    for k, name, title in jobs:
        sec, row = by[k], routes.get(k)
        if row is None or row["status"] != "verified":
            log.append({"name": name, "section": k, "status": row["status"] if row else "untested"})
            continue
        res = E.judge(sec, E.replayed(sec, row), tys, st, keep=True)
        sheet(sec, row, res, f"{title}: level {k[0]} section {k[1]}, {sec['seconds']:.1f} s", folder / f"{name}_{k[0]}_{k[1]}.png")
        log.append({"name": name, "section": k, "status": "survives" if res["survives"] else "FAILS " + res["how_it_failed"],
                    "solid_iou": res["solid_iou"], "hazard_f1": res["hazards"]["f1"], "words": res["words"]})
    (folder / "index.json").write_text(json.dumps(log, indent=1), encoding="utf-8")
    print(json.dumps(log, indent=0))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=("extract", "audit", "summary", "sheets"))
    ap.add_argument("--minutes", type=float, default=60.0)
    args = ap.parse_args()
    globals()[args.command](args)
