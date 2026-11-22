"""Text-level codec for GD level strings: compressed form <-> raw text <-> ordered key/value pairs.

A raw level string is ``header;obj;obj;...;``. The header and every object are flat comma lists
``key,value,key,value,...``. Object key 1 = object ID, 2 = x, 3 = y (one grid block = 30 units).
[VERIFIED 2026-11-22: gd-levelgen gdgen/levelstring.py; 7,399 dataset levels decoded, docs/research/datasets.md §6]

Why pairs and not dicts: real headers contain empty pairs (``...,kA54,0,,,,,,,kA11,0``), and a dict
would merge them. Keeping ordered pairs makes text -> pairs -> text exact.

Compression is delegated to the vendored gd-levelgen codec (MIT): ``urlsafe_base64(gzip(text))``,
with zlib and very old uncompressed strings accepted on input.
"""
from __future__ import annotations

import math

from gdmaker.vendor.gdlevelgen import levelstring as _ls

Pairs = tuple[tuple[str, str], ...]


def decode(level_string: str) -> str:
    """Compressed (or already raw) level string -> raw level text."""
    return _ls.level_text(level_string)


def encode(text: str) -> str:
    """Raw level text -> ``urlsafe_base64(gzip(text))``, the form the game stores."""
    return _ls.encode_level_string(text)


def split_pairs(chunk: str) -> Pairs:
    """``"k,v,k,v"`` -> ``(("k","v"), ...)``. An odd trailing token gets an empty value."""
    if chunk == "":
        return ()
    tokens = chunk.split(",")
    if len(tokens) % 2:
        tokens.append("")
    return tuple(zip(tokens[::2], tokens[1::2]))


def join_pairs(pairs: Pairs) -> str:
    return ",".join(f"{k},{v}" for k, v in pairs)


def split_level(text: str) -> tuple[Pairs, list[Pairs]]:
    """Raw level text -> (header pairs, [object pairs, ...]). Empty object chunks are dropped."""
    parts = text.strip().split(";")
    header = split_pairs(parts[0])
    objects = [split_pairs(p) for p in parts[1:] if p]
    return header, objects


def join_level(header: Pairs, objects: list[Pairs]) -> str:
    """Inverse of :func:`split_level`. Always ends with ``;`` like the game's own strings."""
    return ";".join([join_pairs(header), *(join_pairs(o) for o in objects)]) + ";"


def format_number(value: float) -> str:
    """Shortest text that reads back as the same float: ``15.0 -> "15"``, ``0.1 -> "0.1"``.

    Python's ``repr`` gives the shortest round-trip form for floats, so parse(format(v)) == v exactly.
    """
    if not math.isfinite(value):
        raise ValueError(f"non-finite number in a level: {value!r}")
    if value == int(value) and abs(value) < 1e15:
        return str(int(value))
    return repr(float(value))


def parse_number(text: str, default: float = 0.0) -> float:
    """Level-string number -> float. Empty or malformed text gives ``default``."""
    try:
        return float(text)
    except ValueError:
        return default
