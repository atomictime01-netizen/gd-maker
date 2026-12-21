"""Cube sections as a sequence of structures (gdmaker/learned/cube_struct.py), the held-out reconstruction gate
(scripts/cube_struct_eval.py) and the dataset audit (scripts/cube_struct_audit.py), TASK-015. The sections are written
by hand; the one test on the real dataset is skipped where the data is missing."""
import copy
import importlib.util
import inspect
import json
import sys
from collections import Counter
from pathlib import Path

import pytest

from gdmaker.learned import cube_struct as CS

ROOT = Path(__file__).resolve().parents[1]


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
def E():
    return load("cube_struct_eval")


@pytest.fixture(scope="module")
def A():
    return load("cube_struct_audit")


def ob(oid, x, y, rot=0, extra=()):
    return [oid, float(x), float(y), rot, 0, 0, [list(e) for e in extra]]


def section(**kw) -> dict:
    """Flat ground, a spike, a pillar, a stone over a bed, a beam, a pad and an orb; starts half a block off the grid."""
    s = {"id": 1, "i": 0, "band": "easy", "split": "train", "standard": True, "creator": "7", "copied_id": 0,
         "speed": "1x", "mini": False, "upside_down": False, "fix": [True, False], "x0": 1515.0, "length": 900.0,
         "seconds": 2.9, "spawn_y": 105.0, "exit_y": 105.0, "ms": 100.0,
         "rects": [[225.0, 0.0, 255.0, 30.0], [405.0, 45.0, 465.0, 60.0], [375.0, 150.0, 525.0, 180.0]],
         "objects": [ob(8, 150, 15), ob(61, 390, 4), ob(61, 420, 4), ob(61, 450, 4), ob(61, 480, 4), ob(35, 600, 2),
                     ob(36, 690, 75), ob(8, 780, 135, 180)],
         "presses": [[120.0, 4]]}
    s.update(kw)
    return s


@pytest.fixture(scope="module")
def types():
    return CS.Types.build([section() for _ in range(6)])


FREE, G30, G15 = CS.Settings(step=None), CS.Settings(step=30.0), CS.Settings(step=15.0)
FINE = CS.Settings(step=30.0, fine=True, fine_tol=1.0)


# ---------------------------------------------------------------- words and the renderer
@pytest.mark.parametrize("st", [FREE, G30, G15, FINE])
def test_a_section_on_the_grid_comes_back_exactly(types, st):
    sec = section()
    new = CS.render(CS.extract(sec, types, st)["tokens"], types, st)
    assert new["rects"] == sorted([float(v) for v in r] for r in sec["rects"])
    same = lambda o: (round(o[1], 3), round(o[2], 3), o[3], CS.object_class(o)[0])  # noqa: E731
    assert sorted(map(same, new["objects"])) == sorted(map(same, sec["objects"]))
    assert {k: new[k] for k in ("speed", "mini", "upside_down", "fix", "length", "spawn_y")} == {
        k: sec[k] for k in ("speed", "mini", "upside_down", "fix", "length", "spawn_y")}


def test_every_structure_has_its_name_and_the_bed_is_one(types):
    s = CS.extract(section(), types, G30)["structures"]
    assert Counter(x["kind"] for x in s) == Counter({"pillar": 1, "stone": 1, "overhead": 1, "bed": 1, "hazard": 2,
                                                     "pad": 1, "orb": 1})
    assert next(x for x in s if x["kind"] == "bed")["n"] == 4


def test_size_does_not_depend_on_the_grid(types):
    sec = section(rects=[[222.0, 0.0, 259.5, 41.0]], objects=[])
    for st in (G30, G15, FREE):
        a, b, c, d = CS.render(CS.extract(sec, types, st)["tokens"], types, st)["rects"][0]
        assert (c - a, d - b) == (37.5, 41.0)
    moved = CS.extract(sec, types, G30)
    assert moved["lost"]["anchor_moved_over_2_units"] == 1           # what the grid cost is written down


def test_fine_offset_only_where_needed(types):
    on = CS.extract(section(), types, FINE)["tokens"]
    off = CS.extract(section(rects=[[222.0, 0.0, 250.0, 41.0]]), types, FINE)["tokens"]
    assert not any(w.startswith(("X+", "Y+")) for w in on) and sum(w.startswith("X+") for w in off) == 1


def test_touching_blocks_stay_together_on_a_coarse_grid(types):
    sec = section(rects=[[222.0, 0.0, 251.0, 30.0], [251.0, 0.0, 280.0, 60.0]], objects=[])
    ex = CS.extract(sec, types, G30)
    r = CS.render(ex["tokens"], types, G30)["rects"]
    assert "ABUT1" in ex["tokens"] and r[0][2] == r[1][0]


