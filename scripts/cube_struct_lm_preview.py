"""A playable half minute of cube drawn by the trained structure model (TASK-017; docs/LEARNED_DESIGN_PLAN.md §23).
Local CPU, NumPy, no training, no network.

    .venv\\Scripts\\python.exe -I scripts\\cube_struct_lm_preview.py dev      # the same run with other seeds: settings are fixed here
    ... rehearse     # join, export and replay with the development sections, into a scratch folder
    ... freeze       # this file, the settings and TASK-016's hashes, BEFORE the seeds of the preview are drawn
    ... build        # 16 candidates a section, gates, choice, join, export, replay from disk -> joined_report.json
    (then scripts\\cube_struct_lm_preview_report.py: pictures and playtest card)

Who does what:

- **The model** (``lm_100.npz``, frozen in TASK-016) writes every word after a 13-word request. ``cube_struct.render``
  (frozen in TASK-015) draws those words. Every block, spike, pad and orb of the level comes from there, and
  ``trace`` notes which phrase of which section it came from.
- **This file** chooses the requests, throws candidates away, leaves flat ground between sections and cuts each solid
  into ordinary blocks. It never adds, moves or removes an obstacle. A section without a passing candidate is reported
  and left out; nothing stands in for it.

A section is judged with the flat run-up it has in the level, so the player may jump before its first block (TASK-016
judged sections that begin at the player's feet: its pass rates are not these).

The model hears no music. The slots are cut on the song's bars; where the presses fall inside them is chance.
"""
from __future__ import annotations

import argparse
import gzip
import json
import math
import os
import shutil
import sys
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")          # a worker; there are WORKERS of them
import numpy as np  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import cube_struct_audit as A  # noqa: E402
import cube_struct_eval as E  # noqa: E402
import cube_struct_lm_eval as LE  # noqa: E402
from gdmaker.learned import cube_struct as CS  # noqa: E402
from gdmaker.learned import cube_struct_lm as M  # noqa: E402

NAME = "pixelland_lm100_30s"
SONG, SONG_ID = "pixelland", 1600005
RUN = ROOT / "runs" / "learned" / "cube_struct_lm_preview_v1"
OUT = ROOT / ".agent-workflow" / "deliverables" / "TASK-017"
PREVIEW = ROOT / "artifacts" / "generated" / NAME
V3 = ROOT / "artifacts" / "generated" / "pixelland_wb_v3_30s" / "joined_report.json"
MUSIC = ROOT / ".agent-workflow" / "deliverables" / "TASK-014"

B, SPEED, BAND = 30.0, "1x", "normal"
N = 16                              # candidates a section
TEMPERATURE, TOP_P = 1.0, 0.95      # TASK-016's frozen choice
SEEDS = {"dev": 20261222, "build": 20261223}
SECTIONS, BEATS_LEAD, BEATS_SLOT = 5, 4, 12     # one bar of run-up, then five slots of three bars: 64 beats, as wb_v3
RUN_UP = 4 * B                      # flat ground before a section, at least (up to a block more, to meet the grid)
LENGTH_BLOCKS = 50                  # asked for; what is drawn ends up to ten blocks later, and the player must land before the next one
BEFORE = 30.0                       # a section may draw this far before its own start (gdmaker.data.sections HEAD)
WORKERS = 4                         # candidates are judged side by side; each is its own seed, search and verdict
BANNED_KEYS = frozenset({"99", "111", "134", "54"})       # multi-activate, free mode, passable, teleport height
SEARCH_S = 30.0
HERE = ("cube_struct_lm_preview.py",)
FAMILIES = ("pillar", "platform", "stone", "deck", "ledge", "overhead", "bed", "pad", "orb")


# ---------------------------------------------------------------- the request
def slots(bounds: list[float], rates: list[float], edges, v: float, first_x: float = 0.0) -> list[dict]:
    """Where the sections lie. ``bounds``: the song's 8-beat section times (as wb_v3 uses them), ``rates``: the presses
    a second asked of each. A slot starts and ends on a tick at which the player must be standing on the ground."""
    beat = (bounds[-1] - bounds[0]) / (8 * (len(bounds) - 1))
    cuts = [BEATS_LEAD + BEATS_SLOT * k for k in range(SECTIONS + 1)]
    ticks = [int(round(240 * beat * c)) for c in cuts]
    out = []
    for k in range(SECTIONS):
        a, b = cuts[k] / 8, cuts[k + 1] / 8                           # in 8-beat sections
        w = [max(0.0, min(b, i + 1) - max(a, i)) for i in range(len(rates))]
        rate = float(np.dot(w, rates) / sum(w))
        x0 = math.ceil((first_x + v * ticks[k] / 240 + RUN_UP) / B - 1e-9) * B
        out.append({"section": k, "ticks": [ticks[k], ticks[k + 1]], "t": [round(ticks[k] / 240, 3), round(ticks[k + 1] / 240, 3)],
                    "stand_x": first_x + v * ticks[k] / 240, "end_x": first_x + v * ticks[k + 1] / 240, "x0": x0,
                    "room": first_x + v * ticks[k + 1] / 240 - x0,             # up to where the next run-up begins
                    "asked_presses_per_s": round(rate, 3), "level": M.bucket(rate, edges)})
    return out


