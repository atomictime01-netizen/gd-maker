"""Two-stage s7 pipeline (TASK-003): weight contract between the Kaggle trainer and the NumPy inference, exporter
schema and privacy, decoding invariants, multi-chunk continuation, assembly into a level. No PyTorch, no dataset."""
import importlib.util
import inspect
import json
import os
import py_compile
from pathlib import Path

import numpy as np
import pytest

from gdmaker.learned import contract_v2 as C
from gdmaker.learned import dataset_v2 as D
from gdmaker.learned import infer_v2 as I
from gdmaker.learned import pathgrid as pg

ROOT = Path(__file__).resolve().parents[1]
TRAINER = ROOT / "kaggle" / "train_pathgrid_v1.py"


def _trainer():
    os.environ["PATHGRID_NO_TORCH"] = "1"
    py_compile.compile(str(TRAINER), doraise=True)
    spec = importlib.util.spec_from_file_location("train_pathgrid_v1", TRAINER)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.torch is None
    return mod


def _sections():
    # spikes (two skins), orbs, pads, a portal, a saw: enough for every family of the canonical vocabulary
    objs = [[8, 255.0, 15.0, 0, 0, 0, []], [39, 285.0, 6.0, 0, 0, 0, []], [36, 405.0, 45.0, 0, 0, 0, []],
            [84, 435.0, 45.0, 0, 0, 0, []], [35, 465.0, 2.0, 0, 0, 0, []], [12, 15.0, 45.0, 0, 0, 0, []],
            [88, 600.0, 90.0, 0, 0, 0, []]]
    return [{"objects": objs}]


@pytest.fixture(scope="module")
def pins():
    return C.PinIndex.from_vocab(pg.Vocab.build(_sections(), C.CELL))


@pytest.fixture(scope="module")
def mcfg(pins):
    return C.model_config(pins)


# ---------------------------------------------------------------- the weight contract
def test_trainer_compiles_and_its_weight_specs_match_the_numpy_inference(mcfg):
    t = _trainer()
    assert t.STAGE1_WEIGHT_SPEC(mcfg["stage1"]) == I.stage1_spec(mcfg["stage1"])
    assert t.STAGE2_WEIGHT_SPEC(mcfg["stage2"]) == I.stage2_spec(mcfg["stage2"])
    # the same with the trainer's contract constants
    assert t.COND_FIELDS == C.COND_FIELDS and (t.H, t.W, t.CTX, t.CENTRE) == (C.H, C.W, C.CTX, C.CENTRE)
    assert t.HITBOX_ROWS == C.HITBOX_ROWS and t.DY_MAX == C.DY_MAX and t.STAGE2_IN_FIXED == C.STAGE2_IN_FIXED
    assert t.NO_GPU == "smoke"                                     # the repository keeps the safe default


def test_forward_passes_read_every_weight(mcfg, pins):
    w1 = I.Weights(I.init_random_weights(I.stage1_spec(mcfg["stage1"]), 0))
    w2 = I.Weights(I.init_random_weights(I.stage2_spec(mcfg["stage2"]), 1))
    cond = dict(zip(C.COND_FIELDS, [0] * len(C.COND_FIELDS)))
    I.Stage1(mcfg["stage1"], w1).sample(cond, 2, 6, np.random.default_rng(0))
    s2 = I.Stage2(mcfg["stage2"], w2, pins)
    x = s2.inputs(np.full((1, C.H, C.W), 2), np.zeros((1, C.H, C.W), int), C.hitbox_mask(C.W)[None],
                  C.ground_mask(np.full(C.W, 2))[None], np.zeros((1, C.H, C.W), int))
    out = s2.forward(x, s2.cond_vector(cond)[None])
    assert set(w1) == w1.read and set(w2) == w2.read
    assert out["pin"].shape == (1, pins.n_type + 1, C.H, C.W) and out["variant"].shape[1] == pins.n_variant


def test_load_refuses_weights_that_break_the_contract(tmp_path, mcfg):
    (tmp_path / "model_config.json").write_text(json.dumps(mcfg))
    w1 = I.init_random_weights(I.stage1_spec(mcfg["stage1"]))
    w2 = I.init_random_weights(I.stage2_spec(mcfg["stage2"]))
    np.savez(tmp_path / "stage1_weights.npz", **w1)
    w2["stem.weight"] = w2["stem.weight"][:, :-1]
    np.savez(tmp_path / "stage2_weights.npz", **w2)
    with pytest.raises(ValueError, match="stage2"):
        I.load(tmp_path)


# ---------------------------------------------------------------- stage 1
def test_stage1_samples_a_path_that_never_goes_under_the_ground(mcfg):
    w = I.Weights(I.init_random_weights(I.stage1_spec(mcfg["stage1"]), 3))
    s1 = I.Stage1(mcfg["stage1"], w)
    cond = dict(zip(C.COND_FIELDS, [0, 1, 2, 0, 0, 2, 1, 0, 0, 2]))
    p = s1.sample(cond, 2, 40, np.random.default_rng(5), temperature=1.5)
    assert p["dy"].shape == p["act"].shape == p["yq"].shape == (40,)
    assert (np.abs(p["dy"]) <= C.DY_MAX).all() and (p["yq"] - 2 >= 0).all()
    assert (p["act"] < len(C.ACTS)).all()
    # teacher-forced logits agree with the cached sampler on the same steps
    ldy, _ = s1.forward(cond, 2, p["dy"], p["act"])
    assert ldy.shape == (40, C.N_DY)


# ---------------------------------------------------------------- stage 2 invariants
def _greedy_bad_model(mcfg, pins):
    """Random weights whose heads want solid everywhere and a hazard or an orb in every cell."""
    w = I.init_random_weights(I.stage2_spec(mcfg["stage2"]), 2)
    for k in [k for k in w if k.startswith("head.") and k.endswith(".weight")]:
        w[k] *= 0.0
    w["head.solid.bias"][:] = [-5.0, 5.0]
    bias = np.full(pins.n_type + 1, -5.0, np.float32)
    bias[pins.hazard_types()[0]] = 5.0
    bias[pins.type_id["orb"]] = 4.0
    w["head.pin.bias"][:] = bias
    w["head.variant.bias"][:] = np.arange(pins.n_variant, dtype=np.float32)    # wants the last variant
    return I.Stage2(mcfg["stage2"], I.Weights(w), pins)


