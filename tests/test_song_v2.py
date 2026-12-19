"""The direct full-song s7 generator (gdmaker/learned/song_v2.py, TASK-009): solids as ordinary blocks, cutting at
the seams, the portals of a join, whole-song stitching with stand-in samplers (no weights, no audio, no Kaggle),
counted flat stretches, and the --s7-direct command line."""
import importlib.util
import json
import sys
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from gdmaker.ir import taxonomy
from gdmaker.learned import assemble_v2 as A
from gdmaker.learned import contract_v2 as C
from gdmaker.learned import song_v2 as S

ROOT = Path(__file__).resolve().parents[1]
SPIKE, V = 8, taxonomy.UNITS_PER_SECOND["1x"]


def spike(x, y=15.0):
    return [SPIKE, float(x), float(y), 0, 0, 0, []]


def cube_layout(n_steps, spikes=(750., 1100., 1450.)):
    """Single spikes far apart and one low block of 95 x 30 units: every one a plain, comfortable jump."""
    return {"rects": [[1240., 0., 1335., 30.]], "objects": [spike(x) for x in spikes], "spawn_y": 105.,
            "length": A.section_length(n_steps)}


def ship_layout(n_steps):
    """A ceiling, a pillar on the ground and one hanging from the ceiling."""
    L = A.section_length(n_steps)
    return {"rects": [[0., 240., L, 270.], [600., 0., 660., 90.], [900., 150., 960., 240.]], "objects": [],
            "spawn_y": 105., "length": L}


def wall_layout(n_steps):
    return {"rects": [[700., 0., 730., 600.]], "objects": [], "spawn_y": 105., "length": A.section_length(n_steps)}


def make_sampler(bad_calls=(), cube=cube_layout, calls=None):
    """A stand-in for the model: the same layout for every candidate of a section; a wall on the listed calls."""
    calls = [] if calls is None else calls

    def sampler(cond, yq0, n_steps, n, rng):
        mode = C.MODES[cond["mode"]]
        calls.append((mode, n))
        make = wall_layout if len(calls) - 1 in bad_calls else cube if mode == "cube" else ship_layout
        return [{"layout": make(n_steps), "path": None} for _ in range(n)]
    return sampler


def song():
    """20 s: a cube segment, a ship segment the model's length limit splits in two sections, a cube segment."""
    tl = NS(beat_period=1.0, drops=[], intensity=lambda t: .6)
    plan = [NS(t0=0., t1=6., mode="cube", stride=2, drop_at_start=False),
            NS(t0=6., t1=15., mode="ship", stride=2, drop_at_start=False),
            NS(t0=15., t1=20., mode="cube", stride=2, drop_at_start=False)]
    return tl, plan


def run(**kw):
    tl, plan = song()
    kw.setdefault("sampler", make_sampler())
    return S.generate_song(tl, plan, model_facts={"stand_in": True}, candidates_per_section=1, seed=3, **kw)


def x_box(o):
    """An unrotated object's extent along x."""
    half = taxonomy.info(o.id).width * S.scales(o)[0] / 2
    return o.x - half, o.x + half


# ---------------------------------------------------------------- solids
def test_tile_rects_never_stretches_a_block_and_covers_the_rectangle():
    rects = [(0., 0., 95., 47.5), (200., 30., 230., 60.), (300., 0., 307.5, 300.), (400., 7.5, 1000., 22.5)]
    for rect in rects:
        blocks = S.tile_rects([rect])
        assert blocks and all(o.id == 1 for o in blocks)
        area = 0.0
        for o in blocks:
            sx, sy = S.scales(o)
            assert 0 < sx <= 1.0 and 0 < sy <= 1.0            # never larger than a block (CLAUDE.md)
            w, h = 30.0 * sx, 30.0 * sy
            # a scale is written with six decimals, so a leftover strip is right to a thousandth of a unit
            assert rect[0] - 1e-3 <= o.x - w / 2 and o.x + w / 2 <= rect[2] + 1e-3
            assert rect[1] - 1e-3 <= o.y - h / 2 and o.y + h / 2 <= rect[3] + 1e-3
            area += w * h
        assert area == pytest.approx((rect[2] - rect[0]) * (rect[3] - rect[1]), rel=1e-4)
    assert len(S.tile_rects([(0., 0., 600., 30.)])) == 20      # a 20-block floor is 20 blocks, not one


