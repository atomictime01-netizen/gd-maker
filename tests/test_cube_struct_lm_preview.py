"""The preview drawn by the trained structure model (TASK-017; scripts/cube_struct_lm_preview.py)."""
import json
import subprocess
import sys
from collections import Counter
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import cube_struct_lm_preview as V  # noqa: E402
from gdmaker.learned import cube_struct as CS  # noqa: E402

TABLE = {"schema": "gdmaker.cube_struct_types/1", "types": {
    "hazard:6x12": {"place": {"0": [15.0, 15.0]}, "draw": 8, "count": 5, "verified": True, "allow_listed": True},
    "portal_mode:13": {"place": {"0": [15.0, 15.0]}, "draw": 13, "count": 5, "verified": False, "allow_listed": True}}}
FLOOR = "S:platform L DX1 GROUND W B4 R0 H B1 R0".split()
SPIKE = "O:hazard:6x12 DX2 Y0".split()
SLOT = {"section": 0, "ticks": [0, 1400], "stand_x": 0.0, "x0": 150.0, "room": 1700.0, "level": "mid"}


def types():
    return CS.Types(TABLE)


def words(*phrases):
    return V.header() + [w for p in phrases for w in p] + ["END"]


def row(tokens, ended=True, **kw):
    return {"section": 0, "candidate": 0, "seed": [1, 0, 0], "level": "mid", "write_seconds": 0.0, "supplied_by_code": 0,
            "sampled": len(tokens) - 13, "tokens": tokens, "ended": ended, **kw}


def verdict(candidate, passes=True, copy=None, tier=0, kinds=("pillar",), floors=1, presses=3, failed=None):
    return {"candidate": candidate, "passes": passes, "valid": True, "playable": passes, "failed": failed, "id_tier": tier,
            "kinds_near_route": list(kinds), "floor_heights": floors, "required_presses": presses, "copy": {"near_copy_of": copy}}


# ---------------------------------------------------------------- the choice
def test_no_passing_candidate_means_none_and_never_a_stand_in():
    rows = [verdict(0, False, failed="no_route: x"), verdict(1, False, failed="no_press_needed")]
    assert V.choose(rows) is None and V.choose([]) is None


def test_a_near_copy_is_not_chosen_even_when_it_is_the_richest():
    rows = [verdict(0, kinds=("pillar", "stone", "orb"), copy=[5, 1]), verdict(1)]
    assert V.choose(rows) == 1 and V.choose(rows[:1]) is None
    assert V.account(rows)["thrown_away"] == {"near_copy": 1}


def test_checked_objects_come_first_then_richness():
    rows = [verdict(0, tier=2, kinds=("a", "b", "c")), verdict(1, kinds=("a",), presses=9), verdict(2, kinds=("a", "b")), verdict(3, kinds=("a", "b"), floors=4)]
    assert V.choose(rows) == 3 and V.choose(rows[:2]) == 1


def test_every_candidate_is_accounted_for():
    rows = [verdict(0), verdict(1, copy=[1, 1]), verdict(2, False, failed="no_route: a"), verdict(3, False, failed="no_route: b"),
            verdict(4, False, failed="no_end: c")]
    a = V.account(rows)
    assert a["thrown_away"] == {"no_route": 2, "near_copy": 1, "no_end": 1} and a["passed"] == 1
    assert a["passed"] + sum(a["thrown_away"].values()) == a["sampled"] == 5


def test_object_ids_are_sorted_by_what_was_checked_in_the_game():
    assert [V.id_tier(i) for i in ({1, 8, 35, 36, 140}, {1, 103}, {1, 9}, set())] == [0, 1, 2, 0]


# ---------------------------------------------------------------- thrown away before playing
@pytest.mark.parametrize("r, why", [
    (row(words(FLOOR), ended=False), "no_end"),
    (row(words("S:platform L DX1 W".split())), "unreadable"),
    (row(words("O:portal_mode:13 DX2 Y0".split())), "holds_a_portal"),
    (row(words("S:platform L DX56 GROUND W B4 R0 H B1 R0".split())), "outside_its_slot")])
def test_bad_sentences_are_named_and_never_repaired(r, why):
    v = V.judge(r, SLOT, types())
    assert not v["passes"] and v["failed"].startswith(why)


def test_the_playing_gates():
    ok = {"all_4_tick_taps_status": "alive", "required_presses": 2, "hold_only_presses": 0, "taps_under_17_ticks": 0}
    assert V.after_playing(ok, True) is None
    assert V.after_playing(ok, False).startswith("not_a_resting_cube")
    for change, why in (({"all_4_tick_taps_status": "dead"}, "dies"), ({"required_presses": 0}, "no_press"), ({"hold_only_presses": 1}, "hold_only"),
                        ({"taps_under_17_ticks": 1}, "taps_under")):
        assert V.after_playing({**ok, **change}, True).startswith(why)


