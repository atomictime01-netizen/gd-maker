"""Local inference for the two-stage s7 model in pure NumPy (docs/LEARNED_DESIGN_PLAN.md §11, TASK-003).

PyTorch cannot load on the dev PC (Smart App Control; CLAUDE.md), so the Kaggle trainer
(kaggle/train_pathgrid_v1.py) exports every weight as a NumPy array in ``stage1_weights.npz`` / ``stage2_weights.npz``
under exactly the names and shapes of ``stage1_spec`` / ``stage2_spec`` below; a test checks the trainer's
``STAGE1_WEIGHT_SPEC`` / ``STAGE2_WEIGHT_SPEC`` against these, and that the forward passes read every weight.

- Stage 1: a causal transformer (pre-norm, GELU tanh approximation, learned positions). Position 0 holds the
  conditions; position p >= 1 holds step p-1 (its dy, action and the feet height after it); the output at position p
  is step p. Sampled one step at a time with a key/value cache, temperature and top-p; a step that would put the feet
  under the ground is never drawn.
- Stage 2: a U-Net (GroupNorm, SiLU, FiLM conditioning, self-attention at the 5 x 16 bottleneck) over a 40 x 128
  path-relative chunk, decoded MaskGIT-style: start fully masked, reveal cells over 8-12 steps on a cosine schedule.
  Two decoders (``decode_chunk(mode=...)``, TASK-007):
  - "v2" (default): cells are revealed in a random order and drawn from the model's own probability (optionally
    in patches that share one random number), so the grid keeps the share of solid the model predicts; then rough
    edges are redrawn greedily; pins are thinned so
    that no two hazards overlap, portals that change the mode are left out, and the loss weight the pins were
    trained with is taken out of their logits. Pins are drawn with their cell ("joint", for weights trained with
    one shared mask) or after the terrain is finished ("after", for weights trained with the two-phase masks).
  - "legacy": the first decoder, which reveals the most confident cells first. Most cells of a level are empty and
    "empty" is the most confident answer, so it fixes empty cells first and the terrain never forms (LEARNED_DESIGN
    _PLAN §13). Kept unchanged for comparison.
  Hard rules in both, at every step: no solid and no hazard (hazards, saws, slopes) on the player's hitbox core
  (orbs, pads and portals are allowed there); nothing under the ground; a variant only among its type's own.
  Sections longer than 128 columns are decoded chunk by chunk, each continuing from the last 32 columns of the one
  before (they are given as known cells).

Convolutions are im2col + one matrix product (numpy.lib.stride_tricks.sliding_window_view), float32 throughout.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

from gdmaker.learned import contract_v2 as C


# ================================================================ weight specs (the contract)
def stage1_spec(cfg: dict) -> dict[str, tuple]:
    d, ff = cfg["d_model"], cfg["d_ff"]
    s = {f"cond.{f}.weight": (n, d) for f, n in cfg["cond_sizes"].items()}
    s.update({"step.dy.weight": (cfg["n_dy"], d), "step.act.weight": (cfg["n_act"], d),
              "step.h.weight": (cfg["n_height"], d), "pos.weight": (cfg["t_max"] + 1, d)})
    for i in range(cfg["n_layers"]):
        p = f"blocks.{i}."
        s.update({p + "ln1.weight": (d,), p + "ln1.bias": (d,),
                  p + "attn.qkv.weight": (3 * d, d), p + "attn.qkv.bias": (3 * d,),
                  p + "attn.out.weight": (d, d), p + "attn.out.bias": (d,),
                  p + "ln2.weight": (d,), p + "ln2.bias": (d,),
                  p + "mlp.fc1.weight": (ff, d), p + "mlp.fc1.bias": (ff,),
                  p + "mlp.fc2.weight": (d, ff), p + "mlp.fc2.bias": (d,)})
    s.update({"ln_f.weight": (d,), "ln_f.bias": (d,), "head_dy.weight": (cfg["n_dy"], d), "head_dy.bias": (cfg["n_dy"],),
              "head_act.weight": (cfg["n_act"], d), "head_act.bias": (cfg["n_act"],)})
    return s


def stage2_in_channels(cfg: dict) -> int:
    return C.STAGE2_IN_FIXED + cfg["d_pin"] + cfg["d_act"]


def stage2_blocks(cfg: dict) -> list[tuple[str, int, int]]:
    """(name, in channels, out channels) of every residual block."""
    c0, c1, c2, c3 = cfg["widths"]
    return [("enc0", c0, c0), ("enc1", c1, c1), ("enc2", c2, c2), ("mid0", c3, c3), ("mid1", c3, c3),
            ("dec2", c3 + c2, c2), ("dec1", c2 + c1, c1), ("dec0", c1 + c0, c0)]


def stage2_heads(cfg: dict) -> dict[str, int]:
    return {"solid": 2, "pin": cfg["n_type"] + 1, "variant": cfg["n_variant"], "rot": cfg["n_rot"], "fx": 2, "fy": 2,
            "size": cfg["n_size"]}


def stage2_spec(cfg: dict) -> dict[str, tuple]:
    dc = cfg["d_cond"]
    c0, c1, c2, c3 = cfg["widths"]
    s = {f"cond.{f}.weight": (n, dc) for f, n in cfg["cond_sizes"].items()}
    s.update({"cond_mlp.weight": (dc, dc), "cond_mlp.bias": (dc,),
              "emb_pin.weight": (cfg["n_type"] + 2, cfg["d_pin"]), "emb_act.weight": (cfg["n_act"], cfg["d_act"]),
              "stem.weight": (c0, stage2_in_channels(cfg), 3, 3), "stem.bias": (c0,)})
    for name, ci, co in stage2_blocks(cfg):
        p = name + "."
        s.update({p + "gn1.weight": (ci,), p + "gn1.bias": (ci,), p + "conv1.weight": (co, ci, 3, 3),
                  p + "conv1.bias": (co,), p + "film.weight": (2 * co, dc), p + "film.bias": (2 * co,),
                  p + "gn2.weight": (co,), p + "gn2.bias": (co,), p + "conv2.weight": (co, co, 3, 3),
                  p + "conv2.bias": (co,)})
        if ci != co:
            s.update({p + "skip.weight": (co, ci, 1, 1), p + "skip.bias": (co,)})
    for i, (ci, co) in enumerate(((c0, c1), (c1, c2), (c2, c3))):
        s.update({f"down{i}.weight": (co, ci, 3, 3), f"down{i}.bias": (co,)})
    s.update({"attn.gn.weight": (c3,), "attn.gn.bias": (c3,), "attn.qkv.weight": (3 * c3, c3),
              "attn.qkv.bias": (3 * c3,), "attn.out.weight": (c3, c3), "attn.out.bias": (c3,),
              "out_gn.weight": (c0,), "out_gn.bias": (c0,)})
    for k, n in stage2_heads(cfg).items():
        s.update({f"head.{k}.weight": (n, c0, 1, 1), f"head.{k}.bias": (n,)})
    return s


def init_random_weights(spec: dict[str, tuple], seed: int = 0) -> dict[str, np.ndarray]:
    """Random weights of the right names and shapes (norm scales 1, biases 0), for tests and CPU timing."""
    rng = np.random.default_rng(seed)
    w = {}
    for name, shape in spec.items():
        if name.endswith(".bias"):
            w[name] = np.zeros(shape, np.float32)
        elif len(shape) == 1:                                       # LayerNorm / GroupNorm scale
            w[name] = np.ones(shape, np.float32)
        else:
            fan_in = int(np.prod(shape[1:])) if len(shape) > 2 else shape[-1]
            w[name] = (rng.standard_normal(shape) / math.sqrt(max(fan_in, 1))).astype(np.float32)
    return w


class Weights(dict):
    """A dict of arrays that remembers which names were read (the contract test checks all are)."""

    def __init__(self, arrays: dict):
        super().__init__({k: np.asarray(v, np.float32) for k, v in arrays.items()})
        self.read: set = set()

    def __getitem__(self, k):
        self.read.add(k)
        return dict.__getitem__(self, k)


def load(folder: str | Path) -> tuple[dict, Weights, Weights]:
    """(model_config, stage-1 weights, stage-2 weights) from a folder the trainer wrote; shapes are checked."""
    folder = Path(folder)
    cfg = json.loads((folder / "model_config.json").read_text(encoding="utf-8"))
    out = []
    for stage, spec_fn in (("stage1", stage1_spec), ("stage2", stage2_spec)):
        with np.load(folder / f"{stage}_weights.npz") as z:
            arrays = {k: z[k] for k in z.files}
        spec = spec_fn(cfg[stage])
        bad = sorted(set(spec) ^ set(arrays)) + [k for k in spec if k in arrays and tuple(arrays[k].shape) != spec[k]]
        if bad:
            raise ValueError(f"{stage} weights do not match the contract: {bad[:8]}")
        out.append(Weights(arrays))
    return cfg, out[0], out[1]


def training_of(folder: str | Path) -> dict:
    """What the decoder must know about how a checkpoint was trained: {"pin_weight": the loss weight on the pin
    classes, "pin_focal_gamma": the focal exponent of the pin loss (0 = none), "two_phase": trained with the
    "terrain" and "pins" masks}. Read from model_config.json ("training", written by the
    trainer since TASK-007), else from the trainer's metrics.json; {} when neither says."""
    folder = Path(folder)
    cfg = json.loads((folder / "model_config.json").read_text(encoding="utf-8")).get("training")
    if cfg is None and (folder / "metrics.json").exists():
        cfg = json.loads((folder / "metrics.json").read_text(encoding="utf-8")).get("cfg")
    if not cfg:
        return {}
    modes = cfg.get("s2_mask_modes") or {}
    return {"pin_weight": float(cfg.get("pin_weight", 1.0)), "pin_focal_gamma": float(cfg.get("pin_focal_gamma", 0.0)),
            "two_phase": bool(modes.get("terrain", 0) > 0 and modes.get("pins", 0) > 0)}


