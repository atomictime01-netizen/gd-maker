"""Musicality v2: obstacles follow the music's accents (gdmaker.generate.baseline.cube_segment_accents)."""
import json
from pathlib import Path

import numpy as np
import pytest

from gdmaker.music.adapter import MusicTimeline, Section
from gdmaker.plan import PlanSegment

ROOT = Path(__file__).resolve().parents[1]
CFG = json.loads((ROOT / "configs" / "generate_easy.json").read_text(encoding="utf-8"))

sim = pytest.importorskip("gdmaker.sim")


@pytest.fixture(scope="module", autouse=True)
def ready():
    try:
        sim._gdgen()
    except sim.SimulatorUnavailable as e:
        pytest.skip(str(e))


def timeline() -> MusicTimeline:
    """60 s at 120 BPM. First half quiet with a hit every 4th beat; second half loud with a hit every beat."""
    beats = np.arange(0.5, 60.0, 0.5)
    hits = [b for i, b in enumerate(beats) if (b < 30 and i % 4 == 0) or b >= 30]
    t = np.arange(0, 60, 0.1)
    return MusicTimeline(
        duration=60.0, tempo_bpm=120.0, beat_period=0.5, beats=beats, downbeats=beats[::4],
        onset_times=np.asarray(hits), onset_strength=np.full(len(hits), 0.8), onset_low=np.full(len(hits), 0.6),
        sections=[Section(0, 30, None, 40, 40, -20, "A"), Section(30, 60, None, 90, 90, -8, "B")],
        loud_t=t, loud_v=np.where(t < 30, 0.2, 0.95))


@pytest.mark.sim
def test_obstacles_sit_on_hits_and_follow_loudness():
    from gdmaker.generate.baseline import Generator, Segment
    tl = timeline()
    g = Generator(tl, CFG, seed=0)
    quiet = Segment(PlanSegment(0, 30, "cube", 2, 0.2, None, False, "A"), g.x(0), g.x(30))
    loud = Segment(PlanSegment(30, 60, "cube", 2, 0.95, None, False, "B"), g.x(30), g.x(60))
    g.cube_segment(quiet, first=True, last=False)
    g.cube_segment(loud, first=False, last=True)
    hits = set(np.round(tl.onset_times, 3))
    for seg in (quiet, loud):
        assert seg.placed
        assert all(round(q.beat_t, 3) in hits for q in seg.placed if q.kind == "accent")   # accents sit on real hits
    assert len(loud.placed) > len(quiet.placed)                            # busier, louder music -> more obstacles


@pytest.mark.sim
def test_repeated_section_reuses_its_pattern():
    from gdmaker.generate.baseline import Generator, Segment
    tl = timeline()
    g = Generator(tl, CFG, seed=0)
    a1 = Segment(PlanSegment(30, 44, "cube", 2, 0.95, None, False, "B"), g.x(30), g.x(44))
    a2 = Segment(PlanSegment(44, 58, "cube", 2, 0.95, None, False, "B"), g.x(44), g.x(58))
    g.cube_segment(a1, first=False, last=False)
    g.cube_segment(a2, first=False, last=False)
    assert any("pattern reused" in r for r in a2.repairs)
    assert [q.template for q in a2.placed] == [q.template for q in a1.placed][:len(a2.placed)]


@pytest.mark.sim
def test_no_long_empty_stretch_when_the_music_has_no_hits():
    """Backlog B-1: a section without strong hits still gets something to play at least every max_empty_s."""
    from gdmaker.generate.baseline import Generator, Segment
    beats = np.arange(0.5, 60.0, 0.5)
    t = np.arange(0, 60, 0.1)
    tl = MusicTimeline(duration=60.0, tempo_bpm=120.0, beat_period=0.5, beats=beats, downbeats=beats[::4],
                       onset_times=np.zeros(0), onset_strength=np.zeros(0), onset_low=np.zeros(0),   # no hits at all
                       sections=[Section(0, 60, None, 50, 50, -12, "A")], loud_t=t, loud_v=np.full(len(t), 0.5))
    g = Generator(tl, CFG, seed=0)
    seg = Segment(PlanSegment(0, 60, "cube", 2, 0.5, None, False, "A"), g.x(0), g.x(60))
    g.cube_segment(seg, first=True, last=True)
    assert seg.placed and all(q.kind == "fill" for q in seg.placed)
    times = sorted(q.beat_t for q in seg.placed)
    limit = CFG["cube"]["accents"]["max_empty_s"]
    assert max(b - a for a, b in zip(times, times[1:])) <= limit + 1e-6
    assert all(round(q.beat_t, 3) in set(np.round(beats, 3)) for q in seg.placed)   # fills sit on beats
    # the ends of a segment get half the allowance, so two segments meeting can't add up to a long gap
    assert times[0] - seg.plan.t0 <= limit / 2 + 3 * tl.beat_period + 1e-6
    assert seg.plan.t1 - times[-1] <= limit / 2 + 3 * tl.beat_period + 1e-6


def test_empty_stretches_metric():
    from gdmaker import metrics
    from gdmaker.ir import LevelBuilder
    level = LevelBuilder().add("spike", 10).add("spike", 110).build()      # 100 blocks apart at 1x
    (longest, end), *_ = metrics.empty_stretches(level)
    assert longest == pytest.approx(100 * 30 / 311.58, abs=0.02)
    assert end == pytest.approx((15 + 30 * 110) / 311.58, abs=0.02)
    # a lone block high up is a ceiling (ignored); a stack of blocks is a pillar (counts), wherever it hangs
    ceiling = LevelBuilder().add("spike", 10).add("block", 60, 9).add("spike", 110).build()
    assert metrics.empty_stretches(ceiling)[0][0] == pytest.approx(longest, abs=0.02)
    pillar = LevelBuilder().add("spike", 10).add("block", 60, 8).add("block", 60, 9).add("spike", 110).build()
    assert metrics.empty_stretches(pillar)[0][0] == pytest.approx(50 * 30 / 311.58, abs=0.02)