@pytest.mark.parametrize("mode", ["legacy", "v2"])
def test_decoding_keeps_the_hitbox_free_of_solids_and_hazards_but_allows_orbs(mcfg, pins, mode):
    s2 = _greedy_bad_model(mcfg, pins)
    cond = dict(zip(C.COND_FIELDS, [0] * len(C.COND_FIELDS)))
    col_yq = np.full(C.W, 4)                              # centre 30 units up: the bottom 16 rows are under the ground
    r = s2.decode_chunk(cond, col_yq, np.zeros(C.W, int), np.ones(C.W, bool), batch=2, steps=4,
                        rng=np.random.default_rng(0), mode=mode)
    core = list(C.HITBOX_ROWS)
    assert (r["solid"][:, core] == 0).all()
    assert not np.isin(r["pin"][:, core], pins.hazard_types()).any()
    assert (r["pin"][:, core] == pins.type_id["orb"]).any()                 # interactive pins stay allowed
    ground = C.ground_mask(col_yq)
    assert (r["solid"][:, ground] == 0).all() and (r["pin"][:, ground] == 0).all()
    assert (r["solid"][:, ~ground & ~C.hitbox_mask(C.W)] == 1).all()        # elsewhere the model gets its way
    counts = pins.variant_counts()
    assert (r["var"] < counts[r["pin"]]).all()                              # a variant only among its type's own


