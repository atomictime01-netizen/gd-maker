"""Cube sections built from the pattern library (M5a): real-level chunks placed on the music.

The plan, the ship sections, the repair loop and the final validation are the M3 baseline's
(gdmaker.generate.baseline). Only *what* is put on each musical hit changes: instead of one of five
hand-written templates, a chunk cut from a real level and measured in the simulator
(gdmaker.generate.patterns).

How a pattern is placed on a hit at time t:
- its **first press** is aimed at t;
- every further press is matched to the nearest beat or half-beat. Those can't all be exact: the distances
  between a chunk's presses are fixed, the song's grid is not. So the whole chunk is shifted by one amount
  that centres the errors, and it is only used if every press then lies within ``sync_tolerance_ms`` of its
  grid time and well inside its own timing window. A single-press chunk always fits exactly;
- its footprint (from the first press or left edge to the landing, plus ``landing_blocks``) must not come
  closer than ``min_gap_blocks`` to its neighbours.

Which pattern: drawn at random (seeded) from a size class chosen by the hit (off-beats: small; the biggest
downbeat hits: big; the rest: medium), weighted towards chunks many creators used and away from chunks already
used in this level.

**Scenery.** About half of the library needs no press at all: blocks the cube runs under or along, pads that
carry it over something. After the press obstacles and the gap fills are in place, a few of these are put into
the free stretches, left edge on a beat (``scenery.per_10s``). They make a section look built without adding
taps; they never count as "something to play" for the no-empty-stretch rule, which is settled before them.

**Generated chunks (M5b).** With ``cube.patterns.generated`` set, chunks produced by the trained chunk model
and passed by the simulator join the pools. They are new shapes, so the 3-creator rule does not apply; instead
each must share at most ``max_similarity`` of its cells with any real chunk built by fewer than 3 creators.

Originality rule (MODEL_DESIGN, M5a measure 6): a chunk found in at most ``attributable_max_levels`` training
levels counts against those levels; no training level may supply more than ``per_source_max`` chunks, nor two
chunks in a row.
"""
from __future__ import annotations

from collections import Counter
from pathlib import Path

import numpy as np

from gdmaker import boundaries
from gdmaker.generate.baseline import Generator, Placed, Segment
from gdmaker.generate.patterns import GRID, Pattern, load_library
from gdmaker.ir import taxonomy
from gdmaker.music import MusicTimeline

PREFIX = "pattern:"


