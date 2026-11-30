"""Sections as token sequences, for the learned section generator (M5 redesign, docs/M5_REDESIGN.md §17).

The model only sees integers. This module is the dictionary between a stored section
(scripts/build_sections.py, schema gdmaker.sections/1) and words, so that the training script on Kaggle needs
nothing from this project, and so that a sampled sequence can be turned back into a layout and simulated.

One section becomes:

    BOS  M:<mode> V:<speed> [MINI] [FLIP]  B:<band>  L<blocks>  E<entry height>|E?
         J? | (J <n> <f>)* JEND                               the jump list
         ( R <n> <f> <n> <f> <n> <f> <n> <f>                  a rectangle: step right, bottom, width, height
         | O<id> [A<degrees>] [FX] [FY] [K<key>=<value>]* <n> <f> <n> <f> )*      an object: step right, height
    EOS

- **Numbers.** Everything stored is a multiple of half a unit. A number is written as two words: ``N<k>``, whole
  blocks of 30 units, and ``F<k>``, half-units inside the block (0 to 59). So a position is exact, and the
  vocabulary stays small.
- **Step right.** Rectangles and objects are sorted by their left edge (objects: their centre). Each is written
  as the distance from the one before it, the first from ``X_BASE``. A shape then reads the same wherever in the
  section it stands.
- **Heights** are level heights plus ``Y_BASE``, so that things a little under the ground line fit.
- **Conditions.** Mode, speed, size, gravity; the star band of the level; the section's length in blocks; the
  entry height (how high the player's feet are at the start, in half blocks; ``E?`` when the section was not
  played).
- **Jump list.** ``J?`` when the simulator did not play the section. Otherwise one ``J`` per required press with
  its distance from the press before it (the first from the section's start), closed by ``JEND``; a section
  that needs no press is just ``JEND``.

A section the words cannot express exactly (something left of ``X_BASE``, below ``-Y_BASE``, a negative step)
is left out and counted; :func:`words_of` then returns the reason. Rare words are dropped by :func:`build_vocab`
and the sections that need them are left out too, as in chunk_tokens.
"""
from __future__ import annotations

from collections import Counter

SPECIAL = ["PAD", "BOS", "EOS", "J?", "J", "JEND", "R", "MINI", "FLIP", "FX", "FY", "E?"]
X_BASE = -120.0              # steps to the right start here (4 blocks before the section)
Y_BASE = 90.0                # added to every height: the ground is 90 units thick in the simulator's world
STAND_Y = 105.0              # world height of a standing normal-size cube on the ground (sections.SPAWN_OFFSET)


def _num(v: float) -> list[str]:
    h = int(round(v * 2))
    if h < 0 or abs(v * 2 - h) > 1e-6:
        raise ValueError(f"not a non-negative multiple of half a unit: {v}")
    return [f"N{h // 60}", f"F{h % 60}"]


def words_of(section: dict, band: str) -> list[str] | str:
    """The section as words, or a short reason (a str) when it cannot be written exactly."""
    w = ["BOS", f"M:{section['mode']}", f"V:{section['speed']}"]
    if section.get("mini"):
        w.append("MINI")
    if section.get("upside_down"):
        w.append("FLIP")
    w += [f"B:{band}", f"L{int(-(-section['length'] // 30))}"]
    played = section.get("sim") == "pass"
    w.append(f"E{int(round((section['spawn_y'] - STAND_Y) / 15.0))}" if played else "E?")
    try:
        if not played:
            w.append("J?")
        else:
            prev = 0.0
            for p in section["presses"]:
                x = round(p[0] * 2) / 2
                w += ["J"] + _num(x - prev)
                prev = x
            w.append("JEND")
        items = [(r[0], r[1], 0, r) for r in section["rects"]] + [(o[1], o[2], 1, o) for o in section["objects"]]
        prev = X_BASE
        for x, _y, kind, it in sorted(items, key=lambda i: (i[0], i[1], i[2], i[3][0])):
            if kind == 0:
                x0, y0, x1, y1 = it
                w += ["R"] + _num(x0 - prev) + _num(y0 + Y_BASE) + _num(x1 - x0) + _num(y1 - y0)
            else:
                oid, ox, oy, rot, fx, fy, extra = it
                w.append(f"O{int(oid)}")
                if int(rot) != 0:
                    w.append(f"A{int(rot)}")
                if fx:
                    w.append("FX")
                if fy:
                    w.append("FY")
                w += [f"K{k}={v}" for k, v in sorted(extra)]
                w += _num(ox - prev) + _num(oy + Y_BASE)
            prev = x
    except ValueError as e:
        return str(e)
    return w + ["EOS"]


