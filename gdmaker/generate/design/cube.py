"""Cube stretches designed first: thin pieces, patterns that repeat with a twist, ground and sky layers (D-025).

Why: the developer rejected phase A next to Stereo Madness (playtests/2026-12-15_trajectory_a1.md): masses of blocks,
no patterns, no sky, no quiet. This module builds a cube stretch the way a designer does, and asks the simulator
afterwards whether it is fair:

- **Pieces are thin.** A spike or two on the floor, a one-block tower, a one-block pillar from the ground, a
  one-tile floating platform, a slab two to four blocks wide, a hanging block with spikes under it ("chandelier"), a
  ceiling slab. Nothing is filled down to the ground except pillars, and the ground under a platform stays empty;
  spikes lie on the ground only where the player would fall (the gaps between platforms).
- **Phrases are patterns.** One kind of piece three to five times with one thing changing: pillars one block taller
  each, spike groups 1-1-2, chandeliers with 3-3-1 hanging spikes, platforms stepping up. When a pattern comes back
  later in the stretch it comes back with a twist (the same parameters, one changed).
- **Layers.** On the ground in quiet music; up into the sky (a staircase of platforms or pillars) when the music
  gets loud; along platforms, slabs and ceilings up there; back down by steps or by walking off a ledge.
- **Quiet and busy.** How much happens in a phrase follows the song's loudness, ranked within the song.
- **Beats are a guide, not a rule.** The first piece of a phrase is moved so its press falls near a beat, and the
  spacing of repeated pieces is a beat where the jump allows it; the jump's physics decides the rest.

Every phrase is checked in the simulator together with the phrase before it (``design.check``): there must be a
way through, every required tap must tolerate 70 ms (band ``sm``), and the player must end standing where the next
phrase begins. A phrase that fails is tried with simpler parameters, then replaced by a plain run.

Rows: ``row`` is the row the player stands in (0 = on the ground); a floor at row r is a block at row r - 1.
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field

from gdmaker.generate.design.check import Check, check
from gdmaker.generate.templates import GRID, obj
from gdmaker.ir.model import LevelObject

MAX_ROW = 6                  # highest standing row used in the sky
PRESS_LEAD = 2               # a press comes about two columns before the piece it is for


def cx(c: int) -> float:
    return c * GRID + GRID / 2


@dataclass
class Phrase:
    pattern: str
    c0: int
    c1: int                     # columns [c0, c1); the player stands on row_out at c1 - 1
    row_in: int
    row_out: int
    params: dict
    cells: dict = field(default_factory=dict)       # (col, row) -> "block" | "spike" | "hang"
    check: Check | None = None

    def objects(self) -> list[LevelObject]:
        out = []
        for (c, r), kind in sorted(self.cells.items()):
            if kind == "block":
                out.append(obj("block", cx(c), r))
            elif kind == "spike":
                out.append(obj("spike", cx(c), r))
            else:
                out.append(obj("spike", cx(c), r, rotation=180.0))
        return out

    def log(self) -> dict:
        return {"pattern": self.pattern, "cols": [self.c0, self.c1], "rows": [self.row_in, self.row_out],
                "params": self.params, "presses": len(self.check.presses_x) if self.check else None,
                "min_window_ms": round(self.check.min_window_ms) if self.check and self.check.min_window_ms else None}


class _Cells:
    def __init__(self):
        self.d: dict[tuple[int, int], str] = {}

    def put(self, c: int, r: int, kind: str) -> None:
        if r >= 0:
            self.d.setdefault((c, r), kind)

    def floor(self, a: int, b: int, row: int) -> None:
        """Standing floor on ``row`` for columns [a, b) (nothing to draw on the ground)."""
        for c in range(a, b):
            if row >= 1:
                self.put(c, row - 1, "block")

    def spike_floor(self, a: int, b: int) -> None:
        """Spikes on the ground in [a, b), where nothing stands in the column (the player would fall there)."""
        for c in range(a, b):
            if not any(cc == c for (cc, _) in self.d):
                self.d[(c, 0)] = "spike"


# ---- patterns: each returns the cells of one phrase, or None if it does not fit ----------------------------------

def _run(c0, row, p):
    cl = _Cells()
    cl.floor(c0, c0 + p["n"], row)
    return cl, c0 + p["n"], row


def _spikes(c0, row, p):
    cl, c = _Cells(), c0 + p["lead"]
    for k in p["groups"]:
        for i in range(k):
            cl.put(c + i, row, "spike")
        c += p["d"]
    end = c - p["d"] + max(p["groups"][-1], 1) + 3
    cl.floor(c0, end, row)
    return cl, end, row


def _blocks(c0, row, p):
    if row != 0:
        return None
    cl, c = _Cells(), c0 + p["lead"]
    for w, tail in zip(p["widths"], p["tails"]):
        for i in range(w):
            cl.put(c + i, 0, "block")
        if tail:
            cl.put(c + w, 0, "spike")
        c += p["d"]
    return cl, c - p["d"] + p["widths"][-1] + 4, 0


def _pillars(c0, row, p):
    """Pillars from the ground, each one column wide, the last three wide; spikes on the ground between them."""
    hs = p["tops"]
    if any(h < 1 or h > MAX_ROW for h in hs) or hs[0] > row + 1:
        return None
    cl = _Cells()
    first = c0 + p["lead"]
    cl.floor(c0, first, row)
    cols = [first + i * p["d"] for i in range(len(hs))]
    for i, (c, h) in enumerate(zip(cols, hs)):
        for w in range(3 if i == len(hs) - 1 else 1):
            for r in range(h):
                cl.put(c + w, r, "block")
    end = cols[-1] + 3
    cl.spike_floor(first if row == 0 else c0, cols[-1])
    return cl, end, hs[-1]


def _tiles(c0, row, p):
    """One-tile floating platforms stepping up or down; the last is three wide (or the ground)."""
    rows, r = [], row
    for s in p["steps"]:
        r += s
        if r < 0 or r > MAX_ROW:
            return None
        rows.append(r)
    cl = _Cells()
    cl.floor(c0, c0 + p["lead"], row)
    first = c0 + p["lead"] - 1 + p["d"]                # a gap before the first tile, like the gaps between tiles
    cols = [first + i * p["d"] for i in range(len(rows))]
    for i, (c, r) in enumerate(zip(cols, rows)):
        for w in range(3 if i == len(rows) - 1 else p.get("w", 1)):
            cl.floor(c + w, c + w + 1, r)
    end = cols[-1] + 3
    if rows[-1] == 0:                                   # landing on the ground: keep it clear
        end = cols[-1] + 4
        cl.spike_floor(c0 if row > 0 else first + 1, cols[-1] - 1)
    else:
        cl.spike_floor(c0 if row > 0 else first + 1, end)
    if row == 0:                                       # from the ground the first tile is a block on the ground
        pass
    return cl, end, rows[-1]


def _slabs(c0, row, p):
    """Slabs with gaps between them over spikes, each a step up, level or down from the one before."""
    if row < 1:
        return None
    cl = _Cells()
    c, r = c0, row
    cl.floor(c, c + p["lead"], r)
    c += p["lead"]
    for w, g, dr in zip(p["widths"], p["gaps"], p["drows"]):
        c += g
        r += dr
        if r < 1 or r > MAX_ROW:
            return None
        cl.floor(c, c + w, r)
        c += w
    cl.spike_floor(c0, c)
    return cl, c, r


def _chandeliers(c0, row, p):
    """A block hanging over the path with spikes under it, a spike on the floor below; repeated."""
    cl, c = _Cells(), c0 + p["lead"]
    if row + p["hang"] + 1 > 9:
        return None
    for k, f in zip(p["hanging"], p["floor"]):
        for i in range(k):
            cc = c - (k - 1) // 2 + i
            cl.put(cc, row + p["hang"], "hang")
            cl.put(cc, row + p["hang"] + 1, "block")
        for i in range(f):
            cl.put(c + i, row, "spike")
        c += p["d"]
    end = c - p["d"] + 4
    cl.floor(c0, end, row)
    if row > 0:
        pass
    return cl, end, row


def _ceiling(c0, row, p):
    """A low ceiling over a floor with spike groups: a tunnel."""
    if row + 4 > 9:
        return None
    cl, end, _ = _spikes(c0, row, p)
    for c in range(c0 + 1, end - 1):
        cl.put(c, row + 4, "block")
    return cl, end, row


def _drop(c0, row, p):
    """Walk off the end of a platform down to the ground (no press); the landing is kept clear."""
    if row < 1 or row > 4:
        return None
    cl = _Cells()
    cl.floor(c0, c0 + p["lead"], row)
    return cl, c0 + p["lead"] + 8, 0


PATTERNS = {"run": _run, "spikes": _spikes, "blocks": _blocks, "pillars": _pillars, "tiles": _tiles,
            "slabs": _slabs, "chandeliers": _chandeliers, "ceiling": _ceiling, "drop": _drop}


# ---- choosing ------------------------------------------------------------------------------------------------

@dataclass
class Context:
    """What the composer knows about the song at a column."""
    energy: callable            # column -> 0..1, the song's loudness ranked within the song
    beat_cols: list[float]      # beats, as (fractional) columns
    beat_len: float             # one beat in columns


def _lead(ctx: Context, c0: int, lo: int = 2, hi: int = 6) -> int:
    """Run-in length that puts the first press (about PRESS_LEAD columns before the first piece) nearest a beat."""
    best, best_d = lo, 9.0
    for lead in range(lo, hi + 1):
        press = c0 + lead - PRESS_LEAD
        d = min((abs(b - press) for b in ctx.beat_cols if abs(b - press) < 6), default=9.0)
        if d < best_d - 1e-9:
            best, best_d = lead, d
    return best


def _beat_d(ctx: Context, lo: int, hi: int) -> int:
    """Spacing of repeated pieces: one beat (or two half-beats) in columns, within what the jump allows."""
    for mult in (1.0, 0.5, 1.5, 2.0):
        d = round(ctx.beat_len * mult)
        if lo <= d <= hi:
            return d
    return max(lo, min(hi, round(ctx.beat_len)))


def propose(name: str, c0: int, row: int, energy: float, ctx: Context, rng: random.Random,
            memory: dict) -> list[dict]:
    """Parameter sets for one pattern, the designed one first and simpler ones after it."""
    lead = _lead(ctx, c0)
    busy = energy >= 0.6
    if name in memory and rng.random() < 0.6:
        base = dict(memory[name])
        twist = _twist(name, base, rng)
        first = [dict(twist, lead=lead)]
    else:
        first = []
    if name == "run":
        n = 3 + round((1.0 - energy) * 4) + rng.randint(0, 2)
        return [{"n": n}]
    if name == "spikes":
        opts = [[1, 1, 2], [1, 2, 1], [2, 1, 1], [1, 2, 2], [2, 2]] if busy else [[1], [1, 1], [1, 2], [2, 1]]
        g = rng.choice(opts)
        d = _beat_d(ctx, 4, 7) if busy else _beat_d(ctx, 5, 11)
        return first + [{"groups": g, "d": d, "lead": lead}, {"groups": [1] * len(g), "d": d + 1, "lead": lead},
                        {"groups": [1], "d": d, "lead": lead}]
    if name == "blocks":
        n = rng.choice([3, 4]) if busy else rng.choice([2, 3])
        widths = [rng.choice([1, 1, 2]) for _ in range(n)]
        tails = [False] * n
        if busy:
            tails[rng.randrange(n)] = True
        d = _beat_d(ctx, 5, 8)
        return first + [{"widths": widths, "tails": tails, "d": d, "lead": lead},
                        {"widths": [1] * n, "tails": [False] * n, "d": d + 1, "lead": lead}]
    if name == "pillars":
        tops = rng.choice([[1, 2, 3], [1, 2, 3, 4], [1, 2, 2, 3], [1, 2, 3, 3]])
        tops = [t + max(0, row - 0) for t in tops] if row > 0 else tops
        return first + [{"tops": tops, "d": d, "lead": lead} for d in (4, 3)] + [{"tops": tops[:3], "d": 3, "lead": lead}]
    if name == "tiles":
        if row == 0 or (row < 3 and rng.random() < 0.6):
            steps = rng.choice([[1, 1, 1], [1, 1, 0, 1], [1, 0, 1, 1], [1, 1, 1, 0]])
        elif row >= 4 or rng.random() < 0.5:
            steps = rng.choice([[-1, -1, 0], [-1, 0, -1], [-1, -1, -1]])
        else:
            steps = rng.choice([[1, 0, 1], [0, 1, 0], [1, -1, 1]])
        return first + [{"steps": steps, "d": d, "lead": lead} for d in (4, 3, 5)]
    if name == "descend":
        steps, r = [], row
        while r > 0:
            s = -2 if r >= 3 and rng.random() < 0.4 else -1
            steps.append(s)
            r += s
        return [{"steps": steps, "d": d, "lead": lead, "w": 2} for d in (5, 4, 6)]
    if name == "slabs":
        n = rng.choice([3, 4])
        widths = [rng.choice([2, 3, 3, 4]) for _ in range(n)]
        widths[-1] = max(widths[-1], 3)
        gaps = [rng.choice([2, 2, 3]) for _ in range(n)]
        drows = [rng.choice([0, 0, 1, -1]) for _ in range(n)]
        return first + [{"widths": widths, "gaps": gaps, "drows": drows, "lead": lead},
                        {"widths": widths, "gaps": [2] * n, "drows": [0] * n, "lead": lead}]
    if name == "chandeliers":
        hanging = rng.choice([[3, 3, 1, 1], [1, 2, 3], [2, 2, 2], [3, 1, 3], [1, 1, 3]])
        floor = [1] * len(hanging) if not busy else [rng.choice([1, 2]) for _ in hanging]
        d = _beat_d(ctx, 5, 8)
        return first + [{"hanging": hanging, "floor": floor, "hang": 3, "d": d, "lead": lead},
                        {"hanging": hanging, "floor": [1] * len(hanging), "hang": 4, "d": d, "lead": lead}]
    if name == "ceiling":
        g = rng.choice([[1, 1, 2], [1, 2, 1], [2, 1], [1, 1]])
        d = _beat_d(ctx, 4, 7)
        return first + [{"groups": g, "d": d, "lead": lead}, {"groups": [1] * len(g), "d": d + 1, "lead": lead}]
    if name == "drop":
        return [{"lead": lead}]
    raise KeyError(name)


def _twist(name: str, p: dict, rng: random.Random) -> dict:
    """The same parameters with one thing changed: the call-back of a pattern used earlier in the stretch."""
    q = dict(p)
    for key in ("groups", "hanging", "widths", "tops", "steps", "floor"):
        if key in q and isinstance(q[key], list) and len(q[key]) > 1:
            v = list(q[key])
            if rng.random() < 0.5:
                v = v[::-1] if key not in ("tops", "steps") else v
            else:
                i = rng.randrange(len(v))
                if key in ("groups", "floor", "widths"):
                    v[i] = 2 if v[i] == 1 else 1
                elif key == "hanging":
                    v[i] = 1 + (v[i] % 3)
                elif key == "tops":
                    v = v + [v[-1] + 1] if v[-1] < MAX_ROW else v[:-1]
            q[key] = v
            return q
    return q


def choose(layer: str, row: int, energy: float, room: int, sky_cols: int, last: str | None,
           rng: random.Random) -> str:
    """The next phrase's pattern, from the layer the player is in and how loud the music is."""
    if layer == "sky":
        if room < 8 + 5 * row or energy < 0.4 or sky_cols > 110:
            return "drop" if row <= 4 and rng.random() < 0.5 else "descend"
        w = {"spikes": 2, "slabs": 3, "ceiling": 2, "tiles": 2, "chandeliers": 1, "run": 1}
    else:
        if energy < 0.3:
            w = {"run": 3, "spikes": 3, "blocks": 1}
        elif energy < 0.6:
            w = {"spikes": 3, "blocks": 2, "chandeliers": 2, "run": 1, "tiles": 1, "pillars": 1}
        else:
            w = {"pillars": 3, "tiles": 3, "chandeliers": 2, "spikes": 1, "blocks": 1}
        if room < 45:
            w.pop("pillars", None)
            w.pop("tiles", None)
    if last in w and len(w) > 1:
        w.pop(last)
    names = sorted(w)
    return rng.choices(names, weights=[w[n] for n in names])[0]