def test_slivers_go_and_heights_stay():
    rects, _ = CS.clean_rects([[0, 0, 29, 70], [29, 0, 30, 70], [30, 0, 60, 71]], 1.5)
    assert rects == [(0.0, 0.0, 29.0, 70.0), (29.0, 0.0, 60.0, 71.0)]          # the one-unit strip is gone
    assert CS.clean_rects([[0, -30, 30, 0]], 1.5)[0] == []


def test_the_renderer_sees_only_words(types):
    """Same words, same level, whatever happened to the source; and it takes nothing but words, types and settings."""
    assert list(inspect.signature(CS.render).parameters) == ["tokens", "types", "st"]
    sec = section()
    words = CS.extract(sec, types, G15)["tokens"]
    first = CS.render(words, types, G15)
    sec["rects"].clear()
    sec["objects"].clear()
    assert CS.render(list(words), types, G15) == first
    cut = words[:words.index("S:pillar")] + ["END"]
    assert CS.render(cut, types, G15)["rects"] == [] and len(CS.render(cut, types, G15)["objects"]) == 1     # no filler


def test_presses_and_outcomes_are_not_in_the_words(types):
    a = section()
    b = section(presses=[[10.0, 30], [500.0, 2]], ms=8.3, exit_y=405.0, seconds=99.0, retimed=True, id=99, creator="x")
    assert CS.extract(a, types, G15)["tokens"] == CS.extract(b, types, G15)["tokens"]


def test_a_broken_sentence_is_an_error_not_a_guess(types):
    words = CS.extract(section(), types, G15)["tokens"]
    for bad in (words[:-1], words + ["S:pillar"], [w for w in words if w != "H"], ["START"],
                ["O:never" if w.startswith("O:") else w for w in words]):
        with pytest.raises(CS.TokenError):
            CS.render(bad, types, G15)


def test_types_come_from_training_and_tag_what_was_checked_in_the_game(types):
    with pytest.raises(ValueError):
        CS.Types.build([section(split="val")] * 6)
    t = types.table
    assert all(t[k]["verified"] for k in t if t[k]["draw"] in (8, 35, 36))
    assert CS.VERIFIED_IDS == {1, 8, 35, 36, 140}
    ex = CS.extract(section(objects=[ob(88, 300, 100)]), types, G15)         # a saw training never had
    assert sum(v for k, v in ex["lost"].items() if k.startswith("type_not_in_vocabulary")) == 1
    assert CS.SOURCE_SCALE == "unknown"


# ---------------------------------------------------------------- measures
def test_hazards_match_one_to_one_by_type_turn_and_place(E):
    k, up = ("hazard", 0), ("hazard", 2)
    assert E.match_one_to_one([(k, 0, 0), (k, 5, 0)], [(k, 2, 0)]) in ([(0, 0)], [(1, 0)])            # used once
    assert len(E.match_one_to_one([(k, 0, 0), (k, 6, 0)], [(k, 6, 0), (k, 12, 0)])) == 2              # largest pairing
    assert E.match_one_to_one([(k, 0, 0)], [(k, 7.5, 0)]) == [(0, 0)]
    assert E.match_one_to_one([(k, 0, 0)], [(k, 7.6, 0)]) == []
    assert E.match_one_to_one([(k, 0, 0)], [(up, 0, 0)]) == []
    assert E.hazard_key(ob(8, 0, 0)) != E.hazard_key(ob(8, 0, 0, 180)) and E.hazard_key(ob(8, 0, 0)) != E.hazard_key(ob(39, 0, 0))


def test_solid_iou_in_the_corridor(E):
    band = E.band_of({"x": [float(x) for x in range(0, 301)], "y": [15.0] * 301})
    lo, hi = E.corridor(band, 300.0)
    a = [[0, 0, 100, 30]]
    assert E.solid_iou(a, a, lo, hi) == 1.0
    assert E.solid_iou(a, [[50, 0, 150, 30]], lo, hi) == pytest.approx(1 / 3)
    assert E.solid_iou([], [], lo, hi) is None                                   # empty is not a perfect score
    assert E.solid_iou(a, a + [[0, 600, 300, 700]], lo, hi) == 1.0               # far above the route


def test_an_empty_denominator_is_unresolved_and_meets_no_bar(E):
    R = load("cube_struct_report")
    row = {"survives": True, "tap_source": False, "tap_rebuilt": False, "cut_tap_source": False, "cut_tap_rebuilt": False,
           "solid_iou": 1.0, "hazards": {"f1": None}}
    m = E.measures([row])
    assert m["short_tap_retention"] is None and m["hazard_f1"] is None and m["hazard_empty_on_both"] == 1
    assert not E.meets({"all": m}, {"short_tap_retention": (0.95, 0.9)})
    c = {g: {**m, "fresh_source_route": 1.0} for g in ("all", "easy", "normal", "hard")}
    assert R.verdicts(c)["short_tap_retention"]["all"]["result"] == "unresolved"


