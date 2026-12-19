"""The readability numbers, the proxy data, the frozen ranker and the matched choice (TASK-012).

Everything here is drawn in the test or by the scripts' own grammars. No outside pair set is read."""
from __future__ import annotations

import ast
import json
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import s7_readability_compare as CMP  # noqa: E402
import s7_readability_data as DATA  # noqa: E402
import s7_readability_ranker as RR  # noqa: E402
from gdmaker.learned import readability as R  # noqa: E402

B = 30.0
NEW = ["gdmaker/learned/readability.py", "scripts/s7_readability_data.py", "scripts/s7_readability_ranker.py",
       "scripts/s7_readability_compare.py"]


def case(solids=(), hazards=(), mode="cube", route=None, pins=(), blocks=30):
    return {"id": "t", "mode": mode, "speed": "1x", "x0": 0, "x1": blocks * B, "route": route, "pins": list(pins),
            "solids": [[v * B for v in s] for s in solids], "hazards": [[v * B for v in s] for s in hazards]}


STAIRS = [(3, 0, 9, 1), (9, 0, 15, 2), (18, 1, 25, 2)]
SPIKES = [(13, 2, 14, 3), (21, 2, 22, 3), (22, 2, 23, 3)]


# ---------------------------------------------------------------- the numbers
def test_clean_cube_layout():
    f = R.features(case(STAIRS, SPIKES))
    assert tuple(f) == R.FEATURE_NAMES
    assert f["big_piece_share"] == 1 and f["top_run_3b_share"] == 1 and f["speck_share"] == 0
    assert f["slivers_per_10"] == 0 and f["thin_stack_share"] == 0 and f["notches_per_10"] == 0
    assert f["hazard_grounded_share"] == 1 and f["hazard_near_sliver_share"] == 0 and f["hazard_gap_unclear_share"] == 0
    assert f["land_2b_share"] == f["land_3b_share"] == 1 and f["levels"] == 2 and f["flat"] == 0
    assert f["pins_per_10"] == 1 and f["solid_per_10"] == pytest.approx((6 + 12 + 7) / 3)


def test_damage_moves_the_matching_numbers():
    clean = R.features(case(STAIRS, SPIKES))
    notched = R.features(case([(3, 0, 5, 1), (5, 0, 5.5, .5), (5.5, 0, 9, 1), *STAIRS[1:]], SPIKES))
    assert notched["notches_per_10"] > 0 and notched["top_run_3b_share"] < 1
    bits = R.features(case([*STAIRS, (12.5, 3.5, 13.2, 3.75), (16, 2, 16.3, 3)], SPIKES))
    assert bits["speck_share"] > 0 and bits["slivers_per_10"] > clean["slivers_per_10"]
    assert bits["hazard_near_sliver_share"] > 0 and bits["hazard_sliver_clear_min"] < 4
    crowded = R.features(case(STAIRS, [*SPIKES, (11.4, 2, 12.4, 3)]))
    assert crowded["hazard_gap_unclear_share"] > 0
    in_the_air = R.features(case(STAIRS, [*SPIKES, (27, 3, 28, 4)]))
    assert in_the_air["hazard_grounded_share"] == pytest.approx(3 / 4)


def test_clean_doubles_and_ground_spikes_are_not_crowded():
    f = R.features(case([], [(5, 0, 6, 1), (6, 0, 7, 1), (15, 0, 16, 1)]))
    assert f["hazard_gap_unclear_share"] == 0 and f["hazard_grounded_share"] == 1


def test_landing_room_along_a_route():
    """The player steps from the floor onto a platform 3 blocks long with a spike on its last block."""
    route = [[30, 15, 1], [60, 15, 1], [90, 60, 0], [135, 45, 1], [165, 45, 1]]
    f = R.features(case([(4, 0, 7, 1)], [(6, 1, 7, 2)], route=route))
    assert f["route_land_min"] == pytest.approx(3) and f["route_ahead_min"] == pytest.approx((180 - 135) / 30)


def test_ship_frame_and_lumps():
    route = [[x, 150, 0] for x in range(0, 900, 5)]
    tunnel = R.features(case([(0, 0, 30, 3), (0, 7, 30, 10)], mode="ship", route=route))
    assert tunnel["ship_framed_share"] == 1 and tunnel["ship_frame_run"] == 1 and tunnel["is_ship"] == 1
    half = R.features(case([(0, 0, 30, 3), (0, 7, 15, 10)], mode="ship", route=route))
    assert half["ship_framed_share"] == pytest.approx(.5) and half["flat"] == 0
    guessed = R.features(case([(0, 0, 30, 3), (0, 7, 30, 10)], mode="ship"))
    assert guessed["ship_framed_share"] == 1
    assert R.features(case(STAIRS))["ship_framed_share"] == 0


