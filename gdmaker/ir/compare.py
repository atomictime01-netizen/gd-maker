"""Semantic comparison of level strings, used by the round-trip tests and the real-level round-trip run.

Two level strings are *semantically equal* when they hold the same header pairs and the same objects, in the
same order, with numerically equal values — ignoring:
- number spelling ("15.0" vs "15");
- keys whose value means the same as leaving the key out (flip/rotation 0, default start settings);
- the position of the settings keys inside the header, and the key order inside each object.
These are exactly the differences LevelIR's writer is allowed to introduce (gdmaker/ir/model.py).
"""
from __future__ import annotations

from gdmaker.ir import codec
from gdmaker.ir.model import SETTINGS_KEYS

# Keys whose value 0 means the same as an absent key. [VERIFIED gd-levelgen sim/level.py: missing keys read as 0]
ZERO_MEANS_ABSENT = frozenset({"4", "5", "6", "kA2", "kA3", "kA4", "kA8", "kA11", "kA13", "kA32", "kA39"})


def _norm(pairs, sort: bool = False):
    out = []
    for k, v in pairs:
        num = codec.parse_number(v, None) if v != "" else None
        if k in ZERO_MEANS_ABSENT and num == 0.0:
            continue
        out.append((k, num if num is not None else v))
    return sorted(out, key=str) if sort else out


def semantic_form(text: str):
    """Comparable form of a (raw or compressed) level string."""
    header, objects = codec.split_level(codec.decode(text))
    rest = [p for p in header if p[0] not in SETTINGS_KEYS]
    settings = [p for p in header if p[0] in SETTINGS_KEYS]
    return _norm(rest), _norm(settings, sort=True), [_norm(o, sort=True) for o in objects]


def semantic_equal(a: str, b: str) -> bool:
    return semantic_form(a) == semantic_form(b)
