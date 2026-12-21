"""The whole-block builder (gdmaker/learned/whole_block_v2.py) and its runner (scripts/wb_v2_eval.py), TASK-013:
whole blocks and grounded standard spikes, added jumps on the half-beat lattice, logged tokens that were left
out, the press-to-music measure, and the gates that reject a short tap or a player who does not stand at the end.
No weights, no audio: the stage-1 routes are written by hand."""
import importlib.util
import math
import sys
from pathlib import Path

import numpy as np
import pytest

from gdmaker.ir import taxonomy
from gdmaker.learned import contract_v2 as C
from gdmaker.learned import song_v2 as S
from gdmaker.learned import whole_block_v2 as WB

ROOT = Path(__file__).resolve().parents[1]
V, B = taxonomy.UNITS_PER_SECOND["1x"], 30.0


def load(name):
    sys.path.insert(0, str(ROOT / "scripts"))
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def E():
    return load("wb_v2_eval")


def route(steps: int, acts: dict, yq=None) -> dict:
    """A stage-1 route: ``acts`` = {step: act name}, every other step "none", the player on the ground (yq 2)."""
    ids = [C.ACTS.index(acts.get(t, "none")) for t in range(steps)]
    return {"act": np.array(ids), "yq": np.array(yq if yq is not None else [2] * steps), "dy": np.zeros(steps, int)}


def place(seconds=4.146, k=2):
    """A section's place as the runner computes it: (a, b, c0, frame)."""
    a = V * seconds * k
    b = a + V * seconds
    first = S.start_x("1x")
    stand = max(first, a - S.LEAD)
    c0 = math.ceil(max(a, stand + S.LEAD) / B - 1e-9) * B
    return a, b, c0, stand - first


def build(acts, pace, steps=95, rise=True):
    """``rise``: the route climbs one block (4 height classes) with every press, as a model's route does."""
    a, b, c0, frame = place()
    starts = sorted(t for t, name in acts.items() if name == "press_start")
    yq = [2 + 4 * min(3, sum(t >= s0 + 2 for s0 in starts)) * rise for t in range(steps)]
    piece, inputs, audit = WB.build_whole_block_v1(route(steps, acts, yq), {"mode": "cube", "_pace": pace}, a, b, c0,
                                                   frame, "cube", "cube")
    return piece, inputs, audit, (a, b, c0, frame)


