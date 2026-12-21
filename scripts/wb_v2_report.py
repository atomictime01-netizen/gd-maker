"""What the whole-block builder's saved runs say (TASK-013): the comparison with HAG-56 and the joined preview.

Reads the files ``scripts/wb_v2_eval.py`` saved; ``join`` also builds pieces, with the same frozen files.

    compare   the ten sections against desktop-evidence/HAG-56/metrics.json (the builder without press scheduling,
              same seeds, so candidate for candidate the same stage-1 routes)
                  -> <out>/wb_v2_vs_hag56_10sec.json, wb_v2_vs_hag56_summary.md
    card      the playtest card again from the saved joined_report.json
    join      Pixelland's eight cube sections (0 to 33.2 s) joined the way song_v2 joins sections: each one built
              from the place the level so far leaves the player, replayed inside that level, and taken only if
              the player stands at its end. No flat stretch stands in for a section: when a section has no
              candidate that passes every gate and joins, nothing is written but the reason.
                  -> artifacts/generated/pixelland_wb_v2_30s/ and a copy in <out>/pixelland_wb_v2_30s/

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

PREVIEW_NAME = "pixelland_wb_v2_30s"
PREVIEW_DIR = ROOT / "artifacts" / "generated" / PREVIEW_NAME
PREVIEW_SONG, PREVIEW_SECTIONS, PREVIEW_SONG_ID = "pixelland", range(8), 1600005
SCALE, ROW_PX = 0.5, 2400
MAE_BAR, MAX_BAR, SPIKES_BAR = 0.75, 1.50, 4


# ---------------------------------------------------------------- compare
def busy(r: dict) -> bool:
    """A section the "at least four spikes" bar applies to: a steady stretch, or intensity class 3 and up."""
    return r["transition"] == "steady" or int(r["cond"]["int"]) >= 3


def tokens(c: dict) -> dict:
    ig = (c.get("build_audit") or {}).get("ignored_tokens") or []
    return dict(Counter(str(t.get("reason", "?")).split("(")[0] for t in ig))


def row(c: dict | None) -> dict | None:
    """One candidate of either builder in the same words. None when there is no candidate."""
    if c is None:
        return None
    out = {"candidate": c["candidate_index"], "status": c["status"], "pass": bool(c["tier1_pass"]),
           "failure_reasons": c["failure_reasons"], "skipped_stage1_tokens": tokens(c)}
    if c["status"] == "BUILD_FAILED":
        return out
    n, f, i, inv = c["counts"], c["fresh_check"], c["intended_replay"], c["invariants"]
    tap, audit = f.get("short_tap") or {}, c["build_audit"]
    out.update({
        "solid_whole_1x1_pct": n.get("solid_whole_1x1_pct", round(100.0 * n["solid_objects_whole_1x1"] / max(1, n["solid_objects_total"]), 1)),
        "solid_speck_components_lt1blk": n["solid_speck_components_lt1blk"],
        "hazards_total": n["hazards_total"], "hazards_strictly_grounded": n["hazards_strictly_grounded"],
        "hazards_std_oid8": n["hazards_std_30x30_oid8"],
        "no_dormant_triggers_intended": inv["no_dormant_triggers_intended"],
        "no_dormant_triggers_fresh": inv["no_dormant_triggers_fresh"],
        "triggers_emitted": len(audit.get("triggers_emitted") or []),
        "intended_alive": i["alive_full_inputs"], "intended_resting_exit": i["resting_at_exit"],
        "fresh_pass": f["pass"], "fresh_fair": f["fair"], "fresh_active": f["active"],
        "fresh_resting_exit": f["resting_at_exit"], "min_window_ms": f["min_window_ms"],
        "presses": f["presses"], "pace_target": f["pace_target"], "pace_gap": f["pace_gap"],
        "press_error_signed": None if f["presses"] is None else round(f["presses"] - f["pace_target"], 4),
        "all_4_tick_taps_status": tap.get("all_4_tick_taps_status"), "taps_under_17_ticks": tap.get("taps_under_17_ticks"),
        "hold_only_presses": tap.get("hold_only_presses"),
        "tap_windows": [{"tap_ms": p["tap_ms"], "own_obstacle_ms": p["own_obstacle_ms"], "class": p["class"]}
                        for p in tap.get("per_press") or []],
        "max_solid_height_blocks": (c.get("height_diversity") or (c.get("task013") or {}).get("height_diversity"))["max_solid_height_blocks"],
        "unique_elevated_levels_count": (c.get("height_diversity") or (c.get("task013") or {}).get("height_diversity"))["unique_elevated_levels_count"],
        "layout_sha256": c.get("layout_sha256") or (c.get("task013") or {}).get("layout_sha256"),
        "events_used": [e["act"] for e in audit.get("events_used") or []],
    })
    x = c.get("task013")
    if x:
        out.update({"beat_fill_jumps": sum(p["source"] == "beat_fill" for p in x["intended_presses"]),
                    "intended_presses_placed": x["intended_presses_placed"],
                    "intended_presses_needed": x["intended_presses_needed"],
                    "intended_presses_not_needed": x["intended_presses_not_needed"],
                    "intended_presses": x["intended_presses"], "music_intended": x["music_intended"],
                    "music_intended_beat_fill": x["music_intended_beat_fill"],
                    "music_intended_stage1": x["music_intended_stage1"], "music_fresh": x["music_fresh"]})
    return out


def old_music(c: dict, geo: dict, ctx: dict, r: dict) -> dict | None:
    """HAG-56 saved no press times against the song; its fresh route's cube presses are in its short-tap rows."""
    tap = (c.get("fresh_check") or {}).get("short_tap")
    if not tap or not tap.get("per_press"):
        return None
    times = [{"t": round(geo["frame"] / ctx["v"] + p["tick"] / 240.0, 4)} for p in tap["per_press"]]
    return E.press_music(times, ctx["music"][geo["song"]], r)


