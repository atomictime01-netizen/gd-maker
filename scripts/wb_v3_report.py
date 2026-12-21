"""What the third whole-block builder's saved runs say (TASK-014): three builders side by side, and the preview.

Reads the files ``scripts/wb_v3_eval.py`` saved and TASK-013's comparison file; ``join`` also builds pieces, with
the same frozen files. Nothing of TASK-013 is written.

    compare   the ten held-out sections: HAG-56 (v1) and v2 from TASK-013's wb_v2_vs_hag56_10sec.json, v3 from this
              run's checkpoints. Same seeds, so candidate for candidate the same stage-1 routes.
                  -> <out>/wb_v3_vs_v2_vs_hag56_10sec.json, wb_v3_vs_v2_vs_hag56_summary.md
    join      Pixelland's eight cube sections (0 to 33.2 s), each built from the place the level so far leaves the
              player. The joined route is the builder's own: a 4-tick tap on each chosen beat. No flat stretch
              stands in for a section.
                  -> artifacts/generated/pixelland_wb_v3_30s/ and a copy in <out>/pixelland_wb_v3_30s/
    card      the playtest card again from the saved joined_report.json

Which route is measured: v1 and v2 were measured on the route the simulator's search found (TASK-013). v3 has a
route of its own that it was built around, so its rows give both, named: "builder's route" (what the level asks
of a player who taps on the beats) and "search's route" (what the search happened to press).

Nothing here is a playability claim beyond "playable (sm) in the simulator"; nobody has played the level.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import numpy as np  # noqa: E402

import wb_v2_eval as E  # noqa: E402
import wb_v2_report as R  # noqa: E402
import wb_v3_eval as E3  # noqa: E402

PREVIEW_NAME = "pixelland_wb_v3_30s"
PREVIEW_DIR = ROOT / "artifacts" / "generated" / PREVIEW_NAME
PREVIEW_SONG, PREVIEW_SECTIONS, PREVIEW_SONG_ID = "pixelland", range(8), 1600005
V2_DOC = E.OUT / "wb_v2_vs_hag56_10sec.json"
V2_PREVIEW = ROOT / "artifacts" / "generated" / "pixelland_wb_v2_30s" / "joined_report.json"
SCALE, ROW_PX = 0.5, 2400
GRIDS = ("beat", "half_beat", "onset", "accent")
TEN = [E.key_of(s, k) for s, k in E.TEN_SECTIONS]
BODY = [k for k in TEN if k not in E3.LEAD_IN_SECTIONS]


# ---------------------------------------------------------------- compare
def row(c: dict | None) -> dict | None:
    """One v3 candidate: wb_v2_report's words for what the search found, then the builder's own route."""
    if c is None or c["status"] == "BUILD_FAILED":
        return R.row(c)
    x, tap = c["task014"], c["intended_replay"]["short_tap"]
    out = R.row(dict(c, height_diversity=x["height_diversity"], layout_sha256=x["layout_sha256"]))
    out.update({
        "builder_presses": x["intended_press_count"],
        "builder_press_error_signed": round(x["intended_press_count"] - out["pace_target"], 4),
        "builder_all_4_tick_taps_status": tap["all_4_tick_taps_status"],
        "builder_hold_only_presses": tap["hold_only_presses"], "builder_taps_under_17_ticks": tap["taps_under_17_ticks"],
        "builder_tap_window_min_ms": tap["tap_window_min_ms"],
        "presses_on_a_beat": x["intended_presses_on_a_beat"], "presses_on_a_half_beat": x["intended_presses_on_a_half_beat"],
        "presses_not_anchored": sum(p["slot"] is None for p in x["intended_presses"]),
        "beat_fill_jumps": sum(p["source"] == "beat_fill" for p in x["intended_presses"]),
        "intended_presses_needed": x["intended_presses_needed"], "intended_presses_not_needed": x["intended_presses_not_needed"],
        "intended_presses": x["intended_presses"], "shapes": x["shapes"],
        "music_intended": x["music_intended"], "music_intended_beat_fill": x["music_intended_beat_fill"],
        "music_intended_stage1": x["music_intended_stage1"], "music_fresh": x["music_fresh"]})
    return out


def searched(q: dict) -> dict:
    """The route the search found, of a row of any of the three builders."""
    wins = [w["tap_ms"] for w in q.get("tap_windows") or [] if w.get("tap_ms") is not None]
    return {"presses": q["presses"], "error": q["press_error_signed"], "status": q["all_4_tick_taps_status"],
            "hold_only": q["hold_only_presses"] or 0, "under_17": q["taps_under_17_ticks"] or 0,
            "tightest_ms": min(wins) if wins else None}


def built(q: dict) -> dict:
    """v3's own route."""
    return {"presses": q["builder_presses"], "error": q["builder_press_error_signed"],
            "status": q["builder_all_4_tick_taps_status"], "hold_only": q["builder_hold_only_presses"],
            "under_17": q["builder_taps_under_17_ticks"], "tightest_ms": q["builder_tap_window_min_ms"]}


def route_summary(sel: dict, keys: list[str], get) -> dict:
    got = [get(sel[k]) for k in keys if sel[k]]
    errs = [abs(z["error"]) for z in got]
    wins = [z["tightest_ms"] for z in got if z["tightest_ms"] is not None]
    return {"sections": len(keys), "sections_with_a_passing_candidate": len(got),
            "alive_with_every_press_as_a_4_tick_tap": sum(z["status"] == "alive" for z in got),
            "hold_only_presses": sum(z["hold_only"] for z in got),
            "sections_with_a_hold_only_press": sum(z["hold_only"] > 0 for z in got),
            "taps_under_17_ticks": sum(z["under_17"] for z in got),
            "tightest_tap_window_ms": min(wins) if wins else None,
            "presses": sum(z["presses"] for z in got),
            "press_count_mae": round(float(np.mean(errs)), 4) if errs else None,
            "press_count_max_abs_error": round(float(np.max(errs)), 4) if errs else None,
            "press_count_mean_signed_error": round(float(np.mean([z["error"] for z in got])), 4) if got else None}


