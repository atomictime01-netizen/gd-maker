"""A small language model over the cube structure words, and the n-gram baseline it has to beat (TASK-016;
docs/LEARNED_DESIGN_PLAN.md §22). NumPy only, trained from scratch on the CPU.

Both models read the words of ``gdmaker.learned.cube_struct`` (frozen, TASK-015) from left to right and give the
probability of the next one. They are told the same things and nothing else:

- the header: band, entry height, place inside a block, length (13 words, given and never scored);
- the wanted local difficulty: low, mid or high presses a second (a request, like the band);
- what the words so far already say (``Walk``): blocks left to the section's end, height of the last solid, and how
  far its right edge lies beyond the last anchor. This is arithmetic on EARLIER words. The n-gram gets the first one.

No presses, route, timing window or pass/fail ever goes in. Nothing here repairs a sentence: what is sampled is what
``cube_struct.render`` gets, and an unreadable sentence is a failure.

``LM`` is a causal transformer: RMS norm, rotary positions, SiLU, tied output. ``loss_and_grads`` is written out by
hand and checked against finite differences in tests/test_cube_struct_lm.py. It sees at most ``WINDOW`` words back.
"""
from __future__ import annotations

import hashlib
import json
from collections import Counter

import numpy as np

BANDS = ("easy", "normal", "hard")
LEVELS = ("low", "mid", "high")          # local difficulty
HEADER = 13                              # START BAND SPEED MINI FLIP FIX PHASE SPAWN B R LENGTH B R
WINDOW = 512                             # words of context
UNK = "<unk>"
BLOCK, UNIT = 30.0, 0.5


# ---------------------------------------------------------------- what the earlier words already say
def _int(t: str) -> int | None:
    try:
        return int(t)
    except ValueError:
        return None


