"""The source levels' own objects for copy mode's "full copy" (D-018, developer 2026-11-30).

Until RAIZHELL c9 a copied piece was the union of the hitboxes the player can reach, redrawn as default blocks.
In the game that read as generated geometry: hairline slivers where source blocks overlap, bare lines where the
source has filled, decorated structures. The developer asked for the plain mix and match he had expected: the
source level's objects as they are.

This module gives, for a stretch of a source level, the objects to paste and how they look there:

- **solids, hazards, orbs, pads, gravity portals:** the level's own objects, where they are when the player is
  level with them (gdmaker.data.sections.settle, with the section dataset's settings). Objects that still move
  there, or are switched off, are left out, as in the section dataset;
- **decoration:** the level's own objects, unless a move/toggle/spawn/stop trigger drives one of their groups
  (their place is not known without simulating them) or they are invisible at that point of the level;
- **never:** triggers, mode/speed/size/dual/mirror/teleport portals, collectibles, start positions, objects the
  object table does not know;
- **colour:** each object's main and detail colour as the level has them when the camera reaches the object:
  the level's colour channels, advanced by its colour, alpha and toggle triggers up to there
  [REUSED gd-levelgen gdgen/render.py VisualState, parse_colors, default_channels; MIT]. Fades are taken as
  finished, pulses are not applied. The generator turns each distinct colour into a channel of the new level.

Object keys kept on a pasted object are the ones that only change its look, plus no-touch (121) and the scale
keys the simulator also reads [REPORTED gd-levelgen render.py and sim/level.py for 21/22/41/43/32/128/129/121/57;
the others from the GD community's key list, not verified by us: 20 and 61 editor layers, 24 and 25 z layer
and order, 42 and 44 detail HSV, 96 no glow, 103 high detail, 131 and 132 warp, 31 text of a text object].
Groups (57), passable (134) and every other key are dropped: a pasted object does nothing but stand there.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from gdmaker.ir import LevelIR, taxonomy

RAW_SUBSETS = ("2026_50k_rated", "2024_300k")
KEEP_KEYS = frozenset({"20", "21", "22", "24", "25", "31", "32", "41", "42", "43", "44", "61", "96", "103", "121",
                       "128", "129", "131", "132"})
COLLIDABLE = ("solid", "hazard", "orb", "pad", "portal_gravity")
NEAR_S, TOLERANCE = 0.5, 7.5      # as the section dataset s1 was built (data/sections/s1/manifest.json)
Colour = tuple[int, int, int, float, bool]      # r, g, b, opacity, blending


def build_offsets(raw_root: Path, dest: Path) -> dict[str, list]:
    """{level id: [file path relative to raw_root, byte offset of its line]} for every level in the raw files.
    Reads only the start of each line (level strings are megabytes). Takes some minutes for 23 GB; done once."""
    out: dict[str, list] = {}
    key = b'"level_id":'
    for subset in RAW_SUBSETS:
        for path in sorted((raw_root / subset).glob("*.jsonl")):
            rel = f"{subset}/{path.name}"
            with open(path, "rb") as f:
                while True:
                    off = f.tell()
                    line = f.readline()
                    if not line:
                        break
                    head = line[:400]
                    j = head.find(key)
                    if j >= 0:
                        lid = head[j + len(key):].split(b",")[0].strip(b' "').decode()
                        out.setdefault(lid, [rel, off])           # the rated subset comes first and wins
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(out), encoding="utf-8")
    return out


class SourceLevels:
    def __init__(self, root: Path, name: str = "s1"):
        self.raw = root / "data" / "raw" / "yusp48"
        self.offsets_file = root / "data" / "sections" / name / "raw_offsets.json"
        self._offsets: dict[str, list] | None = None
        self._starts: dict[str, float] | None = None

    def offsets(self) -> dict[str, list]:
        if self._offsets is None:
            if self.offsets_file.is_file():
                self._offsets = json.loads(self.offsets_file.read_text(encoding="utf-8"))
            else:
                self._offsets = build_offsets(self.raw, self.offsets_file)
        return self._offsets

    def section_x0(self, key: str) -> float | None:
        """Where a section of the section dataset starts in its source level (key = "<level id>:<section index>").
        The copy indexes do not carry it; the dataset parts are read once and the starts kept in a side file."""
        if self._starts is None:
            side = self.offsets_file.with_name("section_x0.json")
            if side.is_file():
                self._starts = json.loads(side.read_text(encoding="utf-8"))
            else:
                import gzip
                self._starts = {}
                for part in sorted(self.offsets_file.parent.glob("part-*.jsonl.gz")):
                    with gzip.open(part, "rt", encoding="utf-8") as f:
                        for line in f:
                            lvl = json.loads(line)
                            for sec in lvl.get("sections", []):
                                if not sec["reasons"]:
                                    self._starts[f"{lvl['level_id']}:{sec['i']}"] = sec["x0"]
                side.write_text(json.dumps(self._starts), encoding="utf-8")
        return self._starts.get(key)

    def text(self, level_id: int) -> str:
        rel, off = self.offsets()[str(level_id)]
        with open(self.raw / rel, "rb") as f:
            f.seek(off)
            return json.loads(f.readline())["level_string"]

    def info(self, level_id: int) -> dict:
        """Name and creator's player ID of a source level, from its raw record (for the credits of a generated
        level). The raw files carry no creator name [VERIFIED 2026-11-30 record fields of both subsets]."""
        rel, off = self.offsets()[str(level_id)]
        with open(self.raw / rel, "rb") as f:
            f.seek(off)
            rec = json.loads(f.readline())
        name = rec.get("name") or rec.get("level_name")          # the two subsets name the field differently
        who = rec.get("player_id")
        return {"name": str(name) if name else None, "player_id": str(who) if who not in (None, "") else None}

    @lru_cache(maxsize=4)
    def prepared(self, level_id: int) -> dict:
        """The level decoded once: objects as key dicts, where every collidable object is when the player is
        level with it, which groups triggers drive, and the events that change colours and visibility."""
        from gdmaker import sim
        from gdmaker.data import sections as S
        _collide, _fast, lvl, _search = sim._gdgen()
        from gdgen import render
        from gdgen.sim.triggers import x_step
        level = LevelIR.from_text(self.text(level_id))
        header, objects = level.sim_input()
        built = lvl.build_level(header, objects)
        timeline = built.engine.timeline(S.speed_log_of(level, built, x_step))
        settled = {s.obj.source: s for s in S.settle(built, timeline, NEAR_S, TOLERANCE)}
        driven = set(built.engine.driven_groups) if built.engine else set()
        order = sorted(range(len(level.objects)), key=lambda i: level.objects[i].x)
        return {"level": level, "header": header, "objects": objects, "settled": settled, "driven": driven,
                "order": order, "xs": [level.objects[i].x for i in order], "render": render}

    def stretch(self, level_id: int, x_from: float, x_to: float) -> list[dict]:
        """Objects of the level between x_from and x_to (level coordinates) to paste, in x order. Each:
        {"id", "x", "y", "rotation", "flip_x", "flip_y", "extra": [(key, value)], "main": Colour | None,
        "detail": Colour | None, "collidable": bool}. x and y are where the object stands (collidables: settled)."""
        from bisect import bisect_left, bisect_right
        p = self.prepared(level_id)
        level, objects, render = p["level"], p["objects"], p["render"]
        state = render.VisualState(p["header"], objects)
        defaults = render.default_channels()
        lo = bisect_left(p["xs"], x_from - 60.0)             # a moved object may come from a little outside
        hi = bisect_right(p["xs"], x_to + 60.0)
        out = []
        for i in p["order"][lo:hi]:
            o, d = level.objects[i], objects[i]
            info = taxonomy.info(o.id)
            if info is None:
                continue
            cat = info.category
            no_touch = d.get("121") == "1"
            state.advance(o.x - render.VIEW_LEAD)
            x, y = o.x, o.y
            if cat in COLLIDABLE and not no_touch:
                s = p["settled"].get(i)
                if s is None or s.state not in ("static", "settled"):
                    continue                                  # moving while the player is near, or switched off
                x, y = o.x + s.dx, o.y + s.dy
                collidable = True
            elif cat == "deco" or (cat in ("solid", "hazard") and no_touch):
                groups = {int(g) for g in d.get("57", "").split(".") if g.isdigit()}
                if groups & p["driven"]:
                    continue                                  # moved or toggled by a trigger: place unknown
                collidable = False
            else:
                continue                                      # triggers, other portals, collectibles, ...
            if not (x_from <= x <= x_to):
                continue
            _tint, _alpha, _add, visible = state.object_look(d, defaults.get(o.id, 0))
            if not visible and not collidable:
                continue

            def colour(channel: int) -> Colour | None:
                c = state.colors.get(channel) if channel else None
                if c is None:
                    return None
                r, g, b = c["rgb"]
                return int(r), int(g), int(b), round(float(c.get("opacity", 1.0)), 2), bool(c.get("blending"))

            def channel_of(key: str, default: int) -> int:
                try:
                    return int(float(d.get(key, 0))) or default
                except ValueError:
                    return default

            out.append({
                "id": o.id, "x": x, "y": y, "rotation": o.rotation, "flip_x": o.flip_x, "flip_y": o.flip_y,
                "extra": [(k, v) for k, v in o.extra if k in KEEP_KEYS and k not in ("21", "22")],
                "main": colour(channel_of("21", defaults.get(o.id, 0))),
                "detail": colour(channel_of("22", 0)),
                "collidable": collidable,
            })
        return out

    def scene(self, level_id: int, x: float) -> dict[int, Colour]:
        """Background, ground and line colours of the level when the player is at x: {1000: ..., 1001: ...,
        1002: ..., 1009: ...} (channels: background, ground, line, ground 2 [REPORTED gd-levelgen render.py])."""
        p = self.prepared(level_id)
        state = p["render"].VisualState(p["header"], p["objects"])
        state.advance(x)
        out = {}
        for ch in (1000, 1001, 1002, 1009):
            c = state.colors.get(ch)
            if c:
                out[ch] = (int(c["rgb"][0]), int(c["rgb"][1]), int(c["rgb"][2]), round(float(c.get("opacity", 1.0)), 2),
                           bool(c.get("blending")))
        return out


if __name__ == "__main__":
    import sys
    root = Path(__file__).resolve().parents[2]
    src = SourceLevels(root, sys.argv[1] if len(sys.argv) > 1 else "s1")
    got = build_offsets(src.raw, src.offsets_file)
    print(f"{len(got)} levels -> {src.offsets_file}")
