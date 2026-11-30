r"""Index of real sections in a portal mode (ship, UFO, wave, ball, spider, robot) that copy mode may paste.

The cube index (build_copy_index.py) joins pieces where the player stands. In the other modes a stretch starts at
a portal, and for most of them the portal fixes the corridor the game plays the mode in: bottom = the portal's y
minus half the corridor, rounded down to a block, never below the ground; ship, UFO and wave 10 blocks high, ball
8, spider 9; the robot has none [REPORTED gd-levelgen sim/collide.py ``_corridor``, sim/physics.py
CORRIDOR_HEIGHT, from the 2.2081 binary]. So these sections are copied whole and laid by their corridor.

Kept per mode (``--mode``):
- the mode at 1x, normal size and gravity, eligible in the section dataset, ``--min-seconds`` to ``--max-seconds``;
- the corridor is known: the portal that opened the part is in an eligible section and not in free mode
  (robot: the section starts at its portal and the portal stands on the ground);
- objects cleaned as for the cube index (allow-listed hitbox twins only, no portal inside, ...);
- **only what lies inside the corridor is kept** (rectangles are clipped to it): the player cannot leave it;
- flying modes: the tightest squeeze (gdmaker.metrics.flying_gaps) is at least the band's limit
  (``sm``: ship 2.0, UFO 2.5, wave 3.0 blocks); at least ``--min-items`` rectangles or objects;
- **shown to be passable as drawn:**
  - ship, UFO, wave, robot: with ``--fly`` a section that starts at its portal is searched from the portal's
    height (narrow search: 1,000 states, input free every 4 ticks). A search that does not pass says nothing
    (CLAUDE.md): the section is left out, not called impossible. Sections that continue a part cannot be started
    in their corridor at another height and are taken on trust (ship, UFO, wave only);
  - ball, spider, robot are tap modes: after the search their presses are re-timed the comfortable way
    (playability.comfortable) and every required press must tolerate ``--min-window-ms`` (70 = band ``sm``).
    The section dataset had played ball and spider sections already, but mostly from another height than the
    portal's, which gives the simulator another corridor; only 47 ball and 3 spider sections could be taken
    from it, so they are flown again here.

Output: data/sections/<name>/copy_index_<mode>.json.gz (git-ignored, never redistributed). Per section: source
level and labels, ``bottom`` (level y of the corridor's bottom in the source level; 0 for the robot), rectangles
and objects in source coordinates (x from the section start), ``gap_blocks`` (flying modes), ``verified``
("flown", "dataset" or "trust").

Usage:  .venv\Scripts\python.exe -I scripts\build_mode_index.py --name s1 --mode ship --fly --time-limit 20
"""
from __future__ import annotations

import argparse
import gzip
import json
import math
import sys
import time
from collections import Counter
from multiprocessing import Pool
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from build_copy_index import GRAVITY_FLIPPERS, clean_objects, hitbox_twins  # noqa: E402
from gdmaker.ir import taxonomy  # noqa: E402

# mode: (portal object id, corridor height in units or None, tightest squeeze allowed in blocks or None, how it
# is shown to be passable). Corridor heights: gd-levelgen sim/physics.py CORRIDOR_HEIGHT; squeezes: band sm.
MODES = {
    "ship": (13, 300.0, 2.0, "fly"), "ufo": (111, 300.0, 2.5, "fly"), "wave": (660, 300.0, 3.0, "fly"),
    "ball": (47, 240.0, None, "fly"), "spider": (1331, 270.0, None, "fly"), "robot": (745, None, None, "fly"),
}
TIMED = {"ball", "spider", "robot"}       # tap modes: every required press must tolerate --min-window-ms
ROBOT_TOP = 450.0             # robot sections have no corridor: content above 15 blocks is left out


def corridor_bottom(portal_y: float, height: float) -> float:
    """Level y of the corridor's bottom for a mode portal at level y ``portal_y`` (world y = level y + 90)."""
    return max(90.0, math.floor((portal_y + 90.0 - height / 2) / 30.0) * 30.0) - 90.0


