"""A picture of a level drawn with the game's own sprites and colours (not the grey-box preview).

Uses gd-levelgen's renderer [REUSED gdgen/render.py Renderer, MIT], which reads the sprite sheets of the installed
game in place (Resources folder; nothing is copied). Colour, alpha and toggle triggers are applied as the camera
reaches each object; glow as the game blends it, particles, pulses and moving objects are not drawn, so the
picture is close to the game, not identical. Only possible on a machine that has the game installed.
"""
from __future__ import annotations

import os
from pathlib import Path

from gdmaker.ir import LevelIR

GAME = Path(r"C:\Program Files (x86)\Steam\steamapps\common\Geometry Dash\Resources")


def resources() -> Path | None:
    """The game's Resources folder (GD_RESOURCES, else the usual Steam place), or None if it is not there."""
    p = Path(os.environ.get("GD_RESOURCES") or GAME)
    return p if p.is_dir() else None


def game_look(level: LevelIR, out: Path, scale: float = 0.5, row_blocks: float = 80.0,
              row_height_blocks: float = 14.0) -> dict | None:
    """Write the picture (the level cut into rows of ``row_blocks`` blocks). Returns None when the game is not
    installed here, else {"size": (w, h), "missing_sprites": {...}}."""
    res = resources()
    if res is None:
        return None
    os.environ.setdefault("GD_RESOURCES", str(res))
    from gdmaker import sim
    sim._gdgen()
    from gdgen import render
    header, objects = level.sim_input()
    r = render.Renderer(res)
    rows = int(level.length_x // (30.0 * row_blocks)) + 1
    img = r.render(header, objects, scale=scale, row_units=30.0 * row_blocks, row_height=30.0 * row_height_blocks,
                   max_rows=rows)
    img.save(out)
    return {"size": img.size, "missing_sprites": dict(list(r.missing.items())[:5])}
