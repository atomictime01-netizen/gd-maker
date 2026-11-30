"""Terrain mode (M5c): cube sections built from *runs* of real levels, on continuous built floors.

Why: single pieces on flat ground stay sparse however well each piece is chosen (RESEARCH 2.20: 20 gameplay
objects per 100 blocks against 382 in real levels). Real levels look built because their obstacles are joined:
the platform one obstacle ends on is the floor the next one starts from. The developer allowed reusing longer
stretches of one real level (2026-11-26).

A *run* (gdmaker.data.chunks) is such a stretch: these pieces, in this order, each followed by a change of
floor height. Here a run is replayed on the song:

- **What is kept from the real level:** the pieces (after the purpose test), their order, and the floor
  height each one stands on relative to the start of the run.
- **What is adapted:** the length of the flat floor between two pieces. It is set so that the next piece's
  first press lands on the next musical hit ("adjusting spacing"). Floors above the ground are built from
  blocks, filled down to the ground, so nothing floats.
- **Music:** the hits are chosen as in the baseline (strongest first, as many as the music is busy, no stretch
  longer than ``max_empty_s`` without one); every piece is aligned to its hit exactly like a single pattern
  (gdmaker.generate.assemble).

A cube section is a series of runs. When a run ends, or would climb above ``max_height_rows``, the floor ends,
the cube drops back to the ground and the next run starts there.

Safety net: each terrain section is validated on its own. If it is not playable (easy), it is rebuilt with other
runs up to ``retries`` times; if that fails too, the section falls back to single patterns on flat ground
(the f1 behaviour), which has its own repair loop.
"""
from __future__ import annotations

import gzip
import json
import math
from dataclasses import replace
from pathlib import Path

from gdmaker.generate.assemble import PatternGenerator
from gdmaker.generate.baseline import Placed, Segment
from gdmaker.generate.patterns import GRID, Pattern
from gdmaker.generate.templates import obj
from gdmaker.music import MusicTimeline
from gdmaker.validate import validate

Step = tuple[Pattern | None, float]          # (piece or None for a plain drop, change of floor height after it)


def load_runs(runs_file: Path, map_file: Path, by_pid: dict[str, Pattern], max_presses: int,
              min_pieces: int = 2) -> list[dict]:
    """Mined runs -> runs the generator can place: every piece is replaced by its purpose-tested pattern.

    A run is cut wherever a piece cannot be used (not playable on its own, too many presses, a no-press piece
    that changes the floor height, a height change that is not a whole number of blocks). Pieces of which the
    purpose test left nothing are flat floor and simply disappear from the run.
    """
    with gzip.open(runs_file, "rt", encoding="utf-8") as f:
        mined = json.load(f)["runs"]
    pruned = json.loads(Path(map_file).read_text(encoding="utf-8"))
    out = []
    for run in mined:
        cur: list[Step] = []

        def flush():
            while cur and cur[-1][0] is None:
                cur.pop()
            if sum(1 for p, _ in cur if p is not None) >= min_pieces:
                out.append({"level_id": run["level_id"], "creator": run["creator"], "steps": list(cur)})
            cur.clear()

        for raw, rise, _rest in run["items"]:
            whole = abs(rise / GRID - round(rise / GRID)) < 0.02
            if raw is None:                                   # the floor just ends
                if cur and whole:
                    cur.append((None, rise))
                else:
                    flush()
                continue
            pid = pruned.get(raw)
            pat = by_pid.get(pid) if pid else None
            if pid == "" and rise <= 0 and whole:             # nothing but flat floor was left of this piece
                if cur and rise < 0:
                    cur.append((None, rise))
                continue
            if pat is None or not whole or len(pat.presses) > max_presses or not pat.presses:
                flush()
                continue
            cur.append((pat, rise))
        flush()
    return out


