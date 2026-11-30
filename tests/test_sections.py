"""The section dataset (M5 redesign, step 3): stored layout, jump list, and the builder on a tiny level."""
import sys
from pathlib import Path

import pytest

from gdmaker.ir import LevelBuilder

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

META = {"level_id": 1, "stars": 2, "band": "easy", "downloads": 20000, "likes": 0, "featured": False, "epic": 0,
        "game_version": 22, "creator": "c", "copied_id": 0, "subset": "test", "split": "train"}


def _simulator():
    sim = pytest.importorskip("gdmaker.sim")
    try:
        sim._gdgen()
    except sim.SimulatorUnavailable as e:
        pytest.skip(str(e))
    return sim


def _level():
    """About 4 s at 1x: a spike, a three-block platform with a spike behind it, a spike, a block."""
    b = LevelBuilder()
    b.add("spike", 12)
    b.fill("block", range(20, 23)).add("spike", 23)
    b.add("spike", 34)
    b.add("block", 42)                       # so that the level is long enough
    return b.build()


@pytest.mark.sim
def test_builder_stores_layout_and_jump_list():
    _simulator()
    import build_sections as B
    from gdmaker.data import sections as S
    level = _level()
    out = B.analyse_level(level.to_level_string(), META, time_limit=10.0, near_s=0.5, tolerance=7.5)
    assert out["schema"] == B.SCHEMA and out["level_id"] == 1 and out["split"] == "train"
    assert len(out["sections"]) == 1
    sec = out["sections"][0]
    assert sec["reasons"] == [] and sec["mode"] == "cube" and sec["speed"] == "1x"
    # layout: the three blocks became one rectangle on the ground, the single block another
    assert sec["counts"] == {"solids": 4, "hazards": 3, "specials": 0, "rectangles": 2}
    assert sec["rects"][0] == [600.0, 0.0, 690.0, 30.0]
    assert [o[0] for o in sec["objects"]] == [8, 8, 8]
    # jump list: four required presses (spike, up onto the platform, spike, the last block), each a little
    # before its obstacle, each with a human-sized window
    assert sec["sim"] == "pass" and sec["retimed"]
    xs = [p[0] for p in sec["presses"]]
    assert len(xs) == 4
    assert 250 < xs[0] < 375 and 480 < xs[1] < 600 and 900 < xs[2] < 1035 and 1100 < xs[3] < 1260
    assert all(p[2] >= 100 for p in sec["presses"])
    # the stored layout, drawn again, is the level that was played: same objects, and it is still beatable
    again = S.layout_level(sec, sec["mode"], sec["speed"], **out["settings"])
    assert len(again.objects) == 5
    verdict, _inputs, _built = B.play_layout(again, sec["spawn_y"], sec["length"], 10.0)
    assert verdict == "pass"


@pytest.mark.sim
def test_layout_keeps_the_platform_the_player_stands_on():
    """A section that starts where the player stands at the very end of a platform: the platform ends before
    x = 0 but still carries the player (the hitbox reaches 15 units back), so the layout must keep it."""
    sim = _simulator()
    from gdmaker.data import sections as S
    level = LevelBuilder().fill("block", range(0, 11)).build()         # a platform from x = 0 to 330
    _c, _f, lvl, _s = sim._gdgen()
    from gdgen.sim.triggers import x_step
    header, objects = level.sim_input()
    built = lvl.build_level(header, objects)
    settled = S.settle(built, built.engine.timeline(S.speed_log_of(level, built, x_step)))
    sec = S.Section(340.0, 700.0, "cube", "1x", False, False, False)   # starts 10 units past the platform's end
    assert S.section_layout(level, sec, settled)["rects"] == [[-40.0, 0.0, -10.0, 30.0]]   # its last block
    assert S.section_layout(level, sec, settled, head=1.0)["rects"] == []


def _stored_section():
    return {"mode": "cube", "speed": "1x", "mini": False, "upside_down": False, "length": 812.5, "sim": "pass",
            "spawn_y": 135.0,
            "rects": [[-30.0, 0.0, 34.5, 30.0], [120.0, -15.0, 150.0, 1.5], [120.0, 60.0, 600.5, 61.5]],
            "objects": [[8, 105.0, 15.0, 0, 0, 0, []], [39, 300.5, 6.0, 180, 0, 1, []],
                        [36, 300.5, 90.0, 0, 0, 0, [["32", "0.75"], ["99", "1"]]], [1705, 640.0, 45.0, 37, 1, 0, []]],
            "presses": [[61.3, 1, 142, 16, 17], [240.0, 1, 200, 23, 24], [611.8, 30, 421, 50, 50]]}


