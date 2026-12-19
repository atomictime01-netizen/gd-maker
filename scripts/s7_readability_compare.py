"""What would a readability ranker choose? Diagnosis of finished levels and a matched comparison (TASK-012, part E;
docs/LEARNED_DESIGN_PLAN.md §18). Nothing here changes a generator: the ranker is frozen and only reads.

    python -I scripts\\s7_readability_compare.py diagnose --weights <frozen_ranker> --out <json>
    python -I scripts\\s7_readability_compare.py pool     --out <folder> [--n 8] [--at-most 4]   (the slow part: the s7 model; repeat until complete)
    python -I scripts\\s7_readability_compare.py compare  --weights <frozen_ranker> --pool <folder> --out <folder> [--at-most 1]   (repeat until complete)

``diagnose`` scores windows of the finished Pixelland and Werq levels, and every section of the s7 ones.

``pool`` draws N candidates for the first sections of both songs, once, with the very conditions saved in the
TASK-010 levels' reports. ``compare`` then lets three selectors choose from that one pool:

- ``baseline``: the order song_v2 uses today (active first, presses closest to the pace asked for, widest tap);
- ``simple_rule``: ``rule_composite_v1``; ``learned_ranker``: the frozen ranker.

**Constraints come first, for all three** (``order``): a candidate must pass the simulator, keep the limits of band sm,
and ask something of the player (``song_v2.is_active``). The two readability selectors may then only choose among
candidates whose number of presses is nearly as close to the pace asked for as the baseline's choice (``PACE_*``).

Every section is first judged on its own from one fixed start (so the three selectors see identical facts), then each
selector's choices are joined to a level by ``song_v2.generate_song`` itself, whose functions get the pool instead of
the model and the selector's order instead of ``_score``, in this process only.
"""
from __future__ import annotations

import os
for _v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(_v, "1")

import argparse  # noqa: E402
import gzip  # noqa: E402
import json  # noqa: E402
import math  # noqa: E402
import sys  # noqa: E402
import time  # noqa: E402
from contextlib import contextmanager  # noqa: E402
from pathlib import Path  # noqa: E402
from unittest import mock  # noqa: E402

import numpy as np  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import s7_readability_ranker as RR  # noqa: E402
from gdmaker.learned import readability as R  # noqa: E402

GENERATED = ROOT / "artifacts" / "generated"
LEVELS = ("pixelland_s7_direct_v2", "pixelland_s7_direct_v1", "pixelland_hybrid_s0", "pixelland_flow", "pixelland_pulse",
          "werq_s7_direct_v2", "werq_s7_direct_v1", "werq_flow_r2")
SONGS = {"pixelland": ("pixelland_s7_direct_v2", 12), "werq": ("werq_s7_direct_v2", 8)}   # first sections of each song
ARMS = {"baseline": None, "simple_rule": "rule_composite_v1", "learned_ranker": "ranker"}
SEED = 20261219
BAND, SPEED = "sm", "1x"
PACE_PRESSES, PACE_SHARE = 1.0, 0.25           # presses further from the pace than the best candidate: 1 or a quarter
WINDOW = 1246.0                                # 4 s at 1x
MIN_WINDOW = 15 * R.BLOCK
B = R.BLOCK


def scores_of(cases: list, frozen: dict) -> tuple[np.ndarray, dict]:
    X = np.array([R.vector(c) for c in cases]).reshape(-1, len(R.FEATURE_NAMES))
    return X, RR.all_scores(X, frozen)


def spread(v) -> dict:
    v = np.asarray(v, float)
    if not len(v):
        return {"n": 0}
    return {"n": len(v), "median": float(np.median(v)), "p10": float(np.percentile(v, 10)),
            "p90": float(np.percentile(v, 90)), "mean": float(v.mean())}


def above(good: list, bad: list) -> bool | None:
    """Is every median of ``good`` higher than every one of ``bad``? None when a level has no window of that mode."""
    if any(not v["n"] for v in good + bad):
        return None
    return bool(min(v["median"] for v in good) > max(v["median"] for v in bad))


def played(level, inputs) -> list:
    """[x, y (level units), standing, mode] per tick of a replay, up to a death."""
    from gdmaker.playability import _Engine
    eng = _Engine(level, "auto")
    st, out = eng.initial(), []
    for h in list(inputs) + [False]:
        v = eng.view(st)
        if v["dead"]:
            break
        out.append([float(v["x"]), float(v["y"]) - R.WORLD, float(bool(v["on_ground"])), v["mode"]])
        st = eng.step(st, h)
    return out