def _take_num(words: list[str], i: int) -> tuple[float, int]:
    if i + 1 >= len(words) or not words[i].startswith("N") or not words[i + 1].startswith("F"):
        raise ValueError(f"number expected at word {i}")
    n, f = int(words[i][1:]), int(words[i + 1][1:])
    if not 0 <= f < 60:
        raise ValueError(f"bad fraction at word {i + 1}")
    return (n * 60 + f) / 2.0, i + 2


def decode(words: list[str]) -> dict:
    """Words back to a section: mode, speed, mini, upside_down, band, length_blocks, entry (half blocks or None),
    presses (x positions, or None when unknown), rects, objects. Raises ValueError on anything that is not a
    well-formed sequence, so it doubles as the grammar check for sampled sequences."""
    if len(words) < 6 or words[0] != "BOS" or words[-1] != "EOS":
        raise ValueError("no BOS ... EOS frame")
    if not words[1].startswith("M:") or not words[2].startswith("V:"):
        raise ValueError("mode and speed expected")
    out = {"mode": words[1][2:], "speed": words[2][2:], "mini": False, "upside_down": False}
    i = 3
    if words[i] == "MINI":
        out["mini"], i = True, i + 1
    if words[i] == "FLIP":
        out["upside_down"], i = True, i + 1
    if not words[i].startswith("B:") or not words[i + 1].startswith("L") or not words[i + 2].startswith("E"):
        raise ValueError("band, length and entry height expected")
    out["band"], out["length_blocks"] = words[i][2:], int(words[i + 1][1:])
    out["entry"] = None if words[i + 2] == "E?" else int(words[i + 2][1:])
    i += 3
    if words[i] == "J?":
        out["presses"], i = None, i + 1
    else:
        presses, prev = [], 0.0
        while words[i] == "J":
            d, i = _take_num(words, i + 1)
            prev += d
            presses.append(prev)
        if words[i] != "JEND":
            raise ValueError(f"JEND expected at word {i}")
        out["presses"], i = presses, i + 1
    rects, objects, prev = [], [], X_BASE
    while words[i] != "EOS":
        if words[i] == "R":
            dx, i = _take_num(words, i + 1)
            y0, i = _take_num(words, i)
            wd, i = _take_num(words, i)
            ht, i = _take_num(words, i)
            if wd <= 0 or ht <= 0:
                raise ValueError("empty rectangle")
            prev += dx
            rects.append([prev, y0 - Y_BASE, prev + wd, y0 - Y_BASE + ht])
        elif words[i].startswith("O") and words[i][1:].isdigit():
            oid, rot, fx, fy, extra = int(words[i][1:]), 0, 0, 0, []
            i += 1
            if words[i].startswith("A"):
                rot, i = int(words[i][1:]), i + 1
            if words[i] == "FX":
                fx, i = 1, i + 1
            if words[i] == "FY":
                fy, i = 1, i + 1
            while words[i].startswith("K") and "=" in words[i]:
                k, v = words[i][1:].split("=", 1)
                extra.append([k, v])
                i += 1
            dx, i = _take_num(words, i)
            y, i = _take_num(words, i)
            prev += dx
            objects.append([oid, prev, y - Y_BASE, rot, fx, fy, extra])
        else:
            raise ValueError(f"rectangle or object expected at word {i}: {words[i]!r}")
    if i != len(words) - 1:
        raise ValueError("words after EOS")
    out.update(rects=rects, objects=objects)
    return out


def build_vocab(sequences: list[list[str]], min_count: int = 1) -> list[str]:
    """Word list: the special words first, then every word seen in at least ``min_count`` sequences."""
    seen = Counter(w for seq in sequences for w in set(seq))
    rest = sorted(w for w, n in seen.items() if n >= min_count and w not in SPECIAL)
    return SPECIAL + rest


def encode(words: list[str], vocab: dict[str, int]) -> list[int] | None:
    """Words to integers; None when a word has no token (the section is then left out)."""
    try:
        return [vocab[w] for w in words]
    except KeyError:
        return None


FILE_SCHEMA = "gdmaker.section_tokens/1"
MIN_LENGTH = 150.0           # sections shorter than 5 blocks are fragments, not worth a sequence
MAX_PER_LEVEL = 200          # one 759,352-block level gave 11,360 sections, a quarter of the data (M5_REDESIGN §18)


