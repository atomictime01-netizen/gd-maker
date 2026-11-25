"""Music adapter (schema handling, timeline), planner, and template calibration (M3)."""
import json
from pathlib import Path

import numpy as np
import pytest

from gdmaker.music import SchemaError, build_timeline, load_result
from gdmaker.plan import make_plan

FIX = Path(__file__).parent / "fixtures" / "sonora"
ROOT = Path(__file__).resolve().parents[1]
CFG = json.loads((ROOT / "configs" / "generate_easy.json").read_text(encoding="utf-8"))


def test_unknown_schema_fails_loudly(tmp_path):
    bad = json.loads((FIX / "werq_deep.json").read_text(encoding="utf-8"))
    bad["schema"] = "sonora.analysis/2"
    p = tmp_path / "r.json"
    p.write_text(json.dumps(bad), encoding="utf-8")
    with pytest.raises(SchemaError):
        load_result(p)


def test_quick_mode_is_rejected():
    with pytest.raises(SchemaError):
        load_result(FIX / "werq_quick.json")         # no sections in quick mode (docs/MUSIC_INTEGRATION.md)


def test_timeline_from_fixture_without_audio():
    tl = build_timeline(FIX / "werq_deep.json", None)
    assert tl.duration > 60 and len(tl.beats) > 100
    assert 60 < tl.tempo_bpm < 200
    assert np.all(np.diff(tl.beats) > 0)
    assert len(tl.downbeats) == len(tl.beats[0::4])
    assert 0.0 <= tl.intensity(30.0) <= 1.0


def test_plan_structure():
    tl = build_timeline(FIX / "werq_deep.json", None)
    plan = make_plan(tl, CFG)
    assert plan[0].mode == "cube" and plan[-1].mode == "cube"          # intro and outro are cube
    assert plan[0].t0 == 0.0 and abs(plan[-1].t1 - tl.duration) < 1e-6
    assert all(a.t1 == b.t0 for a, b in zip(plan, plan[1:]))          # contiguous
    assert all(p.t1 - p.t0 >= CFG["min_section_s"] - 1e-6 for p in plan[1:-1])
    changes = sum(1 for a, b in zip(plan, plan[1:]) if a.mode != b.mode)
    assert changes <= 10                                                 # easy band: <= 10 mode changes


@pytest.mark.sim
def test_template_calibration_matches_obstacle_table():
    sim = pytest.importorskip("gdmaker.sim")
    try:
        sim._gdgen()
    except sim.SimulatorUnavailable as e:
        pytest.skip(str(e))
    from gdmaker.generate.templates import calibrate
    c = calibrate("spike", "1x")
    assert c.ok and -120 < c.press_dx < 0                   # press shortly before the spike
    assert abs(c.window_ms - 238) < 10                      # obstacle table: single spike at 1x = 238 ms
    pad = calibrate("pad_over", "1x")
    assert pad.ok and pad.event_dx is not None              # the pad clears its spikes with no input


def test_ship_after_buildup_starts_at_the_drop():
    """A ship section that opens with a build-up starts where the loudness reaches its plateau (2026-11-25)."""
    from gdmaker.music.adapter import MusicTimeline, Section
    from gdmaker.plan import make_plan
    beats = np.arange(0.5, 90.0, 0.5)
    t = np.arange(0, 90, 0.1)
    # Quiet intro, then a section that builds from 20 s and drops at 34 s into a loud plateau; then quiet again.
    # Like sonora's curve, each value is a 3 s window timed at its END, so the drop shows as a rise 34 -> 37 s.
    loud = np.interp(t, [0, 20, 34, 37, 60, 63, 90], [0.3, 0.5, 0.75, 1.0, 1.0, 0.4, 0.3])
    tl = MusicTimeline(duration=90.0, tempo_bpm=120, beat_period=0.5, beats=beats, downbeats=beats[::4],
                       onset_times=np.zeros(0), onset_strength=np.zeros(0), onset_low=np.zeros(0),
                       sections=[Section(0, 20, None, 40, 40, -15), Section(20, 60, None, 80, 80, -7),
                                 Section(60, 75, None, 40, 40, -15), Section(75, 90, None, 40, 40, -15)],
                       loud_t=t, loud_v=loud)
    plan = make_plan(tl, CFG)
    ship = next(p for p in plan if p.mode == "ship")
    assert 33.5 <= ship.t0 <= 36.5, ship                      # at the drop (~34-36 s), not at the 20 s boundary
    prev = plan[plan.index(ship) - 1]
    assert prev.mode == "cube" and prev.t1 == ship.t0         # the build-up stays cube