def build(name: str, c0: int, row: int, params: dict) -> Phrase | None:
    fn = PATTERNS["tiles" if name == "descend" else name]
    res = fn(c0, row, params)
    if res is None:
        return None
    cells, c1, row_out = res
    return Phrase(name, c0, c1, row, row_out, params, cells.d)


def _check_phrase(phrases: list[Phrase], ph: Phrase, speed: str, min_window_ms: float) -> Check:
    """The phrase alone, the player standing on the last column of the phrase before it (standing has no memory;
    the previous phrase's own check ended with the player standing there). The previous phrase's objects come
    along for the floor under the player and anything that reaches over."""
    prev = phrases[-1] if phrases else None
    objs = (prev.objects() if prev else []) + ph.objects()
    return check(objs, cx(ph.c0 - 1), ph.row_in, cx(ph.c1 - 1), ph.row_out, speed, min_window_ms)


@dataclass
class Composed:
    phrases: list[Phrase]
    notes: list[str]


def compose(c_start: int, c_end: int, ctx: Context, rng: random.Random, speed: str = "1x",
            min_window_ms: float = 70.0, banned: frozenset = frozenset()) -> Composed:
    """Phrases from column ``c_start`` (player on the ground) to ``c_end`` (on the ground, the last columns clear).

    ``banned``: (column, pattern) pairs a whole-stretch check rejected; they are not tried again."""
    phrases: list[Phrase] = []
    notes: list[str] = []
    memory: dict[str, dict] = {}
    c, row, layer, sky_cols = c_start, 0, "ground", 0
    last = None
    while True:
        room = c_end - c
        if room < 6:
            break
        energy = ctx.energy(c)
        if row == 0 and room < 14:
            name = "run"
        else:
            name = choose(layer, row, energy, room, sky_cols, last, rng)
        if (c, name) in banned:
            name = "run" if row == 0 else ("descend" if name != "descend" else "drop")
        got = None
        for params in propose(name, c, row, energy, ctx, rng, memory):
            ph = build(name, c, row, params)
            if ph is None or ph.c1 > c_end - (0 if ph.row_out == 0 else 6):
                continue
            res = _check_phrase(phrases, ph, speed, min_window_ms)
            if res.ok:
                ph.check = res
                got = ph
                break
            notes.append(f"col {c}: {name} {params} -> {res.why}")
        if got is None:
            # plain fallbacks: a run on this row; in the sky, steps down
            fallbacks = [("run", {"n": 4})] if row == 0 else [("descend", p) for p in
                                                             propose("descend", c, row, 0.0, ctx, rng, {})]
            fallbacks += [("drop", {"lead": 2}), ("drop", {"lead": 1})] if 1 <= row <= 4 else []
            for fname, params in fallbacks:
                ph = build(fname, c, row, params)
                if ph is None or ph.c1 > c_end:
                    continue
                res = _check_phrase(phrases, ph, speed, min_window_ms)
                if res.ok:
                    ph.check = res
                    got = ph
                    break
            if got is None:
                notes.append(f"col {c}: nothing fits on row {row}; stretch ends here")
                break
        phrases.append(got)
        if got.pattern not in ("run", "descend", "drop"):
            memory[got.pattern] = {k: v for k, v in got.params.items() if k != "lead"}
        last = got.pattern
        c, row = got.c1, got.row_out
        layer = "sky" if row >= 1 else "ground"
        sky_cols = sky_cols + (got.c1 - got.c0) if layer == "sky" else 0
    # A failed descent must never leave a sky platform in the portal runway.
    while phrases and phrases[-1].row_out != 0:
        notes.append(f"col {phrases[-1].c0}: removed incomplete sky phrase before boundary")
        phrases.pop()
    return Composed(phrases, notes)