# ---------------------------------------------------------------- E1: finished levels
def windows(rows: list) -> list:
    """(x0, x1, mode) of stretches of one mode, cut to pieces of about 4 s."""
    out, i = [], 0
    while i < len(rows):
        j = i
        while j + 1 < len(rows) and rows[j + 1][3] == rows[i][3]:
            j += 1
        a, b, mode = rows[i][0], rows[j][0], rows[i][3]
        n = max(1, round((b - a) / WINDOW))
        if mode in ("cube", "ship") and b - a >= MIN_WINDOW:
            out += [(a + (b - a) * k / n, a + (b - a) * (k + 1) / n, mode) for k in range(n)]
        i = j + 1
    return out


def span_case(level, rows, a, b, mode, cid) -> dict:
    lay = R.extract_span_layout(level, a, b, mode, SPEED, [r[:3] for r in rows])
    return R.case_from_layout(lay, mode, SPEED, cid=cid)


def diagnose(weights: Path) -> dict:
    import s7_benchmarks as BM
    frozen = RR.load_frozen(weights)
    out = {"schema": "gdmaker.readability_diagnosis/1", "weights_sha256": frozen["manifest"]["files_sha256"]["weights.npz"],
           "use": "diagnosis only: no level here was used for training, scaling, choosing or tuning",
           "windows": "stretches of one mode, about 4 s; the same cut for every generator", "levels": {}}
    for name in LEVELS:
        item = BM.load(GENERATED / name)
        inputs = BM.inputs_of(item["validation"])
        rows = played(item["level"], inputs)
        log = item["report"].get("s7_direct_log")
        wins = windows(rows)
        X, s = scores_of([span_case(item["level"], rows, a, b, m, f"{name}/{a:.0f}") for a, b, m in wins], frozen)
        modes = np.array([w[2] for w in wins])
        rec = {"replayed_to_x": rows[-1][0], "length_x": item["level"].length_x,
               "scores": {k: {"all": spread(v), **{m: spread(v[modes == m]) for m in ("cube", "ship")}} for k, v in s.items()},
               "features_median": {m: dict(zip(R.FEATURE_NAMES, np.median(X[modes == m], 0).round(3).tolist()))
                                   for m in ("cube", "ship") if (modes == m).any()}}
        if log:
            secs = [e for e in log["sections"] if e["chosen"]["content_x"][1] - e["chosen"]["content_x"][0] >= B]
            X, s = scores_of([span_case(item["level"], rows, *e["chosen"]["content_x"], e["mode"], e["index"])
                              for e in secs], frozen)
            flat, mode = np.array([e["bridge"] is not None for e in secs]), np.array([e["mode"] for e in secs])
            rec["flat_against_structured"] = {}
            for k, v in s.items():
                higher = {}
                for m in ("cube", "ship"):
                    f, t = v[flat & (mode == m)], v[~flat & (mode == m)]
                    if len(f) and len(t):
                        higher[m] = {"flat": spread(f), "structured": spread(t),
                                     "flat_beats_structured_share_of_pairs": float((f[:, None] > t[None, :]).mean())}
                rec["flat_against_structured"][k] = higher
            rec["lowest_structured_sections"] = [
                {"section": secs[i]["index"], "mode": secs[i]["mode"], "t": secs[i]["t"], "x": secs[i]["chosen"]["content_x"],
                 "scores": {k: float(v[i]) for k, v in s.items()}, "features": dict(zip(R.FEATURE_NAMES, X[i].round(3).tolist()))}
                for i in sorted(np.flatnonzero(~flat), key=lambda i: s["ranker"][i])[:8]]
        out["levels"][name] = rec
        print(name, {k: round(v["all"]["median"], 2) for k, v in rec["scores"].items()}, flush=True)
    out["designed_above_model"] = {}
    for song, good, bad in (("pixelland", ("pixelland_flow", "pixelland_hybrid_s0", "pixelland_pulse"),
                             ("pixelland_s7_direct_v1", "pixelland_s7_direct_v2")),
                            ("werq", ("werq_flow_r2",), ("werq_s7_direct_v1", "werq_s7_direct_v2"))):
        L = out["levels"]
        out["designed_above_model"][song] = {k: {m: above([L[g]["scores"][k][m] for g in good], [L[b]["scores"][k][m] for b in bad])
                                                 for m in ("all", "cube", "ship")} for k in RR.SCORERS}
    return out