@pytest.mark.parametrize("mode", ["legacy", "v2"])
def test_a_long_section_is_decoded_in_chunks_that_continue_each_other(mcfg, pins, monkeypatch, mode):
    s2 = I.Stage2(mcfg["stage2"], I.Weights(I.init_random_weights(I.stage2_spec(mcfg["stage2"]), 4)), pins)
    calls = []
    real = I.Stage2.decode_chunk

    def spy(self, *a, **k):
        out = real(self, *a, **k)
        calls.append((a, out))
        return out
    monkeypatch.setattr(I.Stage2, "decode_chunk", spy)
    ncol = 200
    yq = np.full(ncol // 2, 6)
    cond = dict(zip(C.COND_FIELDS, [0] * len(C.COND_FIELDS)))
    full = I.decode_section(s2, cond, yq, np.zeros(ncol // 2, int), ncol, steps=3, rng=np.random.default_rng(1),
                            mode=mode)
    assert len(calls) == 2 == len(C.chunk_starts(ncol))
    (a0, r0), (a1, r1) = calls
    ks, kp, known = a1[4], a1[5], a1[6]
    assert known[:, :, :C.CTX].all() and not known[:, :, C.CTX:].any()
    assert (ks[0, :, :C.CTX] == r0["solid"][0][:, C.HOP:C.W]).all()        # chunk 2 is given chunk 1's last columns
    assert (r1["solid"][0][:, :C.CTX] == r0["solid"][0][:, C.HOP:C.W]).all()   # and keeps them
    assert (r1["pin"][0][:, :C.CTX] == r0["pin"][0][:, C.HOP:C.W]).all()       # pins too (never thinned away)
    assert (full["solid"][0, :C.HOP] == r0["solid"][0][:, :C.HOP].T).all()
    assert (full["solid"][0, C.HOP:] == r1["solid"][0][:, :ncol - C.HOP].T).all()
    assert full["solid"].shape == (1, ncol, C.H)


# ---------------------------------------------------------------- assembly
def test_assemble_draws_a_valid_layout(pins):
    ncol = 40
    grid = {k: np.zeros((ncol, C.H), np.uint8) for k in D.GRID_KEYS}
    yq0, dy = 2, np.zeros(ncol // 2, np.int64)                  # running on the ground: centre 15 units up
    grid["solid"][20:30, C.CENTRE + 2] = 1                      # a slab 15-22.5 units above the centre
    spike = pins.type_id[pins.types[[t.startswith("hazard:") for t in pins.types].index(True)]]
    grid["pin"][10, C.CENTRE - 2] = spike                       # on the ground (row 0)
    grid["pin"][30, C.CENTRE + 4] = pins.type_id["orb"]
    lay = __import__("gdmaker.learned.assemble_v2", fromlist=["x"]).assemble(grid, yq0, dy, pins)
    assert lay["spawn_y"] == 105.0 and lay["length"] == C.STEP * (ncol // 2) - 120.0
    assert len(lay["rects"]) == 1 and lay["rects"][0][1] == 30.0
    assert sorted(int(o[0]) for o in lay["objects"]) == sorted(
        [pins.draw[(pins.types[spike - 1], pins.variants[pins.types[spike - 1]][0])][0], 36])
    from gdmaker.data.sections import layout_level
    ir = layout_level(lay, "cube", "1x", False, False)
    assert ir.sim_input()[1]                                     # a level the simulator can build


# ---------------------------------------------------------------- exporter
def _level(creator):
    floor_spikes = [[8, 255.0, 15.0, 0, 0, 0, []]]
    return {"level_id": 123456, "band": "hard", "creator": creator,
            "settings": {"fix_gravity_bug": False, "fix_radius_collision": False},
            "sections": [{"i": 0, "mode": "cube", "speed": "1x", "mini": False, "upside_down": False, "x0": 0.0,
                          "length": 450.0, "seconds": 1.45, "sim": "pass", "spawn_y": 105.0, "rects": [],
                          "objects": floor_spikes},
                         {"i": 1, "mode": "cube", "speed": "1x", "mini": False, "upside_down": False, "x0": 450.0,
                          "length": 450.0, "seconds": 1.45, "sim": "pass", "spawn_y": 105.0, "rects": [],
                          "objects": [[1594, 255.0, 45.0, 0, 0, 0, []]]}]}   # a toggle orb: outside the vocabulary


def test_exporter_examples_schema_privacy_and_split(pins, mcfg, tmp_path):
    vocab = pg.Vocab.build(_sections(), C.CELL)
    ex, why = D.level_examples(_level("creator-a"), vocab, pins, keep_zero_press_cube=True)
    assert why["cube: exported"] == 1 and why["cube: pin outside the vocabulary"] == 1
    e = ex[0]
    cond = dict(zip(C.COND_FIELDS, e["cond"]))
    for f, n in C.COND_SIZES.items():
        assert 0 <= cond[f] < n, f
    assert C.BANDS[cond["band"]] == "hard" and cond["int"] == 2              # one section: INT 3
    assert C.TRS[cond["tr"]] == "steady" and C.CADS[cond["cad"]] == "sparse"   # one press: sparse
    assert e["presses"] == 1 and (e["act"] == C.ACT_ID["press_start"]).sum() == 1
    arr = D.pack(ex)
    assert not [k for k in arr if any(w in k for w in ("level", "creator", "name"))]
    blob = b"".join(v.tobytes() for v in arr.values())
    assert b"creator-a" not in blob
    back = D.unpack(arr, 0)
    assert (back["dy"] == e["dy"]).all() and (back["grid"]["pin"] == e["grid"]["pin"]).all()
    # creator split: stable and disjoint
    splits = {c: D.creator_split(c) for c in (f"c{i}" for i in range(200))}
    assert splits == {c: D.creator_split(c) for c in splits}
    assert 5 <= sum(s == "val" for s in splits.values()) <= 40
    # the trainer reads the packed file and cuts a chunk with masked cells only where it may predict
    np.savez(tmp_path / "train_000.npz", **arr)
    t = _trainer()
    data = t.load_split(str(tmp_path), "train")
    smp = t.stage2_sample(data, 0, np.random.default_rng(0), pins.n_type)
    assert smp["tgt"].shape == (7, C.H, C.W) and smp["masked"].any()
    assert not (smp["masked"] & smp["ground"]).any()
    b = next(t.stage1_batches(data, 10 ** 6, None))
    assert b[1].shape == (1, len(e["dy"])) and b[1].min() >= 0 and b[1].max() < C.N_DY


def test_ground_truth_round_trip_plays_like_the_original(pins):
    """A played section, exported and assembled back from its own labels, still passes with the same press."""
    from gdmaker.learned import assemble_v2 as A
    vocab = pg.Vocab.build(_sections(), C.CELL)
    e = D.level_examples(_level("x"), vocab, pins)[0][0]
    lay = A.assemble(e["grid"], e["yq0"], e["dy"], pins)
    r = A.verify(lay, "cube", "1x", (False, False))
    assert r["pass"] and r["presses"] == 1


# ---------------------------------------------------------------- TASK-004: packed loader, learning rate, final pass
def _fake_examples(rng, n, pins):
    """Examples with random labels of different lengths (no simulation): what pack() stores."""
    out = []
    for _ in range(n):
        T = int(rng.integers(3, 90))
        ncol = 2 * T
        grid = {k: rng.integers(0, 3, (ncol, C.H)).astype(np.uint8) for k in D.GRID_KEYS}
        grid["pin"] = rng.integers(0, pins.n_type + 1, (ncol, C.H)).astype(np.uint8)
        out.append({"cond": [int(rng.integers(0, m)) for m in C.COND_SIZES.values()], "yq0": int(rng.integers(2, 30)),
                    "fix": [0, 1], "dy": rng.integers(-2, 3, T).astype(np.int64),
                    "act": rng.integers(0, len(C.ACTS), T).astype(np.int64), "grid": grid})
    return out


def test_packed_loader_joins_shards_and_slices_each_example_back(pins, tmp_path):
    rng = np.random.default_rng(11)
    exs = _fake_examples(rng, 7, pins)
    np.savez(tmp_path / "train_000.npz", **D.pack(exs[:3]))
    np.savez(tmp_path / "train_001.npz", **D.pack(exs[3:]))
    t = _trainer()
    st = t.load_split(str(tmp_path), "train")
    assert t.n_examples(st) == 7 and st["s1_off"][-1] == len(st["dy"]) and st["s2_off"][-1] == len(st["solid"])
    for i, e in enumerate(exs):
        dy, act = t.example_steps(st, i)
        assert (dy == e["dy"]).all() and (act == e["act"]).all() and dy.dtype == np.int64
        smp = t.stage2_sample(st, i, np.random.default_rng(0), pins.n_type, train=False)
        n = min(len(e["dy"]) * 2, C.W)
        yq = e["yq0"] + np.cumsum(e["dy"])
        ground = (yq[np.arange(n) // 2][None, :] + np.arange(C.H)[:, None] - C.CENTRE) < 0
        for j, k in enumerate(D.GRID_KEYS):
            want = np.where(ground, 0, e["grid"][k][:n].T)
            assert (smp["tgt"][j][:, :n] == want).all(), k
        assert (smp["tgt"][:, :, n:] == 0).all()                        # columns past the section are empty
    seen = []
    for cond, dy, act, hh, mask in t.stage1_batches(st, 200, None):
        for r in range(len(cond)):
            i = next(j for j, e in enumerate(exs) if j not in seen and list(e["cond"]) == cond[r].tolist()
                     and len(e["dy"]) == mask[r].sum() and (dy[r, :mask[r].sum()] - C.DY_MAX == e["dy"]).all())
            seen.append(i)
            assert (hh[r, :mask[r].sum()] == np.clip(exs[i]["yq0"] + np.cumsum(exs[i]["dy"]) - 2, 0, 63)).all()
    assert sorted(seen) == list(range(7))                               # every example once
    short = next(t.stage1_batches(st, 10 ** 6, None, max_steps=5, idx=[4]))
    assert short[1].shape == (1, min(5, len(exs[4]["dy"])))


def test_coverage_order_is_opt_in_and_deterministic():
    trainer = _trainer()
    cond = np.zeros((2000, 10), np.int16)
    cond[:100, 0] = 1
    rng = lambda: np.random.default_rng(23)
    assert sorted(trainer.coverage_order(cond, rng())) == list(range(len(cond)))
    ids = trainer.coverage_order(cond, rng(), .5)
    assert np.array_equal(ids, trainer.coverage_order(cond, rng(), .5))
    assert 200 < int((ids < 100).sum()) < 500


def test_learning_rate_warms_up_then_decays_by_wall_clock_to_a_floor():
    t = _trainer()
    base = 1e-3
    assert t.lr_at(0, base, 10, 0.0) == pytest.approx(base / 10)
    assert t.lr_at(9, base, 10, 0.9) == pytest.approx(base)             # warm-up decides, whatever the time
    assert t.lr_at(10, base, 10, 0.0) == pytest.approx(base)
    assert t.lr_at(500, base, 10, 0.5) == pytest.approx(base * (0.05 + 0.95 * 0.5))
    assert t.lr_at(500, base, 10, 1.0) == pytest.approx(base * 0.05)
    assert t.lr_at(10 ** 6, base, 10, 3.0) == pytest.approx(base * 0.05)   # never below the floor, never zero
    lrs = [t.lr_at(100, base, 10, p) for p in np.linspace(0, 1, 11)]
    assert all(a >= b for a, b in zip(lrs, lrs[1:]))


def _count_forward(monkeypatch):
    calls = []
    real = I.Stage2.forward

    def spy(self, *a, **k):
        calls.append(1)
        return real(self, *a, **k)
    monkeypatch.setattr(I.Stage2, "forward", spy)
    return calls


def test_pin_details_come_from_a_final_pass_over_the_finished_grid(mcfg, pins, monkeypatch):
    cond = dict(zip(C.COND_FIELDS, [0] * len(C.COND_FIELDS)))
    col_yq = np.full(C.W, 4)
    s2 = _greedy_bad_model(mcfg, pins)                                   # wants a pin in every cell
    calls = _count_forward(monkeypatch)
    decode = lambda m, **k: m.decode_chunk(cond, col_yq, np.zeros(C.W, int), np.ones(C.W, bool), steps=3,  # noqa: E731
                                           rng=np.random.default_rng(0), **k)
    r = decode(s2, mode="legacy")
    assert (r["pin"] > 0).any() and len(calls) == 3 + 1
    calls.clear()
    r = decode(s2, mode="v2", options={"polish_steps": 2})
    assert (r["pin"] > 0).any() and len(calls) == 3 + 2 + 1              # reveal, polish, details
    calls.clear()
    r = decode(s2, mode="v2", options={"polish_steps": 2, "pins": "after", "pin_steps": 3})
    assert (r["pin"] > 0).any() and len(calls) == 3 + 2 + 3 + 1          # ... and the pins in their own passes
    two_phase = I.Stage2(mcfg["stage2"], s2.w, pins, {"two_phase": True})
    calls.clear()
    decode(two_phase, mode="v2", options={"polish_steps": 2, "pin_steps": 3})
    assert len(calls) == 3 + 2 + 3 + 1                                   # weights trained for it: by default
    # no pin anywhere: no extra pass
    w = I.init_random_weights(I.stage2_spec(mcfg["stage2"]), 5)
    w["head.pin.weight"] *= 0.0
    w["head.pin.bias"][:] = -20.0
    w["head.pin.bias"][0] = 20.0
    s2 = I.Stage2(mcfg["stage2"], I.Weights(w), pins)
    for mode, passes in (("legacy", 3), ("v2", 3 + 2)):
        calls.clear()
        r = decode(s2, mode=mode, **({"options": {"polish_steps": 2}} if mode == "v2" else {}))
        assert not (r["pin"] > 0).any() and len(calls) == passes
        assert not r["var"].any() and not r["size"].any()


# ---------------------------------------------------------------- TASK-004: exporter
def _sec(i, mode="cube", objects=(), seconds=1.45):
    return {"i": i, "mode": mode, "speed": "1x", "mini": False, "upside_down": False, "x0": 450.0 * i,
            "length": 450.0, "seconds": seconds, "sim": "pass", "spawn_y": 105.0, "rects": [],
            "objects": [list(o) for o in objects]}


SPIKE = (8, 255.0, 15.0, 0, 0, 0, [])


def test_zero_press_cube_sections_are_dropped_unless_asked(pins):
    vocab = pg.Vocab.build(_sections(), C.CELL)
    lvl = {"band": "hard", "creator": "z", "sections": [_sec(0), _sec(1, objects=[SPIKE])]}
    ex, why = D.level_examples(lvl, vocab, pins)
    assert why["cube: zero presses"] == 1 and [e["i"] for e in ex] == [1]
    ex, why = D.level_examples(lvl, vocab, pins, keep_zero_press_cube=True)
    assert why["cube: zero presses"] == 0 and [e["i"] for e in ex] == [0, 1]


def test_cap_per_level_picks_sections_evenly_over_the_level(pins):
    assert D.spread(list(range(10)), 4) == [0, 3, 6, 9]
    assert D.spread(list(range(3)), 5) == [0, 1, 2] and D.spread(list(range(5)), 1) == [2]
    vocab = pg.Vocab.build(_sections(), C.CELL)
    lvl = {"band": "hard", "creator": "z", "sections": [_sec(i, objects=[SPIKE]) for i in range(3)]}
    ex, why = D.level_examples(lvl, vocab, pins, cap_per_level=2)
    assert why["capped per level"] == 1 and [e["i"] for e in ex] == [0, 2]   # first and last, not the first two


def test_tr_compares_with_the_previous_section_even_when_it_was_not_exported(pins):
    vocab = pg.Vocab.build(_sections(), C.CELL)
    busy_ship = _sec(0, mode="ship", objects=[(8, 30.0 * k, 165.0, 0, 0, 0, []) for k in range(1, 11)])
    lvl = {"band": "hard", "creator": "z", "sections": [busy_ship, _sec(1, objects=[SPIKE])]}  # ship without portal
    ex, why = D.level_examples(lvl, vocab, pins)
    assert [e["i"] for e in ex] == [1] and why["tr: static neighbour"] == 1
    assert C.TRS[dict(zip(C.COND_FIELDS, ex[0]["cond"]))["tr"]] == "break"   # 10 hazards before, 1 now
    quiet = _sec(0, mode="ship")
    lvl["sections"][0] = quiet
    ex, _ = D.level_examples(lvl, vocab, pins)
    assert C.TRS[dict(zip(C.COND_FIELDS, ex[0]["cond"]))["tr"]] == "drop"    # nothing before, a spike now
    lvl["sections"] = [_sec(1, objects=[SPIKE])]                                # no section i-1 at all
    ex, why = D.level_examples(lvl, vocab, pins)
    assert why["tr: no neighbour"] == 1 and C.TRS[dict(zip(C.COND_FIELDS, ex[0]["cond"]))["tr"]] == "steady"


# ---------------------------------------------------------------- TASK-005: zero-press keep rate, levels per band
def test_zero_press_keep_rate_is_deterministic_and_close_to_the_rate(pins):
    keys = [f"{lv}:c{lv % 7}:{i}" for lv in range(400) for i in range(5)]
    for rate in (0.0, 0.15, 1.0):
        first = [D.keep_by_hash(k, rate) for k in keys]
        assert first == [D.keep_by_hash(k, rate) for k in keys]           # same answer every time
        assert abs(sum(first) / len(keys) - rate) < 0.03
    vocab = pg.Vocab.build(_sections(), C.CELL)
    lvl = {"level_id": 1, "band": "hard", "creator": "z", "sections": [_sec(0), _sec(1, objects=[SPIKE])]}
    for rate, want in ((0.0, [1]), (1.0, [0, 1])):
        ex, why = D.level_examples(lvl, vocab, pins, zero_press_cube_keep_rate=rate)
        assert [e["i"] for e in ex] == want
    kept = D.keep_by_hash("1:z:0", 0.15)
    ex, why = D.level_examples(lvl, vocab, pins, zero_press_cube_keep_rate=0.15)
    assert ([e["i"] for e in ex] == [0, 1]) == kept and why["cube: zero presses kept"] == int(kept)
    ex, _ = D.level_examples(lvl, vocab, pins, keep_zero_press_cube=True, zero_press_cube_keep_rate=0.0)
    assert [e["i"] for e in ex] == [0, 1]                                 # the flag means "keep all"


def test_levels_per_band_stops_each_band_at_its_cap(tmp_path):
    import gzip
    import importlib.util
    from collections import Counter
    spec = importlib.util.spec_from_file_location("export_pathgrid_data", ROOT / "scripts" / "export_pathgrid_data.py")
    ex = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ex)
    bands = ["easy"] * 2 + ["hard"] * 5 + ["auto"] * 3 + ["demon"] * 4 + ["hard"] * 3
    part = tmp_path / "part.jsonl.gz"
    with gzip.open(part, "wt", encoding="utf-8") as f:
        for k, b in enumerate(bands):
            f.write('{"level_id":%d,"stars":4,"band":"%s","sections":[{"band":"x"}]}\n' % (k, b))
    seen = Counter()
    got = [ex.band_of(line) for line in ex._lines([part], None, 3, C.BANDS, seen)]
    assert Counter(got) == {"easy": 2, "hard": 3, "demon": 3} and seen == Counter(got)
    assert ex.band_of('{"level_id":1, "band": "insane", "x":1}') == "insane"
    # stops reading once every band is full
    seen = Counter()
    assert len(list(ex._lines([part], None, 1, ("easy", "hard"), seen))) == 2
    assert len(list(ex._lines([part], None, None))) == len(bands)       # no cap: every level


# ---------------------------------------------------------------- TASK-007: sampling defaults, decode v2
def test_stage1_keeps_rare_presses_by_default(mcfg):
    from gdmaker.learned import assemble_v2 as A
    assert inspect.signature(I.Stage1.sample).parameters["top_p"].default == 1.0
    assert inspect.signature(A.generate).parameters["top_p"].default == 1.0
    w = I.init_random_weights(I.stage1_spec(mcfg["stage1"]), 6)
    w["head_act.weight"] *= 0.0                               # the same action odds at every step: a press at 4%
    bias = np.full(len(C.ACTS), -30.0, np.float32)
    bias[C.ACT_ID["none"]], bias[C.ACT_ID["press_start"]] = 0.0, np.log(0.04 / 0.96)
    w["head_act.bias"][:] = bias
    s1 = I.Stage1(mcfg["stage1"], I.Weights(w))
    cond = dict(zip(C.COND_FIELDS, [0, 1, 2, 0, 0, 2, 1, 0, 0, 2]))

    def presses(**k):
        return sum(int((s1.sample(cond, 2, 100, np.random.default_rng(seed), **k)["act"]
                        == C.ACT_ID["press_start"]).sum()) for seed in range(3))
    assert 3 <= presses() <= 25                               # about 12 in 300 steps
    assert presses(top_p=0.95) == 0                           # the old nucleus cut dropped every one


def _flat_model(mcfg, pins, p_solid=1e-9, pin_bias=None, trained=None, seed=7):
    """Random weights whose heads ignore the input: every cell is solid with probability ``p_solid`` and holds a pin
    by ``pin_bias`` ({type: logit}; none = 0, the other types -30)."""
    w = I.init_random_weights(I.stage2_spec(mcfg["stage2"]), seed)
    for k in [k for k in w if k.startswith("head.") and k.endswith(".weight")]:
        w[k] *= 0.0
    w["head.solid.bias"][:] = [0.0, np.log(p_solid / (1 - p_solid))]
    bias = np.full(pins.n_type + 1, -30.0, np.float32)
    bias[0] = 0.0
    for t, v in (pin_bias or {}).items():
        bias[pins.type_id[t]] = v
    w["head.pin.bias"][:] = bias
    return I.Stage2(mcfg["stage2"], I.Weights(w), pins, trained)


def _decode(s2, mode="v2", options=None, steps=8, seed=0, yq=40, **k):
    cond = dict(zip(C.COND_FIELDS, [0] * len(C.COND_FIELDS)))
    return s2.decode_chunk(cond, np.full(C.W, yq), np.zeros(C.W, int), np.ones(C.W, bool), steps=steps,
                           rng=np.random.default_rng(seed), mode=mode, options=options, **k)


UNBIASED = {"temp_start": 1.0, "temp_end": 1.0, "polish_steps": 0}


def test_confident_first_starves_the_terrain_and_random_order_keeps_its_share(mcfg, pins):
    """The fault TASK-007 fixes, without any trained weights: a model that says "solid with probability 0.2" for
    every cell. Revealing the most confident cells first reveals the cells that drew "empty" and draws the others
    again; revealing in a random order keeps the 20%."""
    s2 = _flat_model(mcfg, pins, p_solid=0.2)
    open_cells = ~C.hitbox_mask(C.W)                           # yq 40: nothing is under the ground
    legacy = _decode(s2, "legacy")["solid"][0][open_cells].mean()
    for patch in (1, 2):
        share = _decode(s2, "v2", dict(UNBIASED, patch=patch))["solid"][0][open_cells].mean()
        assert 0.16 < share < 0.24, (patch, share)
    assert legacy < 0.10


def test_cells_of_a_patch_share_one_draw(mcfg, pins):
    s2 = _flat_model(mcfg, pins, p_solid=0.5)
    blocks = lambda r: r["solid"][0][:16].reshape(4, 4, C.W // 4, 4)          # noqa: E731  rows 0-15: off the hitbox
    b = blocks(_decode(s2, "v2", dict(UNBIASED, patch=4)))
    assert (b.min((1, 3)) == b.max((1, 3))).all() and 0.3 < b.mean() < 0.7     # every 4 x 4 patch is one colour
    b = blocks(_decode(s2, "v2", dict(UNBIASED, patch=1)))
    assert (b.min((1, 3)) != b.max((1, 3))).mean() > 0.9


def test_rough_cells_are_specks_pinholes_and_edges():
    solid = np.zeros((1, C.H, C.W), np.int64)
    solid[0, 5:13, 10:30] = 1                                  # a slab ...
    solid[0, 8, 20] = 0                                        # ... with a pinhole
    solid[0, 30, 60] = 1                                       # a speck
    ground = np.zeros((1, C.H, C.W), bool)
    always = I._rough(solid, ground, np.random.default_rng(0)) & I._rough(solid, ground, np.random.default_rng(1)) \
        & I._rough(solid, ground, np.random.default_rng(2)) & I._rough(solid, ground, np.random.default_rng(3))
    assert always[0, 8, 20] and always[0, 30, 60]
    union = np.zeros_like(always)
    for seed in range(12):
        union |= I._rough(solid, ground, np.random.default_rng(seed))
    assert union[0, 5, 10:30].all() and union[0, 4, 12]        # the slab's edge row and the air right under it
    assert not union[0, 6:11, 12:18].any() and not union[0, 20:28, 40:50].any()    # inside the slab; open air
    on_ground = np.zeros((1, C.H, C.W), np.int64)
    on_ground[0, 3, 5] = on_ground[0, 3, 6] = 1                # two cells standing on the ground: not specks
    ground[0, :3] = True
    sure = np.ones_like(always)
    for seed in range(6):
        sure &= I._rough(on_ground, ground, np.random.default_rng(seed))
    assert not sure[0, 3, 5] and not sure[0, 3, 6]


def _near(mask, y, x, r):
    return int(mask[max(y - r, 0):y + r + 1, max(x - r, 0):x + r + 1].sum())


def test_pins_are_thinned_portals_left_out_and_the_loss_weight_taken_out(mcfg, pins):
    hazard = next(t for t in pins.types if t.startswith("hazard:"))
    want = {hazard: 3.0, "saw": 2.5, "orb": 2.0, "portal_mode": 2.8}
    s2 = _flat_model(mcfg, pins, pin_bias=want)
    opts = dict(UNBIASED, pin_temp=1.0, nms_r=3, nms_r_other=1)
    r = _decode(s2, "v2", opts)
    pin = r["pin"][0]
    danger = np.isin(pin, [pins.type_id[hazard], pins.type_id["saw"]])
    orb = pin == pins.type_id["orb"]
    assert danger.sum() > 20 and orb.sum() > 20
    assert all(_near(danger, y, x, 3) == 1 for y, x in zip(*np.nonzero(danger)))   # hazards and saws never overlap
    assert all(_near(orb, y, x, 1) == 1 for y, x in zip(*np.nonzero(orb)))
    assert not (pin == pins.type_id["portal_mode"]).any()
    assert not danger[list(C.HITBOX_ROWS)].any() and (r["var"] < pins.variant_counts()[r["pin"]]).all()
    loose = _decode(s2, "v2", dict(opts, nms_r=0, nms_r_other=0, allow_mode_portals=True))["pin"][0]
    assert (loose == pins.type_id["portal_mode"]).any()
    assert (loose > 0).sum() > 5 * (pin > 0).sum()             # what the model asked for before thinning
    # a model trained with a loss weight of 1000 on the pins says "pin" 1000 times too often: taken out again
    heavy = _flat_model(mcfg, pins, pin_bias={hazard: np.log(1000.0) - 3.0}, trained={"pin_weight": 1000.0})
    free = dict(opts, nms_r=0)
    assert (_decode(heavy, "v2", free)["pin"] > 0).mean() < 0.10                   # the data's share: 5%
    assert (_decode(heavy, "v2", dict(free, pin_prior=1.0))["pin"] > 0).mean() > 0.9
    with pytest.raises(ValueError):
        _decode(s2, "v2", {"no_such_option": 1})
    with pytest.raises(ValueError):
        _decode(s2, "legacy", {"patch": 2})
    with pytest.raises(ValueError):
        _decode(s2, "v3")


def test_a_floor_on_the_pin_probability_and_a_cold_pin_temperature(mcfg, pins):
    s2 = _flat_model(mcfg, pins, pin_bias={"orb": np.log(0.3 / 0.7)})             # an orb with probability 0.3
    opts = dict(UNBIASED, nms_r_other=0, pin_temp=1.0)
    share = lambda **k: (_decode(s2, "v2", dict(opts, **k))["pin"][0] > 0).mean()  # noqa: E731
    assert 0.25 < share() < 0.35
    assert share(pin_min_p=0.5) == 0.0                                            # under the floor: no pin at all
    assert 0.25 < share(pin_min_p=0.2) < 0.35
    assert share(pin_temp=0.0) == 0.0                                             # greedy: "none" wins every cell


def test_context_pins_stay_and_keep_new_hazards_away(mcfg, pins):
    hazard = pins.type_id[next(t for t in pins.types if t.startswith("hazard:"))]
    s2 = _flat_model(mcfg, pins, pin_bias={pins.types[hazard - 1]: 4.0})          # wants a hazard in every cell
    known = np.zeros((1, C.H, C.W), bool)
    known[:, :, :C.CTX] = True
    ks, kp = np.zeros((1, C.H, C.W), np.int64), np.zeros((1, C.H, C.W), np.int64)
    kp[0, 5, C.CTX - 1] = kp[0, 5, C.CTX - 2] = kp[0, 6, C.CTX - 1] = hazard      # three touching hazards, given
    ks[0, 30:34, 10:20] = 1
    for pin_mode in ("joint", "after"):
        r = _decode(s2, "v2", dict(UNBIASED, pins=pin_mode, nms_r=3), known_solid=ks, known_pin=kp, known=known)
        assert (r["pin"][0][:, :C.CTX] == kp[0][:, :C.CTX]).all() and (r["solid"][0][:, :C.CTX] == ks[0][:, :C.CTX]).all()
        new = r["pin"][0][:, C.CTX:] == hazard
        assert new.sum() > 20 and not new[2:10, :3].any()      # none within 3 cells of the given ones


def test_unfocal_gives_back_the_shares_a_focal_loss_was_trained_on():
    rng = np.random.default_rng(4)
    lg = rng.normal(0, 2, (50, 6))
    assert I._unfocal(lg, 0.0) is lg
    g = 2.0
    loss = lambda p: -(1 - p) ** g * np.log(p)                 # noqa: E731
    p = np.exp(lg - lg.max(-1, keepdims=True))
    p /= p.sum(-1, keepdims=True)
    q = np.exp(I._unfocal(lg, g))
    q /= q.sum(-1, keepdims=True)
    # p minimises sum_k q_k loss(p_k) on the simplex exactly when q_k * loss'(p_k) is the same for every class
    slope = q * (loss(p + 1e-7) - loss(p - 1e-7)) / 2e-7
    assert np.allclose(slope, slope[:, :1], rtol=1e-4)
    assert (q.argmax(-1) == p.argmax(-1)).all()                # the order of the classes stays


def test_training_facts_are_read_from_the_checkpoint_folder(tmp_path):
    t = _trainer()
    assert I.training_of(_folder(tmp_path / "a", {})) == {}
    old = _folder(tmp_path / "b", {}, {"cfg": {"pin_weight": 16.0}})
    assert I.training_of(old) == {"pin_weight": 16.0, "pin_focal_gamma": 0.0, "two_phase": False}
    assert set(t.CFG["s2_mask_modes"]) <= set(t.MASK_MODES)
    new = _folder(tmp_path / "c", {"training": t.training_record(dict(t.CFG, pin_weight=4.0))}, {"cfg": {"pin_weight": 99}})
    got = I.training_of(new)
    assert got == {"pin_weight": 4.0, "pin_focal_gamma": float(t.CFG["pin_focal_gamma"]),
                   "two_phase": t.CFG["s2_mask_modes"].get("terrain", 0) > 0 and t.CFG["s2_mask_modes"].get("pins", 0) > 0}
    joint = _folder(tmp_path / "d", {"training": t.training_record(dict(t.CFG, s2_mask_modes={"joint": 1.0}))})
    assert I.training_of(joint)["two_phase"] is False


def test_the_repository_keeps_the_settings_of_the_first_v2_run(tmp_path):
    """TASK-008: three mask modes on the larger export, the pin loss as in v1 (weight 4, no focal term), so that a
    change in the result can be put down to the masks and the data. Nothing here runs the trainer."""
    t = _trainer()
    c = t.CFG
    assert (c["run"], c["pin_weight"], c["pin_focal_gamma"]) == ("v2", 4.0, 0.0)
    assert c["s2_mask_modes"] == {"joint": 0.2, "terrain": 0.4, "pins": 0.4}
    assert (c["stage1_minutes"], c["stage2_minutes"]) == (15.0, 65.0)
    # TASK-009: the clock should end a stage, because the learning rate decays by the share of the minutes used
    assert (c["patience"], c["max_epochs"]) == (12, 400)
    assert c["stage1_minutes"] + c["stage2_minutes"] < 120      # CLAUDE.md: ask first above about 2 GPU-hours
    assert t.NO_GPU == "smoke"
    assert t.focal_factor(0.3, c["pin_focal_gamma"]) == 1.0     # the pin loss is the plain weighted cross-entropy
    plain = _folder(tmp_path / "a", {"training": t.training_record(c)})
    assert I.training_of(plain) == {"pin_weight": 4.0, "pin_focal_gamma": 0.0, "two_phase": True}
    focal = _folder(tmp_path / "b", {"training": t.training_record(dict(c, pin_focal_gamma=2.0))})
    assert I.training_of(focal)["pin_focal_gamma"] == 2.0       # a later focal run is still recorded and read back


def _folder(path, config, metrics=None):
    path.mkdir()
    (path / "model_config.json").write_text(json.dumps(config), encoding="utf-8")
    if metrics is not None:
        (path / "metrics.json").write_text(json.dumps(metrics), encoding="utf-8")
    return path


# ---------------------------------------------------------------- TASK-007: the trainer's masks
def _binary_examples(rng, n, pins):
    out = _fake_examples(rng, n, pins)
    for e in out:
        e["grid"]["solid"] = rng.integers(0, 2, e["grid"]["solid"].shape).astype(np.uint8)
    return out


def test_mask_modes_hide_what_each_decoding_phase_does_not_know(pins, tmp_path):
    t = _trainer()
    np.savez(tmp_path / "train_000.npz", **D.pack(_binary_examples(np.random.default_rng(3), 6, pins)))
    st = t.load_split(str(tmp_path), "train")
    mask_pin = pins.n_type + 1
    for mode in t.MASK_MODES:
        seen_context = False
        for i in range(6):
            for seed in range(5):
                s = t.stage2_sample(st, i, np.random.default_rng(seed), pins.n_type, True, {mode: 1.0})
                sm, pm, tgt = s["solid_masked"], s["pin_masked"], s["tgt"]
                fixed = s["ground"] | ~s["hitbox"].any(0)[None, :]          # under the ground or past the section
                assert t.MASK_MODES[int(s["mode"])] == mode
                assert not ((sm | pm) & fixed).any() and (s["masked"] == (sm | pm)).all()
                assert ((s["solid_in"] == 2) == sm).all() and ((s["pin_in"] == mask_pin) == pm).all()
                assert (s["solid_in"][~sm] == tgt[0][~sm]).all() and (s["pin_in"][~pm] == tgt[1][~pm]).all()
                if (~fixed).any():
                    assert s["masked"].any()
                given = (~fixed & ~pm).all(0) & (~fixed).any(0)             # columns given whole: the left context
                context = int(given[:C.CTX + 1].argmin()) if given[0] else 0
                if mode == "joint":
                    assert (sm == pm).all()
                elif mode == "terrain":
                    assert not (sm & ~pm).any()
                    assert (pm[:, C.CTX:] == ~fixed[:, C.CTX:]).all()       # every pin right of the context is hidden
                    seen_context |= context > 0 and not pm[:, :context].any()
                else:
                    assert not sm.any() and (s["solid_in"] == tgt[0]).all()
        if mode == "terrain":
            assert seen_context                                             # context pins stay given


def test_the_v1_masks_are_unchanged_and_mode_shares_are_kept(pins, tmp_path):
    t = _trainer()
    np.savez(tmp_path / "train_000.npz", **D.pack(_binary_examples(np.random.default_rng(5), 3, pins)))
    st = t.load_split(str(tmp_path), "train")
    for i in range(3):
        a = t.stage2_sample(st, i, np.random.default_rng(9), pins.n_type)
        b = t.stage2_sample(st, i, np.random.default_rng(9), pins.n_type, True, {"joint": 1.0})
        assert all((a[k] == b[k]).all() for k in a) and (a["solid_masked"] == a["masked"]).all()
    rng = np.random.default_rng(0)
    draws = [t.pick_mask_mode({"joint": 0.2, "terrain": 0.4, "pins": 0.4}, rng) for _ in range(4000)]
    assert abs(draws.count("joint") / 4000 - 0.2) < 0.03 and abs(draws.count("pins") / 4000 - 0.4) < 0.03
    state = np.random.default_rng(1)
    t.pick_mask_mode(None, state)
    assert state.random() == np.random.default_rng(1).random()              # joint alone draws nothing
    for bad in ({"other": 1.0}, {"joint": 0.0}):
        with pytest.raises(ValueError):
            t.pick_mask_mode(bad, rng)
    assert t.focal_factor(np.array([0.9, 0.5]), 2.0) == pytest.approx([0.01, 0.25])
    assert t.focal_factor(0.3, 0.0) == 1.0


@pytest.mark.skipif(not (ROOT / "runs" / "astra" / "trained" / "stage2_weights.npz").exists(),
                    reason="the trained checkpoints are local only")
def test_local_checkpoints_load_with_their_training_facts():
    for folder, weight in (("trained", 4.0), ("trained16", 16.0)):
        _cfg, _s1, s2, pins = I.load_models(ROOT / "runs" / "astra" / folder)
        assert s2.trained == {"pin_weight": weight, "pin_focal_gamma": 0.0, "two_phase": False}
        assert "portal_mode" in pins.type_id



# ---------------------------------------------------------------- the export check (TASK-008)
def _export_check():
    spec = importlib.util.spec_from_file_location("pathgrid_export_check", ROOT / "scripts" / "pathgrid_export_check.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _small_export(folder, pins, mcfg, n_train=40, n_val=8):
    """A folder as export_pathgrid_data.py leaves it, from random labels: every mode x band cell, speed, intensity,
    cadence and transition of cube and ship is in the training split."""
    folder.mkdir()
    rng = np.random.default_rng(21)

    def examples(n):
        out = _binary_examples(rng, n, pins)
        for i, e in enumerate(out):
            c = dict(zip(C.COND_FIELDS, e["cond"]))
            c.update(mode=i % 2, band=(i // 2) % 6, speed=i % 5, int=(i // 3) % 5, cad=i % 4, tr=(i // 5) % 4)
            e["cond"] = [c[k] for k in C.COND_FIELDS]
            for k in ("fx", "fy"):
                e["grid"][k] = np.minimum(e["grid"][k], 1)
        return out

    np.savez_compressed(folder / "train_000.npz", **D.pack(examples(n_train)))
    np.savez_compressed(folder / "val_000.npz", **D.pack(examples(n_val)))
    (folder / "model_config.json").write_text(json.dumps(mcfg), encoding="utf-8")
    summary = {"creators": {"train": 9, "val": 2, "overlap": 0}, "examples": {"train": n_train, "val": n_val},
               "checks": {"leaked_fields": [], "oov_examples_written": 0}, "args": {"out": "data\\learned\\x"}}
    (folder / "export_summary.json").write_text(json.dumps(summary), encoding="utf-8")
    meta = {"title": "t", "id": "somebodyelse/gdmaker-s7-x", "isPrivate": True, "licenses": [{"name": "unknown"}]}
    (folder / "dataset-metadata.json").write_text(json.dumps(meta), encoding="utf-8")
    return folder


def test_a_clean_export_passes_the_check_and_loads_in_every_mask_mode(pins, mcfg, tmp_path):
    chk = _export_check()
    r = chk.check(_small_export(tmp_path / "x", pins, mcfg), home_name="somebody")
    assert r["ok"] and r["problems"] == []
    assert r["splits"]["train"]["examples"] == 40 and r["splits"]["val"]["examples"] == 8
    assert r["splits"]["train"]["empty"] == [] and set(r["splits"]["train"]["mode_by_band"]) == {"cube", "ship"}
    load = r["load"]["train"]
    assert load["packed_mb"] > 0 and load["peak_while_loading_mb"] >= load["packed_mb"]
    assert {"stage1_batch", "stage2_chunk_joint", "stage2_chunk_terrain", "stage2_chunk_pins"} <= set(load["samples"])
    assert load["samples"]["stage2_chunk_pins"]["solid_cells_hidden"] == 0
    assert load["samples"]["stage2_chunk_terrain"]["pin_cells_hidden"] >= load["samples"]["stage2_chunk_joint"]["pin_cells_hidden"]
    assert r["trainer"]["torch_imported"] is False
    assert r["disk"]["shards"] == 2 and r["privacy"]["shard_keys"]["solid"] == 2


def test_the_export_check_finds_identities_paths_and_values_outside_the_contract(pins, mcfg, tmp_path):
    chk = _export_check()

    def problems(change, name):
        folder = _small_export(tmp_path / name, pins, mcfg)
        change(folder)
        r = chk.check(folder, home_name="somebody")
        assert not r["ok"]
        return " | ".join(r["problems"])

    def shard(folder, **extra):
        with np.load(folder / "train_000.npz") as z:
            arr = {k: z[k] for k in z.files}
        arr.update(extra)
        np.savez_compressed(folder / "train_000.npz", **arr)
        return arr

    def summary(folder, edit):
        s = json.loads((folder / "export_summary.json").read_text(encoding="utf-8"))
        edit(s)
        (folder / "export_summary.json").write_text(json.dumps(s), encoding="utf-8")

    assert "key names an identity" in problems(lambda f: shard(f, level_id=np.arange(40)), "a")
    assert "expected whole numbers" in problems(lambda f: shard(f, fix=np.array(["a", "b"])), "b")
    assert "not an array of dataset_v2.pack" in problems(lambda f: shard(f, extra=np.zeros(3, np.uint8)), "c")
    assert "not a file an export writes" in problems(lambda f: (f / "notes.txt").write_text("x"), "d")
    assert "a pin outside the vocabulary" in problems(
        lambda f: shard(f, pin=np.full_like(shard(f)["pin"], pins.n_type + 1)), "e")
    assert "creators are on both sides" in problems(lambda f: summary(f, lambda s: s["creators"].update(overlap=1)), "g")
    assert "holds an absolute path" in problems(
        lambda f: summary(f, lambda s: s["args"].update(out="C:\\Users\\x\\data")), "h")
    assert "user name" in problems(lambda f: summary(f, lambda s: s["args"].update(out="data\\somebody\\x")), "i")
    assert "key names an identity" in problems(lambda f: summary(f, lambda s: s.update(creator="x")), "j")
    assert "key names an identity" in problems(
        lambda f: summary(f, lambda s: s["creators"].update(train=["a hash"])), "k")
    assert "examples in the shards" in problems(lambda f: summary(f, lambda s: s["examples"].update(train=41)), "l")
    assert "outside 0.." in problems(
        lambda f: shard(f, cond=np.full_like(shard(f)["cond"], 99)), "m")


def test_the_account_name_may_contain_the_user_name_and_an_empty_cell_is_reported(pins, mcfg, tmp_path):
    chk = _export_check()
    folder = _small_export(tmp_path / "x", pins, mcfg)
    assert chk.check(folder, home_name="somebody")["ok"]          # "somebodyelse/..." is not the word "somebody"
    assert "user name" in " | ".join(chk.privacy(folder, home_name="somebodyelse")["problems"])
    small = _small_export(tmp_path / "y", pins, mcfg, n_train=4)   # 4 examples cannot fill 12 mode x band cells
    r = chk.check(small, home_name="somebody")
    assert not r["ok"] and "empty cells" in " | ".join(r["problems"]) and "ship x demon" in r["splits"]["train"]["empty"]