def header() -> list[str]:
    """The 13 words the model is given: a normal cube section that starts with the player standing on the ground at a
    block's edge. FIX:00 is what 137 of the 148 such training sections say; the level itself is saved with the two
    fixes on, as all levels tried in the game were (they concern gravity portals and round hitboxes only)."""
    return ["START", f"BAND:{BAND}", f"SPEED:{SPEED}", "MINI:0", "FLIP:0", "FIX:00", "PHASE:0", "SPAWN", *CS.number(15.0),
            "LENGTH", *CS.number(LENGTH_BLOCKS * B)]


# ---------------------------------------------------------------- the model writes
def load_model():
    p, cfg, vocab, _info = M.load(LE.RUN / "lm_100.npz")
    unknown = [w for w in header() if w not in vocab.at]
    if unknown:
        raise SystemExit(f"the request holds words the model does not know: {unknown}")
    return p, cfg, vocab


def write_one(model, slot: dict, seed: int, k: int) -> dict:
    p, cfg, vocab = model
    t0 = time.time()
    g = M.write(M.lm_writer(p, cfg, vocab, M.condition(BAND, slot["level"])), header(), vocab,
                np.random.default_rng([seed, slot["section"], k]), TEMPERATURE, TOP_P, LE.CAP)
    return {"section": slot["section"], "candidate": k, "seed": [seed, slot["section"], k], "level": slot["level"],
            "write_seconds": round(time.time() - t0, 2), **g}


# ---------------------------------------------------------------- words -> objects of the level
def trace(tokens, types) -> list[dict]:
    """One entry a phrase: its words and what the frozen renderer draws for it, found by drawing the sentence up to
    this phrase and up to the one before. All entries together are exactly ``render(tokens)``."""
    head, out = list(tokens[:M.HEADER]), []
    so_far, words = CS.render(head + ["END"], types, CS.CHOSEN), []
    for q in M.phrases(tokens):
        if q == ["END"]:
            break
        words += q
        now = CS.render(head + words + ["END"], types, CS.CHOSEN)
        new = {}
        for part in ("rects", "objects"):
            old = Counter(json.dumps(x) for x in so_far[part])
            new[part] = []
            for x in now[part]:
                key = json.dumps(x)
                if old[key] > 0:
                    old[key] -= 1
                else:
                    new[part].append(x)
        out.append({"phrase": len(out), "words": q, "kind": family(q), **new})
        so_far = now
    return out


def family(phrase: list[str]) -> str:
    what = phrase[0][2:]
    if phrase[0].startswith("S:"):
        return what
    if "EVERY" in phrase:
        return "bed"
    return "spike" if what.startswith(("hazard", "saw")) else what.split(":")[0]


def tiles(rect, dx: float) -> list:
    """A solid as ordinary blocks, none larger than a block (``copy.rect_objects``: stretched blocks let the player
    fall through in the game, playtests/2026-11-30_copy_mode.md)."""
    from gdmaker.generate.copy import rect_objects
    a, b, c, d = rect
    return rect_objects(a + dx, b, c + dx, d)


def objects_of(phrases: list[dict], dx: float) -> list[tuple]:
    """(object of the level, phrase number) for everything the phrases draw, moved right by ``dx``. Nothing else."""
    from gdmaker.ir.model import LevelObject
    out = []
    for p in phrases:
        out += [(o, p["phrase"]) for r in p["rects"] for o in tiles(r, dx)]
        out += [(LevelObject(int(o[0]), float(o[1]) + dx, float(o[2]), float(o[3]), bool(o[4]), bool(o[5]),
                             tuple((str(k), str(v)) for k, v in o[6])), p["phrase"]) for o in p["objects"]]
    return out


def reach(sec: dict) -> tuple[float, float]:
    """Leftmost and rightmost thing the section draws."""
    xs = [v for r in sec["rects"] for v in (r[0], r[2])] + [o[1] + s * 15.0 for o in sec["objects"] for s in (-1, 1)]
    return (min(xs), max(xs)) if xs else (0.0, 0.0)