class PatternGenerator(Generator):
    def __init__(self, tl: MusicTimeline, cfg: dict, seed: int = 0, root: Path | None = None,
                 library: tuple[Pattern, ...] | None = None):
        super().__init__(tl, cfg, seed)
        pc = self.pc = cfg["cube"]["patterns"]
        library_is_file = library is None
        if library is None:
            path = Path(pc["library"])
            path = path if path.is_absolute() else (root or Path.cwd()) / path
            self.library_path = str(path)
            library = load_library(path)
        self._all_patterns = tuple(library)       # terrain mode also uses pieces wider than max_cols
        allowed = [p for p in library if p.cols <= pc["max_cols"] and p.n_creators >= pc.get("min_creators", 1)]
        # Chunks a model generated (M5b) are nobody's design, so the creator rule does not apply to them. They
        # are only taken when they are not close to a real chunk that few creators built (``max_similarity``).
        gen = pc.get("generated")
        self.generated: set[str] = set()
        if gen and library_is_file:
            gpath = Path(gen["library"])
            gpath = gpath if gpath.is_absolute() else (root or Path.cwd()) / gpath
            extra = [p for p in load_library(gpath) if p.cols <= pc["max_cols"] and p.similarity is not None
                     and p.similarity <= gen["max_similarity"] and len(p.cells) >= gen.get("min_objects", 1)]
            self.generated = {p.pid for p in extra}
            have = {p.pid for p in allowed}
            allowed += [p for p in extra if p.pid not in have]
        usable = [p for p in allowed if 1 <= len(p.presses) <= pc["max_presses"]]
        scenery = [p for p in allowed if not p.presses] if pc.get("scenery", {}).get("per_10s") else []
        self.by_pid = {p.pid: p for p in usable + scenery}
        self.pools = {
            "small": [p for p in usable if p.cols <= 2 and len(p.presses) == 1],
            "medium": [p for p in usable if p.cols <= pc["medium_max_cols"]],
            "big": [p for p in usable if p.cols >= 3],
            "scenery": scenery,
        }
        self.uses: Counter = Counter()             # pattern ID -> times used in this level
        self.source_uses: Counter = Counter()      # training level ID -> attributable chunks used
        self._last_sources: frozenset = frozenset()
        self._grid_times = np.array([t for t, _, _ in self._grid], float)
        self._window = (0.0, tl.duration)

    # ---- one pattern on one hit --------------------------------------------------------------------------

    def _align(self, pat: Pattern, t: float) -> tuple[float, tuple[float, ...]] | None:
        """(x of the left edge, target time per press) with the first press aimed at t, or None if it can't sync."""
        t_lo, t_hi = self._window
        targets, errs = [t], [0.0]
        for p in pat.presses[1:]:
            ti = t + (p - pat.presses[0]) / self.v
            g = float(self._grid_times[int(np.argmin(np.abs(self._grid_times - ti)))])
            if g in targets or not (t_lo <= g <= t_hi):
                return None
            targets.append(g)
            errs.append(ti - g)
        shift = -(max(errs) + min(errs)) / 2.0
        margin = self.pc["window_margin_ms"]
        for e, w in zip(errs, pat.windows_ms):
            off_ms = abs(e + shift) * 1000.0
            if off_ms > self.pc["sync_tolerance_ms"] or off_ms > w / 2.0 - margin:
                return None
        return self.x(t + shift) - pat.presses[0], tuple(targets)

    def _place_pattern(self, pat: Pattern, t: float) -> Placed | None:
        if not pat.presses:                        # scenery: nothing to sync, its left edge goes on the beat
            anchor = self.x(t) - pat.left
            return Placed(PREFIX + pat.pid, anchor, t, pat.place(anchor), kind="scenery", x_from=anchor + pat.left,
                          x_to=anchor + pat.length + GRID * self.pc["landing_blocks"], targets=(), pid=pat.pid)
        al = self._align(pat, t)
        if al is None:
            return None
        anchor, targets = al
        return Placed(PREFIX + pat.pid, anchor, t, pat.place(anchor),
                      x_from=anchor + min(pat.left, pat.presses[0]),
                      x_to=anchor + pat.length + GRID * self.pc["landing_blocks"], targets=targets, pid=pat.pid)

    def _place(self, name: str, tb: float) -> Placed | None:
        if name.startswith(PREFIX):
            pat = self.by_pid.get(name[len(PREFIX):])
            return self._place_pattern(pat, tb) if pat else None
        return super()._place(name, tb)

    # ---- choosing ----------------------------------------------------------------------------------------

    def _attributable(self, pat: Pattern) -> frozenset:
        return frozenset(pat.sources) if pat.n_levels <= self.pc["attributable_max_levels"] else frozenset()

    def _blocked(self, pat: Pattern) -> bool:
        src = self._attributable(pat)
        return bool(src & self._last_sources) or any(self.source_uses[s] >= self.pc["per_source_max"] for s in src)

    def _weight(self, pat: Pattern) -> float:
        creators = self.pc["generated"]["weight_as_creators"] if pat.pid in self.generated else pat.n_creators
        return creators ** self.pc["commonness_power"] / (1.0 + self.uses[pat.pid]) ** self.pc["repeat_penalty"]

    def _count(self, placed: Placed) -> None:
        if placed.pid is None:
            return
        pat = self.by_pid[placed.pid]
        self.uses[pat.pid] += 1
        src = self._attributable(pat)
        for s in src:
            self.source_uses[s] += 1
        self._last_sources = src

    def _draw(self, klass: str, t: float, accept) -> Placed | None:
        """Up to ``tries`` weighted draws from a size class; the first that syncs and that ``accept`` takes."""
        pool = [p for p in self.pools[klass] if not self._blocked(p)]
        weights = [self._weight(p) for p in pool]
        for _ in range(self.pc["tries"]):
            if not pool:
                return None
            j = self.rng.choices(range(len(pool)), weights)[0]
            pat = pool.pop(j)
            weights.pop(j)
            placed = self._place_pattern(pat, t)
            if placed is not None and accept(placed):
                return placed
        return None

    def _place_fill(self, t: float) -> Placed | None:
        return self._draw("small", t, lambda _placed: True) or super()._place_fill(t)

    # ---- a cube segment ----------------------------------------------------------------------------------

    def cube_segment(self, seg: Segment, first: bool, last: bool) -> None:
        if self.cfg["cube"].get("placement") != "patterns":
            return super().cube_segment(seg, first, last)
        p, c, a = seg.plan, self.cfg["cube"], self.cfg["cube"]["accents"]
        t_start = p.t0 + (self.cfg["lead_in_s"] if first else self.cfg["after_portal_s"])
        t_end = p.t1 - (0.5 if last else self.cfg["before_portal_s"])
        x_end = self.x(t_end)
        self._window = (t_start, t_end)
        grid = self._grid
        g0 = next((k for k, (t, _, _) in enumerate(grid) if t >= t_start), len(grid))

        # The easy band limits orbs + pads per second (gdmaker.boundaries). That violation has no position, so
        # the repair loop could not fix it: stay under 85% of the limit while placing.
        boost_budget = 0.85 * boundaries.load(self.cfg["band"])["structure"]["max_orbs_pads_per_s"] * (p.t1 - p.t0)

        def boosts(placed: Placed) -> int:
            return sum(1 for o in placed.objects if taxonomy.category(o.id) in ("orb", "pad"))

        def fits(placed: Placed) -> bool:
            if sum(boosts(q) for q in seg.placed) + boosts(placed) > boost_budget and boosts(placed):
                return False
            return self._fits(placed, seg.placed, seg.x0, x_end)

        def add(placed: Placed) -> None:
            seg.placed.append(placed)
            self._count(placed)

        def finish() -> None:
            n = len(seg.placed)
            self._fill_gaps(seg, t_start, t_end, x_end)
            for q in seg.placed[n:]:
                self._count(q)
            sc = self.pc.get("scenery", {})
            budget = int(sc.get("per_10s", 0) * (t_end - t_start) / 10.0)
            beats = [t for t, _, off in grid if not off and t_start <= t <= t_end]
            self.rng.shuffle(beats)
            for t in beats:                        # scenery last: it must not change where the taps are
                if budget <= 0:
                    break
                placed = self._draw("scenery", t, fits)
                if placed:
                    add(placed)
                    budget -= 1
            seg.placed.sort(key=lambda q: q.x0)

        if a.get("reuse_patterns") and p.cluster and p.cluster in self.patterns:
            for off, name in self.patterns[p.cluster]:
                if g0 + off >= len(grid) or grid[g0 + off][0] > t_end:
                    break
                placed = self._place(name, grid[g0 + off][0])
                if placed and fits(placed):
                    add(placed)
            finish()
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
                continue
            down = not off and round(t, 4) in downbeats
            score = (acc + a["kick_weight"] * low + (a["downbeat_bonus"] if down else 0.0)
                     - (a["offbeat_penalty"] if off else 0.0))
            cands.append((score, t, off, down))
        if not cands:
            finish()
            return
        big_cut = float(np.quantile([s for s, *_ in cands], a["big_move_quantile"]))

        if p.drop_at_start and c.get("pad_on_drops"):
            first_down = next((t for t, _, off in grid[g0:] if not off and round(t, 4) in downbeats and t <= t_end), None)
            if first_down is not None:
                pad = self._place("pad_over", first_down)
                if pad and fits(pad):
                    add(pad)

        for score, t, off, down in sorted(cands, key=lambda c_: (-c_[0], c_[1])):
            near = sum(1 for q in seg.placed for tt in q.press_targets() if abs(tt - t) < a["window_s"] / 2)
            if near >= self._target_taps_per_s(t) * a["window_s"]:
                continue
            if off or p.intensity < self.pc["quiet_intensity"]:
                classes = ["small"]
            elif down and score >= big_cut:
                classes = ["big", "medium", "small"]
            else:
                classes = ["medium", "small"]
            placed = None
            for klass in classes:
                placed = self._draw(klass, t, fits)
                if placed:
                    break
            if placed is None:
                placed = self._place("spike", t)
                if placed is None or not fits(placed):
                    continue
            add(placed)
        seg.placed.sort(key=lambda q: q.x0)
        if p.cluster:
            self.patterns[p.cluster] = [(self._grid_index(q.beat_t) - g0, q.template) for q in seg.placed]
        finish()
