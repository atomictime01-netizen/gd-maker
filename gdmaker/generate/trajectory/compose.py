"""Compose a cube stretch: one calibrated motif per musical hit, its window centre on the hit.

Left to right, for each hit time ``t`` the composer tries every motif of the vocabulary that can start at the current
row, places it at ``anchor = x(t) - press_dx`` (``calibrate.py``), and keeps the ones that fit:

- the floor before the anchor is at least ``min_floor_blocks`` wide (counted from where the previous motif's
  terrain ends), so there is always a place to stand between two motifs;
- its earliest working press comes after the previous motif's latest landing plus ``rest_margin_units``: the
  player is standing when the window opens, which is what makes the calibrated window valid here;
- its window width is inside ``window_ms`` (at least the band's limit with room to spare, and not so wide that the
  press stops being a beat);
- it ends before the stretch does.

Among those, one is drawn (seeded) with weights: the configured weight of the motif, times a height factor that
climbs off the ground early and keeps the player on rows ``rows_band`` (2-5 by default). The ground is then mainly
seen as the spike beds of the pits (developer note, 2026-12-15: density from elevation, not from scenery), times a
variety factor against repeating the last motif. A hit where nothing fits is left without an obstacle (reported
as dropped). Consecutive hits closer than about 0.75 s at 1x cannot both get a rest-to-rest motif; chains for those
are slice 1 (docs/TRAJECTORY_PLAN.md).

Deterministic for (hits, config, seed).
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field

from gdmaker.generate.templates import GRID
from gdmaker.generate.trajectory.calibrate import Calibration, calibrate_for
from gdmaker.generate.trajectory.motifs import VOCABULARY, Motif
from gdmaker.generate.trajectory.terrain import Course, Floor
from gdmaker.timemap import TimeMap


@dataclass
class PlacedMotif:
    motif: Motif
    cal: Calibration
    hit_t: float
    anchor: float
    row_in: int
    row_out: int

    @property
    def press_x(self) -> float:
        return self.anchor + self.cal.press_dx


@dataclass
class Composition:
    course: Course
    placed: list[PlacedMotif] = field(default_factory=list)
    dropped: list[float] = field(default_factory=list)

    def targets(self) -> list[float]:
        return [p.hit_t for p in self.placed]


def _height_factor(row: int, out: int, band: tuple[int, int], h: dict) -> float:
    lo, hi = band
    if out == 0 and row > 0:
        return h["to_ground"]
    if row < lo:
        return h["climb"] if out > row else (h["stay_low"] if out == row else h["to_ground"])
    if out > hi or out < lo:
        return h["leave_band"]
    return 1.0


def compose(hits: list[float], tmap: TimeMap, x_start: float, x_end: float, cfg: dict, rng: random.Random,
            row_start: int = 0, vocabulary: tuple[Motif, ...] = VOCABULARY) -> Composition:
    """Terrain for the stretch [x_start, x_end): the player enters standing at ``row_start`` at ``x_start``."""
    tc = cfg["trajectory"]
    speed = tmap.speed_at(0.0)
    min_floor = GRID * tc["min_floor_blocks"]
    w_lo, w_hi = tc["window_ms"]
    band = tuple(tc["rows_band"])
    weights = tc["motif_weights"]

    floors: list[Floor] = []
    top_spikes: list[tuple[float, int]] = []
    placed: list[PlacedMotif] = []
    dropped: list[float] = []
    row, floor_from, geom_x, busy_x = row_start, x_start, x_start, x_start

    for t in sorted(hits):
        x_hit = tmap.x_of_t(t)
        options = []
        for m in vocabulary:
            if weights.get(m.name, 0.0) <= 0 or not m.fits_row(row, tc["max_row"]):
                continue
            cal = calibrate_for(m, row, speed)
            if not cal.ok or not w_lo <= cal.window_ms <= w_hi:
                continue
            anchor = x_hit - cal.press_dx
            if anchor < geom_x + min_floor:
                continue
            if anchor + cal.early_dx < busy_x + tc["rest_margin_units"]:
                continue
            if anchor + max(m.exit_dx, cal.late_land_dx) + min_floor > x_end:
                continue
            w = weights[m.name] * _height_factor(row, row + m.dh, band, tc["height"])
            recent = [p.motif.name for p in placed[-2:]]
            if recent and recent[-1] == m.name:
                w *= tc["repeat_factor"] ** (2 if recent.count(m.name) == 2 else 1)
            options.append((w, m, cal, anchor))
        if not options:
            dropped.append(t)
            continue
        _, m, cal, anchor = rng.choices(options, weights=[o[0] for o in options])[0]
        if m.ends_floor:
            floors.append(Floor(floor_from, anchor, row))
            floor_from = anchor + m.exit_dx
            geom_x = floor_from
        else:
            top_spikes += [(anchor + GRID / 2 + GRID * k, row) for k in range(m.top)]
            geom_x = anchor + m.exit_dx
        placed.append(PlacedMotif(m, cal, t, anchor, row, row + m.dh))
        row += m.dh
        busy_x = anchor + cal.late_land_dx
    floors.append(Floor(floor_from, x_end, row))
    course = Course(floors, top_spikes)
    problems = course.check()
    if problems:
        raise AssertionError(f"composer made bad terrain: {problems}")
    return Composition(course, placed, dropped)
