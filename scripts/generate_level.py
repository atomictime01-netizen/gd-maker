r"""Song -> playable Geometry Dash level (M3 baseline, easy band).

    audio -> sonora deep analysis (cached) -> MusicTimeline (+ supplementary onsets) -> plan -> rule-based
    generator with per-segment repair -> full validation on the planned route -> sync report -> export

Outputs in artifacts\generated\<name>_s<seed>\ (git-ignored):
    <name>.gdlvl     import in GD: My Levels -> Import (custom song ID set, see install_song.py)
    preview.png      the level with the simulated path
    report.json      validation, sync, plan, repairs
    manifest.json    inputs (with sha256), config, seed, git commit, sonora schema

Usage:
    .venv\Scripts\python.exe scripts\generate_level.py "<audio file>" [--seed 0] [--name "My song"]
        [--config configs\generate_easy.json] [--sonora ..\sonora]

    .venv\Scripts\python.exe scripts\generate_level.py "<audio file>" --s7-direct <model folder>
        [--s7-band hard] [--s7-candidates 4] [--seconds 30]
        the whole level drawn by the two-stage s7 model (gdmaker/learned/song_v2.py, config
        configs\generate_s7_direct.json): also writes summary.json; exit code 0 = playable in the simulator

The song itself is NOT copied into the game here; scripts\install_song.py does that, only when you run it.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from gdmaker import metrics, sim  # noqa: E402
from gdmaker.export import SongRef, write_gdlvl  # noqa: E402
from gdmaker.generate.assemble import PatternGenerator  # noqa: E402
from gdmaker.generate.baseline import Generator  # noqa: E402
from gdmaker.generate.copy import CopyGenerator  # noqa: E402
from gdmaker.generate.terrain import TerrainGenerator  # noqa: E402
from gdmaker.generate.design.generator import DesignGenerator  # noqa: E402
from gdmaker.generate.trajectory.generator import TrajectoryGenerator  # noqa: E402
from gdmaker.manifest import sha256_file, write_manifest  # noqa: E402
from gdmaker.music import build_standalone_timeline, build_timeline  # noqa: E402
from gdmaker.music.runner import sonora_analysis, sonora_available  # noqa: E402
from gdmaker.plan import make_plan  # noqa: E402
from gdmaker.render import render_level  # noqa: E402
from gdmaker.sync import measure  # noqa: E402
from gdmaker.validate import validate, validate_quick  # noqa: E402


def exit_code(placement: str | None, playable: bool, synced: bool) -> int:
    """The script's exit code: 0 = the level is what was asked for.

    A design-first level (``cube.placement`` "design", which ``--flow`` requires) succeeds when it is playable:
    under D-025 the strict whole-song sync is a printed report, not a bar. Every other placement (copy, trajectory,
    terrain, patterns, the baseline) also needs the strict sync. An unplayable level is always 1."""
    if not playable:
        return 1
    return 0 if placement == "design" or synced else 1


def s7_direct(args, cfg: dict, tl, plan, out: Path, slug: str, name: str, result, t0: float) -> int:
    """``--s7-direct``: the whole level from the s7 model (gdmaker/learned/song_v2.py), written like any other run.

    Files: <slug>.gdlvl, preview.png (section starts marked; "flat" = a stretch no candidate passed), report.json
    (with ``s7_direct_log``: every section and candidate), summary.json (the log without the candidates),
    manifest.json. Exit code 0 only when the level is playable in the simulator with the config's band AND the
    written file, read back, replays the same way."""
    from gdmaker.export import read_gdlvl
    from gdmaker.learned import song_v2
    s7 = dict(cfg.get("s7") or {})
    band = args.s7_band or s7.get("band", "hard")
    n = args.s7_candidates or int(s7.get("candidates", 4))
    metrics_file = args.s7_direct / "metrics.json"
    if metrics_file.is_file() and "smoke" in str(json.loads(metrics_file.read_text(encoding="utf-8")).get("run")):
        raise SystemExit("smoke weights are for parity checks only")
    print("plan:", " | ".join(f"{p.mode} {p.t0:.0f}-{p.t1:.0f}s" for p in plan), flush=True)
    made = song_v2.generate_song(
        tl, plan, args.s7_direct, band=band, speed=cfg["speed"], seed=args.seed, candidates_per_section=n,
        lead_in_s=float(cfg.get("lead_in_s", 2.0)), validate_band=cfg["band"],
        time_limit=float(s7.get("section_time_limit_s", 20.0)), repair_rounds=int(s7.get("repair_rounds", 2)),
        progress=lambda i, total, task: print(f"PROGRESS {i}/{total} {task}", flush=True))
    level, report, log, playable = made["level"], made["report"], made["log"], made["playable"]
    print(f"s7 direct: {log['sections_generated']}/{log['sections_total']} sections from the model, "
          f"{log['fallback_bridges']} flat stretches; candidates passing {log['candidate_pass_rate']}, "
          f"within the band {log['candidate_fair_pass_rate']}, of those active {log['candidate_active_pass_rate']}",
          flush=True)
    print("validation:", log["validator"], f"| modes as planned: {log['modes_as_planned']}", flush=True)

    song_id = args.song_id or cfg["song"]["custom_song_id"]
    gd_name = f"gdmaker {name}"[:40]
    path = write_gdlvl(level, out / f"{slug}.gdlvl", name=gd_name, song=SongRef(custom_id=song_id))
    # the file that was written, read back and played: with every section's own inputs one after the other, and
    # with the validator's path when it found one
    saved = read_gdlvl(path)[1]
    stitched = sim.replay(saved, made["stitched"])
    check = {"objects": len(saved.objects), "same_objects_as_built": len(saved.objects) == len(level.objects),
             "stitched_inputs_alive": not stitched.dead,
             "stitched_inputs_end_x": round(stitched.end.x, 1) if not stitched.dead else stitched.death_x}
    passed = report is not None and report.verdict == "pass"
    if passed:
        again = sim.replay(saved, report.inputs())
        check["validated_path"] = ("alive" if not again.dead and again.end.x >= report.search["goal_x"]
                                   and [t[:3] for t in again.route()] == report.route else "differs")
    if playable and not (check["stitched_inputs_alive"] and check.get("validated_path") == "alive"):
        playable = False
    log["playable"] = playable
    print(f"written file read back: {check}", flush=True)
    # where the required taps fall against the song's beats: a report, never a bar (nothing in this generator
    # aims a press at a beat; the model only gets the section's intensity and cadence)
    sync = measure(level, report.inputs(), tl) if passed else None
    if sync:
        print("sync (report only):", sync.summary(), flush=True)

    trace = sim.replay(level, report.inputs() if passed else made["stitched"], extra_ticks=0 if passed else 480)
    marks = [(e["x"][0], f"{e['index']} {e['mode']}" + (" flat" if e["bridge"] else "")) for e in log["sections"]]
    render_level(level, out / "preview.png", trace, scale=0.25, row_width_px=2000, marks=marks,
                 title=f"{gd_name}: {'PLAYABLE' if playable else 'NOT PLAYABLE'} ({cfg['band']}, simulator) | s7 direct "
                       f"({band}): {log['sections_generated']}/{log['sections_total']} sections from the model, "
                       f"{log['fallback_bridges']} flat")
    summary = {k: v for k, v in log.items() if k != "sections"}
    summary["sections"] = [{k: e[k] for k in ("index", "mode", "enter", "leave", "t", "x", "bridge", "chosen")}
                           for e in log["sections"]]
    summary["written_file"] = check
    summary["sync"] = (None if sync is None else
                       {"required_taps": sync.required_taps, "on_beat": sync.on_beat,
                        "median_abs_offset_ms": sync.median_abs_offset_ms, "max_abs_offset_ms": sync.max_abs_offset_ms,
                        "note": "nearest beat inside the tap's window; report only, no press is aimed at a beat"})
    summary["seconds"] = round(time.perf_counter() - t0, 1)
    rep = {
        "name": gd_name, "seed": args.seed, "playable": playable, "generator": "s7_direct",
        "in_game": "not played; a simulator verdict only",
        "validation": json.loads(report.to_json()) if report is not None else None,
        "written_file": check,
        "sync": sync.__dict__ if sync else None,
        "music": {"duration": tl.duration, "tempo_bpm": tl.tempo_bpm, "beats": len(tl.beats),
                  "beat_offset_ms": tl.beat_offset_ms, "drops": tl.drops, "source": tl.source},
        "plan": [p.__dict__ for p in plan],
        "longest_empty_stretches_s": metrics.empty_stretches(level) if level.objects else [],
        "s7_direct_log": log,
        "song": {"custom_song_id": song_id, "install": f'scripts\\install_song.py "{args.audio}" --id {song_id}'},
        "seconds": round(time.perf_counter() - t0, 1),
    }
    (out / "report.json").write_text(json.dumps(rep, indent=1, default=str), encoding="utf-8")
    (out / "summary.json").write_text(json.dumps(summary, indent=1, default=str), encoding="utf-8")
    write_manifest(out, "generate_level", config=dict(cfg, s7=dict(s7, band=band, candidates=n)), seed=args.seed,
                   inputs=[args.audio, result],
                   extra={"sonora_schema": tl.source["schema"], "sonora_engine": tl.source["engine"],
                          "s7_weights_sha256": (log["model"] or {}).get("weights_sha256"),
                          "level_sha256": hashlib.sha256(level.to_text().encode()).hexdigest()})
    print(f"done in {rep['seconds']} s -> {out}")
    return 0 if playable else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("audio", type=Path)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--s7-model", type=Path, help="use verified s7 sample statistics to guide design mode")
    ap.add_argument("--s7-direct", type=Path, metavar="MODEL_FOLDER",
                    help="draw the whole level with the s7 model in this folder (gdmaker/learned/song_v2.py); "
                         "nothing of the design generator is used")
    ap.add_argument("--s7-band", choices=("easy", "normal", "hard", "harder", "insane", "demon"),
                    help="with --s7-direct: the difficulty the model is asked for (default: the config's s7.band)")
    ap.add_argument("--s7-candidates", type=int, choices=range(1, 17), metavar="N",
                    help="with --s7-direct: samples per section (default: the config's s7.candidates)")
    ap.add_argument("--design-candidates", type=int, choices=range(1, 9),
                    help="rank this many phrase compositions per design cube stretch")
    ap.add_argument("--name", default=None)
    ap.add_argument("--config", type=Path)
    ap.add_argument("--flow", action="store_true",
                    help="design mode with ranked phrases, varied portals and beat-aligned orbs and pads")
    ap.add_argument("--seconds", type=float, help="generate a shorter test excerpt from the start")
    ap.add_argument("--sonora", type=Path, default=ROOT.parent / "sonora")
    ap.add_argument("--no-sonora", action="store_true",
                    help="analyse audio directly with FFmpeg + librosa instead of calling sonora")
    ap.add_argument("--song-id", type=int, default=None, help="custom song ID (k45); default from the config")
    ap.add_argument("--options", type=Path, default=None,
                    help="JSON file with the user's choices (gdmaker/options.py): difficulty, modes, decoration, ...")
    ap.add_argument("--design-brief", type=Path, default=None,
                    help="decoration 'ai': a language model's answer to gdmaker.decorate's task (text with a JSON "
                         "object); without it, or if it cannot be used, the rule-based designer is used")
    ap.add_argument("--out", type=Path, default=None, help="folder to write into (default: artifacts\\generated\\<name>_s<seed>)")
    ap.add_argument("--allow-slow", action="store_true",
                    help="run even if the C++ simulator core doesn't load (10-40x slower; long levels may time out)")
    args = ap.parse_args()
    args.audio = args.audio.resolve()          # sonora runs from its own folder: relative paths would break
    if not args.audio.is_file():
        raise SystemExit(f"audio file not found: {args.audio}")
    if not sim.engine_available("cpp") and not args.allow_slow:
        raise SystemExit(
            "The C++ simulator core doesn't load (Smart App Control can start blocking a DLL that worked before).\n"
            "Rebuild it:  powershell -ExecutionPolicy Bypass -File scripts\\build_simcore.ps1\n"
            "or pass --allow-slow to use the Python engine (10-40x slower; ship sections may time out as 'unknown').")
    t0 = time.perf_counter()
    if args.s7_direct and (args.flow or args.s7_model or args.design_candidates or args.options):
        ap.error("--s7-direct draws the whole level itself: not with --flow, --s7-model, --design-candidates, --options")
    if (args.s7_band or args.s7_candidates) and not args.s7_direct:
        ap.error("--s7-band and --s7-candidates need --s7-direct")
    default = ("generate_s7_direct.json" if args.s7_direct else
               "generate_design_d1.json" if args.flow else "generate_easy.json")
    args.config = args.config or ROOT / "configs" / default
    cfg = json.loads(args.config.read_text(encoding="utf-8"))
    if args.options is not None:
        from gdmaker import options as user_options
        cfg = user_options.apply(cfg, json.loads(args.options.read_text(encoding="utf-8")))
    if args.seconds is not None:
        if not 12 <= args.seconds < float("inf"):
            ap.error("use at least 12 seconds for a preview")
        cfg["max_seconds"] = args.seconds
    if args.flow:
        if cfg["cube"].get("placement") != "design" or cfg["speed"] != "1x":
            ap.error("--flow requires a 1x design config")
        cfg.setdefault("design", {}).update(flow=True, candidates=args.design_candidates or 3)
    name = args.name or re.sub(r"\s+", " ", args.audio.stem.split(" - ")[0]).strip()[:40]
    if args.flow and not args.name:
        name = name[:34] + " Flow"
    if args.s7_direct and not args.name:
        name = name[:36] + " s7"
    flow_log = None
    slug = re.sub(r"[^A-Za-z0-9]+", "_", name).strip("_").lower() or "song"
    out = args.out or ROOT / "artifacts" / "generated" / f"{slug}_s{args.seed}"
    out.mkdir(parents=True, exist_ok=True)

    print("PROGRESS 0/1 analysing the music", flush=True)
    if args.no_sonora or not sonora_available(args.audio, args.sonora):
        if not args.no_sonora:
            print(f"sonora not found at {args.sonora}; using standalone librosa analysis", flush=True)
        result = None
        tl = build_standalone_timeline(args.audio)
    else:
        result = sonora_analysis(args.audio, args.sonora)
        tl = build_timeline(result, args.audio)
    if cfg.get("max_seconds"):
        tl = tl.clipped(float(cfg["max_seconds"]))
    print(f"music: {tl.duration:.1f} s, {tl.tempo_bpm} BPM, {len(tl.beats)} beats, {len(tl.sections)} sections, "
          f"drops {[round(d, 1) for d in tl.drops]}", flush=True)
    if args.design_candidates:
        if cfg["cube"]["placement"] != "design":
            ap.error("--design-candidates needs a design config")
        cfg.setdefault("design", {})["candidates"] = args.design_candidates
    plan = make_plan(tl, cfg)
    if args.s7_direct:
        return s7_direct(args, cfg, tl, plan, out, slug, name, result, t0)
    if args.s7_model:
        from gdmaker.learned.music_v2 import propose
        if cfg["cube"]["placement"] != "design" or cfg["band"] != "sm":
            ap.error("--s7-model currently requires the sm design config")
        metadata = json.loads((args.s7_model / "metrics.json").read_text(encoding="utf-8"))
        if "smoke" in metadata["run"]:
            ap.error("smoke weights are for parity checks only")
        design = cfg.setdefault("design", {})
        design.setdefault("candidates", 3)
        design["weights"] = [sha256_file(args.s7_model / f"stage{i}_weights.npz") for i in (1, 2)]
        design["cues"] = {}
        with (out / "s7.jsonl").open("w", encoding="utf-8") as f:
            for sample in propose(args.s7_model, tl, plan, args.seed, cfg["speed"]):
                print(f"PROGRESS {sample['segment'] + 1}/{len(plan)} sampling s7 cues", flush=True)
                print(json.dumps(sample, default=float), file=f, flush=True)
                if sample["cue"]:
                    design["cues"][str(sample["segment"])] = sample["cue"]
        print(f"s7: {len(design['cues'])}/{len(plan)} segments with verified design cues", flush=True)
    print("plan:", " | ".join(f"{p.mode} {p.t0:.0f}-{p.t1:.0f}s/{p.stride}" for p in plan), flush=True)

    placement = cfg["cube"].get("placement")
    if placement == "copy":
        gen = CopyGenerator(tl, cfg, seed=args.seed, root=ROOT)
    elif placement == "terrain":
        gen = TerrainGenerator(tl, cfg, seed=args.seed, root=ROOT)
    elif placement == "patterns":
        gen = PatternGenerator(tl, cfg, seed=args.seed, root=ROOT)
    elif placement == "trajectory":       # D-022, docs/TRAJECTORY_PLAN.md: original terrain, presses on the hits
        gen = TrajectoryGenerator(tl, cfg, seed=args.seed)
    elif placement == "design":           # D-025, docs/CREATIVE_PLAN.md §10: patterns and layers first, beats a guide
        gen = DesignGenerator(tl, cfg, seed=args.seed)
        gen.progress = lambda i, total, task: print(f"PROGRESS {i}/{total} design {task}", flush=True)
    else:
        gen = Generator(tl, cfg, seed=args.seed)
    level, segs = gen.build(plan)
    route = gen.expected_route(plan)
    extra = gen.validate_extra() if hasattr(gen, "validate_extra") else {}
    playable_note = None
    if placement == "copy":
        # Copy mode judges tap timing stretch by stretch: each cube stretch was validated alone (band limits and
        # timing windows along its own comfortable path) while it was laid. Timing windows are a lower bound that
        # depends on the path the search happens to find (D-017), and on a whole level with ship parts one press
        # that cannot be re-timed used to spoil the rest. The whole level is still searched: survival, the planned
        # route and the structural limits are checked here, and that the player enters every stretch standing.
        # the route is compared by modes only: a ball or spider turns gravity over with every press
        print("PROGRESS 1/1 checking the whole level", flush=True)
        report = validate_quick(level, band=cfg["band"], expected_route=None, time_limit=900, check_timing=False,
                                **extra)
        modes_ok = (report.verdict == "pass" and gen.modes_of(report.route) == gen.expected_modes(segs)
                    and not report.route[-1][1])
        stretches_ok = modes_ok and all(s.report is not None and s.report.playable for s in segs)
        entries = gen.entries_standing(level, report.inputs(), segs) if report.verdict == "pass" else []
        entries_ok = bool(entries) and all(e["ok"] for e in entries)
        playable = report.playable and stretches_ok and entries_ok
        playable_note = {"whole_level": report.playable, "modes_as_planned": modes_ok,
                         "modes": gen.expected_modes(segs), "pending_object_classes": sorted(gen.pending_used),
                         "every_stretch_alone": stretches_ok,
                         "stretch_entries": entries, "timing": "judged per stretch"}
        print(f"validation: {report.summary()} | every stretch alone: {stretches_ok} | entries standing: {entries_ok}"
              f" -> {'PLAYABLE' if playable else 'NOT PLAYABLE'} ({cfg['band']}, simulator)", flush=True)
        sync = gen.aimed_report() if report.verdict == "pass" else None
    else:
        # the trajectory generator tries the narrow search first (ship corridors are where the full one is slow)
        check = validate_quick if placement in ("trajectory", "design") else validate
        # DesignGenerator just checked the same assembled base during its final repair pass.
        report = gen.checked_base if args.flow and not extra else None
        if report is None:
            report = check(level, band=cfg["band"], expected_route=route, time_limit=900, **extra)
        if args.flow:
            if not report.playable:
                raise SystemExit(f"Base route failed. No Flow export written. {report.summary()}")
            from gdmaker.generate.design.flow import arrange, tight_spans
            base_trace = sim.replay(level, report.inputs())
            sections = {str(k): v for k, v in sorted(gen.design_log.items())}
            flow_log = {"selected": "base", "attempts": []}
            omit = set()
            ledges = True
            for _ in range(4):
                candidate, changes = arrange(level, sections, base_trace, tl, cfg["speed"], ledges=ledges, omit=omit)
                print(f"Checking Flow: {len(changes['assists'])} assists, "
                      f"{len(changes['raised'])} raised entrances, {changes['ship_spikes']} ship spikes", flush=True)
                result_check = validate(candidate, band=cfg["band"], expected_route=route,
                                        max_frontier=1000, input_period=4)
                flow_log["attempts"].append(dict(changes=changes, result=result_check.summary()))
                if result_check.playable:
                    level, report = candidate, result_check
                    flow_log["selected"] = "flow"
                    break
                tight = tight_spans(result_check, changes)
                if tight:
                    omit.update(tight)
                    continue
                if not changes["raised_exits"]:
                    break
                ledges = False
            if flow_log["selected"] == "base":
                print("Flow edits failed validation. Keeping the verified base design.", flush=True)
        playable = report.playable
        print("validation:", report.summary(), flush=True)
        targets = [t for s in segs for q in s.placed for t in q.press_targets()]
        sync = measure(level, report.inputs(), tl, targets) if report.verdict == "pass" else None
    if sync:
        print("sync:", sync.summary(), flush=True)
    print("longest empty stretches (s, ending at s):", metrics.empty_stretches(level), flush=True)

    song_id = args.song_id or cfg["song"]["custom_song_id"]
    gd_name = f"gdmaker {name}"[:40]
    # Full copy (copy mode): the level that goes into the game holds the source levels' own objects. ``level`` is
    # the rectangle version the simulator validated; the exported one is checked against the validated path.
    export, export_check = getattr(gen, "export_level", None), None
    if export is not None and report.verdict == "pass":
        export_check = gen.export_checked(report.inputs(), segs)
        export = gen.export_level
        ok = export_check["replay_of_validated_path"] == "alive" or export_check["search"] == "pass"
        print(f"export: {len(export.objects)} objects ({gen.export_log['decoration']} decoration, "
              f"{gen.export_log['colours']} colours); validated path on it: {export_check['replay_of_validated_path']}"
              f"; search: {export_check['search']}; pieces back to rectangles: {len(export_check['pieces_back_to_rectangles'])}",
              flush=True)
        if not ok:
            playable = False
        export_check.pop("inputs", None)
    # Decoration designed from the song (gdmaker.decorate): the bare level dressed without touching anything the
    # player can touch; accepted only if the validated presses play out the same on it.
    decoration = None
    if cfg.get("decoration") == "ai" and report.verdict == "pass":
        print("PROGRESS 1/1 decorating", flush=True)
        from gdmaker import decorate
        dcfg = decorate.load_config()
        opts = cfg.get("options") or {}
        style = None if opts.get("style", "auto") == "auto" else opts["style"]
        song = json.loads(Path(result).read_text(encoding="utf-8"))
        brief = (args.design_brief.read_text(encoding="utf-8")
                 if args.design_brief is not None and args.design_brief.is_file() else None)
        design, refused = decorate.choose(song, dcfg, brief, style, opts.get("amount"), opts.get("pulses", True))
        decorated, dlog = decorate.decorate(level, tl, gen.x, design, dcfg,
                                            sim.replay(level, report.inputs()), seed=args.seed)
        same = decorate.same_play(level, decorated, report.inputs())
        decoration = {"design": decorate.to_json(design), "brief_refused": refused, "placed": dlog, "same_play": same,
                      "in_game_check": "failed 2026-11-30: a d2 level came out all black in the game; cause unknown"}
        print(f"decoration: '{design['title']}' ({design['kit']}, designed by {design['source']}); "
              f"{dlog['added_total']} objects added; validated run unchanged: {same['same']}", flush=True)
        if same["same"]:
            export = decorated
        else:
            decoration["dropped"] = "the validated run changed on the decorated level; the bare level was written"
    write_gdlvl(export if export is not None else level, out / f"{slug}.gdlvl", name=gd_name,
                song=SongRef(custom_id=song_id))
    if args.flow:
        from gdmaker.export import read_gdlvl
        saved = read_gdlvl(out / f"{slug}.gdlvl")[1]
        replay = sim.replay(saved, report.inputs())
        if replay.dead or replay.end.x < report.search["goal_x"] or [t[:3] for t in replay.route()] != report.route:
            raise RuntimeError("Flow export failed independent replay")
        flow_log["replay_x"] = replay.end.x
        if flow_log["selected"] == "flow":
            from gdmaker.generate.design.flow import activations, beat_replay
            flow_log["activations"] = activations(saved, report.inputs(), changes["assists"])
            flow_log["beat_replay"] = beat_replay(saved, report, changes["assists"], flow_log["activations"])
    # A picture of the level that goes into the game, drawn with the game's own sprites and colours: for a full
    # copy (the source levels' objects) and for a decorated level. Only on a machine that has the game installed.
    look = None
    if export is not None:
        print("PROGRESS 1/1 drawing the picture", flush=True)
        from gdmaker.look import game_look
        try:
            look = "look.png" if game_look(export, out / "look.png", scale=0.5) else None
        except Exception as e:  # noqa: BLE001 - the picture is an extra; the level is already written
            print(f"look.png was not drawn: {type(e).__name__}: {e}", flush=True)
        if decoration is not None:
            decoration["look"] = look
    # Which real levels the level is built from (copy mode): for the report and the web tab's credits.
    credit = None
    if placement == "copy":
        from gdmaker.data.source import SourceLevels
        from gdmaker.generate.credits import credits
        src = gen.sources or SourceLevels(ROOT, cfg["cube"]["copy"].get("dataset", "s1"))
        # names need the raw dataset and its offsets file; without them the levels are listed by ID
        credit = credits(gen.copy_log, gen.ship_log, src.info if src.offsets_file.is_file() and src.raw.is_dir() else None)
        print(f"sources: {len(credit['pieces'])} pieces from {len(credit['levels'])} rated levels", flush=True)
    if export is not None:
        write_gdlvl(level, out / f"{slug}_rectangles.gdlvl", name=f"{gd_name} rect"[:40], song=SongRef(custom_id=song_id))
    trace = sim.replay(level, report.inputs(), extra_ticks=0 if report.verdict == "pass" else 480)
    render_level(level, out / "preview.png", trace, scale=0.25, row_width_px=2000,
                 title=f"{gd_name}: {'PLAYABLE' if playable else 'NOT PLAYABLE'} ({cfg['band']}, simulator)"
                       + (f" | {sync.summary()}" if sync else ""))
    rep = {
        "name": gd_name, "seed": args.seed, "playable": playable, "playable_parts": playable_note, "synced": bool(sync and sync.synced),
        "validation": json.loads(report.to_json()), "sync": sync.__dict__ if sync else None,
        "music": {"duration": tl.duration, "tempo_bpm": tl.tempo_bpm, "beats": len(tl.beats),
                  "beat_offset_ms": tl.beat_offset_ms, "drops": tl.drops, "source": tl.source},
        "plan": [p.__dict__ for p in plan],
        "plan_used": [p.__dict__ for p in getattr(gen, "plan_used", plan)],
        "longest_empty_stretches_s": metrics.empty_stretches(level),
        "empty_stretches_on_path_s": metrics.empty_stretches(level, top=None, trace=trace),
        "segments": [{"mode": s.plan.mode, "t0": s.plan.t0, "t1": s.plan.t1, "cluster": s.plan.cluster,
                      "templates": [q.template for q in s.placed],
                      "patterns": [q.pid for q in s.placed],
                      "kinds": [q.kind for q in s.placed],
                      "filled": sum(1 for q in s.placed if q.kind == "fill"),
                      "targets_s": [round(q.beat_t, 3) for q in s.placed], "repairs": s.repairs,
                      "segment_playable": s.report.playable if s.report else None} for s in segs],
        "segments_playable_before_repair": [bool(b) for b in gen.first_pass],
        "library": getattr(gen, "library_path", None),
        "terrain": getattr(gen, "terrain_log", None),
        "copy": getattr(gen, "copy_log", None),
        "ship_copy": getattr(gen, "ship_log", None),
        "copy_index": getattr(gen, "index_path", None),
        "trajectory": getattr(gen, "trajectory_log", None),
        "trajectory_whole_level_repairs": getattr(gen, "whole_level_repairs", None),
        "design": ({str(k): v for k, v in sorted(gen.design_log.items())} if hasattr(gen, "design_log") else None),
        "flow": flow_log,
        "export": None if export_check is None else dict(getattr(gen, "export_log", {}), check=export_check),
        "decoration": decoration,
        "look": look,
        "credits": credit,
        "options": cfg.get("options"),
        "song": {"custom_song_id": song_id, "install": f'scripts\\install_song.py "{args.audio}" --id {song_id}'},
        "seconds": round(time.perf_counter() - t0, 1),
    }
    (out / "report.json").write_text(json.dumps(rep, indent=1, default=str), encoding="utf-8")
    write_manifest(out, "generate_level", config=cfg, seed=args.seed,
                   inputs=[p for p in (args.audio, result) if p is not None],
                   extra={"sonora_schema": tl.source["schema"], "sonora_engine": tl.source["engine"],
                          "level_sha256": hashlib.sha256(level.to_text().encode()).hexdigest()})
    code = exit_code(placement, playable, rep["synced"])
    if code == 0 and not rep["synced"]:
        print("note: strict sync missed; for a design-first level that is a report, not a failure (D-025)", flush=True)
    print(f"done in {rep['seconds']} s -> {out}")
    return code


if __name__ == "__main__":
    sys.exit(main())