# ---------------------------------------------------------------- gates
def before_playing(row: dict, types, room: float) -> tuple[dict | None, str | None]:
    """(the drawn section, None) or (it or None, why the candidate is thrown away without being played)."""
    from gdmaker.ir import taxonomy
    if not row["ended"]:
        return None, f"no_end: no END within {LE.CAP} words"
    try:
        sec = CS.render(row["tokens"], types, CS.CHOSEN)
    except (CS.TokenError, ValueError, KeyError, IndexError) as e:
        return None, f"unreadable: {type(e).__name__}: {e}"[:160]
    if any(not all(map(math.isfinite, r)) for r in sec["rects"]):
        return None, "unreadable: a size that is no number"
    lo, hi = reach(sec)
    if lo < -BEFORE or hi > room:
        return sec, f"outside_its_slot: draws from {lo:.0f} to {hi:.0f}, room from {-BEFORE:.0f} to {room:.0f}"
    cats = {taxonomy.category(int(o[0])) for o in sec["objects"]}
    odd = sorted(c for c in cats if c not in ("hazard", "pad", "orb"))
    if odd:
        return sec, f"holds_a_portal: {odd}"
    keys = sorted({str(k) for o in sec["objects"] for k, _v in o[6]} & BANNED_KEYS)
    if keys:
        return sec, f"unsupported_key: {keys}"
    return sec, None


def play(level, goal: float, ticks: int) -> dict:
    """One search on the section with its run-up, its presses made comfortable and turned into 4-tick taps, then every
    tap measured. ``ticks``: when the next section begins; the player must stand on the ground by then."""
    from gdmaker import playability, sim
    _c, fast, _l, _s = sim._gdgen()
    built = sim._build(level)
    t0 = time.time()
    res = fast.FastSimulator(built).find_path(goal_x=goal, max_ticks=int(goal) + 2400, input_period=1, max_frontier=4000,
                                              time_limit=SEARCH_S, bucket=True)
    if not res.passed:
        why = "search_timeout" if time.time() - t0 >= SEARCH_S * 0.98 else "no_route"
        return {"failed": f"{why}: reached x {res.max_x:.0f} of {goal:.0f}", "max_x": round(float(res.max_x), 1)}
    raw = list(res.inputs)
    eng = playability._Engine(level, "cpp", built=built)
    com = playability.comfortable(level, raw, goal_x=goal, engine="cpp", built=built)
    out, taps = {"failed": "route_does_not_replay"}, None
    for how in ("comfortable", "search", "centred"):
        if how == "centred":
            inputs = centred(eng, taps, goal) if taps else None
        else:
            inputs = raw if how == "search" else list(com[0]) if com is not None and com[2] else None
        if inputs is None:
            continue
        now, short = as_taps(level, eng, built, inputs, goal, ticks, how == "centred")
        out, taps = {**now, "how": how}, short or taps
        if out["failed"] is None:
            break
    out["search_seconds"] = round(time.time() - t0, 2)
    return out


def as_taps(level, eng, built, inputs: list[bool], goal: float, ticks: int, already: bool) -> tuple[dict, list[bool] | None]:
    """(the verdict on a route with every press made a 4-tick tap, those taps if they live). ``already``: they are taps."""
    from gdmaker.learned import song_v2 as S
    import s7_tap_windows as T
    if not already:
        run = E.run(eng, built, inputs, goal)
        if not run["alive"]:
            return {"failed": "route_does_not_replay"}, None
        inputs = E.acting_taps(run, inputs)
        if inputs is None:
            return {"failed": "taps_too_close: two jumps leave no released tick between them", "playable": True}, None
    taps = [bool(h) for h in inputs]
    while taps and not taps[-1]:
        taps.pop()
    if len(taps) > ticks:
        return {"failed": "press_after_the_slot", "playable": True}, None
    full = taps + [False] * (ticks - len(taps))
    alive, last = S.run_to_end(level, full)
    if not alive:
        return {"failed": "dies_with_4_tick_taps", "playable": True}, None
    m = T.measure(level, full, goal_x=goal, engine="cpp")
    s = m["summary"]
    out = {"playable": True, "inputs": full, "run": E.run(eng, built, full, goal), "all_4_tick_taps_status": m["baseline"]["status"],
           "required_presses": s["required_cube_presses"], "optional_presses": s["optional_cube_presses"],
           "hold_only_presses": s["hold_only_presses"], "taps_under_17_ticks": s["taps_under_17_ticks"],
           "tap_window_min_ms": s["tap_window_min_ms"], "tap_windows_ms": [r.get("tap_ms") for r in m["rows"] if r["class"] != "optional"],
           "end": [round(float(last[0]), 3), round(float(last[1]), 2), *last[2:]]}
    out["failed"] = after_playing(out, S.resting(last, SPEED))
    return out, full


