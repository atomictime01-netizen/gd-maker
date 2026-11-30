"""Copy mode (M5, D-018): cube stretches filled with real sections from rated levels, pasted onto the song.

Why: nothing the project generated looked like a real level (run R, M5_REDESIGN §18), and terrain mode stays
sparse because it only has a few thousand short pieces. The section dataset holds whole real stretches, each
played in the simulator with the presses a comfortable player makes (scripts/build_sections.py). The developer
(2026-11-29) asked to copy those instead of generating, with three rules:

- at the song's **important beats**, choose and place pieces so that a press lands on the beat;
- where the music has no important beats, still put a copied piece there: **never bare**;
- **mix**: no two pieces in a level come from the same source level, and the level must stay playable.

How a cube stretch is filled (left to right, back to back):

1. *Candidates* come from ``copy_index.json.gz`` (scripts/build_copy_index.py). A piece starts where its
   section starts (the player's entry height) or where the player stands with the button up (a *rest*), and
   ends at a rest, so two pieces always meet with the player standing.
2. *Height.* The piece is shifted up or down so its entry height is the height the player stands at now. If the
   player touched the ground in the original, the ground is rebuilt under the piece as one stretched block (that
   floor is what the piece is played on; nothing else is added). A piece is never shifted so far down that the
   player would reach the real ground, nor so high that the player leaves ``max_height_blocks``.
3. *Music.* For a sample of candidates and a few start offsets each (up to ``max_gap_s`` of flat floor first),
   the press times are scored against the song's grid: important beats hit, other hits hit, presses off the
   grid, important beats inside the piece left without a press, the gap, and the press density against what the
   music asks for (same target as the pattern modes). The best scores per second win, with a seeded draw among
   the top few for variety.
4. *Validation.* The stretch is validated (band ``sm``). Where the player dies or a limit is broken, the piece
   there is banned and the stretch is laid again from that piece on (earlier slots draw the same candidates, so
   they come out the same). After ``retries`` the stretch is cut before the failing piece.

Every copied piece keeps its real layout: rectangles (stretched blocks, keys 128/129) and the objects, with
hazards written as the allow-listed spike that has the same hitbox. Nothing is invented. The source levels are
never redistributed; a level made this way is for the developer's own use (D-015, D-018).
"""
from __future__ import annotations

import gzip
import json
import random
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np

from gdmaker import boundaries
from gdmaker.generate.baseline import Generator, Placed, Segment
from gdmaker.ir import taxonomy
from gdmaker.ir.model import LevelIR, LevelObject, default_header_extra, new_level_settings
from gdmaker.music import MusicTimeline
from gdmaker.sync import AimedReport, tap_windows
from gdmaker.generate.templates import GRID, obj
from gdmaker.validate import validate, validate_quick

GROUND_Y = 105.0              # world y of a cube standing on the ground [VERIFIED gd-levelgen collide.py:165]
HEAD = 30.0                   # content kept before a piece's start: the floor under the player's feet
SCALE_KEYS = frozenset({"128", "129"})


@dataclass(frozen=True)
class Piece:
    """One way to cut a section of the index: from ``a`` to ``b`` (units from the section start)."""
    key: str                  # "<level id>:<section index>:<a>"
    source: int               # source level (a copy counts as its original)
    level_id: int
    creator: str
    stars: int
    a: float
    b: float
    y_in: float               # world y where the player stands at a
    y_out: float              # ... and at b
    presses: tuple[tuple[float, float, int], ...]     # (x from a, window ms, ticks held)
    path_lo: float            # lowest / highest world y of the player's centre over the whole section
    path_hi: float
    touches_ground: bool
    section: int              # index into CopyGenerator.sections
    lead: float               # units from a to the first thing to react to (object, rectangle edge, press)
    inner: float              # longest stretch inside the piece with nothing to react to
    trail: float              # units from the last thing to react to until b
    rich: float = 0.0         # rectangles and objects within the player's reach, per second of the piece

    @property
    def length(self) -> float:
        return self.b - self.a


UNITS_PER_S = taxonomy.UNITS_PER_SECOND["1x"]     # the index holds 1x sections only


def _items(s: dict, a: float, b: float) -> int:
    """Rectangles and objects of the section that lie in the piece (the index keeps only those within reach)."""
    return (sum(1 for r in s["rects"] if r[2] > a and r[0] < b) + sum(1 for o in s["objects"] if a <= o[1] < b))