@pytest.mark.parametrize("mode", ["cube", "ship"])
def test_nothing_built_is_flat(mode):
    for solids in ([], [(0, 0, 30, 1)], *([[(0, 0, 30, 1), (0, 9, 30, 10)]] if mode == "ship" else [])):
        c = case(solids, mode=mode)
        assert R.features(c)["flat"] == 1
        x, good = R.vector(c), R.vector(case([(0, 0, 10, 2), (10, 0, 30, 3), (0, 7, 30, 10)] if mode == "ship" else STAIRS,
                                             SPIKES, mode=mode))
        for rule in R.RULES.values():
            assert rule(x)[0] < rule(good)[0]


def test_floor_spikes_alone_are_not_flat_and_beat_their_slivered_copy():
    """HAG-27, blocker 1: no solid but spikes was called flat, so adding slivers raised both rules."""
    spikes = [(5, 0, 6, 1), (13, 0, 14, 1), (23, 0, 24, 1)]
    clean = case([], spikes)
    bits = case([(4, 2, 4.5, 2.25), (10, 2.5, 10.5, 2.75), (12.7, 1.75, 13.2, 2), (20, 3, 20.5, 3.25)], spikes)
    assert R.features(clean)["flat"] == R.features(bits)["flat"] == 0
    for rule in R.RULES.values():
        assert rule(R.vector(clean))[0] > rule(R.vector(bits))[0]
        assert rule(R.vector(clean))[0] > rule(R.vector(case()))[0]


def test_separated_platforms_of_one_height_are_not_flat():
    assert R.features(case([(0, 0, 5, 1), (8, 0, 13, 1), (17, 0, 30, 1)]))["flat"] == 0
    assert R.features(case([(4, 0, 26, 1)]))["flat"] == 1                  # one slab, shorter than the stretch
    assert R.features(case([(0, 0, 10, 1), (10, 0, 30, 1)]))["flat"] == 1  # one slab in two boxes


def test_a_trace_is_level_units_and_never_moved():
    """HAG-27, blocker 2: a ship trace that began at 105 was taken for a world height and moved into the floor."""
    lay = {"rects": [[0, 0, 900, 60], [0, 150, 900, 180]], "objects": [], "spawn_y": 105.0, "length": 900.0}
    got = [R.case_from_layout(lay, "ship", "1x", [[0, y], [450, y], [899, y]]) for y in (105.0, 107.0)]
    assert got[0]["route"][0][1] == 105.0
    assert (R.vector(got[0]) == R.vector(got[1])).all() and R.features(got[0])["ship_framed_share"] == 1


def test_a_flight_line_inside_the_floor_has_no_roof():
    route = [[0, 15, 0], [899, 15, 0]]
    assert R.features(case([(0, 0, 30, 2)], mode="ship", route=route))["ship_framed_share"] == 0


def test_hazard_gaps_are_measured_at_one_height():
    """HAG-27, point 3: a roof hazard made a clean double spike unclear, or hid a real overlap."""
    double = [(5, 0, 6, 1), (6, 0, 7, 1)]
    assert R.features(case([], [*double, (4.8, 9, 6.8, 10)]))["hazard_gap_unclear_share"] == 0
    assert R.features(case([], [(5, 0, 6, 1), (5.2, 9, 6.2, 10), (5.4, 0, 6.4, 1)]))["hazard_gap_unclear_share"] == 1


def test_bad_cases_are_refused():
    for wrong in ({"mode": "wave"}, {"x1": 0}, {"solids": [[0, 0, 0, 30]]}, {"hazards": [[0, 0, float("nan"), 30]]}):
        with pytest.raises(ValueError):
            R.features({**case(STAIRS), **wrong})


def test_labels_are_4_connected_pieces():
    g = np.array([[1, 0, 1], [1, 1, 0], [0, 0, 1]], bool)
    lab, n = R.label(g)
    assert n == 3 and lab[0, 0] == lab[1, 1] != 0 and len({lab[0, 0], lab[0, 2], lab[2, 2]}) == 3