# ---------------------------------------------------------------- E2: the pool
def requests_of(song: str) -> list:
    """The first sections of a song as song_v2 asked for them, read from the saved report."""
    folder, n = SONGS[song]
    rep = json.loads((GENERATED / folder / "report.json").read_text(encoding="utf-8"))
    return [{"segment": e["segment"], "start": e["t"][0], "end": e["t"][1], "mode": e["mode"], "transition": e["transition"],
             "steps": e["steps"], "yq": 2 if e["mode"] == "cube" else 6, "cond": e["cond"]}
            for e in rep["s7_direct_log"]["sections"][:n]]


def make_pool(out: Path, n: int, at_most: int = 0) -> bool:
    """Draws the pool section by section and keeps each one in ``parts``: a stopped run carries on, and with
    ``at_most`` new sections a call the memory is given back between calls. Every section has its own seed, so the
    candidates do not depend on how the work was cut. True when both songs are complete."""
    from gdmaker.learned import song_v2
    parts = out / "parts"
    parts.mkdir(parents=True, exist_ok=True)
    model, made, t0 = None, 0, time.time()
    for i, song in enumerate(SONGS):
        target, reqs = out / f"{song}.json.gz", requests_of(song)
        if target.exists():
            continue
        files = [parts / f"{song}_{k:02d}_n{n}.json.gz" for k in range(len(reqs))]
        for k, (r, f) in enumerate(zip(reqs, files)):
            if f.exists():
                continue
            if at_most and made >= at_most:
                return False
            model = model or song_v2.model_sampler(ROOT / "runs" / "s7_v2" / "trained")
            got = model[0](dict(r["cond"]), r["yq"], r["steps"], n, np.random.default_rng([SEED, i, k]))
            doc = {"model": model[1], "request": r, "candidates": [
                {"rects": c["layout"]["rects"], "objects": c["layout"]["objects"], "spawn_y": c["layout"]["spawn_y"],
                 "length": c["layout"]["length"]} for c in got]}
            tmp = f.with_suffix(".tmp")
            tmp.write_bytes(gzip.compress(json.dumps(doc, default=float).encode(), mtime=0))
            tmp.replace(f)
            made += 1
            print(f"{song} {k + 1}/{len(reqs)} {r['mode']}: {len(got)} candidates, {time.time() - t0:.0f} s", flush=True)
        docs = [json.loads(gzip.decompress(f.read_bytes())) for f in files]
        if any(d["model"] != docs[0]["model"] or d["request"] != json.loads(json.dumps(r)) for d, r in zip(docs, reqs)):
            raise SystemExit("the saved parts come from different weights or sections")
        doc = {"schema": "gdmaker.readability_pool/1", "song": song, "seed": SEED, "n": n, "model": docs[0]["model"],
               "requests": reqs, "candidates": [d["candidates"] for d in docs],
               "note": "drawn by the s7 v2 model; local only, never redistributed"}
        target.write_bytes(gzip.compress(json.dumps(doc, default=float).encode(), mtime=0))
    print("pool complete", flush=True)
    return True


# ---------------------------------------------------------------- E2: choosing
def order(rows: list, scorer: str | None) -> list:
    """Candidate numbers from first to last choice. Candidates that fail the simulator or the band are left out; one
    that asks nothing of the player comes after every one that does, whatever its score."""
    fair = [j for j, r in enumerate(rows) if r["pass"] and r["fair"]]
    base = sorted(fair, key=lambda j: (not rows[j]["active"], rows[j]["pace_gap"], -(rows[j]["min_window_ms"] or 0), j))
    if scorer is None or not base or not rows[base[0]]["active"]:
        return base
    room = rows[base[0]]["pace_gap"] + max(PACE_PRESSES, PACE_SHARE * rows[base[0]]["pace_target"])
    free = [j for j in base if rows[j]["active"] and rows[j]["pace_gap"] <= room + 1e-9]
    first = sorted(free, key=lambda j: -rows[j]["scores"][scorer])          # stable: a tie keeps the baseline's order
    return first + [j for j in base if j not in free]