# ---------------------------------------------------------------- the gate on the simulator
sim = pytest.mark.sim


def needs_core():
    from gdmaker.sim import engine_available
    if not engine_available("cpp"):
        pytest.skip("C++ simulator core not built")


@sim
def test_same_route_and_short_taps_on_a_faithful_rebuild(E, types):
    needs_core()
    sec = section(rects=[], objects=[ob(8, 300, 15), ob(8, 600, 15)])
    route = E.fresh_route(sec)
    assert route["status"] == "verified" and len(route["run"]["acts"]) == 2
    r = E.judge(sec, route, types, G30)
    assert r["survives"] and r["tap_source"] and r["tap_rebuilt"] and r["hazards"]["f1"] == 1.0


@sim
def test_a_new_route_never_rescues_the_original_one(E, types, monkeypatch):
    """The rebuilt section gets a spike where the original route lands. It is easy to play another way, and it
    still counts as lost; no search is run on it."""
    needs_core()
    sec = section(rects=[], objects=[ob(8, 300, 15)])
    route = E.fresh_route(sec)
    land = next(x for x, y, k in zip(route["run"]["x"], route["run"]["y"], range(10 ** 6))
                if k > route["run"]["acts"][0] + 20 and y <= 15.01)
    other = section(rects=[], objects=[ob(8, 300, 15), ob(8, land + 150, 15)])
    assert E.fresh_route(other)["status"] == "verified"                          # playable another way
    real = CS.extract
    monkeypatch.setattr(CS, "extract", lambda s, t, st, near=None: real(other, t, st, near=None))
    monkeypatch.setattr(E, "fresh_route", lambda *_: pytest.fail("a search on the rebuilt section"))
    r = E.judge(sec, route, types, G30)
    assert not r["survives"] and r["how_it_failed"] == "dies"
    assert r["tap_source"] and not r["tap_rebuilt"]


def test_exit_must_fit(E):
    end = {"mode": "cube", "upside_down": False, "mini": False, "speed": 0.9, "y": 15.0}
    a = {"alive": True, "end": end}
    assert E.same_exit(a, {"alive": True, "end": {**end, "y": 30.0}})
    for bad in ({"y": 45.5}, {"upside_down": True}, {"mode": "ship"}, {"speed": 1.1}, {"mini": True}):
        assert not E.same_exit(a, {"alive": True, "end": {**end, **bad}})
    assert not E.same_exit(a, {"alive": False, "end": end})


def test_validation_refuses_after_a_change(E, tmp_path, monkeypatch):
    f = tmp_path / "frozen.py"
    f.write_text("a = 1\n")
    man = tmp_path / "m.json"
    monkeypatch.setattr(E, "FROZEN", {"frozen.py": f})
    monkeypatch.setattr(E, "MANIFEST", man)
    with pytest.raises(SystemExit, match="freeze first"):
        E.frozen()
    man.write_text(json.dumps({"sha256": {"frozen.py": E.sha(f)}}))
    assert E.frozen()
    f.write_text("a = 2\n")
    with pytest.raises(SystemExit, match="changed since"):
        E.frozen()


def test_samples_are_fixed_and_standard_sections_come_first(E):
    rows = [{"id": n, "i": 0, "split": "val", "standard": n % 3 > 0, "band": ("easy", "normal", "hard")[n % 3 - 1 if n % 3 else n % 2]}
            for n in range(60)] + [{"id": 99, "i": 0, "split": "train", "standard": True, "band": "easy"}]
    assert E.sample_ids(rows) == E.sample_ids(rows[::-1])
    assert all(i != 99 for v in E.sample_ids(rows).values() for i, _ in v)
    order = [r["standard"] for r in E.val_order(rows)]
    assert order == sorted(order, reverse=True) and len(order) == 60


# ---------------------------------------------------------------- the audit
def test_near_duplicates_keep_validation(A):
    import random
    rng = random.Random(1)
    blocks = [[30.0 * k, 0.0, 30.0 * k + 30, 30.0 * rng.randint(1, 5)] for k in range(1, 28)]
    one = section(rects=blocks, objects=[])
    later = section(rects=[[a + 60, b, c + 60, d] for a, b, c, d in blocks[:-2]], objects=[], x0=1515.0 + 300)
    other = section(rects=[[a, b, c, 30.0 * rng.randint(1, 5)] for a, b, c, d in blocks], objects=[])
    w = [A.windows(s) for s in (one, later, other)]
    assert A.is_near_duplicate(w[0], w[1]) and not A.is_near_duplicate(w[0], w[2])
    cl = A.clusters(4, [(0, 1), (1, 2)])
    assert cl == [0, 0, 0, 3]
    assert A.quarantine(["train", "train", "val", "train"], cl) == [0, 1]         # also the one linked through another
    assert A.quarantine(["val", "val", "val", "train"], cl) == []


