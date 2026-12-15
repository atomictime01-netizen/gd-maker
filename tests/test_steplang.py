"""Step language of the learned design generator (L1): tokens round-trip, and a hand-written section is built back
into something the simulator plays with the press it describes."""
import pytest

from gdmaker.learned import steplang as sl


def _step(**kw):
    e = {"dx": 0, "act": "jump", "land": 0, "ldx": -1, "surf": "ground", "pit": 0, "haz": 0, "ceil": None,
         "hang": 0, "thr": "none", "tdx": 0, "th": 0}
    e.update(kw)
    return e


def _enc(events, e=0, es="ground"):
    return {"prefix": {"mode": "cube", "speed": "1x", "band": "hard", "mini": 0, "grav": "up", "e": e, "es": es},
            "events": events}


def test_tokens_round_trip():
    enc = _enc([_step(dx=6, haz=2, thr="spike", tdx=2),
                _step(dx=5, act="orb_yellow", land="air", ldx=-1, surf="none", pit=1, ceil=2, hang=1),
                _step(dx=3, act="pad_pink", land=4, ldx=3, surf="deck", pit=1),
                _step(dx=4, act="fall", land=-4, surf="solid")])
    enc["music"] = {"INT": "3"}
    toks = sl.tokens(enc)
    assert len(toks) == 7 + 1 + sl.STEP_TOKENS * 4
    back = sl.parse(toks)
    assert back["prefix"] == enc["prefix"]
    assert back["events"] == enc["events"]
    assert back["music"] == {"INT": "3"}


def test_floor_kinds():
    assert sl.floor_rects("solid", 4, 0, 60) == [[0, 0.0, 60, 60.0]]          # from the ground up
    deck = sl.floor_rects("deck", 4, 0, 60)[0]
    assert deck[3] == 60.0 and deck[3] - deck[1] == 30.0                    # one block thick
    assert sl.floor_rects("ground", 0, 0, 60) == []


@pytest.mark.sim
def test_a_jump_over_spikes_is_built_and_needs_its_press():
    pytest.importorskip("gdmaker.sim")
    # run six columns, jump; what kills without the jump is a spike two columns on
    enc = _enc([_step(dx=6, haz=2, thr="spike", tdx=2), _step(dx=12, act="jump", land=0)])
    lay = sl.decode(sl.parse(sl.tokens(enc)), "1x", (True, True), 30 * 30)
    assert "error" not in lay, lay
    spikes = [o for o in lay["objects"] if o[0] == sl.SPIKE]
    assert spikes and all(o[2] == 15.0 for o in spikes)                      # on the ground, on the grid
    got = sl.play(lay, "1x", (True, True))
    assert got["pass"] and got["presses"] >= 1


@pytest.mark.sim
def test_player_and_play_work_on_the_python_engine(monkeypatch):
    """Regression (TASK-002): without the C++ core, _Engine falls back to the Python simulator, whose states have no
    view(); _Player.run and play() must work there too, with the same result as the C++ engine."""
    pytest.importorskip("gdmaker.sim")
    enc = _enc([_step(dx=6, haz=2, thr="spike", tdx=2), _step(dx=12, act="jump", land=0)])
    monkeypatch.setattr(sl, "ENGINE", "python")
    trace = sl._Player("1x", (True, True), 105.0).run([], [], [(150.0, "jump")], 600.0)
    assert trace and trace[-1][0] >= 600.0 and not any(t[3] for t in trace)
    assert min(t[1] for t in trace) == 0.0 and max(t[1] for t in trace) > 50.0       # it ran, jumped and landed
    lay = sl.decode(sl.parse(sl.tokens(enc)), "1x", (True, True), 30 * 30)
    assert "error" not in lay, lay
    got = sl.play(lay, "1x", (True, True))
    assert got["pass"] and got["presses"] >= 1
    monkeypatch.setattr(sl, "ENGINE", "auto")
    if sl._engine_name() == "cpp":                                                   # both engines agree
        assert sl.play(lay, "1x", (True, True))["presses"] == got["presses"]
