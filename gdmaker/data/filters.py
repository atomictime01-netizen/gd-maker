"""Level filters and flags for the training data (M4).

Each level gets *flags*, not a hard yes/no, so training can choose how strict to be:

- ``platformer``: not classic mode (dataset ``length == 5``); always excluded.
- ``dual``: starts in dual mode or has a dual portal (286); the simulator doesn't model dual.
- ``gameplay_triggers``: has a trigger that changes the player or the level's logic (gravity, time warp,
  teleport, collision/count/pickup logic, ...). The static layout then doesn't describe the gameplay.
- ``moved_share``: share of collidable objects that sit in a group targeted by a mover trigger (move, toggle,
  rotate, follow, scale, area, keyframe ...). Their stored positions aren't where the player meets them.
- ``static_gameplay``: no dual, no gameplay triggers and ``moved_share == 0``: the stored layout *is* the level.
- ``sim_friendly``: the stricter rule used by the M2 study: gd-levelgen's simulator models it.

Trigger lists: IDs from the object table's frames and docs/research/datasets.md §7.1.
[ASSUMPTION: the gameplay-trigger list is name-based; it errs on the side of flagging]
"""
from __future__ import annotations

from dataclasses import asdict, dataclass

from gdmaker.ir import taxonomy
from gdmaker.ir.model import LevelIR

COLLIDABLE = frozenset({"solid", "slope", "hazard", "orb", "pad", "portal_mode", "portal_gravity", "portal_size",
                        "speed", "teleport"})
# Player/level-wide or logic triggers.
GAMEPLAY_TRIGGERS = frozenset({
    2066, 1935, 1932, 2900, 1917, 2899, 3022, 3600,          # gravity, time warp, player ctrl, rotate gameplay, reverse, options, teleport, end
    1812, 1595, 1815, 1611, 1811, 1817, 1912, 2068, 3607,   # on death, touch, collision, count, inst count, pickup, random x2, sequence
})
# Movers the simulator does not model [VERIFIED gd-levelgen sim/level.py APPROX_TRIGGER_IDS].
UNSIMULATED_MOVERS = frozenset({1346, 1347, 1814, 2067, 3006, 3007, 3008, 3016, 3033})
# Movers the simulator runs (move, toggle, spawn, stop) [VERIFIED gd-levelgen triggers.py], except for
# touch-triggered (key 11), lock-to-player-Y (59) and move-to-target (100) variants.
ENGINE_MOVERS = frozenset({901, 1049, 1268, 1616})
APPROX_KEYS = ("11", "59", "100")
DUAL_PORTAL = 286


@dataclass
class Flags:
    dual: bool
    gameplay_triggers: bool
    moved_share: float
    static_gameplay: bool
    sim_friendly: bool
    reason: str               # first reason it is not sim-friendly ("" when it is)

    def to_dict(self) -> dict:
        return asdict(self)


def level_flags(level: LevelIR) -> Flags:
    dual = level.settings.start_dual
    gameplay_trigger = None
    any_mover_targets: set[str] = set()         # groups targeted by any mover
    hard_targets: set[str] = set()              # groups targeted by movers the simulator can't follow
    collidable_groups: list[list[str]] = []
    for o in level.objects:
        extra = o.extra_dict()
        if o.id == DUAL_PORTAL:
            dual = True
        if o.id in GAMEPLAY_TRIGGERS and gameplay_trigger is None:
            gameplay_trigger = o.id
        target = extra.get("51")
        if target and (o.id in UNSIMULATED_MOVERS or o.id in ENGINE_MOVERS):
            any_mover_targets.add(target)
            if o.id in UNSIMULATED_MOVERS or any(extra.get(k) not in (None, "", "0") for k in APPROX_KEYS):
                hard_targets.add(target)
        if taxonomy.category(o.id) in COLLIDABLE and extra.get("121") != "1":
            collidable_groups.append(extra["57"].split(".") if extra.get("57") else [])
    n = len(collidable_groups) or 1
    moved = sum(1 for g in collidable_groups if any_mover_targets.intersection(g))
    hard = any(hard_targets.intersection(g) for g in collidable_groups)
    static = not dual and gameplay_trigger is None and moved == 0
    if dual:
        reason = "dual"
    elif gameplay_trigger is not None:
        reason = f"trigger-{gameplay_trigger}"
    elif hard:
        reason = "moving-gameplay"
    else:
        reason = ""
    return Flags(dual=dual, gameplay_triggers=gameplay_trigger is not None, moved_share=round(moved / n, 4),
                 static_gameplay=static, sim_friendly=reason == "", reason=reason)
