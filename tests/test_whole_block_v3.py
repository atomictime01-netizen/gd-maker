"""The third whole-block builder (gdmaker/learned/whole_block_v3.py) and its runner (scripts/wb_v3_eval.py),
TASK-014: presses on the song's real beats, the room every tap keeps, a press nobody needs is not a press, whole
blocks and grounded spikes, rejection of hold-only presses, and the chance share of the alignment measure.
No weights, no audio: routes and beat times are written by hand."""
import importlib.util
import math
import sys
from pathlib import Path

import numpy as np
import pytest

from gdmaker.ir import taxonomy
from gdmaker.learned import contract_v2 as C
from gdmaker.learned import song_v2 as S
from gdmaker.learned import whole_block_v3 as WB

ROOT = Path(__file__).resolve().parents[1]
V, B = taxonomy.UNITS_PER_SECOND["1x"], 30.0
SECONDS = 4.146


def load(name):
    sys.path.insert(0, str(ROOT / "scripts"))
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def E3():
    return load("wb_v3_eval")


def route(steps: int, acts: dict, yq=None) -> dict:
    ids = [C.ACTS.index(acts.get(t, "none")) for t in range(steps)]
    return {"act": np.array(ids), "yq": np.array(yq if yq is not None else [2] * steps), "dy": np.zeros(steps, int)}


def place(k=2):
    a = V * SECONDS * k
    b = a + V * SECONDS
    first = S.start_x("1x")
    stand = max(first, a - S.LEAD)
    c0 = math.ceil(max(a, stand + S.LEAD) / B - 1e-9) * B
    return a, b, c0, stand - first


def song(period=0.5224, shift=0.137, accents=()):
    """Beats that do not start with the section (``shift``), as a real song's do not."""
    return {"beats": [shift + period * i for i in range(60)], "accents": list(accents)}


def build(acts, pace, music=None, steps=95, heights=None):
    a, b, c0, frame = place()
    starts = sorted(t for t, name in acts.items() if name == "press_start")
    yq = heights or [2 + 4 * min(3, sum(t >= s0 + 2 for s0 in starts)) for t in range(steps)]
    piece, inputs, audit = WB.build_whole_block_v3(route(steps, acts, yq), {"mode": "cube", "_pace": pace}, a, b, c0,
                                                   frame, music or song(), "cube", "cube")
    return piece, inputs, audit, (a, b, c0, frame)


def press_ticks(inputs):
    return [i for i, on in enumerate(inputs) if on and (i == 0 or not inputs[i - 1])]


# ---------------------------------------------------------------- where the player is at a time
def test_time_place_and_tick_agree():
    frame = 1234.5
    for t in (4.0, 9.137, 12.5):
        k = WB.tick_of(t, frame)
        assert abs(frame + k * V / 240.0 - WB.press_x(t)) <= V / 240.0 / 2 + 1e-6      # half a tick at most


def test_slots_are_the_songs_beats_and_their_middles_not_a_lattice_of_the_section():
    music = song(accents=[0.137 + 0.5224 * 18 + 0.02])
    a, b, c0, _ = place()
    spots = WB.slots(music, c0, b)
    beats = set(round(t, 6) for t in music["beats"])
    assert spots and all(c0 <= s["x"] <= b for s in spots)
    assert all((round(s["t"], 6) in beats) == (s["kind"] == "beat") for s in spots)
    halves = [s for s in spots if s["kind"] == "half_beat"]
    assert all(min(abs(s["t"] - t) for t in music["beats"]) == pytest.approx(0.2612, abs=1e-3) for s in halves)
    assert [s["accent"] for s in spots].count(True) == 1 and [s for s in spots if s["accent"]][0]["cost"] == 0.0


def test_schedule_prefers_beats_keeps_the_order_and_a_flight_between_presses():
    spots = [{"t": 0.25 * i, "x": 100.0 + 78 * i, "kind": "beat" if i % 2 == 0 else "half_beat", "accent": False,
              "cost": WB.SLOT_COST[("beat" if i % 2 == 0 else "half_beat", False)]} for i in range(12)]
    events = [{"kind": "jump", "act": "press_start", "step": 3, "t": 0.30, "h_after": 1},
              {"kind": "jump", "act": "press_start", "step": 9, "t": 1.70, "h_after": 2}]
    plan = WB.schedule(events, spots, 2, 0.25, lambda x: 0, 99)
    assert [e["act"] for e in plan].count("beat_fill") == 2 and len(plan) == 4
    assert [e["step"] for e in plan if e["act"] == "press_start"] == [3, 9]
    assert all(e["slot"] == "beat" for e in plan)
    assert all(q["t"] - p["t"] >= WB.GAP_S["jump"] - 1e-9 for p, q in zip(plan, plan[1:]))
    assert WB.schedule(events, spots[:3], 2, 0.25, lambda x: 0, 99) is None          # no room: no plan


