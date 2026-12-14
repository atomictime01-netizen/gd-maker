r"""Slice 0 of the trajectory generator (docs/TRAJECTORY_PLAN.md §7): a 20 s cube stretch on the synthetic
128 BPM track, built once (no repair), then judged against the bars fixed in the plan before this ran.

    .venv\Scripts\python.exe scripts\traj_slice0.py [--seed 0] [--seconds 20]

Music: the synthetic track's sonora result in tests/fixtures (no audio needed). Hits: every beat after the lead-in;
the composer keeps the ones a rest-to-rest motif can serve (about every second beat at 128 BPM).

Outputs in artifacts\trajectory\slice0_s<seed>\ (git-ignored): slice0.gdlvl, preview.png, report.json.

Bars (pre-registered in docs/TRAJECTORY_PLAN.md before the first run):
    S0-1 validate(band="sm") passes on the first build
    S0-2 every required tap on its hit, median |offset| <= 25 ms (gdmaker.sync)
    S0-3 composed windows within 5 ms of their calibrated widths
    S0-4 >= 100 gameplay objects per 100 blocks (gdmaker.data.chunks.cube_profile, as m5_eval measures)
    S0-5 composing + validating the stretch <= 60 s
"""
from __future__ import annotations

import argparse
import json
import random
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from gdmaker import sim  # noqa: E402
from gdmaker.data.chunks import cube_profile  # noqa: E402
from gdmaker.data.extract import gameplay_record  # noqa: E402
from gdmaker.export import SongRef, write_gdlvl  # noqa: E402
from gdmaker.generate.trajectory.compose import compose  # noqa: E402
from gdmaker.ir.model import LevelIR, default_header_extra, new_level_settings  # noqa: E402
from gdmaker.music import build_timeline  # noqa: E402
from gdmaker.render import render_level  # noqa: E402
from gdmaker.sync import measure  # noqa: E402
from gdmaker.timemap import TimeMap  # noqa: E402
from gdmaker.validate import validate  # noqa: E402

FIXTURE = ROOT / "tests" / "fixtures" / "sonora" / "synthetic_128_deep.json"


def build(seconds: float, seed: int, cfg: dict):
    tl = build_timeline(FIXTURE, None).clipped(seconds)
    tmap = TimeMap.constant(cfg["speed"])
    hits = [float(b) for b in tl.beats if cfg["lead_in_s"] <= b <= seconds - 1.5]
    comp = compose(hits, tmap, 0.0, tmap.x_of_t(seconds), cfg, random.Random(seed))
    level = LevelIR(settings=new_level_settings(start_speed=cfg["speed"]), objects=comp.course.objects(),
                    header_extra=default_header_extra())
    return tl, tmap, hits, comp, level


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--seconds", type=float, default=20.0)
    ap.add_argument("--config", type=Path, default=ROOT / "configs" / "generate_trajectory_v1.json")
    args = ap.parse_args()
    if not sim.engine_available("cpp"):
        raise SystemExit("the C++ simulator core does not load: run scripts\\build_simcore.ps1")
    cfg = json.loads(args.config.read_text(encoding="utf-8"))
    out = ROOT / "artifacts" / "trajectory" / f"slice0_s{args.seed}"
    out.mkdir(parents=True, exist_ok=True)

    t0 = time.perf_counter()
    tl, tmap, hits, comp, level = build(args.seconds, args.seed, cfg)
    t_compose = time.perf_counter() - t0
    print(f"composed {len(comp.placed)} motifs for {len(hits)} beats ({len(comp.dropped)} beats left free), "
          f"{len(level.objects)} objects in {t_compose:.1f} s")
    print("motifs:", " ".join(f"{p.motif.name}@{p.hit_t:.2f}({p.row_in}->{p.row_out})" for p in comp.placed))

    t1 = time.perf_counter()
    rep = validate(level, band=cfg["band"], expected_route=[("cube", False, cfg["speed"])], time_limit=900)
    t_validate = time.perf_counter() - t1
    print("validation:", rep.summary(), f"({t_validate:.1f} s)")
    sync = measure(level, rep.inputs(), tl, comp.targets()) if rep.verdict == "pass" else None
    if sync:
        print("sync:", sync.summary())

    # composed window vs calibrated window, per placed motif (matched by its hit)
    diffs = []
    if sync:
        by_beat = {round(tp["beat"], 3): tp for tp in sync.taps}
        for p in comp.placed:
            tp = by_beat.get(round(p.hit_t, 3))
            if tp is not None:
                diffs.append({"motif": p.motif.name, "t": round(p.hit_t, 3), "calibrated_ms": round(p.cal.window_ms),
                              "composed_ms": tp["window_ms"], "diff_ms": round(tp["window_ms"] - p.cal.window_ms, 1),
                              "offset_ms": tp["offset_ms"]})
    unmatched = len(comp.placed) - len(diffs)
    prof = cube_profile(gameplay_record(level))
    density = 100.0 * prof["objects"] / max(1, prof["blocks"])
    total_s = t_compose + t_validate

    max_diff = max((abs(d["diff_ms"]) for d in diffs), default=None)
    bars = {
        "S0-1 validate(sm) on first build": rep.playable,
        "S0-2 every tap on its hit, median |offset| <= 25 ms": bool(
            sync and sync.on_beat == sync.required_taps == len(comp.placed)
            and (sync.median_abs_offset_ms or 0.0) <= 25.0),
        "S0-3 composed windows within 5 ms of calibrated": bool(diffs) and unmatched == 0 and max_diff <= 5.0,
        "S0-4 >= 100 gameplay objects per 100 blocks": density >= 100.0,
        "S0-5 compose + validate <= 60 s": total_s <= 60.0,
    }
    for k, v in bars.items():
        print(f"  {'PASS' if v else 'FAIL'}  {k}")
    print(f"density {density:.1f} objects/100 blocks; rows {prof['rows']}; "
          f"window diffs max {max_diff} ms over {len(diffs)} taps ({unmatched} motifs without a matching tap)")

    write_gdlvl(level, out / "slice0.gdlvl", name=f"gdmaker traj slice0 s{args.seed}",
                song=SongRef(custom_id=cfg["song"]["custom_song_id"]))
    trace = sim.replay(level, rep.inputs(), extra_ticks=0 if rep.verdict == "pass" else 480)
    render_level(level, out / "preview.png", trace, scale=0.5, row_width_px=2400,
                 title=f"trajectory slice 0, seed {args.seed}: {rep.summary()}",
                 marks=[(p.press_x, p.motif.name) for p in comp.placed])
    report = {
        "seed": args.seed, "seconds": args.seconds, "config": cfg, "bars": bars,
        "validation": json.loads(rep.to_json()), "sync": sync.__dict__ if sync else None,
        "windows": diffs, "density_objects_per_100_blocks": round(density, 1), "rows": prof["rows"],
        "placed": [{"motif": p.motif.name, "t": round(p.hit_t, 3), "anchor": round(p.anchor, 1),
                    "rows": [p.row_in, p.row_out], "window_ms": round(p.cal.window_ms)} for p in comp.placed],
        "dropped_beats": [round(t, 3) for t in comp.dropped],
        "time_s": {"compose": round(t_compose, 2), "validate": round(t_validate, 2)},
    }
    (out / "report.json").write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    print(f"wrote {out}")
    return 0 if all(bars.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
