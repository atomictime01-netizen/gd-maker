"""Chunks as token sequences, for the generative chunk model (M5b, trained on Kaggle).

The model itself only sees integers. This module is the dictionary between chunks (gdmaker.data.chunks) and
those integers, so the training script on Kaggle needs nothing from this project.

One chunk becomes:

    BOS  OK|NOK  P<presses>  W<columns>   (O<object> X<step> Y<height>) * cells   EOS

- ``OK`` = measured playable (easy) in the simulator, ``NOK`` = not. Both are kept as training data; at
  sampling time we always ask for ``OK``.
- ``P0``..``P3`` = required presses (``P?`` when not playable), ``W1``..``W16`` = width in columns. These are
  the handles for controlling what is generated (few or many presses, small or large).
- Cells are sorted left to right, bottom to top. ``O`` is the object with its rotation and flip, ``X`` is how
  far right of the *previous* cell it sits (so a chunk reads the same wherever it starts), ``Y`` its height
  above the entry floor.

Rare values (seen in fewer than ``min_count`` chunks) get no token; chunks that need one are left out of the
training file, and the share is reported.
"""
from __future__ import annotations

from collections import Counter

SPECIAL = ["PAD", "BOS", "EOS", "OK", "NOK", "P?"]
TYPES = {"special": 0, "press": 1, "width": 2, "object": 3, "x": 4, "y": 5}


def _cell_words(cells) -> list[str]:
    words, prev = [], 0.0
    for cid, dx, dy, rot, flip in sorted(cells, key=lambda c: (c[1], c[2], c[0])):
        words += [f"O{int(cid)}:{int(rot)}:{int(flip)}", f"X{round(dx - prev, 1):g}", f"Y{round(dy, 1):g}"]
        prev = dx
    return words


def words_of(cells, cols: int, playable: bool, presses: int | None) -> list[str]:
    press = f"P{presses}" if playable and presses is not None else "P?"
    return ["BOS", "OK" if playable else "NOK", press, f"W{int(cols)}"] + _cell_words(cells) + ["EOS"]


def build_vocab(sequences: list[list[str]], min_count: int = 3) -> list[str]:
    """Token list: the specials first, then every other word seen in at least ``min_count`` sequences."""
    seen = Counter(w for seq in sequences for w in set(seq))
    rest = sorted(w for w, n in seen.items() if n >= min_count and w not in SPECIAL)
    return SPECIAL + rest


def token_type(word: str) -> int:
    if word in ("PAD", "BOS", "EOS", "OK", "NOK"):
        return TYPES["special"]
    return {"P": TYPES["press"], "W": TYPES["width"], "O": TYPES["object"], "X": TYPES["x"], "Y": TYPES["y"]}[word[0]]


def encode(words: list[str], vocab: list[str]) -> list[int] | None:
    index = {w: i for i, w in enumerate(vocab)}
    try:
        return [index[w] for w in words]
    except KeyError:
        return None                                   # needs a rare value that has no token


def decode(ids: list[int], vocab: list[str]) -> dict | None:
    """Token IDs -> {"cells", "cols", "playable", "presses"}; None when the sequence is not a well-formed chunk."""
    words = [vocab[i] for i in ids if vocab[i] != "PAD"]
    if len(words) < 8 or words[0] != "BOS" or words[-1] != "EOS" or words[1] not in ("OK", "NOK"):
        return None
    if not (words[2].startswith("P") and words[3].startswith("W")) or (len(words) - 5) % 3:
        return None
    cells, x = [], 0.0
    try:
        for o, dx, dy in zip(words[4:-1:3], words[5:-1:3], words[6:-1:3]):
            if not (o[0] == "O" and dx[0] == "X" and dy[0] == "Y"):
                return None
            cid, rot, flip = (int(v) for v in o[1:].split(":"))
            x += float(dx[1:])
            cells.append((cid, round(x, 1), float(dy[1:]), rot, flip))
    except ValueError:
        return None
    return {"cells": tuple(sorted(cells)), "cols": int(words[3][1:]), "playable": words[1] == "OK",
            "presses": None if words[2] == "P?" else int(words[2][1:])}
