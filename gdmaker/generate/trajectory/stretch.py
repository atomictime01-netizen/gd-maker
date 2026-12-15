"""Compose a cube stretch of a song (slice 1): rest-to-rest motifs where hits are far apart, measured chains where
they are close, a pad on a drop, and a walk down to the ground before the stretch ends.

Left to right, for each hit the composer tries the motifs that can start at the current row, in a seeded order
drawn with the weights of ``compose.py`` (configured weight x height factor x variety). The first that fits is kept:

- **Rest** (slice 0): the motif's calibrated window opens after the previous motif's latest landing plus
  ``rest_margin_units``. It is placed at ``anchor = x(hit) - press_dx`` with no simulation. It starts a new chain.
- **Chain** (developer note 3): the window would open while the player is still in the air or just landed. The
  chain so far plus this motif is simulated from where the player last stood (``chain.py``) and the anchor is moved
  until the window centre is on the hit (at most ``chain_iterations`` times). It is kept when its window is at least
  ``chain_window_ms`` wide with the centre within ``chain_tolerance_units`` of the hit, and the chain's earlier
  presses, measured again with the new motif in place, still are. Chains are at most ``max_chain`` presses long.
  At most ``chain_tries`` motifs are tried as a chain for one hit (slice 1b: denser hits made composing slow).
- **Lookahead** (slice 1b, ``lookahead``): when the next hit is less than ``within_s`` away, a motif whose latest
  landing (pressed at the late edge of its window) comes more than ``slack_s`` after the next hit gets its weight
  multiplied by ``factor``: the next press could not be chained after it (on Pixelland one beat after a 2-block pit,
  a down-step or a one-row climb nothing chained; after a 3-4 block pit, a pit and climb or spikes, everything did).
- **Pad** (on a drop's first downbeat): a pad motif whose launch is on the hit, rest only. Slice 1b (``pads``
  config): also on other downbeats (any hit when ``downbeats_only`` is false), entered from rows up to ``max_row_in``,
  at least ``cooldown_s`` after the last pad of the stretch, with weight ``weight`` instead of the drop's priority.
- **Jump to an orb** (developer note 3; two hits ``orb_pairs.gap_s`` apart, drawn with probability
  ``orb_pairs.share``, always for a beat + half-beat ``pair`` from the hit picker, slice 1b): a jump across a wide pit on the first hit, a yellow orb pressed in the air on the second.
  The pit, rise and orb height are tried in a seeded order; both presses are measured together (``chain.py``) and
  the anchor and the orb are moved until both window centres are on their hits. From a standing player only.

A chain or orb press is kept only if its window still holds its hit, at least ``chain_jitter_floor_ms`` wide,
wherever the press before it falls inside that press's own window (both edges tried). In a chain the player's error
on one press carries into the next; RAIZHELL s1's first build had a press whose window shrank to 58 ms and lost its
beat when the validator's path took the press before it off-centre (2026-12-15).

A hit where nothing fits stays free (``dropped``). The stretch ends on the ground: after the last motif the floor
steps down to row 0 with no gap (walking off a ledge needs no press) at least ``descent_blocks`` before the end.
Deterministic for (hits, config, seed).
"""
from __future__ import annotations

import dataclasses
import random
from dataclasses import dataclass, field

from gdmaker.generate.templates import GRID
from gdmaker.generate.trajectory.calibrate import EXIT_RUN, Calibration, calibrate_for, motif_extras, plain_jump_crosses
from gdmaker.generate.trajectory.chain import Window, greedy_middle, measure_chain
from gdmaker.generate.trajectory.compose import _height_factor
from gdmaker.generate.trajectory.motifs import BY_NAME, Motif
from gdmaker.generate.trajectory.terrain import Course, Floor
from gdmaker.timemap import TimeMap

AIM_UNITS = 2.0          # keep moving a chain or orb press until its window centre is this close to the hit


