"""The two-stage path-conditioned s7 model: the schema shared by the exporter, the Kaggle trainer and the local
NumPy inference (docs/LEARNED_DESIGN_PLAN.md §11, TASK-003).

Stage 1 writes the player's path as steps of 15 units along x (two s7 columns): per step a height change ``dy`` (in
7.5-unit rows, -8..+8) and an action (press, orb, pad, portal event). Stage 2 fills a grid of 40 rows x 128 columns
of 7.5-unit cells that follows the path: in every column, row 20 starts at the player's centre, so the window is ±20
rows (±5 blocks) around the path, the window the s7 grid keeps (pathgrid.WINDOW).

Nothing here imports PyTorch or scipy (Smart App Control blocks both on the dev PC; CLAUDE.md).

Geometry, in level units (the ground's top is y = 0, one block is 30):
- step t covers x in [X0 + 15 t, X0 + 15 (t + 1)), columns 2t and 2t+1 (X0 = -60, pathgrid's grid origin);
- ``yq``: the player's centre height in 7.5-unit rows (an integer); the path is ``yq0`` plus the running sum of dy;
- relative row r of column c is absolute row ``yq(step of c) + r - 20``; absolute row k covers y in [7.5k, 7.5k+7.5);
- rows 19 and 20 of every column are the core of the player's hitbox (centre ± 7.5 units): never solid, never a hazard;
- absolute rows below 0 are under the ground: never anything.
"""
from __future__ import annotations

import math

import numpy as np

SCHEMA = "gdmaker.pathgrid_v1/1"

# ---------------------------------------------------------------- conditions
MODES = ("cube", "ship", "ball", "ufo", "wave", "robot", "spider")       # v1 trains on cube and ship only
SPEEDS = ("0.5x", "1x", "2x", "3x", "4x")
BANDS = ("easy", "normal", "hard", "harder", "insane", "demon")
CADS = ("sparse", "steady", "busy", "burst")
TRS = ("steady", "build", "drop", "break")
N_INT = 5                    # INT 1..5, stored as 0..4
N_ENTRY = 17                 # entry height of the feet in blocks, 0..16
N_LEN = 17                   # section length in steps // 16, 0..16
# order of the condition columns everywhere (exporter arrays, trainer, inference)
COND_FIELDS = ("mode", "speed", "band", "mini", "upside", "int", "cad", "tr", "entry", "length")
COND_SIZES = {"mode": len(MODES), "speed": len(SPEEDS), "band": len(BANDS), "mini": 2, "upside": 2, "int": N_INT,
              "cad": len(CADS), "tr": len(TRS), "entry": N_ENTRY, "length": N_LEN}
STAGE2_COND = ("mode", "speed", "band", "mini", "upside", "int", "cad", "tr")   # stage 2 gets the path itself

# ---------------------------------------------------------------- stage 1 steps
X0 = -60.0
STEP = 15.0
CELL = 7.5
T_MAX = 256
DY_MAX = 8
N_DY = 2 * DY_MAX + 1
N_HEIGHT = 64                # feet height in rows, 0..63, a step input
ACTS = ("none", "press_start", "press_hold",
        "orb_yellow", "orb_pink", "orb_blue", "orb_green", "orb_red", "orb_black", "orb_dash", "orb_other",
        "pad_yellow", "pad_pink", "pad_blue", "pad_red", "pad_other",
        "grav_flip", "size_flip", "speed_change")
ACT_ID = {a: i for i, a in enumerate(ACTS)}
# object IDs -> action (gdmaker.learned.steplang.ORB_ID; pads: gd-levelgen object table, CLAUDE.md editor snapping)
ORB_ACT = {36: "orb_yellow", 141: "orb_pink", 84: "orb_blue", 1022: "orb_green", 1333: "orb_red", 1330: "orb_black",
           1704: "orb_dash", 1751: "orb_dash"}