# ---------------------------------------------------------------- one geometry, two ways in
def layout_of(c: dict) -> dict:
    """The same geometry as a task layout: spikes as objects, the route as a trace."""
    objects = [[8, (h[0] + h[2]) / 2, (h[1] + h[3]) / 2, 0, 0, 0, []] for h in c["hazards"]]
    objects += [[36, x, y, 0, 0, 0, []] for x, y in c["pins"]]
    return {"rects": c["solids"], "objects": objects, "spawn_y": 105.0, "length": c["x1"]}


ROUTE = [[0, 15, 1], [20, 15, 1], [40, 15, 1], [60, 30, 0], [80, 55, 0], [100, 45, 1], [120, 45, 1], [240, 45, 1],
         [255, 80, 0], [280, 75, 1], [300, 75, 1]]


@pytest.mark.parametrize("mode", ["cube", "ship"])
def test_both_inputs_give_the_same_numbers(mode):
    c = case(STAIRS, SPIKES, mode=mode, route=ROUTE, pins=[(400, 120)])
    lay = layout_of(c)
    made = R.case_from_layout(lay, mode, "1x", ROUTE, "t")
    assert made["hazards"] == c["hazards"] and made["solids"] == c["solids"]        # drawn boxes, not hitboxes
    assert [r[2] for r in made["route"]] == [r[2] for r in ROUTE]                   # standing is kept
    assert (R.vector(made) == R.vector(c)).all()
    derived = R.case_from_layout(lay, mode, "1x", [r[:2] for r in ROUTE], "t")      # and found again when it is missing
    assert [r[2] for r in derived["route"]] == [r[2] for r in ROUTE]
    apex = R.case_from_layout(lay, mode, "1x", [[40, 15], [60, 70], [80, 70], [100, 45]], "t")      # no landing in the air
    assert [r[2] for r in apex["route"]] == [0, 0, 0, 0]
    assert (R.vector(derived) == R.vector(c)).all()
    assert (R.vector(R.case_from_layout(lay, mode, "1x")) == R.vector({**c, "route": None})).all()


def test_scaled_and_turned_hazards_keep_their_drawn_box():
    assert R.object_box(39, 100, 7) == [85, 0, 115, 14]
    assert R.object_box(39, 100, 15, 90) == [93, 0, 107, 30]
    assert R.object_box(8, 100, 15, 0, [["32", .5]]) == [92.5, 7.5, 107.5, 22.5]
    assert R.object_box(8, 100, 15, 0, [["128", 2], ["129", .5]]) == [70, 7.5, 130, 22.5]


def test_span_of_a_level():
    lay = {"solids": [[300, 0, 600, 60]], "spikes": [(8, 450, 60, False)], "pins": []}
    lev = DATA.level_of(lay, "1x")
    span = R.extract_span_layout(lev, 330, 630, "cube", "1x", [[340, 75, 1], [350, 75, 1], [700, 75, 1]])
    c = R.case_from_layout(span, "cube")
    assert c["x1"] == 300 and c["hazards"] == [[105, 60, 135, 90]] and [r[0] for r in c["route"]] == [10, 20]
    f = R.features(c)
    assert f["solid_per_10"] == pytest.approx(18) and f["hazard_grounded_share"] == 1
    assert len(lev.objects) == 21                                                  # the level is as it was


# ---------------------------------------------------------------- data, training, freezing
@pytest.fixture(scope="module")
def data():
    """Ship sources are drawn without the simulator, so 20 sources take seconds and fill every split."""
    return DATA.build(20, 5, families=("ship_steps",))[0]


@pytest.fixture(scope="module")
def frozen(data, tmp_path_factory):
    import gzip
    import hashlib
    out = tmp_path_factory.mktemp("ranker")
    (out / "data").mkdir()
    raw = gzip.compress(json.dumps(data).encode(), mtime=0)
    (out / "data" / "pairs.json.gz").write_bytes(raw)
    man = DATA.manifest(data, hashlib.sha256(raw).hexdigest())
    (out / "data" / "dataset_manifest.json").write_text(json.dumps(man), encoding="utf-8")
    grid, RR.MLP_GRID, steps, RR.MLP_STEPS = RR.MLP_GRID, [(16, 1e-2)], RR.MLP_STEPS, 60
    try:
        for name in ("one", "two"):
            assert RR.main(["train", "--data", str(out / "data"), "--out", str(out / name)]) == 0
        with pytest.raises(SystemExit, match="never overwritten"):
            RR.main(["train", "--data", str(out / "data"), "--out", str(out / "one")])
    finally:
        RR.MLP_GRID, RR.MLP_STEPS = grid, steps
    return out