@dataclass(frozen=True)
class Hit:
    t: float
    kind: str = "accent"        # "accent", "groove" (slice 1b), "fill" (no hit for max_empty_s), "drop" (a drop's first downbeat)
    strength: float = 0.0
    down: bool = False          # on a downbeat (slice 1b: pads off drops go on downbeats only)


@dataclass
class Piece:
    motif: Motif
    hit: Hit
    anchor: float
    row_in: int
    row_out: int
    how: str                    # "rest", "chain" or "pad"
    hit_x: float
    early_x: float
    late_x: float
    window_ms: float
    late_land_x: float
    chain_id: int

    @property
    def press_x(self) -> float:
        return (self.early_x + self.late_x) / 2.0


@dataclass
class Stretch:
    course: Course
    pieces: list[Piece] = field(default_factory=list)
    dropped: list[Hit] = field(default_factory=list)

    def targets(self) -> list[float]:
        """Music times of the required presses (pads need none)."""
        return [p.hit.t for p in self.pieces if p.how != "pad"]


class _State:
    def __init__(self, x_start: float, row: int):
        self.floors: list[Floor] = []
        self.top: list[tuple[float, int]] = []
        self.extras: list[tuple[str, float, int]] = []
        self.row, self.floor_from, self.geom_x, self.busy_x = row, x_start, x_start, x_start
        self.chain: list[Piece] = []
        self.stand: tuple[float, int] = (x_start, row)
        self.chain_id = 0

    def trial(self, m: Motif, anchor: float, goal_x: float) -> Course:
        """The course so far with ``m`` at ``anchor`` and its exit floor running to ``goal_x``."""
        floors, top = list(self.floors), list(self.top)
        extras = list(self.extras) + motif_extras(m, self.row, anchor)
        if m.ends_floor:
            floors += [Floor(self.floor_from, anchor, self.row), Floor(anchor + m.exit_dx, goal_x, self.row + m.dh)]
        else:
            floors.append(Floor(self.floor_from, goal_x, self.row))
            top += [(anchor + GRID / 2 + GRID * k, self.row) for k in range(m.top)]
        return Course(floors, top, extras)

    def commit(self, p: Piece) -> None:
        m = p.motif
        if m.ends_floor:
            self.floors.append(Floor(self.floor_from, p.anchor, self.row))
            self.floor_from = p.anchor + m.exit_dx
            self.geom_x = self.floor_from
        else:
            self.top += [(p.anchor + GRID / 2 + GRID * k, self.row) for k in range(m.top)]
            self.geom_x = p.anchor + m.exit_dx
        self.extras += motif_extras(m, self.row, p.anchor)
        self.row = p.row_out
        self.busy_x = p.late_land_x


# Chain and orb-pair trials are the slow part of composing (simulator runs, about 0.1-0.5 s each), and the
# generator composes each stretch several times (filling empty gaps, dropping hits after a failed validation): the
# prefix before the first changed hit is the same every time. These results depend only on the state below, the
# config and the random state, so they are kept here and replayed exactly (including the random state after).
_MEMO: dict = {}


def _sig(st: "_State") -> tuple:
    return (repr(st.floors), repr(st.top), repr(st.extras), st.row, st.floor_from, st.geom_x, st.busy_x, st.stand,
            tuple((q.motif.name, q.hit_x, q.early_x, q.late_x, q.window_ms) for q in st.chain))


def _memo_get(key):
    return _MEMO.get(key)


def _memo_put(key, value) -> None:
    if len(_MEMO) > 20000:
        _MEMO.clear()
    _MEMO[key] = value


def _order(options: list[tuple[float, Motif]], rng: random.Random) -> list[Motif]:
    """Weighted random order without replacement (seeded)."""
    out, pool = [], [o for o in options if o[0] > 0]
    while pool:
        k = rng.choices(range(len(pool)), weights=[w for w, _ in pool])[0]
        out.append(pool.pop(k)[1])
    return out


