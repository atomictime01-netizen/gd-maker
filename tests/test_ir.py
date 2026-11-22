"""LevelIR: settings mapping, object fields and the round-trip guarantee (see gdmaker/ir/model.py)."""
from pathlib import Path

import pytest

from gdmaker.ir import LevelBuilder, LevelIR, LevelObject, LevelSettings, new_level_settings
from gdmaker.ir.compare import semantic_equal, semantic_form

FIXTURES = Path(__file__).parent / "fixtures" / "levels"


def test_ir_to_text_to_ir_is_exact():
    b = LevelBuilder(new_level_settings(start_mode="ship", start_speed="2x", song_offset=1.25))
    b.add("block", 3).add("spike", 5, rotation=180).add("yellow_orb", 7.5, 2, flip_x=True)
    level = b.build()
    again = LevelIR.from_text(level.to_text())
    assert again == level
    assert LevelIR.from_text(level.to_level_string()) == level


@pytest.mark.parametrize("path", sorted(FIXTURES.glob("*.txt")), ids=lambda p: p.stem)
def test_fixture_text_roundtrip(path):
    text = path.read_text().strip()
    level = LevelIR.from_text(text)
    assert semantic_equal(level.to_text(), text)
    assert LevelIR.from_text(level.to_text()) == level


def test_semantic_compare_ignores_spelling_but_not_values():
    a = "kA2,0,kA13,0;1,8,2,15.0,3,15,4,0;"
    assert semantic_equal(a, "kA13,0;1,8,2,15,3,15;")            # spelling, default flip, absent settings
    assert not semantic_equal(a, "kA13,0;1,8,2,16,3,15;")         # a real change
    assert not semantic_equal(a, "kA2,1;1,8,2,15,3,15;")          # start mode differs
    assert semantic_form(a)[2] == [[("1", 8.0), ("2", 15.0), ("3", 15.0)]]


def test_settings_header_mapping():
    s = LevelSettings(start_mode="wave", start_speed="0.5x", start_mini=True, start_upside_down=True,
                      song_offset=12.5, fix_gravity_bug=True)
    pairs = dict(s.to_pairs())
    assert pairs["kA2"] == "4"      # wave is index 4 in the kA2 order
    assert pairs["kA4"] == "1"      # kA4 1 = slow (0.5x)
    assert pairs["kA3"] == "1" and pairs["kA11"] == "1" and pairs["kA13"] == "12.5" and pairs["kA32"] == "1"
    assert LevelSettings.from_pairs(s.to_pairs()) == s


def test_absent_header_keys_mean_defaults():
    level = LevelIR.from_text("kA13,0;1,1,2,15,3,15;")
    assert level.settings == LevelSettings()
    assert level.settings.fix_gravity_bug is False


def test_invalid_settings_rejected():
    with pytest.raises(ValueError):
        LevelSettings(start_mode="jetpack")
    with pytest.raises(ValueError):
        LevelSettings(start_speed="5x")


def test_object_extra_keys_kept_in_order():
    o = LevelObject.from_pairs((("1", "1"), ("2", "465"), ("3", "45"), ("155", "1"), ("21", "1004")))
    assert o.extra == (("155", "1"), ("21", "1004"))
    assert o.to_pairs()[-2:] == (("155", "1"), ("21", "1004"))


def test_builder_grid_positions():
    level = LevelBuilder().add("block", col=0, row=0).add("spike", col=10, row=2).build()
    assert (level.objects[0].x, level.objects[0].y) == (15.0, 15.0)
    assert (level.objects[1].x, level.objects[1].y) == (315.0, 75.0)
    assert level.settings.fix_gravity_bug and level.settings.fix_radius_collision   # new 2.209 level defaults
    assert dict(level.header_pairs())["kS38"].startswith("1_40_2_125")             # default colours present