@pytest.mark.sim
def test_tiled_blocks_play_like_the_merged_rectangle():
    from gdmaker import sim
    from gdmaker.generate.copy import rect_object
    rects = [(300., 0., 395., 45.), (650., 60., 750., 75.), (1000., 0., 1210., 30.)]
    spikes = [S.LevelObject(SPIKE, x, 15.0) for x in (560., 1400.)] + [S.LevelObject(SPIKE, 1100., 45.0)]
    merged = S._level([rect_object(*r) for r in rects] + spikes, "1x")
    tiled = S._level(S.tile_rects(rects) + spikes, "1x")
    assert max(max(S.scales(o)) for o in merged.objects) > 1.0     # the comparison is against stretched blocks
    out = sim.search(merged, goal_x=1600.0, max_frontier=4000, time_limit=60)
    assert out.passed and any(out.inputs)
    a, b = S.play(merged, out.inputs), S.play(tiled, out.inputs)
    assert not a["dead"] and not b["dead"] and a["views"] == b["views"]      # tick for tick the same run


# ---------------------------------------------------------------- seams and portals
def test_clip_content_cuts_rectangles_and_keeps_only_what_lies_inside():
    layout = {"rects": [[-100., 0., 150., 30.], [900., 0., 1200., 30.], [2000., 0., 2030., 30.], [400., -30., 460., 0.]],
              "objects": [spike(50.), spike(500.), spike(990.), spike(1500.),
                          [taxonomy.id_of("ship_portal"), 600., 45., 0, 0, 0, []],
                          [201, 640., 45., 0, 0, 0, []],
                          [SPIKE, 700., 15., 0, 0, 0, [["32", "3"]]], [SPIKE, 960., 15., 0, 0, 0, [["32", "3"]]]]}
    rects, objects, out = S.clip_content(layout, 1000.0, 1100.0, 2000.0)      # layout x 100 .. 1000
    assert rects == [(1100., 0., 1150., 30.), (1900., 0., 2000., 30.)]         # cut at both seams, below-ground gone
    assert sorted(o.x for o in objects) == [1500., 1700.]
    assert all(1100.0 <= x_box(o)[0] and x_box(o)[1] <= 2000.0 for o in objects)
    # the spike on the seam and the enlarged spike reaching over it are counted; the model's mode and speed
    # portals are never taken; what lies wholly in another stretch is not this stretch's business
    assert out == {"across a seam": 2, "portal_mode": 1, "speed": 1}


def column(objects, oid):
    return sorted((o.x, o.y) for o in objects if o.id == oid)


def covered(objects, oid, top):
    h = taxonomy.info(oid).height
    ys = [o.y for o in objects if o.id == oid]
    return all(any(y - h / 2 <= z <= y + h / 2 for y in ys) for z in range(15, int(top), 5))