def compose_stretch(hits: list[Hit], tmap: TimeMap, x_start: float, x_end: float, cfg: dict, rng: random.Random,
                    vocabulary: tuple[Motif, ...] | None = None) -> Stretch:
    """Terrain for [x_start, x_end): the player enters standing on the ground at ``x_start`` and leaves standing on
    the ground at ``x_end``."""
    tc = cfg["trajectory"]
    vocab = vocabulary if vocabulary is not None else tuple(BY_NAME[n] for n in tc["motif_weights"])
    speed = tmap.speed_at(0.0)
    min_floor = GRID * tc["min_floor_blocks"]
    chain_floor = GRID * tc.get("chain_min_floor_blocks", tc["min_floor_blocks"])
    w_lo, w_hi = tc["window_ms"]
    c_lo = tc.get("chain_window_ms", w_lo)
    tol = tc.get("chain_tolerance_units", 6.0)
    max_chain = tc.get("max_chain", 4)
    descent = GRID * tc.get("descent_blocks", 6)
    band = tuple(tc["rows_band"])
    weights = tc["motif_weights"]

    st = _State(x_start, 0)
    pieces: list[Piece] = []
    dropped: list[Hit] = []

    def room_ok(m: Motif, anchor: float, land_x: float) -> bool:
        tail = max(anchor + m.exit_dx, land_x) + min_floor + (descent if st.row + m.dh > 0 else 0.0)
        return tail <= x_end

    ordered = sorted(hits, key=lambda h: h.t)
    orb_cfg = tc.get("orb_pairs") or {}
    pad_cfg = tc.get("pads") or {}
    look = tc.get("lookahead")
    v_units = tmap.x_of_t(1.0) - tmap.x_of_t(0.0)
    last_pad_t = -1e9
    skip: set[int] = set()
    for i, hit in enumerate(ordered):
        if i in skip:
            continue
        x_hit = tmap.x_of_t(hit.t)
        nxt = ordered[i + 1] if i + 1 < len(ordered) else None
        if hit.kind == "pair":                  # the half-beat of a pair whose orb did not fit: never a ground jump
            dropped.append(hit)
            continue
        if (orb_cfg and nxt is not None and hit.kind != "drop"
                and orb_cfg["gap_s"][0] <= nxt.t - hit.t <= orb_cfg["gap_s"][1]
                and (nxt.kind == "pair" or rng.random() < orb_cfg["share"])):
            key = ("orb", _sig(st), hit.t, nxt.t, x_end, rng.getstate(), repr(tc))
            got = _memo_get(key)
            if got is None:
                pair = _orb_pair(hit, nxt, x_hit, tmap.x_of_t(nxt.t), st, tc, orb_cfg, w_hi, tol, speed, room_ok, rng)
                _memo_put(key, (pair, rng.getstate()))
            else:
                pair, after = got
                rng.setstate(after)
            if pair is not None:
                pair = (dataclasses.replace(pair[0], hit=hit), dataclasses.replace(pair[1], hit=nxt))
            if pair is not None:
                st.chain_id += 1
                st.chain = []
                for q in pair:
                    q.chain_id = st.chain_id
                    pieces.append(q)
                st.commit(pair[0])
                st.busy_x = pair[1].late_land_x
                skip.add(i + 1)
                continue
        regular_pad = (bool(pad_cfg.get("regular")) and hit.kind != "drop"
                       and (hit.down or not pad_cfg.get("downbeats_only", True))
                       and st.row <= pad_cfg.get("max_row_in", 3) and hit.t - last_pad_t >= pad_cfg.get("cooldown_s", 6.0))
        opts: list[tuple[float, Motif]] = []
        for m in vocab:
            is_pad = m.presses == 0
            if is_pad and hit.kind != "drop" and not regular_pad:
                continue
            if not m.fits_row(st.row, tc["max_row"]):
                continue
            w = weights.get(m.name, 0.0) * _height_factor(st.row, st.row + m.dh, band, tc["height"])
            if pieces and pieces[-1].motif.name == m.name:
                w *= tc["repeat_factor"]
            if is_pad:
                w *= 1000.0 if hit.kind == "drop" else pad_cfg.get("weight", 0.1)   # a drop takes a pad when one fits
            elif look and nxt is not None and nxt.t - hit.t < look["within_s"] and w > 0:
                cal = calibrate_for(m, st.row, speed)
                if cal.ok and (cal.late_land_dx - cal.press_dx) / v_units > nxt.t - hit.t + look["slack_s"]:
                    w *= look["factor"]
            opts.append((w, m))
        chosen: Piece | None = None
        chain_tries = 0
        for m in _order(opts, rng):
            cal = calibrate_for(m, st.row, speed)
            if not cal.ok:
                continue
            chosen = _rest(m, cal, hit, x_hit, st, min_floor, tc, w_lo, w_hi, room_ok)
            if (chosen is None and m.presses == 1 and st.chain and len(st.chain) < max_chain
                    and all(p.how != "pad" for p in st.chain)
                    and chain_tries < tc.get("chain_tries", 10 ** 6)):
                chain_tries += 1
                key = ("chain", _sig(st), m.name, x_hit, x_end, repr(tc))
                got = _memo_get(key)
                if got is None:
                    chosen = _chain(m, cal, hit, x_hit, st, chain_floor, tc, c_lo, w_hi, tol, speed, room_ok)
                    _memo_put(key, (chosen, [(q.early_x, q.late_x, q.window_ms) for q in st.chain]))
                else:
                    chosen, wins = got
                    for q, (e, l, ms) in zip(st.chain, wins):   # _chain updates the earlier windows when it succeeds
                        q.early_x, q.late_x, q.window_ms = e, l, ms
                if chosen is not None:
                    chosen = dataclasses.replace(chosen, hit=hit)
            if chosen is not None:
                break
        if chosen is None:
            dropped.append(hit)
            continue
        if chosen.how != "chain":
            st.chain_id += 1
            # the player stands between the previous latest landing and this window: the chain is measured from here
            st.stand = (max(st.busy_x, st.floor_from) + 1.0, st.row)
            st.chain = []
        chosen.chain_id = st.chain_id
        if chosen.how == "pad":
            last_pad_t = hit.t
        st.commit(chosen)
        st.chain.append(chosen)
        pieces.append(chosen)

    # walk down to the ground before the end
    if st.row > 0:
        x_down = max(st.geom_x + min_floor, st.busy_x + tc["rest_margin_units"])
        st.floors.append(Floor(st.floor_from, x_down, st.row))
        st.floor_from, st.row = x_down, 0
    st.floors.append(Floor(st.floor_from, x_end, st.row))
    course = Course(st.floors, st.top, st.extras)
    problems = course.check()
    if problems:
        raise AssertionError(f"stretch composer made bad terrain: {problems}")
    return Stretch(course, pieces, dropped)


