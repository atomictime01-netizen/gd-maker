r"""Index of real cube sections that copy mode may paste into a generated level (M5 section copying, D-018).

Reads the finished section dataset (scripts/build_sections.py, data/sections/<name>/part-*.jsonl.gz) and keeps
the sections a generated level can take over as they are:

- cube, 1x, normal size, normal gravity; the simulator passed it from its stored layout;
- every required press tolerates at least ``--min-window-ms`` (70 = band ``sm``), or it needs no press at all;
- the player leaves it standing (the build cut it at a rest point), so the next section can start there;
- 1 to 8 s long; nothing above ``--max-height-blocks``;
- no portal inside it (a portal exactly at its start, which the player has already passed, is dropped), no
  gravity-flipping orb or pad, no teleport/passable/multi-activate keys;
- every hazard is a *hitbox twin* of an allow-listed spike (same size, same hitbox share in the game's object
  table, no radius), not rotated off the 90-degree grid and not scaled; it is written as that allow-listed
  spike. So the only object a copied section adds that no level of ours has used yet is the stretched block
  (one block per rectangle, scale keys 128/129), which the calibration level checks in the game.

Output: data/sections/<name>/copy_index.json.gz (git-ignored, never redistributed) with one record per section:
source level, its labels, layout (rectangles and objects, x from the section start, y = level height), presses
[x, window ms], entry and exit height. Prints what was dropped and why.

Usage:
    .venv\Scripts\python.exe -I scripts\build_copy_index.py --name s1
"""
from __future__ import annotations

import argparse
import gzip
import json
import sys
import time
from collections import Counter
from multiprocessing import Pool
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from gdmaker.ir import taxonomy  # noqa: E402

GROUND_Y = 105.0                 # world y of a cube standing on the ground [VERIFIED gd-levelgen collide.py:165]
# Orbs and pads that flip gravity: the next section would start upside down. [REPORTED GD wiki: blue orb/pad,
# green orb, green dash orb and the spider orb/pad change gravity]
GRAVITY_FLIPPERS = {84, 67, 1022, 1704, 3004, 3005}
BAD_KEYS = {"99", "111", "134", "51", "54", "345", "346", "347", "348", "349", "350", "351", "352", "353", "354", "443"}


def hitbox_twins(pending: tuple[int, ...] = ()) -> dict[int, int]:
    """{hazard id: allow-listed hazard id with exactly the same hitbox in the object table}.

    ``pending``: hazard classes taken in although their hitbox has not been checked in the game yet (the
    calibration level checks them; until it is played, levels that contain them say so in their report)."""
    allowed = [i for i, a in taxonomy.allowlist().items() if a.category == "hazard"] + list(pending)
    shape = {}
    for i in allowed:
        inf = taxonomy.info(i)
        shape[(inf.width, inf.height, tuple(inf.hitbox_mul))] = i
    out = {}
    for i, inf in taxonomy.object_table().items():
        if inf.category == "hazard" and not inf.radius:
            twin = shape.get((inf.width, inf.height, tuple(inf.hitbox_mul)))
            if twin is not None:
                out[i] = twin
    return out


def judge(sec: dict, twins: dict[int, int], args) -> tuple[str | None, dict | None]:
    """(reason it is dropped, None) or (None, the cleaned layout)."""
    if sec.get("sim") != "pass" or sec["mode"] != "cube":
        return "not a played cube section", None
    if (sec["speed"], sec["mini"], sec["upside_down"]) != ("1x", False, False):
        return "not 1x / normal size / normal gravity", None
    if not (args.min_seconds <= sec["seconds"] <= args.max_seconds):
        return "length", None
    presses = sec.get("presses") or []
    if presses and min(p[2] for p in presses) < args.min_window_ms:
        return "a press tighter than the band", None
    reason, objects = clean_objects(sec["objects"], twins)
    if reason:
        return reason, None
    return None, {"rects": sec["rects"], "objects": objects}