# ---------------------------------------------------------------- the built piece
@pytest.mark.sim
def test_presses_fall_on_real_beats_and_every_block_is_whole():
    music = song()
    piece, inputs, audit, (a, b, c0, frame) = build({20: "press_start", 55: "press_start"}, pace=5, music=music)
    assert piece is not None, audit
    ticks = press_ticks(inputs)
    assert len(ticks) == len(audit["plan_presses"]) >= 3
    grid = sorted(music["beats"] + [(p + q) / 2 for p, q in zip(music["beats"], music["beats"][1:])])
    for k, p in zip(ticks, audit["plan_presses"]):
        t = (frame + k * V / 240.0) / V                                              # the tick's own time
        assert min(abs(t - g) for g in grid) <= 0.5 / 240.0 + 1e-6                   # half a tick from a slot
        assert p["tick"] == k and p["slot"] in ("beat", "half_beat")
    assert any(p["source"] == "beat_fill" for p in audit["plan_presses"])
    solids = [o for o in piece["objects"] if o.id == 1]
    assert solids and all(S.scales(o) == (1.0, 1.0) for o in solids)
    assert all(abs((o.x - c0 - 15.0) / B - round((o.x - c0 - 15.0) / B)) < 1e-6 and abs((o.y - 15.0) % B) < 1e-6
               for o in solids)
    spikes = [o for o in piece["objects"] if taxonomy.category(o.id) == "hazard"]
    assert spikes and all(o.id == 8 and o.rotation == 0.0 for o in spikes)
    heights = audit["column_heights"]
    for o in spikes:                                                                 # each stands on its column
        assert abs(o.y - (heights[int(round((o.x - c0 - 15.0) / B))] * B + 15.0)) < 1e-6
    sim_r = WB.V2._simulate(piece, inputs, frame, "cube", "cube")
    assert sim_r["alive"] and sim_r["resting"]


@pytest.mark.sim
def test_every_press_is_needed_and_has_room_on_both_sides():
    piece, inputs, audit, (a, b, c0, frame) = build({20: "press_start", 55: "press_start"}, pace=5)
    assert piece is not None, audit
    ticks = press_ticks(inputs)
    play = lambda tk: WB.V2._simulate(piece, WB.taps(tk, len(inputs)), frame, "cube", "cube")
    for i in range(len(ticks)):
        gone = play(ticks[:i] + ticks[i + 1:])
        assert not (gone["alive"] and gone["resting"])                               # dies without it
        for d in (-WB.MARGIN_TICKS, WB.MARGIN_TICKS):
            moved = play([t + (d if j == i else 0) for j, t in enumerate(ticks)])
            assert moved["alive"] and moved["resting"]                               # 4-tick tap, 10 ticks off
    assert audit["margin_ticks"] == WB.MARGIN_TICKS


@pytest.mark.sim
def test_shapes_follow_the_route_up_flat_and_down():
    steps = 95
    yq = [2 + 4 * (1 if 22 <= t < 60 else 0) for t in range(steps)]                  # one block up, later down again
    piece, _, audit, _ = build({20: "press_start", 40: "press_start", 62: "press_start"}, pace=3, heights=yq,
                               music=song(period=0.60))
    assert piece is not None, audit
    shapes = [e["shape"] for e in audit["events_used"]]
    assert shapes[0] == "step_up" and "step_down" in shapes
    assert len(set(shapes)) >= 2 and audit["shapes"] == sorted(set(shapes))
    assert max(audit["column_heights"]) <= WB.MAX_HEIGHT


def test_a_route_without_usable_events_or_without_a_slot_is_a_failure_not_a_flat_piece():
    piece, inputs, audit, _ = build({40: "grav_flip"}, pace=5)
    assert piece is None and inputs == [] and audit["failure_reason"] == "no_usable_stage1_events_in_margin"
    piece, inputs, audit, _ = build({30: "press_start"}, pace=5, music={"beats": [0.0, 0.5], "accents": []})
    assert piece is None and audit["failure_reason"] == "no_musical_slot_for_route_events"
    assert any(t["reason"] == "no_musical_slot" for t in audit["ignored_tokens"])


@pytest.mark.sim
def test_pads_and_orbs_of_the_route_are_built_or_logged():
    for acts in ({20: "pad_yellow", 60: "press_start"}, {20: "press_start", 30: "orb_yellow"}, {25: "pad_pink"}):
        piece, inputs, audit, (a, b, c0, frame) = build(acts, pace=3)
        if piece is None:
            assert audit["failure_reason"]                                           # said why, no stand-in
            continue
        sim_r = WB.V2._simulate(piece, inputs, frame, "cube", "cube")
        assert sim_r["alive"] and sim_r["resting"]
        used = WB._activated(sim_r, frame)
        assert all((t["oid"], t["x_world"], t["y"]) in used for t in audit["triggers_emitted"])