PAD_ACT = {35: "pad_yellow", 140: "pad_pink", 67: "pad_blue", 1332: "pad_red"}
# when several things happen in one step, the first in this list is the step's action
ACT_PRIORITY = ("orb_yellow", "orb_pink", "orb_blue", "orb_green", "orb_red", "orb_black", "orb_dash", "orb_other",
                "pad_yellow", "pad_pink", "pad_blue", "pad_red", "pad_other", "grav_flip", "size_flip",
                "speed_change", "press_start", "press_hold", "none")

# ---------------------------------------------------------------- stage 2 grid
H = 40
W = 128
CTX = 32                     # columns of left context a continuing chunk is given
HOP = W - CTX                # chunk k starts at column 96 k
CENTRE = 20
HITBOX_ROWS = (19, 20)
SIZES = (0.5, 0.75, 1.0, 1.25, 1.5, 2.0)     # pathgrid.SIZES; size class 0 = no size key
N_SIZE = len(SIZES) + 1
N_ROT = 4
SOLID_EMPTY, SOLID_SOLID, SOLID_MASK = 0, 1, 2


def entry_class(yq0: int) -> int:
    return int(min(max(round((yq0 - 2) / 4.0), 0), N_ENTRY - 1))


def length_class(n_steps: int) -> int:
    return int(min(n_steps // 16, N_LEN - 1))


def height_input(yq: np.ndarray) -> np.ndarray:
    """Feet height in rows (centre - 2 rows), clipped to the embedding."""
    return np.clip(np.asarray(yq) - 2, 0, N_HEIGHT - 1)


def path_rows(yq0: int, dy: np.ndarray) -> np.ndarray:
    """yq of every step: yq0 plus the running sum of dy (dy in -8..+8, not the class index)."""
    return yq0 + np.cumsum(np.asarray(dy, dtype=np.int64))


def column_rows(yq_steps: np.ndarray, ncol: int) -> np.ndarray:
    """yq of every column (two columns a step; columns past the last step keep the last step's height)."""
    idx = np.minimum(np.arange(ncol) // 2, len(yq_steps) - 1)
    return np.asarray(yq_steps)[idx]


def n_columns(length: float) -> int:
    """Columns of a section (pathgrid.encode: from X0 to length + 60)."""
    return int(math.ceil((length + 60.0 - X0) / CELL))


def n_steps(length: float) -> int:
    return (n_columns(length) + 1) // 2


def chunk_starts(ncol: int) -> list[int]:
    if ncol <= W:
        return [0]
    return [HOP * k for k in range(1 + int(math.ceil((ncol - W) / HOP)))]


def ground_mask(col_yq: np.ndarray) -> np.ndarray:
    """[H, ncol] True where the cell is under the ground (absolute row < 0)."""
    r = np.arange(H)[:, None]
    return (np.asarray(col_yq)[None, :] + r - CENTRE) < 0


def hitbox_mask(ncol: int, valid: np.ndarray | None = None) -> np.ndarray:
    m = np.zeros((H, ncol), bool)
    m[list(HITBOX_ROWS), :] = True
    if valid is not None:
        m &= valid[None, :]
    return m


def size_index(size) -> int:
    return 0 if size is None else SIZES.index(size) + 1


# ---------------------------------------------------------------- pins
class PinIndex:
    """The canonical pin vocabulary (pathgrid.Vocab) as model indices: pin type 0 = none, 1..V = the vocabulary's
    types in its order, V+1 = mask (input only); variants numbered within their type."""

    def __init__(self, data: dict):
        self.types = list(data["types"])
        self.variants = {t: list(v) for t, v in data["variants"].items()}
        self.draw = {(t, _norm(v)): (int(oid), float(ox), float(oy)) for t, v, oid, ox, oy in data["draw"]}
        self.type_id = {t: i + 1 for i, t in enumerate(self.types)}
        self.n_variant = max((len(v) for v in self.variants.values()), default=1)

    @classmethod
    def from_vocab(cls, vocab) -> "PinIndex":
        variants: dict = {t: [] for t in vocab.types}
        for (t, v) in vocab.draw:
            if t in variants:
                variants[t].append(v)
        for t in variants:
            variants[t] = sorted(variants[t], key=lambda v: (str(type(v)), v))
        draw = [[t, v, oid, ox, oy] for (t, v), (oid, ox, oy) in vocab.draw.items() if t in variants]
        return cls({"types": vocab.types, "variants": variants, "draw": draw})

    def to_json(self) -> dict:
        return {"types": self.types, "variants": self.variants,
                "draw": [[t, v, oid, ox, oy] for (t, v), (oid, ox, oy) in sorted(self.draw.items(), key=str)]}

    @property
    def n_type(self) -> int:
        return len(self.types)

    def hazard_types(self) -> list[int]:
        """Type indices that may never touch the player's hitbox core: hazards, saws, slopes (solid)."""
        return [self.type_id[t] for t in self.types if t.startswith("hazard:") or t in ("saw", "slope")]

    def variant_counts(self) -> np.ndarray:
        """[V+1] how many variants each type index has (index 0, none, has 1)."""
        return np.array([1] + [len(self.variants[t]) for t in self.types], dtype=np.int64)

    def encode(self, cls: tuple) -> tuple[int, int, int, int, int, int]:
        """(type index, variant index, turns, flip x, flip y, size index) of a canonical class from pathgrid."""
        t, v, rot, fx, fy, size = cls
        return (self.type_id[t], self.variants[t].index(_norm(v)), int(rot), int(fx), int(fy), size_index(size))

    def decode(self, ti: int, vi: int, rot: int, fx: int, fy: int, si: int) -> tuple[tuple, tuple]:
        """(canonical class, (object ID, offset x, offset y)) for pathgrid.decode."""
        t = self.types[ti - 1]
        v = self.variants[t][min(vi, len(self.variants[t]) - 1)]
        if t == "saw":
            rot, fx, fy = 0, 0, 0
        size = None if si == 0 else SIZES[si - 1]
        return (t, v, int(rot), int(fx), int(fy), size), self.draw[(t, _norm(v))]


def _norm(v):
    return float(v) if isinstance(v, float) else v


# ---------------------------------------------------------------- model sizes
STAGE1_CFG = dict(d_model=256, n_layers=4, n_heads=4, d_ff=1024, t_max=T_MAX, n_dy=N_DY, n_act=len(ACTS),
                  n_height=N_HEIGHT, ln_eps=1e-5)
STAGE2_CFG = dict(widths=[64, 128, 192, 256], d_cond=128, d_pin=16, d_act=8, groups=8, attn_heads=4, gn_eps=1e-5,
                  h=H, w=W, n_act=len(ACTS), n_rot=N_ROT, n_size=N_SIZE)
STAGE2_IN_FIXED = 4 + 3      # path_hitbox, path_signed_dy, ground_mask, known_mask, solid state one-hot (3)


def model_config(pins: PinIndex) -> dict:
    """The model_config.json the exporter writes and both the trainer and the inference read."""
    s2 = dict(STAGE2_CFG, n_type=pins.n_type, n_variant=pins.n_variant)
    return {"schema": SCHEMA, "cond_sizes": COND_SIZES, "cond_fields": list(COND_FIELDS),
            "stage2_cond": list(STAGE2_COND), "acts": list(ACTS), "stage1": dict(STAGE1_CFG, cond_sizes=COND_SIZES),
            "stage2": dict(s2, cond_sizes={k: COND_SIZES[k] for k in STAGE2_COND}), "pins": pins.to_json(),
            "geometry": {"x0": X0, "step": STEP, "cell": CELL, "h": H, "w": W, "ctx": CTX, "centre": CENTRE,
                         "hitbox_rows": list(HITBOX_ROWS), "dy_max": DY_MAX}}
