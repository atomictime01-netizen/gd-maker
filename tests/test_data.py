"""Training-data pipeline (M4): canonical objects, time mapping, flags, splits."""
import importlib.util
from pathlib import Path

import pytest

from gdmaker.data.extract import canonical_id, gameplay_record, time_map
from gdmaker.data.filters import level_flags
from gdmaker.ir import LevelBuilder, LevelIR, LevelObject, new_level_settings

ROOT = Path(__file__).resolve().parents[1]


def test_canonical_ids_merge_skins_but_keep_types():
    assert canonical_id(1) == 1
    assert canonical_id(94) == 1                 # another 30x30 solid skin -> the allow-listed block
    assert canonical_id(216) == 8                # a coloured spike with the same hitbox -> the spike
    assert canonical_id(36) == 36 and canonical_id(141) == 141    # orbs keep their identity
    assert canonical_id(13) == 13 and canonical_id(201) == 201    # portals too
    assert canonical_id(901) is None             # a trigger is not a gameplay object
    assert canonical_id(999999) is None


def test_time_map_follows_speed_portals_and_song_offset():
    b = LevelBuilder(new_level_settings(song_offset=2.0))
    b.add("speed_2x", 20, 1).add("spike", 40)
    level = b.build()
    f = time_map(level)
    x_portal, x_spike = 15 + 30 * 20, 15 + 30 * 40
    assert f(x_portal) == pytest.approx(x_portal / 311.58)
    assert f(x_spike) == pytest.approx(x_portal / 311.58 + (x_spike - x_portal) / 387.42)
    rec = gameplay_record(level)
    spike = next(r for r in rec["objects"] if r[3] == 8)
    assert spike[0] == pytest.approx(f(x_spike) + 2.0, abs=1e-3)      # song time = level time + offset
    assert rec["columns"][:4] == ["t", "x", "y", "cid"]


def test_record_drops_decoration_triggers_and_no_touch():
    level = LevelIR(settings=new_level_settings(), objects=[
        LevelObject(8, 315, 15), LevelObject(901, 400, 15),                 # spike, move trigger
        LevelObject(1, 500, 15, extra=(("121", "1"),)),                     # no-touch block = decoration
        LevelObject(5, 600, 15)])                                           # a decoration object
    rec = gameplay_record(level)
    assert [r[4] for r in rec["objects"]] == [8]


def test_flags():
    plain = LevelBuilder().add("spike", 10).build()
    f = level_flags(plain)
    assert f.static_gameplay and f.sim_friendly and f.reason == ""

    dual = LevelIR(settings=new_level_settings(), objects=[LevelObject(286, 300, 45), LevelObject(8, 400, 15)])
    assert level_flags(dual).dual and not level_flags(dual).static_gameplay

    moved = LevelIR(settings=new_level_settings(), objects=[
        LevelObject(1, 300, 15, extra=(("57", "7"),)),                      # a block in group 7
        LevelObject(901, 100, 15, extra=(("51", "7"),)),                    # a move trigger targeting group 7
        LevelObject(8, 500, 15)])
    fm = level_flags(moved)
    assert fm.moved_share == 0.5 and not fm.static_gameplay
    assert fm.sim_friendly                       # a plain move trigger is something the simulator runs

    rotated = LevelIR(settings=new_level_settings(), objects=[
        LevelObject(1, 300, 15, extra=(("57", "7"),)), LevelObject(1346, 100, 15, extra=(("51", "7"),))])
    assert level_flags(rotated).reason == "moving-gameplay"


def test_split_is_stable_and_by_creator():
    spec = importlib.util.spec_from_file_location("build_dataset", ROOT / "scripts" / "build_dataset.py")
    bd = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bd)
    assert bd.split_of("creator-123") == bd.split_of("creator-123")
    counts = {"train": 0, "val": 0, "test": 0}
    for i in range(2000):
        counts[bd.split_of(f"c{i}")] += 1
    assert 0.85 < counts["train"] / 2000 < 0.95 and counts["val"] > 50 and counts["test"] > 50


def test_alignment_measure_sees_sync_and_the_contact_lead():
    """scripts/m4_song_pilot.py: markers on the song's onsets score a high lift; markers that trail the onsets by
    the contact lead (the player touches an object before its centre reaches it) only show up in hit_contact."""
    import numpy as np
    spec = importlib.util.spec_from_file_location("m4_song_pilot", ROOT / "scripts" / "m4_song_pilot.py")
    sp = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(sp)
    rng = np.random.default_rng(0)
    beats = np.arange(0.5, 120.0, 0.5)
    onsets = np.sort(rng.uniform(1, 119, 200))                      # irregular hits, so chance agreement stays low
    feat = {"onset_times": onsets.tolist(), "beats": beats.tolist()}
    on_hits = sp._alignment(onsets[::3], feat, np.random.default_rng(1))
    assert on_hits["hit"] == 1.0 and on_hits["hit"] - on_hits["baseline"] > 0.5
    assert abs(on_hits["best_lag_ms"]) <= 10
    late = sp._alignment(onsets[::3] + sp.CONTACT_S, feat, np.random.default_rng(1))
    assert late["hit_contact"] == 1.0 and late["hit"] < 0.5
    assert abs(late["best_lag_ms"] + sp.CONTACT_S * 1000) <= 10
    unrelated = sp._alignment(np.sort(rng.uniform(1, 119, 60)), feat, np.random.default_rng(1))
    assert abs(unrelated["hit"] - unrelated["baseline"]) < 0.15
    assert sp._alignment(onsets[:5], feat, np.random.default_rng(1)) == {"n": 5}      # too few markers to judge