def pace(cond: dict, seconds: float) -> float:
    """The number of presses assemble_v2._score aims at, read from the function itself."""
    from gdmaker.learned import assemble_v2
    return -assemble_v2._score({"pass": True, "presses": 0}, cond, seconds)[2]


def ends(reqs: list, k: int) -> tuple[str, str]:
    """song_v2's rule: ship sections of one plan segment are joined as a ship, everything else as a cube."""
    def joined(i):
        return 0 <= i < len(reqs) - 1 and reqs[i]["mode"] == reqs[i + 1]["mode"] == "ship" \
            and reqs[i]["segment"] == reqs[i + 1]["segment"]
    return ("ship" if joined(k - 1) else "cube"), ("ship" if joined(k) else "cube")


def judge(reqs: list, pool: list, frozen: dict) -> list:
    """Every candidate of every section, judged from one fixed start: the player rests one lead before the section."""
    from gdmaker import boundaries
    from gdmaker.ir import taxonomy
    from gdmaker.learned import song_v2 as S
    v, first, limits, out = taxonomy.UNITS_PER_SECOND[SPEED], S.start_x(SPEED), boundaries.load(BAND), []
    for k, (r, cands) in enumerate(zip(reqs, pool)):
        enter, leave = ends(reqs, k)
        a, b = v * r["start"], v * r["end"]
        stand = max(first, a - S.LEAD)
        c0 = math.ceil(max(a, stand + S.LEAD, v * 2.0 if k == 0 else 0.0) / B - 1e-9) * B
        frame, target, rows = stand - first, pace(r["cond"], (b - a) / v), []
        for j, lay in enumerate(cands):
            piece = S.build_piece(lay, r["mode"], a, b, c0, enter, leave)
            row = {"pass": False, "fair": False, "active": False, "why": "no room for content", "pace_target": target}
            if piece is not None:
                res = S._check(piece, r["mode"], SPEED, frame, b, enter, leave, limits, 20.0)
                row.update({q: res.get(q) for q in ("fair", "why", "presses", "min_window_ms", "framed_share")})
                row.update({"pass": bool(res["pass"]), "fair": bool(res.get("fair"))})
                if res["pass"]:
                    local = S._level([S.replace(o, x=o.x - frame) for o in piece["objects"]], SPEED, enter)
                    route = [[p[0] + frame, *p[1:3]] for p in played(local, res["inputs"])]
                    lay2 = {"rects": piece["rects"], "objects": [[o.id, o.x, o.y, o.rotation, o.flip_x, o.flip_y,
                                                                  [list(q) for q in o.extra]] for o in piece["objects"]
                                                                 if taxonomy.category(o.id) in ("hazard", "orb", "pad")],
                            "length": 0.0}
                    case = R.case_from_layout(lay2, r["mode"], SPEED, route, f"{k}/{j}")
                    case.update(x0=piece["content"][0], x1=piece["content"][1])
                    X, s = scores_of([case], frozen)
                    row.update(active=bool(piece["n_content"]) and S.is_active(r["mode"], res),
                               pace_gap=abs((res.get("presses") or 0) - target), scores={q: float(w[0]) for q, w in s.items()},
                               features=dict(zip(R.FEATURE_NAMES, X[0].tolist())), case=case)
            rows.append(row)
        out.append({"section": k, "mode": r["mode"], "t": [r["start"], r["end"]], "rows": rows,
                    "order": {arm: order(rows, s) for arm, s in ARMS.items()}})
        print(f"section {k} {r['mode']}: pass {sum(q['pass'] for q in rows)}, fair {sum(q['fair'] for q in rows)}, active "
              f"{sum(q['fair'] and q['active'] for q in rows)}, first choices {[o[:1] for o in out[-1]['order'].values()]}", flush=True)
    return out


