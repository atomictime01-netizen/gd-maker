"""TrajectoryGenerator: a whole song with the trajectory generator's cube stretches (slice 1, D-022).

It wraps the baseline generator (``baseline.Generator``) and changes only the cube stretches; nothing in
``baseline.py``, ``plan.py`` or copy mode is edited (docs/TRAJECTORY_PLAN.md §2):

- **Plan:** the baseline planner (``make_plan``), unchanged: cube and ship stretches on sonora's sections.
- **Hits:** the musically strongest beats and half-beats of each cube stretch, as dense as the music is busy (the
  baseline's accent scoring and density target), at least ``min_hit_gap_s`` apart; the first downbeat of a drop
  is marked for a pad; gaps longer than ``max_empty_s`` between kept presses get a beat near their middle.
- **Terrain:** ``stretch.compose_stretch`` (rest-to-rest motifs, measured chains, pads), from the ground to the
  ground, laid as plain blocks and spikes (``terrain.Course``).
- **Ship stretches:** the baseline's corridor with pillars on beats (copy mode's real ship sections are not used).
- **Checks:** each cube stretch is validated alone (band ``sm``). A stretch that fails loses the hit nearest the
  problem and is composed again (at most ``repair.max_rounds`` times). Ship stretches are validated with the
  narrow search first (``validate_quick``).
"""
from __future__ import annotations

import random


from gdmaker.generate.baseline import Generator, Placed, Segment
from gdmaker.generate.templates import GRID
from gdmaker.generate.trajectory.stretch import Hit, Stretch, compose_stretch
from gdmaker.timemap import TimeMap
from gdmaker.validate import validate, validate_quick


