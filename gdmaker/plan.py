"""Gameplay planner: music timeline -> a plan of sections (when, which mode, how dense).

Rules (baseline, easy band; design input from sonora's Resonance Run generator, docs/MUSIC_INTEGRATION.md §7):
- section boundaries come from sonora's sections, snapped to the nearest downbeat; sections shorter than
  ``min_section_s`` are merged into the previous one;
- the first and last sections (intro, outro) are cube; the middle sections alternate ship / cube, starting with
  ship, so the music's structure is visible as mode changes (easy levels: median 5 mode changes, RESEARCH §2.11);
- density comes from the section's intensity (sonora loudness): every 4th beat when quiet, every 2nd when loud;
- drops (loudness jumps at section starts) are marked so the generator can put an accent there;
- **build-ups** (playtest 2026-11-25): when a ship segment opens with a build-up, the ship starts at the drop,
  not at sonora's section boundary (``refine_drops``).
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from gdmaker.music import MusicTimeline


@dataclass
class PlanSegment:
    t0: float
    t1: float
    mode: str               # "cube" or "ship"
    stride: int             # beats between required taps (cube) or pillars (ship)
    intensity: float        # 0-1, mean loudness over the segment
    label: str | None
    drop_at_start: bool
    cluster: str | None = None    # sonora repetition label of the segment's first section


def _snap(t: float, grid: np.ndarray) -> float:
    return float(grid[np.argmin(np.abs(grid - t))]) if len(grid) else t


def make_plan(tl: MusicTimeline, cfg: dict) -> list[PlanSegment]:
    bounds = [0.0] + [_snap(s.start, tl.downbeats) for s in tl.sections[1:]] + [tl.duration]
    labels = [s.label for s in tl.sections]
    clusters = [s.cluster for s in tl.sections]
    merged: list[list] = []
    for (a, b), lab, cl in zip(zip(bounds, bounds[1:]), labels, clusters):
        if merged and (b - a < cfg["min_section_s"] or a <= merged[-1][0]):
            merged[-1][1] = b
        else:
            merged.append([a, b, lab, cl])
    if len(merged) > 1 and merged[-1][1] - merged[-1][0] < cfg["min_section_s"]:
        merged[-2][1] = merged[-1][1]
        merged.pop()

    plan = []
    middle = 0
    for i, (a, b, lab, cl) in enumerate(merged):
        inten = float(np.mean([tl.intensity(t) for t in np.arange(a, b, 0.25)])) if b > a else 0.0
        if i == 0 or i == len(merged) - 1:
            mode = "cube"
        else:
            # every 2nd middle section by default; "mode_every" 3 = fewer, set by the user's options
            mode = "ship" if middle % int(cfg.get("mode_every", 2)) == 0 else "cube"
            middle += 1
        if mode == "cube":
            stride = _stride(inten, cfg["cube"]["stride_by_intensity"])
        else:
            stride = cfg["ship"]["pillar_stride_beats"]
        drop = any(abs(d - a) < 0.6 for d in tl.drops)
        plan.append(PlanSegment(a, b, mode, stride, round(inten, 3), lab, drop, cl))
    return refine_drops(plan, tl, cfg)


def refine_drops(plan: list[PlanSegment], tl: MusicTimeline, cfg: dict) -> list[PlanSegment]:
    """Move the start of ship segments that open with a build-up to the drop; the build-up stays cube.

    A segment "opens with a build-up" when its first second is clearly quieter than its plateau (75th
    percentile of loudness). The drop is where loudness first reaches the plateau, minus half of sonora's
    loudness window (the curve is timed at the window end), snapped to a downbeat. [VERIFIED on RAIZHELL
    2026-11-25: flags only the first ship (0:16 -> about 0:24); the developer heard the drop later than 0:16]
    """
    r = cfg.get("drop_refine")
    if not r:
        return plan
    out = list(plan)
    for i in range(1, len(out)):
        p = out[i]
        if p.mode != "ship" or out[i - 1].mode != "cube":
            continue
        ts = np.arange(p.t0, p.t1, 0.1)
        v = np.array([tl.intensity(t) for t in ts])
        plateau, start = float(np.percentile(v, 75)), float(np.mean(v[:10]))
        if start >= plateau - r["build_margin"]:
            continue
        reach = float(ts[int(np.argmax(v >= plateau - r["plateau_margin"]))])
        drop = _snap(reach - r["loudness_window_s"] / 2.0, tl.downbeats)
        if not (p.t0 + 2.0 <= drop <= p.t1 - cfg["min_section_s"]):
            continue
        prev = out[i - 1]
        out[i - 1] = PlanSegment(prev.t0, drop, prev.mode, prev.stride, prev.intensity, prev.label, prev.drop_at_start,
                                 prev.cluster)
        out[i] = PlanSegment(drop, p.t1, p.mode, p.stride, p.intensity, p.label, True, p.cluster)
    return out


def _stride(intensity: float, table: list) -> int:
    stride = table[0][1]
    for thr, s in table:
        if intensity >= thr:
            stride = s
    return stride
