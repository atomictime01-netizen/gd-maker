"""The small structure-word model and its baseline (TASK-016; gdmaker/learned/cube_struct_lm.py)."""
import re
import sys
from collections import Counter
from pathlib import Path

import numpy as np
import pytest

from gdmaker.learned import cube_struct_lm as M

ROOT = Path(__file__).resolve().parents[1]
HEAD = "START BAND:easy SPEED:1x MINI:0 FLIP:0 FIX:00 PHASE:30 SPAWN B0 R30 LENGTH B20 R0".split()
FLOOR = "S:platform L DX1 GROUND W B4 R0 H B1 R0".split()
STONE = "S:stone L DX6 TOP Y3 W B1 R0 H B1 R0".split()
SPIKE = "O:hazard:6x12 DX2 Y0".split()


def sentence(*phrases):
    return HEAD + [w for p in phrases for w in p] + ["END"]


def toy(n=12, seed=0):
    rng = np.random.default_rng(seed)
    texts = [sentence(*[(FLOOR, STONE, SPIKE)[k] for k in rng.integers(0, 3, rng.integers(2, 7))]) for _ in range(n)]
    v = M.Vocab.build(texts, min_count=1)
    rows = [M.Example((i, 0), M.BANDS[i % 3], M.LEVELS[i % 2], f"c{i % 5}", t, v) for i, t in enumerate(texts)]
    return texts, v, rows


# ---------------------------------------------------------------- what goes in
def test_the_walk_reads_geometry_from_earlier_words_only():
    w = M.Walk()
    for t in HEAD + FLOOR:
        w.push(t)
    assert (w.length, w.cell, w.rights, w.top) == (600.0, 1, [150.0], 30.0)
    for t in "S:ledge ABUT1 TOP Y3 W B2 R0 H B1 R0".split():
        w.push(t)
    assert w.rights[-1] == 210.0 and w.top == 90.0 and w.x == 150.0
    full = M.features(sentence(FLOOR, STONE, SPIKE))
    for cut in (14, 20, 30):                                   # what comes later changes nothing before it
        assert (M.features(sentence(FLOOR, STONE, SPIKE)[:cut]) == full[:cut]).all()


def test_the_walk_never_fails_on_nonsense():
    w = M.Walk()
    for t in ["ABUT9", "DXx", "R", "B", "H", "R5", M.UNK, "Y+", "TOP", "S:", "END", "X+q"]:
        w.push(t)
        assert all(0 <= v < n for v, n in zip(w.feature(), (w.N_LEFT, w.N_TOP, w.N_GAP)))


def test_changing_a_later_word_does_not_change_an_earlier_prediction():
    _t, v, rows = toy()
    cfg = M.config(len(v), d=16, layers=2, heads=2, ff=24)
    p, e = M.init(cfg, 1), rows[0]
    a = e.ids[None].copy()
    b = a.copy()
    b[0, 25:] = 1
    f = e.feats[None, :, :3].astype(np.int32)
    ha, hb = (M.forward(p, cfg, x, f, np.array([0])) for x in (a, b))
    assert np.allclose(ha[0, :25], hb[0, :25], atol=1e-6) and not np.allclose(ha[0, 25:], hb[0, 25:])


# ---------------------------------------------------------------- the gradient
@pytest.mark.parametrize("use_walk", [True, False])
def test_gradients_match_finite_differences(use_walk):
    _t, v, rows = toy(4)
    cfg = M.config(len(v), d=12, layers=2, heads=2, ff=16, use_walk=use_walk)
    p = M.init(cfg, 3, np.float64)
    for k in p:
        p[k] = p[k] * (8 if p[k].ndim == 2 else 1)             # away from the flat start
    batch = M.collate([M.piece(e, 0, len(e.ids) - 1, 0) for e in rows])
    _l, g = M.loss_and_grads(p, cfg, batch)
    rng = np.random.default_rng(0)
    for k in p:
        some = [np.unravel_index(i, p[k].shape) for i in rng.choice(p[k].size, min(6, p[k].size), replace=False)]
        some.append(np.unravel_index(np.abs(g[k]).argmax(), p[k].shape))
        for at in some:
            keep, eps = p[k][at], 1e-5
            p[k][at] = keep + eps
            up = M.loss_and_grads(p, cfg, batch)[0]
            p[k][at] = keep - eps
            down = M.loss_and_grads(p, cfg, batch)[0]
            p[k][at] = keep
            assert (up - down) / (2 * eps) == pytest.approx(g[k][at], rel=1e-4, abs=1e-8), (k, at)