def clean_objects(raw: list, twins: dict[int, int], any_hazard: bool = False,
                  gravity_ok: bool = False) -> tuple[str | None, list]:
    """(reason the section is dropped, []) or (None, the objects a copy may contain): the portal that opened the
    section is left out, hazards are rewritten as their allow-listed hitbox twin, extras are dropped.

    ``any_hazard``: a hazard without an allow-listed twin is kept as it is (saw blades, other spikes) when the
    game's object table knows it. Its hitbox is the table's, not checked in the game by us: the level's report
    lists those classes as pending. ``gravity_ok``: gravity portals and gravity-flipping orbs and pads inside the
    section are kept (the mode stretches put the gravity back at their joins and at their end).
    Both are used by the mode indexes (build_mode_index.py; developer 2026-11-30: "use all sections")."""
    allowed = taxonomy.allowlist()
    objects = []
    for o in raw:
        oid, x, y, rot, fx, fy, extra = o
        cat = taxonomy.category(oid)
        if cat.startswith(("portal", "speed")):
            if x <= 1.0:
                continue                                   # the portal that started the section: already passed
            if gravity_ok and cat == "portal_gravity" and oid in allowed:
                objects.append([oid, x, y, rot, fx, fy, []])
                continue
            return "portal inside", []
        keys = {k for k, _ in extra}
        if keys & BAD_KEYS:
            return "teleport/passable/multi-activate key", []
        if cat == "hazard":
            twin = twins.get(oid)
            if twin is None and any_hazard and taxonomy.info(oid) is not None:
                twin = oid
            if twin is None:
                return f"hazard without an allow-listed twin ({oid})", []
            if rot % 90 != 0:
                return "hazard rotated off the 90-degree grid", []
            if keys & {"32", "128", "129"}:
                return "scaled hazard", []
            objects.append([twin, x, y, rot, fx, fy, []])
        elif cat in ("orb", "pad"):
            if oid in GRAVITY_FLIPPERS and not gravity_ok:
                return "gravity-flipping orb or pad", []
            if oid not in allowed:
                return f"orb/pad not on the allow-list ({oid})", []
            if keys & {"32", "128", "129"}:
                return "scaled orb or pad", []
            objects.append([oid, x, y, rot, fx, fy, []])
        else:
            return f"other object class {cat} ({oid})", []
    return None, objects