def centred(eng, taps: list[bool], goal: float) -> list[bool]:
    """The same jumps, each tap moved to the middle of the range of starts that keeps the player alive, left to right,
    twice. The search presses at the last tick of a platform; a player does not. The level is not touched."""
    import s7_tap_windows as T
    taps = list(taps)
    for _ in range(2):
        for i in range(len(E.presses_of(taps))):
            r = T._Run(eng, taps, goal)
            w = r.window(i)
            if w["class"] != "tap":
                continue
            a, b = r.presses[i]
            to = a + (w["late_ticks"] - w["early_ticks"]) // 2
            taps[a:b] = [False] * (b - a)
            taps[to:to + E.TAP] = [True] * E.TAP
    return taps


def after_playing(p: dict, at_rest: bool) -> str | None:
    if p["all_4_tick_taps_status"] != "alive":
        return "dies_with_4_tick_taps"
    if not at_rest:
        return "not_a_resting_cube_at_the_end"
    if p["required_presses"] < 1:
        return "no_press_needed"
    if p["hold_only_presses"]:
        return f"hold_only_presses: {p['hold_only_presses']}"
    if p["taps_under_17_ticks"]:
        return f"taps_under_17_ticks: {p['taps_under_17_ticks']}"
    return None


def id_tier(ids) -> int:
    """0: every object was checked in the game; 1: allow-listed, some unchecked; 2: some are not even allow-listed."""
    from gdmaker.ir import taxonomy
    ids = set(ids)
    return 0 if ids <= CS.VERIFIED_IDS else 1 if all(taxonomy.is_allowed(i) for i in ids) else 2


def near_route(phrases: list[dict], run: dict, dx: float) -> list[dict]:
    """The phrases that draw something within five blocks of the player's path (the rest is scenery)."""
    band = E.band_of(run)

    def close(a, c, lo, hi):
        p, q = band.bounds(a + dx - 15.0, c + dx + 15.0)
        return hi >= p - E.CORRIDOR and lo <= q + E.CORRIDOR
    return [p for p in phrases if any(close(r[0], r[2], r[1], r[3]) for r in p["rects"])
            or any(close(o[1], o[1], o[2], o[2]) for o in p["objects"])]


def judge(row: dict, slot: dict, types) -> dict:
    """Everything about one candidate: kept for the log whether it passes or not."""
    from gdmaker.learned import song_v2 as S
    out = {k: row[k] for k in ("section", "candidate", "seed", "level", "write_seconds", "supplied_by_code")}
    out.update(words=len(row["tokens"]), sampled_words=row["sampled"], passes=False, valid=False, playable=False)
    sec, why = before_playing(row, types, slot["room"])
    if sec is None:
        return {**out, "failed": why}
    phrases = trace(row["tokens"], types)
    dx = slot["x0"] - slot["stand_x"]
    objs = [o for o, _ in objects_of(phrases, dx)]
    out.update(valid=True, inventory=dict(Counter(p["kind"] for p in phrases)), structures=len(phrases), objects=len(objs),
               ids=dict(sorted(Counter(o.id for o in objs).items())), draws_from_to=[round(v, 1) for v in reach(sec)])
    out["id_tier"] = id_tier(out["ids"])
    if why:
        return {**out, "failed": why}
    level = S._level(objs, SPEED)
    goal = dx + max(sec["length"], reach(sec)[1]) + 15.0
    p = play(level, goal, slot["ticks"][1] - slot["ticks"][0])
    run, inputs = p.pop("run", None), p.pop("inputs", None)
    out.update(p)
    if run is not None:
        near = near_route(phrases, run, dx)
        feet = [y - 15.0 for y in run["y"]]
        stays = A.stands(run["x"], feet, [[r[0] + dx, r[1], r[2] + dx, r[3]] for r in sec["rects"]])
        tops = sorted({round(s[2]) for s in stays})
        land = [LE.floor_under([[r[0] + dx, r[1], r[2] + dx, r[3]] for r in sec["rects"]], s[0], s[2]) for s in stays[1:]]
        out.update(near_route=dict(Counter(q["kind"] for q in near)), kinds_near_route=sorted({q["kind"] for q in near} & set(FAMILIES)),
                   floor_heights=sum(i == 0 or b - tops[i - 1] > 2 for i, b in enumerate(tops)), pads_orbs_used=len(run["used"]),
                   landings_under_a_block=sum(v < B for v in land), highest_floor_blocks=round(max(tops) / B, 2) if tops else 0.0)
        out["press_ticks"] = [a for a, _ in E.presses_of(inputs)]
        out["passes"] = out["failed"] is None
    return out