def candidates(folder: Path, twins: dict[int, int], args, why: Counter):
    mode = args.mode
    portal_id, height, min_gap, how = MODES[mode]
    for part in sorted(folder.glob("part-*.jsonl.gz")):
        with gzip.open(part, "rt", encoding="utf-8") as f:
            for line in f:
                lvl = json.loads(line)
                if "error" in lvl:
                    continue
                source = int(lvl.get("copied_id") or 0) or int(lvl["level_id"])
                fix = (bool(lvl["settings"]["fix_gravity_bug"]), bool(lvl["settings"]["fix_radius_collision"]))
                portal_y, prev_end, prev_key = None, None, None      # the portal that opened the current ship part
                for sec in lvl["sections"]:
                    key = (sec["mode"], sec["speed"], sec["mini"], sec["upside_down"])
                    cont = prev_key == key and prev_end is not None and abs(prev_end - sec["x0"]) < 1.0
                    prev_end, prev_key = sec["x0"] + sec["length"], key
                    if sec["mode"] != mode:
                        portal_y = None
                        continue
                    if not cont:
                        portal_y = None
                    if sec["reasons"]:
                        if not cont:
                            portal_y = None                          # its objects are not stored: portal unknown
                        continue
                    portal = [o for o in sec["objects"] if o[0] == portal_id and o[1] <= 1.0]
                    if portal:
                        # key 111 = free mode (no corridor); the key is often present with value 0
                        portal_y = None if any(k == "111" and str(v) == "1" for k, v in portal[0][6]) else portal[0][2]
                        if portal_y is None:
                            why["free-mode portal"] += 1
                    if (sec["speed"], sec["mini"], sec["upside_down"]) != ("1x", False, False):
                        why["not 1x / normal size / normal gravity"] += 1
                        continue
                    if not (args.min_seconds <= sec["seconds"] <= args.max_seconds):
                        why["length"] += 1
                        continue
                    if portal_y is None:
                        why["corridor unknown (its portal is not in an eligible section)"] += 1
                        continue
                    if how == "dataset":                             # ball, spider: played when the dataset was built
                        presses = sec.get("presses") or []
                        if sec.get("sim") != "pass":
                            why[f"dataset: simulator {sec.get('sim', 'not run')}"] += 1
                            continue
                        # The dataset started the section at the height the player left the section before, or at
                        # the portal's; the simulator takes the corridor from that height. Kept when that is the
                        # corridor the portal gives.
                        if not portal or corridor_bottom(sec.get("spawn_y", -1e9) - 90.0, height) != corridor_bottom(portal_y, height):
                            why["dataset: not played in its portal's corridor"] += 1
                            continue
                        if presses and min(p[2] for p in presses) < args.min_window_ms:
                            why["a press tighter than the band"] += 1
                            continue
                    if height is None and (not portal or portal_y > 75.0):
                        why["robot: does not start at a portal on the ground"] += 1
                        continue
                    reason, objects = clean_objects(sec["objects"], twins, any_hazard=True, gravity_ok=True)
                    if reason:
                        why[reason.split(" (")[0]] += 1
                        continue
                    bottom = corridor_bottom(portal_y, height) if height else 0.0
                    top = bottom + (height or ROBOT_TOP)
                    rects = [[r[0], max(r[1], bottom), r[2], min(r[3], top)] for r in sec["rects"]
                             if r[3] > bottom and r[1] < top]
                    objects = [o for o in objects if bottom - 15.0 <= o[2] <= top + 15.0]
                    if len(rects) + len(objects) < args.min_items:
                        why["nothing to fly around"] += 1
                        continue
                    yield {
                        "key": f"{lvl['level_id']}:{sec['i']}", "level_id": int(lvl["level_id"]), "source": source,
                        "creator": lvl["creator"], "stars": lvl["stars"], "band": lvl["band"], "fix": fix,
                        "length": sec["length"], "seconds": sec["seconds"], "portal_y": portal_y,
                        "starts_at_portal": bool(portal),
                        "bottom": bottom, "rects": rects, "objects": objects, "mode": mode,
                        # anything in it that can turn gravity over (the generator then resets it after the section)
                        "gravity": mode in ("ball", "spider") or any(
                            taxonomy.category(o[0]) == "portal_gravity" or o[0] in GRAVITY_FLIPPERS for o in objects),
                        "presses": len(sec.get("presses") or []) if how == "dataset" else None,
                        "min_gap": min_gap, "time_limit": args.time_limit, "fly": args.fly and how == "fly",
                        "min_window": args.min_window_ms,
                        "how": how,
                    }