def test_a_ship_stretch_gets_its_portals_and_a_cube_stretch_its_resets():
    ship = S.build_piece(ship_layout(100), "ship", a=3000.0, b=4400.0, c0=3060.0)
    assert column(ship["objects"], S.SHIP_PORTAL) == [(3078.0, 45.0)]          # on the ground, at the stretch's start
    assert ship["content"][0] == 3096.0 and ship["exit_portals"] == [S.CUBE_PORTAL]
    exits = column(ship["objects"], S.CUBE_PORTAL)
    assert {x for x, _ in exits} == {ship["x_cut"] + 18.0} and exits[0][1] == 45.0
    assert covered(ship["objects"], S.CUBE_PORTAL, S.CORRIDOR_TOP)             # no height to fly past it
    assert all(x_box(o)[1] <= 4400.0 - S.RESERVE for o in ship["objects"])     # nothing in the landing room
    # between two ship sections of one segment the player stays a ship: no portal on either side
    middle = S.build_piece(ship_layout(100), "ship", 3000.0, 4400.0, 3060.0, enter="ship", leave="ship")
    assert not column(middle["objects"], S.SHIP_PORTAL) and not column(middle["objects"], S.CUBE_PORTAL)
    assert middle["content"][0] == 3060.0 and middle["exit_portals"] == []

    plain = S.build_piece(cube_layout(100), "cube", 0.0, 1800.0, 60.0)
    assert plain["exit_portals"] == [] and not [o for o in plain["objects"] if taxonomy.category(o.id) != "solid"
                                                 and o.id != SPIKE]
    flips = cube_layout(100)
    flips["objects"] += [[taxonomy.id_of("gravity_inverse"), 800., 45., 0, 0, 0, []], [101, 900., 45., 0, 0, 0, []]]
    piece = S.build_piece(flips, "cube", 0.0, 1800.0, 60.0)
    assert piece["exit_portals"] == [S.GRAVITY_NORMAL, S.SIZE_NORMAL]          # back to normal before the next section
    top = max(o.y for o in piece["objects"])
    assert covered(piece["objects"], S.GRAVITY_NORMAL, top) and covered(piece["objects"], S.SIZE_NORMAL, top)
    assert {x for x, _ in column(piece["objects"], S.GRAVITY_NORMAL)} == {piece["x_cut"] + 18.0}
    assert {x for x, _ in column(piece["objects"], S.SIZE_NORMAL)} == {piece["x_cut"] + 54.0}
    assert piece["content"][1] == piece["x_cut"] == 1800.0 - S.RESERVE - 2 * S.COLUMN
    # a blue orb, a blue pad and a green orb turn gravity too; a yellow orb does not
    for oid, need in ((84, True), (67, True), (1022, True), (36, False)):
        lay = cube_layout(100)
        lay["objects"].append([oid, 800., 45., 0, 0, 0, []])
        assert (S.build_piece(lay, "cube", 0.0, 1800.0, 60.0)["exit_portals"] == [S.GRAVITY_NORMAL]) is need
    assert S.build_piece(cube_layout(100), "cube", 0.0, 200.0, 60.0) is None   # no room: the caller lays a flat stretch
    flat = S.build_piece(S.EMPTY, "ship", 3000.0, 4400.0, 3060.0)
    assert flat["empty"] and {o.id for o in flat["objects"]} == {S.SHIP_PORTAL, S.CUBE_PORTAL}


# ---------------------------------------------------------------- whole songs
@pytest.mark.sim
def test_a_song_is_stitched_from_sections_that_each_pass_and_plays_as_a_whole():
    calls = []
    out = run(sampler=make_sampler(calls=calls))
    log, level = out["log"], out["level"]
    assert [e["mode"] for e in log["sections"]] == ["cube", "ship", "ship", "cube"]
    assert [(e["enter"], e["leave"]) for e in log["sections"]] == [("cube", "cube"), ("cube", "ship"),
                                                                 ("ship", "cube"), ("cube", "cube")]
    assert calls == [("cube", 1), ("ship", 1), ("ship", 1), ("cube", 1)]
    assert log["fallback_bridges"] == 0 and log["sections_generated"] == 4 and log["repairs"] == []
    assert log["sections_with_model_content"] == 4
    assert log["candidate_pass_rate"] == 1.0 and log["chosen_active"] >= 2
    # one ship stretch although the model drew it in two sections: one portal in, one stack out
    assert log["modes_planned"] == ["cube", "ship", "cube"] == log["modes_played"] and log["modes_as_planned"]
    assert log["objects"]["mode_changes"] == 2 and log["objects"]["join_portal_columns"] == 2
    assert log["stitched_inputs"]["alive_to_the_end"]
    assert out["playable"] is True and log["playable"] is True and out["report"].playable
    assert log["objects"]["largest_block_scale"] <= 1.0
    assert all(max(S.scales(o)) <= 1.0 for o in level.objects if taxonomy.category(o.id) == "solid")
    # sync: every section's content lies inside its own stretch of the song, and nothing crosses a seam
    spans = [e["x"] for e in log["sections"]]
    assert spans[0][0] == 0.0 and all(a[1] == b[0] for a, b in zip(spans, spans[1:]))
    assert spans[-1][1] == pytest.approx(20.0 * V, abs=0.1)
    for o in level.objects:
        lo, hi = x_box(o)
        assert sum(1 for a, b in spans if a <= lo and hi <= b) == 1, (o.id, o.x)
    for e in log["sections"]:
        c = e["chosen"]
        assert e["x"][0] <= c["content_x"][0] <= c["content_x"][1] <= e["x"][1] - S.RESERVE
        assert c["rests_at_x"] >= e["entered_resting_at_x"]
    assert log["sections"][0]["chosen"]["content_x"][0] >= 2.0 * V              # the lead-in stays empty
    # the same inputs, the same level: generation is reproducible from its seed
    again = run()
    assert again["level"].to_text() == level.to_text() and again["stitched"] == out["stitched"]


