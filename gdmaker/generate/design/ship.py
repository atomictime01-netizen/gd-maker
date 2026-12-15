"""Ship stretches designed first: a flight line with holds and climbs of different lengths, and obstacles that
shape the room around it (D-025).

Why: the trajectory and baseline generators fly the ship through a corridor with a stub on the floor and one on the
ceiling in turn, beat after beat: predictable up-down-up-down, no hazards (developer, 2026-12-15). Stereo Madness's
ship parts are obstacles of different kinds that leave a channel: spike-lined bars, posts, hanging pillars, shaped
walls.

How:
1. **Flight line.** The ship enters low. The line holds a height for one to two beats, then climbs or dives two to
   four rows over two or three columns per row, and so on; a move is not simply the reverse of the one before
   (no ping-pong), and the line comes back down before the cube portal.
2. **Channel.** Around the line an open band of ``gap`` rows (wider where the music is quiet) is kept free; on a
   climb the band covers the line's neighbours too.
3. **Phrases.** Each hold or climb is one phrase with one kind of obstacle, never the same kind twice in a row:
   - ``posts``: pillars from the ground up to the band, a spike on top, a beat apart;
   - ``drips``: pillars hanging from the top down to the band, a spike at the bottom;
   - ``bars``: a spike-lined bar under the band and one over it, along the whole phrase (a tunnel of spikes);
   - ``walls``: the band's floor and ceiling drawn as thin lines that follow the flight line (a shaped tunnel);
   - ``open``: a few spikes on the ground, room to breathe.
4. The ship's room is rows 0-9 (a ship portal on the ground fixes a 10-block corridor [REPORTED gd-levelgen
   sim/collide.py _corridor]).

The generator validates the ship stretch with the simulator and, where it fails, widens that phrase's band or
turns it into ``open``.
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field

TOP = 9                      # highest row the ship can use
LINE_MIN, LINE_MAX = 1, 7


@dataclass
class ShipPhrase:
    kind: str
    c0: int
    c1: int
    gap: int
    note: str = ""


@dataclass
class ShipDesign:
    line: dict[int, float]
    phrases: list[ShipPhrase]
    cells: dict = field(default_factory=dict)      # (col, row) -> "block" | "spike" | "hang"

    def log(self) -> dict:
        return {"phrases": [{"kind": p.kind, "cols": [p.c0, p.c1], "gap": p.gap} for p in self.phrases],
                "line_rows": sorted({round(v) for v in self.line.values()})}


def flight_line(c_in: int, c_out: int, beat_len: float, rng: random.Random) -> tuple[dict[int, float], list[tuple[int, int, str]]]:
    """Row of the line's centre per column, and its segments (start, end, "hold" | "climb")."""
    line, segs = {}, []
    c, cur = c_in, 1.0
    first = max(4, round(beat_len))
    for k in range(c, c + first):
        line[k] = cur
    segs.append((c, c + first, "hold"))
    c += first
    moves: list[int] = []
    while c < c_out - 16:
        # the next height: 2-4 rows away, inside the room; not a mirror of the last move every time
        options = [t for t in range(LINE_MIN, LINE_MAX + 1) if 2 <= abs(t - cur) <= 4]
        if len(moves) >= 2 and (moves[-1] > 0) != (moves[-2] > 0):
            same = [t for t in options if (t - cur > 0) == (moves[-1] > 0)]
            options = same or options
        target = rng.choice(options)
        per_row = rng.choice([2, 3, 3])
        n = int(abs(target - cur) * per_row)
        if c + n >= c_out - 12:
            break
        for i in range(n):
            line[c + i] = cur + (target - cur) * (i + 1) / n
        segs.append((c, c + n, "climb"))
        moves.append(int(target - cur))
        c += n
        cur = float(target)
        hold = max(3, round(beat_len * rng.choice([1.0, 1.0, 1.5, 2.0])))
        hold = min(hold, max(0, c_out - 12 - c))
        if hold:
            for k in range(c, c + hold):
                line[k] = cur
            segs.append((c, c + hold, "hold"))
            c += hold
    # back down before the cube portal
    n = int(abs(cur - 1.0) * 3)
    for i in range(n):
        line[c + i] = cur + (1.0 - cur) * (i + 1) / n
    if n:
        segs.append((c, c + n, "climb"))
    c += n
    for k in range(c, c_out):
        line[k] = 1.0
    if c < c_out:
        segs.append((c, c_out, "hold"))
    return line, segs