def replay(rec: dict) -> dict:
    """Play the section's stored comfortable presses on its cleaned layout, from its entry height, and record
    where the player stands with the button up (``rests``: [x from, x to, world y], merged runs of ticks).

    A copied piece may start and end at any such rest: standing still on a floor with the button released is the
    same state wherever the player came from, so the next piece can start there. [ASSUMPTION: the cube's spin
    angle and the sub-tick x phase do not matter; the validator replays every finished level anyway]"""
    from gdmaker import playability, sim
    from gdmaker.data.sections import layout_level
    _collide, _fast, lvl, _search = sim._gdgen()
    sub = layout_level(rec, "cube", "1x", fix_gravity_bug=rec["fix"][0], fix_radius_collision=rec["fix"][1])
    header, objects = sub.sim_input()
    built = lvl.build_level(header, objects, triggers=False)
    built.spawn_y = rec["spawn_y"]
    eng = playability._Engine(sub, "auto", built=built)
    st = eng.initial()
    goal = rec["length"]
    presses = sorted(rec["presses"])
    k, hold_left = 0, 0
    rests: list[list[float]] = []
    y_lo, y_hi = float("inf"), float("-inf")
    band: dict[int, list[float]] = {}                 # 30-unit column -> [lowest, highest] world y of the player
    # Pads: [x0, x1, world y0, world y1, touched, passed just above without touching]
    pads = []
    for o in rec["objects"]:
        if taxonomy.category(o[0]) == "pad":
            w, h = taxonomy.info(o[0]).hitbox
            pads.append([o[1] - w / 2, o[1] + w / 2, o[2] + 90.0 - h / 2, o[2] + 90.0 + h / 2, False, False])
    for _ in range(int(goal / 1.0) + 2000):
        x, dead, mode = eng.info(st)
        if dead:
            return dict(rec, error="the stored presses die on replay")
        if x >= goal:
            break
        y = float(eng.s.view(st)["y"]) if eng.name == "cpp" else float(st.y)
        y_lo, y_hi = min(y_lo, y), max(y_hi, y)
        col = band.setdefault(int(x // 30.0), [y, y])
        col[0], col[1] = min(col[0], y), max(col[1], y)
        for pad in pads:
            if x + 15.0 > pad[0] and x - 15.0 < pad[1]:
                if y - 15.0 <= pad[3] and y + 15.0 >= pad[2]:
                    pad[4] = True
                elif pad[3] < y - 15.0 <= pad[3] + SKIP_PAD_ABOVE:
                    pad[5] = True
        if hold_left == 0 and k < len(presses) and x >= presses[k][0] - 0.01:
            hold_left = max(1, int(presses[k][1]))
            k += 1
        held = hold_left > 0
        if not held and eng.on_ground(st):
            y = round(y, 1)
            if rests and abs(rests[-1][2] - y) < 0.05 and x - rests[-1][1] < 6.0:
                rests[-1][1] = round(x, 1)
            else:
                rests.append([round(x, 1), round(x, 1), y])
        st = eng.step(st, held)
        hold_left = max(0, hold_left - 1)
    else:
        return dict(rec, error="did not reach the end")
    if k < len(presses):
        return dict(rec, error="not every stored press was used")
    if any(skipped and not touched for *_box, touched, skipped in pads):
        return dict(rec, error="a pad the player has to jump over")
    rects, objects, dropped = within_reach(rec, band)
    # path_y: lowest and highest world y of the player's centre (105 = standing on the ground)
    # path_band: per 30-unit column from x = 0, the lowest and highest world y of the player's centre there
    cols = [band.get(c) or band[min(band, key=lambda k: abs(k - c))] for c in range(0, max(band) + 1)]
    return dict(rec, rects=rects, objects=objects, out_of_reach=dropped, rests=rests,
                path_y=[round(y_lo, 1), round(y_hi, 1)], path_band=[[round(lo, 1), round(hi, 1)] for lo, hi in cols])


# A pad counts as jumped over when the player's feet pass less than this far above it without touching it. Found
# in the first playtest of copy mode (RAIZHELL c7, 2026-11-30): a yellow pad under a block with hanging spikes;
# using the pad kills, the simulator jumped just before it. Fair in milliseconds, a trap for a player.
SKIP_PAD_ABOVE = 75.0
REACH = 75.0                  # units: content further than this above or below the player's path is left out


def within_reach(rec: dict, band: dict[int, list[float]]) -> tuple[list, list, int]:
    """Only what the player can touch. A rectangle or object is kept when, in some 30-unit column it covers (one
    column of slack each side), it comes within REACH of the band the player's centre passed through there
    (the player's own half-height, 15, is inside REACH). Real sections carry blocks and spikes far above or below
    the played path (lettering made of spikes, scenery built from solid blocks): on the comfortable path they are
    never touched, so by the developer's rule (every object has a gameplay purpose) they are not copied.
    [ASSUMPTION: 2.5 blocks of reach; the validator replays every finished level]"""
    if not band:
        return rec["rects"], rec["objects"], 0
    first, last = min(band), max(band)

    def near(x0: float, x1: float, y0: float, y1: float) -> bool:
        for c in range(int(x0 // 30.0) - 1, int(x1 // 30.0) + 2):
            lo, hi = band.get(min(max(c, first), last), (None, None))
            if lo is None:
                continue
            # world y = level y + 90
            if y1 + 90.0 >= lo - REACH and y0 + 90.0 <= hi + REACH:
                return True
        return False

    rects = [r for r in rec["rects"] if near(r[0], r[2], r[1], r[3])]
    objects = [o for o in rec["objects"] if near(o[1] - 15.0, o[1] + 15.0, o[2] - 15.0, o[2] + 15.0)]
    return rects, objects, len(rec["rects"]) - len(rects) + len(rec["objects"]) - len(objects)


def candidates(folder: Path, twins: dict[int, int], args, why: Counter):
    for part in sorted(folder.glob("part-*.jsonl.gz")):
        with gzip.open(part, "rt", encoding="utf-8") as f:
            for line in f:
                lvl = json.loads(line)
                if "error" in lvl:
                    continue
                source = int(lvl.get("copied_id") or 0) or int(lvl["level_id"])
                fix = (bool(lvl["settings"]["fix_gravity_bug"]), bool(lvl["settings"]["fix_radius_collision"]))
                for sec in lvl["sections"]:
                    if sec.get("sim") != "pass" or sec["mode"] != "cube":
                        continue
                    reason, layout = judge(sec, twins, args)
                    if reason:
                        why[reason.split(" (")[0]] += 1
                        continue
                    yield {
                        "key": f"{lvl['level_id']}:{sec['i']}", "level_id": int(lvl["level_id"]), "source": source,
                        "creator": lvl["creator"], "stars": lvl["stars"], "band": lvl["band"], "fix": fix,
                        "length": sec["length"], "seconds": sec["seconds"], "spawn_y": sec["spawn_y"],
                        # [x where the press starts, ticks held, window ms]
                        "presses": [[p[0], p[1], p[2]] for p in sec.get("presses") or []],
                        "rects": layout["rects"], "objects": layout["objects"],
                    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", default="s1")
    ap.add_argument("--min-window-ms", type=float, default=70.0)
    ap.add_argument("--min-seconds", type=float, default=1.0)
    ap.add_argument("--max-seconds", type=float, default=8.0)
    ap.add_argument("--max-height-blocks", type=float, default=8.0)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--limit", type=int, default=0, help="only the first N candidates (a quick test)")
    ap.add_argument("--pending", type=int, nargs="*", default=[9, 61],
                    help="hazard classes allowed before their in-game hitbox check (default: ground spikes 9, 61)")
    args = ap.parse_args()
    folder = ROOT / "data" / "sections" / args.name
    twins = hitbox_twins(tuple(args.pending))
    why = Counter()
    todo = list(candidates(folder, twins, args, why))
    if args.limit:
        todo = todo[:args.limit]
    print(f"{len(todo)} candidates to replay", flush=True)
    out = []
    t0 = time.perf_counter()
    with Pool(args.workers) as pool:
        for n, rec in enumerate(pool.imap_unordered(replay, todo, chunksize=16), 1):
            if "error" in rec:
                why[rec["error"]] += 1
            elif not rec["rests"]:
                why["never stands with the button up"] += 1
            else:
                why["kept"] += 1
                out.append(rec)
            if n % 2000 == 0:
                print(f"  {n}/{len(todo)} replayed, {time.perf_counter() - t0:.0f} s", flush=True)
    out.sort(key=lambda r: r["key"])
    dest = folder / "copy_index.json.gz"
    stats = {
        "sections": len(out), "levels": len({s["level_id"] for s in out}), "sources": len({s["source"] for s in out}),
        "with_presses": sum(1 for s in out if s["presses"]), "no_presses": sum(1 for s in out if not s["presses"]),
        "enter_on_ground": sum(1 for s in out if abs(s["spawn_y"] - GROUND_Y) < 1),
        "rests_per_section_median": sorted(len(s["rests"]) for s in out)[len(out) // 2] if out else None,
        "out_of_reach_items_dropped": sum(s["out_of_reach"] for s in out),
        "items_kept": sum(len(s["rects"]) + len(s["objects"]) for s in out),
        "sections_with_out_of_reach_items": sum(1 for s in out if s["out_of_reach"]),
        "hours": round(sum(s["seconds"] for s in out) / 3600, 2),
        "by_band": dict(Counter(s["band"] for s in out)),
        "dropped": dict(why.most_common()),
        "replay_seconds": round(time.perf_counter() - t0),
        "twins": {str(k): v for k, v in sorted(twins.items())},
        "config": vars(args),
    }
    with gzip.open(dest, "wt", encoding="utf-8") as f:
        json.dump({"schema": "gdmaker.copy_index/1", "stats": stats, "sections": out}, f, separators=(",", ":"))
    print(json.dumps({k: v for k, v in stats.items() if k != "twins"}, indent=1))
    print(f"hitbox twins: {len(twins)} hazard ids -> {sorted(set(twins.values()))}")
    print(f"-> {dest}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
