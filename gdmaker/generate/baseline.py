"""Rule-based baseline generator (M3): music timeline + plan -> LevelIR, validated and repaired.

How a level is built:
1. **Time to x.** The level runs at one speed (config ``speed``), so the player's x at song time t is
   ``x = v * t`` with v from the speed table (311.58 units/s at 1x). The level starts at song time 0 (kA13 = 0).
2. **Cube segments.** Candidate beats every ``stride`` beats, counted from the downbeats. For each one, a
   template is chosen (seeded RNG, weights in the config): a drop gets a yellow pad (the launch lands on the
   beat); otherwise a spike, double spike, step or orb. The template is placed so that its *calibrated press
   point* falls on the beat: anchor = x(beat) - press_dx (gdmaker.generate.templates). A template is skipped
   if it would overlap the previous one.
3. **Ship segments.** A funnel forces the cube through a ship portal at the segment start. A corridor follows
   (ceiling at row 9), with 3-block pillars alternating floor/ceiling on every ``pillar_stride_beats`` beat.
   A funnel brings the ship down through a cube portal at the segment end.
4. **Repair.** Each segment is validated on its own (gdmaker.validate, easy band) as a short level starting with
   a running cube. If it isn't playable, the template nearest the problem is downgraded (orb/step/double ->
   spike) or removed, and the segment is validated again.
5. **Final check.** The whole level is validated, with the planned route (cube/ship order) as the expected route.

Every decision is deterministic for a given (timeline, config, seed).
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field, replace

import numpy as np

from gdmaker.generate.templates import GRID, TEMPLATES, calibrate, obj
from gdmaker.ir import taxonomy
from gdmaker.ir.model import LevelIR, LevelObject, default_header_extra, new_level_settings
from gdmaker.music import MusicTimeline
from gdmaker.plan import PlanSegment
from gdmaker.validate import ValidationReport, validate

DOWNGRADE = {"orb_up": "spike", "step": "spike", "double": "spike", "pad_over": None, "spike": None}


@dataclass
class Placed:
    template: str
    anchor: float
    beat_t: float                  # the beat this template's press (or pad launch) is aimed at
    objects: list[LevelObject]
    kind: str = "accent"           # "accent" = on a musical hit; "fill" = added so no stretch stays empty (B-1);
    #                                "scenery" = a library pattern that needs no press (M5a)
    # Only set for library patterns (gdmaker.generate.assemble); templates derive these from TEMPLATES.
    x_from: float | None = None    # where the pattern's footprint starts (first press or left edge)
    x_to: float | None = None      # where the cube is back on the ground
    targets: tuple[float, ...] | None = None    # the music time each required press is aimed at
    pid: str | None = None         # pattern ID in the library

    @property
    def x0(self) -> float:
        return self.x_from if self.x_from is not None else min(o.x for o in self.objects) - 15

    @property
    def x1(self) -> float:
        return self.x_to if self.x_to is not None else self.anchor + GRID * TEMPLATES[self.template].length_blocks

    def press_targets(self) -> tuple[float, ...]:
        """Music times of this obstacle's required presses (empty for a pad that needs no press)."""
        if self.targets is not None:
            return self.targets
        return (self.beat_t,) if TEMPLATES[self.template].presses > 0 else ()


@dataclass
class Segment:
    plan: PlanSegment
    x0: float
    x1: float
    fixed: list[LevelObject] = field(default_factory=list)     # portals, funnels, corridors, pillars
    placed: list[Placed] = field(default_factory=list)          # cube templates (repairable)
    repairs: list[str] = field(default_factory=list)
    report: ValidationReport | None = None

    def objects(self) -> list[LevelObject]:
        return self.fixed + [o for p in self.placed for o in p.objects]


