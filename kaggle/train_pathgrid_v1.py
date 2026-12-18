"""Two-stage path-conditioned s7 model, v1 (cube + ship). Runs on Kaggle; NOT on the dev PC (no PyTorch there).
docs/LEARNED_DESIGN_PLAN.md §11, TASK-003. NOT RUN YET: uploading the training data and any GPU run need the
developer's explicit OK (CLAUDE.md: level-derived data on Kaggle, GPU time).

What it does
1. Reads the export of scripts/export_pathgrid_data.py from the attached dataset: model_config.json, train_*.npz,
   val_*.npz (gdmaker/learned/dataset_v2.py pack(): conditions, path steps, path-relative grids; no level IDs).
2. Stage 1 (path and actions): a causal transformer over the 15-unit steps of a section; position 0 holds the
   conditions, position p >= 1 step p-1; the output at p predicts step p's height change (17 classes) and action.
3. Stage 2 (the grid): a U-Net over 40 x 128 path-relative chunks of 7.5-unit cells, trained MaskGIT-style: a random
   share of the cells (cosine schedule) is masked and predicted; with probability 0.5 the chunk's first 0..32 columns
   are given whole (left context), so the same model starts a section and continues one across chunks. Loss: solid
   (2 classes) and pin type (none + 38) on masked cells, pin types weighted against "none"; variant (only among the
   type's own), turns, flips and size where the target has a pin.
   Since TASK-007 (not run yet) a chunk is masked in one of three ways, CFG["s2_mask_modes"] giving the shares:
   "joint" (solid and pin hidden in the same cells: the v1 recipe), "terrain" (every pin hidden, a share of the
   solids hidden: what the decoder sees while it draws the terrain) and "pins" (every solid given, a share of the
   pins hidden: what it sees while it places pins on the finished terrain). infer_v2's decoder draws pins after the
   terrain only for weights trained with "terrain" and "pins". CFG["pin_focal_gamma"] > 0 turns the pin loss into a
   focal loss (0 in the repository: off for the first v2 run). model_config.json records both and the pin weight
   under "training", for the decoder.
4. Exports for the dev PC: stage1_weights.npz, stage2_weights.npz (every parameter as float32, names and shapes =
   STAGE1_WEIGHT_SPEC / STAGE2_WEIGHT_SPEC, checked here against the modules and locally against
   gdmaker/learned/infer_v2.py by tests/test_pathgrid_pipeline.py), model_config.json, parity.npz (fixed inputs and
   this script's outputs, for infer_v2.check_parity), metrics.json; and model_stage1.pt / model_stage2.pt.

Budget: CFG["stage1_minutes"] + CFG["stage2_minutes"] of training (15 + 65 = 80 minutes) on one T4, under 2
GPU-hours with the start-up, validation and export around it. patience and max_epochs are set so that the clock,
not an early stop, normally ends a stage: the learning rate decays by the share of the minutes used (lr_at), so a
stage that stops early stops with a high rate (TASK-009; the pilot stopped by patience 5 well before its minutes).
Memory: the examples stay in the shards' own packed arrays (load_split); a batch slices what it needs. On CUDA training
runs in float16 autocast with a GradScaler; the learning rate decays by wall-clock share of each stage's minutes to 5%
of its base (lr_at). parity.npz is written in float32 on the CPU.
Without a GPU it does what NO_GPU says ("smoke": a few batches of each stage, then the full export).
"""
import glob
import json
import math
import os
import random
import time

import numpy as np

if os.environ.get("PATHGRID_NO_TORCH"):     # tests on the dev PC import the contract only (PyTorch is blocked there)
    torch = nn = F = None
else:
    import torch
    import torch.nn as nn
    import torch.nn.functional as F

CFG = dict(run="v2", seed=0, stage1_minutes=15.0, stage2_minutes=65.0, max_epochs=400, patience=12,
           s1_tokens_per_batch=32000, s1_lr=3e-4, s1_dropout=0.1,
           s2_batch=48, s2_lr=2e-4, s2_dropout=0.05, pin_weight=4.0, aux_weight=0.5, warmup=300, weight_decay=0.01,
           grad_clip=1.0, val_batches=40, log_every=100,
           # how a stage-2 chunk is masked (shares; see stage2_sample). {"joint": 1.0} is the v1 recipe.
           s2_mask_modes=dict(joint=0.2, terrain=0.4, pins=0.4),
           # 0 = plain weighted cross-entropy (the v1 recipe). Kept at 0 for the first v2 run (TASK-008): the mask
           # modes and the larger export are the change under test, and a focal loss on top could not be told apart.
           pin_focal_gamma=0.0)
MASK_MODES = ("joint", "terrain", "pins")
# "smoke": only proves the script runs from start to end (a few batches per stage, then the full export). Says nothing
# about the model. This is the value kept in the repository.
NO_GPU = "smoke"
NO_GPU_CFG = {"smoke": dict(s1_batches=4, s2_batches=4, val_batches=2, s1_tokens_per_batch=4000, s2_batch=4)}

