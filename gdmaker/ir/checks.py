"""Invariant checks for generated levels.

``check_level`` returns a list of :class:`Issue`. Errors mean "don't export or call this playable";
warnings are worth a look. Rules and why:

- every object ID exists in the object table, and (by default) is on the allow-list — we only generate
  what the simulator models (D-005);
- no dual start (kA8): the simulator doesn't model dual mode [VERIFIED gd-levelgen collide.py];
- solids and slopes must be rotated by a multiple of 90°: the game (and simulator) silently drops other
  rotations for them [VERIFIED gd-levelgen sim/level.py make_phys_object, "spec §15.2"];
- no gameplay-changing object keys we don't support yet (groups, scale, no-touch, passable, ...): they
  change hitboxes or behaviour [VERIFIED keys read by gd-levelgen sim/level.py:15-21];
- positions are finite and not left of the start or below the ground (warning);
- no exact duplicates (warning): stacked identical objects are usually a generator bug.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from gdmaker.ir import taxonomy
from gdmaker.ir.model import LevelIR

# Object keys that change gameplay in ways the generator does not control yet.
# 32/128/129 scale, 57 groups, 121 no-touch, 134 passable, 111 free-mode portal, 99 multi-activate,
# 54/51 teleport offsets/targets. [VERIFIED gd-levelgen sim/level.py:15-22]
UNSUPPORTED_GAMEPLAY_KEYS = frozenset({"32", "128", "129", "57", "121", "134", "111", "99", "51", "54"})


@dataclass(frozen=True)
class Issue:
    severity: str        # "error" or "warning"
    code: str
    message: str
    index: int | None = None   # object index, if the issue is about one object

    def __str__(self) -> str:
        where = f" (object #{self.index})" if self.index is not None else ""
        return f"{self.severity}: {self.code}{where}: {self.message}"


def check_level(level: LevelIR, require_allowlist: bool = True, extra_ids: frozenset[int] = frozenset(),
                extra_keys: frozenset[str] = frozenset()) -> list[Issue]:
    """``extra_ids`` / ``extra_keys``: object classes and gameplay keys a generator mode accepts on top of the
    allow-list (copy mode: ground spikes pending their in-game check, scale keys 128/129 on stretched blocks)."""
    issues: list[Issue] = []
    if level.settings.start_dual:
        issues.append(Issue("error", "dual-start", "kA8 dual start is not simulated"))

    seen: set[tuple[int, float, float, float]] = set()
    for i, o in enumerate(level.objects):
        cat = taxonomy.category(o.id)
        if cat == "unknown":
            issues.append(Issue("error", "unknown-id", f"object id {o.id} is not in the object table", i))
        elif require_allowlist and not taxonomy.is_allowed(o.id) and o.id not in extra_ids:
            issues.append(Issue("error", "not-allowed", f"object id {o.id} ({cat}) is not on the allow-list", i))

        if not (math.isfinite(o.x) and math.isfinite(o.y) and math.isfinite(o.rotation)):
            issues.append(Issue("error", "non-finite", f"position/rotation not finite: {o}", i))
            continue
        if o.x < 0 or o.y < 0:
            issues.append(Issue("warning", "out-of-area", f"object at ({o.x}, {o.y}) is left of x=0 or below y=0", i))
        if cat in ("solid", "slope") and o.rotation % 90.0 != 0.0:
            issues.append(Issue("error", "bad-rotation",
                                f"{cat} rotated {o.rotation}°; the game drops non-90° rotations of solids", i))

        bad_keys = sorted({k for k, _ in o.extra} & (UNSUPPORTED_GAMEPLAY_KEYS - extra_keys))
        if bad_keys:
            issues.append(Issue("error", "unsupported-key", f"gameplay keys not supported yet: {bad_keys}", i))

        sig = (o.id, o.x, o.y, o.rotation)
        if sig in seen:
            issues.append(Issue("warning", "duplicate", f"identical object {o.id} at ({o.x}, {o.y})", i))
        seen.add(sig)
    return issues


def errors(issues: list[Issue]) -> list[Issue]:
    return [i for i in issues if i.severity == "error"]
