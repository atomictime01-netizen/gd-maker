from types import SimpleNamespace as NS

import pytest

from gdmaker.generate.design.director import describe, transition
from gdmaker.learned.assemble_v2 import _score
from gdmaker.learned.contract_v2 import COND_FIELDS, T_MAX
from gdmaker.learned.dataset_v2 import relative_intensities
from gdmaker.learned.music_v2 import requests


def test_intensity_ties_and_small_samples():
    assert relative_intensities([]) == []
    assert relative_intensities([5]) == [3]
    assert relative_intensities([1, 1, 1.03]) == [3, 3, 3]
    assert relative_intensities([1, 10]) == [2, 4]
    assert relative_intensities([1, 2, 3, 4, 5, 6, 7, 8])[::7] == [1, 5]


def test_pacing_prefers_rests_and_verified_candidates():
    rest = dict(int=0, cad=0, tr=3)
    busy = dict(int=2, cad=2, tr=0)
    quiet, many = [{"pass": True, "presses": n} for n in (0, 5)]
    assert _score(quiet, rest, 2) > _score(many, rest, 2)
    assert _score(quiet, busy, 2) < _score(many, busy, 2)
    assert _score({"pass": False}, rest, 2) < _score(many, rest, 2)


@pytest.mark.parametrize("speed", ["0.5x", "1x", "4x"])
def test_song_requests_cover_time_and_respect_contract(speed):
    tl = NS(beat_period=.6, drops=[3.], intensity=lambda t: .75)
    plan = [NS(t0=i * 17, t1=(i+1)*17, mode=m, stride=2, drop_at_start=False)
            for i, m in enumerate(("cube", "ship"))]
    spans = list(requests(tl, plan, speed=speed))
    assert spans[0]["start"] == 0 and spans[-1]["end"] == 34
    assert all(a["end"] == b["start"] for a, b in zip(spans, spans[1:]))
    assert all(0 < r["steps"] <= T_MAX and tuple(r["cond"]) == COND_FIELDS for r in spans)
    assert sum(r["transition"] == "drop" for r in spans) == 1


def test_director_counts_callbacks_and_excludes_failed_phrases():
    phrases = [NS(pattern=name, c0=i*10, c1=i*10+10, cells={(i*10, 0): "spike"},
                  check=NS(ok=True, presses_x=[1]), row_out=0)
               for i, name in enumerate(("tiles", "spikes", "tiles"))]
    result = describe(phrases, lambda c: .5, 5, "tiles")
    assert result["returns"] == 1 and result["recalled"] and result["hazards"] == 3
    assert result["empty_column_share"] == .9
    phrases[0].check.ok = False
    assert describe(phrases, lambda c: .5, 5)["score"] is None


def test_transition_uses_explicit_drop():
    assert transition(.8, .2, False) == "break"
    assert transition(.2, .8, False) == "build"
    assert transition(.8, .8, True) == "drop"
    assert transition(None, .8, False) == "steady"


def test_repairs_prefer_failed_search_to_unconfirmed_structural_violations():
    from gdmaker.generate.design.generator import _bad_x
    report = NS(verdict="unknown", search={"max_x": 48205}, death=None,
                violations=["cube-run at x=9585 (col 319.0)"])
    assert _bad_x(report, 5) == 48200
    report.verdict = "pass"
    assert _bad_x(report) == 9585


def test_ship_repair_preserves_unrelated_obstacles():
    from gdmaker.generate.design.generator import widen_near
    ph = [dict(cols=[10*i, 10*i+10], kind="bars", gap=4) for i in range(6)]
    overrides = {0: ("open", 6)}
    widen_near(ph, 35 * 30, overrides)
    assert overrides == {0: ("open", 6), 2: ("bars", 5), 3: ("bars", 5), 4: ("bars", 5)}


def test_fallback_descent_cannot_overrun_portal(monkeypatch):
    import random
    from gdmaker.generate.design import cube
    monkeypatch.setattr(cube, "choose", lambda layer, *a: "tiles" if layer == "ground" else "descend")
    monkeypatch.setattr(cube, "propose", lambda *a: [{}])
    monkeypatch.setattr(cube, "_check_phrase", lambda *a: NS(ok=True))
    original = cube.build

    def fixture(name, c, row, params):
        if name == "tiles":
            return cube.Phrase(name, c, c+17, row, 3, params)
        if name == "descend":
            return cube.Phrase(name, c, c+18, row, 0, params)
        return original(name, c, row, params)

    monkeypatch.setattr(cube, "build", fixture)
    ctx = cube.Context(lambda c: .7, [], 5)
    result = cube.compose(1543, 1569, ctx, random.Random(0))
    assert [p.pattern for p in result.phrases] == ["tiles", "drop"]
    assert result.phrases[-1].c1 == 1569 and result.phrases[-1].row_out == 0