@contextmanager
def chosen_by(reqs: list, pool: list, ranks: list):
    """song_v2 with the pool for a model and a fixed order for a score; every other rule of it stays. Yields
    (sampler, progress) for generate_song."""
    from gdmaker.learned import assemble_v2, music_v2, song_v2 as S
    at, build, check = {"k": 0, "seen": set(), "now": []}, S.build_piece, S._check

    def progress(k, _total, _text):
        at["k"] = k - 1

    def sampler(_cond, _yq, _steps, _n, _rng):
        if at["k"] in at["seen"]:                                # the second attempt: there is only one pool
            return []
        at["seen"].add(at["k"])
        at["now"] = pool[at["k"]]
        return [{"layout": lay} for lay in at["now"]]

    def build_piece(layout, *args, **kw):
        piece = build(layout, *args, **kw)
        j = next((j for j, lay in enumerate(at["now"]) if lay is layout), None)
        return piece if piece is None else {**piece, "pool_index": j}

    def _check(piece, *args, **kw):
        res = check(piece, *args, **kw)
        rank = ranks[at["k"]]
        j = piece.get("pool_index")
        return {**res, "choice_rank": rank.index(j) if j in rank else len(rank) + (j or 0)}

    with mock.patch.object(music_v2, "requests", lambda *a, **k: iter(reqs)), mock.patch.object(S, "build_piece", build_piece), \
            mock.patch.object(S, "_check", _check), \
            mock.patch.object(assemble_v2, "_score", lambda r, c, s: (bool(r.get("pass")), -r["choice_rank"])):
        yield sampler, progress


def stitch(reqs: list, pool: list, judged: list, arm: str) -> dict:
    import s7_tap_windows as T
    from gdmaker import sim
    from gdmaker.learned import song_v2 as S
    with chosen_by(reqs, pool, [j["order"][arm] for j in judged]) as (sampler, progress):
        made = S.generate_song(None, None, band="hard", speed=SPEED, seed=SEED, candidates_per_section=len(pool[0]),
                               validate_band=BAND, repair_rounds=4, sampler=sampler, progress=progress)
    level, rep, log = made["level"], made["report"], made["log"]
    passed = rep is not None and rep.verdict == "pass"
    inputs = rep.inputs() if passed else made["stitched"]
    again = sim.replay(level, inputs)
    goal = float(rep.search["goal_x"]) if passed else None
    m = T.measure(level, inputs, goal_x=goal)
    s = m["summary"]
    got = [None if e["chosen"]["attempt"] is None else e["chosen"]["candidate"] for e in log["sections"]]
    want = [(j["order"][arm] or [None])[0] for j in judged]
    rows = [j["rows"][g] for j, g in zip(judged, got) if g is not None]
    return {"level": level, "inputs": inputs, "summary": {
        "sim_playable": bool(made["playable"]) and not again.dead,
        "passes_playtest_checks": bool(m["baseline"]["status"] == "alive" and s["taps_under_17_ticks"] == 0
                                       and s["hold_only_presses"] == 0),
        "actual_player_feedback": "unplayed",
        "validator": log["validator"], "replay_alive": not again.dead, "modes_as_planned": log["modes_as_planned"],
        "chosen": got, "wanted": want, "same_as_wanted": sum(a == b for a, b in zip(got, want)),
        "flat_sections": [{"section": e["index"], "why": e["bridge"]} for e in log["sections"] if e["bridge"]],
        "inactive_chosen": sum(not r["active"] for r in rows), "presses": sum(r["presses"] or 0 for r in rows),
        "min_window_ms": min([r["min_window_ms"] for r in rows if r["min_window_ms"] is not None], default=None),
        "short_tap": {k: s.get(k) for k in ("required_cube_presses", "ordinary_taps_compared", "taps_under_17_ticks",
                                            "hold_only_presses", "share_under_17_ticks")},
        "all_presses_as_4_tick_taps": m["baseline"]["status"]}}


SHOWN = ("big_piece_share", "top_run_3b_share", "notches_per_10", "speck_share", "slivers_per_10", "hazard_grounded_share",
         "hazard_near_sliver_share", "hazard_gap_unclear_share", "land_2b_share", "route_land_min", "ship_framed_share",
         "levels", "pins_per_10", "solid_per_10")


def saved_step(folder: Path, name: str, key: dict, work, at_most: int, made: list):
    """One step's result (a song's judged candidates or a joined level's summary), kept in ``folder`` so that a stopped run carries on. It is used again only for the
    same weights, pool, choices and code (``key``). None when this call has already made ``at_most`` new ones."""
    f = folder / f"{name}.json"
    if f.exists():
        doc = json.loads(f.read_text(encoding="utf-8"))
        if doc["key"] == key:
            return doc["result"]
    if at_most and len(made) >= at_most:
        return None
    result = json.loads(json.dumps(work(), default=lambda v: v.tolist()))     # floats keep every digit
    folder.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps({"key": key, "result": result}), encoding="utf-8")
    tmp.replace(f)
    made.append(name)
    return result


