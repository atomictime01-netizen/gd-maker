"""Decoration d2: the design is checked (it reads, and it has colour), and the placer touches nothing the
player can touch."""
import json
from pathlib import Path

import pytest

from gdmaker import decorate
from gdmaker.decorate import design as D, place
from gdmaker.generate.copy import rect_objects
from gdmaker.ir import taxonomy
from gdmaker.ir.model import LevelIR, LevelObject, default_header_extra, new_level_settings
from gdmaker.music import build_timeline

FIX = Path(__file__).parent / "fixtures" / "sonora"
CFG = decorate.load_config()


def _result() -> dict:
    return json.loads((FIX / "werq_deep.json").read_text(encoding="utf-8"))


def test_the_config_only_names_decoration_objects_and_triggers():
    ids = set(CFG["objects"][k] for k in ("fill", "line", "glow", "shade")) | {41}
    for motif in CFG["motifs"].values():
        ids |= set(motif["ids"]) | ({motif["ring"]} if "ring" in motif else set())
        assert motif["layout"] in ("scatter", "bars", "band")
    for kit in CFG["kits"].values():
        assert set(kit["motifs"]) <= set(CFG["motifs"]) and kit["scheme"] in ("bright", "dark")
    assert all(taxonomy.category(i) == "deco" for i in ids), sorted(i for i in ids if taxonomy.category(i) != "deco")
    assert all(taxonomy.category(CFG["triggers"][k]) == "trigger" for k in ("colour", "pulse"))


def test_outline_ignores_the_seam_between_touching_boxes():
    # an L: a 2 x 1 floor with a 1 x 1 block on its left end
    segs = place.outline_of([(0.0, 0.0, 60.0, 30.0), (0.0, 30.0, 30.0, 60.0)])
    tops = sorted((a, b, at) for side, a, b, at, _d in segs if side == "top")
    assert tops == [(0.0, 30.0, 60.0), (30.0, 60.0, 30.0)]
    lefts = [(a, b, at) for side, a, b, at, _d in segs if side == "left"]
    assert lefts == [(0.0, 60.0, 0.0)]                      # one edge over both boxes, no seam at y = 30
    depth = {(a, b): d for side, a, b, _at, d in segs if side == "top"}
    assert depth[(0.0, 30.0)] == 60.0 and depth[(30.0, 60.0)] == 30.0


def test_a_shape_cut_into_narrow_rectangles_is_not_thin():
    # a staircase of 4-unit steps: cut by columns it is nothing but 4-unit rectangles (d1 painted it as bars)
    stairs = [(4.0 * k, 0.0, 4.0 * k + 4.0, 30.0 + 4.0 * k) for k in range(10)]
    assert not any(place.thin_rects(stairs, stairs, 8.0))
    bar = [(0.0, 150.0, 120.0, 156.0)]
    assert place.thin_rects(bar, bar, 8.0) == [True]


def _reads_and_has_colour(s: dict) -> None:
    lim = CFG["limits"]
    assert D.luminance(s["background"]) <= lim["background_luminance"][1] + 1e-6
    assert D.contrast(s["fill"], s["background"]) >= lim["block_contrast"]           # blocks stand off the background
    assert D.vivid(s["background"], lim) or D.vivid(s["fill"], lim)                 # and one of the two is a colour
    darker = min(s["background"], s["fill"], key=D.luminance)
    assert D.contrast(s["outline"], darker) >= lim["outline_contrast"]


def test_the_rules_give_a_readable_colourful_design_for_every_kit():
    for kit in CFG["kits"]:
        d = decorate.from_rules(_result(), CFG, kit=kit)
        assert d["source"] == "rules" and d["kit"] == kit and [s["energy"] for s in d["scenes"]] == list(D.ENERGIES)
        for s in d["scenes"]:
            _reads_and_has_colour(s)
            assert D.bright_blocks(s) == (CFG["kits"][kit]["scheme"] == "bright")         # the kit's own way round
    assert decorate.from_rules(_result(), CFG) == decorate.from_rules(_result(), CFG)      # deterministic


def test_dark_blocks_on_a_dark_background_are_refused():
    # the palette of d1's RAIZHELL level, which the developer saw in the game as "no colour"
    scene = {"energy": "low", "background": "#080b19", "ground": "#10152a", "fill": "#090d1c", "outline": "#8da9ff",
             "glow": "#365bff", "accent": "#35f0d0", "danger": "#ff4b62", "motifs": ["rings"]}
    d = decorate.from_brief(json.dumps({"kit": "neon", "scenes": [scene]}), CFG)
    for s in d["scenes"]:
        _reads_and_has_colour(s)