def fly(rec: dict) -> dict:
    """Tightest squeeze (flying modes), then, where asked, a simulator search from the portal's height."""
    from gdmaker import metrics, sim
    from gdmaker.data.sections import layout_level
    from gdmaker.ir.model import LevelObject
    mode = rec["mode"]
    sub = layout_level(rec, mode, "1x", fix_gravity_bug=rec["fix"][0], fix_radius_collision=rec["fix"][1])
    gap = None
    if rec["min_gap"] is not None:
        # the gap measure reads the corridor from a mode portal in the level
        probe = type(sub)(settings=sub.settings,
                          objects=[LevelObject(MODES[mode][0], 0.0, rec["portal_y"])] + list(sub.objects))
        gap = min((g.blocks for g in metrics.flying_gaps(probe) if g.mode == mode), default=10.0)
        if gap < rec["min_gap"] - 1e-6:
            return dict(rec, error="tighter than the band")

    def done(verified: str) -> dict:
        out = dict(rec, gap_blocks=None if gap is None else round(gap, 2), verified=verified)
        for k in ("min_gap", "time_limit", "fly", "how", "min_window"):
            out.pop(k)
        return out

    if rec["how"] == "dataset":
        return done("dataset")
    if mode in TIMED and not rec["starts_at_portal"]:
        return dict(rec, error="tap mode: does not start at its portal (cannot be timed alone)")
    if not rec["fly"] or not rec["starts_at_portal"]:
        # Not searched: the developer's call (2026-11-30) is to take sections of rated levels as passable and to
        # check the finished stretch instead (the generator validates every stretch it lays).
        return done("trust")
    _collide, fast, lvl, _search = sim._gdgen()
    header, objects = sub.sim_input()
    built = lvl.build_level(header, objects, triggers=False)
    built.spawn_y = rec["portal_y"] + 90.0
    goal = rec["length"]
    t0 = time.perf_counter()
    # Narrow search: 1,000 states with the input free to change every 4 ticks (60 times a second) passed 20 of 20
    # sampled ship sections in about 3 s each; 4,000 states at every tick passed none of them in 10 s
    # [VERIFIED 2026-11-30 probe]. A pass found this way is a real path; anything else here means "unknown".
    res = fast.FastSimulator(built).find_path(goal_x=goal, max_ticks=int(goal / 1.2) + 240, input_period=4,
                                              max_frontier=1000, time_limit=rec["time_limit"], bucket=True)
    if not res.passed:
        late = time.perf_counter() - t0 >= 0.95 * rec["time_limit"]
        return dict(rec, error="search ran out of time (unknown)" if late else "no way found with the quick search (unknown)")
    if mode in TIMED:
        # tap timing along a comfortable way of playing, as the validator measures it (D-017)
        from gdmaker import playability
        got = playability.comfortable(sub, list(res.inputs), goal_x=goal, built=built)
        presses = got[1].required() if got is not None else \
            playability.timing_windows(sub, list(res.inputs), goal_x=goal, built=built).required({mode})
        if presses and min(q.window_ms for q in presses) < rec["min_window"]:
            return dict(rec, error="a press tighter than the band")
        rec = dict(rec, presses=len(presses))
    return done("flown")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", default="s1")
    ap.add_argument("--min-seconds", type=float, default=1.5)
    ap.add_argument("--max-seconds", type=float, default=8.0)
    ap.add_argument("--mode", default="ship", choices=sorted(MODES))
    ap.add_argument("--min-window-ms", type=float, default=70.0)
    ap.add_argument("--min-items", type=int, default=4)
    ap.add_argument("--time-limit", type=float, default=10.0)
    ap.add_argument("--fly", action="store_true",
                    help="also search each section alone (slow: most ship searches run out of 10 s; off by default)")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--limit", type=int, default=0, help="only the first N candidates (a quick test)")
    ap.add_argument("--pending", type=int, nargs="*", default=[9, 61])
    args = ap.parse_args()
    folder = ROOT / "data" / "sections" / args.name
    twins = hitbox_twins(tuple(args.pending))
    why = Counter()
    todo = list(candidates(folder, twins, args, why))
    print(f"{len(todo)} candidates", flush=True)
    if args.limit:
        import random
        random.Random(0).shuffle(todo)                     # a quick test should not be the first file's levels only
        todo = todo[:args.limit]
    print(f"{len(todo)} to check", flush=True)
    out = []
    t0 = time.perf_counter()
    with Pool(args.workers) as pool:
        for n, rec in enumerate(pool.imap_unordered(fly, todo, chunksize=4), 1):
            if "error" in rec:
                why[rec["error"]] += 1
            else:
                why["kept"] += 1
                out.append(rec)
            if n % 200 == 0:
                print(f"  {n}/{len(todo)} checked, kept {len(out)}, {time.perf_counter() - t0:.0f} s", flush=True)
    out.sort(key=lambda r: r["key"])
    stats = {
        "sections": len(out), "levels": len({s["level_id"] for s in out}), "sources": len({s["source"] for s in out}),
        "hours": round(sum(s["seconds"] for s in out) / 3600, 2),
        "by_band": dict(Counter(s["band"] for s in out)),
        "verified": dict(Counter(s["verified"] for s in out)),
        # object classes in the kept sections that are not on the allow-list: hitboxes from the game's object
        # table, not checked in the game by us
        "pending_ids": sorted({int(o[0]) for s in out for o in s["objects"]} - set(taxonomy.allowlist())),
        "changes_gravity": sum(1 for s in out if s["gravity"]),
        "gap_blocks_median": (sorted(s["gap_blocks"] for s in out)[len(out) // 2]
                              if out and out[0]["gap_blocks"] is not None else None),
        "dropped": dict(why.most_common()), "seconds": round(time.perf_counter() - t0), "config": vars(args),
    }
    dest = folder / f"copy_index_{args.mode}.json.gz"
    with gzip.open(dest, "wt", encoding="utf-8") as f:
        json.dump({"schema": "gdmaker.copy_index_mode/1", "mode": args.mode, "stats": stats, "sections": out}, f, separators=(",", ":"))
    print(json.dumps(stats, indent=1))
    print(f"-> {dest}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
