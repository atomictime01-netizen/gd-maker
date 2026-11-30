"""Music sync of a validated level: do the required inputs line up with the beats?

For every required tap on the validator's path (gdmaker.playability.timing_windows, widest-range method):
- its **timing window** in song time (level time = song time, kA13 = 0);
- its **musical target**: the hit the generator aimed that obstacle at (a beat, or an offbeat accent since
  musicality v2), or, when no targets are given, the nearest beat;
- **on_beat** ("on the music"): the target lies inside the window, i.e. a player pressing exactly on the hit
  survives;
- **offset**: window centre minus target, in ms (how far the most comfortable press is from the hit).

The M3 exit tolerance [ASSUMPTION, stated here and in docs/ROADMAP.md]: every required tap is on_beat, and the
median |offset| is at most 50 ms. A level only counts as synced if both hold.
Audio start alignment between GD's MP3 player and FFmpeg is still unverified (ROADMAP R11); this metric is
in level/song time as decoded by FFmpeg.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from gdmaker import metrics, playability
from gdmaker.ir.model import LevelIR
from gdmaker.music import MusicTimeline

TOLERANCE_MS = 50.0


@dataclass
class SyncReport:
    required_taps: int
    on_beat: int
    median_abs_offset_ms: float | None
    max_abs_offset_ms: float | None
    taps: list[dict]

    @property
    def share_on_beat(self) -> float:
        return self.on_beat / self.required_taps if self.required_taps else 1.0

    @property
    def synced(self) -> bool:
        return (self.on_beat == self.required_taps
                and (self.median_abs_offset_ms is None or self.median_abs_offset_ms <= TOLERANCE_MS))

    def summary(self) -> str:
        return (f"{self.on_beat}/{self.required_taps} required taps on their musical hit; median offset "
                f"{self.median_abs_offset_ms} ms, max {self.max_abs_offset_ms} ms -> "
                f"{'SYNCED' if self.synced else 'NOT SYNCED'} (tolerance {TOLERANCE_MS:.0f} ms)")


@dataclass
class AimedReport:
    """Copy mode (gdmaker.generate.copy): only some presses of a copied piece were aimed at a hit; the others
    are the real level's own. A target counts as hit when a required tap's comfortable timing window contains it
    (a player pressing exactly on the hit survives), the same test as ``on_beat`` above."""
    targets: int
    hit: int
    missed: list[float]

    @property
    def synced(self) -> bool:
        return self.hit == self.targets

    def summary(self) -> str:
        return (f"{self.hit}/{self.targets} aimed presses on their musical hit -> "
                f"{'SYNCED' if self.synced else 'NOT SYNCED'}")


def tap_windows(level: LevelIR, inputs: list[bool]) -> list[tuple[float, float]]:
    """(earliest, latest) song time of every required tap, along a comfortable path (as the timing check)."""
    res = playability.comfortable(level, inputs)
    presses = res[1].required() if res is not None else playability.timing_windows(level, inputs).required(metrics.TAP_MODES)
    return [((p.start_tick - p.early_ticks) / 240.0, (p.start_tick + p.late_ticks + 1) / 240.0) for p in presses]


def measure_aimed(level: LevelIR, inputs: list[bool], targets: list[float]) -> AimedReport:
    wins = sorted(tap_windows(level, inputs))
    missed = [t for t in targets if not any(lo <= t <= hi for lo, hi in wins)]
    return AimedReport(len(targets), len(targets) - len(missed), [round(t, 3) for t in missed])


def measure(level: LevelIR, inputs: list[bool], tl: MusicTimeline,
            targets: list[float] | None = None) -> SyncReport:
    """``targets``: the music times the generator aimed its press obstacles at (default: the beats)."""
    events = np.sort(np.asarray(targets if targets else tl.beats, float))
    rep = playability.timing_windows(level, inputs)
    taps = []
    for p in rep.required(metrics.TAP_MODES):
        lo = (p.start_tick - p.early_ticks) / 240.0
        hi = (p.start_tick + p.late_ticks + 1) / 240.0
        centre = (lo + hi) / 2.0
        beat = float(events[np.argmin(np.abs(events - centre))]) if len(events) else centre
        taps.append({"t_window": [round(lo, 3), round(hi, 3)], "beat": round(beat, 3), "mode": p.mode,
                     "on_beat": lo <= beat <= hi, "offset_ms": round((centre - beat) * 1000.0, 1),
                     "window_ms": round(p.window_ms)})
    offs = [abs(t["offset_ms"]) for t in taps]
    return SyncReport(
        required_taps=len(taps), on_beat=sum(t["on_beat"] for t in taps),
        median_abs_offset_ms=round(float(np.median(offs)), 1) if offs else None,
        max_abs_offset_ms=round(max(offs), 1) if offs else None, taps=taps)