def training_file(levels, mode: str = "cube", max_words: int = 1024, min_count: int = 3, seed: int = 0,
                  max_levels: int | None = None, max_per_level: int | None = MAX_PER_LEVEL) -> dict:
    """The file a training run on Kaggle reads, from level records of the section dataset.

    - Eligible sections of ``mode`` become word sequences (:func:`words_of`); sequences longer than
      ``max_words`` and sections the words cannot express are left out and counted.
    - Sections with an empty layout (no rectangle, no object) are left out: they hold no gameplay to learn, and
      most of them came from one endless level (M5_REDESIGN §18).
    - No level gives more than ``max_per_level`` sections; a level with more gives a random choice of them.
    - A played section whose presses could not be re-timed (``retimed`` false) is written with an unknown
      rhythm: its stored presses are the search's own, at the late edge of every window.
    - Words seen in fewer than ``min_count`` training sequences get no token; sequences that need one are
      left out (and counted).
    - ``train`` and ``val`` follow the level's split (by creator); test levels are not exported. Sequences are
      shuffled, and the file holds no level IDs, names or creators.
    - ``train_half`` lists the positions in ``train`` of the sequences that come from a random half of the
      training levels. A run that trains on these only shows what half the data is worth, with the same
      vocabulary and the same validation set.
    """
    import random
    seqs = {"train": [], "val": []}
    origin = []                                 # per training sequence: the running number of its level
    info = Counter()
    for n, level in enumerate(levels):
        if max_levels is not None and n >= max_levels:
            break
        if "error" in level or level.get("split") not in seqs:
            info["levels_skipped"] += 1
            continue
        info["levels"] += 1
        eligible = [s for s in level["sections"]
                    if s["mode"] == mode and not s["reasons"] and s["length"] >= MIN_LENGTH]
        info["sections"] += len(eligible)
        full = [s for s in eligible if s["rects"] or s["objects"]]
        info["left_out_empty_layout"] += len(eligible) - len(full)
        if max_per_level is not None and len(full) > max_per_level:
            info["left_out_over_level_cap"] += len(full) - max_per_level
            pick = set(random.Random(seed * 1_000_003 + n).sample(range(len(full)), max_per_level))
            full = [s for k, s in enumerate(full) if k in pick]
        for s in full:
            if s.get("sim") == "pass" and not s.get("retimed", True):
                s = dict(s, sim="unknown")
                info["rhythm_dropped_not_retimed"] += 1
            words = words_of(s, level["band"])
            if isinstance(words, str):
                info["left_out_not_expressible"] += 1
            elif len(words) > max_words:
                info["left_out_too_long"] += 1
            else:
                seqs[level["split"]].append(words)
                if level["split"] == "train":
                    origin.append(n)
    vocab = build_vocab(seqs["train"], min_count)
    index = {w: i for i, w in enumerate(vocab)}
    out = {"schema": FILE_SCHEMA, "mode": mode, "vocab": vocab, "max_words": max_words}
    rng = random.Random(seed)
    for split, rows in seqs.items():
        kept = [(e, k) for k, e in enumerate(encode(w, index) for w in rows) if e is not None]
        info[f"left_out_rare_word_{split}"] = len(rows) - len(kept)
        rng.shuffle(kept)
        ids = [e for e, _ in kept]
        out[split] = ids
        if split == "train":
            levels_in = sorted({origin[k] for _, k in kept})
            half = set(random.Random(seed + 1).sample(levels_in, len(levels_in) // 2))
            out["train_half"] = [i for i, (_, k) in enumerate(kept) if origin[k] in half]
            info["train_levels"], info["train_half_levels"] = len(levels_in), len(half)
            info["train_half_sequences"] = len(out["train_half"])
            info["train_half_tokens"] = sum(len(ids[i]) for i in out["train_half"])
        info[f"{split}_sequences"] = len(ids)
        info[f"{split}_with_jump_list"] = sum(1 for e in ids if index["J?"] not in e)
        info[f"{split}_tokens"] = sum(len(e) for e in ids)
    lens = sorted(len(e) for e in out["train"])
    info["train_words_median"] = lens[len(lens) // 2] if lens else 0
    info["train_words_p90"] = lens[int(0.9 * len(lens))] if lens else 0
    out["info"] = dict(info)
    return out