@pytest.mark.sim
def test_a_section_nobody_passes_is_retried_once_then_laid_flat_and_counted():
    calls = []
    out = run(sampler=make_sampler(bad_calls=(1, 2), calls=calls))             # the first ship section, both attempts
    log = out["log"]
    assert calls == [("cube", 1), ("ship", 1), ("ship", 3), ("ship", 1), ("cube", 1)]   # one retry, two more samples
    first_ship = log["sections"][1]
    assert [len(a["rows"]) for a in first_ship["attempts"]] == [1, 3]
    assert all(not row["pass"] and row["why"] for a in first_ship["attempts"] for row in a["rows"])
    assert first_ship["bridge"] and first_ship["chosen"]["candidate"] is None
    assert log["fallback_bridges"] == 1 and log["sections_generated"] == 3
    assert [bool(e["bridge"]) for e in log["sections"]] == [False, True, False, False]
    # the flat stretch still carries the join: the ship portal the next ship section relies on
    assert first_ship["chosen"]["ship_portal_x"] is not None
    assert log["modes_as_planned"] and log["stitched_inputs"]["alive_to_the_end"] and out["playable"] is True
    assert log["candidates_tried"] == 7 and log["candidate_pass_rate"] == pytest.approx(3 / 7, abs=1e-3)


@pytest.mark.sim
def test_a_level_of_flat_stretches_only_is_never_called_playable():
    tl, plan = song()
    out = S.generate_song(tl, plan[:1], sampler=make_sampler(bad_calls=range(99)), candidates_per_section=1,
                          max_seconds=6.0)
    log = out["log"]
    assert log["sections_total"] == log["fallback_bridges"] == 1 and log["sections_generated"] == 0
    assert out["playable"] is False and log["playable"] is False and not out["level"].objects


@pytest.mark.sim
def test_a_candidate_outside_the_band_is_not_chosen():
    """Three spikes on the grid pass the simulator with a 46 ms tap; band sm asks for 70 ms (CLAUDE.md)."""
    def triple(n_steps):
        return cube_layout(n_steps, spikes=(900., 930., 960.))
    tl, plan = song()
    out = S.generate_song(tl, plan[:1], sampler=make_sampler(cube=triple), candidates_per_section=1, max_seconds=6.0)
    rows = [row for a in out["log"]["sections"][0]["attempts"] for row in a["rows"]]
    assert len(rows) == 4 and all(row["pass"] and not row["fair"] and "ms" in row["unfair"] for row in rows)
    assert all(row["min_window_ms"] < 70 for row in rows)
    assert out["log"]["fallback_bridges"] == 1 and out["log"]["candidate_fair_pass_rate"] == 0.0
    assert out["playable"] is False


