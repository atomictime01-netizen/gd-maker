"""The validator: verdicts on known-pass / known-fail levels (M2)."""
import pytest

from gdmaker.ir import LevelBuilder

sim = pytest.importorskip("gdmaker.sim")


@pytest.fixture(scope="module", autouse=True)
def ready():
    try:
        sim._gdgen()
    except sim.SimulatorUnavailable as e:
        pytest.skip(str(e))


@pytest.mark.sim
def test_easy_level_is_playable():
    from gdmaker.validate import validate
    r = validate(LevelBuilder().add("spike", 12).fill("spike", (20, 21)).build(), band="easy", time_limit=60)
    assert r.playable, r.summary()
    assert r.verdict == "pass" and r.reasons == []


@pytest.mark.sim
def test_wall_is_impossible_and_death_is_named():
    from gdmaker.validate import validate
    b = LevelBuilder().add("spike", 10)
    b.column("block", 20, range(3))
    r = validate(b.build(), band="easy", time_limit=60)
    assert r.verdict == "fail" and not r.playable
    assert r.death is not None and r.death.object_name == "block"


@pytest.mark.sim
def test_triple_spike_is_passable_but_not_easy():
    from gdmaker.validate import validate
    r = validate(LevelBuilder().fill("spike", (12, 13, 14)).build(), band="easy", time_limit=60)
    assert r.verdict == "pass" and not r.playable
    # Since 2026-11-30 the hazard-run limit is not applied along a passing path; the triple is rejected for the
    # reason that matters, its 46 ms tap (easy needs 100 ms).
    assert any(v.startswith("tap-window") for v in r.violations)


@pytest.mark.sim
@pytest.mark.slow
def test_blocked_ship_tunnel_is_a_structural_fail():
    from gdmaker.validate import validate
    b = LevelBuilder()
    b.fill("block", range(8, 12), row=3).add("ship_portal", 10, 1).fill("block", range(12, 40), row=9)
    b.column("block", 25, range(0, 9))
    r = validate(b.build(), band="easy", time_limit=120)
    assert r.verdict == "fail"
    assert any("blocked" in x for x in r.reasons) or r.death is not None
