"""Pictures and playtest card of the structure model's preview (TASK-017; docs/LEARNED_DESIGN_PLAN.md §23). Reads what
scripts/cube_struct_lm_preview.py saved; chooses and changes nothing.

    .venv\\Scripts\\python.exe -I scripts\\cube_struct_lm_preview_report.py [--folder <rehearsal folder>]
        -> preview_clean.png, preview_annotated.png, model_used_sheet.png, model_used.json, playtest_card.md (and copies in TASK-017's folder)
"""
from __future__ import annotations

import argparse
import gzip
import json
import shutil
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import numpy as np  # noqa: E402

import cube_struct_audit as A  # noqa: E402
import cube_struct_eval as E  # noqa: E402
import cube_struct_lm_eval as LE  # noqa: E402
import cube_struct_lm_preview as V  # noqa: E402
import cube_struct_report as R  # noqa: E402
from cube_struct_lm_report import font  # noqa: E402
from gdmaker.learned import cube_struct as CS  # noqa: E402
from gdmaker.learned import cube_struct_lm as M  # noqa: E402

SCALE, ROW_PX = 0.6, 2000
AI, CODE = (22, 140, 90), (150, 150, 150)
WHAT = {"pillar": "pillars", "platform": "platforms", "stone": "floating stones", "deck": "decks", "ledge": "ledges", "overhead": "ceilings",
        "bed": "spike rows", "spike": "single spikes", "pad": "pads", "orb": "orbs"}


def inventory(counts: dict) -> str:
    return ", ".join(f"{n} {WHAT.get(k, k)[:-1] if n == 1 and k in WHAT else WHAT.get(k, k)}" for k, n in sorted(counts.items(), key=lambda kv: -kv[1])) or "nothing"


def chosen(entry: dict) -> dict:
    return next(r for r in entry["candidates"] if r["candidate"] == entry["chosen"])


def nearest(r: dict) -> tuple[tuple, str]:
    """(the training section to show, how near it is). By shared runs of 8 words; a section that shares none has no
    nearest one that way (the library then names the first section it holds), so the nearest by picture is shown."""
    c = r["copy"]
    if c["jaccard"] > 0:
        return tuple(c["nearest"]), f"{100 * c['jaccard']:.0f}% of its 8-word runs shared"
    return tuple(c["picture_nearest"]), f"no 8-word run shared with any; nearest by picture, {100 * c['picture_same']:.0f}% alike"


def label(entry: dict) -> str:
    r = chosen(entry)
    return (f"sec {entry['section']} | lm_100 cand {entry['chosen']}/{len(entry['candidates'])} | {r['words']} words | "
            f"{100 * r['copy']['jaccard']:.0f}% nearest train")