@pytest.mark.sim
def test_a_fault_the_whole_level_check_finds_costs_that_section(monkeypatch):
    import gdmaker.validate as validate_mod
    real, seen = validate_mod.validate_quick, []

    def first_time_a_fault(level, **kw):
        seen.append(len(level.objects))
        if len(seen) == 1:                                     # a tap window in the last cube section
            return NS(playable=False, verdict="pass", death=None, reasons=["1 sm-band violation(s)"],
                      violations=["tap-window at x=5400 (col 179.5): cube input tolerates only 40 ms (limit 70 ms)"])
        return real(level, **kw)
    monkeypatch.setattr(validate_mod, "validate_quick", first_time_a_fault)
    out = run()
    log = out["log"]
    assert log["repairs"] == [{"section": 3, "x": 5400.0, "reason": log["repairs"][0]["reason"], "round": 1}]
    assert log["sections"][3]["bridge"].startswith("whole-level check: tap-window")
    assert log["fallback_bridges"] == 1 and len(seen) == 2 and seen[1] < seen[0]
    assert log["stitched_inputs"]["alive_to_the_end"] and out["playable"] is True


def test_every_section_a_round_flags_is_laid_flat_in_that_round(monkeypatch):
    """A whole song had seven tight taps on the validator's path; one repair a round never got through them."""
    import gdmaker.validate as validate_mod
    clean = run()["log"]["sections"]
    x0 = sum(clean[0]["chosen"]["content_x"]) / 2             # inside the first cube section's content
    real, seen = validate_mod.validate_quick, []

    def first_time_two_faults(level, **kw):
        seen.append(len(level.objects))
        if len(seen) == 1:
            return NS(playable=False, verdict="pass", death=None, reasons=["3 sm-band violation(s)"],
                      violations=[f"tap-window at x={x0:.0f} (col 1.0): cube input tolerates only 30 ms (limit 70 ms)",
                                  "tap-window at x=5400 (col 179.5): cube input tolerates only 40 ms (limit 70 ms)",
                                  "tap-window at x=5430 (col 180.5): cube input tolerates only 50 ms (limit 70 ms)"])
        return real(level, **kw)
    monkeypatch.setattr(validate_mod, "validate_quick", first_time_two_faults)
    out = run()
    log = out["log"]
    assert [(r["section"], r["round"]) for r in log["repairs"]] == [(0, 1), (3, 1)]      # 5430 is section 3 again
    assert log["fallback_bridges"] == 2 and len(seen) == 2
    assert log["sections"][0]["bridge"].startswith("whole-level check") and log["sections"][1]["bridge"] is None
    assert log["stitched_inputs"]["alive_to_the_end"] and out["playable"] is True


def test_the_contract_is_checked_before_anything_is_loaded():
    tl, plan = song()
    with pytest.raises(ValueError):
        S.generate_song(tl, plan, sampler=make_sampler(), band="extreme")
    with pytest.raises(ValueError):
        S.generate_song(tl, plan, sampler=make_sampler(), speed="5x")


# ---------------------------------------------------------------- command line
def load_script():
    spec = importlib.util.spec_from_file_location("generate_level_s7", ROOT / "scripts" / "generate_level.py")
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    return script


def cli(monkeypatch, tmp_path, sampler, extra=()):
    script = load_script()
    audio, result = tmp_path / "song.mp3", tmp_path / "result.json"
    audio.write_bytes(b"not audio")
    result.write_text("{}", encoding="utf-8")
    tl, plan = song()
    tl = NS(beat_period=tl.beat_period, drops=[], intensity=tl.intensity, duration=20.0, tempo_bpm=60.0,
            beats=[float(i) for i in range(20)], sections=[], beat_offset_ms=0.0,
            source={"schema": "test", "engine": "test"})
    tl.clipped = lambda seconds: tl
    seen = {}

    def model_sampler(folder, decode_mode="v2", decode_options=None):
        seen["folder"] = Path(folder)
        return sampler, {"folder": Path(folder).as_posix(), "weights_sha256": ["a", "b"], "run": "stand-in"}
    monkeypatch.setattr(script, "sonora_analysis", lambda audio, sonora: result)
    monkeypatch.setattr(script, "build_timeline", lambda result, audio: tl)
    monkeypatch.setattr(script, "make_plan", lambda tl, cfg: plan)
    monkeypatch.setattr(S, "model_sampler", model_sampler)
    out = tmp_path / "out"
    monkeypatch.setattr(sys, "argv", ["generate_level.py", str(audio), "--s7-direct", str(tmp_path / "weights"),
                                      "--out", str(out), "--allow-slow", *extra])
    return script.main(), out, seen