def candidates(rows: list[dict]) -> dict:
    return {"evaluated": len(rows), "pass": sum(q["pass"] for q in rows),
            "build_failed": sum(q["status"] == "BUILD_FAILED" for q in rows),
            "failed_gates": sum(q["status"] == "FAILED_GATES" for q in rows),
            "failure_reasons": dict(Counter(x.split("(")[0] for q in rows for x in q["failure_reasons"]).most_common()),
            "skipped_stage1_tokens": dict(sum((Counter(q["skipped_stage1_tokens"]) for q in rows), Counter()).most_common())}


def music(parts: list[dict | None]) -> dict:
    """wb_v2_report.pooled on the four grids of the song, with "above chance" spelled out."""
    out = {g: v for g, v in R.pooled(parts).items() if g in GRIDS}
    for v in out.values():
        for w in ("35_ms", "70_ms"):
            s, c = v[f"share_within_{w}"], v[f"chance_within_{w}"]
            v[f"above_chance_{w}"] = None if s is None or c is None else bool(s > c)
    return out


def compare(out: Path) -> int:
    manifest = E3.frozen(out)
    before = json.loads(V2_DOC.read_text(encoding="utf-8"))
    load = lambda key: json.loads((out / "checkpoints" / f"{key}.json").read_text(encoding="utf-8"))
    sections, reqs, all_rows = {}, [], []
    for key in TEN:
        mine, old = load(key), before["sections"][key]
        if abs(old["pace_target"] - mine["pace_target"]) > 1e-6 or old["t"] != [mine["request"]["start"], mine["request"]["end"]]:
            raise SystemExit(f"{key}: TASK-013 ran another section than this run")
        rows = [row(c) for c in mine["all_candidates"]]
        v2 = json.loads((E.OUT / "checkpoints" / f"{key}.json").read_text(encoding="utf-8"))["all_candidates"]
        same = [all(a["route_provenance"][q] == b["route_provenance"][q] for q in ("press_starts", "trigger_tokens"))
                for a, b in zip(mine["all_candidates"], v2)]
        best = mine["best_tier1_candidate"]
        sections[key] = {**{q: old[q] for q in ("song", "section_index", "t", "transition", "intensity_class",
                                                 "steady_or_busy", "pace_target")},
                         "lead_in_section": key in E3.LEAD_IN_SECTIONS, "section_seed": mine["section_seed"],
                         "hag56": {q: old["hag56"][q] for q in ("passing_candidates", "chosen", "selection")},
                         "wb_v2": {q: old["wb_v2"][q] for q in ("passing_candidates", "chosen", "selection")},
                         "wb_v3": {"passing_candidates": mine["tier1_passing_candidates"], "chosen": best,
                                   "fallback": "none: a section without a passing candidate stays without a piece",
                                   "selection": None if best is None else rows[best], "candidates": rows},
                         "candidates_with_the_same_stage1_route_as_v2": sum(same)}
        reqs.append(mine["request"])
        all_rows += rows
    sel = {name: {k: s[name]["selection"] for k, s in sections.items()} for name in ("hag56", "wb_v2", "wb_v3")}
    got3 = [q for q in sel["wb_v3"].values() if q]
    mine_p = [p for q in got3 for p in q["intended_presses"]]
    shapes = Counter(e for q in got3 for e in q["shapes"])
    moved = [abs(e["moved_ms"]) for key in TEN if sections[key]["wb_v3"]["chosen"] is not None
             for e in load(key)["all_candidates"][sections[key]["wb_v3"]["chosen"]]["build_audit"]["events_used"]
             if e["moved_ms"] is not None]

    def block(name: str, get, rows: dict) -> dict:
        return {"ten_sections": route_summary(rows, TEN, get), "eight_body_sections": route_summary(rows, BODY, get)}

    of = lambda rows, k, keys=TEN: [rows[key][k] for key in keys if rows[key] and rows[key].get(k)]
    agg = {
        "candidates": {"hag56": before["aggregate"]["hag56"]["candidates"], "wb_v2": before["aggregate"]["wb_v2"]["candidates"],
                       "wb_v3": candidates(all_rows)},
        "routes": {"hag56_search_route": block("hag56", searched, sel["hag56"]),
                   "wb_v2_search_route": block("wb_v2", searched, sel["wb_v2"]),
                   "wb_v3_builder_route": block("wb_v3", built, sel["wb_v3"]),
                   "wb_v3_search_route": block("wb_v3", searched, sel["wb_v3"])},
        "content": {name: R.summarise(list(sel[name].values()), reqs) for name in sel},
        "music": {
            "what": "signed offset of each press from the nearest beat, half-beat (beats and the middles between them), "
                    "onset and strong onset; share within 35 and 70 ms next to the share a random moment of the "
                    "section would reach. v3's and v2's rows are the builder's presses, v1's the search's (its file "
                    "has no builder press times)",
            "wb_v3_builder_presses": music(of(sel["wb_v3"], "music_intended")),
            "wb_v3_builder_presses_eight_body_sections": music(of(sel["wb_v3"], "music_intended", BODY)),
            "wb_v3_added_jumps": music(of(sel["wb_v3"], "music_intended_beat_fill")),
            "wb_v3_jumps_the_route_asked_for": music(of(sel["wb_v3"], "music_intended_stage1")),
            "wb_v3_search_route_presses": music(of(sel["wb_v3"], "music_fresh")),
            "wb_v2_builder_presses": music(of(sel["wb_v2"], "music_intended")),
            "wb_v2_search_route_presses": music(of(sel["wb_v2"], "music_fresh")),
            "hag56_search_route_presses": music(of(sel["hag56"], "music_fresh"))},
        "wb_v3_presses": {
            "total": len(mine_p), "on_a_beat": sum(p["slot"] == "beat" for p in mine_p),
            "on_a_half_beat": sum(p["slot"] == "half_beat" for p in mine_p),
            "not_anchored_orb_presses": sum(p["slot"] is None for p in mine_p),
            "on_a_slot_with_an_accent": sum(bool(p["accent"]) for p in mine_p),
            "added_jumps": sum(p["source"] == "beat_fill" for p in mine_p),
            "added_jumps_needed": sum(bool(p["needed"]) for p in mine_p if p["source"] == "beat_fill"),
            "route_jumps": sum(p["source"] == "stage1" for p in mine_p),
            "route_jumps_needed": sum(bool(p["needed"]) for p in mine_p if p["source"] == "stage1"),
            "route_events_moved_to_their_slot_ms": {"n": len(moved), "median_abs": round(float(np.median(moved)), 1) if moved else None,
                                                    "max_abs": round(float(np.max(moved)), 1) if moved else None}},
        "same_stage1_route_candidates_as_v2": sum(s["candidates_with_the_same_stage1_route_as_v2"] for s in sections.values()),
        "wb_v2_necessity": before["aggregate"]["jump_necessity_wb_v2_selected"],
        "wb_v3_shapes": {"pieces_using_each_shape": dict(shapes.most_common()), "distinct_shapes": len(shapes),
                         "distinct_shapes_a_piece": dict(sorted(Counter(str(len(q["shapes"])) for q in got3).items())),
                         "v1_and_v2": "not recorded by those builders; compare the heights of block tops instead"},
    }
    dev = {}
    for song, k in E.DEV_SECTIONS:
        d = load(E.key_of(song, k))
        rows = [row(c) for c in d["all_candidates"]]
        dev[E.key_of(song, k)] = {"note": "the builder was developed on this section; not in any total above",
                                  "pace_target": d["pace_target"], "passing_candidates": d["tier1_passing_candidates"],
                                  "chosen": d["best_tier1_candidate"],
                                  "selection": None if d["best_tier1_candidate"] is None else rows[d["best_tier1_candidate"]]}
    al = agg["music"]["wb_v3_builder_presses"]
    doc = {"schema": "gdmaker.whole_block_v3_vs_v2_vs_hag56/1", "frozen_manifest": manifest,
           "compared_with": {"file": str(V2_DOC.relative_to(ROOT)).replace("\\", "/"), "sha256": E.sha256_file(V2_DOC)},
           "bars": {"alive_with_every_press_as_a_4_tick_tap": "10 of 10", "hold_only_presses": 0, "taps_under_17_ticks": 0,
                    "beat_and_half_beat_shares_above_chance": True},
           "bars_met": {"ten_sections_pass": len(got3) == 10,
                        "alive_with_every_press_as_a_4_tick_tap": all(q["builder_all_4_tick_taps_status"] == "alive" for q in got3),
                        "zero_hold_only_presses": all(q["builder_hold_only_presses"] == 0 for q in got3),
                        "zero_taps_under_17_ticks": all(q["builder_taps_under_17_ticks"] == 0 for q in got3),
                        "beat_share_above_chance": bool(al["beat"]["above_chance_35_ms"] and al["beat"]["above_chance_70_ms"]),
                        "half_beat_share_above_chance": bool(al["half_beat"]["above_chance_35_ms"] and al["half_beat"]["above_chance_70_ms"])},
           "lead_in_sections": list(E3.LEAD_IN_SECTIONS), "aggregate": agg, "sections": sections, "development_sections": dev,
           "seconds_of_the_twelve_sections": round(sum(load(E.key_of(s, k))["seconds"] for s, k in E3.ALL_SECTIONS), 1),
           "not_measured": ["in-game play: nobody has played any of these pieces",
                            "HAG-56's own presses against the song: its file has no press ticks for them",
                            "shape types of v1 and v2: those builders did not record them"]}
    E.write_json(out / "wb_v3_vs_v2_vs_hag56_10sec.json", doc)
    (out / "wb_v3_vs_v2_vs_hag56_summary.md").write_text(summary_md(doc), encoding="utf-8", newline="\n")
    print(summary_md(doc))
    return 0