# contract constants (gdmaker/learned/contract_v2.py; the exported model_config.json carries them too)
H, W, CTX, CENTRE = 40, 128, 32, 20
HITBOX_ROWS = (19, 20)
DY_MAX = 8
COND_FIELDS = ("mode", "speed", "band", "mini", "upside", "int", "cad", "tr", "entry", "length")
STAGE2_IN_FIXED = 7


# ================================================================ the weight contract (no PyTorch needed)
def STAGE1_WEIGHT_SPEC(c: dict) -> dict:
    """Every parameter of Stage1Model below: state_dict name -> shape."""
    d, ff = c["d_model"], c["d_ff"]
    spec = {}
    for f, n in c["cond_sizes"].items():                          # self.cond = ModuleDict of Embedding
        spec[f"cond.{f}.weight"] = (n, d)
    for name, n in (("dy", c["n_dy"]), ("act", c["n_act"]), ("h", c["n_height"])):   # self.step = ModuleDict
        spec[f"step.{name}.weight"] = (n, d)
    spec["pos.weight"] = (c["t_max"] + 1, d)
    for i in range(c["n_layers"]):                                # self.blocks = ModuleList of S1Block
        b = f"blocks.{i}"
        spec.update({f"{b}.ln1.weight": (d,), f"{b}.ln1.bias": (d,),
                     f"{b}.attn.qkv.weight": (3 * d, d), f"{b}.attn.qkv.bias": (3 * d,),
                     f"{b}.attn.out.weight": (d, d), f"{b}.attn.out.bias": (d,),
                     f"{b}.ln2.weight": (d,), f"{b}.ln2.bias": (d,),
                     f"{b}.mlp.fc1.weight": (ff, d), f"{b}.mlp.fc1.bias": (ff,),
                     f"{b}.mlp.fc2.weight": (d, ff), f"{b}.mlp.fc2.bias": (d,)})
    spec.update({"ln_f.weight": (d,), "ln_f.bias": (d,),
                 "head_dy.weight": (c["n_dy"], d), "head_dy.bias": (c["n_dy"],),
                 "head_act.weight": (c["n_act"], d), "head_act.bias": (c["n_act"],)})
    return spec


def _s2_blocks(c):
    c0, c1, c2, c3 = c["widths"]
    return (("enc0", c0, c0), ("enc1", c1, c1), ("enc2", c2, c2), ("mid0", c3, c3), ("mid1", c3, c3),
            ("dec2", c3 + c2, c2), ("dec1", c2 + c1, c1), ("dec0", c1 + c0, c0))


def _s2_heads(c):
    return (("solid", 2), ("pin", c["n_type"] + 1), ("variant", c["n_variant"]), ("rot", c["n_rot"]), ("fx", 2),
            ("fy", 2), ("size", c["n_size"]))


def STAGE2_WEIGHT_SPEC(c: dict) -> dict:
    """Every parameter of Stage2Model below: state_dict name -> shape."""
    dc = c["d_cond"]
    c0, c1, c2, c3 = c["widths"]
    spec = {f"cond.{f}.weight": (n, dc) for f, n in c["cond_sizes"].items()}
    spec.update({"cond_mlp.weight": (dc, dc), "cond_mlp.bias": (dc,),
                 "emb_pin.weight": (c["n_type"] + 2, c["d_pin"]), "emb_act.weight": (c["n_act"], c["d_act"]),
                 "stem.weight": (c0, STAGE2_IN_FIXED + c["d_pin"] + c["d_act"], 3, 3), "stem.bias": (c0,)})
    for name, ci, co in _s2_blocks(c):
        spec.update({f"{name}.gn1.weight": (ci,), f"{name}.gn1.bias": (ci,),
                     f"{name}.conv1.weight": (co, ci, 3, 3), f"{name}.conv1.bias": (co,),
                     f"{name}.film.weight": (2 * co, dc), f"{name}.film.bias": (2 * co,),
                     f"{name}.gn2.weight": (co,), f"{name}.gn2.bias": (co,),
                     f"{name}.conv2.weight": (co, co, 3, 3), f"{name}.conv2.bias": (co,)})
        if ci != co:
            spec.update({f"{name}.skip.weight": (co, ci, 1, 1), f"{name}.skip.bias": (co,)})
    for i, (ci, co) in enumerate(((c0, c1), (c1, c2), (c2, c3))):
        spec.update({f"down{i}.weight": (co, ci, 3, 3), f"down{i}.bias": (co,)})
    spec.update({"attn.gn.weight": (c3,), "attn.gn.bias": (c3,), "attn.qkv.weight": (3 * c3, c3),
                 "attn.qkv.bias": (3 * c3,), "attn.out.weight": (c3, c3), "attn.out.bias": (c3,),
                 "out_gn.weight": (c0,), "out_gn.bias": (c0,)})
    for k, n in _s2_heads(c):
        spec.update({f"head.{k}.weight": (n, c0, 1, 1), f"head.{k}.bias": (n,)})
    return spec


# ================================================================ data (NumPy; shared by both stages)
def find_input() -> str:
    hits = glob.glob("/kaggle/input/**/model_config.json", recursive=True) + glob.glob("model_config.json")
    if not hits:
        raise SystemExit("model_config.json not found: add the s7 dataset to the notebook")
    return os.path.dirname(hits[0])


