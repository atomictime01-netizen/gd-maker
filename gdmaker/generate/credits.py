"""Which real levels a copy-mode level was built from, for the report and the web tab.

A copy-mode level is a mix of sections of rated levels (D-018), so every output names its sources: the pieces in
song order (when, how long, which mode, which level) and the levels with how much of the song each one carries.
Level names come from the raw dataset records (``SourceLevels.info``); the dataset has no creator names, only
the creator's player ID [VERIFIED 2026-11-30: raw record fields ``name`` and ``player_id``].
"""
from __future__ import annotations

from typing import Callable


def credits(copy_log: list[dict], ship_log: list[dict], info: Callable[[int], dict] | None = None) -> dict:
    """``copy_log`` / ``ship_log`` are CopyGenerator's logs (one entry per stretch, each with ``pieces``).
    ``info(level_id)`` returns {"name", "player_id"} or raises; without it, or when it fails, a level is listed by
    its ID alone. Returns {"pieces": [...], "levels": [...]}: pieces in song order, levels by seconds carried."""
    pieces = []
    for stretch, mode in [(s, "cube") for s in copy_log] + [(s, s.get("mode", "ship")) for s in ship_log]:
        for p in stretch.get("pieces") or []:
            if p.get("level_id") is None:
                continue
            pieces.append({"t": round(float(p.get("t", stretch.get("t0", 0.0))), 2),
                           "seconds": round(float(p.get("seconds", 0.0)), 2), "mode": mode,
                           "level_id": int(p["level_id"]), "stars": p.get("stars")})
    pieces.sort(key=lambda p: p["t"])
    levels: dict[int, dict] = {}
    for p in pieces:
        lv = levels.setdefault(p["level_id"], {"level_id": p["level_id"], "name": None, "player_id": None,
                                               "stars": p["stars"], "pieces": 0, "seconds": 0.0, "modes": []})
        lv["pieces"] += 1
        lv["seconds"] = round(lv["seconds"] + p["seconds"], 2)
        if p["mode"] not in lv["modes"]:
            lv["modes"].append(p["mode"])
    if info is not None:
        for lv in levels.values():
            try:
                got = info(lv["level_id"])
            except Exception:  # noqa: BLE001 - a level whose record cannot be read is still credited by its ID
                continue
            lv["name"], lv["player_id"] = got.get("name"), got.get("player_id")
    for p in pieces:
        p["name"] = levels[p["level_id"]]["name"]
    return {"pieces": pieces, "levels": sorted(levels.values(), key=lambda lv: -lv["seconds"])}