def compare_songs(weights: Path, pool_dir: Path, out: Path, at_most: int = 0) -> dict | None:
    """None when ``at_most`` new steps (judging a song, joining a level) were made and some are still missing."""
    frozen = RR.load_frozen(weights)
    rep = {"schema": "gdmaker.readability_comparison/1", "weights_sha256": frozen["manifest"]["files_sha256"]["weights.npz"],
           "constraints": {"all_arms": f"simulator pass, band {BAND}, planned mode and join, active (song_v2.is_active)",
                           "pace": f"readability arms: presses at most max({PACE_PRESSES}, {PACE_SHARE} x target) further from the "
                                   "pace than the baseline's choice"},
           "songs": {}}
    pics = out / "human_review"
    pics.mkdir(parents=True, exist_ok=True)
    every, blind, made = [], [], []
    for song in SONGS:
        doc = json.loads(gzip.decompress((pool_dir / f"{song}.json.gz").read_bytes()))
        reqs, pool = doc["requests"], doc["candidates"]
        steps = out / "matched_candidates" / "steps"
        base = {"weights_sha256": rep["weights_sha256"], "pool_sha256": RR.sha(pool_dir / f"{song}.json.gz"),
                "code_sha256": RR.sha(Path(__file__))}
        judged = saved_step(steps, f"{song}_judged", base, lambda: judge(reqs, pool, frozen), at_most, made)
        if judged is None:
            return None
        arms = {}
        for arm in ARMS:
            t0 = time.time()

            def work(song=song, arm=arm):
                got = stitch(reqs, pool, judged, arm)
                strip(got, pics, song, arm)
                return got["summary"]

            arms[arm] = saved_step(steps, f"{song}_{arm}", {**base, "order": [j["order"][arm] for j in judged]}, work, at_most, made)
            if arms[arm] is None:
                return None
            print(song, arm, {k: arms[arm][k] for k in ("sim_playable", "passes_playtest_checks", "chosen")},
                  f"{time.time() - t0:.0f} s", flush=True)
        for j in judged:
            first = {arm: (o or [None])[0] for arm, o in j["order"].items()}
            j["first"] = first
            if len(set(first.values())) > 1:
                sheet(song, j, pics)
            if first["baseline"] != first["learned_ranker"]:
                blind.append((song, j))
            every.append((song, j))
        rep["songs"][song] = {
            "pool_sha256": RR.sha(pool_dir / f"{song}.json.gz"), "stitched": arms,
            "sections": [{**{k: j[k] for k in ("section", "mode", "t", "order", "first")},
                          "candidates": [{k: v for k, v in r.items() if k != "case"} for r in j["rows"]]} for j in judged]}
    rep["matched"] = matched(every)
    write_blind(blind, pics)
    return rep


def matched(every: list) -> dict:
    """The three first choices section by section, all judged from the same start."""
    out = {"sections": len(every), "by_mode": {m: sum(j["mode"] == m for _s, j in every) for m in ("cube", "ship")},
           "sections_with_an_active_fair_candidate": sum(any(r["fair"] and r["active"] for r in j["rows"]) for _s, j in every)}
    for arm in ARMS:
        rows = [(j, j["rows"][j["first"][arm]]) for _s, j in every if j["first"][arm] is not None]
        rec = {"chosen": len(rows), "switched_from_baseline": sum(j["first"][arm] != j["first"]["baseline"] for j, _r in rows),
               "flat_or_inactive_chosen_over_an_active_one": sum(
                   (not r["active"] or r["features"]["flat"] > 0) and any(q["fair"] and q["active"] and not q["features"]["flat"]
                                                                         for q in j["rows"]) for j, r in rows),
               "flat_chosen": sum(r["features"]["flat"] > 0 for _j, r in rows),
               "presses": sum(r["presses"] or 0 for _j, r in rows), "pace_target": round(sum(r["pace_target"] for _j, r in rows), 1),
               "mean_pace_gap": float(np.mean([r["pace_gap"] for _j, r in rows])),
               "min_window_ms": min([r["min_window_ms"] for _j, r in rows if r["min_window_ms"] is not None], default=None)}
        for m in ("cube", "ship"):
            here = [r for j, r in rows if j["mode"] == m]
            rec[m] = {"scores": {k: float(np.mean([r["scores"][k] for r in here])) for k in RR.SCORERS},
                      "features": {k: round(float(np.mean([r["features"][k] for r in here])), 3) for k in SHOWN}} if here else {}
        out[arm] = rec
    return out