def test_sources_are_split_before_any_copy(data):
    split = {}
    for r in data["rows"]:
        assert split.setdefault(r["source_id"], r["split"]) == r["split"] == DATA.split_of(*r["source_id"].split(":")[:1],
                                                                                           int(r["source_id"].split(":")[1]))
    assert {s: sum(v == s for v in split.values()) for s in DATA.SPLITS[:3]} == {"train": 14, "val": 3, "internal_test": 3}
    for p in data["pairs"]:
        assert data["rows"][p["a"]]["source_id"] == data["rows"][p["b"]]["source_id"] == p["source_id"]
    assert not any(DATA.manifest(data)["source_overlap"].values())
    broken = {**data, "rows": data["rows"] + [{**data["rows"][0], "split": "val"}]}
    with pytest.raises(AssertionError, match="two splits"):
        DATA.manifest(broken)
    assert DATA.split_of("halfstep", 0) == DATA.split_of("ship_islands", 7) == "held_out_family"


def test_every_pair_is_a_marked_proxy_in_balanced_order(data):
    assert {p["label_kind"] for p in data["pairs"]} == {"synthetic_proxy"}
    with pytest.raises(AssertionError, match="proxy"):
        DATA.manifest({**data, "pairs": [{**data["pairs"][0], "label_kind": "human"}]})
    share = np.mean([p["preferred"] == "a" for p in data["pairs"]])
    assert abs(share - .5) < .01
    assert {p["category"] for p in data["pairs"]} == set(DATA.CATEGORIES)


def test_the_cube_sources_replay_the_same_presses():
    rng = np.random.default_rng(3)
    lay = DATA.cube_source(rng, "ground")
    sol = DATA.solve(lay, "1x")
    assert sol is not None and DATA.same_play(lay, "1x", *sol) is not None
    wall = {**lay, "solids": lay["solids"] + [[500, 0, 530, 300]]}
    assert DATA.same_play(wall, "1x", *sol) is None


def test_noisy_mass_is_not_less_solid_than_the_clean_layout(data):
    by = {r["case"]["id"]: r["case"] for r in data["rows"]}
    area = lambda c: sum((s[2] - s[0]) * (s[3] - s[1]) for s in c["solids"])
    heavy = [area(by[i]) >= area(by[i.split("/")[0] + "/clean"]) for i in by if "/noise_mass" in i]
    assert len(heavy) >= 30 and np.mean(heavy) > .9


def test_same_seed_same_bytes(data, frozen):
    for f in ("weights.npz", "scaler.npz", "model_config.json", "manifest.json"):
        assert (frozen / "one" / f).read_bytes() == (frozen / "two" / f).read_bytes()
    again = DATA.build(20, 5, families=("ship_steps",))[0]
    assert json.dumps(again) == json.dumps(data)


def test_scaler_sees_train_rows_only(data):
    _w, scaler, _c = RR.train_model({**data, "rows": [r if r["split"] == "train" else {**r, "x": [1e6] * len(r["x"])}
                                                      for r in data["rows"]]}, 0)
    assert np.abs(scaler["mean"]).max() < 100


def test_rules_and_ranker_put_empty_and_flat_last(data, frozen):
    f = RR.load_frozen(frozen / "one")
    res = RR.report_split(data, "internal_test", f)["with_route"]
    for s in RR.SCORERS:
        assert res[s]["by_category"]["anti_empty_flat"]["accuracy"] == 1, s
    assert res["ranker"]["by_category"]["deliberate_variation"]["accuracy"] >= .9


def test_a_changed_weight_file_is_refused(frozen, tmp_path):
    import shutil
    shutil.copytree(frozen / "one", tmp_path / "w")
    p = tmp_path / "w" / "weights.npz"
    p.write_bytes(p.read_bytes()[:-1] + b"x")
    with pytest.raises(SystemExit, match="not the frozen file"):
        RR.load_frozen(tmp_path / "w")


