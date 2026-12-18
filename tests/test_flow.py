from types import SimpleNamespace as NS

from gdmaker.generate.design import flow
from gdmaker.generate.templates import obj


def test_assists_follow_calibrated_events_and_leave_room(monkeypatch):
    monkeypatch.setattr(flow, "calibrate", lambda *a: NS(ok=True, press_dx=-15, event_dx=-25))
    tl = NS(beat_period=.5, beats=[3., 3.5, 4., 6., 15.], accent=lambda t: t == 3.5, accent_low=lambda t: 0)
    phrases = [dict(pattern="blocks", rows=[0, 0], cols=[a, a+20]) for a in (29, 59, 152)]
    events = list(flow.cues({"0": dict(t0=0, t1=22, phrases=phrases)}, tl, "1x"))
    assert [e["kind"] for e in events] == ["pad_over", "orb_up"]
    assert [e["beat"] for e in events] == [3.5, 15.]
    assert events[0]["x"] == 3.5 * 311.58 + 15
    assert not list(flow.cues({"0": dict(t0=0, t1=22, phrases=[])}, tl, "1x"))


def test_exit_respects_existing_landing():
    design = {"1": dict(mode="ship", t1=10), "3": dict(mode="ship", t1=20)}
    objects = [obj("cube_portal", 6000, 1), obj("block", 6100, 0)]
    assert not flow.exit_ledges(objects, design, 300)
    objects.pop()
    assert flow.exit_ledges(objects, design, 300) == [6000]
    assert [o.y for o in objects if o.id == 12] == [75]


def test_timing_repair_preserves_other_assists():
    edits = {"assists": [{"span": [9120, 9660]}, {"span": [26280, 26790]}]}
    report = NS(violations=["tap-window at x=26441 (col 880.9): cube input tolerates only 50 ms",
                            "cube-run at x=9130"])
    assert flow.tight_spans(report, edits) == {26280}


def test_beat_replay_cannot_approve_a_death_or_mutate_validator(monkeypatch):
    from gdmaker import sim
    inputs = [False] * 300
    inputs[252:256] = [True] * 4
    report = NS(inputs=lambda: inputs.copy(), presses=[(252, 256)], search={"goal_x": 1.}, route=[])
    def fail(level, performance):
        assert performance[240:244] == [True] * 4
        return NS(dead=True)
    monkeypatch.setattr(sim, "replay", fail)
    fired = [dict(kind="orb", tick=253, beat=1.)]
    assert flow.beat_replay(None, report, [], fired) is None
    assert inputs[252] and not inputs[240]


def test_beat_replay_moves_the_jump_before_an_orb_when_the_orb_press_alone_fails(monkeypatch):
    """Werq Flow, 2026-12-18: the search jumped so that it was above the orb on the beat."""
    from gdmaker import sim
    inputs = [False] * 400
    inputs[200:268] = [True] * 68            # the jump towards the orb, held by the search
    inputs[272:276] = [True] * 4             # the orb press, 22 ticks after the beat at tick 250
    route = [("cube", False, "1x")]
    report = NS(inputs=lambda: inputs.copy(), presses=[(200, 268), (272, 276)], search={"goal_x": 10.}, route=route)

    def replay(level, performance):          # survives only with a tap 40-26 ticks before the beat and the orb on it
        jump = next(i for i, v in enumerate(performance) if v)
        ok = 210 <= jump <= 224 and all(performance[250:254]) and sum(performance) == 8
        return NS(dead=not ok, end=NS(x=11.), route=lambda: [("cube", False, "1x", 0)])
    monkeypatch.setattr(sim, "replay", replay)
    monkeypatch.setattr(flow, "activations", lambda *a: [dict(kind="orb", tick=251, beat=250 / 240)])
    out = flow.beat_replay(None, report, [], [dict(kind="orb", tick=273, beat=250 / 240)])
    assert out["changes"] == [dict(start=272, target=250, duration=4,
                                   lead_in=dict(start=200, end=268, new_start_from_beat=-40))]
    assert out["orbs"] == 1 and inputs[267] and inputs[272]       # the validator's own inputs are untouched


def test_exit_code_design_levels_succeed_when_playable_others_stay_strict():
    """D-025: strict sync is a report for design-first levels (TASK-006). Flow runs use placement "design"."""
    import importlib.util
    from pathlib import Path
    path = Path(__file__).resolve().parents[1] / "scripts" / "generate_level.py"
    spec = importlib.util.spec_from_file_location("generate_level_script", path)
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    assert script.exit_code("design", playable=True, synced=False) == 0
    assert script.exit_code("design", playable=True, synced=True) == 0
    assert script.exit_code("design", playable=False, synced=False) == 1
    assert script.exit_code("design", playable=False, synced=True) == 1
    for placement in ("copy", "trajectory", "terrain", "patterns", None):
        assert script.exit_code(placement, playable=True, synced=False) == 1
        assert script.exit_code(placement, playable=True, synced=True) == 0
        assert script.exit_code(placement, playable=False, synced=True) == 1