def _rest(m: Motif, cal: Calibration, hit: Hit, x_hit: float, st: _State, min_floor: float, tc: dict,
          w_lo: float, w_hi: float, room_ok) -> Piece | None:
    if m.presses == 1 and not w_lo <= cal.window_ms <= w_hi:
        return None
    anchor = x_hit - cal.press_dx
    if anchor < st.geom_x + min_floor:
        return None
    if anchor + cal.early_dx < st.busy_x + tc["rest_margin_units"]:
        return None
    if not room_ok(m, anchor, anchor + cal.late_land_dx):
        return None
    return Piece(m, hit, anchor, st.row, st.row + m.dh, "pad" if m.presses == 0 else "rest", x_hit,
                 anchor + cal.early_dx, anchor + cal.late_dx, cal.window_ms, anchor + cal.late_land_dx, 0)


def _chain(m: Motif, cal: Calibration, hit: Hit, x_hit: float, st: _State, chain_floor: float, tc: dict,
           c_lo: float, w_hi: float, tol: float, speed: str, room_ok) -> Piece | None:
    prev = st.chain
    hits_x = [p.hit_x for p in prev] + [x_hit]
    anchor = x_hit - cal.press_dx
    w: Window | None = None
    for _ in range(tc.get("chain_iterations", 3)):
        if anchor < st.geom_x + chain_floor:
            anchor = st.geom_x + chain_floor
        goal = anchor + m.exit_dx + EXIT_RUN
        course = st.trial(m, anchor, goal + GRID * 6)
        search = [p.early_x - GRID for p in prev] + [max(prev[-1].press_x + 1.0, anchor - GRID * 6)]
        ws = measure_chain(course.objects(), st.stand[0], st.stand[1], goal, st.row + m.dh,
                           hits_x, [p.press_x for p in prev] + [None], search, speed, only=len(prev),
                           safe_x=anchor + m.exit_dx + GRID)
        w = ws[-1]
        if w is None:
            return None
        off = w.centre_x - x_hit
        if abs(off) <= AIM_UNITS:
            break
        anchor -= off
    if w is None or abs(w.centre_x - x_hit) > tol or not c_lo <= w.ms <= w_hi:
        return None
    if anchor < st.geom_x + chain_floor or not room_ok(m, anchor, w.late_land_x):
        return None
    # the earlier presses of the chain, measured again with this motif in place
    goal = anchor + m.exit_dx + EXIT_RUN
    course = st.trial(m, anchor, goal + GRID * 6)
    search = [p.early_x - GRID for p in prev] + [prev[-1].press_x + 1.0]
    again = measure_chain(course.objects(), st.stand[0], st.stand[1], goal, st.row + m.dh,
                          hits_x, [None] * (len(prev) + 1), search, speed, safe_x=anchor + m.exit_dx + GRID)
    for p, wp in zip(prev, again[:-1]):
        if wp is None or wp.ms < c_lo or abs(wp.centre_x - p.hit_x) > tol:
            return None
    last = again[-1]
    if last is None or abs(last.centre_x - x_hit) > tol or not c_lo <= last.ms <= w_hi:
        return None
    if not _holds_with_jitter(course.objects(), st.stand, goal, st.row + m.dh, hits_x,
                              [wp.centre_x for wp in again[:-1]] + [None], search, speed, tc, x_hit,
                              (again[-2].early_x, again[-2].late_x), anchor + m.exit_dx + GRID):
        return None
    for p, wp in zip(prev, again[:-1]):          # keep the windows as they are now
        p.early_x, p.late_x, p.window_ms = wp.early_x, wp.late_x, wp.ms
    return Piece(m, hit, anchor, st.row, st.row + m.dh, "chain", x_hit, last.early_x, last.late_x, last.ms,
                 last.late_land_x, 0)