# ---------------------------------------------------------------- the level
def previews(rep: dict, folder: Path):
    from PIL import Image, ImageDraw
    from gdmaker import sim
    from gdmaker.export import read_gdlvl
    from gdmaker.render import render_level
    _top, level = read_gdlvl(folder / f"{V.NAME}.gdlvl")
    with np.load(folder / "route.npz") as z:
        trace = sim.replay(level, [bool(v) for v in z["inputs"]], extra_ticks=480)
    render_level(level, folder / "preview_clean.png", None, scale=SCALE, row_width_px=ROW_PX)
    title = ("Pixelland, lm_100 preview. Green bar: written by the trained model. Grey hatched bar: flat run-up left by code. "
             "Path: simulator replay, dots are the taps. Nobody played it.")
    marks = [(e["model_span_x"][0], "") for e in rep["sections"] if e["chosen"] is not None]
    file = render_level(level, folder / "preview_annotated.png", trace, scale=SCALE, row_width_px=ROW_PX, marks=marks, title=title)
    pts = trace.points                                                  # the renderer's own layout (gdmaker/render.py)
    x_max = max([o.x for o in level.objects] + [p.x for p in pts] + [300.0]) + 90
    y_max = max([o.y for o in level.objects] + [p.y for p in pts] + [120.0]) + 75 + 40
    width = min(ROW_PX, int(x_max * SCALE) + 10)
    units, row_h = width / SCALE, int((y_max + 45.0) * SCALE) + 30
    img = Image.open(file).convert("RGB")
    d = ImageDraw.Draw(img)

    def bar(a: float, b: float, ai: bool) -> None:
        while a < b - 1e-6:
            r = int((a + 1e-6) // units)                              # a bar that ends at the row edge goes on in the next row
            end = min(b, (r + 1) * units)
            x0, x1, y = (a - r * units) * SCALE, (end - r * units) * SCALE, 26 + r * row_h + 15 + y_max * SCALE + 14
            d.rectangle([x0, y, x1, y + 8], fill=AI if ai else (225, 225, 225), outline=AI if ai else CODE)
            for x in range(int(x0), int(x1), 8) if not ai else ():
                d.line([x, y + 8, min(x + 8, x1), y], fill=CODE)
            a = end
    at = 0.0
    for e in rep["sections"]:
        if e["chosen"] is None:
            continue
        bar(at, e["model_span_x"][0], False)
        bar(*e["model_span_x"], True)
        at = e["model_span_x"][1]
    bar(at, x_max - 90, False)
    for e in rep["sections"]:
        if e["chosen"] is not None:                                     # the text stays inside its row
            r = int((e["model_span_x"][0] + 1e-6) // units)
            x = (e["model_span_x"][0] - r * units) * SCALE + 4
            wide = d.textlength(label(e), font=font(13))
            d.text((x if x + wide < width else x - wide - 8, 26 + r * row_h + 17), label(e), fill=(40, 80, 200), font=font(13))
    img.save(file)
    return trace


def emptiness(rep: dict, trace) -> dict:
    """How much happens: the share of the ride spent running on the bare ground, the longest time without a tap, and how
    many of the solids the model drew the player ever stands on."""
    first, last = rep["sections"][0]["t"][0], rep["seconds_of_song"][1]
    v = (trace.points[-1].x - trace.points[0].x) / (len(trace.points) - 1)
    ride = [p for p in trace.points if first * 240 * v <= p.x - trace.points[0].x <= last * 240 * v]
    times = [first] + rep["press_times_s"] + [last]
    gap = max(range(len(times) - 1), key=lambda i: times[i + 1] - times[i])
    types, stood, solids = E.load_types(), 0, 0
    for e in rep["sections"]:
        for ph in V.trace(e["from_the_model"]["tokens"], types):
            rects = [[a + e["x0"], b, c + e["x0"], h] for a, b, c, h in ph["rects"]]
            solids += bool(rects)
            stood += any(r[0] - 15 <= p.x <= r[2] + 15 and abs(p.y - 15.0 - r[3]) < 0.6 for r in rects for p in ride)
    return {"share_of_the_ride_on_bare_ground": round(sum(abs(p.y - 15.0) < 0.6 for p in ride) / len(ride), 3),
            "longest_time_without_a_tap_s": round(times[gap + 1] - times[gap], 2), "from_s": round(times[gap], 2),
            "solid_structures": solids, "solid_structures_stood_on": stood,
            "taps_a_section": [sum(e["t"][0] <= t < e["t"][1] for t in rep["press_times_s"]) for e in rep["sections"]]}


# ---------------------------------------------------------------- each section beside the nearest one it learned from
def nearest_sections(rep: dict) -> dict:
    want = {nearest(chosen(e))[0] for e in rep["sections"] if e["chosen"] is not None}
    found: dict = {}
    with gzip.open(A.INDEX, "rt", encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            if tuple(E.key(r)) in want:
                found[tuple(E.key(r))] = {"sec": r}
    with open(LE.RUN / "cohort.jsonl", encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            if tuple(r["key"]) in want and r["words"]:
                found[tuple(r["key"])]["words"] = r["words"]
    return found


def stored_run(sec: dict) -> dict | None:
    """The training section played with the presses the dataset keeps (x, hold ticks): its path, or None when they do
    not carry the player through (27% of rated cube sections, CLAUDE.md). Only drawn and used to aim the view."""
    try:
        _sub, _built, eng = E.engine_for({"i": 0, "id": 0, **sec})
    except (ValueError, KeyError, OverflowError):
        return None
    s, todo, held, goal = eng.initial(), [list(p) for p in sec["presses"]], 0, float(sec["length"])
    path = {"x": [], "y": [], "alive": True}
    for _ in range(int(goal) + 2400):
        x, dead, _mode = eng.info(s)
        if dead:
            return None
        path["x"].append(x)
        path["y"].append(float(eng.view(s)["y"]) - 90.0)
        if x >= goal:
            return path
        if held == 0 and todo and x >= todo[0][0] - 0.01:
            held = max(1, int(todo.pop(0)[1]))
        s = eng.step(s, held > 0)
        held = max(0, held - 1)
    return None


def view(run: dict | None, sec: dict) -> tuple[float, float]:
    ys = run["y"] if run else [sec["spawn_y"] - 90.0]
    return max(0.0, 30.0 * int((min(ys) - 120.0) / 30)), max(ys) + 130.0


def model_sheet(rep: dict, trace, near: dict, path: Path) -> list[dict]:
    from PIL import Image, ImageDraw
    types, rows, told = E.load_types(), [], []
    for e in rep["sections"]:
        if e["chosen"] is None:
            continue
        r = chosen(e)
        sec = CS.render(e["from_the_model"]["tokens"], types, CS.CHOSEN)
        sec["length"] = max(sec["length"], V.reach(sec)[1])
        pts = [p for p in trace.points if e["x0"] <= p.x <= e["x0"] + sec["length"]]
        run = {"x": [p.x - e["x0"] for p in pts], "y": [p.y for p in pts], "alive": True}
        key, how_near = nearest(r)
        other = near[key]
        theirs = Counter(V.family(q) for q in M.phrases(other.get("words") or []) if q != ["END"])
        told.append({"section": e["section"], "nearest": list(key), "inventory": dict(theirs)})
        c = r["copy"]
        rows.append((f"{label(e)}   WRITTEN BY THE MODEL: {inventory(r['inventory'])}", sec, run, R.INK["route"]))
        rows.append((f"nearest training section: level {key[0]} section {key[1]}, {how_near}; longest run found in any training section "
                     f"{c['longest_run']} words: {inventory(theirs) if theirs else 'not one of the sections the model saw'}", other["sec"], stored_run(other["sec"]), R.INK["text"]))
    sized = []
    for cap, sec, run, ink in rows:
        low, high = view(run, sec)
        scale = min(0.95, 2000 / sec["length"])
        sized.append((cap, sec, run, ink, low, high, scale, int((high - low) * scale)))
    im = Image.new("RGB", (2080, 110 + sum(s[-1] + 56 for s in sized)), R.INK["back"])
    d, y = ImageDraw.Draw(im), 100
    d.text((40, 18), "What the trained model wrote, beside the training section nearest to it", fill=R.INK["text"], font=font(28, True))
    d.text((40, 58), "Grid: 5 blocks.  Red: hazard.  Yellow: orb or pad.  Green line: a way through in the simulator.  Nearest = most shared "
                     "runs of 8 words among the 3,244 sections it learned from.", fill=R.INK["dim"], font=font(17))
    for cap, sec, run, ink, low, high, scale, h in sized:
        d.text((40, y), cap, fill=ink, font=font(18, True))
        R.draw(d, sec, 40, y + 26, scale, low, high, run)
        y += h + 56
    im.save(path)
    return told


# ---------------------------------------------------------------- the card
def card(rep: dict, empty: dict) -> str:
    v3, tap, mu = LE.read_json(V.V3), rep["short_tap"], rep["music"]["presses"]
    t3, m3 = v3["short_tap"], v3["music"]["builder_taps"]
    share = lambda m, g: f"{m[g]['share_within_35_ms']:.0%} (chance {m[g]['chance_within_35_ms']:.0%})"  # noqa: E731
    kinds: Counter = Counter()
    for e in rep["sections"]:
        kinds.update(chosen(e)["inventory"])
    c3, cats = v3["whole_blocks"]["solids"], rep["object_categories"]
    odd = rep["object_classes_never_checked_in_game"]
    odd_text = ", ".join(f"ID {i} ({v['what']}, {v['count']} of them, {'on' if v['allow_listed'] else 'NOT on'} the allow-list)" for i, v in odd.items())
    used = []
    for e in rep["sections"]:
        r, code = chosen(e), e["from_the_code"]
        key, how_near = nearest(r)
        order = sorted((q for q in e["candidates"] if q["passes"] and not q["copy"]["near_copy_of"]), key=V.rank_key)
        used.append(f"| {e['section']} | {e['t'][0]:.1f} to {e['t'][1]:.1f} s | {e['chosen']} (rank {[q['candidate'] for q in order].index(e['chosen']) + 1} of "
                    f"{len(order)} passing, 16 written) | {r['words']} ({r['sampled_words']} by the model) | {inventory(r['inventory'])} | level {key[0]} "
                    f"section {key[1]}: {how_near} | 0 obstacles added, {code['flat_runway_before_blocks']:.0f} blocks of flat run-up before it |")
    total = Counter()
    for e in rep["sections"]:
        total.update(e["yield"]["thrown_away"])
    passed = sum(e["yield"]["passed"] for e in rep["sections"])
    return "\n".join([
        "# Playtest card: Pixelland, first 33 seconds, drawn by the trained structure model (TASK-017)", "",
        "Simulator statements only; nobody has played this level.", "",
        f"1. **File:** `{rep['file']}` (a copy is in `.agent-workflow/deliverables/TASK-017/{V.NAME}/`).",
        f"2. **Song:** custom song ID **{rep['song_id']}** (Pixelland). The file carries the ID only.",
        "3. **Import:** with Geometry Dash closed, import the `.gdlvl` the way earlier test levels were imported and play it from the start. Do not upload it.",
        f"4. **What it is:** cube only, 1x speed, {rep['objects']} objects ({cats.get('solid', 0)} blocks, {cats.get('hazard', 0)} spikes, {cats.get('pad', 0)} pads, "
        f"{cats.get('orb', 0)} orbs), {tap['required_cube_presses']} taps. It ends after about {rep['seconds_of_song'][1]:.0f} s of the song.",
        f"5. **Sections start at:** {', '.join(f'{t:.1f} s' for t in rep['section_starts_s'])}. The first 2 s are flat.", "",
        "## What to expect", "",
        f"It is sparse. {empty['share_of_the_ride_on_bare_ground']:.0%} of the ride is running on bare ground, the longest time without a tap is "
        f"{empty['longest_time_without_a_tap_s']:.1f} s (from {empty['from_s']:.1f} s), and the sections ask for {', '.join(map(str, empty['taps_a_section']))} taps. "
        f"The player stands on {empty['solid_structures_stood_on']} of the {empty['solid_structures']} solid structures the model drew and passes under or over the rest. "
        "Most of the empty ground is the model's own: it leaves space before its first structure.", "",
        "## What the AI Model Used", "",
        "Every block, spike, pad and orb was written by `lm_100` (trained in TASK-016 on 3,244 real cube sections). The model wrote 16 candidates a section; code threw "
        "the unplayable ones away, picked one and left flat ground between them. It added, moved and removed no obstacle.", "",
        "| section | song | candidate | words | what the model wrote | nearest training section | what code did |", "|---|---|---|---|---|---|---|", *used, "",
        f"Of {sum(e['yield']['sampled'] for e in rep['sections'])} candidates {passed} passed. Thrown away: "
        + ", ".join(f"{n} {k.replace('_', ' ')}" for k, n in total.most_common()) + ".",
        f"Objects never checked in the game: {odd_text or 'none'}.", "",
        "## Next to wb_v3", "",
        "| | wb_v3 (`pixelland_wb_v3_30s`, unchanged) | this level |", "|---|---|---|",
        "| where the shapes come from | hand-written shapes, placed by rules on a learned route | the trained model |",
        f"| kinds of structure | {', '.join(f'{k} {n}' for k, n in v3['shapes'].items())} | {inventory(kinds)} |",
        f"| objects (blocks) | {v3['objects']} ({c3}) | {rep['objects']} ({cats.get('solid', 0)}) |",
        f"| required taps | {t3['required_cube_presses']} | {tap['required_cube_presses']} |",
        f"| alive with every press as a 4-tick tap | {t3['all_presses_as_4_tick_taps']} | {tap['all_presses_as_4_tick_taps']} |",
        f"| tightest tap window (median) | {t3['tap_window_min_ms']} ms ({t3['tap_window_median_ms']}) | {tap['tap_window_min_ms']} ms ({tap['tap_window_median_ms']}) |",
        f"| presses that only work held | {t3['hold_only_presses']} | {tap['hold_only_presses']} |",
        f"| taps within 35 ms of a beat | {share(m3, 'beat')} | {share(mu, 'beat')} |",
        f"| ... of a beat or half-beat | {share(m3, 'half_beat')} | {share(mu, 'half_beat')} |",
        f"| ... of any onset | {share(m3, 'onset')} | {share(mu, 'onset')} |", "",
        "**The taps are not aligned to the music.** The model has never heard a song. wb_v3 places its presses on beats; here a tap on a beat is chance.", "",
        "## What the simulator says", "",
        f"- Read back from the file and replayed past the goal: {'alive' if rep['replay_from_disk']['past_the_goal'] else 'NOT alive'}; standing on the ground at "
        f"every section change: {'yes' if rep['replay_from_disk']['stands_on_the_ground_at_every_join'] else 'NO'}.",
        f"- Validator, band sm (its own search): {rep['validator']['verdict']}. Taps under 17 ticks (70 ms): {tap['taps_under_17_ticks']} of {tap['ordinary_taps_compared']}.",
        f"- Largest block scale: {rep['largest_block_scale']} (no stretched blocks).", "",
        "## Questions", "",
        "1. Did you finish it? If not, where did most attempts end?",
        "2. Is it fun? Is it more varied than wb_v3, the same, or less?",
        "3. Does it read as a level, or as scattered pieces?",
        "4. Was any landing confusing or any jump unfair? Which second?",
        "5. Do the flat stretches between sections bother you?",
        "6. How much does it matter that the taps ignore the beat?",
        "7. Is this direction worth training a larger model on a Kaggle T4?", "",
        "Please report the answers with the date and the game version.", ""])


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--folder", type=Path, default=V.PREVIEW)
    folder = ap.parse_args().folder
    rep = LE.read_json(folder / "joined_report.json")
    if rep["blocker"]:
        raise SystemExit(rep["blocker"])
    trace = previews(rep, folder)
    theirs = model_sheet(rep, trace, nearest_sections(rep), folder / "model_used_sheet.png")
    empty = emptiness(rep, trace)
    LE.save_json(folder / "model_used.json", {"nearest_sections": theirs, "how_much_happens": empty})
    (folder / "playtest_card.md").write_text(card(rep, empty), encoding="utf-8", newline="\n")
    if folder == V.PREVIEW:
        for f in folder.iterdir():
            if f.is_file():
                shutil.copyfile(f, V.OUT / V.NAME / f.name)
    print(json.dumps({"nearest": theirs, "how_much_happens": empty}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