def pooled(parts: list[dict | None]) -> dict:
    """Offsets of several sections' presses in one statement per grid, with the chance share weighted the same."""
    parts = [p for p in parts if p]
    out = {}
    for grid in ("beat", "half_beat", "onset", "accent", "builder_lattice"):
        d = np.array([x for p in parts for x in p[grid]["signed_ms"]], float)
        n = [p[grid]["n"] for p in parts]
        item = {"presses": int(len(d)), "median_abs_ms": round(float(np.median(np.abs(d))), 1) if len(d) else None,
                "median_signed_ms": round(float(np.median(d)), 1) if len(d) else None}
        for w in ("35_ms", "70_ms"):
            item[f"share_within_{w}"] = round(float((np.abs(d) <= float(w[:2])).mean()), 3) if len(d) else None
            ch = [p[grid][f"chance_within_{w}"] for p in parts]
            item[f"chance_within_{w}"] = round(float(np.average(ch, weights=n)), 3) if sum(n) else None
        out[grid] = item
    return out


def summarise(rows: list[dict | None], reqs: list[dict]) -> dict:
    """The ten chosen pieces of one builder. A section without a passing candidate is counted as that, never as a
    pass, and is left out of the averages (which the count next to them says)."""
    got = [(q, r) for q, r in zip(rows, reqs) if q is not None]
    gaps = [abs(q["press_error_signed"]) for q, _ in got]
    busy_rows = [q for q, r in got if busy(r)]
    return {
        "sections": len(rows), "sections_with_a_passing_candidate": len(got),
        "sections_without_one": len(rows) - len(got), "flat_fallbacks_counted_as_passes": 0,
        "intended_alive_and_resting": sum(q["intended_alive"] and q["intended_resting_exit"] for q, _ in got),
        "fresh_fair_active_resting": sum(q["fresh_fair"] and q["fresh_active"] and q["fresh_resting_exit"] for q, _ in got),
        "zero_taps_under_17_ticks": sum(q["taps_under_17_ticks"] == 0 for q, _ in got),
        "all_presses_as_4_tick_taps_alive": sum(q["all_4_tick_taps_status"] == "alive" for q, _ in got),
        "hold_only_presses": sum(q["hold_only_presses"] or 0 for q, _ in got),
        "whole_blocks_100pct": sum(q["solid_whole_1x1_pct"] == 100.0 for q, _ in got),
        "speck_components": sum(q["solid_speck_components_lt1blk"] for q, _ in got),
        "hazards": sum(q["hazards_total"] for q, _ in got),
        "hazards_grounded": sum(q["hazards_strictly_grounded"] for q, _ in got),
        "no_dormant_triggers": sum(q["no_dormant_triggers_intended"] and q["no_dormant_triggers_fresh"] for q, _ in got),
        "press_count_mae": round(float(np.mean(gaps)), 4) if gaps else None,
        "press_count_max_abs_error": round(float(np.max(gaps)), 4) if gaps else None,
        "press_count_mean_signed_error": round(float(np.mean([q["press_error_signed"] for q, _ in got])), 4) if got else None,
        "press_count_bars": {"mae_at_most_0.75": bool(gaps) and float(np.mean(gaps)) <= MAE_BAR,
                             "max_at_most_1.50": bool(gaps) and float(np.max(gaps)) <= MAX_BAR},
        "mean_min_window_ms": round(float(np.mean([q["min_window_ms"] for q, _ in got if q["min_window_ms"]])), 1) if got else None,
        "steady_or_busy_sections": len(busy_rows),
        "steady_or_busy_sections_with_4_spikes": sum(q["hazards_total"] >= SPIKES_BAR for q in busy_rows),
        "max_solid_height_blocks_hist": dict(sorted(Counter(str(q["max_solid_height_blocks"]) for q, _ in got).items())),
        "unique_elevated_levels_hist": dict(sorted(Counter(str(q["unique_elevated_levels_count"]) for q, _ in got).items())),
        "distinct_layouts": len({q["layout_sha256"] for q, _ in got}),
    }