# ---------------------------------------------------------------- is it a copy?
class Copies:
    """TASK-016's word comparison with the sections it trained on, and TASK-015's near-copy rule against every training
    section of the dataset (a wider net than what the model saw)."""

    def __init__(self):
        vocab, ex = LE.load(("fit",))
        self.lib = M.Library([(e.key, vocab.decode(e.ids)) for e in ex["fit"]], vocab)
        self.pics = {}
        with gzip.open(A.INDEX, "rt", encoding="utf-8") as f:            # one section at a time: all of them are 600 MB
            for line in f:
                r = json.loads(line)
                if r["split"] == "train":
                    self.pics[E.key(r)] = A.windows(r)

    def look(self, tokens, sec: dict) -> dict:
        w = A.windows({**sec, "x0": 0.0})
        alike = {k: A.alike(w, v)[0] for k, v in self.pics.items()}
        best = max(alike, key=alike.get)
        return {**self.lib.compare(tokens), "picture_nearest": best, "picture_same": round(alike[best], 4),
                "near_copy_of": next((k for k, v in self.pics.items() if A.is_near_duplicate(w, v)), None)}


# ---------------------------------------------------------------- the choice
RULE = ("among the candidates that pass every gate and copy no training section: first those whose objects were all checked in the "
        "game, then allow-listed ones, then the rest; inside that group the most different kinds of structure near the route "
        f"({', '.join(FAMILIES)}), then the most floor heights stood on, then the most required presses, then the lowest number")


def rank_key(r: dict) -> tuple:
    return (r["id_tier"], -len(r["kinds_near_route"]), -r["floor_heights"], -r["required_presses"], r["candidate"])


def choose(rows: list[dict]) -> int | None:
    """The candidate number, or None: then the section has no level, and nothing is put in its place."""
    ok = [r for r in rows if r["passes"] and not (r.get("copy") or {}).get("near_copy_of")]
    return min(ok, key=rank_key)["candidate"] if ok else None


def account(rows: list[dict]) -> dict:
    """Where the candidates of a section went. The numbers add up to all of them."""
    why = Counter("near_copy" if r["passes"] and (r.get("copy") or {}).get("near_copy_of") else "passed" if r["passes"]
                  else r["failed"].split(":")[0] for r in rows)
    return {"sampled": len(rows), "passed": why["passed"], "thrown_away": {k: v for k, v in why.most_common() if k != "passed"},
            "readable": sum(r["valid"] for r in rows), "a_way_through": sum(r["playable"] for r in rows)}


# ---------------------------------------------------------------- running
def request_slots() -> tuple[list[dict], dict]:
    """The slots, from wb_v3's section times and the paces it aimed at."""
    import wb_v2_eval as W
    from gdmaker.ir import taxonomy
    from gdmaker.learned import song_v2 as S
    ctx = W.context([SONG], music=False, model=False)
    reqs = ctx["requests"][SONG][:8]
    rates = [W.pace_target(r["cond"], r["end"] - r["start"]) / (r["end"] - r["start"]) for r in reqs]
    edges = LE.read_json(LE.OUT / "cohort_manifest.json")["local_difficulty"]["edges"]
    v = taxonomy.UNITS_PER_SECOND[SPEED]
    bounds = [reqs[0]["start"]] + [r["end"] for r in reqs]
    return slots(bounds, rates, edges, v, S.start_x(SPEED)), {"wb_v3_section_bounds_s": bounds, "wb_v3_asked_presses_per_s": [round(r, 3) for r in rates],
                                                               "difficulty_edges": edges}


def settings() -> dict:
    return {"model": "runs/learned/cube_struct_lm_v1/lm_100.npz", "candidates_a_section": N, "temperature": TEMPERATURE, "top_p": TOP_P,
            "seeds": SEEDS, "sections": SECTIONS, "lead_in_beats": BEATS_LEAD, "slot_beats": BEATS_SLOT, "run_up_units": RUN_UP,
            "length_blocks": LENGTH_BLOCKS, "workers": WORKERS, "header": header(), "search_seconds": SEARCH_S, "choice": RULE, "routes_tried": ["comfortable", "search", "centred taps"],
            "gates": ["ends and can be read", "draws nothing beyond its slot (one block before its start, up to the next run-up)", "no portal of any kind", "no unsupported key", "a way through exists",
                      "alive with every press as a 4-tick tap", "stands on the ground as a cube when the next section begins", "a press is needed",
                      "no press that only works held", "no tap under 17 ticks (70.8 ms)", "no near-copy of a training section (TASK-015's rule)"]}


FREEZE = OUT / "frozen_manifest.json"