class Generator:
    def __init__(self, tl: MusicTimeline, cfg: dict, seed: int = 0):
        self.tl, self.cfg, self.rng = tl, cfg, random.Random(seed)
        self.speed = cfg["speed"]
        self.v = taxonomy.UNITS_PER_SECOND[self.speed]
        beat_idx = np.arange(len(tl.beats))
        self.phase = int(np.argmin(np.abs(tl.beats[:, None] - tl.downbeats[None, :1]).ravel())) % 4 if len(tl.downbeats) else 0
        self.beat_idx = beat_idx
        self._grid = tl.grid()                                  # beats and half-beats
        self.patterns: dict[str, list[tuple[int, str]]] = {}    # sonora cluster -> (grid offset, template)
        self.first_pass: list[bool] = []                        # per segment: playable before any repair?

    def x(self, t: float) -> float:
        return self.v * t

    # ---- segments ---------------------------------------------------------------------------------------

    def _beats_in(self, t0: float, t1: float, stride: int) -> list[tuple[int, float]]:
        return [(i, float(b)) for i, b in enumerate(self.tl.beats)
                if t0 <= b <= t1 and (i - self.phase) % stride == 0]

    def cube_segment(self, seg: Segment, first: bool, last: bool) -> None:
        if self.cfg["cube"].get("placement", "stride") == "accents":
            self.cube_segment_accents(seg, first, last)
        else:
            self.cube_segment_stride(seg, first, last)

    # -- musicality v2: obstacles on the music's accents ---------------------------------------------------

    def _fits(self, placed: Placed, accepted: list[Placed], seg_x0: float, x_end: float) -> bool:
        gap = GRID * self.cfg["cube"]["min_gap_blocks"]
        if placed.x0 < seg_x0 or placed.x1 > x_end + GRID * 3:
            return False
        return all(placed.x0 >= q.x1 + gap or q.x0 >= placed.x1 + gap for q in accepted)

    def _target_taps_per_s(self, t: float) -> float:
        a = self.cfg["cube"]["accents"]
        lo, hi = a["taps_per_s"]
        busy = min(1.0, self.tl.onset_rate(t - 2.0, t + 2.0) / a["busy_onsets_per_s"])
        w = (0.5 * self.tl.intensity(t) + 0.5 * busy) ** a.get("density_curve", 1.0)
        return lo + (hi - lo) * w

    def cube_segment_accents(self, seg: Segment, first: bool, last: bool) -> None:
        """Place obstacles on the strongest hits of the music, as densely as the music is busy.

        Candidates: beats and half-beats that carry a real hit. Strongest first; each is accepted if its
        template fits between the already accepted ones and the local tap density stays under the target.
        Repeated sections (same sonora cluster) reuse the first occurrence's pattern.
        """
        p, c, a = seg.plan, self.cfg["cube"], self.cfg["cube"]["accents"]
        t_start = p.t0 + (self.cfg["lead_in_s"] if first else self.cfg["after_portal_s"])
        t_end = p.t1 - (0.5 if last else self.cfg["before_portal_s"])
        x_end = self.x(t_end)
        grid = self._grid
        g0 = next((k for k, (t, _, _) in enumerate(grid) if t >= t_start), len(grid))

        if a.get("reuse_patterns") and p.cluster and p.cluster in self.patterns:
            for off, name in self.patterns[p.cluster]:
                if g0 + off >= len(grid) or grid[g0 + off][0] > t_end:
                    break
                placed = self._place(name, grid[g0 + off][0])
                if placed and self._fits(placed, seg.placed, seg.x0, x_end):
                    seg.placed.append(placed)
            self._fill_gaps(seg, t_start, t_end, x_end)
            seg.placed.sort(key=lambda q: q.x0)
            seg.repairs.append(f"pattern reused from cluster {p.cluster}")
            return

        downbeats = {round(float(d), 4) for d in self.tl.downbeats}
        cands = []
        for k in range(g0, len(grid)):
            t, _, off = grid[k]
            if t > t_end:
                break
            acc, low = self.tl.accent(t), self.tl.accent_low(t)
            if max(acc, low) < a["min_accent"]:
                continue                               # no real hit here: leave it empty
            down = not off and round(t, 4) in downbeats
            score = acc + a["kick_weight"] * low + (a["downbeat_bonus"] if down else 0.0) - (a["offbeat_penalty"] if off else 0.0)
            cands.append((score, k, t, off, down, low))
        if not cands:                       # no hits at all here: only the gap filler places anything
            self._fill_gaps(seg, t_start, t_end, x_end)
            seg.placed.sort(key=lambda q: q.x0)
            return
        big_cut = float(np.quantile([s for s, *_ in cands], a["big_move_quantile"]))

        if p.drop_at_start and c.get("pad_on_drops"):     # a drop starts the segment: launch on its first downbeat
            first_down = next((t for t, _, off in grid[g0:] if not off and round(t, 4) in downbeats and t <= t_end), None)
            if first_down is not None:
                pad = self._place("pad_over", first_down)
                if pad and self._fits(pad, seg.placed, seg.x0, x_end):
                    seg.placed.append(pad)

        for score, k, t, off, down, low in sorted(cands, key=lambda c_: (-c_[0], c_[2])):
            near = sum(1 for q in seg.placed if abs(q.beat_t - t) < a["window_s"] / 2)
            if near >= self._target_taps_per_s(t) * a["window_s"]:
                continue
            if off:
                options = ["spike"]
            elif down and score >= big_cut:
                options = [self.rng.choice(["step", "orb_up"]), "spike"]
            elif low >= c["strong_accent"] and p.intensity >= c["double_min_intensity"] and self.rng.random() < 0.5:
                options = ["double", "spike"]
            else:
                options = ["spike"]
            for name in options:
                if self.speed not in TEMPLATES[name].speeds:
                    continue
                placed = self._place(name, t)
                if placed and self._fits(placed, seg.placed, seg.x0, x_end):
                    seg.placed.append(placed)
                    break
        seg.placed.sort(key=lambda q: q.x0)
        if p.cluster:
            self.patterns[p.cluster] = [(self._grid_index(q.beat_t) - g0, q.template) for q in seg.placed]
        self._fill_gaps(seg, t_start, t_end, x_end)
        seg.placed.sort(key=lambda q: q.x0)

    def _fill_gaps(self, seg: Segment, t_start: float, t_end: float, x_end: float) -> None:
        """No long empty stretches (backlog B-1, developer playtest of Werq v3, 2026-11-25).

        Wherever more than ``max_empty_s`` passes without an obstacle (the music has no strong hit there), add a
        single spike on a beat near the middle of the gap, preferring a downbeat, and repeat until every gap is
        short enough or nothing fits. These obstacles are marked kind="fill".

        At the two ends of the segment only half the allowance is left (counted from the segment boundary), because
        the neighbouring segment has its own empty run on the other side of the join: Werq v4's first build had a
        5.6 s gap across a cube/cube join although each side obeyed the 4 s rule (2026-11-26).
        """
        max_gap = self.cfg["cube"]["accents"].get("max_empty_s")
        if not max_gap:
            return
        downbeats = {round(float(d), 4) for d in self.tl.downbeats}
        beats = [t for t, _, off in self._grid if not off and t_start <= t <= t_end]
        blocked: set[float] = set()
        floor = 3 * self.tl.beat_period        # never demand an obstacle closer than this to a segment end

        def allowed(a: float, b: float) -> float:
            lim = max_gap
            if a == t_start:
                lim = min(lim, max(floor, max_gap / 2.0 - (t_start - seg.plan.t0)))
            if b == t_end:
                lim = min(lim, max(floor, max_gap / 2.0 - (seg.plan.t1 - t_end)))
            return lim

        for _ in range(200):
            times = sorted([t_start] + [t for q in seg.placed for t in (q.press_targets() or (q.beat_t,))] + [t_end])
            gaps = [(b - a - allowed(a, b), a, b) for a, b in zip(times, times[1:])
                    if b - a > allowed(a, b) and a not in blocked]
            if not gaps:
                return
            _, a, b = max(gaps)
            mid = (a + b) / 2.0
            lo = a if a == t_start else a + 1.0      # t_start / t_end already keep their distance from the portals
            hi = b if b == t_end else b - 1.0
            cands = sorted((t for t in beats if lo <= t <= hi),
                           key=lambda t: (abs(t - mid) > self.tl.beat_period * 1.5, round(t, 4) not in downbeats,
                                          abs(t - mid)))
            for t in cands:
                placed = self._place_fill(t)
                if placed and self._fits(placed, seg.placed, seg.x0, x_end):
                    placed.kind = "fill"
                    seg.placed.append(placed)
                    break
            else:
                blocked.add(a)             # nothing fits in this gap: leave it and look at the others

    def _place_fill(self, t: float) -> Placed | None:
        """The obstacle used to fill an empty stretch (a single spike; the pattern generator overrides this)."""
        return self._place("spike", t)

    def _grid_index(self, t: float) -> int:
        return int(np.argmin([abs(g[0] - t) for g in self._grid]))

    # -- v1: a fixed stride of beats -------------------------------------------------------------------------

    def cube_segment_stride(self, seg: Segment, first: bool, last: bool) -> None:
        p, c = seg.plan, self.cfg["cube"]
        t_start = p.t0 + (self.cfg["lead_in_s"] if first else self.cfg["after_portal_s"])
        t_end = p.t1 - (0.5 if last else self.cfg["before_portal_s"])
        prev_end = seg.x0
        names = [n for n in c["weights"] if self.speed in TEMPLATES[n].speeds]
        for k, (i, tb) in enumerate(self._beats_in(t_start, t_end, p.stride)):
            if p.drop_at_start and k == 0 and c.get("pad_on_drops"):
                name = "pad_over"
            else:
                weights = [c["weights"][n] for n in names]
                name = self.rng.choices(names, weights)[0]
                if name == "double" and (p.intensity < c["double_min_intensity"]
                                         or self.tl.accent(tb) < c["strong_accent"] and self.rng.random() < 0.5):
                    name = "spike"
            placed = self._place(name, tb)
            if placed is None:
                continue
            if placed.x0 < prev_end + GRID * c["min_gap_blocks"] or placed.x1 > self.x(t_end) + GRID * 3:
                placed = self._place("spike", tb)          # a big template doesn't fit: try a single spike
                if placed is None or placed.x0 < prev_end + GRID * c["min_gap_blocks"]:
                    continue
            seg.placed.append(placed)
            prev_end = placed.x1

    def _place(self, name: str, tb: float) -> Placed | None:
        cal = calibrate(name, self.speed)
        if not cal.ok:
            return None
        dx = cal.event_dx if TEMPLATES[name].presses == 0 else cal.press_dx
        anchor = self.x(tb) - dx
        return Placed(name, anchor, tb, TEMPLATES[name].place(anchor))

    def ship_segment(self, seg: Segment) -> None:
        p, s = seg.plan, self.cfg["ship"]
        ceil = s["corridor_ceiling_row"]
        xp = self.x(p.t0)                                   # ship portal on the section's first downbeat
        xe = self.x(p.t1)                                   # cube portal on the next section's first downbeat
        f = seg.fixed
        # entry: a low ceiling over the run-in so the cube can't jump over the portal
        f += [obj("block", xp + GRID * d, 3) for d in range(-4, 2)]
        f.append(obj("ship_portal", xp, 1))
        # corridor ceiling
        n = int((xe - xp) / GRID)
        f += [obj("block", xp + GRID * d, ceil) for d in range(2, n + 2)]
        # pillars on beats, alternating floor / ceiling
        beats = self._beats_in(p.t0 + s["first_pillar_after_s"], p.t1 - s["last_pillar_before_s"] - 1.5, p.stride)
        for k, (_, tb) in enumerate(beats):
            rows = range(s["pillar_rows"]) if k % 2 == 0 else range(ceil - s["pillar_rows"], ceil)
            f += [obj("block", self.x(tb), r) for r in rows]
        # exit: fill rows 3..ceil-1 for 6 blocks so the ship must come down through the cube portal (rows 0-2)
        f += [obj("block", xe + GRID * d, r) for d in range(-5, 2) for r in range(3, ceil)]
        f.append(obj("cube_portal", xe, 1))

    # ---- validation and repair ---------------------------------------------------------------------------

    def _sub_level(self, seg: Segment) -> tuple[LevelIR, float]:
        """The segment alone, shifted to start 8 blocks after x=0, with a running cube."""
        shift = GRID * 8 - seg.x0
        objs = [replace(o, x=o.x + shift) for o in seg.objects()]
        return LevelIR(settings=new_level_settings(start_speed=self.speed), objects=objs,
                       header_extra=default_header_extra()), shift

    def repair(self, seg: Segment) -> None:
        for rnd in range(self.cfg["repair"]["max_rounds"]):
            sub, shift = self._sub_level(seg)
            route = [("cube", False, self.speed)] + ([("ship", False, self.speed), ("cube", False, self.speed)]
                                                     if seg.plan.mode == "ship" else [])
            rep = validate(sub, band=self.cfg["band"], expected_route=route, time_limit=600)
            seg.report = rep
            if rnd == 0:
                self.first_pass.append(rep.playable)       # "before repair" rate (MODEL_DESIGN, measure 1)
            if rep.playable:
                return
            bad_x = rep.death.x - shift if rep.death else None
            for v in rep.violations:
                if " at x=" in v:
                    bad_x = float(v.split(" at x=")[1].split()[0]) - shift
                    break
            if bad_x is None or not seg.placed:
                seg.repairs.append(f"unrepairable: {rep.summary()}")
                return
            victim = min(seg.placed, key=lambda q: 0 if q.x0 - 60 <= bad_x <= q.x1 else min(abs(bad_x - q.x0), abs(bad_x - q.x1)))
            # a library pattern falls back to a single spike; scenery is simply taken out
            down = None if victim.kind == "scenery" else DOWNGRADE.get(victim.template, "spike")
            i = seg.placed.index(victim)
            if down:
                newp = self._place(down, victim.beat_t)
                seg.placed[i] = newp
                seg.repairs.append(f"{victim.template}->{down} at t={victim.beat_t:.2f}s ({rep.reasons[0][:80]})")
            else:
                seg.placed.pop(i)
                seg.repairs.append(f"removed {victim.template} at t={victim.beat_t:.2f}s ({rep.reasons[0][:80]})")
        seg.repairs.append("gave up after max_rounds")

    # ---- whole level -------------------------------------------------------------------------------------

    def build(self, plan: list[PlanSegment]) -> tuple[LevelIR, list[Segment]]:
        segs = []
        for k, p in enumerate(plan):
            seg = Segment(p, self.x(p.t0), self.x(p.t1))
            if p.mode == "ship":
                self.ship_segment(seg)
            else:
                self.cube_segment(seg, first=k == 0, last=k == len(plan) - 1)
            self.repair(seg)
            segs.append(seg)
        objects = sorted((o for s in segs for o in s.objects()), key=lambda o: (o.x, o.y))
        level = LevelIR(settings=new_level_settings(start_speed=self.speed), objects=objects,
                        header_extra=default_header_extra())
        return level, segs

    def expected_route(self, plan: list[PlanSegment]) -> list[tuple[str, bool, str]]:
        route = [("cube", False, self.speed)]
        for p in plan:
            if p.mode == "ship":
                route += [("ship", False, self.speed), ("cube", False, self.speed)]
        return route
