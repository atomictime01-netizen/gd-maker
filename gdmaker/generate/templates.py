"""Obstacle templates for the rule-based generator, and their calibration in the simulator.

A template is a small, fixed group of objects placed relative to an *anchor* x. Each one was measured in the
obstacle table (scripts/m2_obstacle_table.py, docs/RESEARCH.md §2.10) and stays inside the easy-band limits:

    spike        1 spike                                  1 press
    double       2 spikes (1x and faster only)            1 press
    pad_over     yellow pad, then 2 spikes right after it 0 presses (the pad launches the cube)
    step         1-block platform, 4 blocks long          1 press (jump up), then run off the end
    orb_up       yellow orb on the running path, then a   1 press (click the orb)
                 3-block platform 5 blocks long

**Calibration** (why it matters for music sync): we want the player's press to land on a beat. Where along
an obstacle the comfortable press point lies depends on the physics, so it is *measured*. Each template is
simulated alone; the widest timing window of its press gives the press point = the window centre, as an
x offset from the anchor (``press_dx``). For pad_over the "event" is when the pad launches the cube
(``event_dx``). The generator then places the anchor at x(beat) - press_dx.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache

from gdmaker.ir import taxonomy
from gdmaker.ir.model import LevelIR, LevelObject, default_header_extra, new_level_settings

GRID = 30.0


def obj(name: str, x: float, row: float = 0, rotation: float = 0.0) -> LevelObject:
    """An allow-listed object at absolute x, on grid row ``row``, with the editor's in-cell y offset."""
    entry = taxonomy.allowlist()[taxonomy.id_of(name)]
    upside = round(rotation) % 360 == 180
    return LevelObject(entry.id, x, GRID * row + (GRID - entry.snap_y if upside else entry.snap_y), rotation)


@dataclass(frozen=True)
class Template:
    name: str
    presses: int                    # required presses
    length_blocks: float            # from the anchor to where the player is safely back on the ground
    speeds: tuple[str, ...]         # speeds where it is inside the easy limits
    cells: tuple[tuple[str, float, float], ...]   # (object name, dx in blocks from the anchor, row)

    def place(self, anchor_x: float) -> list[LevelObject]:
        return [obj(n, anchor_x + GRID * dx, row) for n, dx, row in self.cells]


def _platform(dx0: float, length: int, height: int) -> tuple:
    return tuple(("block", dx0 + c, r) for c in range(length) for r in range(height))


ALL_SPEEDS = ("0.5x", "1x", "2x")
TEMPLATES = {
    t.name: t for t in (
        Template("spike", 1, 4.0, ALL_SPEEDS, (("spike", 0, 0),)),
        Template("double", 1, 5.0, ("1x", "2x"), (("spike", 0, 0), ("spike", 1, 0))),
        Template("pad_over", 0, 6.5, ALL_SPEEDS, (("yellow_pad", 0, 0), ("spike", 1, 0), ("spike", 2, 0))),
        Template("step", 1, 7.0, ALL_SPEEDS, _platform(0, 4, 1)),
        Template("orb_up", 1, 10.0, ("1x", "2x"), (("yellow_orb", 0, 1),) + _platform(2, 5, 3)),
    )
}


@dataclass
class Calibration:
    template: str
    speed: str
    press_dx: float | None          # units from the anchor to the centre of the press window
    window_ms: float | None         # width of that window
    event_dx: float | None = None   # for 0-press templates: where the pad launches the cube
    ok: bool = True
    note: str = ""
    extra: dict = field(default_factory=dict)


ANCHOR_BLOCKS = 20


@lru_cache(maxsize=64)
def calibrate(name: str, speed: str) -> Calibration:
    """Simulate the template alone (anchor at block 20 after a flat run-up) and measure its press point."""
    from gdmaker import playability, sim
    t = TEMPLATES[name]
    anchor = GRID * ANCHOR_BLOCKS + GRID / 2
    level = LevelIR(settings=new_level_settings(start_speed=speed), objects=t.place(anchor),
                    header_extra=default_header_extra())
    goal = anchor + GRID * (t.length_blocks + 8)
    out = sim.search(level, goal_x=goal, time_limit=60)
    if out.verdict != "pass":
        return Calibration(name, speed, None, None, ok=False, note=f"search {out.verdict}")
    ups = taxonomy.UNITS_PER_SECOND[speed]
    if t.presses == 0:
        trace = sim.replay(level, [False] * int((goal / ups) * 240 + 60))
        if trace.dead:
            return Calibration(name, speed, None, None, ok=False, note="dies with no input")
        launch = next((p for p in trace.points if p.y > 15.5 and p.x > anchor - 90), None)
        return Calibration(name, speed, None, None, event_dx=(launch.x - anchor) if launch else 0.0)
    rep = playability.timing_windows(level, out.inputs, goal_x=goal)
    req = rep.required()
    if len(req) != t.presses:
        return Calibration(name, speed, None, None, ok=False, note=f"{len(req)} required presses, expected {t.presses}")
    p = req[0]
    centre_tick = p.start_tick + (p.late_ticks - p.early_ticks) / 2.0
    press_x = ups * centre_tick / 240.0          # x grows linearly with time in these runs (constant speed)
    return Calibration(name, speed, press_x - anchor, p.window_ms)
