"""Tables and pictures of the structure-word model study (TASK-016; docs/LEARNED_DESIGN_PLAN.md §22). Reads what
scripts/cube_struct_lm_eval.py saved; trains, samples and judges nothing.

    .venv\\Scripts\\python.exe -I scripts\\cube_struct_lm_report.py summary   # -> lm_eval_summary.json and .md
    ... sheets      # -> sheets\\: 12 samples (passes and failures) and the 3 nearest training neighbours
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import cube_struct_audit as A  # noqa: E402
import cube_struct_eval as E  # noqa: E402
import cube_struct_lm_eval as L  # noqa: E402
import cube_struct_report as R  # noqa: E402
from gdmaker.learned import cube_struct as CS  # noqa: E402
from gdmaker.learned import cube_struct_lm as M  # noqa: E402

OUT, RUN, BANDS = L.OUT, L.RUN, L.BANDS
NAMES = {"lm_100": "model (100%)", "ngram": "n-gram baseline", "strange_history": "model, strange history",
         "lm_100_plain": "model, sampled plainly (T 1, no cut)", "real": "real validation sections (same headers)"}


def quant(v, qs=(0.1, 0.5, 0.9)) -> list | None:
    return [round(float(x), 2) for x in np.quantile(v, qs)] if len(v) else None


def yields(rows: list[dict]) -> dict:
    """Counts over ALL samples asked for; a failure at any step stays in the denominator."""
    play = [r for r in rows if r["playable"]]
    windows = [w for r in play for w in r["windows_ms"]]
    land = [w for r in play for w in r["landing_blocks"]]
    blocks = [w for w in land if w is not None]
    content = [r["content"] for r in rows if r["valid"]]
    kinds: Counter = Counter()
    for c in content:
        kinds.update(c["solids"])
    with_any = {k: sum(bool(c[k]) for c in content) for k in ("beds", "hazards", "pads", "orbs", "portals")}
    with_any.update({k: sum(bool(c["solids"].get(k)) for c in content) for k in CS.SOLID_KINDS})
    return {"asked_for": len(rows), "readable": sum(r["valid"] for r in rows), "playable": len(play),
            "active": sum(r["active"] for r in rows), "taps_work": sum(r["taps"] for r in rows),
            "active_and_taps_work": sum(r["active"] and r["taps"] for r in rows), "good": sum(L.good(r) for r in play),
            "leaves_cube": sum(r["exit_mode"] != "cube" for r in play),
            "tightest_window_17_ticks_or_more": sum(r["active"] and r["tightest_ms"] >= L.TAP_WIDE_MS - 0.2 for r in play),
            "tightest_window_ms_p10_50_90": quant([r["tightest_ms"] for r in play if r["active"]]),
            "required_presses": len(windows), "required_presses_17_ticks_or_more": sum(w >= L.TAP_WIDE_MS - 0.2 for w in windows),
            "landings": len(land), "landings_on_the_ground": len(land) - len(blocks),
            "landing_floor_blocks_p10_50_90": quant(blocks), "landings_on_floors_under_one_block": sum(w < 1 for w in blocks),
            "standing_heights_p10_50_90": quant([r["floors"]["heights"] for r in play]),
            "height_span_blocks_p10_50_90": quant([r["floors"]["span_blocks"] for r in play]),
            "ceiling_share_median": quant([r["ceiling_share"] for r in play], (0.5,)),
            "pads_orbs_used": sum(r["pads_orbs_used"] for r in play),
            "structures_p10_50_90": quant([c["structures"] for c in content]), "sections_with": with_any, "solids": dict(kinds),
            "checked_objects": [sum(c["checked_objects"] for c in content), sum(c["objects"] for c in content)],
            "solids_past_the_end": sum(c["solids_past_the_end"] for c in content),
            "supplied_by_code": sum(r["supplied_by_code"] for r in rows),
            "failed": dict(Counter((r.get("failed") or "").split(": ")[0] + (": " + r["search"] if "search" in r else "")
                                   for r in rows if r.get("failed")).most_common())}


def copies(rows: list[dict]) -> dict:
    pic = [r["picture"] for r in rows if "picture" in r]
    return {"jaccard_p10_50_90": quant([r["jaccard"] for r in rows]), "jaccard_max": max(r["jaccard"] for r in rows),
            "longest_run_words_p10_50_90": quant([r["longest_run"] for r in rows]), "longest_run_max": max(r["longest_run"] for r in rows),
            "longest_run_share_max": max(r["longest_run_share"] for r in rows),
            "inside_runs_of_20_p10_50_90": quant([r["inside_runs_of_20"] for r in rows]),
            "picture_same_share_max": max((p["same"] for p in pic), default=None),
            "near_copies_by_TASK_015_rule": sum(p["near_copy_of"] is not None for p in pic), "pictures": len(pic)}


def summary(args) -> None:
    man = L.frozen()
    scores, audit, near = L.read_json(RUN / "val_scores.json"), E.lines(RUN / "audit.jsonl"), L.read_json(RUN / "copies.json")
    train = L.read_json(RUN / "train_log.json")
    res: dict = {"schema": "gdmaker.cube_struct_lm_eval/1", "manifest_sha256": E.sha(L.FROZEN), "sampling": man["sampling"],
                 "said_of": "the simulator (gd-levelgen C++ core, 240 Hz); nobody played any of it",
                 "validation": scores, "ngram": L.read_json(RUN / "ngram_tune.json")["best"],
                 "training": {k: {x: y for x, y in v.items() if x != "history"} for k, v in train.items()},
                 "training_curves": {k: v["history"] for k, v in train.items()},
                 "settings_tried_on_dev": [{"config": p["config"], **{k: p[k] for k in ("name", "parameters", "steps", "best_dev", "best_step",
                                                                                          "drop", "lr", "decay", "seconds")}}
                                           for p in E.lines(RUN / "pilots.jsonl")],
                 "sampling_tried_on_dev": L.read_json(RUN / "pick.json")["table"], "generation": {}, "copying": {},
                 "good_means": "plays in the simulator, has a required press, works with 4-tick taps and ends as a cube"}
    for arm in L.ARMS:
        rs, ns = [r for r in audit if r["arm"] == arm], [r for r in near if r["arm"] == arm]
        res["generation"][arm] = {g: yields([r for r in rs if g in ("all", r["band"])]) for g in ("all", *BANDS)}
        res["generation"][arm]["by_difficulty"] = {v: {k: yields([r for r in rs if r["level"] == v])[k] for k in
                                                       ("asked_for", "readable", "playable", "active", "good")} for v in M.LEVELS}
        rate = {v: [r["acting"] / max(0.1, r["ticks"] / 240) for r in rs if r["level"] == v and r["playable"]] for v in M.LEVELS}
        res["generation"][arm]["presses_a_second_by_requested_difficulty"] = {k: quant(v, (0.5,)) for k, v in rate.items()}
        res["copying"][arm] = {g: copies([r for r in ns if g in ("all", r["band"])]) for g in ("all", *BANDS)}
        res["copying"][arm]["good_samples"] = copies([r for r in ns if any(L.good(a) for a in rs if a["n"] == r["n"] and a["playable"])] or ns)
    res["search_timeouts"] = {a: sum(r.get("search") == "timeout" for r in audit if r["arm"] == a) for a in L.ARMS}
    L.save_json(OUT / "lm_eval_summary.json", res)
    (OUT / "lm_eval_summary.md").write_text(markdown(res), encoding="utf-8")
    print(markdown(res))


def markdown(res: dict) -> str:
    v, g, c = res["validation"], res["generation"], res["copying"]
    groups = ("all", *BANDS)
    out = ["# A small model over the cube structure words (TASK-016)", "",
           f"NumPy on the CPU, trained from scratch. Statements about play are about {res['said_of']}.", "",
           "## Held-out words: average surprise (lower is better)", "",
           "Negative log probability a word (perplexity). 456 of the 457 standard validation sections; one cannot be written.", "",
           "| model | all | easy | normal | hard | first guess right |", "|---|---|---|---|---|---|"]
    for k in ("ngram_25", "ngram_50", "ngram", "lm_25", "lm_50", "lm_100"):
        m = v["models"][k]
        out.append(f"| {k} | " + " | ".join(f"{m[x]['nll']:.3f} ({m[x]['perplexity']:.2f})" for x in groups)
                   + f" | {100 * m['all']['accuracy']:.1f}% |" if "accuracy" in m["all"] else
                   f"| {k} | " + " | ".join(f"{m[x]['nll']:.3f} ({m[x]['perplexity']:.2f})" for x in groups) + " | - |")
    out += ["", "Gain over the full n-gram, mean of sections (95% interval, whole levels resampled):", "",
            "| model | all | easy | normal | hard |", "|---|---|---|---|---|"]
    for k, m in v["against_ngram_95"].items():
        out.append(f"| {k} | " + " | ".join(f"{m[x]['mean_gain_a_section']:+.3f} ({m[x]['interval'][0]:+.3f} to {m[x]['interval'][1]:+.3f})"
                                            for x in groups) + " |")
    out += ["", "## The same words after another context", "", f"Targets: {v['context_targets']}.", "",
            "| context | all | easy | normal | hard | sections where the true one is better |", "|---|---|---|---|---|---|"]
    for k, m in v["context"].items():
        share = m.get("sections_where_matched_is_better")
        out.append(f"| {k.replace('_', ' ')} | " + " | ".join(f"{m[x]:.3f}" for x in groups) + f" | {'-' if share is None else f'{100 * share:.1f}%'} |")
    out += ["", f"## Free generation, before any filtering (36 sections an arm; temperature {res['sampling']['temperature']}, "
                f"top_p {res['sampling']['top_p']})", "", f"Good = {res['good_means']}.", ""]
    arms = list(g)
    out += ["| of 36 | " + " | ".join(NAMES[a] for a in arms) + " |", "|---|" + "---|" * len(arms)]

    def line(title, f):
        out.append(f"| {title} | " + " | ".join(str(f(g[a]["all"])) for a in arms) + " |")
    for k, t in (("readable", "readable sentence"), ("playable", "a way through exists"), ("active", "... with a required press"),
                 ("taps_work", "4-tick taps work"), ("good", "**good**"), ("leaves_cube", "ends in another mode"),
                 ("tightest_window_17_ticks_or_more", "tightest window 17 ticks or more")):
        line(t, lambda x, k=k: x[k])
    for b in BANDS:
        out.append(f"| good, {b} (of 12) | " + " | ".join(str(g[a][b]["good"]) for a in arms) + " |")
    line("tightest window ms, p10 / 50 / 90", lambda x: x["tightest_window_ms_p10_50_90"])
    line("required presses with 17 ticks or more", lambda x: f"{x['required_presses_17_ticks_or_more']} of {x['required_presses']}")
    line("floor length at landings, blocks, p10 / 50 / 90", lambda x: x["landing_floor_blocks_p10_50_90"])
    line("landings on floors under a block", lambda x: f"{x['landings_on_floors_under_one_block']} of {x['landings']}")
    line("standing heights in a section, p10 / 50 / 90", lambda x: x["standing_heights_p10_50_90"])
    line("structures in a section, p10 / 50 / 90", lambda x: x["structures_p10_50_90"])
    line("objects of an ID checked in the game", lambda x: "{} of {}".format(*x["checked_objects"]))
    line("decisions supplied by code", lambda x: x["supplied_by_code"])
    line("failures", lambda x: "; ".join(f"{k} {n}" for k, n in x["failed"].items()) or "none")
    out += ["", "Readable sections that hold each kind:", "", "| kind | " + " | ".join(NAMES[a] for a in arms) + " |", "|---|" + "---|" * len(arms)]
    for k in ("platform", "pillar", "stone", "deck", "ledge", "overhead", "beds", "hazards", "pads", "orbs", "portals"):
        line(k, lambda x, k=k: x["sections_with"][k])
    out += ["", "## Copying", "", "Against every fitted section. The real validation sections, by other creators, show what is normal.", "",
            "| measure | " + " | ".join(NAMES[a] for a in arms) + " |", "|---|" + "---|" * len(arms)]
    for k, t in (("jaccard_p10_50_90", "shared runs of 8 words with the nearest section (Jaccard), p10 / 50 / 90"), ("jaccard_max", "... highest"),
                 ("longest_run_words_p10_50_90", "longest run of words found in one training section, p10 / 50 / 90"), ("longest_run_max", "... highest"),
                 ("longest_run_share_max", "... as a share of the sample, highest"),
                 ("inside_runs_of_20_p10_50_90", "share of words inside copied runs of 20 or more, p10 / 50 / 90"),
                 ("picture_same_share_max", "same picture windows as the nearest section, highest"),
                 ("near_copies_by_TASK_015_rule", "near-copies by TASK-015's rule")):
        out.append(f"| {t} | " + " | ".join(str(c[a]["all"][k]) for a in arms) + " |")
    out += ["", "## Training", "", "| run | sections | parameters | steps | words read | best step | dev | minutes | lowest free RAM GB |",
            "|---|---|---|---|---|---|---|---|---|"]
    for k, t in res["training"].items():
        out.append(f"| {k} | {t['fit_sections']} | {t['parameters']:,} | {t['steps']} | {t['words_read']:,} | {t['best_step']} | {t['best_dev']} | "
                   f"{t['seconds'] / 60:.0f} | {t['lowest_free_ram_gb']} |")
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------- pictures
def font(n, bold=False):
    from PIL import ImageFont
    return ImageFont.truetype("C:/Windows/Fonts/" + ("arialbd" if bold else "arial") + ".ttf", n)


def replay(sec, row):
    if not row.get("playable"):
        return None
    _s, built, eng = E.engine_for(sec)
    return E.run(eng, built, E.unpack(row["route"], row["ticks"]), float(sec["length"]))


def verdict(row) -> str:
    if not row["valid"]:
        return "UNREADABLE: " + row["failed"]
    if not row["playable"]:
        return f"NO WAY THROUGH ({row['search']}), furthest {100 * row['reached']:.0f}%"
    t = f"tightest tap window {row['tightest_ms']:.0f} ms" if row["tightest_ms"] else "no press needed"
    return f"{'good' if L.good(row) else 'plays, not good'}: {t}, 4-tick taps {'work' if row['taps'] else 'FAIL'}" + (
        "" if row["exit_mode"] == "cube" else f", ends as {row['exit_mode']}")


def panels(items: list[tuple], title: str, sub: str, path: Path) -> None:
    """``items``: (caption, section or None, run or None, is it fine). One strip each, the view follows the route."""
    from PIL import Image, ImageDraw
    sized = []
    for cap, sec, run, fine in items:
        if sec is None:
            sized.append((cap, None, None, fine, 0.0, 0.0, 0.0, 40))
            continue
        ys = run["y"] if run else [sec["spawn_y"] - 90.0] + [r[3] for r in sec["rects"] if -30 < r[0] < sec["length"]][:200]
        low, high = max(0.0, 30.0 * int((min(ys) - 150.0) / 30)), min(max(ys) + 150.0, min(ys) + 900.0)
        scale = min(0.95, 2000 / sec["length"])
        sized.append((cap, sec, run, fine, low, high, scale, int((high - low) * scale)))
    im = Image.new("RGB", (2080, 110 + sum(s[-1] + 62 for s in sized)), R.INK["back"])
    d, y = ImageDraw.Draw(im), 100
    d.text((40, 18), title, fill=R.INK["text"], font=font(28, True))
    d.text((40, 58), sub, fill=R.INK["dim"], font=font(17))
    for cap, sec, run, fine, low, high, scale, h in sized:
        d.text((40, y), cap, fill=R.INK["text"] if fine else R.INK["bad"], font=font(19, True))
        if sec is not None:
            R.draw(d, sec, 40, y + 28, scale, low, high, run)
        y += h + 62
    im.save(path)


KEY = "Grid: 5 blocks.  Red: hazard.  Yellow: orb or pad.  Purple: portal.  Green: a way through found by the simulator (nobody played these)."


def sheets(args) -> None:
    L.frozen()
    types, folder = E.load_types(), OUT / "sheets"
    folder.mkdir(parents=True, exist_ok=True)
    text = {(r["arm"], r["n"]): r for r in E.lines(RUN / "samples.jsonl")}
    rows = {(r["arm"], r["n"]): r for r in E.lines(RUN / "audit.jsonl")}
    near = {(r["arm"], r["n"]): r for r in L.read_json(RUN / "copies.json")}

    def item(arm, n, extra=""):
        r = rows[(arm, n)]
        sec = CS.render(text[(arm, n)]["tokens"], types, CS.CHOSEN) if r["valid"] else None
        c = near[(arm, n)]
        return (f"{r['band']}, {r['level']} density, sample {n}: {verdict(r)}   |   {r['words']} words, closest training section "
                f"{100 * c['jaccard']:.0f}% alike{extra}", sec, replay(sec, r) if sec else None, r["playable"] and L.good(r))

    log = {}
    for b in BANDS:
        mine = [r for (a, _n), r in sorted(rows.items()) if a == "lm_100" and r["band"] == b]
        ok = [r["n"] for r in mine if r["playable"] and L.good(r)]
        bad = [r["n"] for r in mine if r["n"] not in ok]
        take = sorted((ok[:2] + bad[:2] + ok[2:] + bad[2:])[:4], key=lambda n: (n not in ok, n))
        panels([item("lm_100", n) for n in take], f"Model samples, {b}: the first two good ones and the first two that are not",
               KEY + f"  {len(ok)} of {len(mine)} are good.", folder / f"samples_{b}.png")
        log[b] = take
    for arm in ("ngram", "real"):
        panels([item(arm, n) for n in range(0, 36, 4) if (arm, n) in rows], f"{NAMES[arm]}: every fourth of the 36", KEY, folder / f"compare_{arm}.png")
    top = sorted((c for (a, n), c in near.items() if a == "lm_100" and rows[(a, n)]["valid"]), key=lambda c: -c["jaccard"])[:3]
    words = {}
    with open(RUN / "cohort.jsonl", encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            if any(r["key"] == c["nearest"] for c in top):
                words[tuple(r["key"])] = r["words"]
    items = []
    for c in top:
        items.append(item("lm_100", c["n"], f", longest copied run {c['longest_run']} words"))
        sec = CS.render(words[tuple(c["nearest"])], types, CS.CHOSEN)
        items.append((f"      its closest training section: level {c['nearest'][0]} section {c['nearest'][1]}", sec, None, True))
    panels(items, "Is it a copy? The three samples closest to a training section, each above that section", KEY, folder / "nearest_training.png")
    log["nearest"] = [[c["n"], c["nearest"], c["jaccard"], c["longest_run"]] for c in top]
    (folder / "index.json").write_text(json.dumps(log, indent=1), encoding="utf-8")
    print(json.dumps(log))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=("summary", "sheets"))
    globals()[ap.parse_args().command](None)
