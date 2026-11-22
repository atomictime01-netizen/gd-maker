"""Simulator bridge (needs external/gd-levelgen) and the debug renderer.

Known-pass and known-fail fixtures from M0 (docs/research/gd-levelgen.md §3). These run on whichever engine is
available; the C++ core makes them fast, the Python engine takes a few seconds each.
"""
from pathlib import Path

import pytest

from gdmaker.ir import LevelIR

FIXTURES = Path(__file__).parent / "fixtures" / "levels"

sim = pytest.importorskip("gdmaker.sim")


def _load(name: str) -> LevelIR:
    return LevelIR.from_text((FIXTURES / f"{name}.txt").read_text())


@pytest.fixture(scope="module")
def ready():
    try:
        sim._gdgen()
    except sim.SimulatorUnavailable as e:
        pytest.skip(str(e))


@pytest.mark.sim
@pytest.mark.parametrize("name, verdict", [
    ("m0_flat_spike", "pass"),
    ("m0_orb_spike_pit", "pass"),
    ("m0_gravity_speed", "pass"),
    ("m0_tall_wall", "fail"),
    ("m0_impossible_spikes", "fail"),
])
def test_known_verdicts(ready, name, verdict):
    out = sim.search(_load(name), time_limit=60)
    assert out.verdict == verdict, out.summary()


@pytest.mark.sim
def test_replay_follows_planned_route(ready):
    level = _load("m0_gravity_speed")
    out = sim.search(level, time_limit=60)
    trace = sim.replay(level, out.inputs)
    assert not trace.dead
    assert [(m, u, s) for m, u, s, _ in trace.route()] == [
        ("cube", False, "1x"), ("cube", False, "2x"), ("cube", True, "2x"), ("cube", False, "2x"),
        ("cube", False, "1x")]


@pytest.mark.sim
def test_pruned_failure_is_unknown(ready):
    # A tiny frontier cap prunes the search, so a failure there must not count as "fail".
    out = sim.search(_load("m0_orb_spike_pit"), max_frontier=4, time_limit=30)
    assert out.verdict in ("pass", "unknown")


def test_render_writes_png(tmp_path):
    from gdmaker.render import render_level
    path = render_level(_load("m0_gravity_speed"), tmp_path / "x.png", title="test")
    assert path.exists() and path.stat().st_size > 1000
