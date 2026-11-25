r"""Blind audio-sync check: self-playing pad levels at five known timing offsets (ROADMAP risk R11).

Why: the M3 playtest showed that sparse levels don't let a player judge whether jumps are on the beat, and we
still don't know whether GD starts the song at the same moment as our FFmpeg decode. This level needs no skill:
a yellow pad on every 2nd beat of the synthetic 128 BPM track (a kick drum on every beat), so the cube launches
by itself. The player only watches and listens: does each launch hit a kick?

Five copies shift every pad by a different offset (OFFSETS_MS: negative = the launch comes earlier than the
beat, positive = later). They get neutral labels A-E in a shuffled order, and the key is written to
artifacts\m3_sync\key.json, so the developer can choose the most in-time one without bias. If GD's audio is
offset, the chosen copy tells us by how much.

The launch point comes from the pad's calibration in the simulator (gdmaker.generate.templates, "pad_over"
event_dx). Every copy is checked by replaying it with no input at all: it must reach the end.

Usage:
    .venv\Scripts\python.exe scripts\make_sync_check.py
        -> synthetic track, song ID 1600004, artifacts\m3_sync\sync_A.gdlvl ... sync_E.gdlvl
    .venv\Scripts\python.exe scripts\make_sync_check.py --audio "<song>" --song-id 1600001 --name raizhell
        -> any song: pads on every 2nd *detected* beat (sonora + supplementary refinement, gdmaker.music),
           artifacts\m3_sync\raizhell\sync_A.gdlvl ...  (install the song with install_song.py first)
"""
from __future__ import annotations

import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from gdmaker import sim  # noqa: E402
from gdmaker.export import SongRef, write_gdlvl  # noqa: E402
from gdmaker.generate.templates import calibrate, obj  # noqa: E402
from gdmaker.ir import taxonomy  # noqa: E402
from gdmaker.ir.model import LevelIR, default_header_extra, new_level_settings  # noqa: E402
from gdmaker.manifest import write_manifest  # noqa: E402
from gdmaker.render import render_level  # noqa: E402

OFFSETS_MS = [-60, -30, 0, 30, 60]
SONG_ID = 1600004
TRUTH = ROOT / "tests" / "fixtures" / "sonora" / "synthetic_128_truth.json"
OUT = ROOT / "artifacts" / "m3_sync"


def beats_from_truth() -> list[float]:
    """Ground-truth beat times of the synthetic track (we rendered it, so they are exact)."""
    t = json.loads(TRUTH.read_text(encoding="utf-8"))
    first, period = float(t["first_beat_s"]), float(t["beat_period_s"])
    n = int((float(t["duration_s"]) - first) / period) + 1
    return [first + k * period for k in range(n)]


def build(offset_ms: float, beats: list[float], phase: int = 0) -> LevelIR:
    v = taxonomy.UNITS_PER_SECOND["1x"]
    launch_dx = calibrate("pad_over", "1x").event_dx    # pad launches the cube this far from the pad's x
    objects = []
    end = beats[-1] - 1.0
    for k, b in enumerate(beats):
        if (k - phase) % 2 or b < 1.5 or b > end:        # every 2nd beat (on the downbeats' phase), after a run-up
            continue
        launch_x = v * (b + offset_ms / 1000.0)
        objects.append(obj("yellow_pad", launch_x - launch_dx, 0))
    return LevelIR(settings=new_level_settings(), objects=objects, header_extra=default_header_extra())


def main() -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--audio", type=Path, default=None, help="any song; default: the synthetic 128 BPM track")
    ap.add_argument("--song-id", type=int, default=SONG_ID)
    ap.add_argument("--name", default=None, help="sub-folder name under artifacts\m3_sync")
    args = ap.parse_args()
    out = OUT / args.name if args.name else OUT
    if args.audio is None:
        beats, phase, title = beats_from_truth(), 0, "sync"
    else:
        from gdmaker.music import build_timeline
        from gdmaker.music.runner import sonora_analysis
        tl = build_timeline(sonora_analysis(args.audio), args.audio.resolve())
        beats = [float(b) for b in tl.beats]
        first_down = float(tl.downbeats[0]) if len(tl.downbeats) else beats[0]
        phase = beats.index(min(beats, key=lambda b: abs(b - first_down)))
        title = f"sync {args.name or args.audio.stem}"[:30]
        print(f"{args.audio.name}: {len(beats)} beats, {tl.tempo_bpm} BPM, downbeat phase {phase}")
    out.mkdir(parents=True, exist_ok=True)
    labels = list("ABCDE")
    order = OFFSETS_MS[:]
    random.Random(20261123).shuffle(order)
    key = {}
    for label, off in zip(labels, order):
        level = build(off, beats, phase)
        # It must play itself: survive to the end with NO input at all. A replay proves that directly; a path
        # search is not needed (and on a 2-minute pad level it can hit its time limit).
        n_ticks = int((level.length_x + 300) / taxonomy.UNITS_PER_SECOND["1x"] * 240)
        trace = sim.replay(level, [False] * n_ticks)
        assert not trace.dead and trace.end.x > level.length_x, f"dies with no input at x={trace.death_x}"
        verdict = "plays itself: survives with no input"
        name = f"gdmaker {title} {label}"
        write_gdlvl(level, out / f"sync_{label}.gdlvl", name=name, song=SongRef(custom_id=args.song_id))
        render_level(level, out / f"sync_{label}.png", trace, scale=0.25, row_width_px=2000, title=name)
        key[label] = {"offset_ms": off, "pads": len(level.objects), "check": verdict}
        print(f"{name}: {len(level.objects)} pads, {verdict}")
    (out / "key.json").write_text(json.dumps(key, indent=1), encoding="utf-8")
    write_manifest(out, "make_sync_check", config={"offsets_ms": OFFSETS_MS, "song_id": args.song_id},
                   inputs=[args.audio.resolve()] if args.audio else None)
    print("key (don't show the developer before they choose):", out / "key.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
