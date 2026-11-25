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
from gdmaker.generate.baseline import Generator  # noqa: E402
from gdmaker.generate.templates import TEMPLATES  # noqa: E402
from gdmaker.manifest import sha256_file, write_manifest  # noqa: E402
from gdmaker.music import build_timeline  # noqa: E402
from gdmaker.music.runner import sonora_analysis  # noqa: E402
from gdmaker.plan import make_plan  # noqa: E402
from gdmaker.render import render_level  # noqa: E402
from gdmaker.sync import measure  # noqa: E402
from gdmaker.validate import validate  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("audio", type=Path)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--name", default=None)
    ap.add_argument("--config", type=Path, default=ROOT / "configs" / "generate_easy.json")
    ap.add_argument("--sonora", type=Path, default=ROOT.parent / "sonora")
    ap.add_argument("--song-id", type=int, default=None, help="custom song ID (k45); default from the config")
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
    cfg = json.loads(args.config.read_text(encoding="utf-8"))
    name = args.name or re.sub(r"\s+", " ", args.audio.stem.split(" - ")[0]).strip()[:40]
    slug = re.sub(r"[^A-Za-z0-9]+", "_", name).strip("_").lower() or "song"
    out = ROOT / "artifacts" / "generated" / f"{slug}_s{args.seed}"
    out.mkdir(parents=True, exist_ok=True)

    result = sonora_analysis(args.audio, args.sonora)
    tl = build_timeline(result, args.audio)
    print(f"music: {tl.duration:.1f} s, {tl.tempo_bpm} BPM, {len(tl.beats)} beats, {len(tl.sections)} sections, "
          f"drops {[round(d, 1) for d in tl.drops]}", flush=True)
    plan = make_plan(tl, cfg)
    print("plan:", " | ".join(f"{p.mode} {p.t0:.0f}-{p.t1:.0f}s/{p.stride}" for p in plan), flush=True)

    gen = Generator(tl, cfg, seed=args.seed)
    level, segs = gen.build(plan)
    route = gen.expected_route(plan)
    report = validate(level, band=cfg["band"], expected_route=route, time_limit=900)
    print("validation:", report.summary(), flush=True)
    targets = [q.beat_t for s in segs for q in s.placed if TEMPLATES[q.template].presses > 0]
    sync = measure(level, report.inputs(), tl, targets) if report.verdict == "pass" else None
    if sync:
        print("sync:", sync.summary(), flush=True)
    print("longest empty stretches (s, ending at s):", metrics.empty_stretches(level), flush=True)

    song_id = args.song_id or cfg["song"]["custom_song_id"]
    gd_name = f"gdmaker {name}"[:40]
    write_gdlvl(level, out / f"{slug}.gdlvl", name=gd_name, song=SongRef(custom_id=song_id))
    trace = sim.replay(level, report.inputs(), extra_ticks=0 if report.verdict == "pass" else 480)
    render_level(level, out / "preview.png", trace, scale=0.25, row_width_px=2000,
                 title=f"{gd_name}: {report.summary()}" + (f" | {sync.summary()}" if sync else ""))
    rep = {
        "name": gd_name, "seed": args.seed, "playable": report.playable, "synced": bool(sync and sync.synced),
        "validation": json.loads(report.to_json()), "sync": sync.__dict__ if sync else None,
        "music": {"duration": tl.duration, "tempo_bpm": tl.tempo_bpm, "beats": len(tl.beats),
                  "beat_offset_ms": tl.beat_offset_ms, "drops": tl.drops, "source": tl.source},
        "plan": [p.__dict__ for p in plan],
        "longest_empty_stretches_s": metrics.empty_stretches(level),
        "segments": [{"mode": s.plan.mode, "t0": s.plan.t0, "t1": s.plan.t1, "cluster": s.plan.cluster,
                      "templates": [q.template for q in s.placed],
                      "filled": sum(1 for q in s.placed if q.kind == "fill"),
                      "targets_s": [round(q.beat_t, 3) for q in s.placed], "repairs": s.repairs,
                      "segment_playable": s.report.playable if s.report else None} for s in segs],
        "song": {"custom_song_id": song_id, "install": f'scripts\\install_song.py "{args.audio}" --id {song_id}'},
        "seconds": round(time.perf_counter() - t0, 1),
    }
    (out / "report.json").write_text(json.dumps(rep, indent=1, default=str), encoding="utf-8")
    write_manifest(out, "generate_level", config=cfg, seed=args.seed, inputs=[args.audio, result],
                   extra={"sonora_schema": tl.source["schema"], "sonora_engine": tl.source["engine"],
                          "level_sha256": hashlib.sha256(level.to_text().encode()).hexdigest()})
    print(f"done in {rep['seconds']} s -> {out}")
    return 0 if report.playable and rep["synced"] else 1


if __name__ == "__main__":
    sys.exit(main())