def test_dropout_gradients_match_finite_differences():
    _t, v, rows = toy(3)
    cfg = M.config(len(v), d=8, layers=1, heads=2, ff=12)
    p = M.init(cfg, 3, np.float64)
    batch = M.collate([M.piece(e, 0, len(e.ids) - 1, 0) for e in rows])

    def f():
        return M.loss_and_grads(p, cfg, batch, 0.3, np.random.default_rng(5))
    g = f()[1]
    for k in ("emb", "0.qkv", "0.w1", "left"):
        at = np.unravel_index(np.abs(g[k]).argmax(), p[k].shape)
        p[k][at] += 1e-5
        up = f()[0]
        p[k][at] -= 2e-5
        down = f()[0]
        p[k][at] += 1e-5
        assert (up - down) / 2e-5 == pytest.approx(g[k][at], rel=1e-4)


def test_the_model_learns_and_training_repeats_exactly():
    _t, v, rows = toy(30)

    def train():
        cfg = M.config(len(v), d=16, layers=1, heads=2, ff=32)
        p, rng = M.init(cfg, 0), np.random.default_rng(0)
        opt, losses = M.Adam(p), []
        for _ in range(40):
            for b in M.train_batches(rows, rng, 99, 1000):
                loss, g = M.loss_and_grads(p, cfg, b, 0.1, rng)
                opt.step(p, g, 5e-3)
                losses.append(loss)
        return p, losses
    (p, a), (q, b) = train(), train()
    assert a == b and all((p[k] == q[k]).all() for k in p)
    assert np.mean(a[-3:]) < 0.5 * a[0]


# ---------------------------------------------------------------- reading word by word = reading at once
def test_the_cache_gives_the_same_probabilities():
    _t, v, rows = toy()
    cfg = M.config(len(v), d=16, layers=2, heads=2, ff=24)
    p, e = M.init(cfg, 1), rows[1]
    lp = M.score(p, cfg, [e])[0][0]
    next_probs, walk, words = M.lm_writer(p, cfg, v, e.cond), M.Walk(), v.decode(e.ids)
    for w in words[:M.HEADER]:
        walk.push(w)
    got = []
    for i in range(M.HEADER, len(words)):
        got.append(np.log(next_probs(words[:i], walk)[e.ids[i]]))
        walk.push(words[i])
    assert np.allclose(got, lp, atol=1e-4)


def test_long_sections_are_scored_once_per_word(monkeypatch):
    monkeypatch.setattr(M, "WINDOW", 20)
    _t, v, rows = toy()
    cfg = M.config(len(v), d=8, layers=1, heads=2, ff=8)
    for e, s in zip(rows, M.score(M.init(cfg, 0), cfg, rows)):
        assert s.shape == (2, len(e.ids) - M.HEADER)


# ---------------------------------------------------------------- the baseline
def test_the_baseline_is_a_distribution_and_repeats_exactly():
    _t, v, rows = toy(20)
    a, b = (M.NGram(5, 0.7, 2).fit(rows, len(v)) for _ in range(2))
    e = rows[3]
    pa = a.probs(e)
    assert (pa == b.probs(e)).all() and (pa > 0).all()
    near = np.r_[0, e.feats[:-1, 3]]
    for i in (M.HEADER, M.HEADER + 5, len(e.ids) - 1):
        q = a.next(e.ids[:i], e.cond, int(near[i]))
        assert q.sum() == pytest.approx(1.0) and q[e.ids[i]] == pytest.approx(pa[i])


def test_the_baseline_survives_unknown_words_and_contexts():
    texts, v, rows = toy(10)
    ng = M.NGram(6, 0.7, 2).fit(rows, len(v))
    e = M.Example((9, 9), "hard", "high", "x", HEAD + ["S:never", "DX99", "TOP"] + ["END"], v)
    assert list(e.ids[M.HEADER:M.HEADER + 2]) == [0, 0]
    p = ng.probs(e)
    assert np.isfinite(np.log(p)).all() and (p <= 1).all()


