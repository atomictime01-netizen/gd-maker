r"""A picture of a level drawn with the game's own sprites and colours (not the grey-box preview).

Uses gd-levelgen's renderer [REUSED gdgen/render.py Renderer, MIT], which reads the sprite sheets of the installed
game in place (Resources folder; nothing is copied). Colour, alpha and toggle triggers are applied as the camera
reaches each object; glow, particles, pulses and moving objects are not drawn, so the picture is close to the
game, not identical. The result shows other players' level parts: for the developer only.

Usage:  .venv\Scripts\python.exe scripts\render_game_look.py artifacts\generated\<name>_s0 [--scale 0.5]
Output: <folder>\game_look.png   (the level is cut into rows of --row-blocks blocks)
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
GAME = Path(r"C:\Program Files (x86)\Steam\steamapps\common\Geometry Dash\Resources")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", type=Path)
    ap.add_argument("--scale", type=float, default=0.5)
    ap.add_argument("--row-blocks", type=float, default=80.0)
    ap.add_argument("--row-height-blocks", type=float, default=14.0)
    ap.add_argument("--file", default=None, help="the .gdlvl inside the folder (default: the one without _rectangles)")
    args = ap.parse_args()
    os.environ.setdefault("GD_RESOURCES", str(GAME))
    from gdmaker.export import read_gdlvl
    from gdmaker.look import game_look
    files = [args.folder / args.file] if args.file else [p for p in args.folder.glob("*.gdlvl") if "_rectangles" not in p.name]
    level = read_gdlvl(files[0])[1]
    out = args.folder / "game_look.png"
    made = game_look(level, out, args.scale, args.row_blocks, args.row_height_blocks)
    if made is None:
        print("the game's Resources folder was not found (set GD_RESOURCES)")
        return 1
    print(out, made["size"], "sprites not found:", made["missing_sprites"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