class TerrainGenerator(PatternGenerator):
    def __init__(self, tl: MusicTimeline, cfg: dict, seed: int = 0, root: Path | None = None,
                 library: tuple[Pattern, ...] | None = None, runs: list[dict] | None = None):
        super().__init__(tl, cfg, seed, root=root, library=library)
        self.tc = cfg["cube"]["terrain"]
        if runs is None:
            base = root or Path.cwd()
            lib = self.by_pid | {p.pid: p for p in self._all_patterns}
            runs = load_runs(base / self.tc["runs"], base / self.tc["prune_map"], lib,
                             self.pc["max_presses"], self.tc["min_run_pieces"])
        self.runs = runs
        self.used_runs: set[int] = set()
        self.terrain_log: list[dict] = []          # per cube section: how it was built (for the report)

    # ---- which hits get a piece --------------------------------------------------------------------------

    def _target_times(self, seg: Segment, t_start: float, t_end: float) -> list[float]:
        """Music times for the pieces: the strongest hits first, as dense as the music is busy, at least
        ``min_tap_gap_s`` apart, and then a beat wherever more than ``max_empty_s`` would stay empty."""
        a = self.cfg["cube"]["accents"]
        downbeats = {round(float(d), 4) for d in self.tl.downbeats}
        cands = []
        for t, _, off in self._grid:
            if not (t_start <= t <= t_end):
                continue
            acc, low = self.tl.accent(t), self.tl.accent_low(t)
            if max(acc, low) < a["min_accent"]:
                continue
            down = not off and round(t, 4) in downbeats
            cands.append((acc + a["kick_weight"] * low + (a["downbeat_bonus"] if down else 0.0)
                          - (a["offbeat_penalty"] if off else 0.0), t))
        chosen: list[float] = []
        for _score, t in sorted(cands, key=lambda c: (-c[0], c[1])):
            if any(abs(t - c) < self.tc["min_tap_gap_s"] for c in chosen):
                continue
            if sum(1 for c in chosen if abs(c - t) < a["window_s"] / 2) >= self._target_taps_per_s(t) * a["window_s"]:
                continue
            chosen.append(t)
        max_gap = a.get("max_empty_s")
        beats = [t for t, _, off in self._grid if not off and t_start <= t <= t_end]
        # At the two ends only half the allowance is left, counted from the section boundary and never less
        # than 3 beats (same rule as the baseline's _fill_gaps): the neighbouring section has its own quiet run.
        floor = 3 * self.tl.beat_period
        lead = max(floor, (max_gap or 0) / 2.0 - (t_start - seg.plan.t0))
        tail = max(floor, (max_gap or 0) / 2.0 - (seg.plan.t1 - t_end))
        for _ in range(200 if max_gap else 0):
            times = sorted([t_start - (max_gap - lead)] + chosen + [t_end + (max_gap - tail)])
            gap, lo, hi = max((b - c, c, b) for c, b in zip(times, times[1:]))
            if gap <= max_gap:
                break
            mid = (lo + hi) / 2.0
            lo_ok = lo + self.tc["min_tap_gap_s"] if lo in chosen else t_start
            hi_ok = hi - self.tc["min_tap_gap_s"] if hi in chosen else t_end
            free = [t for t in beats if lo_ok <= t <= hi_ok and t not in chosen]
            if not free:
                break
            mid = min(max(mid, t_start), t_end)
            chosen.append(min(free, key=lambda t: (round(t, 4) not in downbeats, abs(t - mid))))
        return sorted(chosen)

    # ---- building one section ------------------------------------------------------------------------------

    def _pick_run(self) -> tuple[int, dict] | None:
        idx = [i for i in range(len(self.runs)) if i not in self.used_runs] or list(range(len(self.runs)))
        if not idx:
            return None
        bonus = self.tc.get("height_change_weight", 0.0)       # prefer runs whose floor actually goes up and down

        def weight(run: dict) -> float:
            # Variety first: most real runs repeat one or two pieces (a row of single spikes), and the first
            # terrain level used one piece 21 times. Distinct pieces count squared; pieces this level already
            # used count against the run.
            kinds = {p.pid for p, _ in run["steps"] if p is not None}
            worn = sum(self.uses[pid] for pid in kinds)
            return len(kinds) ** 2 * (1.0 + bonus * sum(1 for _, rise in run["steps"] if rise)) / (1.0 + worn)

        weights = [weight(self.runs[i]) for i in idx]
        i = self.rng.choices(idx, weights)[0]
        self.used_runs.add(i)
        return i, self.runs[i]

    @staticmethod
    def _fall_room(drop_units: float) -> float:
        """Flat distance to leave after a drop of ``drop_units`` before the next piece may start (units).
        [ASSUMPTION: 2 blocks plus 1.2 blocks per square root of the rows fallen; the validator has the last word]"""
        return GRID * (2.0 + 1.2 * math.sqrt(max(0.0, drop_units) / GRID))

    def _floor(self, seg: Segment, xa: float, xb: float, height: float, from_height: float = 0.0,
               taken: frozenset = frozenset()) -> int:
        """Blocks from ``from_height`` (default: the ground) up to ``height`` between xa and xb. Cells listed in
        ``taken`` (rounded x, y of blocks that are already there) are left out. Returns how many were placed."""
        r0, rows = int(round(from_height / GRID)), int(round(height / GRID))
        if rows <= r0 or xb <= xa:
            return 0
        n = 0
        x = xa + GRID / 2
        while x - GRID / 2 < xb - 0.5:
            for r in range(r0, rows):
                block = obj("block", x, r)
                if (round(block.x), round(block.y)) not in taken:
                    seg.fixed.append(block)
                    n += 1
            x += GRID
        return n

    def _build_terrain(self, seg: Segment, targets: list[float], x_end: float) -> dict:
        gap = GRID * self.cfg["cube"]["min_gap_blocks"]
        max_h = GRID * self.tc["max_height_rows"]
        height, floor_x = 0.0, seg.x0          # current floor height and where that floor began
        prev_end = seg.x0                      # where the previous piece's footprint ends
        need_from = seg.x0                     # the next piece may not start before this x
        steps: list[Step] = []
        info = {"runs": 0, "pieces": 0, "floor_blocks": 0, "max_height_rows": 0, "levels": []}

        def come_down(at_x: float) -> None:
            nonlocal height, floor_x, need_from
            if height > 0:
                info["floor_blocks"] += self._floor(seg, floor_x, at_x, height)
                need_from = max(need_from, at_x + self._fall_room(height))
            height, floor_x = 0.0, at_x

        k = guard = 0
        while k < len(targets) and guard < 10 * len(targets) + 50:
            guard += 1
            if not steps:                                           # start the next run, from the ground
                come_down(prev_end + GRID)
                picked = self._pick_run()
                if picked is None:
                    break
                steps = list(picked[1]["steps"])
                info["runs"] += 1
                info["levels"].append(picked[1]["level_id"])
            pat, rise = steps[0]
            if pat is None:                                         # a plain drop inside the run
                steps.pop(0)
                new_h = max(0.0, height + rise)
                at = prev_end + GRID
                info["floor_blocks"] += self._floor(seg, floor_x, at, height)
                need_from = max(need_from, at + self._fall_room(height - new_h))
                height, floor_x = new_h, at
                continue
            if height + max(rise, 0.0) > max_h:                     # the run would climb too high: end it here
                steps = []
                continue
            placed = self._place_pattern(pat, targets[k])
            k += 1
            if placed is None or placed.x0 < max(need_from, prev_end + gap) or placed.x1 > x_end:
                # The run's next piece does not fit on this hit (too close to the last one, or to the section
                # end). So that the hit is not lost and no stretch stays empty (backlog B-1), the most common
                # small piece goes there instead, on the current floor; the run continues at the next hit.
                # Without this, three of the first five terrain levels had 4.0 to 5.1 s with nothing to do.
                small = self.pools["small"][0] if self.pools["small"] else None
                fill = self._place_pattern(small, targets[k - 1]) if small else None
                if fill is not None and fill.x0 >= max(need_from, prev_end + gap) and fill.x1 <= x_end:
                    fill.kind = "fill"
                    if height > 0:
                        fill.objects = [replace(o, y=o.y + height) for o in fill.objects]
                    seg.placed.append(fill)
                    self._count(fill)
                    info["fills"] = info.get("fills", 0) + 1
                    prev_end = fill.x1
                continue
            steps.pop(0)
            if height > 0:
                placed.objects = [replace(o, y=o.y + height) for o in placed.objects]
            seg.placed.append(placed)
            self._count(placed)
            info["pieces"] += 1
            info["max_height_rows"] = max(info["max_height_rows"], int(round((height + max(rise, 0.0)) / GRID)))
            right = placed.anchor + max(dx for _, dx, _, _, _ in pat.cells) + GRID / 2
            if rise > 0:                                            # the piece ends on its own higher platform
                info["floor_blocks"] += self._floor(seg, floor_x, right, height)
                # Real platforms are often hollow underneath (only their top row was in the cut). Fill the
                # three columns the piece ends on, from the old floor up to the new one, so nothing floats.
                taken = frozenset((round(o.x), round(o.y)) for o in placed.objects)
                info["floor_blocks"] += self._floor(seg, right - 3 * GRID, right, height + rise, height, taken)
                height, floor_x = height + rise, right
                prev_end = max(placed.x1, right)
            elif rise < 0:                                          # the floor ends after the piece: the cube drops
                at = max(placed.x1, right)
                new_h = max(0.0, height + rise)
                info["floor_blocks"] += self._floor(seg, floor_x, at, height)
                need_from = max(need_from, at + self._fall_room(height - new_h))
                height, floor_x, prev_end = new_h, at, at
            else:
                prev_end = max(placed.x1, right)
        come_down(prev_end + GRID)
        return info

    def cube_segment(self, seg: Segment, first: bool, last: bool) -> None:
        if self.cfg["cube"].get("placement") != "terrain":
            return super().cube_segment(seg, first, last)
        p = seg.plan
        t_start = p.t0 + (self.cfg["lead_in_s"] if first else self.cfg["after_portal_s"])
        t_end = p.t1 - (0.5 if last else self.cfg["before_portal_s"])
        self._window = (t_start, t_end)
        targets = self._target_times(seg, t_start, t_end)
        x_end = self.x(t_end) + GRID * 3
        route = [("cube", False, self.speed)]
        log = {"t0": round(p.t0, 1), "attempts": 0, "mode": "terrain"}
        for attempt in range(1, self.tc["retries"] + 2):
            seg.fixed, seg.placed = [], []
            info = self._build_terrain(seg, targets, x_end)
            seg.placed.sort(key=lambda q: q.x0)
            log["attempts"] = attempt
            if not seg.placed:
                break
            sub, _ = self._sub_level(seg)
            rep = validate(sub, band=self.cfg["band"], expected_route=route, time_limit=300)
            if rep.playable:
                log.update(info)
                self.terrain_log.append(log)
                return
            log.setdefault("failed", []).append(rep.summary()[:120])
        # terrain did not work here: single patterns on flat ground instead
        seg.fixed, seg.placed = [], []
        log["mode"] = "flat patterns (terrain failed)"
        self.terrain_log.append(log)
        flat = dict(self.cfg["cube"], placement="patterns")
        saved, self.cfg = self.cfg, dict(self.cfg, cube=flat)
        try:
            super().cube_segment(seg, first, last)
        finally:
            self.cfg = saved

    def repair(self, seg: Segment) -> None:
        """Terrain sections are already validated (or rebuilt) in cube_segment; the baseline's repair would put a
        ground-level spike under a raised floor. It only runs for ship sections and for flat fallbacks."""
        if (seg.plan.mode != "ship" and self.cfg["cube"].get("placement") == "terrain"
                and self.terrain_log and self.terrain_log[-1]["mode"] == "terrain"
                and self.terrain_log[-1]["t0"] == round(seg.plan.t0, 1)):
            sub, _ = self._sub_level(seg)
            seg.report = validate(sub, band=self.cfg["band"], expected_route=[("cube", False, self.speed)],
                                  time_limit=300)
            self.first_pass.append(self.terrain_log[-1]["attempts"] == 1 and seg.report.playable)
            return
        saved = self.cfg
        if seg.plan.mode != "ship":
            self.cfg = dict(self.cfg, cube=dict(self.cfg["cube"], placement="patterns"))
        try:
            super().repair(seg)
        finally:
            self.cfg = saved

