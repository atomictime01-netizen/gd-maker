"""Mined steps (gdmaker.data.steps, creative plan step B1): what a landing is called, headroom, and one replay."""
import pytest

from gdmaker.data import steps as S

W = 600.0   # a wide floor: 20 blocks


def test_ground():
    assert S.support_at([], 300.0, 0.0) == "ground"


def test_filled_and_pillar():
    assert S.support_at([[0.0, 0.0, W, 60.0]], 300.0, 60.0) == "filled"
    assert S.support_at([[300.0, 0.0, 330.0, 90.0]], 315.0, 90.0) == "pillar"
    # stacked rectangles count as one filled column
    assert S.support_at([[0.0, 0.0, W, 30.0], [0.0, 30.0, W, 90.0]], 300.0, 90.0) == "filled"


def test_floating_kinds():
    assert S.support_at([[0.0, 60.0, W, 90.0]], 300.0, 90.0) == "deck"
    assert S.support_at([[0.0, 76.0, W, 90.0]], 300.0, 90.0) == "slab"
    assert S.support_at([[0.0, 60.0, W, 150.0]], 300.0, 150.0) == "thick_floating"
    # a deck with a support column at its left end that reaches the ground
    assert S.support_at([[0.0, 90.0, W, 120.0], [0.0, 0.0, 30.0, 90.0]], 300.0, 120.0) == "bridged"


def test_standing_on_a_floor_edge():
    # the player's centre 10 units past the end of the floor still stands on it
    assert S.support_at([[0.0, 60.0, 300.0, 90.0]], 310.0, 90.0) == "deck"
    assert S.support_at([[0.0, 60.0, 300.0, 90.0]], 340.0, 90.0) == "object"


def test_headroom():
    room, hang = S.headroom([[0.0, 150.0, W, 180.0]], [], 100.0, 200.0, 60.0)
    assert room == 3.0 and not hang
    room, hang = S.headroom([], [[8, 150.0, 105.0, 180.0, 0, 0, []]], 100.0, 200.0, 60.0)
    assert room is None and hang


@pytest.mark.sim
def test_replay_one_spike():
    """Flat ground with one spike: the press that clears it is a jump from the ground back onto the ground."""
    sec = {"mode": "cube", "sim": "pass", "mini": False, "upside_down": False, "speed": "1x", "length": 600.0,
           "seconds": 600.0 / 311.58, "spawn_y": 105.0, "rects": [], "objects": [[8, 300.0, 15.0, 0, 0, 0, []]]}
    out = None
    for x in range(150, 300, 5):
        sec["presses"] = [[float(x), 1, 100, 0, 0]]
        out = S.replay_steps(sec, (False, False))
        if "error" not in out:
            break
    assert out is not None and "error" not in out, out
    (step,) = out["steps"]
    assert step["action"] == "jump" and step["dh"] == 0 and step["support"] == "ground"
    assert step["hazards_below"] == 1 and step["ceiling"] is None and not step["pit"]
    assert out["pads"] == []