class TrajectoryGenerator(Generator):
    def __init__(self, tl, cfg: dict, seed: int = 0):
        super().__init__(tl, cfg, seed)
        self.seed = seed
        self.tmap = TimeMap.constant(cfg["speed"])
        self.trajectory_log: list[dict] = []

    # ---- hits ---------------------------------------------------------------------------------------------

    def pick_hits(self, seg: Segment, t_start: float, t_end: float) -> list[Hit]:
        a, tc = self.cfg["cube"]["accents"], self.cfg["trajectory"]
        downbeats = {round(float(d), 4) for d in self.tl.downbeats}
        cands = []
        for t, _, off in self._grid:
            if not t_start <= t <= t_end:
                continue
            acc, low = self.tl.accent(t), self.tl.accent_low(t)
            if max(acc, low) < a["min_accent"]:
                continue
            down = not off and round(t, 4) in downbeats
            score = acc + a["kick_weight"] * low + (a["downbeat_bonus"] if down else 0.0) - (a["offbeat_penalty"] if off else 0.0)
            cands.append((score, float(t)))
        kept: list[Hit] = []
        gap = tc["min_hit_gap_s"]
        for score, t in sorted(cands, key=lambda c: (-c[0], c[1])):
            if any(abs(h.t - t) < gap for h in kept):
                continue
            near = sum(1 for h in kept if abs(h.t - t) < a["window_s"] / 2)
            if near >= self._target_taps_per_s(t) * a["window_s"]:
                continue
            kept.append(Hit(t, "accent", round(score, 3)))
        if seg.plan.drop_at_start and self.cfg["cube"].get("pad_on_drops"):
            first_down = next((float(t) for t, _, off in self._grid
                               if not off and t_start <= t <= t_end and round(t, 4) in downbeats), None)
            if first_down is not None:
                kept = [h for h in kept if abs(h.t - first_down) >= gap] + [Hit(first_down, "drop", 1.0)]
        return sorted(kept, key=lambda h: h.t)

    def _fill_hits(self, hits: list[Hit], placed_t: list[float], t_start: float, t_end: float) -> list[Hit]:
        """One more hit (a beat near the middle) in every gap between kept presses longer than max_empty_s."""
        max_gap = self.cfg["cube"]["accents"].get("max_empty_s")
        if not max_gap:
            return hits
        beats = [float(t) for t, _, off in self._grid if not off and t_start <= t <= t_end]
        have = {round(h.t, 4) for h in hits}
        times = sorted([t_start] + placed_t + [t_end])
        out = list(hits)
        for a, b in zip(times, times[1:]):
            lim = max_gap / 2.0 if a == t_start or b == t_end else max_gap
            if b - a <= lim:
                continue
            mid = (a + b) / 2.0
            for t in sorted((t for t in beats if a + 0.5 < t < b - 0.5), key=lambda t: abs(t - mid)):
                if round(t, 4) not in have:
                    out.append(Hit(t, "fill", 0.0))
                    have.add(round(t, 4))
                    break
        return sorted(out, key=lambda h: h.t)

    # ---- cube stretches -----------------------------------------------------------------------------------

    def _compose(self, seg: Segment, hits: list[Hit], x_start: float, x_end: float, k: int) -> Stretch:
        rng = random.Random(self.seed * 1000 + k)
        return compose_stretch(hits, self.tmap, x_start, x_end, self.cfg, rng)

    def _to_segment(self, seg: Segment, st: Stretch) -> None:
        seg.fixed = st.course.objects()
        seg.placed = [Placed(template=p.motif.name, anchor=p.anchor, beat_t=p.hit.t, objects=[],
                             kind=p.hit.kind if p.hit.kind != "accent" else "accent",
                             x_from=p.early_x, x_to=p.late_land_x,
                             targets=() if p.how == "pad" else (p.hit.t,)) for p in st.pieces]

    def cube_stretch(self, seg: Segment, first: bool, last: bool, k: int) -> None:
        p = seg.plan
        t_start = p.t0 + (self.cfg["lead_in_s"] if first else self.cfg["after_portal_s"])
        t_end = p.t1 - (0.5 if last else self.cfg["before_portal_s"])
        x_start = self.x(p.t0) + (0.0 if first else GRID * 2)      # past the cube portal of the ship before
        x_end = self.x(t_end) if last else self.x(p.t1) - GRID * 5  # the ship's entry ceiling starts 4 blocks before
        hits = self.pick_hits(seg, t_start, t_end)
        st = self._compose(seg, hits, x_start, x_end, k)
        for _ in range(2):
            more = self._fill_hits(hits, sorted(q.hit.t for q in st.pieces), t_start, t_end)
            if len(more) == len(hits):
                break
            hits = more
            st = self._compose(seg, hits, x_start, x_end, k)
        log = {"t0": p.t0, "t1": p.t1, "hits": len(hits), "repairs": []}
        max_rounds = self.cfg["repair"]["max_rounds"]
        for rnd in range(max_rounds + 1):
            self._to_segment(seg, st)
            sub, shift = self._sub_level(seg)
            rep = validate(sub, band=self.cfg["band"], expected_route=[("cube", False, self.speed)], time_limit=600)
            seg.report = rep
            if rnd == 0:
                self.first_pass.append(rep.playable)
            if rep.playable or not st.pieces or rnd == max_rounds:
                break
            bad_x = rep.death.x - shift if rep.death else None
            for v in rep.violations:
                if " at x=" in v:
                    bad_x = float(v.split(" at x=")[1].split()[0]) - shift
                    break
            if bad_x is None:
                break
            victim = min(st.pieces, key=lambda q: abs(q.press_x - bad_x))
            hits = [h for h in hits if h is not victim.hit]
            seg.repairs.append(f"dropped hit t={victim.hit.t:.2f}s ({victim.motif.name}, {victim.how}): "
                               f"{rep.reasons[0][:80] if rep.reasons else rep.summary()}")
            log["repairs"].append(seg.repairs[-1])
            st = self._compose(seg, hits, x_start, x_end, k)
        log.update({
            "pieces": [{"motif": q.motif.name, "t": round(q.hit.t, 3), "kind": q.hit.kind, "how": q.how,
                        "rows": [q.row_in, q.row_out], "window_ms": round(q.window_ms),
                        "offset_ms": round((q.press_x - q.hit_x) / self.v * 1000.0, 1)} for q in st.pieces],
            "dropped": [round(h.t, 3) for h in st.dropped],
            "chains": sum(1 for q in st.pieces if q.how == "chain"),
            "playable": seg.report.playable if seg.report else None,
        })
        self.trajectory_log.append(log)

    def ship_stretch(self, seg: Segment) -> None:
        self.ship_segment(seg)
        sub, _ = self._sub_level(seg)
        route = [("cube", False, self.speed), ("ship", False, self.speed), ("cube", False, self.speed)]
        seg.report = validate_quick(sub, band=self.cfg["band"], expected_route=route, time_limit=600)
        self.first_pass.append(seg.report.playable)

    # ---- whole level --------------------------------------------------------------------------------------

    def build(self, plan):
        from gdmaker.ir.model import LevelIR, default_header_extra, new_level_settings

        segs = []
        for k, p in enumerate(plan):
            seg = Segment(p, self.x(p.t0), self.x(p.t1))
            if p.mode == "ship":
                self.ship_stretch(seg)
            else:
                self.cube_stretch(seg, first=k == 0, last=k == len(plan) - 1, k=k)
            segs.append(seg)
        objects = sorted((o for s in segs for o in s.objects()), key=lambda o: (o.x, o.y))
        level = LevelIR(settings=new_level_settings(start_speed=self.speed), objects=objects,
                        header_extra=default_header_extra())
        return level, segs


__all__ = ["TrajectoryGenerator"]