def freeze(args) -> None:
    if FREEZE.exists() or (RUN / "build.jsonl").exists():
        raise SystemExit("frozen already, or the preview's seeds were drawn")
    LE.frozen()
    LE.save_json(FREEZE, {"schema": "gdmaker.cube_struct_lm_preview_freeze/1", "written": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                          "sha256": {f: E.sha(ROOT / "scripts" / f) for f in HERE}, "TASK_016_files_unchanged": True, "settings": settings(),
                          "slots": request_slots()[0]})
    print(FREEZE.read_text(encoding="utf-8"))


def frozen() -> dict:
    LE.frozen()
    man = LE.read_json(FREEZE)
    bad = [f for f in HERE if E.sha(ROOT / "scripts" / f) != man["sha256"][f]]
    if bad or man["settings"] != json.loads(json.dumps(settings())):
        raise SystemExit(f"changed since the freeze: {bad or 'settings'}")
    return man


_WORKER: dict = {}


def _start() -> None:
    _WORKER.update(model=load_model(), types=E.load_types())


def _work(job: tuple) -> tuple[dict, dict]:
    slot, seed, k = job
    row = write_one(_WORKER["model"], slot, seed, k)
    return row, judge(row, slot, _WORKER["types"])


def candidates(kind: str) -> tuple[list[dict], list[dict], list[dict], dict]:
    """(slots, sentences, judged rows, timing) of a seed set. Drawn and judged once; a second call reads the file."""
    slots_, about = request_slots()
    path, t0 = RUN / f"{kind}.jsonl", time.time()
    if path.exists():
        rows = E.lines(path)
        return slots_, [r["sentence"] for r in rows], [r["verdict"] for r in rows], {**about, "read_from": path.name}
    types, clock, low, sentences, judged = E.load_types(), {"workers": WORKERS}, E.memory()["ram_free_gb"], [], []
    with ProcessPoolExecutor(WORKERS, initializer=_start) as pool:
        for sentence, verdict in pool.map(_work, [(s, SEEDS[kind], k) for s in slots_ for k in range(N)]):
            sentences.append(sentence)
            judged.append(verdict)
            low = min(low, E.memory()["ram_free_gb"])
    clock["write_and_judge_seconds"] = round(time.time() - t0, 1)
    clock["lowest_free_ram_while_judging_gb"] = low
    t2, passing = time.time(), [i for i, r in enumerate(judged) if r["passes"]]
    if passing:
        copies = Copies()
        for i in passing:
            judged[i]["copy"] = copies.look(sentences[i]["tokens"], CS.render(sentences[i]["tokens"], types, CS.CHOSEN))
    clock.update(copy_seconds=round(time.time() - t2, 1), lowest_free_ram_gb=min(low, E.memory()["ram_free_gb"]))
    RUN.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps({"sentence": s, "verdict": v}) + "\n" for s, v in zip(sentences, judged)), encoding="utf-8")
    LE.save_json(RUN / f"{kind}_clock.json", clock)
    return slots_, sentences, judged, {**about, **clock}


def table(slots_, judged) -> None:
    for s in slots_:
        rows = [r for r in judged if r["section"] == s["section"]]
        print(f"section {s['section']} {s['t']} {s['level']}: {account(rows)} -> {choose(rows)}")
        for r in sorted((r for r in rows if r["passes"]), key=rank_key):
            print("   ", r["candidate"], "tier", r["id_tier"], r["ids"], "near", r["near_route"], "floors", r["floor_heights"], "presses",
                  r["required_presses"], "min", r["tap_window_min_ms"], "jac", r["copy"]["jaccard"], "copy", r["copy"]["near_copy_of"], r["how"])


def dev(args) -> None:
    slots_, _s, judged, about = candidates("dev")
    table(slots_, judged)
    print(about, E.memory())


# ---------------------------------------------------------------- the level
def music(times: list[float], span) -> dict:
    """The presses against the song, next to what random moments would reach. A measurement, not a claim: no audio went
    into the model."""
    import wb_v2_eval as W
    tl, res = W.timeline(SONG, MUSIC), {}
    for g, grid in (("beat", "beats"), ("half_beat", "half_beats"), ("onset", "onset_times"), ("accent", "accents")):
        o = W.offsets(times, tl[grid], span)
        signed = o.pop("signed_ms")
        o["median_signed_ms"] = round(float(np.median(signed)), 1) if signed else None
        res[g] = o
    return res


def same_objects(a, b) -> bool:
    key = lambda o: (o.id, round(o.x, 2), round(o.y, 2), round(o.rotation) % 360, o.flip_x, o.flip_y)  # noqa: E731
    return Counter(map(key, a)) == Counter(map(key, b))