def comparison_md(rep: dict) -> str:
    m = rep["matched"]
    L = ["# Three selectors on one pool of s7 v2 candidates", "",
         f"{m['sections']} sections ({m['by_mode']['cube']} cube, {m['by_mode']['ship']} ship), the same candidates and the same "
         "constraints for all three. Simulator results only; nobody has played these levels.", "",
         "## Section by section, same start", "", "| | " + " | ".join(ARMS) + " |", "|---|" + "---:|" * len(ARMS)]

    def row(name, get):
        cells = [get(m[a]) for a in ARMS]
        L.append(f"| {name} | " + " | ".join("" if c is None else f"{c:.2f}" if isinstance(c, float) else str(c) for c in cells) + " |")

    for k in ("chosen", "switched_from_baseline", "flat_or_inactive_chosen_over_an_active_one", "flat_chosen", "presses",
              "pace_target", "mean_pace_gap", "min_window_ms"):
        row(k.replace("_", " "), lambda r: r[k])
    for mode in ("cube", "ship"):
        for k in SHOWN:
            row(f"{mode}: {k}", lambda r: r[mode].get("features", {}).get(k))
    L += ["", "## Joined to levels", "", "| | sim_playable | passes_playtest_checks | actual_player_feedback | flat sections | "
          "taps under 70 ms / compared | presses |", "|---|---|---|---|---:|---:|---:|"]
    for song, s in rep["songs"].items():
        for arm, r in s["stitched"].items():
            t = r["short_tap"]
            L.append(f"| {song}, {arm} | {r['sim_playable']} | {r['passes_playtest_checks']} | {r['actual_player_feedback']} | "
                     f"{len(r['flat_sections'])} | {t['taps_under_17_ticks']} / {t['ordinary_taps_compared']} | {r['presses']} |")
    return "\n".join(L) + "\n"


# ---------------------------------------------------------------- pictures
PX, TALL = 0.75, 12 * B


def panel(case: dict, title: str, notes: bool):
    """One section drawn from its case; ``notes`` adds the route, landings, specks and the main numbers."""
    from PIL import Image, ImageDraw
    from gdmaker.render import _font
    c = R.check_case(case)
    x0, x1 = c["x0"] - B, c["x1"] + B
    top, foot = 24, 40 if notes else 14
    img = Image.new("RGB", (int((x1 - x0) * PX) + 2, int(TALL * PX) + top + foot), (248, 248, 245))
    d = ImageDraw.Draw(img)

    def at(x, y):
        return (x - x0) * PX, top + (TALL - y) * PX

    d.rectangle([0, at(0, 0)[1], img.width, img.height], fill=(225, 222, 212))
    for a, b, e, f in c["solids"]:
        d.rectangle([*at(a, f), *at(e, b)], fill=(92, 104, 122))
    for a, b, e, f in c["hazards"]:
        m = (a + e) / 2                                        # a case holds boxes only: a spike under a solid hangs
        hangs = any(s[0] <= m <= s[2] and abs(s[1] - f) < 2 for s in c["solids"]) and b > 2 and \
            not any(s[0] <= m <= s[2] and abs(s[3] - b) < 2 for s in c["solids"])
        d.polygon([at(a, f), at(m, b), at(e, f)] if hangs else [at(a, b), at(m, f), at(e, b)], fill=(200, 60, 50))
    for x, y in c["pins"]:
        px, py = at(x, y)
        d.ellipse([px - 8, py - 8, px + 8, py + 8], fill=(235, 190, 40), outline=(120, 90, 0))
    d.text((6, 5), title, fill=(30, 30, 30), font=_font(13))
    if notes:
        g = R.raster(c["solids"], c["x0"], c["x1"])
        lab, n = R.label(g)
        size = np.bincount(lab.ravel(), minlength=n + 1)
        for i, j in zip(*np.nonzero((lab > 0) & (size[lab] < R.AREA))):
            p, q = at(c["x0"] + i * R.CELL, (j + 1) * R.CELL)
            d.rectangle([p, q, p + R.CELL * PX, q + R.CELL * PX], fill=(240, 140, 30))
        if c["route"] is not None:
            d.line([at(x, y) for x, y, _s in c["route"]], fill=(30, 110, 220), width=2)
            st = c["route"][:, 2] > .5
            for i in np.flatnonzero(st[1:] & ~st[:-1]) + 1:
                px, py = at(*c["route"][i, :2])
                d.ellipse([px - 4, py - 4, px + 4, py + 4], outline=(20, 140, 60), width=2)
        f = R.features(case)
        d.text((6, img.height - 34), "  ".join(f"{k} {f[k]:.2f}" for k in SHOWN[:7]), fill=(60, 60, 60), font=_font(11))
        d.text((6, img.height - 18), "  ".join(f"{k} {f[k]:.2f}" for k in SHOWN[7:]), fill=(60, 60, 60), font=_font(11))
    return img


