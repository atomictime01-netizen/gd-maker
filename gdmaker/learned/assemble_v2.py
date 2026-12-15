"""From the two-stage model's output to a played section (docs/LEARNED_DESIGN_PLAN.md §11, TASK-003).

``assemble`` turns stage-2 arrays (path-relative rows) and the stage-1 path back into a pathgrid grid in absolute rows
and draws it with ``pathgrid.decode`` (solid cells merged into rectangles, canonical pins drawn as their usual object
at its usual in-cell offset). ``verify`` plays the layout: cube with the step builder's search and comfortable timing
(``steplang.play``), ship by flying it from its spawn height (``dataset_v2.trace``). ``generate`` samples N
candidates and keeps the best one that passes.
"""
from __future__ import annotations

import numpy as np

from gdmaker.learned import contract_v2 as C


def section_length(n_steps: int) -> float:
    """A length whose grid has exactly 2 * n_steps columns (contract_v2.n_columns)."""
    return C.STEP * n_steps + C.X0 - 60.0


def spawn_world_y(yq0: int) -> float:
    """The simulator's spawn height (world units, level y + 90) of a path starting at centre row yq0."""
    return yq0 * C.CELL + 90.0


def assemble(grid: dict, yq0: int, dy, pins: C.PinIndex, length: float | None = None) -> dict:
    """A layout {"rects", "objects", "spawn_y", "length"} from arrays [ncol, 40] (solid, pin, var, rot, fx, fy,
    size) and the stage-1 path (yq0, dy)."""
    from gdmaker.learned import pathgrid as pg
    solid_rel = np.asarray(grid["solid"])
    ncol = solid_rel.shape[0]
    col_yq = C.column_rows(C.path_rows(yq0, dy), ncol)
    rows = col_yq[:, None] + np.arange(C.H)[None, :] - C.CENTRE
    nrow = int(max(rows.max() + 1, 1))
    solid = np.zeros((ncol, nrow), bool)
    ok = rows >= 0
    cc = np.broadcast_to(np.arange(ncol)[:, None], rows.shape)
    solid[cc[ok & (solid_rel > 0)], rows[ok & (solid_rel > 0)]] = True
    plist, draw = [], {}
    for c, r in zip(*np.nonzero(np.asarray(grid["pin"]))):
        if rows[c, r] < 0:
            continue
        cls, d = pins.decode(int(grid["pin"][c, r]), int(grid["var"][c, r]), int(grid["rot"][c, r]),
                             int(grid["fx"][c, r]), int(grid["fy"][c, r]), int(grid["size"][c, r]))
        plist.append((cls, int(c), int(rows[c, r])))
        draw[cls] = d
    g = {"cell": C.CELL, "x0": C.X0, "solid": solid, "pins": plist, "draw": draw}
    length = section_length((ncol + 1) // 2) if length is None else length
    return pg.decode(g, spawn_world_y(yq0), length)


def verify(layout: dict, mode: str, speed: str, fix=(True, True), mini: bool = False, upside_down: bool = False,
           time_limit: float = 20.0) -> dict:
    """{"pass", and for cube "presses", "min_window_ms", "orbs", "pads"}."""
    if mode == "cube":
        from gdmaker.learned import steplang as sl
        return sl.play(layout, speed, fix, time_limit=time_limit, mini=mini, upside_down=upside_down)
    if mode == "ship":
        from gdmaker.learned import dataset_v2 as D
        tr = D.trace(layout, "ship", speed, fix, mini=mini, upside_down=upside_down, time_limit=time_limit)
        return {"pass": tr is not None,
                "presses": None if tr is None else int((tr["held"][1:] & ~tr["held"][:-1]).sum() + tr["held"][0])}
    raise ValueError(f"mode {mode} is not checked yet (v1: cube, ship)")


def _score(r: dict) -> tuple:
    """Order of preference among candidates: passes, then a required press at all, then more presses."""
    return (bool(r.get("pass")), (r.get("presses") or 0) > 0, r.get("presses") or 0)


def generate(stage1, stage2, cond: dict, yq0: int, n_steps: int, n: int = 6, fix=(True, True),
             rng: np.random.Generator | None = None, steps: int = 8, temperature: float = 1.0,
             top_p: float = 0.95, verify_layouts: bool = True) -> dict:
    """Best of ``n`` candidates for one section: {"best": index or None, "candidates": [{"layout", "result",
    "path"}]}. ``cond`` holds every contract_v2.COND_FIELDS entry as an index."""
    from gdmaker.learned import infer_v2 as I
    rng = rng or np.random.default_rng(0)
    paths = [stage1.sample(cond, yq0, n_steps, rng, temperature, top_p) for _ in range(n)]
    ncol = 2 * n_steps
    cands = []
    for p in paths:
        g = I.decode_section(stage2, cond, p["yq"], p["act"], ncol, batch=1, steps=steps, temperature=temperature,
                             rng=rng)
        grid = {k: v[0] for k, v in g.items()}
        lay = assemble(grid, yq0, p["dy"], stage2.pins)
        mode = C.MODES[cond["mode"]]
        res = (verify(lay, mode, C.SPEEDS[cond["speed"]], fix, mini=bool(cond["mini"]),
                      upside_down=bool(cond["upside"])) if verify_layouts else {})
        cands.append({"layout": lay, "result": res, "path": p})
    passing = [i for i, c in enumerate(cands) if c["result"].get("pass")]
    best = max(passing, key=lambda i: _score(cands[i]["result"])) if passing else None
    return {"best": best, "candidates": cands}