# ---------------------------------------------------------------- the runner's pass rule
def clean():
    counts = {"solid_objects_subblock_scaled": 0, "hazards_total": 4, "hazards_std_30x30_oid8": 4,
              "hazards_strictly_grounded": 4}
    tap = {"all_4_tick_taps_status": "alive", "hold_only_presses": 0, "taps_under_17_ticks": 0,
           "required_cube_presses": 4, "tap_window_min_ms": 150.0}
    intended = {"alive_full_inputs": True, "resting_at_exit": True, "activated_triggers": [], "short_tap": dict(tap)}
    fresh = {"pass": True, "fair": True, "active": True, "resting_at_exit": True, "why": None, "unfair": None,
             "activated_triggers": [], "short_tap": dict(tap, hold_only_presses=2, all_4_tick_taps_status="dead")}
    return counts, intended, fresh


def test_gates_pass_a_clean_piece_whatever_the_search_held(E3):
    inv, fails = E3.gates(*clean(), [])
    assert fails == [] and inv["intended_no_hold_only_press"] and inv["intended_alive_with_4_tick_taps"]


def test_gates_reject_hold_only_presses_dead_tap_replays_and_short_taps(E3):
    for change, reason in (({"hold_only_presses": 1}, "hold_only_press_detected(1)"),
                           ({"all_4_tick_taps_status": "dead"}, "intended_4_tick_taps_dead"),
                           ({"taps_under_17_ticks": 2}, "intended_short_taps_under_17(2)"),
                           ({"required_cube_presses": 0}, "intended_route_has_no_required_press")):
        counts, intended, fresh = clean()
        intended["short_tap"].update(change)
        assert reason in E3.gates(counts, intended, fresh, [])[1]
    counts, intended, fresh = clean()
    intended["short_tap"] = None
    assert "intended_route_not_measured" in E3.gates(counts, intended, fresh, [])[1]
    counts, intended, fresh = clean()                                               # v2's rule still applies
    intended["resting_at_exit"] = False
    assert "intended_replay_failed_or_not_resting" in E3.gates(counts, intended, fresh, [])[1]


def test_choice_is_among_passing_candidates_by_the_builders_own_press_count(E3):
    def rec(i, ok, gap, win):
        return {"candidate_index": i, "tier1_pass": ok, "task014": {"intended_pace_gap": gap},
                "intended_replay": {"short_tap": {"tap_window_min_ms": win}}, "scores": {"rule_composite_v1": 0.0}}
    rows = [rec(0, False, 0.0, 300.0), rec(1, True, 1.0, 300.0), rec(2, True, 0.2, 150.0), rec(3, True, 0.2, 200.0)]
    assert E3.choose(rows) == 3 and E3.order(rows) == [3, 2, 1]
    assert E3.choose([rec(0, False, 0.0, 300.0)]) is None and E3.order([rec(0, False, 0.0, 300.0)]) == []


def test_alignment_comes_with_its_chance_share(E3):
    E = E3.E
    beats = [0.5 * i for i in range(20)]
    on = E.offsets([1.0, 2.5, 3.01, 4.2], beats, (0.0, 8.0))
    assert on["share_within_35_ms"] == 0.75 and on["chance_within_35_ms"] == pytest.approx(0.14, abs=0.01)
    assert on["signed_ms"][2] == pytest.approx(10.0, abs=0.2) and on["signed_ms"][3] == pytest.approx(200.0, abs=0.2)
    everywhere = E.offsets([0.1 * i for i in range(80)], beats, (0.0, 8.0))
    assert abs(everywhere["share_within_70_ms"] - everywhere["chance_within_70_ms"]) < 0.15   # no sync, no lift


def test_frozen_settings_and_isolation(E3):
    s = E3.settings()
    assert s["base_seed"] == 20261219 and s["max_candidates_per_section"] == 4 and not s["fallback_counted_as_success"]
    assert s["builder"]["margin_ticks"] == WB.MARGIN_TICKS >= 9                      # 17 ticks of room at least
    assert set(E3.LEAD_IN_SECTIONS) == {"pixelland_s00", "werq_s00"} and len(E3.ALL_SECTIONS) == 12
    for name in ("assemble_v2.py", "song_v2.py", "infer_v2.py", "whole_block_v2.py"):
        assert "whole_block_v3" not in (ROOT / "gdmaker" / "learned" / name).read_text(encoding="utf-8")
    assert "whole_block" not in (ROOT / "scripts" / "generate_level.py").read_text(encoding="utf-8")