def test_the_baseline_prefers_what_it_has_seen():
    _t, v, rows = toy(30)
    ng = M.NGram(5, 0.7, 2).fit(rows, len(v))
    words = HEAD + FLOOR[:3]
    assert v.words[int(np.argmax(ng.next(v.encode(words), 0, 0)))] == "GROUND"


# ---------------------------------------------------------------- who is trained on
def fake_rows():
    rng, out = np.random.default_rng(0), []
    for i in range(600):
        split = "val" if i % 10 == 0 else "train"
        out.append({"key": (i, 0), "band": ("easy", "normal", "hard", "hard", "hard")[i % 5], "split": split, "standard": i % 7 != 0,
                    "creator": f"{split}{int(rng.integers(40))}", "n": None if i == 11 else int(rng.integers(50, 1300))})
    return out


def test_no_quarantined_validation_or_long_row_is_trained_on():
    rows = fake_rows()
    by = {r["key"]: r for r in rows}
    quarantined = {r["key"] for r in rows if r["split"] == "train"} & {(i, 0) for i in range(0, 600, 13)}
    s = M.split_rows(rows, quarantined, {(1, 0): 5, (2, 0): 5}, 1100)
    used = set(s["fit"]) | set(s["dev"])
    assert used and not used & quarantined and not used & set(s["val"]) and not set(s["fit"]) & set(s["dev"])
    assert all(by[k]["split"] == "train" and by[k]["standard"] and by[k]["n"] and by[k]["n"] <= 1100 for k in used)
    cr = [{by[k]["creator"] for k in s[g]} for g in ("fit", "dev", "val")]
    assert not cr[0] & cr[1] and not cr[0] & cr[2] and not cr[1] & cr[2]
    assert len(s["val"]) == sum(r["split"] == "val" and r["standard"] for r in rows)          # none given up
    assert len(used) + sum(s["dropped"].values()) + len(s["val"]) == sum(r["standard"] for r in rows)


def test_subsets_are_nested_with_the_same_mix():
    rows = [r for r in fake_rows() if r["split"] == "train"]
    q, h, f = (M.nested(rows, x) for x in (0.25, 0.5, 1.0))
    kq, kh, kf = ({r["key"] for r in x} for x in (q, h, f))
    assert kq < kh < kf and len(kf) == len(rows)
    mix = [{b: sum(r["band"] == b for r in x) / len(x) for b in M.BANDS} for x in (q, h, f)]
    assert all(abs(m[b] - mix[2][b]) < 0.01 for m in mix for b in M.BANDS)


def test_an_epoch_is_balanced_and_capped():
    rows = [dict(r, creator="busy" if r["key"][0] % 3 == 0 else r["creator"]) for r in fake_rows()]
    for seed in range(3):
        got = M.epoch_rows(rows, np.random.default_rng(seed), 4)
        bands = Counter(r["band"] for r in got)
        assert len(set(bands.values())) == 1 and set(bands) == set(M.BANDS)
        assert max(Counter((r["band"], r["creator"]) for r in got).values()) <= 4
        assert len({r["key"] for r in got}) == len(got)


# ---------------------------------------------------------------- sampling
def test_sampling_repeats_and_adds_nothing():
    _t, v, rows = toy(30)
    ng = M.NGram(5, 0.7, 2).fit(rows, len(v))

    def one(seed, n=200):
        return M.write(M.ngram_writer(ng, v, 0), HEAD, v, np.random.default_rng(seed), 1.0, 1.0, n)
    a = one(1)
    assert a == one(1) and a["tokens"][:M.HEADER] == HEAD
    assert a["given"] + a["sampled"] == len(a["tokens"]) and a["supplied_by_code"] == 0
    cut = one(1, M.HEADER + 3)
    assert not cut["ended"] and cut["tokens"] == a["tokens"][:M.HEADER + 3]                  # no END is added