def load_models(folder: str | Path) -> tuple[dict, "Stage1", "Stage2", C.PinIndex]:
    """(model_config, stage 1, stage 2, pins) of a trained folder, stage 2 knowing how it was trained."""
    cfg, w1, w2 = load(folder)
    pins = C.PinIndex(cfg["pins"])
    return cfg, Stage1(cfg["stage1"], w1), Stage2(cfg["stage2"], w2, pins, training_of(folder)), pins


# ================================================================ layers
def _layer_norm(x, w, b, eps):
    m = x.mean(-1, keepdims=True)
    v = ((x - m) ** 2).mean(-1, keepdims=True)
    return (x - m) / np.sqrt(v + eps) * w + b


def _gelu(x):
    return 0.5 * x * (1.0 + np.tanh(0.7978845608028654 * (x + 0.044715 * x ** 3)))


def _silu(x):
    return x / (1.0 + np.exp(-x))


def _softmax(x, axis=-1):
    x = x - x.max(axis, keepdims=True)
    e = np.exp(x)
    return e / e.sum(axis, keepdims=True)


def _group_norm(x, w, b, groups, eps):
    B, Ch, Hh, Ww = x.shape
    g = x.reshape(B, groups, Ch // groups, Hh, Ww)
    m = g.mean((2, 3, 4), keepdims=True)
    v = ((g - m) ** 2).mean((2, 3, 4), keepdims=True)
    g = (g - m) / np.sqrt(v + eps)
    return g.reshape(B, Ch, Hh, Ww) * w[None, :, None, None] + b[None, :, None, None]


def conv2d(x, w, b, stride: int = 1):
    """PyTorch Conv2d (cross-correlation, padding k//2) as im2col + matrix product. x: [B, C, H, W]."""
    B, Ci, Hh, Ww = x.shape
    Co, _, kh, kw = w.shape
    if kh == 1 and kw == 1:
        y = np.einsum("oc,bchw->bohw", w[:, :, 0, 0], x, optimize=True)
        return (y + b[None, :, None, None]).astype(np.float32)
    p = kh // 2
    xp = np.pad(x, ((0, 0), (0, 0), (p, p), (p, p)))
    win = sliding_window_view(xp, (kh, kw), axis=(2, 3))[:, :, ::stride, ::stride]      # B C Ho Wo kh kw
    Ho, Wo = win.shape[2], win.shape[3]
    cols = np.ascontiguousarray(win.transpose(0, 2, 3, 1, 4, 5)).reshape(B * Ho * Wo, Ci * kh * kw)
    y = cols @ w.reshape(Co, -1).T + b
    return np.ascontiguousarray(y.reshape(B, Ho, Wo, Co).transpose(0, 3, 1, 2)).astype(np.float32)


def _upsample(x):
    return x.repeat(2, axis=2).repeat(2, axis=3)


# ================================================================ stage 1
class Stage1:
    """The path and action model, one step at a time (key/value cache)."""

    def __init__(self, cfg: dict, w: Weights):
        self.cfg, self.w = cfg, w
        self.d, self.nh = cfg["d_model"], cfg["n_heads"]

    def _cond(self, cond: dict) -> np.ndarray:
        return sum(self.w[f"cond.{f}.weight"][cond[f]] for f in self.cfg["cond_sizes"])

    def _step_emb(self, dy: int, act: int, h: int) -> np.ndarray:
        return (self.w["step.dy.weight"][dy + C.DY_MAX] + self.w["step.act.weight"][act]
                + self.w["step.h.weight"][h])

    def _block(self, i, x, cache, causal_len=None):
        """x: [n, d] new positions; cache: dict with "k", "v" [nh, t, hd] lists. Returns x after the block."""
        p = f"blocks.{i}."
        eps = self.cfg["ln_eps"]
        n = x.shape[0]
        hd = self.d // self.nh
        h = _layer_norm(x, self.w[p + "ln1.weight"], self.w[p + "ln1.bias"], eps)
        qkv = h @ self.w[p + "attn.qkv.weight"].T + self.w[p + "attn.qkv.bias"]
        qkv = qkv.reshape(n, 3, self.nh, hd).transpose(1, 2, 0, 3)                  # 3 nh n hd
        q, k, v = qkv[0], qkv[1], qkv[2]
        k = np.concatenate([cache["k"], k], 1) if cache["k"] is not None else k
        v = np.concatenate([cache["v"], v], 1) if cache["v"] is not None else v
        cache["k"], cache["v"] = k, v
        t = k.shape[1]
        att = q @ k.transpose(0, 2, 1) / math.sqrt(hd)                                 # nh n t
        qpos = np.arange(t - n, t)[:, None]
        att = np.where(np.arange(t)[None, :] <= qpos, att, -np.inf)
        y = (_softmax(att) @ v).transpose(1, 0, 2).reshape(n, self.d)
        x = x + y @ self.w[p + "attn.out.weight"].T + self.w[p + "attn.out.bias"]
        h = _layer_norm(x, self.w[p + "ln2.weight"], self.w[p + "ln2.bias"], eps)
        h = _gelu(h @ self.w[p + "mlp.fc1.weight"].T + self.w[p + "mlp.fc1.bias"])
        return x + h @ self.w[p + "mlp.fc2.weight"].T + self.w[p + "mlp.fc2.bias"]

    def _heads(self, x):
        h = _layer_norm(x, self.w["ln_f.weight"], self.w["ln_f.bias"], self.cfg["ln_eps"])
        return (h @ self.w["head_dy.weight"].T + self.w["head_dy.bias"],
                h @ self.w["head_act.weight"].T + self.w["head_act.bias"])

    def forward(self, cond: dict, yq0: int, dy, act) -> tuple[np.ndarray, np.ndarray]:
        """Logits [T, n_dy], [T, n_act] for a whole given sequence (teacher forcing; for parity checks)."""
        dy, act = np.asarray(dy), np.asarray(act)
        yq = C.path_rows(yq0, dy)
        h = C.height_input(yq)
        x = [self._cond(cond)] + [self._step_emb(int(dy[t]), int(act[t]), int(h[t])) for t in range(len(dy) - 1)]
        x = np.stack(x) + self.w["pos.weight"][:len(x)]
        caches = [{"k": None, "v": None} for _ in range(self.cfg["n_layers"])]
        for i in range(self.cfg["n_layers"]):
            x = self._block(i, x, caches[i])
        return self._heads(x)

    def sample(self, cond: dict, yq0: int, n_steps: int, rng: np.random.Generator, temperature: float = 1.0,
               top_p: float = 1.0) -> dict:
        """{"dy": [T] (-8..+8), "act": [T], "yq": [T]}: the path skeleton, sampled step by step.

        ``top_p`` is 1.0 (no nucleus cut) since TASK-007: a press starts at about one step in 23, so at any single
        step it sits in the 5% tail that 0.95 cuts off, and 82% of cube paths came out without a press."""
        caches = [{"k": None, "v": None} for _ in range(self.cfg["n_layers"])]
        x = (self._cond(cond) + self.w["pos.weight"][0])[None]
        dys, acts, yq = [], [], yq0
        for t in range(n_steps):
            for i in range(self.cfg["n_layers"]):
                x = self._block(i, x, caches[i])
            ldy, lact = self._heads(x[-1])
            ok = (yq + np.arange(-C.DY_MAX, C.DY_MAX + 1) - 2) >= 0                    # feet never under the ground
            ldy = np.where(ok, ldy, -np.inf)
            dy = _sample(ldy, rng, temperature, top_p) - C.DY_MAX
            a = _sample(lact, rng, temperature, top_p)
            yq += dy
            dys.append(dy)
            acts.append(a)
            if t + 1 < n_steps:
                x = (self._step_emb(dy, a, int(C.height_input(yq))) + self.w["pos.weight"][t + 1])[None]
        return {"dy": np.array(dys, np.int64), "act": np.array(acts, np.int64),
                "yq": C.path_rows(yq0, np.array(dys, np.int64))}


def _sample(logits, rng, temperature: float, top_p: float) -> int:
    if temperature <= 0:
        return int(np.argmax(logits))
    p = _softmax(np.asarray(logits, np.float64) / temperature)
    order = np.argsort(-p)
    keep = np.cumsum(p[order]) - p[order] < top_p
    q = np.zeros_like(p)
    q[order[keep]] = p[order[keep]]
    return int(rng.choice(len(p), p=q / q.sum()))


# ================================================================ stage 2
class Stage2:
    """The path-conditioned grid model over [B, 40, 128] chunks."""

    def __init__(self, cfg: dict, w: Weights, pins: C.PinIndex, trained: dict | None = None):
        self.cfg, self.w, self.pins = cfg, w, pins
        self.trained = dict(trained or {})                     # training_of(folder); {} = unknown
        self.hazard = np.array(pins.hazard_types(), np.int64)
        self.n_var = pins.variant_counts()
        danger = np.zeros(cfg["n_type"] + 2, bool)             # hazards and saws: what must not pile up
        danger[[pins.type_id[t] for t in pins.types if t.startswith("hazard:") or t == "saw"]] = True
        self.danger = danger

    def cond_vector(self, cond: dict) -> np.ndarray:
        c = sum(self.w[f"cond.{f}.weight"][cond[f]] for f in self.cfg["cond_sizes"])
        return _silu(_silu(c) @ self.w["cond_mlp.weight"].T + self.w["cond_mlp.bias"])

    def _rb(self, name, x, cs):
        g, eps = self.cfg["groups"], self.cfg["gn_eps"]
        p = name + "."
        h = conv2d(_silu(_group_norm(x, self.w[p + "gn1.weight"], self.w[p + "gn1.bias"], g, eps)),
                   self.w[p + "conv1.weight"], self.w[p + "conv1.bias"])
        f = cs @ self.w[p + "film.weight"].T + self.w[p + "film.bias"]                       # B 2co
        co = h.shape[1]
        scale, shift = f[:, :co, None, None], f[:, co:, None, None]
        h = _group_norm(h, self.w[p + "gn2.weight"], self.w[p + "gn2.bias"], g, eps) * (1 + scale) + shift
        h = conv2d(_silu(h), self.w[p + "conv2.weight"], self.w[p + "conv2.bias"])
        skip = conv2d(x, self.w[p + "skip.weight"], self.w[p + "skip.bias"]) if (p + "skip.weight") in self.w else x
        return h + skip

    def _attn(self, x):
        B, Ch, Hh, Ww = x.shape
        nh = self.cfg["attn_heads"]
        hd = Ch // nh
        h = _group_norm(x, self.w["attn.gn.weight"], self.w["attn.gn.bias"], self.cfg["groups"], self.cfg["gn_eps"])
        t = h.reshape(B, Ch, Hh * Ww).transpose(0, 2, 1)                                      # B N C
        qkv = (t @ self.w["attn.qkv.weight"].T + self.w["attn.qkv.bias"]).reshape(B, -1, 3, nh, hd)
        q, k, v = (qkv[:, :, j].transpose(0, 2, 1, 3) for j in range(3))                     # B nh N hd
        y = _softmax(q @ k.transpose(0, 1, 3, 2) / math.sqrt(hd)) @ v
        y = y.transpose(0, 2, 1, 3).reshape(B, -1, Ch) @ self.w["attn.out.weight"].T + self.w["attn.out.bias"]
        return x + y.transpose(0, 2, 1).reshape(B, Ch, Hh, Ww)

    def inputs(self, solid_state, pin_state, hitbox, ground, act_map) -> np.ndarray:
        """The input tensor [B, Cin, H, W] (channel order: hitbox, signed row, ground, known, solid one-hot x3,
        pin embedding, action embedding)."""
        B = solid_state.shape[0]
        known = (solid_state != C.SOLID_MASK).astype(np.float32)
        sdy = np.broadcast_to(((np.arange(C.H) - C.CENTRE) / C.CENTRE)[None, :, None], (B, C.H, C.W))
        onehot = np.eye(3, dtype=np.float32)[solid_state].transpose(0, 3, 1, 2)
        pe = self.w["emb_pin.weight"][pin_state].transpose(0, 3, 1, 2)
        ae = self.w["emb_act.weight"][act_map].transpose(0, 3, 1, 2)
        fixed = np.stack([hitbox.astype(np.float32), sdy.astype(np.float32), ground.astype(np.float32), known], 1)
        return np.concatenate([fixed, onehot, pe, ae], 1).astype(np.float32)

    def forward(self, x: np.ndarray, cs: np.ndarray) -> dict[str, np.ndarray]:
        """Logits per head, each [B, n, H, W]."""
        h = conv2d(x, self.w["stem.weight"], self.w["stem.bias"])
        s0 = self._rb("enc0", h, cs)
        h = conv2d(s0, self.w["down0.weight"], self.w["down0.bias"], stride=2)
        s1 = self._rb("enc1", h, cs)
        h = conv2d(s1, self.w["down1.weight"], self.w["down1.bias"], stride=2)
        s2 = self._rb("enc2", h, cs)
        h = conv2d(s2, self.w["down2.weight"], self.w["down2.bias"], stride=2)
        h = self._rb("mid0", h, cs)
        h = self._attn(h)
        h = self._rb("mid1", h, cs)
        h = self._rb("dec2", np.concatenate([_upsample(h), s2], 1), cs)
        h = self._rb("dec1", np.concatenate([_upsample(h), s1], 1), cs)
        h = self._rb("dec0", np.concatenate([_upsample(h), s0], 1), cs)
        h = _silu(_group_norm(h, self.w["out_gn.weight"], self.w["out_gn.bias"], self.cfg["groups"],
                              self.cfg["gn_eps"]))
        return {k: conv2d(h, self.w[f"head.{k}.weight"], self.w[f"head.{k}.bias"]) for k in stage2_heads(self.cfg)}

    # ------------------------------------------------------------ MaskGIT decoding of one chunk
    def decode_chunk(self, cond: dict, col_yq, act_cols, valid, known_solid=None, known_pin=None, known=None,
                     batch: int = 1, steps: int = 8, temperature: float = 1.0,
                     rng: np.random.Generator | None = None, mode: str = "v2", options: dict | None = None) -> dict:
        """Decode a [40, 128] chunk for ``batch`` candidates at once.

        col_yq, act_cols, valid: [W] per column (path height in rows, stage-1 action, inside the section).
        known_solid / known_pin / known: [B or 1, H, W] cells given in advance (left context); everything else under
        the ground or outside the section is known empty. ``mode``: "v2" (``options`` overrides DECODE_V2) or
        "legacy". Returns arrays [B, H, W]: solid, pin, var, rot, fx, fy, size.
        """
        rng = rng or np.random.default_rng(0)
        start = self._start(cond, col_yq, act_cols, valid, known_solid, known_pin, known, batch)
        if mode == "legacy":
            if options:
                raise ValueError("the legacy decoder takes no options")
            return self._decode_legacy(start, steps, temperature, rng)
        if mode != "v2":
            raise ValueError(f"unknown decode mode {mode!r}")
        return self._decode_v2(start, steps, temperature, rng, options)

    def _start(self, cond, col_yq, act_cols, valid, known_solid, known_pin, known, B):
        """The grids every decoder starts from: (ground, hitbox, act_map, solid, pin, cond vector). Cells to decide
        hold the mask tokens; cells under the ground, outside the section or given as context hold their value."""
        ground = np.broadcast_to(C.ground_mask(col_yq), (B, C.H, C.W))
        hitbox = np.broadcast_to(C.hitbox_mask(C.W, np.asarray(valid, bool)), (B, C.H, C.W))
        act_map = np.zeros((B, C.H, C.W), np.int64)
        act_map[:, list(C.HITBOX_ROWS), :] = np.asarray(act_cols)[None, None, :]
        solid = np.full((B, C.H, C.W), C.SOLID_MASK, np.int64)
        pin = np.full((B, C.H, C.W), self.cfg["n_type"] + 1, np.int64)                    # mask token
        fixed = ground | ~np.asarray(valid, bool)[None, None, :]
        solid[fixed], pin[fixed] = 0, 0
        if known is not None:
            kn = np.broadcast_to(known, (B, C.H, C.W))
            solid = np.where(kn, np.broadcast_to(known_solid, (B, C.H, C.W)), solid)
            pin = np.where(kn, np.broadcast_to(known_pin, (B, C.H, C.W)), pin)
        return ground, hitbox, act_map, solid, pin, np.repeat(self.cond_vector(cond)[None], B, 0)

    # ---------------------------------------- v2: random order, coherent patches, polish, thinned pins
    def _decode_v2(self, start, steps: int, temperature: float, rng, options: dict | None) -> dict:
        unknown = sorted(set(options or {}) - set(DECODE_V2))
        if unknown:
            raise ValueError(f"unknown decode options {unknown}")
        o = dict(DECODE_V2, **(options or {}))
        ground, hitbox, act_map, solid, pin, cs = start
        B = solid.shape[0]
        n_type = self.cfg["n_type"]
        free = solid == C.SOLID_MASK                                  # the cells this call decides
        two_phase = o["pins"] == "after" or (o["pins"] == "auto" and bool(self.trained.get("two_phase")))
        if o["pins"] not in ("auto", "joint", "after"):
            raise ValueError(f"unknown pin schedule {o['pins']!r}")
        # the pin logits as the data had them: the trained loss weight (and focal exponent) taken out again;
        # mode portals shut off
        if o["pin_prior"] == "auto":
            weight, gamma = self.trained.get("pin_weight", 1.0), self.trained.get("pin_focal_gamma", 0.0)
        else:
            weight, gamma = (tuple(o["pin_prior"]) if isinstance(o["pin_prior"], (tuple, list))
                             else (float(o["pin_prior"]), 0.0))
        bias = np.zeros(n_type + 1, np.float64)
        bias[1:] = -math.log(max(weight, 1e-6))
        if not o["allow_mode_portals"] and "portal_mode" in self.pins.type_id:
            bias[self.pins.type_id["portal_mode"]] = -np.inf
        on_core = np.zeros(n_type + 1, bool)
        on_core[self.hazard] = True

        def pin_logits(out):
            lp = _unfocal(out["pin"].transpose(0, 2, 3, 1).astype(np.float64), gamma) + bias  # B H W V+1
            lp[..., on_core] = np.where(hitbox[..., None], -np.inf, lp[..., on_core])
            return lp

        def draw_pins(out, reveal):
            choice, prob = _sample_pins(pin_logits(out), rng, o["pin_temp"] * temperature, o["pin_min_p"])
            pin[reveal] = choice[reveal]
            score[reveal] = np.where(choice[reveal] > 0, prob[reveal], -np.inf)
            self._thin(pin, score, o["nms_r"], o["nms_r_other"])

        score = np.where((pin > 0) & ~free, np.inf, -np.inf)          # a context pin never gives way to a new one
        # ---- phase 1: the terrain, patch by patch in a random order
        P = max(int(o["patch"]), 1)
        n_pw = -(-C.W // P)
        patch = (np.arange(C.H)[:, None] // P) * n_pw + (np.arange(C.W)[None, :] // P)        # H W
        n_patch = int(patch.max()) + 1
        order = [rng.permutation(np.unique(patch[free[b]])) for b in range(B)]
        done = [0] * B
        for s in range(1, steps + 1):
            out = self.forward(self.inputs(solid, pin, hitbox, ground, act_map), cs)
            t = temperature * (o["temp_start"] + (o["temp_end"] - o["temp_start"]) * (s - 1) / max(steps - 1, 1))
            d = (out["solid"][:, 1] - out["solid"][:, 0]).astype(np.float64)                  # logit of "solid"
            p = (d > 0).astype(np.float64) if t <= 0 else 1.0 / (1.0 + np.exp(-np.clip(d / t, -60, 60)))
            p[hitbox] = 0.0
            # one random number a patch: every cell keeps its own probability, and the cells of a patch agree
            # whenever their probabilities do (no pinholes inside a block)
            u = rng.random((B, n_patch))[:, patch]
            reveal = np.zeros(solid.shape, bool)
            for b in range(B):
                n = len(order[b])
                upto = n if s == steps else n - int(math.floor(n * math.cos(math.pi / 2 * s / steps)))
                reveal[b] = free[b] & np.isin(patch, order[b][done[b]:upto])
                done[b] = max(done[b], upto)
            solid[reveal] = (u < p)[reveal]
            if not two_phase:
                draw_pins(out, reveal)
        # ---- polish: redraw lonely cells, pinholes and half of the edge cells greedily, all the rest known
        for _ in range(int(o["polish_steps"])):
            rough = _rough(solid, ground, rng) & free & ~hitbox
            if not two_phase:
                rough &= pin == 0
            s_in = np.where(rough, C.SOLID_MASK, solid)
            p_in = np.where(rough, n_type + 1, pin)
            out = self.forward(self.inputs(s_in, p_in, hitbox, ground, act_map), cs)
            solid[rough] = (out["solid"][:, 1] > out["solid"][:, 0])[rough]
        # ---- phase 2: pins on the finished terrain (weights trained with the two-phase masks only)
        if two_phase:
            cells = [rng.permutation(np.flatnonzero(free[b])) for b in range(B)]
            done = [0] * B
            n_steps = max(int(o["pin_steps"]), 1)
            for s in range(1, n_steps + 1):
                out = self.forward(self.inputs(solid, pin, hitbox, ground, act_map), cs)
                reveal = np.zeros(solid.shape, bool)
                for b in range(B):
                    n = len(cells[b])
                    upto = n if s == n_steps else n - int(math.floor(n * math.cos(math.pi / 2 * s / n_steps)))
                    reveal[b].ravel()[cells[b][done[b]:upto]] = True
                    done[b] = max(done[b], upto)
                draw_pins(out, reveal)
        return self._details(solid, pin, hitbox, ground, act_map, cs)

    def _thin(self, pin, score, r_danger: int, r_other: int) -> None:
        """Non-maximum suppression in place: of the hazards and saws within ``r_danger`` cells of each other (in x
        and in y) only the most probable stays, and of pins of one other type within ``r_other`` cells. Context pins
        (score inf) always stay."""
        for b in range(pin.shape[0]):
            pb, sb = pin[b], score[b]
            ys, xs = np.nonzero(pb > 0)
            if not len(ys):
                continue
            key = np.where(self.danger[pb[ys, xs]], 0, pb[ys, xs])            # 0 = every danger together
            for k in np.unique(key):
                r = int(r_danger if k == 0 else r_other)
                if r <= 0:
                    continue
                y, x = ys[key == k], xs[key == k]
                taken = np.zeros(pb.shape, bool)
                for j in np.argsort(-sb[y, x], kind="stable"):
                    if taken[y[j], x[j]] and np.isfinite(sb[y[j], x[j]]):
                        pb[y[j], x[j]] = 0
                        sb[y[j], x[j]] = -np.inf
                    else:
                        taken[max(y[j] - r, 0):y[j] + r + 1, max(x[j] - r, 0):x[j] + r + 1] = True

    def _details(self, solid, pin, hitbox, ground, act_map, cs) -> dict:
        """The finished grids plus each pin's variant, turn, flips and size. The decoding passes saw the cells they
        revealed last as masked, so the details come from one more pass over the finished grid; without any pin
        there is nothing to read and no pass is made."""
        res = {"solid": solid.astype(np.uint8), "pin": pin.astype(np.uint8)}
        has = pin > 0
        if not has.any():
            res.update({k: np.zeros(pin.shape, np.uint8) for k in ("var", "rot", "fx", "fy", "size")})
            return res
        out = self.forward(self.inputs(solid, pin, hitbox, ground, act_map), cs)
        lv = out["variant"].transpose(0, 2, 3, 1)
        nvar = self.n_var[pin]
        lv = np.where(np.arange(lv.shape[-1])[None, None, None, :] < nvar[..., None], lv, -np.inf)   # its type's own
        res["var"] = np.where(has, lv.argmax(-1), 0).astype(np.uint8)
        for k in ("rot", "fx", "fy", "size"):
            res[k] = np.where(has, out[k].argmax(1), 0).astype(np.uint8)
        return res

    # ---------------------------------------- legacy: the most confident cells first (kept as it was)
    def _decode_legacy(self, start, steps: int, temperature: float, rng) -> dict:
        ground, hitbox, act_map, solid, pin, cs = start
        B = solid.shape[0]
        n0 = (solid == C.SOLID_MASK).sum((1, 2))
        mask_pin = np.zeros(self.cfg["n_type"] + 1, bool)
        mask_pin[self.hazard] = True
        for s in range(1, steps + 1):
            out = self.forward(self.inputs(solid, pin, hitbox, ground, act_map), cs)
            ls = out["solid"].transpose(0, 2, 3, 1).copy()                                    # B H W 2
            lp = out["pin"].transpose(0, 2, 3, 1).copy()                                      # B H W V+1
            ls[..., 1] = np.where(hitbox, -np.inf, ls[..., 1])
            lp[..., mask_pin] = np.where(hitbox[..., None], -np.inf, lp[..., mask_pin])
            ss, cs_ = _sample_grid(ls, rng, temperature)
            ps, cp_ = _sample_grid(lp, rng, temperature)
            masked = solid == C.SOLID_MASK
            conf = cs_ + cp_ + (1.0 - s / steps) * temperature * rng.gumbel(size=masked.shape)
            conf = np.where(masked, conf, np.inf)
            keep_masked = np.floor(n0 * math.cos(math.pi / 2 * s / steps)).astype(np.int64)
            for b in range(B):
                cand = np.flatnonzero(masked[b])
                if not len(cand):
                    continue
                k = int(min(keep_masked[b], len(cand)))
                order = cand[np.argsort(conf[b].ravel()[cand])]
                reveal = order[k:]
                sb, pb = solid[b].ravel(), pin[b].ravel()
                sb[reveal] = ss[b].ravel()[reveal]
                pb[reveal] = ps[b].ravel()[reveal]
        return self._details(solid, pin, hitbox, ground, act_map, cs)


# decode v2 (TASK-007). patch: cells revealed together share one random number. temp_start -> temp_end: sampling
# temperature of the terrain from the first step to the last. polish_steps: greedy passes over rough edges.
# pins: "joint" = a cell's pin is drawn with its solid; "after" = all pins after the terrain, over pin_steps passes;
# "auto" = "after" only for weights trained with the two-phase masks (Stage2.trained). pin_min_p: a cell whose
# chance of holding any pin is below this stays empty. pin_prior: the loss weight to take out of the pin logits, or
# (weight, focal exponent); "auto" = what the weights were trained with (Stage2.trained; nothing when unknown).
# nms_r / nms_r_other: cells (in x and in y) within which only one hazard or saw / one pin of the same other type
# may stand.
# The defaults were chosen on the pilot weights against the real sections' numbers (LEARNED_DESIGN_PLAN §13): cell by
# cell at temperature 1 keeps the share of solid cells the model predicts (cube 8.0% of the free cells, real 9.9%;
# ship 13.7%, real 12.9%); patches of 2 lose a third of it in cube sections, annealing to 0.25 two fifths, and a pin
# temperature of 0.7 six sevenths of the hazards. Without the polish 14% of the solid cells are specks (real 2%).
DECODE_V2 = dict(patch=1, temp_start=1.0, temp_end=1.0, polish_steps=2, pins="auto", pin_steps=3, pin_temp=1.0,
                 pin_min_p=0.0, pin_prior="auto", nms_r=3, nms_r_other=1, allow_mode_portals=False)


def _unfocal(logits, gamma: float):
    """Logits of the class shares in the data, from the logits of a model trained with a focal loss of exponent
    ``gamma`` (last axis = classes). A focal loss -(1 - p)^gamma log p is not minimised by the true shares q but by
    p with q_k proportional to p_k / phi(p_k), phi(p) = (1 - p)^gamma - gamma (1 - p)^(gamma - 1) p log p (set the
    derivative of sum_k q_k loss(p_k) to a constant on the simplex). A class weight w_k divides q_k once more,
    which the caller does by subtracting log w_k. gamma = 0 returns the logits as they are."""
    if gamma <= 0:
        return logits
    lg = logits - logits.max(-1, keepdims=True)
    logp = lg - np.log(np.exp(lg).sum(-1, keepdims=True))
    p = np.clip(np.exp(logp), 1e-12, 1.0 - 1e-9)
    phi = (1.0 - p) ** gamma - gamma * (1.0 - p) ** (gamma - 1.0) * p * np.log(p)
    return logp - np.log(phi)


def _rough(solid, ground, rng) -> np.ndarray:
    """[B, H, W] cells worth a second look: a solid cell with at most one solid neighbour, an empty cell with at
    least three, and a random half of the cells on an edge between solid and empty. The ground counts as solid
    (things stand on it); beyond the chunk's border the border cell repeats."""
    is_solid = solid == C.SOLID_SOLID
    pad = np.pad(is_solid | ground, ((0, 0), (1, 1), (1, 1)), mode="edge").astype(np.int8)
    n = pad[:, :-2, 1:-1] + pad[:, 2:, 1:-1] + pad[:, 1:-1, :-2] + pad[:, 1:-1, 2:]
    edge = np.where(is_solid, n < 4, n > 0)
    return (is_solid & (n <= 1)) | (~is_solid & (n >= 3)) | (edge & (rng.random(solid.shape) < 0.5))


def _sample_pins(logits, rng, temperature: float, min_p: float):
    """Draw a pin type per cell from [B, H, W, V+1] logits; returns (choice, the chosen type's probability at
    temperature 1). A cell whose chance of any pin is under ``min_p`` stays empty."""
    lg = logits.astype(np.float64)
    q = np.exp(lg - lg.max(-1, keepdims=True))
    q /= q.sum(-1, keepdims=True)
    if temperature <= 0:
        choice = q.argmax(-1)
    else:
        p = np.exp((lg - lg.max(-1, keepdims=True)) / temperature)
        p /= p.sum(-1, keepdims=True)
        u = rng.random(p.shape[:-1] + (1,))
        choice = np.minimum((np.cumsum(p, -1) < u).sum(-1), p.shape[-1] - 1)
    choice = np.where(1.0 - q[..., 0] < min_p, 0, choice)
    return choice, np.take_along_axis(q, choice[..., None], -1)[..., 0]


def _sample_grid(logits, rng, temperature):
    """Sample the last axis of [B, H, W, n] logits; returns (choice, its log-probability)."""
    lg = logits / max(temperature, 1e-6)
    lg = lg - lg.max(-1, keepdims=True)
    p = np.exp(lg)
    p /= p.sum(-1, keepdims=True)
    u = rng.random(p.shape[:-1] + (1,))
    choice = np.minimum((np.cumsum(p, -1) < u).sum(-1), p.shape[-1] - 1)
    lp = np.log(np.take_along_axis(p, choice[..., None], -1)[..., 0] + 1e-12)
    return choice, lp


# ================================================================ whole sections
def decode_section(model: Stage2, cond: dict, yq_steps, act_steps, ncol: int, batch: int = 1, steps: int = 8,
                   temperature: float = 1.0, rng: np.random.Generator | None = None, mode: str = "v2",
                   options: dict | None = None) -> dict:
    """All columns of a section, chunk by chunk with 32 columns of overlap. Arrays [B, ncol, 40]."""
    rng = rng or np.random.default_rng(0)
    col_yq = C.column_rows(np.asarray(yq_steps), ncol)
    col_act = np.asarray(act_steps)[np.minimum(np.arange(ncol) // 2, len(act_steps) - 1)]
    full = {k: np.zeros((batch, ncol, C.H), np.uint8) for k in ("solid", "pin", "var", "rot", "fx", "fy", "size")}
    for k, start in enumerate(C.chunk_starts(ncol)):
        cols = np.arange(start, start + C.W)
        inside = cols < ncol
        cc = np.minimum(cols, ncol - 1)
        known = ks = kp = None
        if k > 0:
            known = np.zeros((batch, C.H, C.W), bool)
            known[:, :, :C.CTX] = True
            ks = np.zeros((batch, C.H, C.W), np.int64)
            kp = np.zeros((batch, C.H, C.W), np.int64)
            ks[:, :, :C.CTX] = full["solid"][:, start:start + C.CTX].transpose(0, 2, 1)
            kp[:, :, :C.CTX] = full["pin"][:, start:start + C.CTX].transpose(0, 2, 1)
        r = model.decode_chunk(cond, col_yq[cc], col_act[cc], inside, ks, kp, known, batch, steps, temperature, rng,
                               mode=mode, options=options)
        new = slice(C.CTX if k > 0 else 0, None)
        dst = cols[new][inside[new]]
        for key in full:
            full[key][:, dst] = r[key].transpose(0, 2, 1)[:, new][:, inside[new]]
    return full


# ================================================================ parity with the trainer
def check_parity(folder: str | Path, atol: float = 2e-3) -> dict:
    """Run the trainer's fixed inputs (parity.npz, written on Kaggle with PyTorch in eval mode) through these NumPy
    passes and compare the logits. {"stage1": max abs difference, "stage2": {...}, "ok": bool}."""
    folder = Path(folder)
    cfg, w1, w2 = load(folder)
    pins = C.PinIndex(cfg["pins"])
    with np.load(folder / "parity.npz") as z:
        p = {k: z[k] for k in z.files}
    s1 = Stage1(cfg["stage1"], w1)
    cond1 = dict(zip(C.COND_FIELDS, (int(v) for v in p["s1_cond"])))
    ldy, lact = s1.forward(cond1, int(p["s1_yq0"]), p["s1_dy"], p["s1_act"])
    out = {"stage1": float(max(np.abs(ldy - p["s1_logits_dy"]).max(), np.abs(lact - p["s1_logits_act"]).max()))}
    s2 = Stage2(cfg["stage2"], w2, pins)
    cond2 = dict(zip(C.COND_FIELDS, (int(v) for v in p["s2_cond"])))
    x = s2.inputs(p["s2_in_solid_in"][None], p["s2_in_pin_in"][None], p["s2_in_hitbox"][None],
                  p["s2_in_ground"][None], p["s2_in_act"][None])
    o = s2.forward(x, s2.cond_vector(cond2)[None])
    out["stage2"] = {k: float(np.abs(o[k][0] - p[f"s2_out_{k}"]).max()) for k in o}
    out["ok"] = out["stage1"] <= atol and all(v <= atol for v in out["stage2"].values())
    return out