def test_eval_pairs_and_score_cases_agree_and_write_nothing_else(frozen, tmp_path):
    good, bad = case(STAIRS, SPIKES, route=ROUTE), case([], [], route=None)
    common = {"mode": "cube", "speed": "1x", "label_kind": "smoke", "notes": ""}
    pairs = [{"pair_id": "p1", "category": "anti_empty_flat", "preferred": "a", "a": layout_of(good), "b": layout_of(bad),
              "trace_xy_a": [r[:2] for r in ROUTE], "trace_xy_b": None, **common},
             {"pair_id": "p2", "category": "same", "preferred": "b", "a": layout_of(good), "b": layout_of(good),
              "trace_xy_a": None, "trace_xy_b": None, **common},
             {"pair_id": "p3", "category": "open", "preferred": None, "a": layout_of(bad), "b": layout_of(good),
              "trace_xy_a": None, "trace_xy_b": [r[:2] for r in ROUTE], **common}]
    jsonl, cases = tmp_path / "pairs.jsonl", tmp_path / "cases.json"
    jsonl.write_text("\n".join(map(json.dumps, pairs)) + "\n", encoding="utf-8")
    cases.write_text(json.dumps({"schema": R.CASES_SCHEMA, "cases": [{**good, "id": "g"}, {**bad, "id": "b"}]}), encoding="utf-8")
    before = {p: p.read_bytes() for p in (frozen / "one").iterdir()}
    w = ["--weights", str(frozen / "one")]
    assert RR.main(["eval-pairs", *w, "--pairs", str(jsonl), "--out", str(tmp_path / "e.json")]) == 0
    assert RR.main(["score-cases", *w, "--cases", str(cases), "--out", str(tmp_path / "s.json")]) == 0
    assert before == {p: p.read_bytes() for p in (frozen / "one").iterdir()}
    e, s = (json.loads((tmp_path / n).read_text(encoding="utf-8")) for n in ("e.json", "s.json"))
    assert e["weights_sha256"] == s["weights_sha256"] == RR.sha(frozen / "one" / "weights.npz")
    assert e["unlabeled"] == 1 and [p["pair_id"] for p in e["pairs"]] == ["p1", "p2", "p3"]
    raw = {c["id"]: c["scores"] for c in s["cases"]}
    for k in RR.SCORERS:
        assert e["all"][k]["pairs"] == 2 and e["all"][k]["accuracy"] == .5 and e["all"][k]["tie_rate"] == .5
        assert e["pairs"][0][k]["a"] == raw["g"][k] and e["pairs"][0][k]["b"] == raw["b"][k]
        assert e["pairs"][1][k]["choice"] == "tie" and e["pairs"][2][k]["choice"] == "b"
    with pytest.raises(SystemExit, match="nothing is overwritten"):
        RR.main(["eval-pairs", *w, "--pairs", str(jsonl), "--out", str(tmp_path / "e.json")])
    jsonl.write_text(json.dumps({k: v for k, v in pairs[0].items() if k != "b"}), encoding="utf-8")
    with pytest.raises(SystemExit, match="missing"):
        RR.main(["eval-pairs", *w, "--pairs", str(jsonl), "--out", str(tmp_path / "e2.json")])


# ---------------------------------------------------------------- the matched choice
def row(score, fair=True, active=True, gap=0.0, window=100.0, passed=True, target=8.0):
    return {"pass": passed, "fair": fair, "active": active, "pace_gap": gap, "pace_target": target, "min_window_ms": window,
            "scores": {k: score for k in RR.SCORERS}}


def test_readability_never_overrides_a_constraint():
    rows = [row(0.1, gap=1.0), row(9, fair=False), row(9, active=False), row(9, passed=False, fair=False), row(0.5, gap=3.0),
            row(8, gap=3.5)]
    assert CMP.order(rows, None) == [0, 4, 5, 2]
    for s in RR.SCORERS:
        assert CMP.order(rows, s) == [4, 0, 5, 2]       # 4 is within 2 presses of the best pace, 5 is not, 2 asks for nothing
    assert CMP.order([row(9, fair=False)], "ranker") == []
    assert CMP.order([row(1, active=False), row(2, active=False)], "ranker") == [0, 1]
    assert CMP.order([row(1), row(1)], "ranker") == [0, 1]


def test_pace_target_is_the_one_song_v2_uses():
    from gdmaker.learned import contract_v2 as C
    cond = {"cad": 2, "int": 2, "tr": 0}
    want = 2.6 * 4 * (.75 + .25) * (.5 if C.TRS.index("break") == 0 else 1)
    assert CMP.pace(cond, 4.0) == pytest.approx(want)