def summary_md(doc: dict) -> str:
    a, s = doc["aggregate"], doc["sections"]
    rt, ct, cand, mu = a["routes"], a["content"], a["candidates"], a["music"]
    cols = ("hag56_search_route", "wb_v2_search_route", "wb_v3_builder_route", "wb_v3_search_route")
    names = ("hag56", "wb_v2", "wb_v3")

    def routes(label, key, part="ten_sections", fmt=str):
        return f"| {label} | " + " | ".join(fmt(rt[c][part][key]) for c in cols) + " |"

    def content(label, get):
        return f"| {label} | " + " | ".join(str(get(ct[n])) for n in names) + " |"

    p, sh = a["wb_v3_presses"], a["wb_v3_shapes"]
    out = [
        "# Whole-block builder v3 against v2 and HAG-56 on the ten held-out sections (TASK-014)", "",
        f"All three builders drew the same forty stage-1 routes (same weights, seeds and settings; {a['same_stage1_route_candidates_as_v2']} "
        "of v3's 40 candidates have the press and trigger tokens of v2's). v1 (HAG-56) builds "
        "what the route asks; v2 adds jumps on sixteenths of the section; v3 gives every jump a real beat or "
        "half-beat of the song first and lays the blocks around the place the player is at that moment. v3 and its "
        "runner were frozen before this run (`frozen_manifest.json`). Simulator results only; nobody has played these pieces.", "",
        "## Candidates", "", "| | HAG-56 (v1) | v2 | v3 |", "|---|---|---|---|",
        "| passing every gate | " + " | ".join(f"{cand[n]['pass']} of {cand[n]['evaluated']}" for n in names) + " |",
        "| failed to build | " + " | ".join(str(cand[n]["build_failed"]) for n in names) + " |",
        "| built, failed a gate | " + " | ".join(str(cand[n]["failed_gates"]) for n in names) + " |",
        "", f"- v3 rejections by reason: {cand['wb_v3']['failure_reasons'] or 'none'}",
        f"- v2 rejections by reason: {cand['wb_v2']['failure_reasons'] or 'none'}",
        f"- v1 rejections by reason: {cand['hag56']['failure_reasons'] or 'none'}",
        f"- stage-1 tokens v3 left out, all 40 candidates: {cand['wb_v3']['skipped_stage1_tokens']}", "",
        "v3's gate is stricter than v2's: on top of v2's gates the builder's own route must be alive with every "
        "press as a 4-tick tap, have no hold-only press (`hold_only_press_detected`) and no tap under 17 ticks.", "",
        "## The chosen piece of each section: the presses", "",
        "v1 and v2 have no route of their own in their files, so they are measured on the route the search found, as "
        "in TASK-013. v3 is measured on the route it was built around (taps on the beats); the last column is what "
        "the search pressed on the same v3 pieces.", "",
        "| ten sections | v1, search's route | v2, search's route | **v3, builder's route** | v3, search's route |", "|---|---|---|---|---|",
        routes("sections with a passing piece", "sections_with_a_passing_candidate"),
        routes("alive with every press as a 4-tick tap (bar: all)", "alive_with_every_press_as_a_4_tick_tap"),
        routes("presses that only work held (bar 0)", "hold_only_presses"),
        routes("taps under 17 ticks (bar 0)", "taps_under_17_ticks"),
        routes("tightest tap window, ms", "tightest_tap_window_ms"),
        routes("presses", "presses"),
        routes("press count: mean absolute error", "press_count_mae"),
        routes("press count: largest error", "press_count_max_abs_error"),
        routes("press count: mean signed error", "press_count_mean_signed_error"),
        "", f"The eight body sections (without {', '.join(doc['lead_in_sections'])}, whose content starts 2 s into the song):", "",
        "| eight body sections | v1, search's route | v2, search's route | **v3, builder's route** | v3, search's route |", "|---|---|---|---|---|",
        routes("alive with every press as a 4-tick tap", "alive_with_every_press_as_a_4_tick_tap", "eight_body_sections"),
        routes("presses that only work held", "hold_only_presses", "eight_body_sections"),
        routes("press count: mean absolute error", "press_count_mae", "eight_body_sections"),
        routes("press count: largest error", "press_count_max_abs_error", "eight_body_sections"),
        routes("press count: mean signed error", "press_count_mean_signed_error", "eight_body_sections"),
        "", "## Do the presses fall on the music?", "",
        "\"chance\" is the share a random moment of the section would reach.", "",
        "| presses | n | grid | median distance, ms | median signed, ms | within 35 ms (chance) | within 70 ms (chance) |",
        "|---|---|---|---|---|---|---|"]
    for name, label in (("wb_v3_builder_presses", "**v3, the builder's presses**"),
                        ("wb_v3_builder_presses_eight_body_sections", "v3, the builder's presses, eight body sections"),
                        ("wb_v3_added_jumps", "v3, added jumps only"),
                        ("wb_v3_jumps_the_route_asked_for", "v3, jumps the route asked for"),
                        ("wb_v3_search_route_presses", "v3, the search's presses"),
                        ("wb_v2_builder_presses", "v2, the builder's presses"),
                        ("wb_v2_search_route_presses", "v2, the search's presses"),
                        ("hag56_search_route_presses", "v1, the search's presses")):
        for grid in GRIDS:
            g = mu[name][grid]
            out.append(f"| {label} | {g['presses']} | {grid.replace('_', ' ')} | {g['median_abs_ms']} | {g['median_signed_ms']} | "
                       f"{g['share_within_35_ms']} ({g['chance_within_35_ms']}) | {g['share_within_70_ms']} ({g['chance_within_70_ms']}) |")
    out += ["", f"Of v3's {p['total']} presses in the ten chosen pieces, {p['on_a_beat']} are on a beat, {p['on_a_half_beat']} "
                f"on the middle between two beats and {p['not_anchored_orb_presses']} are orb presses, which fall where the jump "
                f"passes the orb. {p['on_a_slot_with_an_accent']} lie on a beat or half-beat that also has a strong onset within 35 ms.", "",
            "## Is each jump needed?", "",
            f"v3: {p['added_jumps']} added jumps, {p['added_jumps_needed']} kill the player when left out; {p['route_jumps']} presses "
            f"the route asked for, {p['route_jumps_needed']} needed. (The builder takes a press out again when the piece plays without it.) "
            f"v2: {a['wb_v2_necessity']['beat_fill_jumps_needed']} of {a['wb_v2_necessity']['beat_fill_jumps']} added and "
            f"{a['wb_v2_necessity']['stage1_jumps_needed']} of {a['wb_v2_necessity']['stage1_jumps']} asked for.", "",
            f"To reach its beat, a route event was moved by {p['route_events_moved_to_their_slot_ms']['median_abs']} ms in the median "
            f"(largest {p['route_events_moved_to_their_slot_ms']['max_abs']} ms, {p['route_events_moved_to_their_slot_ms']['n']} events).", "",
            "## What is in the pieces", "", "| | HAG-56 (v1) | v2 | v3 |", "|---|---|---|---|",
            content("spikes, all standing on something", lambda b: f"{b['hazards_grounded']} of {b['hazards']}"),
            content("steady or busy sections with 4 spikes or more", lambda b: f"{b['steady_or_busy_sections_with_4_spikes']} of {b['steady_or_busy_sections']}"),
            content("all blocks whole (1 x 1)", lambda b: f"{b['whole_blocks_100pct']} of {b['sections_with_a_passing_candidate']}"),
            content("no unused orb or pad", lambda b: f"{b['no_dormant_triggers']} of {b['sections_with_a_passing_candidate']}"),
            content("search: within band sm, a required press, ends standing", lambda b: f"{b['fresh_fair_active_resting']} of {b['sections_with_a_passing_candidate']}"),
            content("tallest block top, blocks: pieces", lambda b: b["max_solid_height_blocks_hist"]),
            content("distinct heights of block tops: pieces", lambda b: b["unique_elevated_levels_hist"]),
            content("distinct layouts", lambda b: b["distinct_layouts"]),
            "", f"v3's obstacle shapes (pieces using each): {sh['pieces_using_each_shape']}; distinct shapes in a piece: "
                f"{sh['distinct_shapes_a_piece']}. v1 and v2 did not record shapes.", "",
            "## Section by section", "",
            "| section | kind | target | v1: presses, hold-only, spikes | v2: presses, hold-only, spikes | v3: taps (beat / half-beat / orb), tightest ms, spikes | v3 passing | v3 shapes |",
            "|---|---|---|---|---|---|---|---|"]
    for key, q in s.items():
        cell = lambda z: "no passing candidate" if z is None else f"{z['presses']}, {z['hold_only_presses']}, {z['hazards_total']}"
        n = q["wb_v3"]["selection"]
        mine = "no passing candidate" if n is None else (f"{n['builder_presses']} ({n['presses_on_a_beat']} / {n['presses_on_a_half_beat']} / "
                                                         f"{n['presses_not_anchored']}), {n['builder_tap_window_min_ms']}, {n['hazards_total']}")
        out.append(f"| {key}{' (lead-in)' if q['lead_in_section'] else ''} | {q['transition']}, intensity {q['intensity_class']} | {q['pace_target']} | "
                   f"{cell(q['hag56']['selection'])} | {cell(q['wb_v2']['selection'])} | {mine} | {len(q['wb_v3']['passing_candidates'])} of 4 | "
                   f"{'' if n is None else ', '.join(n['shapes'])} |")
    out += ["", "## The two sections the builder was developed on (in no total above)", ""]
    for key, d in doc["development_sections"].items():
        n = d["selection"]
        out.append(f"- {key}: {len(d['passing_candidates'])} of 4 pass" + ("" if n is None else
                   f"; chosen: {n['builder_presses']} taps for a target of {d['pace_target']} ({n['presses_on_a_beat']} on a beat, "
                   f"{n['presses_on_a_half_beat']} on a half-beat), 4-tick taps {n['builder_all_4_tick_taps_status']}, hold-only "
                   f"{n['builder_hold_only_presses']}, tightest {n['builder_tap_window_min_ms']} ms, {n['hazards_total']} spikes, shapes {', '.join(n['shapes'])}"))
    out += ["", f"Bars: {doc['bars_met']}", ""]
    return "\n".join(out)


