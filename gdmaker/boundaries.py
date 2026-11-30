"""Human-playability boundaries: limits a generated level must respect for a difficulty band.

The limits live in ``configs/playability_<band>.json`` and come from measuring real rated levels of that band
(scripts/m2_playability_study.py, docs/RESEARCH.md). Two kinds of check:

- **structural** (fast, no simulation): longest hazard run a plain jump must clear (per speed), mode changes,
  allowed speeds and modes;
- **timing** (needs a passing input sequence from the simulator): every required tap must have a window of at
  least ``min_tap_window_ms``. This is the check that would have caught the first M1 test level (a 12 ms input).

A level that passes the simulator but breaks these limits is "simulator-passable", not "playable".
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from gdmaker import metrics
from gdmaker.ir.model import LevelIR
from gdmaker.ir.taxonomy import REPO_ROOT


@dataclass(frozen=True)
class Violation:
    rule: str
    message: str
    x: float | None = None

    def __str__(self) -> str:
        where = f" at x={self.x:.0f} (col {(self.x - 15) / 30:.1f})" if self.x is not None else ""
        return f"{self.rule}{where}: {self.message}"


def load(band: str = "easy", path: Path | None = None) -> dict:
    path = path or REPO_ROOT / "configs" / f"playability_{band}.json"
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if data.get("schema") != "gdmaker.playability/1":
        raise ValueError(f"{path}: unknown schema {data.get('schema')!r}")
    return data


def check_structure(level: LevelIR, limits: dict, trace=None) -> list[Violation]:
    """``trace``: the simulator's replay of a passing path (gdmaker.sim.Trace), or None.

    The hazard-run limit ("at most N hazards in a row for a plain jump") is only applied without a passing path.
    With one, it has nothing left to say: a row longer than a plain jump can clear was crossed with help
    (a platform over a spike pit, a pad, an orb), and whether a jump that is possible is also fair is what the
    timing check measures (D-017). Counting such rows cost a real 38 s stretch of Pixelland c3 seven attempts,
    all on spike pits under platforms; the game's own Stereo Madness trips the rule too (M5_REDESIGN §16)."""
    lim = limits["structure"]
    out: list[Violation] = []
    # Pad- and orb-assisted runs have no structural limit: whether they are fair depends on the exact pad/orb
    # placement, which only the timing check (simulator) can judge.
    runs = [] if trace is not None and getattr(trace, "points", None) else metrics.hazard_runs(level)
    for r in runs:
        max_n = lim["cube_max_unassisted_run_count"].get(r.speed)
        if r.mode == "cube" and r.assist is None and max_n is not None and r.count > max_n:
            out.append(Violation("cube-run", f"{r.count} hazards in a row need a plain jump at {r.speed} "
                                 f"(limit {max_n})", r.x0))
    s = metrics.summary(level)
    if s["mode_changes"] > lim["max_mode_changes"]:
        out.append(Violation("mode-changes", f"{s['mode_changes']} mode changes (limit {lim['max_mode_changes']})"))
    bad_speeds = sorted(set(s["speeds"]) - set(lim["allowed_speeds"]))
    if bad_speeds:
        out.append(Violation("speed", f"speeds {bad_speeds} not allowed (allowed {lim['allowed_speeds']})"))
    for key, name in (("max_orbs_pads_per_s", "orbs_pads_per_s"), ("max_portals_per_s", "portals_per_s")):
        if key in lim and s[name] > lim[key]:
            out.append(Violation("density", f"{name} = {s[name]} (limit {lim[key]})"))
    bad_modes = sorted(m for m, share in s["mode_share"].items() if share > 0 and m not in lim["allowed_modes"])
    if bad_modes:
        out.append(Violation("mode", f"modes {bad_modes} not allowed (allowed {lim['allowed_modes']})"))
    return out


def check_flying(level: LevelIR, limits: dict) -> list[Violation]:
    """Ship/UFO/wave sections: the tightest squeeze must be at least the band's minimum gap (in blocks).

    Per-press timing windows can't judge flying modes (single presses there look optional), and a coarse
    input-grid search was tried and rejected (holding lets the player act at physics-timed moments; see
    docs/RESEARCH.md §2.11). So flying modes are judged structurally, against what real levels of the band do.
    """
    mins = limits["structure"].get("flying_min_gap_blocks", {})
    out = []
    for g in metrics.flying_gaps(level):
        need = mins.get(g.mode)
        if need is not None and g.blocks < need - 1e-6:
            out.append(Violation("flying-gap", f"{g.mode} section narrows to {g.blocks:.2f} blocks "
                                 f"(limit {need})", g.at_x))
    return out


def check_timing(level: LevelIR, inputs: list[bool], limits: dict) -> list[Violation]:
    """Every required tap must tolerate the band's timing error.

    Since 2026-11-26 the windows are measured along a comfortable re-timing of the search's path
    (playability.comfortable), not along the path as found: measured the old way, the game's own Stereo Madness
    failed with 17 ms taps on a staircase where players just hold the button (RESEARCH 2.24, D-017). UFO taps
    are still measured the old way, and so is everything when the re-timing finds no way through.
    """
    from gdmaker import playability
    lim = limits["timing"]
    res = playability.comfortable(level, inputs)
    if res is None:
        presses = playability.timing_windows(level, inputs).required(metrics.TAP_MODES)
    else:
        presses = res[1].required()
        if metrics.summary(level)["mode_share"].get("ufo", 0) > 0:
            presses = presses + playability.timing_windows(level, inputs).required({"ufo"})
    out = []
    for p in sorted(presses, key=lambda p: p.x):
        if p.window_ms < lim["min_tap_window_ms"]:
            out.append(Violation("tap-window", f"{p.mode} input tolerates only {p.window_ms:.0f} ms "
                                 f"(limit {lim['min_tap_window_ms']} ms)", p.x))
    return out
