"""DesignGenerator: a whole song with designed cube and ship stretches (D-025, docs/CREATIVE_PLAN.md §10).

It wraps the trajectory generator (plan, sections and whole-level checks stay as they are) and replaces how each
stretch is made:

- **Cube:** ``design.cube.compose``: phrases of thin pieces on the ground and in the sky, from the song's loudness
  (ranked within the song) and its beats (as a guide). The stretch is validated alone (band ``sm``); where it
  fails, the phrase at that place is banned and the stretch is composed again (``repair.max_rounds``).
- **Ship:** ``design.ship.design``: a flight line and obstacles around it, between the baseline's entry and exit
  (a low ceiling before the ship portal; a wall that brings the ship down to the cube portal, here up to the top
  row because the designed corridor has no ceiling line). Validated with the narrow search first; where it fails,
  that phrase's band is widened, then the phrase becomes ``open``.
- **Whole level** (``repair.whole_level_rounds``): validated here as ``generate_level.py`` will; a failure inside a
  cube stretch bans the phrase there and recomposes that stretch.

The report gets ``design`` (per stretch: phrases, notes, checks) and a trajectory-style log per cube stretch so
``scripts/traj_eval.py`` can judge the level.
"""
from __future__ import annotations

import bisect
import random

import numpy as np

from gdmaker.generate.baseline import Segment
from gdmaker.generate.design import cube as dcube
from gdmaker.generate.design import ship as dship
from gdmaker.generate.design import director
from gdmaker.generate.templates import GRID, obj
from gdmaker.generate.trajectory.generator import TrajectoryGenerator
from gdmaker.ir.model import LevelIR, default_header_extra, new_level_settings
from gdmaker.validate import validate, validate_quick


def _bad_x(rep, shift: float = 0.0) -> float | None:
    # Without a successful path the structural scan cannot tell a bed under a platform
    # from an unavoidable run of spikes. Repair near the failed search instead.
    if rep.verdict != "pass":
        x = rep.search.get("max_x")
        if x is not None:
            return float(x) - shift
        if rep.death is not None:
            return rep.death.x - shift
    for v in rep.violations:
        if " at x=" in v:
            return float(v.split(" at x=")[1].split()[0]) - shift
    return rep.death.x - shift if rep.death else None


def widen_near(phrases, bad, over):
    """Keep the flight pattern away from a failed join and loosen its nearest three phrases."""
    if not phrases:
        return
    col = bad / GRID
    j = min(range(len(phrases)), key=lambda i: max(0, phrases[i]["cols"][0] - col,
                                                   col - phrases[i]["cols"][1]))
    for i in range(max(0, j - 1), min(j + 2, len(phrases))):
        q = phrases[i]
        over[i] = (q["kind"] if q["gap"] < 6 else "open", min(6, q["gap"] + 1))