GRID_KEYS = ("solid", "pin", "var", "rot", "fx", "fy", "size")


def load_split(folder: str, split: str) -> dict:
    """All shards of a split as one packed store: the shards' own flat arrays joined, nothing copied per example.

    cond [N,10], yq0 [N], s1_off / s2_off [N+1] (global offsets), dy / act [all steps], solid ... size
    [all columns, H] uint8. Example i's steps are dy[s1_off[i]:s1_off[i+1]], its columns solid[s2_off[i]:s2_off[i+1]];
    stage1_batches and stage2_sample slice them when a batch is built. Loaded one key at a time, so the peak is the
    packed store plus one key of every shard."""
    files = sorted(glob.glob(os.path.join(folder, f"{split}_*.npz")))
    if not files:
        raise SystemExit(f"no {split}_*.npz in {folder}")
    out = {}
    offs = {"s1_off": [], "s2_off": []}
    ends = {"s1_off": 0, "s2_off": 0}
    for f in files:
        with np.load(f) as z:
            for k in offs:
                o = z[k].astype(np.int64)
                offs[k].append(o[:-1] + ends[k])
                ends[k] += int(o[-1])
    for k in offs:
        out[k] = np.concatenate(offs[k] + [np.array([ends[k]], np.int64)])
    for k in ("cond", "yq0", "dy", "act") + GRID_KEYS:
        parts = []
        for f in files:
            with np.load(f) as z:
                parts.append(z[k])
        out[k] = np.concatenate(parts)
        del parts
    if len(out["s1_off"]) != len(out["yq0"]) + 1 or out["s2_off"][-1] != len(out["solid"]):
        raise SystemExit(f"{split}: shard offsets do not match their arrays")
    return out


def n_examples(store: dict) -> int:
    return len(store["yq0"])


def example_steps(store: dict, i: int, max_steps: int | None = None):
    """Example i's path steps: dy (rows, -8..8) and action, as int64 arrays."""
    a, b = int(store["s1_off"][i]), int(store["s1_off"][i + 1])
    if max_steps is not None:
        b = min(b, a + max_steps)
    return store["dy"][a:b].astype(np.int64), store["act"][a:b].astype(np.int64)


def coverage_order(cond, rng, power=0.0):
    """Optional training-only resampling. Cap the relative odds of a rare row at 4:1."""
    if not power:
        return rng.permutation(len(cond))
    _, ids, counts = np.unique(cond[:, :3], axis=0, return_inverse=True, return_counts=True)
    weights = np.minimum(4., (counts.max() / counts[ids.ravel()]) ** power)
    return rng.choice(len(cond), len(cond), replace=True, p=weights / weights.sum())


def stage1_batches(store: dict, tokens: int, rng, max_steps: int | None = None, idx=None):
    """Batches of sections of similar length; arrays cond [B,10], dy class, act, height input [B,T], mask [B,T]."""
    idx = np.arange(n_examples(store)) if idx is None else np.asarray(idx)
    lens = np.diff(store["s1_off"])[idx]
    if max_steps is not None:
        lens = np.minimum(lens, max_steps)
    order = idx[np.argsort(lens, kind="stable")]
    length = dict(zip(idx.tolist(), lens.tolist()))
    groups, cur, longest = [], [], 0
    for i in order.tolist():
        longest = max(longest, length[i])
        if cur and longest * (len(cur) + 1) > tokens:
            groups.append(cur)
            cur, longest = [], length[i]
        cur.append(i)
    if cur:
        groups.append(cur)
    if rng is not None:
        rng.shuffle(groups)
    for g in groups:
        T = max(length[i] for i in g)
        cond = store["cond"][g].astype(np.int64)
        dy = np.zeros((len(g), T), np.int64)
        act = np.zeros((len(g), T), np.int64)
        hh = np.zeros((len(g), T), np.int64)
        mask = np.zeros((len(g), T), bool)
        for r, i in enumerate(g):
            d, a_ = example_steps(store, i, max_steps)
            n = len(d)
            dy[r, :n] = d + DY_MAX
            act[r, :n] = a_
            hh[r, :n] = np.clip(int(store["yq0"][i]) + np.cumsum(d) - 2, 0, 63)
            mask[r, :n] = True
        yield cond, dy, act, hh, mask