# ---------------------------------------------------------------- join
def pictures(folder: Path, level, trace, log, tl, title: str) -> None:
    """preview_clean.png (the level alone) and preview_annotated.png: the path with its press dots, section starts,
    the song's beats as grey ticks under the ground line and its strongest onsets as orange ones."""
    from PIL import Image, ImageDraw
    from gdmaker.ir import taxonomy
    from gdmaker.render import render_level
    render_level(level, folder / "preview_clean.png", None, scale=SCALE, row_width_px=ROW_PX)
    marks = [(e["x"][0] if e["section"] else e["c0"], f"s{e['section']} {e['t'][0]:.1f}s c{e['chosen']['candidate']}") for e in log]
    file = render_level(level, folder / "preview_annotated.png", trace, scale=SCALE, row_width_px=ROW_PX, marks=marks, title=title)
    pts = trace.points                                               # the renderer's own layout (gdmaker/render.py)
    x_max = max([o.x for o in level.objects] + [p.x for p in pts] + [300.0]) + 90
    y_max = max([o.y for o in level.objects] + [p.y for p in pts] + [120.0]) + 75 + 40
    width = min(ROW_PX, int(x_max * SCALE) + 10)
    row_units, row_h = width / SCALE, int((y_max + 45.0) * SCALE) + 30
    img = Image.open(file).convert("RGB")
    d = ImageDraw.Draw(img)
    v, x0 = taxonomy.UNITS_PER_SECOND[E.SPEED], pts[0].x

    def tick(t: float, colour, lo: float, hi: float, w: int):
        x = x0 + v * t
        r = int(x // row_units)
        if 0 <= x <= x_max and r * row_h + 26 < img.height:
            px, top = (x - r * row_units) * SCALE, 26 + r * row_h + 15
            d.line([px, top + (y_max - lo) * SCALE, px, top + (y_max - hi) * SCALE], fill=colour, width=w)
    for t in tl["beats"]:
        tick(float(t), (110, 110, 110), -4.0, -22.0, 1)
    for t in tl["accents"]:
        tick(float(t), (235, 130, 0), -24.0, -40.0, 2)
    img.save(file)


def join(out: Path) -> int:
    from gdmaker import playability, sim
    from gdmaker.export import SongRef, read_gdlvl, write_gdlvl
    from gdmaker.ir import taxonomy
    from gdmaker.ir.checks import UNSUPPORTED_GAMEPLAY_KEYS
    from gdmaker.learned import song_v2 as S
    from gdmaker.validate import validate_quick
    import s7_tap_windows as T
    manifest, mem, t0 = E3.frozen(out), E.need_memory(), time.perf_counter()
    ctx = E.context([PREVIEW_SONG], out=out)
    reqs = ctx["requests"][PREVIEW_SONG]
    pieces, stitched, searched_in, stand, log, blocker = [], [], [], ctx["first"], [], None
    search_joins = True
    for k in PREVIEW_SECTIONS:
        rec, arts = E3.section(ctx, PREVIEW_SONG, k, stand=stand, keep=True)
        frame, leave = rec["frame"], E.ends(reqs, k)[1]
        order = E3.order(rec["all_candidates"])
        entry = {"section": k, "t": [reqs[k]["start"], reqs[k]["end"]], "x": rec["x"], "entered_resting_at_x": round(stand, 2),
                 "c0": rec["c0"], "passing_candidates": rec["tier1_passing_candidates"], "tried_in_order": order,
                 "rejected_at_the_join": [], "chosen": None,
                 "candidates": [{"candidate": c["candidate_index"], "status": c["status"], "failure_reasons": c["failure_reasons"]}
                                for c in rec["all_candidates"]]}
        for i in order:
            art = arts[i]
            n = len(art["check"]["inputs"])                          # ticks from this section's rest place to the next
            own = list(art["intended_inputs"])[:n] + [False] * max(0, n - len(art["intended_inputs"]))
            level = S._level([o for p in pieces for o in p["objects"]] + list(art["piece"]["objects"]), E.SPEED)
            alive, last = S.run_to_end(level, stitched + own)
            want = R.stand_of(art["check"], frame)
            if any(art["intended_inputs"][n:]):
                why = "a builder press lies after the section's rest place"
            elif not alive:
                why = "the builder's taps die inside the level built so far"
            elif not (S.resting(last, E.SPEED, leave) and abs(last[0] - want) < 1e-3):
                why = "the builder's taps do not end standing at the section's rest place"
            else:
                if search_joins:                                     # the search's route too, as long as it joins
                    a2, l2 = S.run_to_end(level, searched_in + art["check"]["inputs"])
                    search_joins = bool(a2 and S.resting(l2, E.SPEED, leave) and abs(l2[0] - want) < 1e-3)
                entry["chosen"] = {"candidate": i, "rests_at_x": round(want, 2), "ticks": [len(stitched), len(stitched) + n],
                                   "content_x": [float(z) for z in art["piece"]["content"]],
                                   "search_route_joins_too": search_joins, "record": rec["all_candidates"][i]}
                pieces.append(art["piece"])
                stitched += own
                searched_in += art["check"]["inputs"]
                stand = want
                break
            entry["rejected_at_the_join"].append({"candidate": i, "why": why})
        log.append(entry)
        print(f"section {k}: passing {rec['tier1_passing_candidates']}, chosen {entry['chosen'] and entry['chosen']['candidate']}", flush=True)
        if entry["chosen"] is None:
            blocker = (f"section {k} has no candidate that passes every gate and joins the level so far "
                       f"({[(c['candidate'], c['failure_reasons']) for c in entry['candidates']]}, "
                       f"rejected at the join: {entry['rejected_at_the_join']})")
            break

    PREVIEW_DIR.mkdir(parents=True, exist_ok=True)
    report = {"schema": "gdmaker.whole_block_v3_joined/1", "frozen_manifest": manifest, "song": PREVIEW_SONG,
              "song_id": PREVIEW_SONG_ID, "sections": log, "blocker": blocker, "memory_start": mem,
              "route": "the builder's own: a 4-tick tap at each chosen beat or half-beat",
              "in_game": "not played; simulator statements only", "actual_player_feedback": "unplayed"}
    if blocker is None:
        level = S._level([o for p in pieces for o in p["objects"]], E.SPEED)
        path = write_gdlvl(level, PREVIEW_DIR / f"{PREVIEW_NAME}.gdlvl", name="gdmaker wb v3 30s", song=SongRef(custom_id=PREVIEW_SONG_ID))
        top, saved = read_gdlvl(path)
        goal = saved.length_x + sim.GOAL_MARGIN
        past = int((goal - stand) / ctx["v"] * 240) + 240            # run on, hands off, until past the goal

        def replayed(inputs):
            tr = sim.replay(saved, inputs, extra_ticks=past)
            return tr, {"alive": not tr.dead, "end_x": round(tr.end.x, 1), "goal_x": round(goal, 1),
                        "past_the_goal": (not tr.dead) and tr.end.x >= goal, "death_x": tr.death_x,
                        "presses": len(playability.press_intervals(list(inputs)))}
        trace, own = replayed(stitched)
        _, found = replayed(searched_in)
        used = Counter(o.id for o in saved.objects)
        extra_ids = frozenset(i for i in used if not taxonomy.is_allowed(i))
        extra_keys = frozenset(k2 for o in saved.objects for k2, _ in o.extra) & UNSUPPORTED_GAMEPLAY_KEYS
        val = validate_quick(saved, band=E.BAND, expected_route=None, extra_ids=extra_ids, extra_keys=extra_keys)
        m = T.measure(saved, stitched, goal_x=goal)
        solids = [o for o in saved.objects if o.id == 1]
        hazards = [o for o in saved.objects if taxonomy.category(o.id) == "hazard"]
        tl = ctx["music"][PREVIEW_SONG]
        span = (reqs[0]["start"], reqs[PREVIEW_SECTIONS[-1]]["end"])
        presses = playability.press_intervals(stitched)
        times = [round(s0 / 240.0, 4) for s0, _ in presses]          # the level starts with the song

        def against(ts):
            res = {}
            for g, grid in (("beat", "beats"), ("half_beat", "half_beats"), ("onset", "onset_times"), ("accent", "accents")):
                o = E.offsets(ts, tl[grid], span)
                signed = o.pop("signed_ms")
                o["median_signed_ms"] = round(float(np.median(signed)), 1) if signed else None
                for w in ("35_ms", "70_ms"):
                    o[f"above_chance_{w}"] = bool(o[f"share_within_{w}"] > o[f"chance_within_{w}"])
                res[g] = o
            return res
        s = m["summary"]
        planned = [p for e in log for p in e["chosen"]["record"]["task014"]["intended_presses"]]
        report.update({
            "file": str(path.relative_to(ROOT)).replace("\\", "/"), "level_sha256": E.sha256_file(path),
            "song_id_in_file": int(top["k45"]), "objects": len(saved.objects),
            "same_objects_as_built": len(saved.objects) == len(level.objects), "object_ids": dict(sorted(used.items())),
            "object_classes_never_checked_in_game": sorted(extra_ids),
            "seconds_of_song": [span[0], span[1]], "length_blocks": round(saved.length_x / 30.0, 1),
            "section_transitions_s": [round(reqs[k]["start"], 3) for k in PREVIEW_SECTIONS][1:],
            "replay_from_disk": {"builder_taps": own, "search_route": found if search_joins else None,
                                 "search_route_joined": search_joins},
            "sim_playable": bool(val.playable),
            "validator": {"band": E.BAND, "verdict": val.verdict, "playable": bool(val.playable), "reasons": val.reasons,
                          "violations": val.violations},
            "short_tap": {"route": "builder_taps", "all_presses_as_4_tick_taps": m["baseline"]["status"],
                          **{q: s.get(q) for q in ("required_cube_presses", "optional_cube_presses", "ordinary_taps_compared",
                                                   "tap_window_min_ms", "tap_window_median_ms", "taps_under_17_ticks",
                                                   "share_under_17_ticks", "taps_under_17_ticks_on_their_own_obstacle",
                                                   "hold_only_presses")},
                          "rows": [{q: rw.get(q) for q in ("index", "tick", "t_s", "x", "class", "tap_ms", "own_obstacle_ms", "passes")}
                                   for rw in m["rows"]]},
            "passes_playtest_checks": bool(own["past_the_goal"] and m["baseline"]["status"] == "alive"
                                           and s["taps_under_17_ticks"] == 0 and s["hold_only_presses"] == 0),
            "presses": {"total": len(presses), "longest_held_ticks": max(e - s0 for s0, e in presses),
                        "on_a_beat": sum(p["slot"] == "beat" for p in planned),
                        "on_a_half_beat": sum(p["slot"] == "half_beat" for p in planned),
                        "orb_presses_not_anchored": sum(p["slot"] is None for p in planned),
                        "added_jumps": sum(p["source"] == "beat_fill" for p in planned),
                        "times_s": times},
            "shapes": dict(Counter(e2["shape"] for e in log for e2 in e["chosen"]["record"]["build_audit"]["events_used"]).most_common()),
            "whole_blocks": {"solids": len(solids), "whole_1x1": sum(S.scales(o) == (1.0, 1.0) for o in solids)},
            "hazards": {"total": len(hazards), "standard_spikes_oid8": sum(o.id == 8 for o in hazards)},
            "music": {"builder_taps": against(times),
                      "search_route": against([round(s0 / 240.0, 4) for s0, _ in playability.press_intervals(searched_in)])},
            "gates": {"every_section_from_the_builder": True, "flat_stand_ins": 0, "resting_exits": True,
                      "alive_with_every_press_as_a_4_tick_tap": m["baseline"]["status"] == "alive",
                      "zero_hold_only_presses": s["hold_only_presses"] == 0,
                      "zero_ordinary_taps_under_17_ticks": s["taps_under_17_ticks"] == 0,
                      "no_dormant_triggers": all(e["chosen"]["record"]["invariants"]["no_dormant_triggers_intended"]
                                                 and e["chosen"]["record"]["invariants"]["no_dormant_triggers_fresh"] for e in log),
                      "whole_blocks_100pct": all(S.scales(o) == (1.0, 1.0) for o in solids),
                      "spikes_all_standard": all(o.id == 8 for o in hazards)},
        })
        pictures(PREVIEW_DIR, saved, trace, log, tl,
                 title=f"gdmaker wb v3 30s: {'PLAYABLE' if val.playable else 'NOT PLAYABLE'} (sm, simulator), taps on the song's beats "
                       f"(grey ticks; orange = strong onsets), not played")
        (PREVIEW_DIR / "playtest_card.md").write_text(card(report), encoding="utf-8", newline="\n")
    report["memory_end"], report["seconds"] = E.memory_gb(), round(time.perf_counter() - t0, 1)
    E.write_json(PREVIEW_DIR / "joined_report.json", report)
    copy = out / PREVIEW_NAME
    copy.mkdir(parents=True, exist_ok=True)
    for f in PREVIEW_DIR.iterdir():
        if f.is_file():
            shutil.copyfile(f, copy / f.name)
    print(json.dumps({k: v for k, v in report.items() if k not in ("sections", "frozen_manifest", "short_tap")}, indent=1, default=float))
    print("short tap:", {k: v for k, v in (report.get("short_tap") or {}).items() if k != "rows"})
    return 0 if blocker is None else 2


def card(rep: dict) -> str:
    tap, own, mu, pr = rep["short_tap"], rep["replay_from_disk"]["builder_taps"], rep["music"]["builder_taps"], rep["presses"]
    old = json.loads(V2_PREVIEW.read_text(encoding="utf-8")) if V2_PREVIEW.exists() else None
    cuts = ", ".join(f"{t:.1f} s" for t in rep["section_transitions_s"])
    share = lambda m, g: f"{m[g]['share_within_35_ms']:.0%} (chance {m[g]['chance_within_35_ms']:.0%})"
    rows = []
    if old:
        ot, om = old["short_tap"], old["music"]["stitched_builder_presses"]
        held = ", ".join(f"{w['t_s']:.1f} s" for w in ot["rows"] if w["class"] == "hold")
        rows = ["## A and B", "",
                "Both levels are Pixelland's first 33 seconds from the same model routes, same song ID, so they can be played one after the other.", "",
                "| | A: v2 (`pixelland_wb_v2_30s`) | B: v3 (this level) |", "|---|---|---|",
                f"| where a jump is placed | the obstacle on a sixteenth of the section | the press on a beat or half-beat of the song |",
                f"| objects (blocks, spikes) | {old['objects']} ({old['whole_blocks']['solids']}, {old['hazards']['total']}) | "
                f"{rep['objects']} ({rep['whole_blocks']['solids']}, {rep['hazards']['total']}) |",
                f"| presses of the measured route | {ot['required_cube_presses']} (the search's route) | {tap['required_cube_presses']} (taps on the beats) |",
                f"| alive with every press as a 4-tick tap | {ot['all_presses_as_4_tick_taps']} | {tap['all_presses_as_4_tick_taps']} |",
                f"| presses that only work held | {ot['hold_only_presses']}" + (f" (at {held})" if held else "") + f" | {tap['hold_only_presses']} |",
                f"| taps with under 17 ticks of room | {ot['taps_under_17_ticks']} | {tap['taps_under_17_ticks']} |",
                f"| tightest tap window | {ot['tap_window_min_ms']} ms | {tap['tap_window_min_ms']} ms |",
                f"| builder's presses within 35 ms of a beat | {share(om, 'beat')} | {share(mu, 'beat')} |",
                f"| ... of a beat or half-beat | {share(om, 'half_beat')} | {share(mu, 'half_beat')} |",
                f"| ... of a strong onset | {share(om, 'accent')} | {share(mu, 'accent')} |",
                f"| stricter playtest check | {'met' if old['passes_playtest_checks'] else 'NOT met'} | {'met' if rep['passes_playtest_checks'] else 'NOT met'} |", ""]
    return "\n".join([
        "# Playtest card: Pixelland, whole-block builder v3, first 33 seconds (TASK-014)", "",
        "Experimental. Simulator statements only; nobody has played this level.", "",
        f"1. **File:** `{rep['file']}` (a copy is in `.agent-workflow/deliverables/TASK-014/{PREVIEW_NAME}/`). "
        "The v2 level of TASK-013 is untouched in `artifacts/generated/pixelland_wb_v2_30s/`.",
        f"2. **Song:** custom song ID **{rep['song_id']}** (Pixelland, already installed under that ID on 2026-12-18). The file carries the ID only.",
        "3. **Import:** with Geometry Dash closed, import the `.gdlvl` the way earlier test levels were imported, then open it "
        "from the created levels and play from the start. Do not upload it.",
        f"4. **What it is:** cube only, 1x speed, {rep['objects']} objects: {rep['whole_blocks']['solids']} ordinary blocks, "
        f"{rep['hazards']['total']} standard spikes and {rep['objects'] - rep['whole_blocks']['solids'] - rep['hazards']['total']} "
        f"pad(s) or orb(s) (object IDs: {rep['object_ids']}). It ends after about {rep['seconds_of_song'][1]:.0f} s of the song.",
        f"5. **Sections change at:** {cuts}.",
        f"6. **How it wants to be played:** one short tap on each of {pr['total']} moments: {pr['on_a_beat']} beats, "
        f"{pr['on_a_half_beat']} half-beats" + (f", {pr['orb_presses_not_anchored']} orb press(es) in mid-jump" if pr["orb_presses_not_anchored"] else "")
        + ". In `preview_annotated.png` the grey ticks under the ground are the song's beats and the dots on the path are the taps.", "",
        "## What the simulator says", "",
        f"- Read back from the file and replayed past the goal with those taps: {'alive' if own['past_the_goal'] else 'NOT alive'} "
        f"({own['presses']} presses, none held longer than {pr['longest_held_ticks']} ticks).",
        f"- Validator, band sm (its own search): {'playable' if rep['sim_playable'] else 'NOT playable'} ({rep['validator']['verdict']}).",
        f"- Every press as a 4-tick tap: {tap['all_presses_as_4_tick_taps']}; taps with under 17 ticks (70 ms) of room: "
        f"{tap['taps_under_17_ticks']} of {tap['ordinary_taps_compared']}; tightest {tap['tap_window_min_ms']} ms; "
        f"presses that only work held: {tap['hold_only_presses']}.",
        f"- The stricter playtest check (alive with every press as a short tap, no hold-only press) is "
        f"{'met' if rep['passes_playtest_checks'] else 'NOT met'}.",
        f"- Taps within 35 ms of a beat: {share(mu, 'beat')}; of a beat or half-beat: {share(mu, 'half_beat')}; "
        f"of a strong onset: {share(mu, 'accent')}; of any onset: {share(mu, 'onset')}.",
        f"- Obstacle shapes used: {rep['shapes']}.",
        "- The first 2 s and a few blocks at every section change are flat ground: the join needs the player standing.",
        "- The song's detected beats lag the true onsets by about 18 ms (a known property of the analysis), so a tap that feels "
        "a touch late against the kick is expected; say so if you notice it.",
        f"- Object classes never checked in the game: {rep['object_classes_never_checked_in_game'] or 'none'}.", "",
        *rows,
        "## Questions", "",
        "1. Did you finish it? If not, at what percentage or second did most attempts end?",
        "2. Do the jumps feel connected to the music? Compared with level A (v2): clearly better, the same, or worse?",
        "3. Can you play it by tapping with the beat, without watching closely? Where does that break?",
        "4. Did any jump need a held press, or feel too tight? Which second? (Level A had four such places.)",
        "5. Do the blocks hold you everywhere (no falling through a floor)?",
        "6. Does it read as a level (steps, platforms, spikes with a reason), or as scattered pieces? More or less than A?",
        "7. Is it too sparse, too dense, too repetitive or about right for this part of the song?", "",
        "Please report the answers with the date and the game version.", ""])


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=("compare", "join", "card"))
    ap.add_argument("--out", type=Path, default=E3.OUT)
    args = ap.parse_args(argv)
    if args.command == "card":
        text = card(json.loads((PREVIEW_DIR / "joined_report.json").read_text(encoding="utf-8")))
        for folder in (PREVIEW_DIR, args.out / PREVIEW_NAME):
            (folder / "playtest_card.md").write_text(text, encoding="utf-8", newline="\n")
        print(text)
        return 0
    return compare(args.out) if args.command == "compare" else join(args.out)


if __name__ == "__main__":
    sys.exit(main())