class Walk:
    """Follows a sentence word by word. ``feature()`` depends on the words pushed so far and on nothing later. Never
    raises: a nonsense word changes nothing."""
    N_LEFT, N_TOP, N_GAP = 48, 34, 42

    def __init__(self):
        self.length, self.cell, self.x = 0.0, 0, 0.0
        self.rights: list[float] = []
        self.top: float | None = None
        self._slot, self._blocks = "", 0
        self._start_phrase()

    def _start_phrase(self):
        self._anchor, self._right, self._side, self._y, self._w = 0.0, False, "", 0.0, 0.0

    def push(self, w: str) -> None:
        if w.startswith(("S:", "O:")):
            self._start_phrase()
            self._slot = ""
        elif w in ("W", "H", "LENGTH", "SPAWN", "EVERY"):
            self._slot = w
        elif w == "RT":
            self._right = True
        elif w in ("GROUND", "TOP", "BOT"):
            self._side = w
        elif w.startswith("DX") and _int(w[2:]) is not None:
            self.cell += int(w[2:])
            self._anchor = self.x = self.cell * BLOCK
        elif w.startswith("X+") and _int(w[2:]) is not None:
            self._anchor += int(w[2:]) * UNIT
            self.x = self._anchor
        elif w.startswith("ABUT") and _int(w[4:]) is not None:
            if 1 <= int(w[4:]) <= len(self.rights):
                self._anchor = self.x = self.rights[-int(w[4:])]
        elif w.startswith("Y+") and _int(w[2:]) is not None:
            self._y += int(w[2:]) * UNIT
        elif w[:1] == "Y" and _int(w[1:]) is not None:
            self._y = int(w[1:]) * BLOCK
        elif w[:1] == "B" and _int(w[1:]) is not None:
            self._blocks = int(w[1:])
        elif w[:1] == "R" and _int(w[1:]) is not None:
            v = self._blocks * BLOCK + int(w[1:]) * UNIT
            if self._slot == "LENGTH":
                self.length = v
            elif self._slot == "W":
                self._w = v
            elif self._slot == "H":
                left = self._anchor - self._w if self._right else self._anchor
                self.x = left
                self.rights.append(left + self._w)
                self.top = v if self._side == "GROUND" else self._y if self._side == "TOP" else self._y + v
            self._slot = ""

    def blocks_left(self) -> int:
        return int((self.length - self.x) // BLOCK)

    def feature(self) -> tuple[int, int, int]:
        n = self.blocks_left()
        left = max(0, min(27, n + 3)) if n < 25 else min(self.N_LEFT - 1, 28 + (n - 25) // 3)
        top = 0 if self.top is None else 1 + int(max(0, min(self.N_TOP - 2, self.top // 15)))
        gap = 0 if not self.rights else 1 + int(max(0, min(self.N_GAP - 2, (self.rights[-1] - self.cell * BLOCK) // 15 + 10)))
        return left, top, gap

    def near_end(self) -> int:
        """0: more than five blocks left, 1: up to five, 2: the anchor is at or past the end."""
        n = self.blocks_left()
        return 0 if n > 5 else 1 if n > 0 else 2


def features(words) -> np.ndarray:
    """(len(words), 4): left, top, gap, near-end AFTER each word, so row t may be used to predict word t + 1."""
    w, out = Walk(), np.empty((len(words), 4), np.int16)
    for i, t in enumerate(words):
        w.push(t)
        out[i] = (*w.feature(), w.near_end())
    return out


# ---------------------------------------------------------------- words <-> numbers
class Vocab:
    """Words seen at least twice in the training rows; every other word is ``<unk>``, the same one for all models."""

    def __init__(self, words: list[str]):
        self.words = list(words)
        self.at = {w: i for i, w in enumerate(self.words)}

    @classmethod
    def build(cls, sentences, min_count: int = 2) -> "Vocab":
        n: Counter = Counter()
        for s in sentences:
            n.update(s)
        return cls([UNK] + sorted((w for w, c in n.items() if c >= min_count), key=lambda w: (-n[w], w)))

    def __len__(self):
        return len(self.words)

    def encode(self, sentence) -> np.ndarray:
        return np.array([self.at.get(w, 0) for w in sentence], np.int32)

    def decode(self, ids) -> list[str]:
        return [self.words[int(i)] for i in ids]


class Example:
    """One section as arrays. ``cond`` = band * 3 + local difficulty."""
    __slots__ = ("key", "band", "level", "creator", "ids", "feats", "cond")

    def __init__(self, key, band: str, level: str, creator: str, words, vocab: Vocab):
        self.key, self.band, self.level, self.creator = key, band, level, creator
        self.ids, self.feats = vocab.encode(words), features(words)
        self.cond = condition(band, level)


def condition(band: str, level: str) -> int:
    return BANDS.index(band) * len(LEVELS) + LEVELS.index(level)


def bucket(presses_per_s: float, edges) -> str:
    return LEVELS[int(presses_per_s > edges[0]) + int(presses_per_s > edges[1])]


# ---------------------------------------------------------------- which sections are trained on
def rank(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def split_rows(rows: list[dict], quarantined: set, cluster: dict, cap: int, dev_share: float = 0.1,
               seed: str = "TASK-016") -> dict:
    """``rows``: {"key", "band", "split", "standard", "creator", "n"} (n: words, None when unwritable). Returns the
    keys of ``fit`` (trained on), ``dev`` (training creators held back to choose settings and stop training) and
    ``val`` (never used for a choice), and why the others were left out. Creators never cross."""
    out: dict = {"fit": [], "dev": [], "val": [], "dropped": Counter()}
    for r in rows:
        if not r["standard"]:
            continue
        if r["split"] == "val":
            out["val"].append(r["key"])
            continue
        why = ("near-copy of a validation section" if r["key"] in quarantined else "cannot be written" if r["n"] is None
               else f"over {cap} words" if r["n"] > cap else None)
        if why:
            out["dropped"][(why, r["band"])] += 1
            continue
        held = int(rank(f"{seed}:dev:{r['creator']}")[:8], 16) / 2**32 < dev_share
        out["dev" if held else "fit"].append(r["key"])
    by = {r["key"]: r for r in rows}
    in_fit = {cluster[k] for k in out["fit"] if k in cluster}
    for k in [k for k in out["dev"] if cluster.get(k) in in_fit and k in cluster]:
        out["dev"].remove(k)
        out["dropped"][("near-copy of a fitted section (left out of dev)", by[k]["band"])] += 1
    return out


def nested(rows: list[dict], share: float, seed: str = "TASK-016") -> list[dict]:
    """``share`` of each band's rows, whole creators in one fixed order: 25% lies inside 50%, 50% inside 100%."""
    out = []
    for band in BANDS:
        rs = sorted((r for r in rows if r["band"] == band), key=lambda r: (rank(f"{seed}:nest:{r['creator']}"), r["key"]))
        out += rs[:int(round(share * len(rs)))]
    return out


def epoch_rows(rows: list, rng: np.random.Generator, per_creator: int = 4) -> list:
    """One epoch: every band gives the same number of sections and no creator more than ``per_creator`` in a band.
    The band with the fewest sections left under that cap sets the number."""
    picked = {}
    for band in BANDS:
        rs = [r for r in rows if _get(r, "band") == band]
        n: Counter = Counter()
        keep = []
        for i in rng.permutation(len(rs)):
            c = _get(rs[i], "creator")
            if n[c] < per_creator:
                n[c] += 1
                keep.append(rs[i])
        picked[band] = keep
    quota = min(len(v) for v in picked.values())
    return [r for band in BANDS for r in picked[band][:quota]]


def _get(r, name):
    return r[name] if isinstance(r, dict) else getattr(r, name)


# ---------------------------------------------------------------- the baseline
class NGram:
    """Interpolated Kneser-Ney: absolute discounting, lower orders counted by how many different words precede them.
    One extra level sits above the ``cond_words``-word context: the same context split by condition and near-end flag.
    Tables are sorted integer keys, so a million words at ten orders fit in little memory. No randomness."""

    def __init__(self, order: int = 8, discount: float = 0.8, cond_words: int = 2):
        self.order, self.discount, self.cond_words = order, discount, cond_words

    def fit(self, examples: list, n_words: int) -> "NGram":
        self.V = V = n_words
        tok = np.concatenate([e.ids for e in examples]).astype(np.int64)
        start = np.concatenate([np.full(len(e.ids), p) for e, p in zip(examples, np.cumsum([0] + [len(e.ids) for e in examples]))])
        pos = np.arange(len(tok)) - start                              # place inside its own section
        cond = np.concatenate([self._conds(e) for e in examples])
        self.keys: list = [None]                                       # keys[n]: sorted n-grams, as id(n-1) * V + word
        self.count: list = [None]
        gid = np.zeros(len(tok), np.int64)                             # id of the (n-1)-gram ending at t - 1
        raw = []
        for n in range(1, self.order + 1):
            prev = np.zeros_like(gid) if n == 1 else np.r_[-1, gid[:-1]]
            ok = (pos >= n - 1) & (prev >= 0)
            key = np.where(ok, prev * V + tok, -1)
            keys, first, inv, cnt = np.unique(key[ok], return_index=True, return_inverse=True, return_counts=True)
            new = np.full(len(tok), -1, np.int64)
            new[ok] = inv
            if n > 1:                                                  # how many words precede each shorter one
                suffix = gid_now[np.flatnonzero(ok)[first]]
                raw[-1] = np.maximum(1, np.bincount(suffix, minlength=len(self.keys[n - 1])))
            self.keys.append(keys)
            raw.append(cnt)
            gid = gid_now = new
        self.count = [None] + [np.r_[0, np.cumsum(c)] for c in raw]
        # the conditioned level: (condition, context of cond_words words) -> word, plain counts
        ctx = self._context_ids(tok, pos, self.cond_words)
        ok = ctx >= 0
        ck = cond[ok] * self._size(self.cond_words) + ctx[ok]
        self.cond_ctx = np.unique(ck)
        self.cond_keys, c = np.unique(np.searchsorted(self.cond_ctx, ck) * V + tok[ok], return_counts=True)
        self.cond_count = np.r_[0, np.cumsum(c)]
        return self

    @staticmethod
    def _conds(e) -> np.ndarray:
        """Condition of the prediction OF each word: the near-end flag after the word before it."""
        return np.r_[0, e.feats[:-1, 3].astype(np.int64)] + 3 * e.cond

    def _size(self, n: int) -> int:
        return 1 if n == 0 else len(self.keys[n])

    @staticmethod
    def _find(keys, k):
        i = np.searchsorted(keys, k)
        return np.where((i < len(keys)) & (keys[np.minimum(i, len(keys) - 1)] == k) & (k >= 0), i, -1)

    def _context_ids(self, tok, pos, n: int) -> np.ndarray:
        """Id of the n-gram that ends right before each word (-1: never seen, or the section is shorter)."""
        if n == 0:
            return np.zeros(len(tok), np.int64)
        gid = np.zeros(len(tok), np.int64)
        for m in range(1, n + 1):
            prev = np.zeros_like(gid) if m == 1 else np.r_[-1, gid[:-1]]
            gid = np.where((pos >= m - 1) & (prev >= 0), self._find(self.keys[m], np.where(prev >= 0, prev * self.V + tok, -1)), -1)
        out = np.r_[-1, gid[:-1]]
        out[pos < n] = -1
        return out

    def _level(self, keys, cum, ctx, word, lower):
        """One step of the interpolation for arrays of (context id, word)."""
        seen = ctx >= 0
        c = np.where(seen, ctx, 0)
        a, b = np.searchsorted(keys, c * self.V), np.searchsorted(keys, (c + 1) * self.V)
        total = cum[b] - cum[a]
        seen &= total > 0
        i = self._find(keys, c * self.V + word)
        n = np.where(i >= 0, cum[np.maximum(i, 0) + 1] - cum[np.maximum(i, 0)], 0)
        t = np.maximum(total, 1)
        return np.where(seen, np.maximum(n - self.discount, 0) / t + self.discount * (b - a) / t * lower, lower)

    def probs(self, e) -> np.ndarray:
        """Probability of every word of an example given the ones before it."""
        tok, pos, cond = e.ids.astype(np.int64), np.arange(len(e.ids)), self._conds(e)
        p = np.full(len(tok), 1.0 / self.V)
        for n in range(self.order):                                    # contexts of 0, 1, ... words
            ctx = self._context_ids(tok, pos, n)
            p = self._level(self.keys[n + 1], self.count[n + 1], ctx, tok, p)
            if n == self.cond_words:
                cc = np.where(ctx >= 0, self._find(self.cond_ctx, np.where(ctx >= 0, cond * self._size(n) + ctx, -1)), -1)
                p = self._level(self.cond_keys, self.cond_count, cc, tok, p)
        return p

    def next(self, ids, cond: int, near_end: int) -> np.ndarray:
        """The whole distribution of the next word after ``ids``."""
        V, p = self.V, np.full(self.V, 1.0 / self.V)

        def step(keys, cum, ctx, p):
            a, b = np.searchsorted(keys, ctx * V), np.searchsorted(keys, (ctx + 1) * V)
            total = cum[b] - cum[a]
            if total == 0:
                return p
            out = self.discount * (b - a) / total * p
            out[keys[a:b] - ctx * V] += np.maximum(np.diff(cum[a:b + 1]) - self.discount, 0) / total
            return out

        tail = [int(i) for i in ids[-(self.order - 1):]] if self.order > 1 else []
        for n in range(self.order):
            if n > len(tail):
                break
            ctx = 0
            for m, w in enumerate(tail[len(tail) - n:], 1):
                ctx = int(self._find(self.keys[m], np.int64(ctx * V + w)))
                if ctx < 0:
                    break
            if ctx < 0:
                break
            p = step(self.keys[n + 1], self.count[n + 1], ctx, p)
            if n == self.cond_words:
                cc = int(self._find(self.cond_ctx, np.int64((3 * cond + near_end) * self._size(n) + ctx)))
                if cc >= 0:
                    p = step(self.cond_keys, self.cond_count, cc, p)
        return p


# ---------------------------------------------------------------- the model
def config(n_words: int, d: int = 128, layers: int = 3, heads: int = 4, ff: int = 512, use_walk: bool = True) -> dict:
    return {"n_words": n_words, "d": d, "layers": layers, "heads": heads, "ff": ff, "use_walk": use_walk}


def init(cfg: dict, seed: int = 0, dtype=np.float32) -> dict:
    rng, d = np.random.default_rng(seed), cfg["d"]
    p = {"emb": rng.normal(0, 0.02, (cfg["n_words"], d)), "bias": np.zeros(cfg["n_words"]),
         "cond": rng.normal(0, 0.02, (9, d)), "left": rng.normal(0, 0.02, (Walk.N_LEFT, d)),
         "top": rng.normal(0, 0.02, (Walk.N_TOP, d)), "gap": rng.normal(0, 0.02, (Walk.N_GAP, d)), "norm": np.ones(d)}
    out = 0.02 / np.sqrt(2 * cfg["layers"])
    for i in range(cfg["layers"]):
        p.update({f"{i}.n1": np.ones(d), f"{i}.qkv": rng.normal(0, 0.02, (d, 3 * d)), f"{i}.o": rng.normal(0, out, (d, d)),
                  f"{i}.n2": np.ones(d), f"{i}.w1": rng.normal(0, 0.02, (d, cfg["ff"])), f"{i}.b1": np.zeros(cfg["ff"]),
                  f"{i}.w2": rng.normal(0, out, (cfg["ff"], d))})
    return {k: v.astype(dtype) for k, v in p.items()}


def _norm(x, g):
    r = np.sqrt((x * x).mean(-1, keepdims=True) + 1e-6)
    n = x / r
    return n * g, (n, r)


def _norm_back(dy, g, cache):
    n, r = cache
    dn = dy * g
    return (dn - n * (dn * n).mean(-1, keepdims=True)) / r, (dy * n).sum(tuple(range(dy.ndim - 1)))


def _angles(t0: int, t1: int, half: int, dtype):
    a = np.arange(t0, t1)[:, None] / 10000.0 ** (np.arange(half) / half)
    return np.cos(a).astype(dtype), np.sin(a).astype(dtype)


def _turn(x, c, s):
    h = x.shape[-1] // 2
    a, b = x[..., :h], x[..., h:]
    return np.concatenate([a * c - b * s, a * s + b * c], -1)


def _embed(p, cfg, ids, feats, cond):
    x = p["emb"][ids] + p["cond"][cond][:, None]
    if cfg["use_walk"]:
        x = x + p["left"][feats[..., 0]] + p["top"][feats[..., 1]] + p["gap"][feats[..., 2]]
    return x


def _drop(x, rate, rng):
    if not rate or rng is None:
        return x, None
    m = (rng.random(x.shape, np.float32) >= rate).astype(x.dtype) / x.dtype.type(1 - rate)
    return x * m, m


def forward(p, cfg, ids, feats, cond, drop: float = 0.0, rng=None, keep: bool = False):
    """Hidden states (batch, time, d) after the last norm; with ``keep`` also what the backward pass needs."""
    B, T = ids.shape
    d, H = cfg["d"], cfg["heads"]
    dh = d // H
    x, m0 = _drop(_embed(p, cfg, ids, feats, cond), drop, rng)
    c, s = _angles(0, T, dh // 2, x.dtype)
    hide = np.triu(np.full((T, T), -1e9, x.dtype), 1)
    caches = []
    for i in range(cfg["layers"]):
        h, n1 = _norm(x, p[f"{i}.n1"])
        q, k, v = (h @ p[f"{i}.qkv"]).reshape(B, T, 3, H, dh).transpose(2, 0, 3, 1, 4)
        q, k = _turn(q, c, s), _turn(k, c, s)
        a = q @ k.swapaxes(-1, -2)
        a *= x.dtype.type(dh ** -0.5)
        a += hide
        a -= a.max(-1, keepdims=True)
        np.exp(a, out=a)
        a /= a.sum(-1, keepdims=True)
        o = a @ v
        om = o.transpose(0, 2, 1, 3).reshape(B, T, d)
        y, m1 = _drop(om @ p[f"{i}.o"], drop, rng)
        x = x + y
        h2, n2 = _norm(x, p[f"{i}.n2"])
        u = h2 @ p[f"{i}.w1"] + p[f"{i}.b1"]
        g = 1 / (1 + np.exp(-np.clip(u, -30, 30)))
        z = u * g
        y2, m2 = _drop(z @ p[f"{i}.w2"], drop, rng)
        x = x + y2
        if keep:
            caches.append((h, n1, q, k, v, a, o, om, m1, h2, n2, u, g, z, m2))
    out, n = _norm(x, p["norm"])
    return (out, (m0, c, s, caches, n)) if keep else out


def loss_and_grads(p, cfg, batch, drop: float = 0.0, rng=None):
    """Mean negative log probability of the scored words and its gradient for every parameter."""
    ids, feats, cond, target, score = (batch[k] for k in ("ids", "feats", "cond", "target", "score"))
    B, T = ids.shape
    d, H = cfg["d"], cfg["heads"]
    dh = d // H
    h, (m0, c, s, caches, n) = forward(p, cfg, ids, feats, cond, drop, rng, keep=True)
    at = np.nonzero(score)
    hs, want = h[at], target[at]
    z = hs @ p["emb"].T + p["bias"]
    z -= z.max(-1, keepdims=True)
    np.exp(z, out=z)
    z /= z.sum(-1, keepdims=True)
    N = len(want)
    loss = float(-np.log(np.maximum(z[np.arange(N), want], 1e-30)).mean())
    z[np.arange(N), want] -= 1
    z /= N
    g = {k: None for k in p}
    g["bias"], g["emb"] = z.sum(0), z.T @ hs
    dh_ = np.zeros_like(h)
    dh_[at] = z @ p["emb"]
    dx, g["norm"] = _norm_back(dh_, p["norm"], n)
    for i in reversed(range(cfg["layers"])):
        h1, n1, q, k, v, a, o, om, m1, h2, n2, u, gate, zz, m2 = caches[i]
        dy = dx if m2 is None else dx * m2
        g[f"{i}.w2"] = zz.reshape(-1, zz.shape[-1]).T @ dy.reshape(-1, d)
        du = (dy @ p[f"{i}.w2"].T) * (gate + u * gate * (1 - gate))
        g[f"{i}.w1"], g[f"{i}.b1"] = h2.reshape(-1, d).T @ du.reshape(-1, du.shape[-1]), du.sum((0, 1))
        back, g[f"{i}.n2"] = _norm_back(du @ p[f"{i}.w1"].T, p[f"{i}.n2"], n2)
        dx = dx + back
        dy = dx if m1 is None else dx * m1
        g[f"{i}.o"] = om.reshape(-1, d).T @ dy.reshape(-1, d)
        do = (dy @ p[f"{i}.o"].T).reshape(B, T, H, dh).transpose(0, 2, 1, 3)
        dv = a.swapaxes(-1, -2) @ do
        da = do @ v.swapaxes(-1, -2)
        da -= (do * o).sum(-1, keepdims=True)
        da *= a
        da *= da.dtype.type(dh ** -0.5)
        dq, dk = _turn(da @ k, c, -s), _turn(da.swapaxes(-1, -2) @ q, c, -s)
        dqkv = np.stack([dq, dk, dv]).transpose(1, 3, 0, 2, 4).reshape(B, T, 3 * d)
        g[f"{i}.qkv"] = h1.reshape(-1, d).T @ dqkv.reshape(-1, 3 * d)
        back, g[f"{i}.n1"] = _norm_back(dqkv @ p[f"{i}.qkv"].T, p[f"{i}.n1"], n1)
        dx = dx + back
    if m0 is not None:
        dx = dx * m0
    flat = dx.reshape(-1, d)
    g["cond"] = np.zeros_like(p["cond"])
    np.add.at(g["cond"], cond, dx.sum(1))

    def scatter(name, idx):
        order = np.argsort(idx, kind="stable")
        u_, first = np.unique(idx[order], return_index=True)
        out = np.zeros_like(p[name])
        out[u_] = np.add.reduceat(flat[order], first, axis=0)
        return out

    g["emb"] = g["emb"] + scatter("emb", ids.reshape(-1))
    for j, name in enumerate(("left", "top", "gap")):
        g[name] = scatter(name, feats[..., j].reshape(-1)) if cfg["use_walk"] else np.zeros_like(p[name])
    return loss, g


class Adam:
    def __init__(self, p, decay: float = 0.02):
        self.m, self.v, self.t, self.decay = ({k: np.zeros_like(v) for k, v in p.items()},
                                              {k: np.zeros_like(v) for k, v in p.items()}, 0, decay)

    def step(self, p, g, lr: float, clip: float = 1.0) -> float:
        size = float(np.sqrt(sum(float((v * v).sum()) for v in g.values())))
        f, self.t = min(1.0, clip / (size + 1e-9)), self.t + 1
        for k, w in p.items():
            x = g[k] * w.dtype.type(f)
            self.m[k] += w.dtype.type(0.1) * (x - self.m[k])
            self.v[k] += w.dtype.type(0.01) * (x * x - self.v[k])
            up = (self.m[k] / (1 - 0.9 ** self.t)) / (np.sqrt(self.v[k] / (1 - 0.99 ** self.t)) + 1e-8)
            if w.ndim == 2 and self.decay:
                up = up + self.decay * w
            w -= (lr * up).astype(w.dtype)
        return size


# ---------------------------------------------------------------- batches and scoring
def piece(e, a: int, b: int, first_scored: int) -> tuple:
    """Words a..b-1 as input, a+1..b as targets; only targets from ``first_scored`` on count, never a header word."""
    ids = e.ids[a:b + 1]
    at = np.arange(a + 1, a + len(ids))
    return ids[:-1], e.feats[a:a + len(ids) - 1, :3], e.cond, ids[1:], at >= max(HEADER, first_scored)


def collate(pieces: list[tuple]) -> dict:
    T = max(len(x[0]) for x in pieces)
    out = {"ids": np.zeros((len(pieces), T), np.int32), "feats": np.zeros((len(pieces), T, 3), np.int32),
           "cond": np.array([x[2] for x in pieces]), "target": np.zeros((len(pieces), T), np.int32),
           "score": np.zeros((len(pieces), T), bool)}
    for i, (a, f, _c, t, s) in enumerate(pieces):
        out["ids"][i, :len(a)], out["feats"][i, :len(a)], out["target"][i, :len(a)], out["score"][i, :len(a)] = a, f, t, s
    return out


def by_size(pieces: list[tuple], words: int) -> list[list[int]]:
    """Indices grouped so that a padded batch holds at most ``words`` words; like lengths together."""
    out, now = [], []
    for i in sorted(range(len(pieces)), key=lambda i: -len(pieces[i][0])):
        if now and (len(now) + 1) * len(pieces[now[0]][0]) > words:
            out.append(now)
            now = []
        now.append(i)
    return out + [now] if now else out


def train_batches(rows, rng, per_creator: int, words: int = 2048):
    """The batches of one epoch. A section longer than the window gives one random stretch."""
    ps = []
    for e in epoch_rows(rows, rng, per_creator):
        n = len(e.ids) - 1
        a = int(rng.integers(0, n - WINDOW + 1)) if n > WINDOW else 0
        ps.append(piece(e, a, min(n, a + WINDOW), 0))
    groups = by_size(ps, words)
    for k in rng.permutation(len(groups)):
        yield collate([ps[i] for i in groups[k]])


def log_probs(p, cfg, pieces: list[tuple], words: int = 6000) -> list[np.ndarray]:
    """Log probability of each scored target of each piece, and (second array) whether it was the model's first guess."""
    out: list = [None] * len(pieces)
    for g in by_size(pieces, words):
        b = collate([pieces[i] for i in g])
        h = forward(p, cfg, b["ids"], b["feats"], b["cond"])
        for j, i in enumerate(g):
            at = np.flatnonzero(b["score"][j])
            z = h[j, at] @ p["emb"].T + p["bias"]
            z -= z.max(-1, keepdims=True)
            want = b["target"][j, at]
            lp = z[np.arange(len(at)), want] - np.log(np.exp(z).sum(-1))
            out[i] = np.stack([lp, (z.argmax(-1) == want).astype(lp.dtype)])
    return out


def score(p, cfg, examples: list) -> list[np.ndarray]:
    """(2, words after the header) for every example: log probability and first guess right. Long sections are read in
    windows that overlap by half, so every word is scored once with at least half a window before it."""
    ps, owner = [], []
    for i, e in enumerate(examples):
        n, a, done = len(e.ids) - 1, 0, 0
        while True:
            b = min(n, a + WINDOW)
            ps.append(piece(e, a, b, done))
            owner.append(i)
            done = b + 1
            if b == n:
                break
            a += WINDOW // 2
    got = log_probs(p, cfg, ps)
    return [np.concatenate([got[j] for j in np.flatnonzero(np.array(owner) == i)], 1) for i in range(len(examples))]


# ---------------------------------------------------------------- sampling
def choose(prob: np.ndarray, rng, temperature: float, top_p: float) -> int:
    """One word. ``top_p`` keeps the likeliest words that together reach that share. Nothing is forbidden: not
    ``<unk>``, not a word the grammar can't take here."""
    q = prob.astype(np.float64)
    if temperature != 1.0:
        q = np.exp((np.log(np.maximum(q, 1e-300)) - np.log(q.max())) / temperature)
    q /= q.sum()
    if top_p < 1.0:
        order = np.argsort(-q, kind="stable")
        n = int(np.searchsorted(np.cumsum(q[order]), top_p)) + 1
        cut = np.zeros_like(q)
        cut[order[:n]] = q[order[:n]]
        q = cut / cut.sum()
    return int(min(len(q) - 1, np.searchsorted(np.cumsum(q), rng.random())))


class Reader:
    """The model reading one batch of sentences word by word, keeping what it has computed (a cache)."""

    def __init__(self, p, cfg, cond):
        self.p, self.cfg, self.cond, self.t = p, cfg, np.atleast_1d(cond), 0
        self.k: list = [None] * cfg["layers"]
        self.v: list = [None] * cfg["layers"]

    def read(self, ids, feats) -> np.ndarray:
        """Feed (batch, n) more words; the next word's probabilities (batch, words). The first call may hold many."""
        p, cfg = self.p, self.cfg
        B, n = ids.shape
        d, H = cfg["d"], cfg["heads"]
        dh, x = d // H, _embed(p, cfg, ids, feats, self.cond)
        c, s = _angles(self.t, self.t + n, dh // 2, x.dtype)
        self.t += n
        for i in range(cfg["layers"]):
            h, _ = _norm(x, p[f"{i}.n1"])
            q, k, v = (h @ p[f"{i}.qkv"]).reshape(B, n, 3, H, dh).transpose(2, 0, 3, 1, 4)
            q, k = _turn(q, c, s), _turn(k, c, s)
            if self.k[i] is not None:
                k, v = np.concatenate([self.k[i], k], 2), np.concatenate([self.v[i], v], 2)
            if n == 1 and k.shape[2] > WINDOW:
                k, v = k[:, :, -WINDOW:], v[:, :, -WINDOW:]
            self.k[i], self.v[i] = k, v
            a = q @ k.swapaxes(-1, -2) * x.dtype.type(dh ** -0.5)
            if n > 1:
                a += np.triu(np.full((n, k.shape[2]), -1e9, x.dtype), k.shape[2] - n + 1)
            a -= a.max(-1, keepdims=True)
            a = np.exp(a)
            a /= a.sum(-1, keepdims=True)
            x = x + (a @ v).transpose(0, 2, 1, 3).reshape(B, n, d) @ p[f"{i}.o"]
            h, _ = _norm(x, p[f"{i}.n2"])
            u = h @ p[f"{i}.w1"] + p[f"{i}.b1"]
            x = x + (u / (1 + np.exp(-np.clip(u, -30, 30)))) @ p[f"{i}.w2"]
        h, _ = _norm(x[:, -1], p["norm"])
        z = h @ p["emb"].T + p["bias"]
        z -= z.max(-1, keepdims=True)
        z = np.exp(z)
        return z / z.sum(-1, keepdims=True)


def write(next_probs, header: list[str], vocab: Vocab, rng, temperature: float, top_p: float, max_words: int) -> dict:
    """One section, word by word. ``next_probs(words so far, Walk)`` gives the distribution. Every word after the
    header is drawn from it; a sentence that never ends is returned as it is, without END (``ended`` False)."""
    words, walk = list(header), Walk()
    for w in words:
        walk.push(w)
    ended = False
    while len(words) < max_words:
        w = vocab.words[choose(next_probs(words, walk), rng, temperature, top_p)]
        words.append(w)
        walk.push(w)
        if w == "END":
            ended = True
            break
    return {"tokens": words, "ended": ended, "given": len(header), "sampled": len(words) - len(header), "supplied_by_code": 0}


def lm_writer(p, cfg, vocab: Vocab, cond: int):
    state: dict = {"reader": Reader(p, cfg, cond), "read": 0}

    def next_probs(words, walk):
        new = words[state["read"]:]
        f = features(words)[:, :3] if state["read"] == 0 else np.array([walk.feature()])
        state["read"] = len(words)
        return state["reader"].read(vocab.encode(new)[None], f[-len(new):][None].astype(np.int32))[0]
    return next_probs


def ngram_writer(model: NGram, vocab: Vocab, cond: int):
    return lambda words, walk: model.next(vocab.encode(words[-model.order:]), cond, walk.near_end())


def phrases(words) -> list[list[str]]:
    """The sentence after its header, cut before every S:, O: and END."""
    out: list = []
    for w in words[HEADER:]:
        if w.startswith(("S:", "O:")) or w == "END" or not out:
            out.append([])
        out[-1].append(w)
    return out


def strange_history_writer(p, cfg, vocab: Vocab, cond: int, others: list[list[str]], rng):
    """The control: before every new structure the model's memory of the section is replaced. It keeps its own header and
    the structure it just wrote, but the history before that comes from another section (as many structures)."""
    state: dict = {"words": 0, "reader": None, "count": 0, "last": []}

    def next_probs(words, walk):
        new = words[state["words"]:]
        state["words"] = len(words)
        begins = state["reader"] is None or (len(new) == 1 and new[0].startswith(("S:", "O:")))
        if not begins:
            return state["reader"].read(vocab.encode(new)[None], np.array([[walk.feature()]], np.int32))[0]
        ph = phrases(words)
        other = phrases(others[int(rng.integers(len(others)))])[:-1]
        strange = [w for q in other[:max(0, len(ph) - 2)] for w in q]
        head = words[:HEADER] + strange
        head = head[-(WINDOW - 64):]
        own = [w for q in ph[-2:] for w in q]
        f_head = features(words[:HEADER] + strange)[-len(head):, :3]
        f_own = features(words)[len(words) - len(own):, :3]
        state["reader"] = Reader(p, cfg, cond)
        return state["reader"].read(vocab.encode(head + own)[None], np.concatenate([f_head, f_own])[None].astype(np.int32))[0]
    return next_probs


# ---------------------------------------------------------------- is it a copy?
class Library:
    """The training sentences, to ask how much of a new one stands in them word for word."""

    def __init__(self, rows: list[tuple], vocab: Vocab, n: int = 8):
        self.n, self.vocab, self.names = n, vocab, [k for k, _ in rows]
        body = [vocab.encode(w[HEADER:]) for _, w in rows]
        self.start = np.cumsum([0] + [len(b) + 1 for b in body])
        self.text = np.concatenate([np.r_[b, -1] for b in body]).astype(np.int32)
        self.bytes = self.text.tobytes()
        self.grams = [self._grams(b) for b in body]

    def _grams(self, ids) -> set:
        return {ids[i:i + self.n].tobytes() for i in range(len(ids) - self.n + 1)}

    def _find(self, ids) -> int:
        """Place of ``ids`` in the training text, or -1. Never spans two sections (they are kept apart by a -1)."""
        b, at = ids.astype(np.int32).tobytes(), -1
        while True:
            at = self.bytes.find(b, at + 1)
            if at < 0 or at % 4 == 0:
                return at // 4 if at >= 0 else -1

    def compare(self, words) -> dict:
        """Nearest training section by shared runs of ``n`` words (Jaccard), the longest run of words found in any one
        training section, and the share of words that lie inside some run of 20 or more taken from training."""
        ids = self.vocab.encode(words[HEADER:])
        g = self._grams(ids)
        j = [len(g & h) / max(1, len(g | h)) for h in self.grams]
        best = int(np.argmax(j)) if j else 0
        longest, where, i, L = 0, -1, 0, 0
        covered = np.zeros(len(ids), bool)
        while i < len(ids):
            while i + L < len(ids):
                at = self._find(ids[i:i + L + 1])
                if at < 0:
                    break
                L += 1
                if L > longest:
                    longest, where = L, at
            if L >= 20:
                covered[i:i + L] = True
            i, L = i + 1, max(0, L - 1)
        src = int(np.searchsorted(self.start, where, side="right") - 1) if where >= 0 else None
        return {"nearest": self.names[best], "jaccard": round(float(j[best]), 4), "longest_run": longest,
                "longest_run_share": round(longest / max(1, len(ids)), 4), "longest_run_from": None if src is None else self.names[src],
                "inside_runs_of_20": round(float(covered.mean()), 4) if len(ids) else 0.0}


# ---------------------------------------------------------------- files
def save(path, p, cfg, vocab: Vocab, info: dict) -> None:
    np.savez(path, meta=json.dumps({"config": cfg, "words": vocab.words, "info": info}), **p)


def load(path) -> tuple[dict, dict, Vocab, dict]:
    with np.load(path, allow_pickle=False) as f:
        meta = json.loads(str(f["meta"]))
        return {k: f[k] for k in f.files if k != "meta"}, meta["config"], Vocab(meta["words"]), meta["info"]
