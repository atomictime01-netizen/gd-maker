"""The hand-written M1 test level (scripts/make_m1_test_level.py): IR checks, export round trip, simulator route."""
import importlib.util
from pathlib import Path

import pytest

from gdmaker import boundaries
from gdmaker.export import read_gdlvl, write_gdlvl
from gdmaker.ir import LevelIR, check_level, errors, taxonomy

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("make_m1_test_level", ROOT / "scripts" / "make_m1_test_level.py")
m1 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m1)


def test_m1_level_is_clean_and_covers_the_exit_criteria():
    level, _ = m1.build()
    assert errors(check_level(level)) == []
    cats = {taxonomy.category(o.id) for o in level.objects}
    modes = {taxonomy.portal_mode(o.id) for o in level.objects} - {None}
    speeds = {taxonomy.portal_speed(o.id) for o in level.objects} - {None}
    assert len(modes | {level.settings.start_mode}) >= 4            # at least four modes
    assert {"orb", "pad", "speed"} <= cats                           # orbs, pads and speed portals
    assert {"0.5x", "1x", "2x"} <= speeds
    assert boundaries.check_structure(level, boundaries.load("easy")) == []    # easy-band structure limits


def test_m1_level_export_roundtrip(tmp_path):
    level, _ = m1.build()
    _, again = read_gdlvl(write_gdlvl(level, tmp_path / "m1.gdlvl", name="m1"))
    assert again == level
    assert LevelIR.from_text(level.to_text()) == level


@pytest.mark.sim
@pytest.mark.slow
def test_m1_level_passes_on_planned_route():
    sim = pytest.importorskip("gdmaker.sim")
    level, _ = m1.build()
    out = sim.search(level, time_limit=300)
    assert out.verdict == "pass", out.summary()
    trace = sim.replay(level, out.inputs)
    assert [(m, u, s) for m, u, s, _ in trace.route()] == m1.PLANNED_ROUTE
    # every required tap tolerates >= 100 ms (the first version had 12 ms and 21 ms inputs: playtest 2026-11-22)
    assert boundaries.check_timing(level, out.inputs, boundaries.load("easy")) == []