class DesignGenerator(TrajectoryGenerator):
    def __init__(self, tl, cfg: dict, seed: int = 0):
        super().__init__(tl, cfg, seed)
        self.design_log: dict[int, dict] = {}
        self.banned: dict[int, set] = {}
        self.ship_overrides: dict[int, dict] = {}
        ts = np.arange(0.0, float(tl.duration) + 0.25, 0.25)
        vals = np.array([tl.intensity(float(t)) for t in ts])
        self._ts, self._sorted = ts, np.sort(vals)
        self._vals = vals
        beats = [float(b) for b in tl.beats]
        self.beat_s = float(tl.beat_period)
        self.beat_cols = [(self.x(b) - GRID / 2) / GRID for b in beats]

    # ---- the song, in columns -----------------------------------------------------------------------------

    def energy(self, col: float) -> float:
        """Loudness at a column, ranked within the song (0 = quietest, 1 = loudest), smoothed over 2 s."""
        t = (col * GRID + GRID / 2) / self.v
        i = int(np.clip(np.searchsorted(self._ts, t), 0, len(self._ts) - 1))
        w = self._vals[max(0, i - 4):i + 5].mean()
        return float(bisect.bisect_left(self._sorted.tolist(), w)) / max(1, len(self._sorted))

    def ctx(self) -> dcube.Context:
        return dcube.Context(energy=self.energy, beat_cols=self.beat_cols, beat_len=self.beat_s * self.v / GRID)

    # ---- cube ---------------------------------------------------------------------------------------------

    def cube_stretch(self, seg: Segment, first: bool, last: bool, k: int) -> None:
        p = seg.plan
        x_start = self.x(p.t0) + (GRID * 3 if first else GRID * 2)
        x_end = self.x(p.t1 - 0.5) if last else self.x(p.t1) - GRID * 5
        c_start, c_end = int(x_start // GRID) + 1, int(x_end // GRID)
        log = {"t0": p.t0, "t1": p.t1, "repairs": [], "notes": []}
        banned = self.banned.setdefault(k, set())
        for rnd in range(self.cfg["repair"]["max_rounds"] + 1):
            choices = []
            callback = next((v["selection"]["motif"] for i, v in sorted(self.design_log.items())
                             if i < k and p.cluster is not None and v.get("cluster") == p.cluster
                             and v.get("selection", {}).get("motif")), None)
            for j in range(self.cfg.get("design", {}).get("candidates", 1)):
                rng = random.Random(self.seed * 1000 + k * 17 + rnd + j * 1000003)
                candidate = dcube.compose(c_start, c_end, self.ctx(), rng, self.speed, banned=frozenset(banned))
                cue = self.cfg["design"].get("cues", {}).get(str(k)) if "design" in self.cfg else None
                stats = director.describe(candidate.phrases, self.energy, self.ctx().beat_len, callback, cue)
                complete = bool(candidate.phrases and candidate.phrases[-1].row_out == 0
                                and c_end - candidate.phrases[-1].c1 < 6)
                choices.append((complete, stats, candidate))
            _, selected, res = max(choices, key=lambda item: (item[0], item[1]["score"]
                                                              if item[1]["score"] is not None else -999))
            log.update(cluster=p.cluster, selection=selected, alternatives=[s for _, s, _ in choices])
            seg.fixed = [o for ph in res.phrases for o in ph.objects()]
            seg.placed = []
            sub, shift = self._sub_level(seg)
            rep = validate(sub, band=self.cfg["band"], expected_route=[("cube", False, self.speed)], time_limit=600)
            seg.report = rep
            if rnd == 0 and k not in self.design_log:
                self.first_pass.append(rep.playable)
            log["notes"] = res.notes[-20:]
            if rep.playable or rnd == self.cfg["repair"]["max_rounds"]:
                break
            bad = _bad_x(rep, shift)
            ph = next((q for q in res.phrases if bad is not None and dcube.cx(q.c0) - GRID <= bad < dcube.cx(q.c1)), None)
            if ph is None:
                break
            banned.add((ph.c0, ph.pattern))
            log["repairs"].append(f"banned {ph.pattern} at col {ph.c0}: {rep.reasons[0][:90] if rep.reasons else ''}")
        self._finish_log(k, p, res, rep, log)
        self._phrases = {**getattr(self, "_phrases", {}), k: res.phrases}

    def _finish_log(self, k, p, res, rep, log) -> None:
        presses = [a / 240.0 for a, _ in rep.presses] if rep.verdict == "pass" else []
        sub_t0 = p.t0  # presses of the stretch level are in its own time; map by x below
        log.update({
            "phrases": [q.log() for q in res.phrases],
            "patterns": [q.pattern for q in res.phrases],
            "rows_used": sorted({q.row_out for q in res.phrases} | {q.row_in for q in res.phrases}),
            "playable": rep.playable,
        })
        self.design_log[k] = log
        # a trajectory-style log for traj_eval (T3: longest stretch without a press): presses from the phrase checks
        xs = sorted(x for q in res.phrases if q.check for x in q.check.presses_x)
        traj = {"t0": p.t0, "t1": p.t1, "pieces": [{"t": round(x / self.v, 3), "how": "design"} for x in xs],
                "dropped": [], "repairs": log["repairs"], "playable": rep.playable}
        if k in self._log_at:
            self.trajectory_log[self._log_at[k]] = traj
        else:
            self._log_at[k] = len(self.trajectory_log)
            self.trajectory_log.append(traj)

    # ---- ship ---------------------------------------------------------------------------------------------

    def ship_stretch(self, seg: Segment, k: int | None = None) -> None:
        p = seg.plan
        xp, xe = self.x(p.t0), self.x(p.t1)
        cp, ce = int(xp // GRID), int(xe // GRID)
        over = self.ship_overrides.setdefault(k, {})
        log = {"t0": p.t0, "t1": p.t1, "repairs": []}
        route = [("cube", False, self.speed), ("ship", False, self.speed), ("cube", False, self.speed)]
        for rnd in range(self.cfg["repair"]["max_rounds"] + 1):
            rng = random.Random(self.seed * 1000 + 500 + (k or 0) * 17)
            cue = self.cfg.get("design", {}).get("cues", {}).get(str(k))
            def ship_energy(col):
                base = self.energy(col)
                if cue and col < cp + 8 * self.beat_s * self.v / GRID:
                    return .75 * base + .25 * min(1., cue["vertical_blocks"] / 5.)
                return base
            des = dship.design(cp + 3, ce - 6, self.beat_s * self.v / GRID, ship_energy, rng, overrides=over)
            f = []
            f += [obj("block", xp + GRID * d, 3) for d in range(-4, 2)]          # no jumping over the portal
            f.append(obj("ship_portal", xp, 1))
            for (c, r), what in sorted(des.cells.items()):
                x = c * GRID + GRID / 2
                f.append(obj("block", x, r) if what == "block" else
                         obj("spike", x, r, rotation=180.0 if what == "hang" else 0.0))
            # a wall two blocks thick brings the ship down to the cube portal (rows 3 to the top: no corridor ceiling here)
            f += [obj("block", xe + GRID * d, r) for d in range(0, 2) for r in range(3, dship.TOP + 1)]
            f.append(obj("cube_portal", xe, 1))
            seg.fixed, seg.placed = f, []
            sub, shift = self._sub_level(seg)
            rep = validate_quick(sub, band=self.cfg["band"], expected_route=route, time_limit=600)
            seg.report = rep
            if rnd == 0:
                self.first_pass.append(rep.playable)
            if rep.playable or rnd == self.cfg["repair"]["max_rounds"]:
                break
            bad = _bad_x(rep, shift)
            col = None if bad is None else int(bad // GRID)
            i = next((j for j, q in enumerate(des.phrases) if col is not None and q.c0 - 1 <= col < q.c1 + 1), None)
            if i is None:
                # no place named: open the whole thing up a little
                for j, q in enumerate(des.phrases):
                    over[j] = (q.kind, q.gap + 1)
                log["repairs"].append(f"widened every phrase: {rep.reasons[0][:90] if rep.reasons else ''}")
                continue
            q = des.phrases[i]
            over[i] = ("open", 6) if q.gap >= 5 else (q.kind, q.gap + 1)
            log["repairs"].append(f"phrase {i} ({q.kind}, gap {q.gap}) -> {over[i]}: "
                                  f"{rep.reasons[0][:90] if rep.reasons else ''}")
        log.update(des.log())
        log["hazards"] = sum(kind != "block" for kind in des.cells.values())
        log["playable"] = rep.playable
        self.design_log[k] = {"mode": "ship", **log}

    # ---- whole level --------------------------------------------------------------------------------------

    def build(self, plan):
        self.checked_base = None
        segs = []
        for k, p in enumerate(plan):
            if getattr(self, "progress", None):
                self.progress(k + 1, len(plan), p.mode)
            seg = Segment(p, self.x(p.t0), self.x(p.t1))
            if p.mode == "ship":
                self.ship_stretch(seg, k)
            else:
                self.cube_stretch(seg, first=k == 0, last=k == len(plan) - 1, k=k)
            segs.append(seg)

        def assemble():
            objects = sorted((o for s in segs for o in s.objects()), key=lambda o: (o.x, o.y))
            return LevelIR(settings=new_level_settings(start_speed=self.speed), objects=objects,
                           header_extra=default_header_extra())

        level = assemble()
        for repair_round in range(self.cfg["repair"].get("whole_level_rounds", 0)):
            if getattr(self, "progress", None):
                self.progress(len(plan), len(plan), f"checking joins, round {repair_round + 1}")
            rep = validate_quick(level, band=self.cfg["band"], expected_route=self.expected_route(plan), time_limit=900)
            if rep.playable:
                self.checked_base = rep
                break
            bad = _bad_x(rep)
            k = next((i for i, p in enumerate(plan) if self.x(p.t0) <= (bad if bad is not None else -1.0) < self.x(p.t1)),
                     None)
            if k is None:
                self.whole_level_repairs.append(f"not repairable here: {rep.summary()[:120]}")
                break
            p = plan[k]
            if p.mode == "ship":
                self.whole_level_repairs.append(f"ship stretch {k}: {rep.summary()[:100]}")
                over = self.ship_overrides.setdefault(k, {})
                phrases = self.design_log[k]["phrases"]
                if not phrases:
                    break
                widen_near(phrases, bad, over)
                segs[k] = Segment(p, self.x(p.t0), self.x(p.t1))
                self.ship_stretch(segs[k], k)
            else:
                phs = getattr(self, "_phrases", {}).get(k, [])
                ph = next((q for q in phs if dcube.cx(q.c0) - GRID <= bad < dcube.cx(q.c1)), None)
                if ph is None:
                    self.whole_level_repairs.append(f"cube stretch {k}, no phrase at x={bad:.0f}: {rep.summary()[:100]}")
                    break
                self.banned.setdefault(k, set()).add((ph.c0, ph.pattern))
                self.whole_level_repairs.append(f"cube stretch {k}: banned {ph.pattern} at col {ph.c0}: "
                                                f"{rep.reasons[0][:80] if rep.reasons else ''}")
                segs[k] = Segment(p, self.x(p.t0), self.x(p.t1))
                self.cube_stretch(segs[k], first=k == 0, last=k == len(plan) - 1, k=k)
            level = assemble()
        return level, segs