# ---------------------------------------------------------------- tokens that are left out are logged
def test_left_out_tokens_carry_a_reason():
    a, b, c0, _ = place()
    nx = int((b - S.RESERVE - c0) // B)
    events, ignored = WB.extract_route_events(
        route(95, {0: "press_start", 20: "press_start", 22: "press_start", 40: "grav_flip", 94: "press_start"}), a, c0, nx)
    assert [e["act"] for e in events] == ["press_start"]
    reasons = {t["step"]: t["reason"].split("(")[0] for t in ignored}
    assert reasons[0] == "outside_safe_margin" and reasons[94] == "outside_safe_margin"
    assert reasons[22] == "too_close_to_prev"
    assert reasons[40] == "unsupported_in_cube_whole_block_v1"
    assert len(events) + len(ignored) == 5                        # nothing vanishes without a line


# ---------------------------------------------------------------- the piece itself
@pytest.mark.sim
def test_blocks_are_whole_and_spikes_stand_on_something():
    piece, inputs, audit, (a, b, c0, frame) = build({20: "press_start", 55: "press_start"}, pace=2)
    assert piece is not None, audit.get("failure_reason")
    solids = [o for o in piece["objects"] if o.id == 1]
    assert solids and all(S.scales(o) == (1.0, 1.0) for o in solids)
    assert all(abs((o.x - c0) / B % 1 - 0.5) < 1e-6 and abs(o.y / B % 1 - 0.5) < 1e-6 for o in solids)   # on the block grid
    hazards = [o for o in piece["objects"] if taxonomy.category(o.id) == "hazard"]
    assert hazards and all(o.id == WB.SPIKE_OID and round(o.rotation) % 360 == 0 for o in hazards)
    for o in hazards:                                             # on the ground or on the top of a block
        feet = o.y - 15.0
        assert abs(feet) < 2.0 or any(q[0] - 1 <= o.x <= q[2] + 1 and abs(q[3] - feet) < 2.0 for q in piece["rects"])
    assert audit["hazards_placed"] == len(hazards)
    # the builder's own presses clear it and the player stands at the end
    run = S.play(S._level([S.replace(o, x=o.x - frame) for o in piece["objects"]], "1x"), inputs, max_ticks=len(inputs) + 1200)
    assert not run["dead"] and all(S.resting(v, "1x", "cube") for v in run["views"][-S.REST_TICKS:])


@pytest.mark.sim
def test_added_jumps_reach_the_press_count_on_the_half_beat_lattice():
    piece, _inputs, audit, (a, b, c0, _frame) = build({20: "press_start"}, pace=4)
    assert piece is not None, audit.get("failure_reason")
    events = audit["events_used"]
    fills = [e for e in events if e["act"] == "beat_fill"]
    assert len(events) == 4 and len(fills) == 3                   # one jump asked for, three added
    assert [e["bx"] for e in events] == sorted(e["bx"] for e in events)
    half = (b - a) / 16
    for e in fills:                                               # the added jump's column lies on a sixteenth
        phase = (c0 + B * e["bx"] + 10 - a) / half
        assert abs(phase - round(phase)) <= 0.5 * B / half + 1e-9
    for e, nxt in zip(events, events[1:]):                        # and never closer than a plain jump needs
        assert nxt["bx"] - e["bx"] >= 6
    plain, _i, audit0, _ = build({20: "press_start"}, pace=1)
    assert [e["act"] for e in audit0["events_used"]] == ["press_start"]   # no target above the route: nothing added


def test_a_route_without_usable_events_is_a_failure_not_a_flat_piece():
    piece, inputs, audit, _ = build({0: "press_start", 40: "grav_flip"}, pace=0)
    assert piece is None and audit["failure_reason"] == "no_usable_stage1_events_in_margin"
    assert {t["reason"] for t in audit["ignored_tokens"]} == {"outside_safe_margin", "unsupported_in_cube_whole_block_v1"}


# ---------------------------------------------------------------- presses against the music
def test_offsets_are_signed_and_come_with_the_chance_share(E):
    got = E.offsets([1.01, 1.48, 2.2], [1.0, 1.5, 2.0, 2.5], (1.0, 3.0))
    assert got["signed_ms"] == [10.0, -20.0, 200.0]               # after, before, far after the nearest point
    assert got["median_abs_ms"] == 20.0
    assert got["share_within_35_ms"] == round(2 / 3, 3)
    # four points, +-35 ms each, the first one half outside the span: 0.245 s of 2 s
    assert got["chance_within_35_ms"] == round((0.035 + 3 * 0.07) / 2.0, 3)
    empty = E.offsets([], [1.0], (0.0, 2.0))
    assert empty["n"] == 0 and empty["median_abs_ms"] is None and empty["share_within_35_ms"] is None


def test_press_music_names_every_grid_and_the_builders_own_lattice(E):
    beats = np.arange(0.0, 8.0, 0.5)
    tl = E.music_grids(beats, [0.5, 1.0, 1.24, 1.5], [1.0, 9.0, 2.0, 3.0])
    assert list(tl["half_beats"][:3]) == [0.0, 0.25, 0.5]
    assert 1.0 in tl["accents"] and 1.24 not in tl["accents"]     # the strong onset, not its weak neighbours
    r = {"start": 0.0, "end": 4.0}                                # lattice: every 0.25 s
    presses = [{"t": 1.0}, {"t": 1.26}, {"t": 2.1}]
    got = E.press_music(presses, tl, r)
    assert got["beat"]["signed_ms"] == [0.0, -240.0, 100.0]
    assert got["half_beat"]["signed_ms"] == [0.0, 10.0, 100.0]
    assert got["builder_lattice"]["signed_ms"] == [0.0, 10.0, 100.0]
    assert got["accent"]["signed_ms"][0] == 0.0
    assert presses[1]["half_beat_ms"] == 10.0                     # each press carries its own numbers
    assert got["lattice_to_half_beat"]["median_abs_ms"] == 0.0    # here the lattice is the half-beat grid
    assert E.press_music(presses, None, r) is None                # no analysis of the song: no statement


def test_builder_presses_are_labelled_with_where_they_come_from(E):
    audit = {"events_used": [{"kind": "jump", "act": "beat_fill", "bx": 4, "source_bx": None},
                             {"kind": "jump_orb", "act": "press_start+orb_yellow", "bx": 12, "source_bx": 11},
                             {"kind": "pad", "act": "pad_yellow", "bx": 24, "source_bx": 24},
                             {"kind": "jump", "act": "press_start", "bx": 30, "source_bx": 30}],
             "plan_presses": [{"type": "jump", "x_world": 1.0, "resolved_tick": 10},
                              {"type": "jump", "x_world": 2.0, "resolved_tick": 50},
                              {"type": "orb", "x_world": 3.0, "resolved_tick": 70},
                              {"type": "jump", "x_world": 4.0, "resolved_tick": 200}]}
    got = E.intended_presses(audit)
    assert [(p["tick"], p["source"], p["type"]) for p in got] == [
        (10, "beat_fill", "jump"), (50, "stage1", "jump"), (70, "stage1", "orb"), (200, "stage1", "jump")]
    assert [p["moved_blocks"] for p in got] == [None, 1, 1, 0]    # a pad is no press and takes none


# ---------------------------------------------------------------- the gates
def passing():
    counts = {"solid_objects_subblock_scaled": 0, "hazards_total": 5, "hazards_std_30x30_oid8": 5,
              "hazards_strictly_grounded": 5}
    intended = {"alive_full_inputs": True, "resting_at_exit": True, "activated_triggers": []}
    fresh = {"pass": True, "fair": True, "active": True, "resting_at_exit": True, "why": None, "unfair": None,
             "activated_triggers": [], "short_tap": {"taps_under_17_ticks": 0}}
    return counts, intended, fresh, []


def test_gates_pass_a_clean_piece(E):
    inv, fails = E.gates(*passing())
    assert fails == [] and all(inv.values())


def test_gates_reject_a_short_tap_and_a_player_who_does_not_stand_at_the_end(E):
    counts, intended, fresh, emitted = passing()
    fresh["short_tap"] = {"taps_under_17_ticks": 1}
    assert E.gates(counts, intended, fresh, emitted)[1] == ["fresh_short_taps_under_17(1)"]

    counts, intended, fresh, emitted = passing()
    fresh["short_tap"] = None                                     # not measured is not a pass
    assert E.gates(counts, intended, fresh, emitted)[1] == ["fresh_short_taps_under_17(None)"]

    counts, intended, fresh, emitted = passing()
    intended["resting_at_exit"] = False
    assert E.gates(counts, intended, fresh, emitted)[1] == ["intended_replay_failed_or_not_resting"]

    counts, intended, fresh, emitted = passing()
    fresh["resting_at_exit"] = False
    assert E.gates(counts, intended, fresh, emitted)[1] == ["fresh_check_not_resting_at_exit"]


def test_gates_reject_scaled_blocks_floating_spikes_unused_triggers_and_idle_routes(E):
    counts, intended, fresh, emitted = passing()
    counts["solid_objects_subblock_scaled"] = 1
    assert "subblock_scaled_solids_present" in E.gates(counts, intended, fresh, emitted)[1]

    counts, intended, fresh, emitted = passing()
    counts["hazards_strictly_grounded"] = 4
    assert "hazards_not_100pct_grounded_oid8" in E.gates(counts, intended, fresh, emitted)[1]

    counts, intended, fresh, _ = passing()
    emitted = [{"oid": 36, "x_world": 1200.04}]
    intended["activated_triggers"] = [{"oid": 36, "x_world": 1200.0}]
    inv, fails = E.gates(counts, intended, fresh, emitted)        # used by the builder's presses, not by the search
    assert fails == ["dormant_or_skipped_trigger_on_fresh_check"] and inv["no_dormant_triggers_intended"]

    counts, intended, fresh, emitted = passing()
    fresh["active"] = False
    assert E.gates(counts, intended, fresh, emitted)[1] == ["fresh_check_inactive"]

    counts, intended, fresh, emitted = passing()
    fresh.update({"pass": False, "why": "dead at x=1"})
    assert E.gates(counts, intended, fresh, emitted)[1][0] == "fresh_check_failed(dead at x=1)"


def test_only_passing_candidates_are_chosen_and_none_means_none(E):
    def cand(i, ok, gap, win, score=0.0):
        return {"candidate_index": i, "tier1_pass": ok, "fresh_check": {"pace_gap": gap, "min_window_ms": win},
                "scores": {"rule_composite_v1": score}}
    rows = [cand(0, False, 0.0, 400.0), cand(1, True, 1.2, 300.0), cand(2, True, 0.2, 100.0), cand(3, True, 0.2, 250.0)]
    assert E.choose(rows) == 3                                    # nearest the press target, then the wider window
    assert E.choose([cand(0, False, 0.0, 400.0)]) is None         # no flat stand-in


def test_section_seeds_and_frozen_settings(E):
    assert E.BASE_SEED == 20261219 and E.SONG_SEED_OFFSET == {"pixelland": 0, "werq": 100}
    assert (E.CANDIDATES, E.STAGE1_TEMPERATURE, E.STAGE1_TOP_P) == (4, 1.0, 1.0)
    assert len(E.TEN_SECTIONS) == 10 and not set(E.TEN_SECTIONS) & set(E.DEV_SECTIONS)
    assert E.settings()["fallback_counted_as_success"] is False


def test_the_builder_is_not_wired_into_the_generator():
    for name in ("assemble_v2.py", "song_v2.py", "infer_v2.py"):
        assert "whole_block" not in (ROOT / "gdmaker" / "learned" / name).read_text(encoding="utf-8")
    assert "whole_block" not in (ROOT / "scripts" / "generate_level.py").read_text(encoding="utf-8")
