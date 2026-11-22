"""The .gdlvl exporter: our own reader, and gmdkit as an independent reader."""
import pytest

from gdmaker.export import SongRef, build_plist, read_gdlvl, write_gdlvl
from gdmaker.ir import LevelBuilder


def _level():
    return LevelBuilder().add("spike", 12).add("yellow_orb", 15, 2).add("ship_portal", 20, 1).build()


@pytest.mark.parametrize("variant", ["full", "minimal"])
def test_write_read_roundtrip(tmp_path, variant):
    level = _level()
    path = write_gdlvl(level, tmp_path / "t.gdlvl", name="gd-maker <test> & co", song=SongRef(custom_id=1600001),
                       variant=variant)
    data, again = read_gdlvl(path)
    assert again == level
    assert data["kCEK"] == 4 and data["k2"] == "gd-maker <test> & co"
    assert data["k21"] == 2 and data["k13"] is True
    assert data["k50"] == 51 and data["k48"] == 3 and data["k45"] == 1600001
    assert ("k101" in data) == (variant == "full")


def test_official_song_and_default_song():
    level = _level()
    assert "<k>k8</k><i>3</i>" in build_plist(level, "x", SongRef(official_index=3))
    plain = build_plist(level, "x")
    assert "<k>k8</k>" not in plain and "<k>k45</k>" not in plain


def test_rejects_wrong_extension(tmp_path):
    with pytest.raises(ValueError):
        write_gdlvl(_level(), tmp_path / "t.gmd", name="x")


def test_gmdkit_reads_our_file(tmp_path):
    level_mod = pytest.importorskip("gmdkit.models.level")
    path = write_gdlvl(_level(), tmp_path / "t.gdlvl", name="gmdkit check", song=SongRef(custom_id=1600001))
    g = level_mod.Level.from_file(str(path))
    assert g.get("k2") == "gmdkit check"
    assert g.get("k45") == 1600001
    assert g.get("k50") == 51
