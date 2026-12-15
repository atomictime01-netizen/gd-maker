"""TrajectoryGenerator: a whole song with the trajectory generator's cube stretches (slice 1, D-022).

It wraps the baseline generator (``baseline.Generator``) and changes only the cube stretches; nothing in
``baseline.py``, ``plan.py`` or copy mode is edited (docs/TRAJECTORY_PLAN.md §2):

- **Plan:** the baseline planner (``make_plan``), unchanged: cube and ship stretches on sonora's sections.
- **Hits:** the musically strongest beats and half-beats of each cube stretch, as dense as the music is busy (the
  baseline's accent scoring and density target), at least ``min_hit_gap_s`` apart; the first downbeat of a drop
  is marked for a pad; gaps longer than ``max_empty_s`` between kept presses get a beat near their middle.
  Slice 1b (``trajectory.groove``, TRAJECTORY_PLAN §12): where the music is at least ``min_intensity`` loud, on-beats
  without a strong onset are added up to the same density target (downbeats first, then by onset strength), so a
  lively part keeps a steady pulse of presses instead of waiting for onset peaks.
- **Terrain:** ``stretch.compose_stretch`` (rest-to-rest motifs, measured chains, pads), from the ground to the
  ground, laid as plain blocks and spikes (``terrain.Course``).
- **Ship stretches:** the baseline's corridor with pillars on beats (copy mode's real ship sections are not used).
- **Checks:** each cube stretch is validated alone (band ``sm``). A stretch that fails loses the hit nearest the
  problem and is composed again (at most ``repair.max_rounds`` times). Ship stretches are validated with the
  narrow search first (``validate_quick``).
- **Whole-level repair** (phase A, ``repair.whole_level_rounds``): the whole level is validated as
  ``generate_level.py`` will validate it; if a failure lies in a cube stretch, that stretch loses the hit nearest
  the failure and is composed again, up to that many rounds. The whole-level search can take a path no stretch
  alone shows (RAIZHELL a1, 2026-12-15: a press 260 ms early, then a held press into an orb, left the next press
  33 ms).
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
        self.excluded: dict[int, set[float]] = {}       # per plan index: hit times taken out by whole-level repair
        self.whole_level_repairs: list[str] = []
        self._log_at: dict[int, int] = {}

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
            kept.append(Hit(t, "accent", round(score, 3), down=round(t, 4) in downbeats))
        groove = tc.get("groove")
        if groove:
            kept += self._groove_fill(kept, t_start, t_end, downbeats, groove, gap, a["window_s"])
        if tc.get("pairs"):
            kept = self._half_beat_pairs(kept, t_start, t_end, tc["pairs"])
        if seg.plan.drop_at_start and self.cfg["cube"].get("pad_on_drops"):
            first_down = next((float(t) for t, _, off in self._grid
                               if not off and t_start <= t <= t_end and round(t, 4) in downbeats), None)
            if first_down is not None:
                kept = [h for h in kept if abs(h.t - first_down) >= gap] + [Hit(first_down, "drop", 1.0, down=True)]
        return sorted(kept, key=lambda h: h.t)

    def _half_beat_pairs(self, kept: list[Hit], t_start: float, t_end: float, pc: dict) -> list[Hit]:
        """Beat + half-beat pairs for a jump and a yellow orb (slice 1b).

        A jump lasts about 0.43 s at 1x, so an orb one beat after a jump is out of reach at ordinary tempos (no
        shape works 0.522 s apart on Pixelland; 0.261 s gives windows over 200 ms, TRAJECTORY_PLAN §12). Where the
        music is at least ``min_intensity`` loud, the strongest on-beat hits get the half-beat after them as a
        ``pair`` hit, at most one pair every ``every_s``; other hits within ``clear_before_s`` before the beat and
        ``clear_after_s`` after it are taken out, so the jump starts from a standing player and lands clear. A
        ``pair`` hit is only ever an orb press: if no orb shape fits, it stays free (``stretch.compose_stretch``)."""
        halves = {i: float(t) for t, i, off in self._grid if off}
        beat_of = {round(float(t), 4): i for t, i, off in self._grid if not off}
        cands = []
        for h in kept:
            i = beat_of.get(round(h.t, 4))
            if i is None or h.kind == "drop" or i not in halves or halves[i] > t_end:
                continue
            if self.tl.intensity(h.t) < pc["min_intensity"] or h.t - pc["clear_before_s"] < t_start:
                continue
            cands.append((-h.strength, h.t, h, halves[i]))
        out = list(kept)
        pairs: list[float] = []
        for _, _, h, half in sorted(cands):
            if h not in out or any(abs(h.t - p) < pc["every_s"] for p in pairs):
                continue
            near = [q for q in out if q is not h and h.t - pc["clear_before_s"] < q.t < h.t + pc["clear_after_s"]]
            if any(q.kind in ("drop", "pair") for q in near):
                continue
            out = [q for q in out if q not in near] + [Hit(half, "pair", h.strength, down=False)]
            pairs.append(h.t)
        return out

    def _groove_fill(self, kept: list[Hit], t_start: float, t_end: float, downbeats: set, g: dict, gap: float,
                     window_s: float) -> list[Hit]:
        """On-beats added where the music is loud enough and the presses are sparser than the density target.

        Candidates are beats (not half-beats) with intensity >= ``min_intensity``; downbeats come first, then the
        stronger onsets. Each is taken while the presses within ``window_s / 2`` stay under the target."""
        cands = []
        for t, _, off in self._grid:
            if off or not t_start <= t <= t_end or self.tl.intensity(t) < g["min_intensity"]:
                continue
            down = round(t, 4) in downbeats
            strength = self.tl.accent(t) + self.cfg["cube"]["accents"]["kick_weight"] * self.tl.accent_low(t)
            cands.append((0 if down else 1, -strength, float(t), down, strength))
        added: list[Hit] = []
        for _, _, t, down, strength in sorted(cands):
            have = kept + added
            if any(abs(h.t - t) < gap for h in have):
                continue
            near = sum(1 for h in have if abs(h.t - t) < window_s / 2)
            if near >= self._target_taps_per_s(t) * window_s:
                continue
            added.append(Hit(t, "groove", round(strength, 3), down=down))
        return added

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
                    out.append(Hit(t, "fill", 0.0, down=round(t, 4) in {round(float(d), 4) for d in self.tl.downbeats}))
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
        out = self.excluded.get(k, set())
        hits = [h for h in self.pick_hits(seg, t_start, t_end) if round(h.t, 4) not in out]
        st = self._compose(seg, hits, x_start, x_end, k)
        for _ in range(2):
            more = [h for h in self._fill_hits(hits, sorted(q.hit.t for q in st.pieces), t_start, t_end)
                    if round(h.t, 4) not in out]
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
            if rnd == 0 and k not in self._log_at:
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
            **({"phase_a": st.notes} if st.notes else {}),
            "playable": seg.report.playable if seg.report else None,
        })
        if out:
            log["whole_level_dropped"] = sorted(out)
        if k in self._log_at:
            self.trajectory_log[self._log_at[k]] = log
        else:
            self._log_at[k] = len(self.trajectory_log)
            self.trajectory_log.append(log)
        self._last_pieces = {**getattr(self, "_last_pieces", {}), k: st.pieces}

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

        def assemble():
            objects = sorted((o for s in segs for o in s.objects()), key=lambda o: (o.x, o.y))
            return LevelIR(settings=new_level_settings(start_speed=self.speed), objects=objects,
                           header_extra=default_header_extra())

        level = assemble()
        for _ in range(self.cfg["repair"].get("whole_level_rounds", 0)):
            rep = validate_quick(level, band=self.cfg["band"], expected_route=self.expected_route(plan), time_limit=900)
            if rep.playable:
                break
            bad_x = rep.death.x if rep.death else None
            for v in rep.violations:
                if " at x=" in v:
                    bad_x = float(v.split(" at x=")[1].split()[0])
                    break
            k = next((i for i, p in enumerate(plan) if p.mode != "ship" and self.x(p.t0) <= (bad_x or -1.0) < self.x(p.t1)),
                     None)
            pieces = getattr(self, "_last_pieces", {}).get(k) if k is not None else None
            if not pieces:
                self.whole_level_repairs.append(f"not repairable here: {rep.summary()[:120]}")
                break
            victim = min(pieces, key=lambda q: abs(q.press_x - bad_x))
            self.excluded.setdefault(k, set()).add(round(victim.hit.t, 4))
            if victim.how in ("orb", "orb-jump"):           # a pair goes as a whole: its other hit would be a lone jump
                self.excluded[k] |= {round(q.hit.t, 4) for q in pieces
                                     if q.how in ("orb", "orb-jump") and q.anchor == victim.anchor}
            self.whole_level_repairs.append(f"dropped hit t={victim.hit.t:.2f}s ({victim.motif.name}, {victim.how}): "
                                            f"{rep.reasons[0][:80] if rep.reasons else rep.summary()[:80]}")
            p = plan[k]
            segs[k] = Segment(p, self.x(p.t0), self.x(p.t1))
            self.cube_stretch(segs[k], first=k == 0, last=k == len(plan) - 1, k=k)
            level = assemble()
        return level, segs


__all__ = ["TrajectoryGenerator"]