# ---------------------------------------------------------------- what gets into the level
def test_every_object_comes_from_a_phrase_and_nothing_else():
    tokens = words(FLOOR, SPIKE, FLOOR)
    whole, parts = CS.render(tokens, types(), CS.CHOSEN), V.trace(tokens, types())
    assert [p["words"] for p in parts] == [FLOOR, SPIKE, FLOOR] and [p["kind"] for p in parts] == ["platform", "spike", "platform"]
    for name in ("rects", "objects"):
        assert Counter(json.dumps(x) for p in parts for x in p[name]) == Counter(json.dumps(x) for x in whole[name])
    got = V.objects_of(parts, 150.0)
    assert {q for _o, q in got} == {0, 1, 2} and sum(o.id == 8 for o, _ in got) == len(whole["objects"]) == 1
    area = sum((r[2] - r[0]) * (r[3] - r[1]) for r in whole["rects"])
    assert sum(o.id == 1 for o, _ in got) * 900 == area                       # whole blocks here: the same ground, only cut
    assert V.objects_of([], 0.0) == []


@pytest.mark.parametrize("rect", [[0, 0, 300, 30], [3, 0, 100, 47], [0, 0, 12, 200], [0, 60, 30, 90]])
def test_no_block_is_larger_than_a_block(rect):
    from gdmaker.learned import song_v2 as S
    got = V.tiles(rect, 30.0)
    assert got and max(max(S.scales(o)) for o in got) <= 1.0
    covered = sum(S.scales(o)[0] * S.scales(o)[1] * 900 for o in got)
    assert covered == pytest.approx((rect[2] - rect[0]) * (rect[3] - rect[1]), abs=0.1)


def test_the_slots_tile_the_song_and_leave_a_run_up():
    got = V.slots([4.0 * k for k in range(9)], [1.0] * 8, (0.8, 1.2), 300.0)
    assert len(got) == V.SECTIONS and all(a["ticks"][1] == b["ticks"][0] for a, b in zip(got, got[1:]))
    assert all(s["x0"] % 30 == 0 and V.RUN_UP <= s["x0"] - s["stand_x"] < V.RUN_UP + 30 for s in got)
    assert all(s["x0"] + s["room"] == pytest.approx(s["end_x"]) and s["room"] > V.LENGTH_BLOCKS * 30 for s in got)


def test_the_request_is_thirteen_words():
    h = V.header()
    assert len(h) == 13 and h[8:10] == ["B0", "R30"] and CS.render(h + ["END"], types(), CS.CHOSEN)["length"] == V.LENGTH_BLOCKS * 30


# ---------------------------------------------------------------- the rest
def test_no_torch_and_no_onnxruntime():
    code = ("import sys; sys.path[:0] = [sys.argv[1], sys.argv[1] + '/scripts']; import cube_struct_lm_preview, cube_struct_lm_preview_report; "
            "from gdmaker.learned import song_v2; import s7_tap_windows; print([m for m in ('torch', 'onnxruntime') if m in sys.modules])")
    out = subprocess.run([sys.executable, "-I", "-c", code, str(ROOT)], capture_output=True, text=True, timeout=120)
    assert out.stdout.strip() == "[]", out.stderr


def test_the_saved_report_owns_up_to_everything():
    path = V.PREVIEW / "joined_report.json"
    if not path.exists():
        pytest.skip("the preview is not in git")
    rep = json.loads(path.read_text(encoding="utf-8"))
    assert rep["code_invented_obstacles"] == rep["flat_stand_ins"] == 0
    for e in rep["sections"]:
        assert len(e["candidates"]) == V.N == e["yield"]["sampled"] == e["yield"]["passed"] + sum(e["yield"]["thrown_away"].values())
        assert e["chosen"] == V.choose(e["candidates"]) and (e["chosen"] is not None or rep["blocker"])
        if e["chosen"] is not None:
            c = next(r for r in e["candidates"] if r["candidate"] == e["chosen"])
            assert c["supplied_by_code"] == 0 and {"nearest", "jaccard", "near_copy_of"} <= set(c["copy"]) and e["from_the_model"]["tokens"]
    if not rep["blocker"]:
        assert rep["same_objects_as_the_model_drew"] and rep["largest_block_scale"] <= 1.0 and rep["replay_from_disk"]["past_the_goal"]
