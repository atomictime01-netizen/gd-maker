"""Rule-based generator (M3): placement on beats, validity of a generated segment."""
import json
from pathlib import Path

import pytest

from gdmaker.music import build_timeline
from gdmaker.plan import make_plan

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "tests" / "fixtures" / "sonora"
CFG = json.loads((ROOT / "configs" / "generate_easy.json").read_text(encoding="utf-8"))

sim = pytest.importorskip("gdmaker.sim")


@pytest.fixture(scope="module", autouse=True)
def ready():
    try:
        sim._gdgen()
    except sim.SimulatorUnavailable as e:
        pytest.skip(str(e))


@pytest.mark.sim
@pytest.mark.slow
def test_first_cube_segment_is_playable_and_on_beat():
    from gdmaker.generate.baseline import Generator, Segment
    from gdmaker.generate.templates import TEMPLATES, calibrate
    tl = build_timeline(FIX / "werq_deep.json", None)        # sonora beats only: no audio needed
    plan = make_plan(tl, CFG)
    gen = Generator(tl, CFG, seed=0)
    first = plan[0]
    seg = Segment(first, gen.x(first.t0), gen.x(first.t1))
    gen.cube_segment(seg, first=True, last=False)
    assert seg.placed, "no obstacles placed"
    for p in seg.placed:                                       # the calibrated press point sits on its beat
        cal = calibrate(p.template, gen.speed)
        dx = cal.event_dx if TEMPLATES[p.template].presses == 0 else cal.press_dx
        assert abs(p.anchor + dx - gen.x(p.beat_t)) < 1e-6
    gen.repair(seg)
    assert seg.report is not None and seg.report.playable, seg.report.summary()


def test_generation_is_deterministic_for_a_seed():
    from gdmaker.generate.baseline import Generator, Segment
    tl = build_timeline(FIX / "werq_deep.json", None)
    plan = make_plan(tl, CFG)

    def layout(seed):
        g = Generator(tl, CFG, seed=seed)
        s = Segment(plan[2], g.x(plan[2].t0), g.x(plan[2].t1))
        g.cube_segment(s, first=False, last=False) if plan[2].mode == "cube" else g.ship_segment(s)
        return [(o.id, round(o.x, 6), o.y) for o in s.objects()]

    assert layout(0) == layout(0)