def _empties(s: dict, a: float, b: float) -> tuple[float, float, float]:
    """(lead, longest inner gap, trail) in units: stretches of the piece with nothing to react to.

    Something to react to = a press, a hazard, orb or pad, or the end of a rectangle that stands in the player's
    way there: its height range overlaps the player's body (and one block above it) in that column of the
    recorded path. A floor the player only runs along (its top at the player's feet) does not count: the first
    c2 levels had 6 to 8 s "pieces" that were a row of pillars under the player's feet, or nothing at all."""
    ev = {o[1] for o in s["objects"] if a <= o[1] <= b} | {p[0] for p in s["presses"] if a <= p[0] <= b}
    band = s.get("path_band")
    for x0, y0, x1, y1 in s["rects"]:
        for x in (x0, x1):
            if not (a < x < b):
                continue
            if band:
                lo, hi = band[min(max(int(x // 30.0), 0), len(band) - 1)]
                # world y = level y + 90; body = centre -15..+15, plus one block of headroom
                if not (y1 + 90.0 > lo - 14.0 and y0 + 90.0 < hi + 45.0):
                    continue
            ev.add(x)
    ev = sorted(ev)
    if not ev:
        return b - a, b - a, b - a
    inner = max((q - p for p, q in zip(ev, ev[1:])), default=0.0)
    return ev[0] - a, inner, b - ev[-1]


def load_pieces(path: Path, min_len: float, max_len: float, max_starts: int = 3) -> tuple[list[dict], list[Piece]]:
    with gzip.open(path, "rt", encoding="utf-8") as f:
        sections = json.load(f)["sections"]
    pieces = []
    for k, s in enumerate(sections):
        starts = [(0.0, float(s["spawn_y"]))] + [(r[0], r[2]) for r in s["rests"] if r[0] >= HEAD]
        lo, hi = s["path_y"]
        for a, y_in in starts[:max_starts]:
            for r in s["rests"]:
                b = r[1]
                if not (min_len <= b - a <= max_len):
                    continue
                pr = tuple((p[0] - a, p[2], int(p[1])) for p in s["presses"] if a <= p[0] < b)
                pieces.append(Piece(f"{s['level_id']}:{s['key'].split(':')[1]}:{a:g}", int(s["source"]),
                                    int(s["level_id"]), s["creator"], int(s["stars"]), a, b, y_in, r[2], pr,
                                    lo, hi, lo <= GROUND_Y + 0.5, k, *_empties(s, a, b),
                                    rich=_items(s, a, b) / max(1e-3, (b - a) / UNITS_PER_S)))
    return sections, pieces


class CopyGenerator(Generator):
    def __init__(self, tl: MusicTimeline, cfg: dict, seed: int = 0, root: Path | None = None,
                 index: tuple[list[dict], list[Piece]] | None = None):
        super().__init__(tl, cfg, seed)
        self.seed = seed
        cc = self.cc = cfg["cube"]["copy"]
        if index is None:
            path = Path(cc["index"])
            path = path if path.is_absolute() else (root or Path.cwd()) / path
            self.index_path = str(path)
            index = load_pieces(path, self.v * cc["min_piece_s"], self.v * cc["max_piece_s"])
        self.sections, self.pieces = index
        self.extra_ids = frozenset(cc.get("pending_ids", []))
        self.extra_keys = SCALE_KEYS
        self.used_sources: set[int] = set()
        self.copy_log: list[dict] = []
        self.ship_log: list[dict] = []
        # real sections per portal mode (scripts/build_mode_index.py); a mode without sections is not used
        self.mode_pieces: dict[str, list[dict]] = {}
        sc = cfg.get("ship", {}).get("copy")
        if cfg.get("ship", {}).get("placement") == "copy" and sc:
            for mode, rel in sc["indexes"].items():
                spath = Path(rel)
                spath = spath if spath.is_absolute() else (root or Path.cwd()) / spath
                if not spath.is_file():
                    continue
                with gzip.open(spath, "rt", encoding="utf-8") as f:
                    got = [s for s in json.load(f)["sections"] if sc["min_piece_s"] <= s["seconds"] <= sc["max_piece_s"]]
                # Tap modes (ball, spider, robot): a section the simulator plays without a single press is not
                # trusted. In 10 of the 12 spider sections the spider just runs along the bottom of its corridor,
                # one block under spikes that sit as if on a floor: the drawing has most likely lost that floor
                # (Pixelland c6). Such sections also give the player nothing to do.
                got = [s for s in got if s.get("presses") is None
                       or s["presses"] >= max(1.0, s["seconds"] * sc["min_presses_per_s"])]
                if len(got) >= sc["min_sections"]:
                    self.mode_pieces[mode] = got
        # object classes of those sections that are not on the allow-list (hitboxes from the game's object table,
        # not checked in the game by us): accepted by the validator for this level, listed in the report
        allowed = set(taxonomy.allowlist())
        self.pending_used: set[int] = set()
        self.extra_ids = frozenset(self.extra_ids | {int(o[0]) for ps in self.mode_pieces.values() for s in ps
                                                     for o in s["objects"] if int(o[0]) not in allowed})
        # Full copy (developer 2026-11-30): the exported level gets the source levels' own objects, colours
        # included; what is laid out of rectangles stays as the version the simulator validates.
        self.sources = None
        if cc.get("full_copy"):
            from gdmaker.data.source import SourceLevels
            self.sources = SourceLevels(root or Path.cwd(), cc.get("dataset", "s1"))
        self.palette: dict[tuple, int] = {}        # colour (r, g, b, opacity, blending) -> channel of the new level
        self.export_level: LevelIR | None = None
        self.export_log = {"pieces": 0, "objects": 0, "decoration": 0, "skeleton_pieces": []}
        self.aimed: list[float] = []               # music times the generator aimed a press at
        self.bad_keys: set[str] = set()            # pieces that failed validation in an earlier stretch
        self.aim_lost: list[float] = []            # ... of which the stretch's own timing windows do not hold the hit
        self._music_grid()

    # ---- the music ---------------------------------------------------------------------------------------

    def _music_grid(self) -> None:
        """Beats and half-beats with their accent score; the top share of real hits are *important*."""
        a = self.cfg["cube"]["accents"]
        downbeats = {round(float(d), 4) for d in self.tl.downbeats}
        times, score, hit = [], [], []
        for t, _, off in self._grid:
            acc, low = self.tl.accent(t), self.tl.accent_low(t)
            down = not off and round(t, 4) in downbeats
            times.append(t)
            score.append(acc + a["kick_weight"] * low + (a["downbeat_bonus"] if down else 0.0)
                         - (a["offbeat_penalty"] if off else 0.0))
            hit.append(max(acc, low) >= a["min_accent"])
        self.g_t = np.array(times, float)
        self.g_score = np.array(score, float)
        self.g_hit = np.array(hit, bool)
        real = self.g_score[self.g_hit]
        cut = float(np.quantile(real, self.cc["important_quantile"])) if len(real) else np.inf
        self.g_imp = self.g_hit & (self.g_score >= cut)
        bp = self.tl.beat_period
        self.quarters = np.sort(np.concatenate([self.g_t, self.g_t + bp / 4.0, self.g_t - bp / 4.0]))

    def important_times(self, t0: float, t1: float) -> list[float]:
        m = self.g_imp & (self.g_t >= t0) & (self.g_t <= t1)
        return [float(t) for t in self.g_t[m]]

    def _score(self, piece: Piece, x_start: float, gap_units: float) -> tuple[float, tuple[float, ...]]:
        """(score per second, music times of the presses that land on a hit) for the piece starting at x_start."""
        w = self.cc["weights"]
        tol = self.cc["sync_tolerance_ms"] / 1000.0
        t0, t1 = x_start / self.v, (x_start + piece.length) / self.v
        dur = max(t1 - t0, 1e-3)
        total, aimed, used = -w["gap_per_s"] * gap_units / self.v, [], set()
        aim_idx = []                               # which press of the piece each aimed hit belongs to
        margin = self.cc["window_margin_ms"] / 1000.0
        for i_press, (px, win, _hold) in enumerate(piece.presses):
            t = (x_start + px) / self.v
            # aimed only if the hit lies well inside the press's own timing window (as the pattern modes)
            lim = min(tol, win / 2000.0 - margin)
            j = int(np.searchsorted(self.g_t, t))
            best = None
            for k in (j - 1, j):
                if 0 <= k < len(self.g_t) and abs(self.g_t[k] - t) <= lim and (best is None or abs(self.g_t[k] - t) < abs(self.g_t[best] - t)):
                    best = k
            if best is not None and best not in used:
                used.add(best)
                if self.g_imp[best]:
                    total += w["important"] * self.g_score[best]
                    aimed.append(float(self.g_t[best]))
                    aim_idx.append(i_press)
                elif self.g_hit[best]:
                    total += w["hit"]
                    aimed.append(float(self.g_t[best]))
                    aim_idx.append(i_press)
                continue
            q = int(np.searchsorted(self.quarters, t))
            near_q = min(abs(self.quarters[k] - t) for k in (q - 1, q) if 0 <= k < len(self.quarters))
            if near_q > tol:
                total -= w["off_grid"]
        inside = np.nonzero(self.g_imp & (self.g_t > t0 + tol) & (self.g_t < t1 - tol))[0]
        total -= w["missed_important"] * sum(self.g_score[k] for k in inside if k not in used)
        target = self._target_taps_per_s((t0 + t1) / 2.0)
        total -= w["density"] * abs(len(piece.presses) / dur - target) * dur
        return total / dur, tuple(aimed), tuple(aim_idx)

    # ---- laying one stretch ------------------------------------------------------------------------------

    def _height_ok(self, piece: Piece, h: float) -> bool:
        dy = h - piece.y_in
        top = GROUND_Y + 30.0 * self.cc["max_height_blocks"]
        return piece.path_lo + dy >= GROUND_Y - 0.5 and piece.path_hi + dy <= top

    def _boosts(self, piece: Piece) -> int:
        s = self.sections[piece.section]
        return sum(1 for o in s["objects"] if piece.a - HEAD <= o[1] < piece.b
                   and taxonomy.category(o[0]) in ("orb", "pad"))

    def _choose(self, rng: random.Random, x: float, h: float, x_end: float, banned: set[str],
                taken: set[int], boost_left: float, trail: float) -> tuple[Piece, float, tuple[float, ...], float] | None:
        """``trail``: units with nothing to react to at the end of what is already laid (never bare: a piece,
        the floor before it and that tail together stay under ``max_empty_s``)."""
        cc = self.cc
        max_gap = self.v * cc["max_gap_s"]
        max_empty = self.v * cc["max_empty_s"]
        room = x_end - x
        pool = [p for p in self.pieces if p.length <= room and p.key not in banned and p.key not in self.bad_keys
                and max(p.lead, p.inner, p.trail) <= max_empty
                and trail + p.lead <= max_empty and p.source not in taken and p.source not in self.used_sources
                and p.stars <= cc.get("max_stars", 10)
                and (not p.presses or min(w for _x, w, _h in p.presses) >= cc.get("min_window_ms", 0))
                and self._height_ok(p, h)]
        if not pool:
            return None
        sample = rng.sample(pool, min(len(pool), cc["candidates"]))
        scored = []
        for p in sample:
            if self._boosts(p) > boost_left:
                continue
            starts = {0.0}
            for px, _win, _hold in p.presses[:2]:
                t_lo, t_hi = (x + px) / self.v, (x + px + max_gap) / self.v
                for k in np.nonzero((self.g_t >= t_lo) & (self.g_t <= t_hi) & self.g_hit)[0][:6]:
                    starts.add(round(self.v * self.g_t[k] - px - x, 2))
            for gap in starts:
                if gap < 0 or gap > max_gap or x + gap + p.length > x_end or trail + gap + p.lead > max_empty:
                    continue
                s, aimed, aim_idx = self._score(p, x + gap, gap)
                # longer pieces are preferred a little: fewer joins, more of each real stretch
                s += cc["weights"]["length_per_s"] * p.length / self.v
                # ... and so are pieces with more built around the player: a real stretch of single spikes far
                # apart is a copy too, but the developer asked for levels that look like the rated ones
                s += cc["weights"]["rich"] * min(1.0, p.rich / cc["rich_items_per_s"])
                scored.append((s, gap, p, aimed, aim_idx))
        if not scored:
            return None
        scored.sort(key=lambda r: -r[0])
        top = scored[:cc["top_k"]]
        weights = [np.exp((r[0] - top[0][0]) / cc["temperature"]) for r in top]
        s, gap, p, aimed, aim_idx = rng.choices(top, weights)[0]
        return p, gap, (aimed, aim_idx), s

    def _paste(self, piece: Piece, x0: float, h: float) -> list[LevelObject]:
        """The piece's content at level x0 (where the player is at its start), shifted to stand at height h."""
        s = self.sections[piece.section]
        dy = h - piece.y_in
        dx = x0 - piece.a
        out: list[LevelObject] = []
        for rx0, ry0, rx1, ry1 in s["rects"]:
            rx0, rx1 = max(rx0, piece.a - HEAD), min(rx1, piece.b)
            ry0, ry1 = max(ry0 + dy, 0.0), ry1 + dy
            if rx1 - rx0 < 0.25 or ry1 - ry0 < 0.25:
                continue
            out += rect_objects(rx0 + dx, ry0, rx1 + dx, ry1)
        for oid, ox, oy, rot, fx, fy, extra in s["objects"]:
            if not (piece.a - HEAD <= ox < piece.b) or oy + dy < 0:
                continue
            out.append(LevelObject(int(oid), ox + dx, oy + dy, float(rot), bool(fx), bool(fy),
                                   tuple((k, v) for k, v in extra)))
        if dy > 0.25 and piece.touches_ground:          # the ground the piece was played on, rebuilt as a floor
            out += _own(rect_objects(x0 - HEAD, 0.0, x0 + piece.length, dy))
        return out

    def _lay(self, seg: Segment, seg_no: int, x_start: float, x_end: float, banned: set[str],
             boost_budget: float) -> list[dict]:
        """Lay pieces from x_start to x_end. Returns the slots: piece, x, height before, gap, aimed times."""
        slots = []
        x, h = x_start, GROUND_Y
        # The flat run-in after a portal (or the level start) counts as the first empty tail; the first piece may
        # add up to half a second to it on top of max_empty_s.
        trail = max(0.0, x_start - seg.x0 - 0.45 * self.v)
        taken: set[int] = set()
        boosts = 0
        self._stops = getattr(self, "_stops", [])
        for slot in range(200):
            rng = random.Random(f"{self.seed}:{seg_no}:{slot}")
            got = self._choose(rng, x, h, x_end, banned, taken, boost_budget - boosts, trail)
            if got is None and trail > 0:
                # Nothing fits behind the last piece's empty end: better a slightly longer quiet moment than a
                # bare rest of the stretch.
                got = self._choose(rng, x, h, x_end, banned, taken, boost_budget - boosts, 0.0)
            if got is None and h > GROUND_Y + 0.5:
                # Nothing fits at this height: the floor ends, the player drops to the ground and the next piece
                # starts there, after room to land. [ASSUMPTION: terrain mode's 2 blocks + 1.2 per sqrt(row)]
                rows = (h - GROUND_Y) / 30.0
                x, h, trail = x + 30.0 * (2.0 + 1.2 * rows ** 0.5), GROUND_Y, 0.0
                slots.append({"drop": True, "x": x, "rows": round(rows, 2)})
                continue
            if got is None:
                self._stops.append({"seg": seg_no, "x": round(x, 1), "room_s": round((x_end - x) / self.v, 2),
                                    "height_blocks": round((h - GROUND_Y) / 30.0, 2)})
                break
            p, gap, (aimed, aim_idx), score = got
            slots.append({"piece": p, "x": x + gap, "h": h, "gap": gap, "aimed": aimed, "score": round(score, 2),
                          "aim_map": dict(zip(aim_idx, aimed))})
            taken.add(p.source)
            boosts += self._boosts(p)
            x, h, trail = x + gap + p.length, h + (p.y_out - p.y_in), p.trail
        return slots

    def _build(self, seg: Segment, slots: list[dict]) -> None:
        seg.fixed, seg.placed = [], []
        for s in slots:
            if s.get("drop"):
                continue                                  # the floor just ends there
            p, x0, h = s["piece"], s["x"], s["h"]
            objs = self._paste(p, x0, h)
            if s["gap"] > 0.5 and h > GROUND_Y + 0.5:          # flat floor before the piece, at the player's height
                objs += _own(rect_objects(x0 - s["gap"] - 15.0, 0.0, x0 + 1.0, h - GROUND_Y))
            placed = Placed(f"copy:{p.key}", x0, s["aimed"][0] if s["aimed"] else x0 / self.v, objs,
                            kind="copy", x_from=x0 - HEAD, x_to=x0 + p.length, targets=s["aimed"], pid=p.key)
            placed.source = {"level_id": p.level_id, "src_x0": self.sources.section_x0(self.sections[p.section]["key"]) if self.sources else None, "a": p.a, "b": p.b,
                             "x": x0, "dy": h - p.y_in, "own": [o for o in objs if o.id == 1 and self._is_own(o, p, x0, h, s)]}
            seg.placed.append(placed)

    def _is_own(self, o: LevelObject, p: "Piece", x0: float, h: float, s: dict) -> bool:
        """Is this block one the generator added itself (the rebuilt ground under a piece, the flat floor before
        it), not part of the source section? Those stay in the exported level as plain blocks."""
        return getattr(o, "_own", False)

    def _export_cube(self, seg: Segment) -> None:
        """After a cube stretch is settled: the source's own objects for each of its pieces."""
        if self.sources is None:
            return
        for q in seg.placed:
            src = getattr(q, "source", None)
            if not src or src["src_x0"] is None:
                continue
            a0 = src["src_x0"] + src["a"]
            got = self._source_objects(src["level_id"], a0 - HEAD, src["src_x0"] + src["b"], src["x"] - a0, src["dy"],
                                       a0, src["x"])
            if got is not None:
                q.export = got + src["own"]

    def _failure_x(self, rep, shift: float) -> float | None:
        if rep.death is not None:
            return rep.death.x - shift
        for v in rep.violations:
            if " at x=" in v:
                return float(v.split(" at x=")[1].split()[0]) - shift
        if rep.verdict == "unknown":
            return rep.search["max_x"] - shift
        return None

    # ---- full copy: the source's own objects -----------------------------------------------------------------

    def _channel(self, colour) -> int | None:
        """The new level's channel for a colour; one channel per distinct colour, 1 to 999."""
        if colour is None:
            return None
        ch = self.palette.get(colour)
        if ch is None:
            if len(self.palette) >= 999:               # out of channels: the nearest colour already there
                r, g, b = colour[:3]
                return min(self.palette.items(), key=lambda kv: (kv[0][0] - r) ** 2 + (kv[0][1] - g) ** 2 + (kv[0][2] - b) ** 2)[1]
            ch = self.palette[colour] = len(self.palette) + 1
        return ch

    def _source_objects(self, level_id: int, src_from: float, src_to: float, dx: float, dy: float,
                        scene_x: float, at_x: float) -> list[LevelObject] | None:
        """The source level's objects between src_from and src_to, moved by (dx, dy), with their colours as
        channels of the new level; and colour triggers that give the background and the ground the source's
        colours from ``at_x`` on. None when the level cannot be read (the piece then keeps its rectangle version)."""
        try:
            got = self.sources.stretch(level_id, src_from, src_to)
            scene = self.sources.scene(level_id, scene_x)
        except Exception as e:  # noqa: BLE001 - one unreadable source must not stop the level; it is logged
            self.export_log["skeleton_pieces"].append({"level_id": level_id, "why": f"{type(e).__name__}: {e}"[:120]})
            return None
        out = []
        for o in got:
            if o["y"] + dy < 0.0:
                continue                                       # below the ground after the move
            extra = list(o["extra"])
            for key, col in (("21", o["main"]), ("22", o["detail"])):
                ch = self._channel(col)
                if ch is not None:
                    extra.append((key, str(ch)))
            out.append(LevelObject(int(o["id"]), o["x"] + dx, o["y"] + dy, float(o["rotation"]), bool(o["flip_x"]),
                                   bool(o["flip_y"]), tuple(extra)))
            self.export_log["decoration"] += not o["collidable"]
        for ch, (r, g, b, opacity, blending) in scene.items():
            # colour trigger: 7/8/9 colour, 10 fade time, 23 channel, 35 opacity, 17 blending
            # [REPORTED gd-levelgen render.py VisualState for 7, 8, 9, 23, 35, 17; 10 from the GD key list]
            ex = [("7", str(r)), ("8", str(g)), ("9", str(b)), ("10", "0.3"), ("23", str(ch)), ("35", f"{opacity:g}")]
            if blending:
                ex.append(("17", "1"))
            out.append(LevelObject(899, at_x, 315.0 + 30.0 * (ch - 1000), 0.0, False, False, tuple(ex)))
        self.export_log["pieces"] += 1
        self.export_log["objects"] += len(out)
        return out

    def _finish_export(self, segs: list[Segment], level: LevelIR) -> None:
        objects = []
        for s in segs:
            objects += s.fixed
            for q in s.placed:
                objects += getattr(q, "export", None) or q.objects
        objects.sort(key=lambda o: (o.x, o.y))
        header = []
        for k, v in level.header_extra:
            if k == "kS38":
                # one entry per colour, in the form of the game's own header (configs/level_header_2.2091.json)
                extra = "".join(
                    f"1_{r}_2_{g}_3_{b}_11_255_12_255_13_255_4_-1_6_{ch}" + ("_5_1" if blending else "")
                    + f"_7_{opacity:g}_15_1_18_0_8_1|"
                    for (r, g, b, opacity, blending), ch in sorted(self.palette.items(), key=lambda kv: kv[1]))
                v = (v if v.endswith("|") or not v else v + "|") + extra
            header.append((k, v))
        self.export_level = LevelIR(settings=level.settings, objects=objects, header_extra=tuple(header))
        self.export_log["colours"] = len(self.palette)

    def export_checked(self, inputs: list[bool], segs: list[Segment]) -> dict:
        """Is the exported level (the source's own objects) the level that was validated? The validated path is
        replayed on it; if the player dies, a narrow search looks for any way through. A piece where neither works
        goes back to its rectangle version, and the check runs again. Returns what happened."""
        from gdmaker import sim
        log = {"replay_of_validated_path": None, "search": None, "pieces_back_to_rectangles": []}
        for _ in range(12):
            tr = sim.replay(self.export_level, inputs)
            log["replay_of_validated_path"] = "alive" if not tr.dead else f"dies at x={tr.death_x:.0f}"
            if not tr.dead:
                return log
            out = sim.search(self.export_level, max_frontier=1000, time_limit=300, input_period=4)
            log["search"] = out.verdict
            if out.verdict == "pass":
                log["inputs"] = list(out.inputs)
                return log
            bad_x = out.max_x
            hit = [q for s in segs for q in s.placed
                   if getattr(q, "export", None) and q.x0 - 60.0 <= bad_x <= q.x1 + 60.0]
            if not hit:
                hit = [q for s in segs for q in s.placed if getattr(q, "export", None) and q.x0 <= tr.death_x <= q.x1]
            if not hit:
                log["gave_up_at_x"] = round(bad_x, 1)
                return log
            for q in hit:
                q.export = None
                log["pieces_back_to_rectangles"].append(q.pid)
            self._finish_export(segs, self.export_level)
        return log

    def build(self, plan):
        """The plan alternates cube and "ship" segments. Here: neighbouring cube segments are laid as one stretch
        (no portal between them, so the quiet seconds kept around a portal would only leave bare floor there:
        Werq c2 had 4.2 s at a cube/cube join); and every "ship" segment gets one of the portal modes that have
        real sections (``ship.copy.modes``), in a seeded order, each used once before any repeats."""
        sc = self.cfg.get("ship", {}).get("copy") or {}
        modes = [m for m in sc.get("modes", ["ship"]) if self.mode_pieces.get(m)]
        if not modes and "modes" in sc and not sc["modes"]:
            plan = [replace(p, mode="cube") for p in plan]      # the user chose no mode but the cube
        merged = []
        for p in plan:
            if merged and merged[-1].mode != "ship" and p.mode != "ship":
                merged[-1] = replace(merged[-1], t1=p.t1)
            else:
                merged.append(p)
        if modes:
            # the order depends on the song too: with the seed alone every song got the same first three modes
            random.Random(f"{self.seed}:{self.tl.duration:.2f}:modes").shuffle(modes)
            k = 0
            for i, p in enumerate(merged):
                if p.mode == "ship":
                    merged[i] = replace(p, mode=modes[k % len(modes)])
                    k += 1
        segs = []
        for k, p in enumerate(merged):
            print(f"PROGRESS {k}/{len(merged)} laying the {p.mode} stretch {p.t0:.0f}-{p.t1:.0f} s", flush=True)
            seg = Segment(p, self.x(p.t0), self.x(p.t1))
            if p.mode == "cube":
                self.cube_segment(seg, first=k == 0, last=k == len(merged) - 1)
            else:
                self.ship_segment(seg)
            self.repair(seg)
            segs.append(seg)
        self.plan_used = [s.plan for s in segs]
        objects = sorted((o for s in segs for o in s.objects()), key=lambda o: (o.x, o.y))
        level = LevelIR(settings=new_level_settings(start_speed=self.speed), objects=objects,
                        header_extra=default_header_extra())
        if self.sources is not None:
            self._finish_export(segs, level)
        return level, segs

    @staticmethod
    def modes_of(route) -> list[str]:
        """The modes a path went through, in order (gravity flips and repeats left out)."""
        out: list[str] = []
        for step in route:
            if not out or out[-1] != step[0]:
                out.append(step[0])
        return out

    def expected_modes(self, segs: list[Segment]) -> list[str]:
        out = ["cube"]
        for s in segs:
            if s.plan.mode != "cube":
                out += [s.plan.mode, "cube"]
        return out

    def cube_segment(self, seg: Segment, first: bool, last: bool) -> None:
        if self.cfg["cube"].get("placement") != "copy":
            return super().cube_segment(seg, first, last)
        p = seg.plan
        seg_no = len(self.copy_log)
        t_start = p.t0 + (self.cfg["lead_in_s"] if first else self.cfg["after_portal_s"])
        t_end = p.t1 - (0.5 if last else self.cfg["before_portal_s"])
        x_start, x_end = self.x(t_start), self.x(t_end)
        boost_budget = 0.85 * boundaries.load(self.cfg["band"])["structure"]["max_orbs_pads_per_s"] * (p.t1 - p.t0)
        route = [("cube", False, self.speed)]
        banned: set[str] = set()
        log = {"t0": round(p.t0, 1), "t1": round(p.t1, 1), "attempts": 0, "banned": [], "cut": None}
        slots: list[dict] = []
        lost: list = []
        for attempt in range(1, self.cc["retries"] + 2):
            log["attempts"] = attempt
            slots = self._lay(seg, seg_no, x_start, x_end, banned, boost_budget)
            self._build(seg, slots)
            if not slots:
                break
            sub, shift = self._sub_level(seg)
            rep = validate(sub, band=self.cfg["band"], expected_route=route, time_limit=self.cc["time_limit"],
                           extra_ids=self.extra_ids, extra_keys=self.extra_keys)
            real = [s for s in slots if "piece" in s]
            if rep.playable:
                # Are the aimed presses really on their hits here? The windows of this stretch's own comfortable
                # path, in song time (the sub-level is the stretch moved by ``shift``).
                off = shift / self.v
                confirmed, log["script"] = self._aims_by_script(sub, real, shift)
                wins = [(lo - off, hi - off) for lo, hi in tap_windows(sub, rep.inputs())]
                lost = [(s, t) for s in real for t in s["aimed"]
                        if t not in confirmed and not any(lo <= t <= hi for lo, hi in wins)]
                if not lost or attempt > self.cc["aim_retries"]:
                    break
                banned.add(lost[0][0]["piece"].key)
                log["banned"].append({"piece": lost[0][0]["piece"].key,
                                      "why": f"aimed press not on its hit at {lost[0][1]:.2f} s"})
                continue
            lost = []
            bad = self._failure_x(rep, shift)
            hit = [s for s in real if bad is not None and s["x"] - HEAD - 30.0 <= bad <= s["x"] + s["piece"].length]
            victim = hit[0] if hit else real[-1]
            banned.add(victim["piece"].key)
            self.bad_keys.add(victim["piece"].key)
            log["banned"].append({"piece": victim["piece"].key, "why": rep.summary()[:140]})
        else:
            # still failing: keep the pieces before the last failing one
            i = next((k for k, s in enumerate(slots) if "piece" in s and s["piece"].key in banned), len(slots) - 1)
            slots = slots[:i]
            log["cut"] = f"kept {len(slots)} slots"
            self._build(seg, slots)
            lost = []                                      # not measured again: counted as lost below
            self.aim_lost.extend(t for s in slots if "piece" in s for t in s["aimed"])
        self._export_cube(seg)
        drops = [s for s in slots if s.get("drop")]
        slots = [s for s in slots if "piece" in s]
        self.aim_lost.extend(t for _s, t in lost)
        log["aim_lost"] = [round(t, 3) for _s, t in lost]
        for s in slots:
            self.used_sources.add(s["piece"].source)
            self.aimed.extend(s["aimed"])
        covered = sum(s["piece"].length for s in slots)
        log.update(pieces=[{"key": s["piece"].key, "level_id": s["piece"].level_id, "source": s["piece"].source,
                            "stars": s["piece"].stars, "aimed_t": [round(t, 3) for t in s["aimed"]],
                            "x": round(s["x"], 1), "t": round(s["x"] / self.v, 2), "seconds": round(s["piece"].length / self.v, 2),
                            "presses": len(s["piece"].presses), "aimed": len(s["aimed"]), "gap_s": round(s["gap"] / self.v, 2),
                            "height_blocks": round((s["h"] - GROUND_Y) / 30.0, 2), "score": s["score"]} for s in slots],
                   drops=[{"x": d["x"], "rows": d["rows"]} for d in drops],
                   stopped=[s for s in getattr(self, "_stops", []) if s["seg"] == seg_no][-1:],
                   x_start=round(x_start, 1), x_end=round(x_end, 1),
                   covered_share=round(covered / max(1.0, x_end - x_start), 3),
                   important=self.important_times(t_start, t_end))
        self.copy_log.append(log)

    # ---- ship stretches: real ship sections, back to back ------------------------------------------------

    def ship_segment(self, seg: Segment) -> None:
        """A ship stretch made of real ship sections (copy_index_ship, scripts/build_ship_index.py).

        The cube enters through a ship portal on the ground, as in the baseline. A ship portal fixes the 10-block
        corridor the game flies the ship in; with the portal on the ground that corridor is the 10 blocks above
        the ground. Every copied section is moved up or down so that the bottom of *its* corridor in the source
        level lands on the ground: it then sits in our corridor exactly as it sat in its own. Sections follow
        each other with ``join_gap_blocks`` of open corridor between them, so the ship can get from where one
        ends to where the next begins. At the end the baseline's funnel brings the ship down through a cube
        portal. Ship sections are not placed by the music (a flying part has holds, not taps).

        The stretch is validated; a section where the ship dies, or where the search stalls, is banned and the
        stretch laid again. After ``retries`` the stretch falls back to the baseline's corridor with pillars."""
        sc = self.cfg["ship"].get("copy")
        mode = seg.plan.mode
        pieces = self.mode_pieces.get(mode)
        if self.cfg["ship"].get("placement") != "copy" or not pieces:
            seg.plan = replace(seg.plan, mode="ship")
            return super().ship_segment(seg)
        p = seg.plan
        seg_no = len(self.ship_log)
        timed = mode in ("ball", "spider", "robot")           # tap modes: the timing check applies
        top_row = {"ball": 8, "spider": 9}.get(mode, 10)      # corridor height in blocks (robot: none, 10 is drawn)
        limits = boundaries.load(self.cfg["band"])["structure"]
        boost_budget = 0.85 * limits["max_orbs_pads_per_s"] * (p.t1 - p.t0)
        portal_budget = 0.85 * limits["max_portals_per_s"] * (p.t1 - p.t0) - 3      # entry, exit, gravity at the exit

        def count(s: dict, cats: tuple[str, ...]) -> int:
            return sum(1 for o in s["objects"] if taxonomy.category(int(o[0])).startswith(cats))

        resets = [r for r in (1, 4, 7, 9) if r < top_row]     # rows of the gravity portals that cover the corridor
        xp, xe = self.x(p.t0), self.x(p.t1)
        x_from, x_to = xp + GRID * sc["entry_gap_blocks"], xe - GRID * sc["exit_gap_blocks"]
        gap = GRID * sc["join_gap_blocks"]
        banned: set[str] = set()
        log = {"mode": mode, "t0": round(p.t0, 1), "t1": round(p.t1, 1), "attempts": 0, "banned": [], "fallback": False}
        slots: list[dict] = []
        rep = None
        for attempt in range(1, sc["retries"] + 2):
            log["attempts"] = attempt
            slots, x, taken = [], x_from, set()
            boosts = portals = 0
            for slot in range(50):
                rng = random.Random(f"{self.seed}:{mode}:{seg_no}:{slot}")
                pool = [s for s in pieces if s["length"] <= x_to - x and s["key"] not in banned
                        and s["key"] not in self.bad_keys and s["source"] not in taken
                        and s["source"] not in self.used_sources and s["stars"] <= sc.get("max_stars", 10)
                        and boosts + count(s, ("orb", "pad")) <= boost_budget
                        and portals + count(s, ("portal",)) + (len(resets) if s.get("gravity") else 0) <= portal_budget]
                if not pool:
                    break
                # richer sections are drawn more often (rectangles and objects in the corridor per second)
                weights = [0.2 + min(1.0, (len(s["rects"]) + len(s["objects"])) / s["seconds"] / sc["rich_items_per_s"])
                           for s in pool]
                s = rng.choices(pool, weights)[0]
                slots.append({"piece": s, "x": x})
                taken.add(s["source"])
                boosts += count(s, ("orb", "pad"))
                portals += count(s, ("portal",)) + (len(resets) if s.get("gravity") else 0)
                x += s["length"] + gap
            seg.fixed, seg.placed = [], []
            f = seg.fixed
            f += [obj("block", xp + GRID * d, 3) for d in range(-4, 2)]          # the cube cannot jump over the portal
            f.append(obj(f"{mode}_portal", xp, 1))
            for sl in slots:
                s, x0 = sl["piece"], sl["x"]
                dy = -s["bottom"]
                objs = []
                for rx0, ry0, rx1, ry1 in s["rects"]:
                    rx0, rx1 = max(rx0, -HEAD), min(rx1, s["length"])
                    if rx1 - rx0 >= 0.25 and ry1 - ry0 >= 0.25:
                        objs += rect_objects(rx0 + x0, ry0 + dy, rx1 + x0, ry1 + dy)
                for oid, ox, oy, rot, fx, fy, extra in s["objects"]:
                    if -HEAD <= ox < s["length"] and oy + dy >= 0:
                        objs.append(LevelObject(int(oid), ox + x0, oy + dy, float(rot), bool(fx), bool(fy)))
                if s.get("gravity"):
                    # The section can leave the player upside down (a ball or spider flips with every press;
                    # gravity portals, blue orbs and pads). The next section was built for normal gravity: a
                    # column of normal-gravity portals right after this one puts it back wherever the player is.
                    objs += [obj("gravity_normal", x0 + s["length"] + GRID, r) for r in resets]
                placed = Placed(f"copy:{s['key']}", x0, x0 / self.v, objs, kind="copy", x_from=x0 - HEAD,
                                x_to=x0 + s["length"], targets=(), pid=s["key"])
                placed.source = {"level_id": s["level_id"], "src_x0": self.sources.section_x0(s["key"]) if self.sources else None, "length": s["length"], "x": x0,
                                 "dy": dy, "own": [o for o in objs if o.id == 10]}      # our gravity resets
                seg.placed.append(placed)
            # exit: rows 3 to 9 filled for 7 blocks, so the player must come down through the cube portal on the
            # ground; a normal-gravity portal in the opening, so the cube never starts upside down
            f += [obj("block", xe + GRID * d, r) for d in range(-5, 2) for r in range(3, 10)]
            f.append(obj("gravity_normal", xe - GRID, 1))
            f.append(obj("cube_portal", xe, 1))
            if not slots:
                break
            sub_level, shift = self._sub_level(seg)
            rep = validate_quick(sub_level, band=self.cfg["band"], expected_route=None, time_limit=sc["time_limit"],
                                 check_timing=timed, extra_ids=self.extra_ids, extra_keys=self.extra_keys)
            # the planned route, gravity flips aside: cube -> the mode -> cube, and the cube the right way up
            route_ok = (rep.verdict == "pass" and self.modes_of(rep.route) == ["cube", mode, "cube"]
                        and not rep.route[-1][1])
            if rep.playable and route_ok:
                break
            if rep.playable and not route_ok:
                banned.add(slots[-1]["piece"]["key"])
                log["banned"].append({"piece": slots[-1]["piece"]["key"],
                                      "why": f"route {self.modes_of(rep.route)}, upside down at the end: {rep.route[-1][1]}"})
                rep = None
                continue
            bad = self._failure_x(rep, shift)
            hit = [sl for sl in slots if bad is not None and sl["x"] - HEAD - GRID * sc["join_gap_blocks"] <= bad <= sl["x"] + sl["piece"]["length"]]
            victim = hit[0] if hit else slots[-1]
            banned.add(victim["piece"]["key"])
            self.bad_keys.add(victim["piece"]["key"])
            log["banned"].append({"piece": victim["piece"]["key"], "why": rep.summary()[:140]})
        else:
            slots, rep = [], None
        if not slots or rep is None or not rep.playable:
            log["fallback"] = True                              # the baseline's ship corridor with pillars
            seg.fixed, seg.placed = [], []
            seg.plan = replace(seg.plan, mode="ship")
            super().ship_segment(seg)
            slots = []
        else:
            seg.report = rep
            if self.sources is not None:
                for q in seg.placed:
                    src = getattr(q, "source", None)
                    if not src or src["src_x0"] is None:
                        continue
                    got = self._source_objects(src["level_id"], src["src_x0"] - HEAD, src["src_x0"] + src["length"],
                                               src["x"] - src["src_x0"], src["dy"], src["src_x0"], src["x"])
                    if got is not None:
                        q.export = got + src["own"]
        for sl in slots:
            self.used_sources.add(sl["piece"]["source"])
            self.pending_used |= {int(o[0]) for o in sl["piece"]["objects"]} & set(self.extra_ids)
        log.update(pieces=[{"key": sl["piece"]["key"], "level_id": sl["piece"]["level_id"], "source": sl["piece"]["source"],
                            "stars": sl["piece"]["stars"], "x": round(sl["x"], 1), "t": round(sl["x"] / self.v, 2),
                            "seconds": sl["piece"]["seconds"], "gap_blocks": sl["piece"]["gap_blocks"]} for sl in slots],
                   x_start=round(xp, 1), x_end=round(xe, 1),
                   covered_share=round(sum(sl["piece"]["length"] for sl in slots) / max(1.0, xe - xp), 3))
        self.ship_log.append(log)

    def repair(self, seg: Segment) -> None:
        """Copy stretches were validated (and rebuilt) in cube_segment; validate once more for the report."""
        if seg.plan.mode != "cube" and seg.report is not None and seg.report.playable:
            self.first_pass.append(self.ship_log[-1]["attempts"] == 1)      # a copied mode stretch, already validated
            return
        if seg.plan.mode != "cube" or self.cfg["cube"].get("placement") != "copy":
            return super().repair(seg)
        sub, _ = self._sub_level(seg)
        seg.report = validate(sub, band=self.cfg["band"], expected_route=[("cube", False, self.speed)],
                              time_limit=self.cc["time_limit"], extra_ids=self.extra_ids, extra_keys=self.extra_keys)
        self.first_pass.append(self.copy_log[-1]["attempts"] == 1 and seg.report.playable)

    def _replay_script(self, sub, real: list[dict], shift: float, on_hit: set[float]) -> bool:
        """Play the stretch with the copied pieces' own presses (where the comfortable player of the source
        pressed, and as long), except that every aimed press whose hit is in ``on_hit`` starts exactly on the
        hit. True if the player is alive at the end of the last piece."""
        from gdmaker import playability
        eng = playability._Engine(sub, "auto")
        events = []                                # (x where it is due, tick it must start at or None, ticks held)
        for s in real:
            for i, (px, _win, hold) in enumerate(s["piece"].presses):
                g = s["aim_map"].get(i)
                at = int(round((g + shift / self.v) * 240.0)) if g is not None and g in on_hit else None
                events.append((s["x"] + px + shift, at, max(1, hold)))
        events.sort(key=lambda e: e[0])
        goal = real[-1]["x"] + real[-1]["piece"].length + shift - 1.0
        st, tick, k, hold_left = eng.initial(), 0, 0, 0
        for _ in range(int(goal / (self.v / 240.0)) + 480):
            x, dead, _mode = eng.info(st)
            if dead:
                return False
            if x >= goal:
                return True
            if hold_left == 0 and k < len(events):
                due_x, at, hold = events[k]
                if (at is not None and tick >= at) or (at is None and x >= due_x - 0.01):
                    hold_left, k = hold, k + 1
            st = eng.step(st, hold_left > 0)
            hold_left = max(0, hold_left - 1)
            tick += 1
        return False

    def _aims_by_script(self, sub, real: list[dict], shift: float) -> tuple[set[float], dict]:
        """Which aimed presses are on their hit, shown directly: the stretch is replayed with the copied presses,
        the aimed ones moved exactly onto their hits. If all together fail, they are added one at a time, left
        to right, keeping those with which the replay still passes. Returns (confirmed hit times, a log entry).
        When even the unmoved presses fail here (a join changed something), nothing is confirmed this way and
        the caller falls back to the timing windows of the search's path."""
        aims = sorted(t for s in real for t in s["aimed"])
        if not self._replay_script(sub, real, shift, set()):
            return set(), {"copied_presses_pass": False, "aims": len(aims), "confirmed": 0}
        if self._replay_script(sub, real, shift, set(aims)):
            return set(aims), {"copied_presses_pass": True, "aims": len(aims), "confirmed": len(aims)}
        keep: set[float] = set()
        for t in aims:
            if self._replay_script(sub, real, shift, keep | {t}):
                keep.add(t)
        return keep, {"copied_presses_pass": True, "aims": len(aims), "confirmed": len(keep)}

    def validate_extra(self) -> dict:
        return {"extra_ids": self.extra_ids, "extra_keys": self.extra_keys}

    def aimed_report(self) -> AimedReport:
        """Sync of the presses the generator aimed at a hit, measured stretch by stretch (see final_check)."""
        missed = sorted(set(round(t, 3) for t in self.aim_lost))
        return AimedReport(len(self.aimed), len(self.aimed) - len(self.aim_lost), missed)

    def entries_standing(self, level, inputs: list[bool], segs: list[Segment]) -> list[dict]:
        """Does the player reach every copied stretch the way the stretch was validated: standing on the ground?

        Each stretch is validated alone, entered by a cube running on the ground. In the whole level the player
        comes out of a ship portal instead. From the moment the player passes the stretch's start (the portal),
        this plays on with no input and looks at the player where the first piece begins."""
        from gdmaker import playability
        eng = playability._Engine(level, "auto")
        marks = [(seg.x0, log["x_start"]) for seg, log in zip([s for s in segs if s.plan.mode == "cube"], self.copy_log)]
        out = []
        st, tick = eng.initial(), 0
        for x0, x_start in marks:
            while tick < len(inputs) and eng.info(st)[0] < x0 and not eng.info(st)[1]:
                st = eng.step(st, inputs[tick])
                tick += 1
            probe = st
            for _ in range(int((x_start - x0) / (self.v / 240.0)) + 240):
                if eng.info(probe)[1] or eng.info(probe)[0] >= x_start - HEAD - 16.0:   # before the piece's own content
                    break
                probe = eng.step(probe, False)
            x, dead, _mode = eng.info(probe)
            out.append({"x_start": round(x_start, 1), "alive": not dead, "on_floor": bool(eng.on_ground(probe)),
                        "ok": (not dead) and bool(eng.on_ground(probe))})
        return out


TILE = 30.0                   # one block


def _own(objs: list[LevelObject]) -> list[LevelObject]:
    """Marks blocks the generator adds itself (not part of a source section); see CopyGenerator._is_own."""
    for o in objs:
        object.__setattr__(o, "_own", True)
    return objs


def rect_object(x0: float, y0: float, x1: float, y1: float) -> LevelObject:
    """One plain block scaled to the rectangle (scale-x/scale-y keys 128/129). Only used for pieces no larger
    than a block (see rect_objects)."""
    ex = []
    if abs(x1 - x0 - TILE) > 1e-6:
        ex.append(("128", f"{(x1 - x0) / TILE:.6f}"))
    if abs(y1 - y0 - TILE) > 1e-6:
        ex.append(("129", f"{(y1 - y0) / TILE:.6f}"))
    return LevelObject(1, (x0 + x1) / 2.0, (y0 + y1) / 2.0, extra=tuple(ex))


def rect_objects(x0: float, y0: float, x1: float, y1: float) -> list[LevelObject]:
    """A solid rectangle as a grid of ordinary 1 x 1 blocks; the last column and the top row are scaled *down* to
    what is left of the rectangle, so no block is ever larger than a block.

    Until 2026-11-30 a rectangle was one block stretched to its size (up to 79 blocks wide). In the game the
    developer then fell through floors he was standing on, in two levels, "as if there was an invisible hole";
    the simulator saw solid ground there (playtests/2026-11-30_copy_mode.md). [ASSUMPTION: the game only tests
    collisions with objects whose position is near the player, so a very wide object is not solid far from its
    centre. Not checked beyond those two reports; ordinary-size blocks do not depend on it either way.]"""
    out = []
    y = y0
    while y < y1 - 1e-6:
        yt = min(y + TILE, y1)
        x = x0
        while x < x1 - 1e-6:
            xt = min(x + TILE, x1)
            if xt - x >= 0.25 and yt - y >= 0.25:
                out.append(rect_object(x, y, xt, yt))
            x = xt
        y = yt
    return out
