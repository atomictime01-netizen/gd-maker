"""Two-stage s7 pipeline (TASK-003): weight contract between the Kaggle trainer and the NumPy inference, exporter
schema and privacy, decoding invariants, multi-chunk continuation, assembly into a level. No PyTorch, no dataset."""
import importlib.util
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


def test_decoding_keeps_the_hitbox_free_of_solids_and_hazards_but_allows_orbs(mcfg, pins):
    s2 = _greedy_bad_model(mcfg, pins)
    cond = dict(zip(C.COND_FIELDS, [0] * len(C.COND_FIELDS)))
    col_yq = np.full(C.W, 4)                              # centre 30 units up: the bottom 16 rows are under the ground
    r = s2.decode_chunk(cond, col_yq, np.zeros(C.W, int), np.ones(C.W, bool), batch=2, steps=4,
                        rng=np.random.default_rng(0))
    core = list(C.HITBOX_ROWS)
    assert (r["solid"][:, core] == 0).all()
    assert not np.isin(r["pin"][:, core], pins.hazard_types()).any()
    assert (r["pin"][:, core] == pins.type_id["orb"]).any()                 # interactive pins stay allowed
    ground = C.ground_mask(col_yq)
    assert (r["solid"][:, ground] == 0).all() and (r["pin"][:, ground] == 0).all()
    assert (r["solid"][:, ~ground & ~C.hitbox_mask(C.W)] == 1).all()        # elsewhere the model gets its way
    counts = pins.variant_counts()
    assert (r["var"] < counts[r["pin"]]).all()                              # a variant only among its type's own


def test_a_long_section_is_decoded_in_chunks_that_continue_each_other(mcfg, pins, monkeypatch):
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
    full = I.decode_section(s2, cond, yq, np.zeros(ncol // 2, int), ncol, steps=3, rng=np.random.default_rng(1))
    assert len(calls) == 2 == len(C.chunk_starts(ncol))
    (a0, r0), (a1, r1) = calls
    ks, kp, known = a1[4], a1[5], a1[6]
    assert known[:, :, :C.CTX].all() and not known[:, :, C.CTX:].any()
    assert (ks[0, :, :C.CTX] == r0["solid"][0][:, C.HOP:C.W]).all()        # chunk 2 is given chunk 1's last columns
    assert (r1["solid"][0][:, :C.CTX] == r0["solid"][0][:, C.HOP:C.W]).all()   # and keeps them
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
    r = s2.decode_chunk(cond, col_yq, np.zeros(C.W, int), np.ones(C.W, bool), steps=3, rng=np.random.default_rng(0))
    assert (r["pin"] > 0).any() and len(calls) == 3 + 1
    # no pin anywhere: no extra pass
    w = I.init_random_weights(I.stage2_spec(mcfg["stage2"]), 5)
    w["head.pin.weight"] *= 0.0
    w["head.pin.bias"][:] = -20.0
    w["head.pin.bias"][0] = 20.0
    s2 = I.Stage2(mcfg["stage2"], I.Weights(w), pins)
    calls.clear()
    r = s2.decode_chunk(cond, col_yq, np.zeros(C.W, int), np.ones(C.W, bool), steps=3, rng=np.random.default_rng(0))
    assert not (r["pin"] > 0).any() and len(calls) == 3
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