def test_a_models_brief_is_checked_and_repaired():
    scene = {"energy": "high", "background": "#ffffff", "ground": "#eeeeee", "fill": "#101010", "outline": "#202020",
             "glow": "#ff00aa", "accent": "#00ffcc", "danger": "#ff3030", "motifs": ["rings", "unicorns"]}
    answer = "Here you go:\n```json\n" + json.dumps({"title": "Test", "concept": "x", "kit": "Neon", "glow": 7,
                                                     "pulse": "0.4", "density": -1, "scenes": [scene]}) + "\n```"
    d = decorate.from_brief(answer, CFG)
    assert d["source"] == "model" and d["kit"] == "neon" and len(d["scenes"]) == 3      # low and mid were derived
    high = d["scenes"][2]
    assert high["motifs"] == ["rings"]                                                  # the unknown name is gone
    _reads_and_has_colour(high)                                                         # white was refused
    assert (d["glow"], d["pulse"], d["density"]) == (1.0, 0.4, 0.0)
    for bad in ('{"kit": "castle", "scenes": []}', "no json here", '{"kit": "neon", "scenes": [{"energy": "low"}]}'):
        with pytest.raises(ValueError):
            decorate.from_brief(bad, CFG)


def test_the_models_task_never_carries_the_title():
    r = _result()
    r["track"] = dict(r.get("track") or {}, title="My Secret Demo", artist="Somebody", filename="secret.mp3")
    text = " ".join(m["content"] for m in D.messages(r, CFG))
    assert "Secret" not in text and "Somebody" not in text
    assert all(kit in text for kit in CFG["kits"])


def _bare_level(length: float = 1200.0) -> LevelIR:
    """A step to jump onto, a spike on the ground, a thin bar overhead, and a last block at ``length``."""
    objs = rect_objects(300.0, 0.0, 420.0, 30.0) + rect_objects(750.0, 150.0, 870.0, 156.0)
    objs.append(LevelObject(8, 600.0, 15.0))
    objs += rect_objects(length, 0.0, length + 30.0, 30.0)
    return LevelIR(settings=new_level_settings(), objects=objs, header_extra=default_header_extra())


def test_decorating_adds_only_decoration_and_keeps_every_playable_object():
    level = _bare_level(length=40000.0)                      # long enough to reach the song's later sections
    tl = build_timeline(FIX / "werq_deep.json", None)
    design = decorate.from_rules(_result(), CFG, kit="neon")
    out, log = decorate.decorate(level, tl, lambda t: 311.58 * t, design, CFG, trace=None, seed=3)
    playable = lambda lv: sorted((o.id, o.x, o.y, o.rotation) for o in lv.objects        # noqa: E731
                                 if taxonomy.category(o.id) not in ("deco", "trigger"))
    assert playable(out) == playable(level)
    added = [o for o in out.objects if taxonomy.category(o.id) in ("deco", "trigger")]
    assert len(added) == log["added_total"] > 20
    assert log["added"]["fill"] >= 2 and log["added"]["danger"] == 1 and log["added"]["colour"] > 0
    assert log["added"]["light"] >= 2 and log["added"]["horizon"] > 0 and log["added"]["motif"] > 0
    assert all(dict(o.extra).get("21") == str(CFG["channels"]["fill"]) for o in out.objects if o.id == 1)
    header = dict(out.header_extra)
    assert header["kA6"] == str(CFG["kits"]["neon"]["background"]) and "_6_1000_" in header["kS38"]
    # the thin bar is drawn in the colour kept for thin things, so that it cannot be missed
    bar = [o for o in added if o.id == CFG["objects"]["fill"] and 750.0 < o.x < 870.0 and o.y > 140.0]
    assert bar and all(dict(o.extra)["21"] == str(CFG["channels"]["thin"]) for o in bar)
    assert max(o.x for o in out.objects) == max(o.x for o in level.objects)                  # the level is no longer
    again, _ = decorate.decorate(level, tl, lambda t: 311.58 * t, design, CFG, trace=None, seed=3)
    assert again.to_text() == out.to_text()                                               # same seed, same level


@pytest.mark.sim
def test_the_validated_run_is_the_same_on_the_decorated_level():
    from gdmaker import sim
    level = _bare_level()
    found = sim.search(level, max_frontier=1000, time_limit=60, input_period=4)
    assert found.verdict == "pass"
    tl = build_timeline(FIX / "werq_deep.json", None)
    out, _ = decorate.decorate(level, tl, lambda t: 311.58 * t, decorate.from_rules(_result(), CFG), CFG,
                               trace=sim.replay(level, list(found.inputs)))
    assert place.same_play(level, out, list(found.inputs))["same"]
