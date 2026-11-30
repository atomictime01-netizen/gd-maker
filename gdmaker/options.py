"""What a user may choose for a level (the web tab's form), and how each choice becomes generator config.

The options are deliberately few and plain; every one maps to config keys that already exist or to a filter on
which real sections may be used. The web tab (sonora frontend, "Geometry Dash") sends them as JSON;
``scripts/generate_level.py --options <file>`` applies them on top of ``configs/generate_copy_c1.json``.

    difficulty   "easy" | "normal" | "hard" | "harder" | "insane" | "demon"
                 Sections are only taken from source levels up to the star rating of that difficulty, and for
                 the easier ones every press must tolerate more timing error than the band's 70 ms:
                 easy: up to 3 stars, 120 ms; normal: up to 5 stars, 100 ms; hard: up to 7 stars, 80 ms;
                 harder: up to 8; insane: up to 9; demon: every level (up to 10).
                 [ASSUMPTION: first values; stars per difficulty from 53,183 rated records, CLAUDE.md]
    modes        any of "ship", "ufo", "wave", "ball", "robot" (the cube is always there). None chosen: an
                 all-cube level.
    decoration   "bare": plain blocks, only what the player can touch;
                 "copied": the source levels' own blocks, decoration and colours (never offered on a hosted site);
                 "ai": bare, plus decoration designed from the song's moods (gdmaker.decorate; second slice).
    count        how many different levels to make from the song (1 to 5; each uses another seed).
    seed         the first seed.
    length_s     0 = the whole song; 30, 60 or 90 = a level for the first seconds only (quick to make and try).
    presses      "relaxed" | "normal" | "busy": the number of presses per second the pieces are chosen for,
                 x0.7, x1 or x1.3 of the music-driven target. [ASSUMPTION: first values, not playtested]
    other_modes  "normal" = every 2nd of the song's middle sections is a stretch of another mode;
                 "fewer" = every 3rd. (More than every 2nd would put two mode stretches back to back, which
                 the generator has never built.)
    style        decoration "ai" only: "auto" (the designer chooses) or a kit of configs/decoration_d2.json.
    amount       decoration "ai" only: "light" | "balanced" | "rich".
    pulses       decoration "ai" only: colours flash on the beat (true) or stay still.
"""
from __future__ import annotations

import copy

DIFFICULTY = {
    "easy": {"max_stars": 3, "min_window_ms": 120},
    "normal": {"max_stars": 5, "min_window_ms": 100},
    "hard": {"max_stars": 7, "min_window_ms": 80},
    "harder": {"max_stars": 8, "min_window_ms": 70},
    "insane": {"max_stars": 9, "min_window_ms": 70},
    "demon": {"max_stars": 10, "min_window_ms": 70},
}
MODES = ("ship", "ufo", "wave", "ball", "robot")
DECORATION = ("bare", "copied", "ai")
PRESSES = {"relaxed": 0.7, "normal": 1.0, "busy": 1.3}
OTHER_MODES = {"normal": 2, "fewer": 3}
LENGTHS = (0, 30, 60, 90)
AMOUNTS = ("light", "balanced", "rich")
DEFAULTS = {"difficulty": "hard", "modes": list(MODES), "decoration": "copied", "count": 1, "seed": 0,
            "length_s": 0, "presses": "normal", "other_modes": "normal", "style": "auto", "amount": "balanced",
            "pulses": True}


def clean(options: dict | None) -> dict:
    """The options with defaults filled in and everything unknown or out of range refused (ValueError)."""
    o = dict(DEFAULTS, **(options or {}))
    unknown = set(o) - set(DEFAULTS)
    if unknown:
        raise ValueError(f"unknown options: {sorted(unknown)}")
    if o["difficulty"] not in DIFFICULTY:
        raise ValueError(f"difficulty must be one of {list(DIFFICULTY)}")
    if o["decoration"] not in DECORATION:
        raise ValueError(f"decoration must be one of {list(DECORATION)}")
    modes = list(dict.fromkeys(o["modes"]))
    if any(m not in MODES for m in modes):
        raise ValueError(f"modes must be among {list(MODES)}")
    o["modes"] = modes
    o["count"] = int(o["count"])
    o["seed"] = int(o["seed"])
    if not 1 <= o["count"] <= 5:
        raise ValueError("count must be 1 to 5")
    o["length_s"] = int(o["length_s"])
    if o["length_s"] not in LENGTHS:
        raise ValueError(f"length_s must be one of {list(LENGTHS)}")
    if o["presses"] not in PRESSES:
        raise ValueError(f"presses must be one of {list(PRESSES)}")
    if o["other_modes"] not in OTHER_MODES:
        raise ValueError(f"other_modes must be one of {list(OTHER_MODES)}")
    if o["amount"] not in AMOUNTS:
        raise ValueError(f"amount must be one of {list(AMOUNTS)}")
    o["style"] = str(o["style"]).strip().lower()
    if o["style"] != "auto":
        from gdmaker.decorate.design import load_config
        if o["style"] not in load_config()["kits"]:
            raise ValueError(f"style must be 'auto' or one of {list(load_config()['kits'])}")
    o["pulses"] = bool(o["pulses"])
    return o


def apply(cfg: dict, options: dict | None) -> dict:
    """A copy of the copy-mode config with the options applied."""
    o = clean(options)
    cfg = copy.deepcopy(cfg)
    d = DIFFICULTY[o["difficulty"]]
    cube, ship = cfg["cube"]["copy"], cfg["ship"]["copy"]
    cube["max_stars"], cube["min_window_ms"] = d["max_stars"], d["min_window_ms"]
    ship["max_stars"] = d["max_stars"]
    ship["modes"] = o["modes"]
    cube["full_copy"] = o["decoration"] == "copied"
    cfg["decoration"] = o["decoration"]
    cfg["max_seconds"] = o["length_s"]
    cfg["mode_every"] = OTHER_MODES[o["other_modes"]]
    k = PRESSES[o["presses"]]
    cfg["cube"]["accents"]["taps_per_s"] = [round(v * k, 3) for v in cfg["cube"]["accents"]["taps_per_s"]]
    cfg["options"] = o
    return cfg