def test_the_stitcher_follows_the_order_and_is_restored():
    """Two cube sections, three candidates each (one empty): generate_song takes the first of the given order."""
    from gdmaker.learned import assemble_v2, contract_v2 as C, music_v2, song_v2 as S
    from gdmaker.ir import taxonomy
    v = taxonomy.UNITS_PER_SECOND["1x"]
    length = 4.0 * v

    def lay(x):
        return {"rects": [], "objects": [[8, x + 15, 15, 0, 0, 0, []]], "spawn_y": 105.0, "length": length}

    pool = [[lay(840), lay(900), {"rects": [], "objects": [], "spawn_y": 105.0, "length": length}] for _ in range(2)]
    cond = {f: 0 for f in C.COND_FIELDS}
    reqs = [{"segment": 0, "start": 4.0 * k, "end": 4.0 * (k + 1), "mode": "cube", "transition": "same", "steps": 8, "yq": 2,
             "cond": cond} for k in range(2)]
    before = (S.build_piece, S._check, assemble_v2._score, music_v2.requests)
    with CMP.chosen_by(reqs, pool, [[1, 0, 2], [0, 1, 2]]) as (sampler, progress):
        made = S.generate_song(None, None, sampler=sampler, progress=progress, candidates_per_section=3)
    assert [e["chosen"]["candidate"] for e in made["log"]["sections"]] == [1, 0]
    assert made["playable"] and before == (S.build_piece, S._check, assemble_v2._score, music_v2.requests)


def test_windows_follow_the_mode():
    rows = [[x, 15, 1, "cube" if x < 3000 else "ship"] for x in range(0, 4000, 5)]
    w = CMP.windows(rows)
    assert [m for *_x, m in w] == ["cube", "cube", "ship"] and w[0][0] == 0 and w[-1][1] == 3995


# ---------------------------------------------------------------- boundaries
def test_new_files_stay_offline_and_off_game_levels():
    banned = {"torch", "onnxruntime", "requests", "urllib", "http", "socket", "kaggle", "scipy"}
    for rel in NEW:
        text = (ROOT / rel).read_text(encoding="utf-8")
        names = set()
        for node in ast.walk(ast.parse(text)):
            if isinstance(node, ast.Import):
                names |= {a.name.split(".")[0] for a in node.names}
            elif isinstance(node, ast.ImportFrom) and node.module:
                names.add(node.module.split(".")[0])
        assert not names & banned, rel
        assert "ref_official" not in text and "Resources" not in text, rel
    for rel in NEW[:3]:                                  # training and scoring never name the levels kept for diagnosis
        assert not any(w in (ROOT / rel).read_text(encoding="utf-8").lower().replace("a player of pixelland s7 v2", "")
                       for w in ("pixelland", "werq")), rel


def test_a_manifest_that_leaves_a_file_out_is_refused(frozen, tmp_path):
    import shutil
    copy = tmp_path / "copy"
    shutil.copytree(frozen / "one", copy)
    man = json.loads((copy / "manifest.json").read_text(encoding="utf-8"))
    del man["files_sha256"]["scaler.npz"]
    (copy / "manifest.json").write_text(json.dumps(man), encoding="utf-8")
    with pytest.raises(SystemExit):
        RR.load_frozen(copy)


def test_medians_of_a_missing_mode_are_not_compared():
    some, none = CMP.spread([1.0, 2.0]), CMP.spread([])
    assert CMP.above([some], [CMP.spread([0.0])]) is True and CMP.above([some], [none]) is None


def test_saved_parts_and_packed_rows_give_the_same_file(data, tmp_path):
    """A build in pieces, with the layouts kept as text, writes what one build in memory holds."""
    import gzip
    packed = DATA.build(20, 5, families=("ship_steps",), parts=tmp_path / "parts", pack=True)[0]
    assert isinstance(packed["rows"][0]["case"], str)
    for name, d in (("plain", data), ("packed", packed)):
        DATA.write_data(tmp_path / name, d)
        assert gzip.decompress((tmp_path / name).read_bytes()).decode() == json.dumps(data)
    assert (tmp_path / "plain").read_bytes() == (tmp_path / "packed").read_bytes()


def test_a_step_is_saved_and_used_again_only_for_the_same_choices(tmp_path):
    key, calls, made = {"order": [[0, 1]]}, [], []

    def work():
        calls.append(1)
        return {"presses": np.int64(len(calls))}

    assert CMP.saved_step(tmp_path, "s", key, work, 1, made) == {"presses": 1}
    assert CMP.saved_step(tmp_path, "s", key, work, 1, made) == {"presses": 1} and len(calls) == 1
    other = {**key, "order": [[1, 0]]}
    assert CMP.saved_step(tmp_path, "s", other, work, 1, made) is None and len(calls) == 1
    assert CMP.saved_step(tmp_path, "s", other, work, 0, made) == {"presses": 2}
