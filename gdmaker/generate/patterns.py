"""Pattern library (M5a): chunks cut from real levels, measured in the simulator, ready to place on music.

A *chunk* (gdmaker.data.chunks) is only geometry. Before the generator may use it, it is put alone on flat
ground after a run-up and measured, exactly like the hand-written templates of M3 (templates.calibrate):

1. It must be **playable (easy)** on its own: simulator pass, cube all the way, every required tap tolerating
   at least 100 ms, and the structural limits of the band (gdmaker.validate).
2. **Press points.** For each required press, the centre of its timing window, as a distance from the chunk's
   left edge. The generator puts these on musical hits.
3. **Pressing every press at its window centre must survive.** The windows are measured one press at a time;
   a player who taps on the beat presses all of them at their centres, so that combination is replayed too.
4. **Length.** From the left edge to where the cube is back on the ground (or past the last object).
5. **No-press chunks need a safety margin.** A press has a timing window of at least 100 ms, which is also
   room for small physics differences. A chunk that needs no press (a pad carrying the cube over spikes, a
   spike the cube passes under) has no such room: it could clear a hazard by one unit in the 2.2081 simulator
   and not in the game. So it is replayed once more with every hazard thickened by HAZARD_MARGIN units in all
   directions, and must still survive. [ASSUMPTION: 6 units, a fifth of a block; no in-game evidence yet]

A measured chunk is a ``Pattern``. The library file (data/patterns/<name>/library.json, git-ignored because it
is derived from dataset levels) holds every pattern that passed, with how many levels and creators used it and
which level IDs it came from (for the originality measure).
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from gdmaker.ir import taxonomy
from gdmaker.ir.model import LevelIR, LevelObject, default_header_extra, new_level_settings

GRID = 30.0
RUN_IN_BLOCKS = 20           # flat run-up before the chunk when it is measured
MAX_PRESSES = 4              # chunks needing more presses are left out for now
HAZARD_MARGIN = 6.0          # no-press chunks must survive with hazards this much thicker on every side
GROUND_Y = 15.0              # centre of a cube standing on the ground [VERIFIED 2026-11-22 M0 simulator probe]
SCHEMA = "gdmaker.patterns/1"

Cells = tuple[tuple[int, float, float, int, int], ...]     # (object id, dx, dy, rotation, flip)


@dataclass(frozen=True)
class Pattern:
    pid: str
    cells: Cells
    cols: int
    rise: float
    presses: tuple[float, ...]        # units from the left edge to each press-window centre, in order
    windows_ms: tuple[float, ...]
    length: float                     # units from the left edge to "back on the ground / past the last object"
    n_levels: int = 1
    n_creators: int = 1
    sources: tuple[int, ...] = ()     # level IDs it was cut from (first 20)
    # Only for chunks a model generated: how much of the most similar real chunk built by fewer than 3 creators
    # it shares (Jaccard index of the cells, 0 = nothing, 1 = identical). None for real chunks.
    similarity: float | None = None

    def place(self, x0: float) -> list[LevelObject]:
        return objects_of(self.cells, x0)

    @property
    def left(self) -> float:
        """Left-most object edge relative to the anchor (normally 0)."""
        return min(dx for _, dx, _, _, _ in self.cells) - GRID / 2


def chunk_id(cells: Cells) -> str:
    return hashlib.sha1(repr(tuple(cells)).encode()).hexdigest()[:10]


def objects_of(cells: Cells, x0: float) -> list[LevelObject]:
    return [LevelObject(int(cid), x0 + dx, dy, float(rot), bool(flip & 1), bool(flip & 2))
            for cid, dx, dy, rot, flip in cells]


def measure(cells: Cells, speed: str = "1x", band: str = "easy", time_limit: float = 20.0,
            with_path: bool = False) -> dict:
    """Simulate one chunk alone. Returns {"ok": True, presses, windows_ms, length} or {"ok": False, "reason"}.

    ``with_path``: also return "path", the cube's centre every other tick as (x from the left edge, y), for the
    run in which every press is at its window centre.
    """
    from gdmaker import boundaries, playability, sim
    from gdmaker.validate import validate
    x0 = GRID * RUN_IN_BLOCKS
    level = LevelIR(settings=new_level_settings(start_speed=speed),
                    objects=sorted(objects_of(cells, x0), key=lambda o: (o.x, o.y)),
                    header_extra=default_header_extra())
    # check_timing=False: the timing windows are needed here anyway, so they are measured once, below, and
    # the band's window limit is applied to them (same rule as gdmaker.boundaries.check_timing).
    rep = validate(level, band=band, expected_route=[("cube", False, speed)], time_limit=time_limit,
                   check_timing=False)
    if not rep.playable:
        if rep.verdict != "pass":
            return {"ok": False, "reason": f"simulator {rep.verdict}"}
        if rep.route_ok is False:
            return {"ok": False, "reason": "leaves cube mode"}
        return {"ok": False, "reason": f"outside the {band} limits" if rep.violations else "IR error"}
    inputs = rep.inputs()
    req = playability.timing_windows(level, inputs).required()
    if any(p.window_ms < boundaries.load(band)["timing"]["min_tap_window_ms"] for p in req):
        return {"ok": False, "reason": f"outside the {band} limits"}
    if len(req) > MAX_PRESSES:
        return {"ok": False, "reason": f"more than {MAX_PRESSES} presses"}
    ups = taxonomy.UNITS_PER_SECOND[speed]
    centred = [False] * (len(inputs) + 240)
    presses, windows = [], []
    for p in req:
        centre = p.start_tick + (p.late_ticks - p.early_ticks) / 2.0
        a = int(round(centre))
        for t in range(a, min(len(centred), a + (p.end_tick - p.start_tick))):
            centred[t] = True
        # x grows linearly with time here: one speed, no speed portals (as in templates.calibrate)
        presses.append(round(ups * centre / 240.0 - x0, 1))
        windows.append(round(p.window_ms, 1))
    trace = sim.replay(level, centred)
    if trace.dead:
        return {"ok": False, "reason": "dies when every press is at its window centre"}
    if not req and not survives_with_margin(cells, speed, len(centred)):
        return {"ok": False, "reason": "no-press chunk without a safety margin"}
    right = max(dx for _, dx, _, _, _ in cells) + GRID / 2
    air = [pt.x for pt in trace.points if pt.y > GROUND_Y + 1.0 and pt.x > x0 - GRID]
    land = (max(air) - x0) if air else 0.0
    out = {"ok": True, "presses": presses, "windows_ms": windows, "length": round(max(right, land), 1)}
    if with_path:
        out["path"] = [(round(pt.x - x0, 1), round(pt.y, 1)) for pt in trace.points[::2] if pt.x > x0 - 4 * GRID]
    return out


def survives_with_margin(cells: Cells, speed: str = "1x", ticks: int = 900) -> bool:
    """A no-press chunk replayed with every hazard thickened by HAZARD_MARGIN in all eight directions."""
    from gdmaker import sim
    x0 = GRID * RUN_IN_BLOCKS
    m = HAZARD_MARGIN
    fat = list(cells)
    for cid, dx, dy, rot, flip in cells:
        if taxonomy.category(cid) == "hazard":
            fat += [(cid, dx + a, dy + b, rot, flip) for a in (-m, 0.0, m) for b in (-m, 0.0, m) if a or b]
    level = LevelIR(settings=new_level_settings(start_speed=speed),
                    objects=sorted(objects_of(tuple(fat), x0), key=lambda o: (o.x, o.y)),
                    header_extra=default_header_extra())
    return not sim.replay(level, [False] * ticks).dead


def groups_of(cells: Cells) -> list[list[tuple]]:
    """Split a chunk into groups of touching objects (neighbours within one block, diagonals included)."""
    cells = [tuple(c) for c in cells]
    seen = [False] * len(cells)
    out = []
    for i in range(len(cells)):
        if seen[i]:
            continue
        seen[i], stack, group = True, [i], []
        while stack:
            a = stack.pop()
            group.append(cells[a])
            for b in range(len(cells)):
                if not seen[b] and abs(cells[a][1] - cells[b][1]) <= 31 and abs(cells[a][2] - cells[b][2]) <= 31:
                    seen[b] = True
                    stack.append(b)
        out.append(group)
    return out


def same_play(a: dict, b: dict) -> bool:
    """Do two measurements describe the same gameplay? Same presses at the same places with the same room for
    error, and the same landing. Tolerances: 6 units (a fifth of a block), 3 simulator ticks, half a block."""
    if not (a.get("ok") and b.get("ok")) or len(a["presses"]) != len(b["presses"]):
        return False
    return (all(abs(x - y) <= 6.0 for x, y in zip(a["presses"], b["presses"]))
            and all(abs(x - y) <= 12.6 for x, y in zip(a["windows_ms"], b["windows_ms"]))
            and abs(a["length"] - b["length"]) <= 15.0)


def _same_path(a: list[tuple[float, float]], b: list[tuple[float, float]]) -> bool:
    """Same cube path? Both start at the same x and advance at the same speed, so points pair up by index."""
    return all(abs(p[1] - q[1]) <= 1.0 for p, q in zip(a, b))


def _touched(group: list[tuple], path: list[tuple[float, float]], reach: float = 2.0) -> bool:
    """Does the cube (a 30-unit box around each path point) come within ``reach`` units of any object of the group?"""
    for cid, dx, dy, _rot, _flip in group:
        info = taxonomy.info(cid)
        half_w, half_h = (info.width if info else GRID) / 2.0, (info.height if info else GRID) / 2.0
        for px, py in path:
            if abs(px - dx) <= half_w + 15.0 + reach and abs(py - dy) <= half_h + 15.0 + reach:
                return True
    return False


def prune(cells: Cells, speed: str = "1x", band: str = "easy") -> tuple[Cells, dict | None, int]:
    """Remove every group of objects that has no effect on play (developer rule of 2026-11-26: "every generated
    block must have a gameplay purpose").

    Test, one group at a time: measure the chunk without the group. If the presses, their timing windows and
    the landing stay the same, nothing the player does or risks depends on that group, so it goes. A block that
    is jumped over, landed on or squeezed under changes the measurement and stays; so does the block a hanging
    spike is attached to (same group as the spike).
    Floating plain blocks are judged more strictly than hazards (added after the first f1 level, 2026-11-26,
    which still had single blocks hanging beside jumps): a group made only of solid blocks that does not stand
    on the ground and that the cube never touches on its way also goes when the chunk without it needs the same
    number of presses. Such a block only narrows a timing window from the side.
    A hazard that narrows a window (a spike over a jump) is a real threat and stays; so does any block that
    stands on the ground or that the cube lands on, slides along or runs under within 2 units.
    A chunk that needs no press (a pad launch, a floor the cube runs over, something it runs under) is judged
    by the cube's path instead: a group goes when the path is the same without it. If every group goes, the
    chunk was only flat floor with things around it, and () is returned.
    Returns (remaining cells, their measurement, number of groups removed); measurement None if the chunk
    itself does not measure.
    """
    cells = tuple(sorted(tuple(c) for c in cells))
    base = measure(cells, speed, band, with_path=True)
    if not base["ok"]:
        return cells, None, 0
    removed = 0
    if not base["presses"]:
        for group in sorted(groups_of(cells), key=lambda g: (-max(c[2] for c in g), len(g))):
            rest = tuple(c for c in cells if c not in group)
            if not rest:
                if all(abs(y - GROUND_Y) <= 1.0 for _x, y in base["path"]):       # the cube just runs: nothing left
                    return (), {"ok": True, "presses": [], "windows_ms": [], "length": 0.0}, removed + 1
                continue
            m = measure(rest, speed, band, with_path=True)
            if m.get("ok") and not m["presses"] and _same_path(base["path"], m["path"]):
                cells, base, removed = rest, m, removed + 1
        base.pop("path", None)
        return cells, base, removed
    for group in sorted(groups_of(cells), key=lambda g: (-max(c[2] for c in g), len(g))):   # highest first
        rest = tuple(c for c in cells if c not in group)
        if not rest:
            continue
        m = measure(rest, speed, band, with_path=True)
        loose_block = (all(taxonomy.category(c[0]) == "solid" for c in group)
                       and min(c[2] for c in group) > GRID                 # nothing of it stands on the ground
                       and not _touched(group, base["path"]))
        if loose_block:
            # ("length" can't be compared here: it also covers the right-most object, which may be this block)
            gone = bool(m.get("ok")) and len(m["presses"]) == len(base["presses"])
        else:
            gone = same_play(base, m)
        if gone:
            cells, base, removed = rest, m, removed + 1
    base.pop("path", None)
    return cells, base, removed


def pattern_from(chunk: dict, measured: dict) -> Pattern:
    cells = tuple(tuple(c) for c in chunk["cells"])
    return Pattern(chunk_id(cells), cells, chunk["cols"], chunk["rise"], tuple(measured["presses"]),
                   tuple(measured["windows_ms"]), measured["length"], chunk.get("n_levels", 1),
                   chunk.get("n_creators", 1), tuple(chunk.get("sources", ())))


def to_dict(p: Pattern) -> dict:
    return {"pid": p.pid, "cells": [list(c) for c in p.cells], "cols": p.cols, "rise": p.rise,
            "presses": list(p.presses), "windows_ms": list(p.windows_ms), "length": p.length,
            "n_levels": p.n_levels, "n_creators": p.n_creators, "sources": list(p.sources),
            **({"similarity": p.similarity} if p.similarity is not None else {})}


def from_dict(d: dict) -> Pattern:
    return Pattern(d["pid"], tuple(tuple(c) for c in d["cells"]), d["cols"], d["rise"], tuple(d["presses"]),
                   tuple(d["windows_ms"]), d["length"], d.get("n_levels", 1), d.get("n_creators", 1),
                   tuple(d.get("sources", ())), d.get("similarity"))


def nearest_rare_similarity(cells: Cells, rare: list[frozenset]) -> float:
    """Largest Jaccard index between ``cells`` and any chunk in ``rare`` (real chunks built by few creators)."""
    mine = frozenset(tuple(c) for c in cells)
    best = 0.0
    for other in rare:
        inter = len(mine & other)
        if inter:
            best = max(best, inter / (len(mine) + len(other) - inter))
    return round(best, 3)


@lru_cache(maxsize=4)
def _load(path: str) -> tuple[dict, tuple[Pattern, ...]]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if data.get("schema") != SCHEMA:
        raise ValueError(f"{path}: unknown pattern-library schema {data.get('schema')!r}")
    return data, tuple(from_dict(d) for d in data["patterns"])


def load_library(path: Path | str) -> tuple[Pattern, ...]:
    """Patterns of a library file, in file order (most widely used first)."""
    return _load(str(Path(path).resolve()))[1]


def library_info(path: Path | str) -> dict:
    data = _load(str(Path(path).resolve()))[0]
    return {k: v for k, v in data.items() if k != "patterns"}
