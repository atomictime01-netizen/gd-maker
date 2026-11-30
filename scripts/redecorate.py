r"""Decorate a finished level again, without generating it again.

Generation takes minutes (the simulator checks every stretch); decorating takes seconds. This script takes the
bare, validated level of an output folder, the presses the validator found (report.json) and the song's analysis
(the cached sonora result named in report.json), and writes a newly decorated level next to the old one. Use it
to try another look, or after the decoration code changed.

Usage:
    .venv\Scripts\python.exe scripts\redecorate.py artifacts\generated\<name>_s0 --tag d2
        [--look neon|void|city|sky|forge|machine|space|forest]   the look (default: the designer chooses)
        [--rules]                 design by rules even if the folder holds a language model's brief
        [--brief <answer.txt>]    a language model's answer to use (default: <folder>\design_brief.txt, if any)
        [--amount light|balanced|rich] [--no-pulses] [--audio "<song>"]

Output in the folder:
    <slug>_<tag>.gdlvl          the decorated level (same song ID as the original)
    look_<tag>.png              picture with the game's own sprites and colours (no glow blending, no pulses)
    decoration_<tag>.json       the design, what was placed, and the check that the validated run is unchanged

Only for levels made bare or with designed decoration; a level with copied decoration has no bare version to
dress. The audio is only used for the strength of each beat (which beats flash the background); without it the
analysis alone is used.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from gdmaker import decorate, sim  # noqa: E402
from gdmaker.export import SongRef, read_gdlvl, write_gdlvl  # noqa: E402
from gdmaker.ir import taxonomy  # noqa: E402
from gdmaker.look import game_look  # noqa: E402
from gdmaker.music import build_timeline  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("folder", type=Path)
    ap.add_argument("--tag", default="d2", help="suffix of the files written")
    ap.add_argument("--look", default=None)
    ap.add_argument("--rules", action="store_true")
    ap.add_argument("--brief", type=Path, default=None)
    ap.add_argument("--amount", default=None, choices=["light", "balanced", "rich"])
    ap.add_argument("--no-pulses", action="store_true")
    ap.add_argument("--audio", type=Path, default=None)
    ap.add_argument("--scale", type=float, default=0.5, help="size of the picture")
    args = ap.parse_args()

    folder = args.folder
    report = json.loads((folder / "report.json").read_text(encoding="utf-8"))
    config = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))["config"]
    opts = report.get("options") or {}
    if report.get("export") is not None or opts.get("decoration") == "copied":
        print("this level carries copied decoration: there is no bare version to decorate")
        return 2
    if report["validation"]["verdict"] != "pass":
        print("the level did not pass validation: nothing to decorate")
        return 2
    plain = [p for p in sorted(folder.glob("*.gdlvl")) if p.name.endswith("_rectangles.gdlvl")]
    if not plain:                                           # a level made bare: the only file is the bare one
        plain = [p for p in sorted(folder.glob("*.gdlvl")) if "_" + args.tag + ".gdlvl" not in p.name]
    if not plain:
        print("no level file in", folder)
        return 2
    meta, level = read_gdlvl(plain[0])
    slug = plain[0].stem.removesuffix("_rectangles")
    if any(taxonomy.category(o.id) == "deco" for o in level.objects):
        print(f"{plain[0].name} already carries decoration: not the bare level")
        return 2

    v = report["validation"]
    inputs = [False] * int(v["ticks"])
    for a, b in v["presses"]:
        inputs[a:b] = [True] * (b - a)
    result = Path(report["music"]["source"]["result"])
    tl = build_timeline(result, args.audio if args.audio and args.audio.is_file() else None)
    if config.get("max_seconds"):
        tl = tl.clipped(float(config["max_seconds"]))
    speed = taxonomy.UNITS_PER_SECOND[config["speed"]]      # the generator's own x of a song time (Generator.x)

    cfg = decorate.load_config()
    brief_file = args.brief or folder / "design_brief.txt"
    brief = None if args.rules or not brief_file.is_file() else brief_file.read_text(encoding="utf-8")
    style = args.look or (None if opts.get("style", "auto") == "auto" else opts["style"])
    if style is not None and style not in cfg["kits"]:
        print("unknown look", style, "- known:", ", ".join(cfg["kits"]))
        return 2
    design, refused = decorate.choose(json.loads(result.read_text(encoding="utf-8")), cfg, brief, style,
                                      args.amount or opts.get("amount"),
                                      False if args.no_pulses else opts.get("pulses", True))
    seed = int(report.get("seed", 0))
    decorated, log = decorate.decorate(level, tl, lambda t: speed * t, design, cfg, sim.replay(level, inputs), seed=seed)
    same = decorate.same_play(level, decorated, inputs)
    print(f"decoration: '{design['title']}' ({design['kit']}, designed by {design['source']}"
          + (f"; the brief was refused: {refused}" if refused else "") + f"); {log['added_total']} objects added; "
          f"validated run unchanged: {same['same']}")
    if not same["same"]:
        print("the validated run changed on the decorated level: nothing written")
        return 1
    song_id = meta.get("k45")
    name = f"{meta.get('k2', slug)} {args.tag}"[:40]
    out = write_gdlvl(decorated, folder / f"{slug}_{args.tag}.gdlvl", name=name,
                      song=SongRef(custom_id=int(song_id)) if song_id else SongRef())
    look = game_look(decorated, folder / f"look_{args.tag}.png", scale=args.scale)
    (folder / f"decoration_{args.tag}.json").write_text(json.dumps({
        "design": decorate.to_json(design), "brief_refused": refused, "placed": log, "same_play": same,
        "bare_level": plain[0].name, "level": out.name, "look": f"look_{args.tag}.png" if look else None,
        "in_game_check": "pending: decoration d2 has not been seen in the game yet"}, indent=1), encoding="utf-8")
    print("wrote", out, "and", f"look_{args.tag}.png" if look else "(no picture: the game is not installed here)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