def _orb_pair(h1: Hit, h2: Hit, x1: float, x2: float, st: _State, tc: dict, oc: dict, w_hi: float, tol: float,
              speed: str, room_ok, rng: random.Random) -> tuple[Piece, Piece] | None:
    """A jump across a pit on ``h1`` and a yellow orb pressed in the air on ``h2``, or None."""
    dt = h2.t - h1.t
    drows = [2, 1] if dt < oc.get("high_orb_below_s", 0.32) else [1, 2]
    shapes = [(g, dh) for g in oc["gaps"] for dh in oc["rises"]
              if 0 <= st.row + dh <= tc["max_row"]
              and not (oc.get("no_plain_jump") and plain_jump_crosses(g, dh, st.row == 0, st.row + dh == 0, speed))]
    rng.shuffle(shapes)
    stand = (max(st.busy_x, st.floor_from) + 1.0, st.row)
    for g, dh in shapes[: oc.get("tries", 6)]:
        for drow in drows[:1]:
            m0 = Motif(f"o{g}{'u' if dh >= 0 else 'd'}{abs(dh)}", gap=g, dh=dh, orb=(0.0, drow))
            if not m0.fits_row(st.row, tc["max_row"]):
                continue
            anchor, orb_x = x1 + 20.0, x2 + 15.0
            ok = None
            for _ in range(oc.get("iterations", 5)):
                if anchor < st.geom_x + GRID * tc["min_floor_blocks"]:
                    break
                m = Motif(m0.name, gap=g, dh=dh, orb=((orb_x - anchor) / GRID, drow))
                goal = anchor + m.exit_dx + EXIT_RUN
                course = st.trial(m, anchor, goal + GRID * 6)
                ws = measure_chain(course.objects(), stand[0], stand[1], goal, st.row + dh, [x1, x2], [None, None],
                                   [anchor - GRID * 6, x1 + 1.0], speed, safe_x=anchor + m.exit_dx + GRID)
                if ws[0] is None or ws[1] is None:
                    break
                o1, o2 = ws[0].centre_x - x1, ws[1].centre_x - x2
                if abs(o1) <= tol and abs(o2) <= tol and (ok is None or max(abs(o1), abs(o2)) < ok[3]):
                    ok = (m, anchor, ws, max(abs(o1), abs(o2)))
                if max(abs(o1), abs(o2)) <= AIM_UNITS:
                    break
                anchor -= o1
                orb_x -= o2
            if ok is None:
                continue
            m, anchor, (w1, w2), _ = ok
            if w1.early_x < st.busy_x + tc["rest_margin_units"]:
                continue
            if min(w1.ms, w2.ms) < oc["window_ms"] or max(w1.ms, w2.ms) > w_hi:
                continue
            if not room_ok(m, anchor, w2.late_land_x):
                continue
            goal = anchor + m.exit_dx + EXIT_RUN
            course = st.trial(m, anchor, goal + GRID * 6)
            if not _holds_with_jitter(course.objects(), stand, goal, st.row + dh, [x1, x2], [w1.centre_x, None],
                                      [anchor - GRID * 6, x1 + 1.0], speed, tc, x2, (w1.early_x, w1.late_x),
                                      anchor + m.exit_dx + GRID):
                continue
            a = Piece(m, h1, anchor, st.row, st.row + dh, "orb-jump", x1, w1.early_x, w1.late_x, w1.ms,
                      w1.late_land_x, 0)
            b = Piece(m, h2, anchor, st.row, st.row + dh, "orb", x2, w2.early_x, w2.late_x, w2.ms,
                      w2.late_land_x, 0)
            return a, b
    return None