def compare(out: Path) -> int:
    manifest = E.frozen(out)
    theirs = json.loads((E.EVIDENCE / "HAG-56" / "metrics.json").read_text(encoding="utf-8"))
    songs = sorted({s for s, _ in E.TEN_SECTIONS})
    ctx = E.context(songs, out=out, model=False)
    sections, reqs, cand_new, cand_old = {}, [], [], []
    for song, k in E.TEN_SECTIONS:
        key = E.key_of(song, k)
        mine, old = json.loads((out / "checkpoints" / f"{key}.json").read_text(encoding="utf-8")), theirs["sections"][key]
        r, geo = mine["request"], E.geometry(ctx, song, k)
        if old["section_seed"] != mine["section_seed"] or abs(old["c0"] - mine["c0"]) > 1e-6 or old["request"] != r:
            raise SystemExit(f"{key}: HAG-56 ran another section than this run")
        rows = []
        for a, b in zip(mine["all_candidates"], old["all_candidates"]):
            same = {q: a["route_provenance"][q] for q in ("press_starts", "trigger_tokens")} == \
                   {q: b["route_provenance"][q] for q in ("press_starts", "trigger_tokens")}
            new_row, old_row = row(a), row(b)
            if old_row.get("presses") is not None:
                old_row["music_fresh"] = old_music(b, geo, ctx, r)
            rows.append({"candidate": a["candidate_index"], "same_stage1_route": same, "wb_v2": new_row, "hag56": old_row})
        pick = lambda sec, key2: None if sec["best_tier1_candidate"] is None else rows[sec["best_tier1_candidate"]][key2]
        sections[key] = {
            "song": song, "section_index": k, "t": [r["start"], r["end"]], "transition": r["transition"],
            "intensity_class": int(r["cond"]["int"]), "steady_or_busy": busy(r), "pace_target": mine["pace_target"],
            "wb_v2": {"passing_candidates": mine["tier1_passing_candidates"], "chosen": mine["best_tier1_candidate"],
                      "fallback": "none: a section without a passing candidate stays without a piece",
                      "selection": pick(mine, "wb_v2")},
            "hag56": {"passing_candidates": old["tier1_passing_candidates"], "chosen": old["best_tier1_candidate"],
                      "selection": pick(old, "hag56")},
            "candidates": rows}
        reqs.append(r)
        cand_new += [q["wb_v2"] for q in rows]
        cand_old += [q["hag56"] for q in rows]

    def candidates(rows: list[dict]) -> dict:
        built = [q for q in rows if q["status"] != "BUILD_FAILED"]
        return {"evaluated": len(rows), "pass": sum(q["pass"] for q in rows),
                "build_failed": len(rows) - len(built), "failed_gates": sum(q["status"] == "FAILED_GATES" for q in rows),
                "failure_reasons": dict(Counter(x.split("(")[0] for q in rows for x in q["failure_reasons"]).most_common()),
                "skipped_stage1_tokens": dict(sum((Counter(q["skipped_stage1_tokens"]) for q in rows), Counter()).most_common()),
                "taps_under_17_ticks_total": sum(q["taps_under_17_ticks"] or 0 for q in built),
                "candidates_with_a_tap_under_17_ticks": sum((q["taps_under_17_ticks"] or 0) > 0 for q in built),
                "mean_abs_press_error_of_passing": round(float(np.mean([abs(q["press_error_signed"]) for q in rows if q["pass"]])), 4)
                if any(q["pass"] for q in rows) else None}

    sel_new = [s["wb_v2"]["selection"] for s in sections.values()]
    sel_old = [s["hag56"]["selection"] for s in sections.values()]
    got = [q for q in sel_new if q]
    fills = [p for q in got for p in q["intended_presses"] if p["source"] == "beat_fill" and p["t"] is not None]
    asked = [p for q in got for p in q["intended_presses"] if p["source"] == "stage1" and p["t"] is not None]
    agg = {
        "wb_v2": {"candidates": candidates(cand_new), "selections": summarise(sel_new, reqs)},
        "hag56": {"candidates": candidates(cand_old), "selections": summarise(sel_old, reqs)},
        "same_stage1_route_candidates": sum(q["same_stage1_route"] for s in sections.values() for q in s["candidates"]),
        "music": {
            "what": "signed offset of each press from the nearest beat, half-beat, strong onset (an onset in the strongest third "
                    "of the onsets within 4 s of it), any onset and point of the builder's own lattice (sixteenths of the section); "
                    "share within 35 and 70 ms next to the share a random time in the section would reach",
            "wb_v2_selected_intended_presses": pooled([q["music_intended"] for q in got]),
            "wb_v2_selected_beat_fill_jumps": pooled([q["music_intended_beat_fill"] for q in got]),
            "wb_v2_selected_stage1_jumps": pooled([q["music_intended_stage1"] for q in got]),
            "wb_v2_selected_fresh_route_presses": pooled([q["music_fresh"] for q in got]),
            "hag56_selected_fresh_route_presses": pooled([q.get("music_fresh") for q in sel_old if q]),
            "builder_lattice_to_half_beat_median_abs_ms": {
                key: s["wb_v2"]["selection"]["music_intended"]["lattice_to_half_beat"]["median_abs_ms"]
                for key, s in sections.items() if s["wb_v2"]["selection"]},
        },
        "jump_necessity_wb_v2_selected": {
            "what": "each of the builder's presses taken out alone and the piece replayed: needed = the player dies",
            "beat_fill_jumps": len(fills), "beat_fill_jumps_needed": sum(bool(p["needed"]) for p in fills),
            "stage1_jumps": len(asked), "stage1_jumps_needed": sum(bool(p["needed"]) for p in asked)},
    }
    doc = {"schema": "gdmaker.whole_block_v2_vs_hag56/1", "frozen_manifest": manifest,
           "compared_with": {"file": "desktop-evidence/HAG-56/metrics.json",
                             "sha256": E.sha256_file(E.EVIDENCE / "HAG-56" / "metrics.json"),
                             "builder": "whole_block_v1.py " + theirs["hashes_before"]["whole_block_v1_py"]},
           "bars": {"press_count_mae": MAE_BAR, "press_count_max": MAX_BAR, "tap_ticks": 17,
                    "spikes_on_steady_or_busy_sections": SPIKES_BAR},
           "aggregate": agg, "sections": sections,
           "seconds_of_the_ten_sections": round(sum(json.loads((out / "checkpoints" / f"{E.key_of(s, k)}.json").read_text(
               encoding="utf-8"))["seconds"] for s, k in E.TEN_SECTIONS), 1),
           "not_measured": ["in-game play: nobody has played any of these pieces",
                            "HAG-56's own (intended) presses against the song: its file has no press ticks for them"]}
    E.write_json(out / "wb_v2_vs_hag56_10sec.json", doc)
    (out / "wb_v2_vs_hag56_summary.md").write_text(summary_md(doc), encoding="utf-8", newline="\n")
    print(summary_md(doc))
    return 0