def column(images: list):
    from PIL import Image
    out = Image.new("RGB", (max(i.width for i in images), sum(i.height + 8 for i in images)), (255, 255, 255))
    y = 0
    for i in images:
        out.paste(i, (0, y))
        y += i.height + 8
    return out


def sheet(song: str, j: dict, pics: Path) -> None:
    for kind in ("clean", "annotated"):
        rows = []
        for arm, i in j["first"].items():
            r = j["rows"][i]
            s = r["scores"]
            extra = "" if kind == "clean" else (f": candidate {i}, ranker {s['ranker']:.2f}, composite {s['rule_composite_v1']:.2f}, "
                                                f"presses {r['presses']} (target {r['pace_target']:.1f})")
            rows.append(panel(r["case"], f"{song} section {j['section']} ({j['mode']}) {arm}{extra}", kind == "annotated"))
        column(rows).save(pics / f"{song}_s{j['section']:02d}_{kind}.png", optimize=True)


def strip(got: dict, pics: Path, song: str, arm: str) -> None:
    from gdmaker import sim
    from gdmaker.render import render_level
    s = got["summary"]
    render_level(got["level"], pics / f"stitched_{song}_{arm}_clean.png", None, scale=.25, row_width_px=2000, title=f"{song} {arm}")
    render_level(got["level"], pics / f"stitched_{song}_{arm}_annotated.png", sim.replay(got["level"], got["inputs"]), scale=.25,
                 row_width_px=2000, title=f"{song} {arm}: sim_playable {s['sim_playable']}, flat sections {len(s['flat_sections'])}, unplayed")


def write_blind(pairs: list, pics: Path) -> None:
    """Baseline against learned ranker with hidden names; the key is a file of its own."""
    rng, key = np.random.default_rng(SEED), {}
    rows = []
    for n, i in enumerate(rng.permutation(len(pairs)), 1):
        song, j = pairs[i]
        arms = ["baseline", "learned_ranker"]
        if rng.random() < .5:
            arms.reverse()
        key[f"pair {n}"] = {"A": arms[0], "B": arms[1], "song": song, "section": j["section"], "mode": j["mode"],
                            "candidates": [j["first"][a] for a in arms]}
        rows += [panel(j["rows"][j["first"][a]]["case"], f"pair {n} {x}", False) for x, a in zip("AB", arms)]
    for p in range(0, len(rows), 8):
        column(rows[p:p + 8]).save(pics / f"blind_ab_{p // 8 + 1}.png", optimize=True)
    RR.write_json(pics / "blind_key.json", {"question": "Which of A and B is easier to read: where to land, what to avoid?",
                                            "pairs": key})


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("diagnose", "pool", "compare"):
        p = sub.add_parser(name)
        p.add_argument("--out", type=Path, required=True)
        if name != "pool":
            p.add_argument("--weights", type=Path, required=True)
        if name == "pool":
            p.add_argument("--n", type=int, default=8)
            p.add_argument("--at-most", type=int, default=0, help="new sections in this call (0: all)")
        if name == "compare":
            p.add_argument("--pool", type=Path, required=True)
            p.add_argument("--at-most", type=int, default=0, help="new steps in this call (0: all)")
    a = ap.parse_args(argv)
    if a.cmd == "pool":
        make_pool(a.out, a.n, a.at_most)
    elif a.cmd == "diagnose":
        RR.write_json(a.out, diagnose(a.weights))
    else:
        rep = compare_songs(a.weights, a.pool, a.out, a.at_most)
        if rep is None:
            print("not complete yet: run the same command again")
            return 0
        RR.write_json(a.out / "matched_comparison_report.json", rep)
        (a.out / "matched_comparison_summary.md").write_text(comparison_md(rep), encoding="utf-8")
        print(comparison_md(rep))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