def test_a_missing_neighbour_is_unknown_not_a_rest(A):
    here = {"x0": 300.0, "length": 300.0, "spawn_y": 105.0, "exit_y": 105.0}
    before = {"i": 0, "x0": 0.0, "length": 300.0, "mode": "cube", "sim": "fail", "presses": [], "exit_y": None}
    assert A.neighbour(None, here, -1, set())["state"] == "none"
    n = A.neighbour(before, here, -1, set())
    assert n["state"] == "unknown" and n["hand_over"] == "unknown" and not n["in_screened"]
    quiet = {**before, "sim": "pass", "exit_y": 105.0}
    assert A.neighbour(quiet, here, -1, {0})["state"] == "quiet"
    assert A.neighbour({**quiet, "exit_y": 195.0}, here, -1, {0})["hand_over"] == "discontinuous"


def test_clutter_needs_all_three_and_never_looks_at_spikes(A):
    xs = [float(x) for x in range(0, 900)]
    floor = [0.0] * 900
    lim = dict(A.FLOORS)
    clean = A.clutter_measures([], xs, floor, 0, 900)
    assert not A.clutter_flag(clean, lim)
    assert "hazard" not in inspect.getsource(A.clutter_measures).split('"""')[2]          # hazards are not an input at all
    # many small pieces of one size, used as stepping stones at changing heights: nothing idle, no flag
    stones, sx, sf = [], [], []
    for k in range(10):
        a, top = 60.0 + 80 * k, 30.0 + 30 * (k % 3)
        stones.append([a, top - 15, a + 30, top])
        sx += [a + t for t in range(30)]
        sf += [top] * 30
    m = A.clutter_measures(stones, sx, sf, 0, 900)
    assert m["small_floating_pieces"] == 10 and m["idle_pieces"] == 0 and not A.clutter_flag(m, lim)
    # idle specks of wildly different size hanging over a floor the player runs on
    specks = [[40.0 + 60 * k, 40.0, 40.0 + 60 * k + (4 if k % 2 else 40), 46.0 + (30 if k % 3 else 0)] for k in range(14)]
    m = A.clutter_measures(specks, xs, floor, 0, 900)
    assert A.clutter_flag(m, lim)
    for k in lim:
        assert not A.clutter_flag({**m, k: 0.0}, lim)                                  # one or two of them are not enough


def test_real_rows_join_and_signatures_hold(A):
    """The first screened rows of one part file, joined again by (level, section) and signed with inventory.py's formula."""
    import gzip
    if not A.SCREENED.exists() or not A.INDEX.exists():
        pytest.skip("the dataset is not on this machine")
    with gzip.open(A.INDEX, "rt", encoding="utf-8") as f:
        idx = [json.loads(next(f)) for _ in range(3)]
    part = A.S1 / idx[0]["part"]
    if not part.exists():
        pytest.skip("the section dataset is not on this machine")
    want, left = {(r["id"], r["i"]): r for r in idx}, {r["id"] for r in idx}
    screened = {(r["id"], r["i"]): r for r in A.screened()}
    with gzip.open(part, "rt", encoding="utf-8") as f:
        for line in f:
            lvl = json.loads(line)
            if lvl["level_id"] not in left or not lvl.get("sections"):
                continue
            for s in lvl["sections"]:
                r = want.get((lvl["level_id"], s["i"]))
                if r is None:
                    continue
                assert A.signature(s, lvl) == r["sig"] == screened[(r["id"], r["i"])]["sig"]
                worse = copy.deepcopy(s)
                worse["rects"][0][2] += 1
                assert A.signature(worse, lvl) != r["sig"]
                assert isinstance(r["creator"], str) and r["creator"]
                want.pop((lvl["level_id"], s["i"]))
            left.discard(lvl["level_id"])
            if not want:
                break
    assert not want


def test_the_code_says_no_to_training_frameworks():
    for p in ("gdmaker/learned/cube_struct.py", "scripts/cube_struct_audit.py", "scripts/cube_struct_eval.py",
              "scripts/cube_struct_report.py"):
        src = (ROOT / p).read_text(encoding="utf-8")
        assert "torch" not in src and "onnx" not in src and "9227843 ==" not in src


def test_the_study_compares_what_it_says(E):
    v = E.VARIANTS
    assert v["unsnapped"].step is None and not v["g30"].fine and not v["g15"].fine
    assert (v["g30"].step, v["g15"].step) == (30.0, 15.0) and len({str(x) for x in v.values()}) == len(v)
    assert v["g30_fine1"] == CS.CHOSEN