def summary_md(doc: dict) -> str:
    a, s = doc["aggregate"], doc["sections"]
    new, old = a["wb_v2"], a["hag56"]
    m = a["music"]

    def line(name, get):
        return f"| {name} | {get(old)} | {get(new)} |"

    sel = lambda k: (lambda b: b["selections"][k])
    of = lambda k: (lambda b: f"{b['selections'][k]} of {b['selections']['sections_with_a_passing_candidate']}")
    out = [
        "# Whole-block builder v2 against HAG-56 on the ten held-out sections (TASK-013)", "",
        "Both builders drew the same forty stage-1 routes (same weights, seeds and settings; "
        f"{a['same_stage1_route_candidates']} of 40 candidates have identical press and trigger tokens). The only "
        "difference is v2's press scheduling: it adds jumps until the press count reaches the section's target and "
        "puts every jump on a sixteenth of the section. Files and settings were frozen before this run "
        "(`frozen_manifest.json`). Simulator results only; nobody has played these pieces.", "",
        "## The chosen piece of each section", "",
        "| | HAG-56 (v1) | v2 |", "|---|---|---|",
        line("sections with a passing candidate", lambda b: f"{b['selections']['sections_with_a_passing_candidate']} of 10"),
        line("flat stand-ins counted as passes", sel("flat_fallbacks_counted_as_passes")),
        line("candidates passing every gate", lambda b: f"{b['candidates']['pass']} of 40"),
        line("candidates that failed to build", lambda b: b["candidates"]["build_failed"]),
        line("builder's own presses survive and end standing", of("intended_alive_and_resting")),
        line("fresh search: within band sm, a required press, ends standing", of("fresh_fair_active_resting")),
        line("no ordinary tap under 17 ticks", of("zero_taps_under_17_ticks")),
        line("alive with every press as a 4-tick tap", of("all_presses_as_4_tick_taps_alive")),
        line("presses that only work held (never a short tap)", sel("hold_only_presses")),
        line("press count: mean absolute error (bar 0.75)", sel("press_count_mae")),
        line("press count: largest error (bar 1.50)", sel("press_count_max_abs_error")),
        line("press count: mean signed error", sel("press_count_mean_signed_error")),
        line("mean tightest window, ms", sel("mean_min_window_ms")),
        line("spikes, all standing on something", lambda b: f"{b['selections']['hazards_grounded']} of {b['selections']['hazards']}"),
        line("steady or busy sections with 4 spikes or more", lambda b: f"{b['selections']['steady_or_busy_sections_with_4_spikes']} of {b['selections']['steady_or_busy_sections']}"),
        line("all blocks whole (1 x 1)", of("whole_blocks_100pct")),
        line("no unused orb or pad", of("no_dormant_triggers")),
        line("tallest block top, blocks: pieces", sel("max_solid_height_blocks_hist")),
        line("distinct heights of block tops: pieces", sel("unique_elevated_levels_hist")),
        "", "## Section by section", "",
        "| section | kind | target | v1: presses, tightest ms, spikes | v2: presses, tightest ms, spikes | v2 passing | v2 jumps added | of those needed |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for key, q in s.items():
        o, n = q["hag56"]["selection"], q["wb_v2"]["selection"]
        cell = lambda z: "no passing candidate" if z is None else f"{z['presses']}, {z['min_window_ms']}, {z['hazards_total']}"
        fills = [] if n is None else [p for p in n["intended_presses"] if p["source"] == "beat_fill" and p["t"] is not None]
        out.append(f"| {key} | {q['transition']}, intensity {q['intensity_class']} | {q['pace_target']} | {cell(o)} | {cell(n)} | "
                   f"{len(q['wb_v2']['passing_candidates'])} of 4 | {len(fills)} | {sum(bool(p['needed']) for p in fills)} |")
    out += ["", "## Do the presses fall on the music?", "",
            "Each press time against the song's beats, half-beats and strongest onsets, and against the builder's own "
            "lattice. \"chance\" is the share a random moment of the section would reach.", "",
            "| presses | n | grid | median distance, ms | within 35 ms (chance) | within 70 ms (chance) |", "|---|---|---|---|---|---|"]
    for name, label in (("wb_v2_selected_intended_presses", "v2, the builder's presses"),
                        ("wb_v2_selected_beat_fill_jumps", "v2, added jumps only"),
                        ("wb_v2_selected_stage1_jumps", "v2, jumps the route asked for"),
                        ("wb_v2_selected_fresh_route_presses", "v2, the fresh search's presses"),
                        ("hag56_selected_fresh_route_presses", "v1, the fresh search's presses")):
        for grid in ("beat", "half_beat", "onset", "accent", "builder_lattice"):
            g = m[name][grid]
            out.append(f"| {label} | {g['presses']} | {grid.replace('_', ' ')} | {g['median_abs_ms']} | "
                       f"{g['share_within_35_ms']} ({g['chance_within_35_ms']}) | {g['share_within_70_ms']} ({g['chance_within_70_ms']}) |")
    lat = m["builder_lattice_to_half_beat_median_abs_ms"]
    nec = a["jump_necessity_wb_v2_selected"]
    out += ["", f"The builder's lattice against the song's half-beats, median distance per section in ms: "
                + ", ".join(f"{k} {v}" for k, v in lat.items()) + ".", "",
            "## Is each jump needed?", "",
            f"Added jumps in the chosen pieces: {nec['beat_fill_jumps']}, of which {nec['beat_fill_jumps_needed']} kill the player "
            f"when left out. Jumps the route asked for: {nec['stage1_jumps']}, of which {nec['stage1_jumps_needed']} are needed.", "",
            "## Why candidates failed", "",
            f"- v1: {old['candidates']['failure_reasons']}", f"- v2: {new['candidates']['failure_reasons']}",
            f"- stage-1 tokens v2 left out, all 40 candidates: {new['candidates']['skipped_stage1_tokens']}", ""]
    return "\n".join(out)


# ---------------------------------------------------------------- join
def stand_of(res: dict, frame: float) -> float:
    return float(res["stand_x"]) + frame


def join(out: Path) -> int:
    from gdmaker import playability, sim
    from gdmaker.export import SongRef, read_gdlvl, write_gdlvl
    from gdmaker.ir import taxonomy
    from gdmaker.ir.checks import UNSUPPORTED_GAMEPLAY_KEYS
    from gdmaker.learned import song_v2 as S
    from gdmaker.validate import validate_quick
    import s7_tap_windows as T
    manifest, mem, t0 = E.frozen(out), E.need_memory(), time.perf_counter()
    ctx = E.context([PREVIEW_SONG], out=out)
    reqs = ctx["requests"][PREVIEW_SONG]
    pieces, stitched, stitched_own, stand, log = [], [], [], ctx["first"], []
    blocker = None
    for k in PREVIEW_SECTIONS:
        rec, built = E.section(ctx, PREVIEW_SONG, k, stand=stand, keep=True)
        frame, leave = rec["frame"], E.ends(reqs, k)[1]
        order = sorted(rec["tier1_passing_candidates"],
                       key=lambda i: (-(rec["all_candidates"][i]["fresh_check"]["pace_gap"] or 99.0),
                                      rec["all_candidates"][i]["fresh_check"]["min_window_ms"] or 0.0,
                                      rec["all_candidates"][i]["scores"].get("rule_composite_v1", 0.0)), reverse=True)
        entry = {"section": k, "t": [reqs[k]["start"], reqs[k]["end"]], "x": rec["x"], "entered_resting_at_x": round(stand, 2),
                 "c0": rec["c0"], "passing_candidates": rec["tier1_passing_candidates"], "tried_in_order": order,
                 "rejected_at_the_join": [], "chosen": None,
                 "candidates": [{"candidate": c["candidate_index"], "status": c["status"], "failure_reasons": c["failure_reasons"]}
                                for c in rec["all_candidates"]]}
        for i in order:
            art = built[i]
            objs = [o for p in pieces for o in p["objects"]] + list(art["piece"]["objects"])
            alive, last = S.run_to_end(S._level(objs, E.SPEED), stitched + art["check"]["inputs"])
            want = stand_of(art["check"], frame)
            if alive and S.resting(last, E.SPEED, leave) and abs(last[0] - want) < 1e-3:
                own = list(art["intended_inputs"])[:len(art["check"]["inputs"])]
                own += [False] * (len(art["check"]["inputs"]) - len(own))
                entry["chosen"] = {"candidate": i, "rests_at_x": round(want, 2),
                                   "ticks": [len(stitched), len(stitched) + len(art["check"]["inputs"])],
                                   "content_x": [float(z) for z in art["piece"]["content"]],
                                   "record": rec["all_candidates"][i]}
                pieces.append(art["piece"])
                stitched += art["check"]["inputs"]
                stitched_own += own
                stand = want
                break
            entry["rejected_at_the_join"].append({"candidate": i, "why": "does not replay inside the level built so far"
                                                  if alive else "dies inside the level built so far"})
        log.append(entry)
        print(f"section {k}: passing {rec['tier1_passing_candidates']}, chosen {entry['chosen'] and entry['chosen']['candidate']}", flush=True)
        if entry["chosen"] is None:
            blocker = (f"section {k} has no candidate that passes every gate and joins the level so far "
                       f"({[(c['candidate'], c['failure_reasons']) for c in entry['candidates']]}, "
                       f"rejected at the join: {entry['rejected_at_the_join']})")
            break

    PREVIEW_DIR.mkdir(parents=True, exist_ok=True)
    report = {"schema": "gdmaker.whole_block_v2_joined/1", "frozen_manifest": manifest, "song": PREVIEW_SONG,
              "song_id": PREVIEW_SONG_ID, "sections": log, "blocker": blocker, "memory_start": mem,
              "in_game": "not played; simulator statements only", "actual_player_feedback": "unplayed"}
    if blocker is None:
        level = S._level([o for p in pieces for o in p["objects"]], E.SPEED)
        path = write_gdlvl(level, PREVIEW_DIR / f"{PREVIEW_NAME}.gdlvl", name="gdmaker wb v2 30s",
                           song=SongRef(custom_id=PREVIEW_SONG_ID))
        top, saved = read_gdlvl(path)
        goal = saved.length_x + sim.GOAL_MARGIN
        v = ctx["v"]
        past = int((goal - stand) / v * 240) + 240                    # run on, hands off, until past the goal

        def replayed(inputs):
            tr = sim.replay(saved, inputs, extra_ticks=past)
            return tr, {"alive": not tr.dead, "end_x": round(tr.end.x, 1), "goal_x": round(goal, 1),
                        "past_the_goal": (not tr.dead) and tr.end.x >= goal, "death_x": tr.death_x,
                        "presses": len(playability.press_intervals(list(inputs)))}
        trace, fresh = replayed(stitched)
        _, own = replayed(stitched_own)
        used = Counter(o.id for o in saved.objects)
        extra_ids = frozenset(i for i in used if not taxonomy.is_allowed(i))
        extra_keys = frozenset(k2 for o in saved.objects for k2, _ in o.extra) & UNSUPPORTED_GAMEPLAY_KEYS
        val = validate_quick(saved, band=E.BAND, expected_route=None, extra_ids=extra_ids, extra_keys=extra_keys)
        m = T.measure(saved, stitched, goal_x=goal)
        solids = [o for o in saved.objects if o.id == 1]
        hazards = [o for o in saved.objects if taxonomy.category(o.id) == "hazard"]
        tl = ctx["music"][PREVIEW_SONG]
        span = (reqs[0]["start"], reqs[PREVIEW_SECTIONS[-1]]["end"])
        at = lambda tick: round(tick / 240.0, 4)                       # the level starts with the song (x = start_x at t = 0)
        t_fresh = [at(s) for s, _ in playability.press_intervals(stitched)]
        t_own = [at(s) for s, _ in playability.press_intervals(stitched_own)]
        music = {name: {g: {q: w for q, w in E.offsets(ts, tl[grid], span).items() if q != "signed_ms"}
                        for g, grid in (("beat", "beats"), ("half_beat", "half_beats"), ("onset", "onset_times"), ("accent", "accents"))}
                 for name, ts in (("stitched_fresh_presses", t_fresh), ("stitched_builder_presses", t_own))}
        s = m["summary"]
        report.update({
            "file": str(path.relative_to(ROOT)).replace("\\", "/"), "level_sha256": E.sha256_file(path),
            "song_id_in_file": int(top["k45"]), "objects": len(saved.objects),
            "same_objects_as_built": len(saved.objects) == len(level.objects), "object_ids": dict(sorted(used.items())),
            "object_classes_never_checked_in_game": sorted(extra_ids),
            "seconds_of_song": [span[0], span[1]], "length_blocks": round(saved.length_x / 30.0, 1),
            "section_transitions_s": [round(reqs[k]["start"], 3) for k in PREVIEW_SECTIONS][1:],
            "replay_from_disk": {"stitched_fresh_inputs": fresh, "stitched_builder_inputs": own},
            "sim_playable": bool(val.playable), "validator": {"band": E.BAND, "verdict": val.verdict, "playable": bool(val.playable),
                                                              "reasons": val.reasons, "violations": val.violations},
            "short_tap": {"all_presses_as_4_tick_taps": m["baseline"]["status"],
                          **{q: s.get(q) for q in ("required_cube_presses", "optional_cube_presses", "ordinary_taps_compared",
                                                   "tap_window_min_ms", "tap_window_median_ms", "taps_under_17_ticks",
                                                   "share_under_17_ticks", "taps_under_17_ticks_on_their_own_obstacle",
                                                   "hold_only_presses")},
                          "rows": [{q: rw.get(q) for q in ("index", "tick", "t_s", "x", "class", "tap_ms", "own_obstacle_ms", "passes")}
                                   for rw in m["rows"]]},
            "passes_playtest_checks": bool(fresh["past_the_goal"] and m["baseline"]["status"] == "alive"
                                           and s["taps_under_17_ticks"] == 0 and s["hold_only_presses"] == 0),
            "whole_blocks": {"solids": len(solids), "whole_1x1": sum(S.scales(o) == (1.0, 1.0) for o in solids)},
            "hazards": {"total": len(hazards), "standard_spikes_oid8": sum(o.id == 8 for o in hazards)},
            "music": music,
            "gates": {"every_section_from_the_builder": True, "flat_stand_ins": 0,
                      "resting_exits": True,
                      "zero_ordinary_taps_under_17_ticks": s["taps_under_17_ticks"] == 0,
                      "no_dormant_triggers": all(e["chosen"]["record"]["invariants"]["no_dormant_triggers_intended"]
                                                 and e["chosen"]["record"]["invariants"]["no_dormant_triggers_fresh"] for e in log),
                      "whole_blocks_100pct": all(S.scales(o) == (1.0, 1.0) for o in solids)},
        })
        pictures(saved, trace, stitched, log, tl, title=f"gdmaker wb v2 30s: {'PLAYABLE' if val.playable else 'NOT PLAYABLE'} "
                                                         f"(sm, simulator), 8 of 8 sections from the builder, not played")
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


def pictures(level, trace, inputs, log, tl, title: str) -> None:
    """preview_clean.png (the level alone) and preview_annotated.png (path, press dots, section starts, the song's
    beats as grey ticks under the ground line and its strongest onsets as orange ones), same scale and row width."""
    from PIL import Image, ImageDraw
    from gdmaker.ir import taxonomy
    from gdmaker.render import render_level
    render_level(level, PREVIEW_DIR / "preview_clean.png", None, scale=SCALE, row_width_px=ROW_PX)
    marks = [(e["x"][0] if e["section"] else e["c0"], f"s{e['section']} {e['t'][0]:.1f}s c{e['chosen']['candidate']}") for e in log]
    file = render_level(level, PREVIEW_DIR / "preview_annotated.png", trace, scale=SCALE, row_width_px=ROW_PX,
                        marks=marks, title=title)
    # the renderer's own layout (gdmaker/render.py), to draw the music on top
    pts = trace.points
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


def card(rep: dict) -> str:
    tap, fresh = rep["short_tap"], rep["replay_from_disk"]["stitched_fresh_inputs"]
    cuts = ", ".join(f"{t:.1f} s" for t in rep["section_transitions_s"])
    return "\n".join([
        "# Playtest card: Pixelland, whole-block builder v2, first 33 seconds (TASK-013)", "",
        "Experimental. Simulator statements only; nobody has played this level.", "",
        f"1. **File:** `{rep['file']}` (a copy is in `.agent-workflow/deliverables/TASK-013/{PREVIEW_NAME}/`).",
        f"2. **Song:** custom song ID **{rep['song_id']}** (Pixelland, already installed under that ID on 2026-12-18). "
        "The file carries the ID only.",
        "3. **Import:** with Geometry Dash closed, import the `.gdlvl` the way earlier test levels were imported, then open it "
        "from the created levels and play from the start. Do not upload it.",
        f"4. **What it is:** cube only, 1x speed, {rep['objects']} objects: {rep['whole_blocks']['solids']} ordinary blocks, "
        f"{rep['hazards']['total']} standard spikes and {rep['objects'] - rep['whole_blocks']['solids'] - rep['hazards']['total']} "
        f"pad(s) (object IDs: {rep['object_ids']}). The level ends after about {rep['seconds_of_song'][1]:.0f} s of the song.",
        f"5. **Sections change at:** {cuts}. Each section is a different piece from the model's route.", "",
        "## What the simulator says", "",
        f"- Read back from the file and replayed past the goal: {'alive' if fresh['past_the_goal'] else 'NOT alive'} "
        f"({fresh['presses']} presses).",
        f"- Validator, band sm: {'playable' if rep['sim_playable'] else 'NOT playable'} ({rep['validator']['verdict']}).",
        f"- Every cube press as a 4-tick tap: {tap['all_presses_as_4_tick_taps']}; taps with under 17 ticks (70 ms) of room: "
        f"{tap['taps_under_17_ticks']} of {tap['ordinary_taps_compared']}; tightest {tap['tap_window_min_ms']} ms; "
        f"presses that only work held: {tap['hold_only_presses']}"
        + (" (at " + ", ".join(f"{w['t_s']:.1f} s" for w in tap["rows"] if w["class"] == "hold") + ")" if tap["hold_only_presses"] else "") + ".",
        f"- So the stricter playtest check (alive with every press as a short tap, no hold-only press) is "
        f"{'met' if rep['passes_playtest_checks'] else 'NOT met'}: expect the places above to need a held press.",
        "- The first 2 s and a few blocks at every section change are flat ground: the join needs the player standing.",
        "- The jumps are not placed on the song's beats (measured: no closer than chance). Do not expect sync.",
        f"- Object classes never checked in the game: {rep['object_classes_never_checked_in_game'] or 'none'}.", "",
        "## Questions", "",
        "1. Did you finish it? If not, at what percentage or second did most attempts end?",
        "2. Do the blocks hold you everywhere (no falling through a floor)?",
        "3. Did any jump feel too tight, or did you die somewhere without seeing why? Which second?",
        "4. Do the jumps feel connected to the music, or arbitrary? Any section where it clearly fits or clearly does not?",
        "5. Does it read as a level (steps, platforms, spikes with a reason), or as scattered pieces?",
        "6. Is it too sparse, too dense or about right for this part of the song?",
        "7. Are the changes between sections noticeable (a pause, a dead stretch)?", "",
        "Please report the answers with the date and the game version.", ""])


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=("compare", "join", "card"))
    ap.add_argument("--out", type=Path, default=E.OUT)
    args = ap.parse_args(argv)
    if args.command == "card":                                       # the card again from the saved report
        text = card(json.loads((PREVIEW_DIR / "joined_report.json").read_text(encoding="utf-8")))
        for folder in (PREVIEW_DIR, args.out / PREVIEW_NAME):
            (folder / "playtest_card.md").write_text(text, encoding="utf-8", newline="\n")
        print(text)
        return 0
    return compare(args.out) if args.command == "compare" else join(args.out)


if __name__ == "__main__":
    sys.exit(main())