def test_section_words_round_trip():
    from gdmaker.generate import section_tokens as T
    sec = _stored_section()
    words = T.words_of(sec, "normal")
    assert words[:8] == ["BOS", "M:cube", "V:1x", "B:normal", "L28", "E2", "J", "N2"]
    back = T.decode(words)
    assert (back["mode"], back["speed"], back["mini"], back["upside_down"]) == ("cube", "1x", False, False)
    assert (back["band"], back["length_blocks"], back["entry"]) == ("normal", 28, 2)
    assert back["presses"] == [61.5, 240.0, 612.0]                       # press places, to half a unit
    assert sorted(back["rects"]) == sorted(sec["rects"])                 # the layout comes back exactly
    assert sorted(back["objects"]) == sorted(sec["objects"])
    vocab = {w: i for i, w in enumerate(T.build_vocab([words]))}
    assert T.encode(words, vocab) is not None and T.encode(words + ["O9999"], vocab) is None


def test_section_words_unknown_rhythm_and_refusals():
    from gdmaker.generate import section_tokens as T
    sec = dict(_stored_section(), sim="fail")
    words = T.words_of(sec, "hard")
    assert "E?" in words and "J?" in words and "JEND" not in words
    assert T.decode(words)["presses"] is None
    no_press = T.decode(T.words_of(dict(_stored_section(), presses=[]), "hard"))
    assert no_press["presses"] == []
    # something far left of the section, or far below the ground, cannot be written: a reason comes back
    assert isinstance(T.words_of(dict(_stored_section(), rects=[[-200.0, 0.0, 10.0, 30.0]]), "hard"), str)
    assert isinstance(T.words_of(dict(_stored_section(), objects=[[8, 50.0, -120.0, 0, 0, 0, []]]), "hard"), str)
    # a sampled sequence that breaks the grammar is refused
    for bad in (words[:-1], words[:5] + words[6:], [w for w in words if w != "R"]):
        with pytest.raises(ValueError):
            T.decode(bad)


def test_training_file_has_no_ids_and_follows_the_splits():
    from gdmaker.generate import section_tokens as T
    sec = dict(_stored_section(), reasons=[], retimed=True)
    levels = [
        {"level_id": 11, "band": "easy", "split": "train", "creator": "a", "sections": [sec, dict(sec, sim="fail")]},
        {"level_id": 12, "band": "easy", "split": "train", "creator": "a",
         "sections": [dict(sec, retimed=False), dict(sec, mode="ship"), dict(sec, reasons=["slope"]), dict(sec, length=90.0)]},
        {"level_id": 13, "band": "easy", "split": "val", "creator": "b", "sections": [sec]},
        {"level_id": 14, "band": "easy", "split": "test", "creator": "c", "sections": [sec]},
        {"level_id": 15, "error": "x"},
    ]
    data = T.training_file(levels, min_count=1)
    assert data["schema"] == T.FILE_SCHEMA and set(data) == {"schema", "mode", "vocab", "max_words", "train", "train_half", "val", "info"}
    assert len(data["train"]) == 3 and len(data["val"]) == 1                 # ship, slope, fragment and test left out
    info = data["info"]
    assert info["train_with_jump_list"] == 1 and info["rhythm_dropped_not_retimed"] == 1
    words = [[data["vocab"][i] for i in seq] for seq in data["train"]]
    assert all(T.decode(w)["rects"] for w in words)
    # half of the two training levels: all sequences of one level, none of the other (level 11 has 2, level 12 has 1)
    assert info["train_levels"] == 2 and info["train_half_levels"] == 1
    assert len(data["train_half"]) in (1, 2) and all(0 <= i < 3 for i in data["train_half"])
    assert T.training_file(levels, min_count=1)["train_half"] == data["train_half"]      # same seed, same half
    text = str(data)
    assert "level_id" not in text and "creator" not in text


def test_training_file_drops_empty_layouts_and_caps_each_level():
    from gdmaker.generate import section_tokens as T
    sec = dict(_stored_section(), reasons=[], retimed=True)
    empty = dict(sec, rects=[], objects=[], presses=[])
    levels = [{"level_id": 21, "band": "hard", "split": "train", "creator": "a", "sections": [sec] * 7 + [empty] * 50},
              {"level_id": 22, "band": "hard", "split": "train", "creator": "b", "sections": [sec, empty]},
              {"level_id": 23, "band": "hard", "split": "val", "creator": "c", "sections": [sec] * 9}]
    data = T.training_file(levels, min_count=1, max_per_level=5)
    info = data["info"]
    assert info["left_out_empty_layout"] == 51                       # nothing to learn from an empty layout
    assert info["left_out_over_level_cap"] == 2 + 4                  # 7 -> 5 (train) and 9 -> 5 (val)
    assert len(data["train"]) == 5 + 1 and len(data["val"]) == 5
    words = [[data["vocab"][i] for i in seq] for seq in data["train"]]
    assert all(T.decode(w)["rects"] or T.decode(w)["objects"] for w in words)
    assert T.training_file(levels, min_count=1, max_per_level=5)["train"] == data["train"]     # same seed, same choice