def stage2_sample(store: dict, i: int, rng: np.random.Generator, n_type: int, train: bool = True,
                  modes: dict | None = None) -> dict:
    """One 40 x 128 training chunk of example i: inputs, targets and which cells are masked.

    ``modes`` gives the share of each way of masking (MASK_MODES); None or {"joint": 1} is the v1 recipe and draws
    the same random numbers as before. A share of the free cells (cosine schedule) is picked, then
    - "joint": solid and pin are hidden in those cells;
    - "terrain": the solid is hidden in those cells and the pin in every free cell;
    - "pins": the pin is hidden in those cells and every solid is given.
    Cells under the ground, outside the section and in the left context are never hidden. ``solid_masked`` and
    ``pin_masked`` say where each loss applies; ``masked`` is their union."""
    c0 = int(store["s2_off"][i])
    ncol = int(store["s2_off"][i + 1]) - c0
    dy, act = example_steps(store, i)
    if ncol > W:
        a = int(rng.integers(0, ncol - W + 1)) if train else 0
    else:
        a = 0
    cols = np.arange(a, a + W)
    inside = cols < ncol
    cc = np.minimum(cols, ncol - 1)
    yq = int(store["yq0"][i]) + np.cumsum(dy)
    col_yq = yq[np.minimum(cc // 2, len(yq) - 1)]
    col_act = act[np.minimum(cc // 2, len(act) - 1)]
    tgt = np.stack([store[k][c0 + cc] for k in GRID_KEYS]).transpose(0, 2, 1).astype(np.int64)   # 7 H W
    ground = (col_yq[None, :] + np.arange(H)[:, None] - CENTRE) < 0
    fixed = ground | ~inside[None, :]
    tgt[:, fixed] = 0
    hitbox = np.zeros((H, W), bool)
    hitbox[list(HITBOX_ROWS), :] = True
    hitbox &= inside[None, :]
    act_map = np.zeros((H, W), np.int64)
    act_map[list(HITBOX_ROWS), :] = col_act[None, :]
    # which cells the model must predict
    known = fixed.copy()
    if rng.random() < 0.5:
        known[:, :int(rng.integers(0, CTX + 1))] = True
    free = ~known
    ratio = math.cos(math.pi / 2 * rng.random()) if train else 0.5
    masked = free & (rng.random((H, W)) < ratio)
    if free.any() and not masked.any():
        idx = np.flatnonzero(free)
        masked.flat[idx[int(rng.integers(0, len(idx)))]] = True
    mode = pick_mask_mode(modes, rng)
    solid_masked = masked if mode != "pins" else np.zeros_like(masked)
    pin_masked = free if mode == "terrain" else masked
    solid_in = np.where(solid_masked, 2, tgt[0])
    pin_in = np.where(pin_masked, n_type + 1, tgt[1])
    return {"solid_in": solid_in, "pin_in": pin_in, "hitbox": hitbox, "ground": ground, "act": act_map,
            "masked": solid_masked | pin_masked, "solid_masked": solid_masked, "pin_masked": pin_masked,
            "mode": np.int64(MASK_MODES.index(mode)), "tgt": tgt}


def pick_mask_mode(modes: dict | None, rng: np.random.Generator) -> str:
    """One of MASK_MODES by its share. With "joint" alone no random number is drawn (the v1 stream stays as it was)."""
    shares = {k: float(v) for k, v in (modes or {"joint": 1.0}).items() if float(v) > 0}
    unknown = sorted(set(shares) - set(MASK_MODES))
    if unknown or not shares:
        raise ValueError(f"s2_mask_modes needs positive shares of {MASK_MODES}, got {modes}")
    if list(shares) == ["joint"]:
        return "joint"
    names = [m for m in MASK_MODES if m in shares]
    p = np.array([shares[m] for m in names])
    return names[int(rng.choice(len(names), p=p / p.sum()))]


def focal_factor(p_true, gamma: float):
    """(1 - p)^gamma: how much a cell counts in the focal loss, given the probability of its true class. Works on
    NumPy arrays and on tensors."""
    return (1.0 - p_true) ** gamma


def training_record(cfg: dict) -> dict:
    """What gdmaker/learned/infer_v2.training_of reads from model_config.json: the decoder takes the pin weight and
    the focal exponent out of the pin logits again, and draws pins after the terrain only if "terrain" and "pins"
    masks were trained."""
    return {"run": cfg["run"], "pin_weight": float(cfg["pin_weight"]),
            "pin_focal_gamma": float(cfg.get("pin_focal_gamma", 0.0)),
            "s2_mask_modes": {k: float(v) for k, v in (cfg.get("s2_mask_modes") or {"joint": 1.0}).items()}}


def stack(samples: list) -> dict:
    return {k: np.stack([s[k] for s in samples]) for k in samples[0]}


# ================================================================ the models (PyTorch)
if torch is not None:
    class S1Attn(nn.Module):
        def __init__(self, d, nh):
            super().__init__()
            self.nh = nh
            self.qkv = nn.Linear(d, 3 * d)
            self.out = nn.Linear(d, d)

        def forward(self, x):
            B, T, d = x.shape
            q, k, v = self.qkv(x).view(B, T, 3, self.nh, d // self.nh).permute(2, 0, 3, 1, 4)
            y = F.scaled_dot_product_attention(q, k, v, is_causal=True)
            return self.out(y.transpose(1, 2).reshape(B, T, d))

    class S1MLP(nn.Module):
        def __init__(self, d, ff):
            super().__init__()
            self.fc1 = nn.Linear(d, ff)
            self.fc2 = nn.Linear(ff, d)

        def forward(self, x):
            return self.fc2(F.gelu(self.fc1(x), approximate="tanh"))

    class S1Block(nn.Module):
        def __init__(self, c, dropout):
            super().__init__()
            d = c["d_model"]
            self.ln1 = nn.LayerNorm(d, eps=c["ln_eps"])
            self.attn = S1Attn(d, c["n_heads"])
            self.ln2 = nn.LayerNorm(d, eps=c["ln_eps"])
            self.mlp = S1MLP(d, c["d_ff"])
            self.drop = nn.Dropout(dropout)

        def forward(self, x):
            x = x + self.drop(self.attn(self.ln1(x)))
            return x + self.drop(self.mlp(self.ln2(x)))

    class Stage1Model(nn.Module):
        def __init__(self, c, dropout=0.0):
            super().__init__()
            d = c["d_model"]
            self.fields = list(c["cond_sizes"])
            self.cond = nn.ModuleDict({f: nn.Embedding(n, d) for f, n in c["cond_sizes"].items()})
            self.step = nn.ModuleDict({"dy": nn.Embedding(c["n_dy"], d), "act": nn.Embedding(c["n_act"], d),
                                       "h": nn.Embedding(c["n_height"], d)})
            self.pos = nn.Embedding(c["t_max"] + 1, d)
            self.blocks = nn.ModuleList([S1Block(c, dropout) for _ in range(c["n_layers"])])
            self.ln_f = nn.LayerNorm(d, eps=c["ln_eps"])
            self.head_dy = nn.Linear(d, c["n_dy"])
            self.head_act = nn.Linear(d, c["n_act"])
            self.drop = nn.Dropout(dropout)

        def forward(self, cond, dy, act, hh):
            """cond [B,10] (COND_FIELDS order), dy/act/hh [B,T] -> logits [B,T,n_dy], [B,T,n_act]."""
            c0 = sum(self.cond[f](cond[:, COND_FIELDS.index(f)]) for f in self.fields)[:, None]
            steps = self.step["dy"](dy[:, :-1]) + self.step["act"](act[:, :-1]) + self.step["h"](hh[:, :-1])
            x = torch.cat([c0, steps], 1)
            x = self.drop(x + self.pos(torch.arange(x.shape[1], device=x.device))[None])
            for b in self.blocks:
                x = b(x)
            x = self.ln_f(x)
            return self.head_dy(x), self.head_act(x)

    class RB(nn.Module):
        def __init__(self, ci, co, dc, groups, eps, dropout):
            super().__init__()
            self.gn1 = nn.GroupNorm(groups, ci, eps=eps)
            self.conv1 = nn.Conv2d(ci, co, 3, padding=1)
            self.film = nn.Linear(dc, 2 * co)
            self.gn2 = nn.GroupNorm(groups, co, eps=eps)
            self.conv2 = nn.Conv2d(co, co, 3, padding=1)
            self.skip = nn.Conv2d(ci, co, 1) if ci != co else None
            self.drop = nn.Dropout(dropout)

        def forward(self, x, cs):
            h = self.conv1(F.silu(self.gn1(x)))
            scale, shift = self.film(cs).chunk(2, 1)
            h = self.gn2(h) * (1 + scale[:, :, None, None]) + shift[:, :, None, None]
            h = self.conv2(self.drop(F.silu(h)))
            return h + (self.skip(x) if self.skip is not None else x)

    class S2Attn(nn.Module):
        def __init__(self, ch, heads, groups, eps):
            super().__init__()
            self.nh = heads
            self.gn = nn.GroupNorm(groups, ch, eps=eps)
            self.qkv = nn.Linear(ch, 3 * ch)
            self.out = nn.Linear(ch, ch)

        def forward(self, x):
            B, Ch, Hh, Ww = x.shape
            t = self.gn(x).flatten(2).transpose(1, 2)
            q, k, v = self.qkv(t).view(B, Hh * Ww, 3, self.nh, Ch // self.nh).permute(2, 0, 3, 1, 4)
            y = F.scaled_dot_product_attention(q, k, v)
            y = self.out(y.transpose(1, 2).reshape(B, Hh * Ww, Ch))
            return x + y.transpose(1, 2).reshape(B, Ch, Hh, Ww)

    class Stage2Model(nn.Module):
        def __init__(self, c, dropout=0.0):
            super().__init__()
            dc, g, eps = c["d_cond"], c["groups"], c["gn_eps"]
            c0, c1, c2, c3 = c["widths"]
            self.n_type = c["n_type"]
            self.fields = list(c["cond_sizes"])
            self.cond = nn.ModuleDict({f: nn.Embedding(n, dc) for f, n in c["cond_sizes"].items()})
            self.cond_mlp = nn.Linear(dc, dc)
            self.emb_pin = nn.Embedding(c["n_type"] + 2, c["d_pin"])
            self.emb_act = nn.Embedding(c["n_act"], c["d_act"])
            self.stem = nn.Conv2d(STAGE2_IN_FIXED + c["d_pin"] + c["d_act"], c0, 3, padding=1)
            for name, ci, co in _s2_blocks(c):
                setattr(self, name, RB(ci, co, dc, g, eps, dropout))
            self.down0 = nn.Conv2d(c0, c1, 3, stride=2, padding=1)
            self.down1 = nn.Conv2d(c1, c2, 3, stride=2, padding=1)
            self.down2 = nn.Conv2d(c2, c3, 3, stride=2, padding=1)
            self.attn = S2Attn(c3, c["attn_heads"], g, eps)
            self.out_gn = nn.GroupNorm(g, c0, eps=eps)
            self.head = nn.ModuleDict({k: nn.Conv2d(c0, n, 1) for k, n in _s2_heads(c)})

        def cond_vector(self, cond):
            c = sum(self.cond[f](cond[:, COND_FIELDS.index(f)]) for f in self.fields)
            return F.silu(self.cond_mlp(F.silu(c)))

        def inputs(self, solid_in, pin_in, hitbox, ground, act):
            B = solid_in.shape[0]
            known = (solid_in != 2).float()
            sdy = ((torch.arange(H, device=solid_in.device) - CENTRE) / CENTRE).float()[None, :, None].expand(B, H, W)
            onehot = F.one_hot(solid_in, 3).permute(0, 3, 1, 2).float()
            pe = self.emb_pin(pin_in).permute(0, 3, 1, 2)
            ae = self.emb_act(act).permute(0, 3, 1, 2)
            fixed = torch.stack([hitbox.float(), sdy, ground.float(), known], 1)
            return torch.cat([fixed, onehot, pe, ae], 1)

        def forward(self, x, cs):
            up = lambda t: F.interpolate(t, scale_factor=2, mode="nearest")     # noqa: E731
            s0 = self.enc0(self.stem(x), cs)
            s1 = self.enc1(self.down0(s0), cs)
            s2 = self.enc2(self.down1(s1), cs)
            h = self.mid1(self.attn(self.mid0(self.down2(s2), cs)), cs)
            h = self.dec2(torch.cat([up(h), s2], 1), cs)
            h = self.dec1(torch.cat([up(h), s1], 1), cs)
            h = self.dec0(torch.cat([up(h), s0], 1), cs)
            h = F.silu(self.out_gn(h))
            return {k: self.head[k](h) for k in self.head}


def check_spec(model, spec: dict, what: str) -> None:
    got = {k: tuple(v.shape) for k, v in model.state_dict().items()}
    if got != {k: tuple(v) for k, v in spec.items()}:
        missing, extra = sorted(set(spec) - set(got)), sorted(set(got) - set(spec))
        wrong = [k for k in spec if k in got and got[k] != tuple(spec[k])]
        raise SystemExit(f"{what} does not match its weight spec: missing {missing[:5]} extra {extra[:5]} "
                         f"shape {wrong[:5]}")


# ================================================================ training
LR_FLOOR = 0.05


def lr_at(step: int, base: float, warmup: int, progress: float, floor: float = LR_FLOOR) -> float:
    """Linear warm-up over the first ``warmup`` steps, then cosine decay by wall-clock progress (elapsed share of the
    stage's minutes, 0..1) from base down to floor * base. Driving the decay by time, not by a guessed step count,
    means the rate never reaches zero early on a GPU faster or slower than expected."""
    if step < warmup:
        return base * (step + 1) / warmup
    p = min(1.0, max(0.0, progress))
    return base * (floor + (1.0 - floor) * 0.5 * (1.0 + math.cos(math.pi * p)))


def s1_loss(model, batch, device):
    cond, dy, act, hh, mask = (torch.as_tensor(a, device=device) for a in batch)
    ldy, lact = model(cond, dy, act, hh)
    m = mask.reshape(-1)
    l1 = F.cross_entropy(ldy.reshape(-1, ldy.shape[-1])[m], dy.reshape(-1)[m])
    l2 = F.cross_entropy(lact.reshape(-1, lact.shape[-1])[m], act.reshape(-1)[m])
    acc = (ldy.argmax(-1) == dy).reshape(-1)[m].float().mean()
    return l1 + l2, {"dy": float(l1), "act": float(l2), "dy_acc": float(acc)}


def pin_loss(logits, y, weight, gamma: float):
    """Class-weighted cross-entropy over [N, V+1] logits, each cell scaled by focal_factor when gamma > 0. With
    gamma = 0 it equals F.cross_entropy(logits, y, weight=weight) (the weighted mean)."""
    logp = F.log_softmax(logits.float(), -1).gather(-1, y[:, None])[:, 0]
    w = weight[y]
    scale = w * focal_factor(logp.exp(), gamma) if gamma > 0 else w
    return -(scale * logp).sum() / w.sum().clamp_min(1e-8)


def s2_loss(model, b, cond, device, cfg, n_var, pin_w):
    t = {k: torch.as_tensor(v, device=device) for k, v in b.items()}
    cs = model.cond_vector(torch.as_tensor(cond, device=device))
    out = model(model.inputs(t["solid_in"], t["pin_in"], t["hitbox"], t["ground"], t["act"]), cs)
    ms, m = t["solid_masked"], t["pin_masked"]          # where the solid / the pin was hidden from the model
    tgt = t["tgt"]
    ce = lambda logits, y, sel, w=None: F.cross_entropy(logits.permute(0, 2, 3, 1)[sel], y[sel], weight=w)  # noqa
    l_solid = ce(out["solid"], tgt[:, 0], ms) if ms.any() else torch.zeros((), device=device)
    l_pin = (pin_loss(out["pin"].permute(0, 2, 3, 1)[m], tgt[:, 1][m], pin_w, float(cfg.get("pin_focal_gamma", 0.0)))
             if m.any() else torch.zeros((), device=device))
    has = m & (tgt[:, 1] > 0)
    aux = torch.zeros((), device=device)
    if has.any():
        lv = out["variant"].permute(0, 2, 3, 1)[has]
        nv = n_var[tgt[:, 1][has]]
        lv = lv.masked_fill(torch.arange(lv.shape[-1], device=device)[None] >= nv[:, None], -1e4)
        aux = F.cross_entropy(lv, tgt[:, 2][has])
        for k, j in (("rot", 3), ("fx", 4), ("fy", 5), ("size", 6)):
            aux = aux + ce(out[k], tgt[:, j], has)
    pred = out["pin"].argmax(1)
    correct = (pred == tgt[:, 1]) & has
    pin_hit = correct.sum() / has.sum().clamp_min(1)
    precision = correct.sum() / ((pred > 0) & m).sum().clamp_min(1)
    solid_acc = (out["solid"].argmax(1) == tgt[:, 0])[ms].float().mean() if ms.any() else torch.ones(())
    loss = l_solid + l_pin + cfg["aux_weight"] * aux
    return loss, {"solid": float(l_solid), "pin": float(l_pin), "aux": float(aux), "solid_acc": float(solid_acc),
                  "pin_acc_on_pins": float(pin_hit), "typed_pin_precision": float(precision)}


def train_stage(name, model, make_batches, loss_fn, device, cfg, minutes, lr, max_batches=None):
    """Train until the stage's minutes are used, patience runs out, or (smoke) max_batches. On CUDA the forward passes
    run in float16 autocast with a GradScaler; on CPU everything stays float32. Keeps the best validation state."""
    amp = device == "cuda"
    opt = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=cfg["weight_decay"])
    scaler = torch.amp.GradScaler("cuda", enabled=amp)
    t0, step, best, since, hist = time.time(), 0, float("inf"), 0, []
    budget = minutes * 60
    best_state = None
    for epoch in range(cfg["max_epochs"]):
        model.train()
        for batch in make_batches("train", epoch):
            for gp in opt.param_groups:
                gp["lr"] = lr_at(step, lr, cfg["warmup"], (time.time() - t0) / budget)
            with torch.autocast("cuda", dtype=torch.float16, enabled=amp):
                loss, parts = loss_fn(model, batch)
            opt.zero_grad(set_to_none=True)
            scaler.scale(loss).backward()
            scaler.unscale_(opt)
            torch.nn.utils.clip_grad_norm_(model.parameters(), cfg["grad_clip"])
            scaler.step(opt)
            scaler.update()
            step += 1
            if step % cfg["log_every"] == 0:
                print(f"{name} step {step} lr {opt.param_groups[0]['lr']:.2e} loss {float(loss):.4f} {parts} "
                      f"{time.time() - t0:.0f}s", flush=True)
            if (max_batches and step >= max_batches) or time.time() - t0 > budget:
                break
        model.eval()
        with torch.no_grad(), torch.autocast("cuda", dtype=torch.float16, enabled=amp):
            vals = [loss_fn(model, b) for _, b in zip(range(cfg["val_batches"]), make_batches("val", 0))]
        v = sum(float(l) for l, _ in vals) / max(1, len(vals))
        parts = {k: round(sum(p[k] for _, p in vals) / max(1, len(vals)), 4) for k in (vals[0][1] if vals else {})}
        hist.append({"epoch": epoch, "step": step, "val": round(v, 4), **parts, "s": round(time.time() - t0),
                     "lr": opt.param_groups[0]["lr"]})
        print(f"{name} epoch {epoch} val {v:.4f} {parts}", flush=True)
        if v < best - 1e-4:
            best, since = v, 0
            best_state = {k: t.detach().cpu().clone() for k, t in model.state_dict().items()}
        else:
            since += 1
        if since >= cfg["patience"] or (max_batches and step >= max_batches) or time.time() - t0 > budget:
            break
    if best_state is not None:
        model.load_state_dict(best_state)
    return hist


# ================================================================ export
def export(model, spec, path):
    check_spec(model, spec, path)
    arrays = {k: v.detach().cpu().float().numpy() for k, v in model.state_dict().items()}
    np.savez(path, **arrays)


def parity(m1, m2, cfg_all, val, out_dir, device):
    """Fixed inputs and this script's outputs (float32, eval mode, CPU, no autocast), for infer_v2.check_parity on the
    dev PC. Uses the first validation example, its first 64 steps for stage 1."""
    rng = np.random.default_rng(123)
    m1c, m2c = m1.to("cpu").float().eval(), m2.to("cpu").float().eval()
    dy, act = example_steps(val, 0, 64)
    cond = val["cond"][0].astype(np.int64)
    batch = next(stage1_batches(val, 10 ** 6, None, max_steps=64, idx=[0]))
    with torch.no_grad():
        ldy, lact = m1c(*(torch.as_tensor(a) for a in batch[:4]))
        b = stack([stage2_sample(val, 0, rng, cfg_all["stage2"]["n_type"], train=False)])
        cs = m2c.cond_vector(torch.as_tensor(cond[None]))
        o = m2c(m2c.inputs(*(torch.as_tensor(b[k]) for k in ("solid_in", "pin_in", "hitbox", "ground", "act"))), cs)
    np.savez(os.path.join(out_dir, "parity.npz"), s1_cond=cond, s1_yq0=np.int64(val["yq0"][0]), s1_dy=dy,
             s1_act=act, s1_logits_dy=ldy[0].numpy(), s1_logits_act=lact[0].numpy(),
             s2_cond=cond, **{f"s2_in_{k}": b[k][0] for k in ("solid_in", "pin_in", "hitbox", "ground", "act")},
             **{f"s2_out_{k}": v[0].numpy() for k, v in o.items()})
    m1.to(device)
    m2.to(device)


def main() -> None:
    cfg = dict(CFG)
    gpu = torch.cuda.is_available()
    limits = {}
    if not gpu:
        cfg.update(NO_GPU_CFG[NO_GPU], run=f'{cfg["run"]}-{NO_GPU}')
        limits = {"s1": cfg.get("s1_batches"), "s2": cfg.get("s2_batches")}
        print("NO GPU:", NO_GPU, NO_GPU_CFG[NO_GPU])
    device = "cuda" if gpu else "cpu"
    random.seed(cfg["seed"])
    np.random.seed(cfg["seed"])
    torch.manual_seed(cfg["seed"])
    folder = find_input()
    out_dir = "/kaggle/working" if os.path.isdir("/kaggle/working") else "pathgrid_out"
    os.makedirs(out_dir, exist_ok=True)
    mcfg = json.load(open(os.path.join(folder, "model_config.json")))
    data = {s: load_split(folder, s) for s in ("train", "val")}
    print({s: n_examples(d) for s, d in data.items()}, flush=True)
    c1, c2 = mcfg["stage1"], mcfg["stage2"]
    results = {"run": cfg["run"], "cfg": cfg, "counts": {s: n_examples(d) for s, d in data.items()}}

    # ---- stage 1
    m1 = Stage1Model(c1, cfg["s1_dropout"]).to(device)
    check_spec(m1, STAGE1_WEIGHT_SPEC(c1), "Stage1Model")
    rng1 = random.Random(cfg["seed"])

    def b1(split, epoch):
        idx = None
        if split == "train" and cfg.get("coverage_power"):
            idx = coverage_order(data[split]["cond"], np.random.default_rng(cfg["seed"] + epoch),
                                 cfg["coverage_power"])
        return stage1_batches(data[split], cfg["s1_tokens_per_batch"], rng1 if split == "train" else None, idx=idx)
    results["stage1"] = train_stage("stage1", m1, b1, lambda m, b: s1_loss(m, b, device), device, cfg,
                                    cfg["stage1_minutes"], cfg["s1_lr"], limits.get("s1"))

    # ---- stage 2
    m2 = Stage2Model(c2, cfg["s2_dropout"]).to(device)
    check_spec(m2, STAGE2_WEIGHT_SPEC(c2), "Stage2Model")
    counts = [1] + [len(mcfg["pins"]["variants"][t]) for t in mcfg["pins"]["types"]]
    n_var = torch.as_tensor(counts, device=device)
    pin_w = torch.full((c2["n_type"] + 1,), float(cfg["pin_weight"]), device=device)   # built once, not per step
    pin_w[0] = 1.0
    rng2 = np.random.default_rng(cfg["seed"])

    def b2(split, epoch):
        st = data[split]
        order = (coverage_order(st["cond"], rng2, cfg.get("coverage_power", 0.))
                 if split == "train" else np.arange(n_examples(st)))
        r = rng2 if split == "train" else np.random.default_rng(1)
        for i in range(0, len(order), cfg["s2_batch"]):
            idx = order[i:i + cfg["s2_batch"]]
            samples = [stage2_sample(st, int(j), r, c2["n_type"], split == "train", cfg.get("s2_mask_modes"))
                       for j in idx]
            yield stack(samples), st["cond"][idx].astype(np.int64)
    results["stage2"] = train_stage("stage2", m2, b2, lambda m, b: s2_loss(m, b[0], b[1], device, cfg, n_var, pin_w),
                                    device, cfg, cfg["stage2_minutes"], cfg["s2_lr"], limits.get("s2"))

    # ---- export
    m1.eval()
    m2.eval()
    export(m1, STAGE1_WEIGHT_SPEC(c1), os.path.join(out_dir, "stage1_weights.npz"))
    export(m2, STAGE2_WEIGHT_SPEC(c2), os.path.join(out_dir, "stage2_weights.npz"))
    torch.save(m1.state_dict(), os.path.join(out_dir, "model_stage1.pt"))
    torch.save(m2.state_dict(), os.path.join(out_dir, "model_stage2.pt"))
    mcfg["training"] = training_record(cfg)
    json.dump(mcfg, open(os.path.join(out_dir, "model_config.json"), "w"), indent=1)
    parity(m1, m2, mcfg, data["val"], out_dir, device)
    json.dump(results, open(os.path.join(out_dir, "metrics.json"), "w"), indent=1)
    print("done:", out_dir, flush=True)


if __name__ == "__main__":
    main()
