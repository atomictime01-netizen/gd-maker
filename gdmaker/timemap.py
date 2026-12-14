"""Song time <-> level x, for generators that place things on musical hits.

The level starts at song time 0 (kA13 = 0), so the player's x at song time t is the distance covered at the
speed in force. With one speed that is ``x = v * t`` (the baseline's ``Generator.x``). With speed portals it is
piecewise linear; ``TimeMap`` holds the pieces so every generator can share one exact mapping.

Used by the trajectory generator (docs/TRAJECTORY_PLAN.md). Slice 0 builds single-speed maps only; multi-speed
maps are allowed by the structure but nothing builds them yet. Before they are used, a test must replay a level
with speed portals in the simulator and compare its x(t) with this map (the portal's trigger point is
[ASSUMPTION] about half a block before its centre; calibrate it then).

Speeds: ``taxonomy.UNITS_PER_SECOND`` (1x = 311.58 units/s). [VERIFIED 2026-12-15: the simulator moves the
cube 1.298 units per 1/240 s tick at 1x, i.e. 311.6 units/s; scratch probe of a jump on flat ground]
"""
from __future__ import annotations

import bisect
from dataclasses import dataclass

from gdmaker.ir import taxonomy


@dataclass(frozen=True)
class SpeedSpan:
    t0: float
    x0: float
    speed: str
    ups: float          # units per second at this speed


class TimeMap:
    """Piecewise-linear mapping between song time (s) and level x (units)."""

    def __init__(self, changes: list[tuple[float, str]]):
        """``changes``: (song time, speed name) pairs, the first at t = 0, sorted by time."""
        if not changes or changes[0][0] != 0.0:
            raise ValueError("a TimeMap starts with a speed at t = 0")
        spans: list[SpeedSpan] = []
        x = 0.0
        for k, (t, sp) in enumerate(changes):
            if k:
                prev = spans[-1]
                if t <= prev.t0:
                    raise ValueError("speed changes must be in increasing time")
                x = prev.x0 + (t - prev.t0) * prev.ups
            spans.append(SpeedSpan(float(t), x, sp, taxonomy.UNITS_PER_SECOND[sp]))
        self.spans = spans
        self._t = [s.t0 for s in spans]
        self._x = [s.x0 for s in spans]

    @classmethod
    def constant(cls, speed: str) -> "TimeMap":
        return cls([(0.0, speed)])

    def _span_t(self, t: float) -> SpeedSpan:
        return self.spans[max(0, bisect.bisect_right(self._t, t) - 1)]

    def x_of_t(self, t: float) -> float:
        s = self._span_t(t)
        return s.x0 + (t - s.t0) * s.ups

    def t_of_x(self, x: float) -> float:
        s = self.spans[max(0, bisect.bisect_right(self._x, x) - 1)]
        return s.t0 + (x - s.x0) / s.ups

    def speed_at(self, t: float) -> str:
        return self._span_t(t).speed

    def ups_at(self, t: float) -> float:
        return self._span_t(t).ups