def _holds_with_jitter(objects, stand: tuple[float, int], goal: float, goal_row: int, hits_x: list[float],
                       centres: list[float | None], search: list[float], speed: str, tc: dict, x_hit: float,
                       prev_window: tuple[float, float], safe_x: float | None = None) -> bool:
    """The last press still has its hit inside a window of at least ``chain_jitter_floor_ms`` wherever the press
    before it is taken: at both edges of that press's own window (``chain_edge_units`` inside them), and where
    the validator's comfortable pass puts it (``chain.greedy_middle``: the middle of the moments that keep the
    player alive up to the next press, which may lie outside the window this chain was measured with).

    A validator path, like a player, may take any press anywhere in its window. Pixelland s1 (2026-12-15) lost
    four chain beats with only the edges checked: the validator put the first press of each pair later than the
    chain's window, and the second window then opened after its beat."""
    if not tc.get("chain_edges", True) or len(hits_x) < 2:
        return True
    floor = tc.get("chain_jitter_floor_ms", 70.0)
    inset = tc.get("chain_edge_units", 1.5)
    tries = [prev_window[0] + inset, prev_window[1] - inset]
    if tc.get("chain_greedy", True):
        g = greedy_middle(objects, stand[0], stand[1], [c for c in centres[:-2]], x_hit, search[-2], speed)
        if g is None:
            return False
        tries.append(g)
    for x_prev in tries:
        cs = list(centres)
        cs[-2] = x_prev
        w = measure_chain(objects, stand[0], stand[1], goal, goal_row, hits_x, cs, search, speed,
                          only=len(hits_x) - 1, safe_x=safe_x)[-1]
        if w is None or w.ms < floor or not w.early_x - 1.0 <= x_hit <= w.late_x + 1.0:
            return False
    return True