def test_choose_respects_top_p_and_forbids_nothing():
    p = np.array([0.5, 0.3, 0.15, 0.05])
    rng = np.random.default_rng(0)
    assert {M.choose(p, rng, 1.0, 1.0) for _ in range(400)} == {0, 1, 2, 3}
    assert {M.choose(p, rng, 1.0, 0.75) for _ in range(400)} == {0, 1}


def test_the_strange_history_control_keeps_the_current_structure():
    texts, v, rows = toy(8)
    cfg = M.config(len(v), d=8, layers=1, heads=2, ff=8)
    p = M.init(cfg, 0)
    out = M.write(M.strange_history_writer(p, cfg, v, 0, texts, np.random.default_rng(1)), HEAD, v,
                  np.random.default_rng(2), 1.0, 1.0, 80)
    assert out["sampled"] > 0
    assert M.phrases(sentence(FLOOR, SPIKE)) == [FLOOR, SPIKE, ["END"]]


# ---------------------------------------------------------------- copies
def test_a_copy_is_found_and_a_new_section_is_not():
    a, b = sentence(FLOOR, SPIKE, STONE, SPIKE, FLOOR), sentence(STONE, STONE, FLOOR)
    v = M.Vocab.build([a, b], min_count=1)
    lib = M.Library([("a", a), ("b", b)], v)
    same = lib.compare(a)
    assert same["nearest"] == "a" and same["jaccard"] == 1.0 and same["longest_run"] == len(a) - M.HEADER
    assert same["longest_run_from"] == "a" and same["inside_runs_of_20"] == 1.0
    new = lib.compare(HEAD + "S:pillar RT DX3 GROUND W B1 R0 H B2 R0 END".split())
    assert new["jaccard"] == 0.0 and new["longest_run"] < 8
    joined = lib.compare(HEAD + a[-6:] + b[M.HEADER:M.HEADER + 6])        # a run never crosses from one section to the next
    assert joined["longest_run"] < 12


# ---------------------------------------------------------------- raw yield
def test_failures_stay_in_the_denominator():
    sys.path.insert(0, str(ROOT / "scripts"))
    import cube_struct_lm_eval as L
    import cube_struct_lm_report as P
    row = {"arm": "lm_100", "n": 0, "band": "easy", "level": "low", "supplied_by_code": 0}
    endless = L.judge({**row, "tokens": HEAD + FLOOR, "ended": False}, {})
    broken = L.judge({**row, "n": 1, "tokens": HEAD + ["GROUND", "END"], "ended": True}, {})
    assert endless["failed"].startswith("no END") and broken["failed"].startswith("unreadable")
    content = {"structures": 2, "solids": {"platform": 1}, "beds": 0, "hazards": 1, "pads": 0, "orbs": 0, "portals": 0,
               "objects": 1, "checked_objects": 1, "solids_past_the_end": 0}
    stuck = {**broken, "n": 2, "valid": True, "content": content, "search": "timeout", "failed": "search: timeout"}
    fine = {**stuck, "n": 3, "search": "verified", "playable": True, "active": True, "taps": True, "exit_mode": "cube",
            "windows_ms": [100.0, 50.0], "tightest_ms": 50.0, "landing_blocks": [None, 3.0], "pads_orbs_used": 0,
            "ceiling_share": 0.0, "floors": {"heights": 2, "span_blocks": 1.0}}
    fine.pop("failed")
    flat = {**fine, "n": 4, "active": False, "windows_ms": [], "tightest_ms": None}             # plays, asks for nothing
    y = P.yields([endless, broken, stuck, fine, flat])
    assert [y[k] for k in ("asked_for", "readable", "playable", "active", "good")] == [5, 3, 2, 1, 1]
    assert y["tightest_window_17_ticks_or_more"] == 0 and y["required_presses_17_ticks_or_more"] == 1
    assert sum(y["failed"].values()) == 3


def test_no_torch_no_network():
    for f in ("gdmaker/learned/cube_struct_lm.py", "scripts/cube_struct_lm_eval.py", "scripts/cube_struct_lm_report.py"):
        src = (ROOT / f).read_text(encoding="utf-8")
        assert not re.search(r"^\s*(import|from)\s+(torch|onnxruntime|requests|urllib|socket|kaggle|huggingface_hub)\b", src, re.M)
