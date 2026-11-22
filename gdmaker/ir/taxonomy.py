"""Object taxonomy: what each object ID is, and which ones the generator may use.

Two sources:
- The **object table** for GD 2.2081, vendored from gd-levelgen (MIT): type, size and hitbox of every object,
  plus coarse categories (solid, hazard, orb, pad, portal_mode, portal_gravity, portal_size, speed, ...).
  [VERIFIED 2026-11-22: docs/research/gd-levelgen.md §4]
- The **allow-list** in ``configs/objects_allowlist.json``: the gameplay objects the generator may place.
  It only contains objects the simulator models, and each entry records whether its physics has been
  checked in the developer's game (``parity``). Entries are cross-checked against the table on load, so a
  typo in an ID fails loudly instead of producing a wrong level.

Why an allow-list: CLAUDE.md "Physics decides playability" — we only generate mechanics the validator
models exactly, and widen the set as in-game checks pass (docs/RESEARCH.md D-005).
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from gdmaker.vendor.gdlevelgen.objects import (
    GAMEMODE_BY_TYPE,
    SPEED_PORTAL_IDS,
    ObjectInfo,
    load_objects,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
ALLOWLIST_FILE = REPO_ROOT / "configs" / "objects_allowlist.json"

# Mode order of header key kA2 (start mode). [VERIFIED gd-levelgen gdgen/sim/level.py:32 HEADER_GAMEMODES]
GAME_MODES = ("cube", "ship", "ball", "ufo", "wave", "robot", "spider", "swing")

# Header key kA4 value for each speed name. [VERIFIED gd-levelgen gdgen/sim/level.py:33 HEADER_SPEEDS and
# gdgen/music.py PORTAL_SPEED: kA4 0 = normal (1x), 1 = slow (0.5x), 2 = fast (2x), 3 = 3x, 4 = 4x]
SPEED_TO_HEADER = {"1x": 0, "0.5x": 1, "2x": 2, "3x": 3, "4x": 4}
HEADER_TO_SPEED = {v: k for k, v in SPEED_TO_HEADER.items()}

# Horizontal speed in units per second for each speed setting, from gd-levelgen's physics constants:
# speed * xmul * 0.25 units per step at 240 steps/s. [VERIFIED 2026-11-22 docs/research/gd-levelgen.md §5;
# 2.2081 physics, provisional for 2.2091 (D-002)]
UNITS_PER_SECOND = {"0.5x": 251.16, "1x": 311.58, "2x": 387.42, "3x": 468.0, "4x": 576.0}

_SPEED_NAME = {0.5: "0.5x", 1.0: "1x", 2.0: "2x", 3.0: "3x", 4.0: "4x"}


@dataclass(frozen=True)
class AllowedObject:
    id: int
    name: str
    category: str
    type: str
    parity: str          # "unverified" until an in-game check confirms the simulator for this object
    snap_y: float = 15.0  # where the editor puts it inside a grid cell, from the cell bottom (15 = centre)


def object_table() -> dict[int, ObjectInfo]:
    """The full GD 2.2081 object table (cached by the vendored loader)."""
    return load_objects()


def info(object_id: int) -> ObjectInfo | None:
    return object_table().get(object_id)


def category(object_id: int) -> str:
    """Coarse category from the object table, or ``"unknown"`` for IDs the table doesn't have."""
    i = info(object_id)
    return i.category if i else "unknown"


@lru_cache(maxsize=4)
def _load_allowlist(path: str) -> dict[int, AllowedObject]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if data.get("schema") != "gdmaker.allowlist/1":
        raise ValueError(f"{path}: unknown allow-list schema {data.get('schema')!r}")
    table = object_table()
    out: dict[int, AllowedObject] = {}
    for entry in data["objects"]:
        obj = AllowedObject(**entry)
        known = table.get(obj.id)
        if known is None:
            raise ValueError(f"{path}: object {obj.id} ({obj.name}) is not in the object table")
        if known.category != obj.category or known.type != obj.type:
            raise ValueError(
                f"{path}: object {obj.id} ({obj.name}) is {known.category}/{known.type} in the table, "
                f"not {obj.category}/{obj.type}"
            )
        if obj.id in out or obj.name in {o.name for o in out.values()}:
            raise ValueError(f"{path}: duplicate entry for {obj.id} / {obj.name}")
        out[obj.id] = obj
    return out


def allowlist(path: Path = ALLOWLIST_FILE) -> dict[int, AllowedObject]:
    """Allow-listed objects by ID (validated against the object table)."""
    return _load_allowlist(str(path))


def is_allowed(object_id: int) -> bool:
    return object_id in allowlist()


def id_of(name: str) -> int:
    """Allow-list name -> object ID, e.g. ``id_of("ship_portal") == 13``."""
    for obj in allowlist().values():
        if obj.name == name:
            return obj.id
    raise KeyError(f"no allow-listed object named {name!r}")


def portal_mode(object_id: int) -> str | None:
    """Game mode a mode portal switches to (``"ship"`` for 13), else None."""
    i = info(object_id)
    return GAMEMODE_BY_TYPE.get(i.type) if i else None


def portal_speed(object_id: int) -> str | None:
    """Speed name a speed portal sets (``"2x"`` for 202), else None."""
    mult = SPEED_PORTAL_IDS.get(object_id)
    return _SPEED_NAME[mult] if mult is not None else None