def rehearse(args) -> int:
    """``build`` on the development seeds, into a scratch folder: finds faults before the preview's seeds are drawn."""
    return join("dev", RUN / "rehearsal", {"settings": settings(), "note": "rehearsal on development seeds"})


def build(args) -> int:
    man = frozen()
    code = join("build", PREVIEW, man)
    copy = OUT / NAME
    copy.mkdir(parents=True, exist_ok=True)
    for f in PREVIEW.iterdir():
        if f.is_file():
            shutil.copyfile(f, copy / f.name)
    return code


def join(kind: str, to: Path, man: dict) -> int:
    from gdmaker import playability, sim
    from gdmaker.export import SongRef, read_gdlvl, write_gdlvl
    from gdmaker.ir import taxonomy
    from gdmaker.ir.checks import UNSUPPORTED_GAMEPLAY_KEYS
    from gdmaker.learned import song_v2 as S
    from gdmaker.validate import validate_quick
    import s7_tap_windows as T
    t0, mem = time.time(), E.memory()
    slots_, sentences, judged, about = candidates(kind)
    table(slots_, judged)
    types, placed, taps, sections, missing = E.load_types(), [], [False] * slots_[0]["ticks"][0], [], []
    for s in slots_:
        k, rows = s["section"], [r for r in judged if r["section"] == s["section"]]
        c = choose(rows)
        entry = {**s, "yield": account(rows), "chosen": c, "candidates": rows}
        sections.append(entry)
        inputs = [False] * (s["ticks"][1] - s["ticks"][0])
        if c is None:
            missing.append(k)
            taps += inputs
            continue
        row = next(r for r in rows if r["candidate"] == c)
        tokens = next(q for q in sentences if (q["section"], q["candidate"]) == (k, c))["tokens"]
        phrases = trace(tokens, types)
        got = objects_of(phrases, s["x0"])
        placed += [(o, k, q) for o, q in got]
        for a in row["press_ticks"]:
            inputs[a:a + E.TAP] = [True] * len(inputs[a:a + E.TAP])
        taps += inputs
        lo, hi = row["draws_from_to"]
        entry["from_the_model"] = {"request_words_given": M.HEADER, "words_written": row["sampled_words"], "structures": len(phrases),
                                   "inventory": row["inventory"], "x": [s["x0"] + lo, s["x0"] + hi], "tokens": tokens,
                                   "phrases": [{q: p[q] for q in ("phrase", "kind", "words")} for p in phrases]}
        begins, ends = s["x0"] + min(lo, 0.0), s["x0"] + max(hi, LENGTH_BLOCKS * B)      # the span the model was given and drew in
        entry["from_the_code"] = {"flat_runway_before_blocks": round((begins - (sections[-2]["model_span_x"][1] if len(sections) > 1 and
                                                                                sections[-2].get("model_span_x") else 0.0)) / B, 2),
                                  "obstacles_added": 0, "obstacles_moved_or_removed": 0,
                                  "solids_cut_into_blocks": sum(len(p["rects"]) for p in phrases),
                                  "blocks_they_became": sum(o.id == 1 for o, _ in got)}
        entry["model_span_x"] = [begins, ends]
        entry["empty_blocks_the_model_left"] = {"before_its_first_structure": round((s["x0"] + lo - begins) / B, 2),
                                                "after_its_last": round((ends - s["x0"] - hi) / B, 2)}
    chosen = [e for e in sections if e["chosen"] is not None]
    edges = [(0.0, chosen[0]["from_the_model"]["x"][0])] if chosen else []
    edges += [(a["from_the_model"]["x"][1], b["from_the_model"]["x"][0]) for a, b in zip(chosen, chosen[1:])]
    report = {"schema": "gdmaker.cube_struct_lm_preview/1", "frozen_manifest": man, "song": SONG, "song_id": SONG_ID, "requests": about,
              "sections": sections, "sections_without_a_passing_candidate": missing, "flat_stand_ins": 0, "code_invented_obstacles": 0,
              "blocks_between_structures_at_the_joins": [round((b - a) / B, 2) for a, b in edges], "memory_start": mem,
              "in_game": "not played; simulator statements only", "actual_player_feedback": "unplayed"}
    to.mkdir(parents=True, exist_ok=True)
    if missing:
        report["blocker"] = f"sections {missing} have no passing candidate in {N}; no level is written and nothing stands in"
    else:
        level = S._level([o for o, _k, _q in placed], SPEED)
        path = write_gdlvl(level, to / f"{NAME}.gdlvl", name="gdmaker lm100 30s", song=SongRef(custom_id=SONG_ID))
        top, saved = read_gdlvl(path)                                    # from here on only what is on the disk
        goal = saved.length_x + sim.GOAL_MARGIN
        past = int(max(0.0, goal - slots_[-1]["end_x"]) / taxonomy.UNITS_PER_SECOND[SPEED] * 240) + 240
        tr = sim.replay(saved, taps, extra_ticks=past)
        rest = []
        for s in slots_[1:] + [{"ticks": [slots_[-1]["ticks"][1]], "stand_x": slots_[-1]["end_x"]}]:
            alive, last = S.run_to_end(saved, taps[:s["ticks"][0]])
            rest.append(bool(alive and S.resting(last, SPEED) and abs(last[0] - s["stand_x"]) < 0.05))
        used = Counter(o.id for o in saved.objects)
        extra_ids = frozenset(i for i in used if not taxonomy.is_allowed(i))
        extra_keys = frozenset(q for o in saved.objects for q, _ in o.extra) & UNSUPPORTED_GAMEPLAY_KEYS
        val = validate_quick(saved, band="sm", expected_route=None, extra_ids=extra_ids, extra_keys=extra_keys)
        m = T.measure(saved, taps, goal_x=goal)
        sm, solids = m["summary"], [o for o in saved.objects if taxonomy.category(o.id) == "solid"]
        times = [round(a / 240.0, 4) for a, _ in playability.press_intervals(taps)]
        span = (0.0, slots_[-1]["t"][1])
        cats = Counter(taxonomy.category(o.id) for o in saved.objects)
        ok = bool(not tr.dead and tr.end.x >= goal)
        report.update({
            "blocker": None, "file": str(path.relative_to(ROOT)).replace("\\", "/"), "level_sha256": E.sha(path), "song_id_in_file": int(top["k45"]),
            "objects": len(saved.objects), "same_objects_as_the_model_drew": same_objects(saved.objects, [o for o, _k, _q in placed]),
            "object_ids": dict(sorted(used.items())), "object_categories": dict(cats),
            "largest_block_scale": round(max(max(S.scales(o)) for o in solids), 4) if solids else None,
            "blocks_smaller_than_a_block": sum(min(S.scales(o)) < 1.0 for o in solids),
            "scaled_spikes_pads_orbs": sum(S.scales(o) != (1.0, 1.0) for o in saved.objects if taxonomy.category(o.id) != "solid"),
            "object_classes_never_checked_in_game": {str(i): {"count": used[i], "what": taxonomy.category(i), "allow_listed": taxonomy.is_allowed(i)} for i in sorted(used) if i not in CS.VERIFIED_IDS},
            "seconds_of_song": list(span), "length_blocks": round(saved.length_x / B, 1), "section_starts_s": [s["t"][0] for s in slots_],
            "replay_from_disk": {"alive": not tr.dead, "end_x": round(tr.end.x, 1), "goal_x": round(goal, 1), "past_the_goal": ok, "death_x": tr.death_x,
                                 "presses": len(times), "stands_on_the_ground_at_every_join": all(rest), "joins": rest},
            "sim_playable": bool(val.playable), "validator": {"band": "sm", "verdict": val.verdict, "reasons": val.reasons, "violations": val.violations},
            "short_tap": {"all_presses_as_4_tick_taps": m["baseline"]["status"],
                          **{q: sm.get(q) for q in ("required_cube_presses", "optional_cube_presses", "ordinary_taps_compared", "tap_window_min_ms",
                                                    "tap_window_median_ms", "taps_under_17_ticks", "hold_only_presses")},
                          "rows": [{q: r.get(q) for q in ("index", "tick", "t_s", "x", "class", "tap_ms", "own_obstacle_ms", "passes")} for r in m["rows"]]},
            "passes_playtest_checks": bool(ok and m["baseline"]["status"] == "alive" and sm["taps_under_17_ticks"] == 0 and sm["hold_only_presses"] == 0),
            "press_times_s": times, "music": {"what": "a measurement only: the model has no audio input", "presses": music(times, span)}})
        np.savez_compressed(to / "route.npz", inputs=np.array(taps, bool), objects_section=np.array([k for _o, k, _q in placed]))
    report.update(memory_end=E.memory(), seconds=round(time.time() - t0, 1))
    LE.save_json(to / "joined_report.json", report)
    print(json.dumps({k: v for k, v in report.items() if k not in ("sections", "frozen_manifest", "short_tap", "press_times_s")}, indent=1, default=float))
    print("short tap", {k: v for k, v in (report.get("short_tap") or {}).items() if k != "rows"})
    return 2 if missing else 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=("dev", "rehearse", "freeze", "build"))
    sys.exit(globals()[(args := ap.parse_args()).command](args))
