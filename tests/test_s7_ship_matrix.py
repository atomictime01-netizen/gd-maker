"""scripts/s7_ship_matrix.py: shared paths, the schedule a decode really ran, repeatability (TASK-011, part B).
Small random weights, no trained checkpoint and no simulator."""
import json
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import s7_ship_matrix as M  # noqa: E402
from gdmaker.learned import contract_v2 as C  # noqa: E402
from gdmaker.learned import infer_v2 as I  # noqa: E402
from gdmaker.learned import pathgrid as pg  # noqa: E402

SEED = 20261218


@pytest.fixture(scope="module")
def pins():
    objs = [[8, 255.0, 15.0, 0, 0, 0, []], [39, 285.0, 6.0, 0, 0, 0, []], [36, 405.0, 45.0, 0, 0, 0, []],
            [84, 435.0, 45.0, 0, 0, 0, []], [35, 465.0, 2.0, 0, 0, 0, []], [12, 15.0, 45.0, 0, 0, 0, []],
            [88, 600.0, 90.0, 0, 0, 0, []]]
    return C.PinIndex.from_vocab(pg.Vocab.build([{"objects": objs}], C.CELL))


@pytest.fixture(scope="module")
def models(pins):
    cfg = C.model_config(pins)
    s1 = I.Stage1(cfg["stage1"], I.Weights(I.init_random_weights(I.stage1_spec(cfg["stage1"]), 3)))
    w = I.init_random_weights(I.stage2_spec(cfg["stage2"]), 7)
    for k in [k for k in w if k.startswith("head.") and k.endswith(".weight")]:
        w[k] *= 0.0                                         # heads that ignore the input: a tenth of the cells solid,
    w["head.solid.bias"][:] = [0.0, np.log(0.1 / 0.9)]      # a spike in about one cell in twenty
    bias = np.full(pins.n_type + 1, -30.0, np.float32)
    bias[0] = 0.0
    bias[pins.hazard_types()[0]] = -3.0
    w["head.pin.bias"][:] = bias
    return s1, I.Stage2(cfg["stage2"], I.Weights(w), pins), I.Stage2(cfg["stage2"], I.Weights(w), pins,
                                                                     {"two_phase": True})


@pytest.fixture(scope="module")
def spec():
    return M.ship_conditions()[0]


@pytest.fixture(scope="module")
def paths(models, spec, tmp_path_factory):
    file = tmp_path_factory.mktemp("paths") / "ship_shared_paths_test.npz"
    M.save_paths(file, M.sample_paths(models[0], [spec], SEED, 2), {"seed": SEED})
    return file


def test_the_ship_conditions_are_the_twelve_of_the_evaluation_with_its_indexes():
    specs = M.ship_conditions()
    assert [s["index"] for s in specs] == list(range(12, 24)) and {s["mode"] for s in specs} == {"ship"}


def test_paths_are_saved_once_and_read_back_exactly(models, spec, paths):
    got, meta = M.load_paths(paths)
    again = M.sample_paths(models[0], [spec], SEED, 2)
    assert meta == {"seed": SEED} and sorted(got) == sorted(again)
    assert all(np.array_equal(got[k], again[k]) for k in again)
    assert got["dy"].shape == (2, spec["steps"]) and got["candidate"].tolist() == [0, 1]
    # the first path is the one s7_sample_eval.generate_condition draws first for this condition
    first = models[0].sample(spec["cond"], spec["yq0"], spec["steps"], np.random.default_rng([SEED, spec["index"]]))
    assert np.array_equal(got["dy"][0], first["dy"]) and np.array_equal(got["act"][0], first["act"])


@pytest.mark.parametrize("schedule", M.SCHEDULES)
def test_the_schedule_that_ran_is_observed_and_equals_the_one_asked_for(models, pins, spec, paths, schedule):
    """Whatever the weights say they were trained for ("auto" would differ between the two objects)."""
    got, _ = M.load_paths(paths)
    path = {k: v[0] for k, v in got.items()}
    for stage2 in models[1:]:
        _grid, ran = M.decode(stage2, spec, path["yq"], path["act"], schedule, SEED, 0)
        assert ran == schedule
        assert "decode_chunk" not in stage2.__dict__ and "_thin" not in stage2.__dict__    # the watch is taken off
        row = M.candidate(stage2, pins, spec, path, schedule, SEED, time_limit=1.0, play=False)
        assert row["resolved_pins"] == row["resolved_pins_before"] == schedule
        assert row["pins_in_the_no_pin_decode"] == 0 and row["pin_cells"] > 0


def test_a_decode_that_ran_another_schedule_stops_the_run(models, pins, spec, paths, monkeypatch):
    got, _ = M.load_paths(paths)
    path = {k: v[0] for k, v in got.items()}
    real = M.decode
    monkeypatch.setattr(M, "decode", lambda *a, **k: (real(*a, **k)[0], "joint"))
    with pytest.raises(RuntimeError, match="asked for pins 'after'"):
        M.candidate(models[1], pins, spec, path, "after", SEED, time_limit=1.0, play=False)


def test_the_same_saved_paths_and_seed_give_the_same_result_twice(models, pins, spec, paths):
    def run():
        got, _ = M.load_paths(paths)
        return [M.candidate(models[1], pins, spec, {k: v[j] for k, v in got.items()}, sched, SEED, 1.0, play=False)
                for sched in M.SCHEDULES for j in range(len(got["index"]))]
    one, two = run(), run()
    assert json.dumps(one, sort_keys=True, default=float) == json.dumps(two, sort_keys=True, default=float)
    assert len({r["solid_cells"] for r in one}) > 1         # and it is not the same grid every time


def test_pins_after_the_terrain_leave_the_terrain_as_it_was(models, pins, spec, paths):
    """With pins "after", the terrain is finished before the first pin: refusing every pin changes nothing."""
    got, _ = M.load_paths(paths)
    path = {k: v[0] for k, v in got.items()}
    row = M.candidate(models[1], pins, spec, path, "after", SEED, time_limit=1.0, play=False)
    assert row["terrain_same_with_and_without_pins"] and row["solid_cells_before_pins"] == row["solid_cells"]


def test_the_stage2_curve_is_read_epoch_by_epoch(tmp_path):
    hist = [{"epoch": e, "val": v, "solid": s, "pin": p, "aux": a, "solid_acc": 0.9, "pin_acc_on_pins": 0.0,
             "typed_pin_precision": 0.0} for e, (v, s, p, a) in enumerate(((1.5, 0.12, 0.22, 2.4), (1.2, 0.05, 0.11, 2.0),
                                                                           (1.3, 0.04, 0.10, 2.3)))]
    (tmp_path / "metrics.json").write_text(json.dumps({"cfg": {"aux_weight": 0.5}, "stage2": hist}), encoding="utf-8")
    c = M.stage2_curve(tmp_path)
    assert (c["epochs"], c["best_epoch_by_val"], c["best_epoch_by_solid_plus_pin"], c["best_epoch_by_aux"]) == (3, 1, 2, 1)
    assert c["table"][2]["solid_plus_pin"] == 0.14 and c["cfg"]["aux_weight"] == 0.5
    assert M.stage2_curve(tmp_path / "nothing")["found"] is False