def band(line: dict[int, float], c: int, gap: int) -> tuple[int, int]:
    """Open rows (lo, hi) at column c: ``gap`` rows around the line, widened to cover its neighbours."""
    los, his = [], []
    for k in (c - 1, c, c + 1):
        if k in line:
            lo = int(round(line[k] - (gap - 1) / 2.0))
            lo = max(0, min(TOP - gap + 1, lo))
            los.append(lo)
            his.append(lo + gap - 1)
    return min(los), max(his)


def _draw(kind: str, a: int, b: int, line: dict[int, float], gap: int, d: int, cells: dict, rng: random.Random):
    def put(c, r, what):
        if 0 <= r <= TOP:
            cells.setdefault((c, r), what)

    if kind == "posts":
        for c in range(a + 1, b, d):
            lo, _ = band(line, c, gap)
            for r in range(0, lo - 1):
                put(c, r, "block")
            put(c, lo - 1, "spike")
    elif kind == "drips":
        for c in range(a + 1, b, d):
            _, hi = band(line, c, gap)
            for r in range(hi + 2, TOP + 1):
                put(c, r, "block")
            put(c, hi + 1, "hang")
    elif kind == "bars":
        for c in range(a, b):
            lo, hi = band(line, c, gap)
            if lo >= 2:
                put(c, lo - 2, "block")
                put(c, lo - 1, "spike")
            elif lo == 1:
                put(c, 0, "spike")
            if hi <= TOP - 2:
                put(c, hi + 2, "block")
                put(c, hi + 1, "hang")
    elif kind == "walls":
        # the band's floor and ceiling as one-block-thick lines that follow the flight line (a shaped tunnel);
        # where a line steps, the step is drawn too, so the edge stays closed
        prev = None
        for c in range(a, b):
            lo, hi = band(line, c, gap)
            if lo >= 1:
                put(c, lo - 1, "block")
            if hi <= TOP - 1:
                put(c, hi + 1, "block")
            if prev:
                plo, phi = prev
                for r in range(min(plo, lo) - 1, max(plo, lo) - 1):
                    if r >= 0:
                        put(c, r, "block")
                for r in range(min(phi, hi) + 2, max(phi, hi) + 2):
                    if r <= TOP:
                        put(c, r, "block")
            prev = (lo, hi)
    elif kind == "open":
        c = a + 1
        while c < b - 1:
            lo, _ = band(line, c, gap)
            if lo >= 1:
                for i in range(rng.choice([1, 2])):
                    put(c + i, 0, "spike")
            c += d
    else:
        raise KeyError(kind)


def design(c_in: int, c_out: int, beat_len: float, energy, rng: random.Random,
           overrides: dict[int, tuple[str, int]] | None = None) -> ShipDesign:
    """``energy``: column -> 0..1. ``overrides``: phrase index -> (kind, gap), set by repairs."""
    line, segs = flight_line(c_in, c_out, beat_len, rng)
    d = max(3, min(6, round(beat_len)))
    phrases, cells, last = [], {}, None
    for i, (a, b, what) in enumerate(segs):
        e = energy(a)
        if i == 0 or i == len(segs) - 1:
            kind, gap = "open", 6                                    # entering and leaving: room
        else:
            gap = 4 if e >= 0.6 else 5
            w = ({"bars": 3, "walls": 2, "posts": 2, "drips": 2, "open": 1} if e >= 0.6 else
                 {"posts": 3, "drips": 3, "open": 2, "bars": 1, "walls": 1})
            if what == "climb":
                w["walls"] = w.get("walls", 0) + 2                   # a climb reads best as shaped terrain
            w.pop(last, None)
            names = sorted(w)
            kind = rng.choices(names, weights=[w[n] for n in names])[0]
        if overrides and i in overrides:
            kind, gap = overrides[i]
        _draw(kind, a, b, line, gap, d, cells, rng)
        phrases.append(ShipPhrase(kind, a, b, gap))
        last = kind
    return ShipDesign(line, phrases, cells)