@pytest.mark.sim
def test_s7_direct_writes_the_level_and_exits_with_0_only_when_playable(monkeypatch, tmp_path):
    calls = []
    code, out, seen = cli(monkeypatch, tmp_path, make_sampler(calls=calls),
                          ["--s7-band", "insane", "--s7-candidates", "2", "--seed", "5"])
    assert code == 0 and seen["folder"] == tmp_path / "weights"
    assert {p.name for p in out.iterdir()} == {"song_s7.gdlvl", "preview.png", "report.json", "summary.json",
                                               "manifest.json"}
    rep = json.loads((out / "report.json").read_text(encoding="utf-8"))
    log = rep["s7_direct_log"]
    assert rep["playable"] is True and rep["generator"] == "s7_direct" and rep["seed"] == 5
    assert log["band"] == "insane" and log["candidates_per_section"] == 2 and log["validate_band"] == "sm"
    assert {n for _, n in calls} == {2} and log["fallback_bridges"] == 0
    assert all(e["cond"]["band"] == C.BANDS.index("insane") for e in log["sections"])
    assert rep["written_file"] == {"objects": rep["written_file"]["objects"], "same_objects_as_built": True,
                                   "stitched_inputs_alive": True,
                                   "stitched_inputs_end_x": rep["written_file"]["stitched_inputs_end_x"],
                                   "validated_path": "alive"}
    summary = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    assert summary["fallback_bridges"] == 0 and "attempts" not in summary["sections"][0]
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["config"]["s7"]["band"] == "insane" and manifest["config"]["s7"]["candidates"] == 2
    # the written file holds no block larger than a block
    from gdmaker.export import read_gdlvl
    saved = read_gdlvl(out / "song_s7.gdlvl")[1]
    assert all(max(S.scales(o)) <= 1.0 for o in saved.objects if taxonomy.category(o.id) == "solid")


@pytest.mark.sim
def test_s7_direct_exits_with_1_when_no_section_is_the_models(monkeypatch, tmp_path):
    code, out, _ = cli(monkeypatch, tmp_path, make_sampler(bad_calls=range(99)))
    rep = json.loads((out / "report.json").read_text(encoding="utf-8"))
    assert code == 1 and rep["playable"] is False
    assert rep["s7_direct_log"]["fallback_bridges"] == rep["s7_direct_log"]["sections_total"] == 4
    assert rep["s7_direct_log"]["band"] == "hard" and rep["s7_direct_log"]["candidates_per_section"] == 4
    assert (out / "song_s7.gdlvl").is_file() and (out / "preview.png").is_file()


@pytest.mark.parametrize("argv", [["--s7-band", "hard"], ["--s7-candidates", "4"],
                                  ["--s7-direct", "w", "--flow"], ["--s7-direct", "w", "--s7-model", "w"],
                                  ["--s7-direct", "w", "--s7-band", "extreme"]])
def test_s7_direct_refuses_options_that_do_not_belong_to_it(monkeypatch, tmp_path, argv):
    script = load_script()
    audio = tmp_path / "song.mp3"
    audio.write_bytes(b"not audio")
    monkeypatch.setattr(sys, "argv", ["generate_level.py", str(audio), "--allow-slow", *argv])
    with pytest.raises(SystemExit) as e:
        script.main()
    assert e.value.code == 2


def test_the_s7_direct_config_names_the_band_and_what_the_plan_needs():
    cfg = json.loads((ROOT / "configs" / "generate_s7_direct.json").read_text(encoding="utf-8"))
    assert cfg["band"] == "sm" and cfg["speed"] in C.SPEEDS and cfg["s7"]["band"] in C.BANDS
    assert cfg["s7"]["candidates"] == 4 and cfg["cube"]["stride_by_intensity"] and cfg["ship"]["pillar_stride_beats"]
