"""M5b: a small generative model of cube chunks. Runs on Kaggle (or Colab); NOT on the dev PC (no PyTorch there).

STATUS: first run 2026-11-26 on a Kaggle T4 worked unchanged: 2.0 M weights, best validation loss 1.150
(epoch 25 of 60; it overfits after that), 23,199 new sequences, 11.5 min in total (4 min training, 7 min sampling).

What it does
1. Reads chunk_tokens.json (made by: scripts/m5_patterns.py export-tokens). Each training example is one chunk
   of a real level as a short list of integers:  BOS OK|NOK P<presses> W<columns> (O X Y)* EOS.
   The meaning of the integers lives in gdmaker/generate/chunk_tokens.py; this script only needs the token
   *types* (to keep samples well-formed).
2. Trains a small decoder-only transformer (about 2 M weights) to continue such sequences.
3. Samples new chunks for every wanted combination "playable, k presses, w columns", keeps the ones that are
   not in the training data, and writes them to generated_chunks.json.

What happens next, back on the dev PC: every generated chunk is measured in the simulator
(scripts/m5_patterns.py measure-generated). The share that is playable (easy) is the model's pass rate; the
ones that pass join the pattern library as chunks nobody built.

How to run on Kaggle: new notebook -> add the private dataset that holds chunk_tokens.json -> paste this file
into a cell (or upload it as a script) -> Run all. A GPU is optional; on CPU it takes a few minutes longer.
Measured cost: about 0.2 GPU-hours (the sampling loop recomputes the whole sequence at every step; it could be
made several times faster with a key-value cache, not needed yet).
"""
import glob
import json
import math
import os
import random
import time

import torch
import torch.nn as nn
import torch.nn.functional as F

CFG = dict(d_model=192, n_layer=4, n_head=4, dropout=0.1, max_len=128, batch=128, epochs=60, lr=3e-4, seed=0,
           samples_per_condition=400, temperature=1.0, top_p=0.95, max_presses=3)
PAD, BOS, EOS = 0, 1, 2                        # fixed by chunk_tokens.SPECIAL
T_SPECIAL, T_PRESS, T_WIDTH, T_OBJECT, T_X, T_Y = range(6)


def find_input() -> str:
    hits = glob.glob("/kaggle/input/**/chunk_tokens.json", recursive=True) + glob.glob("chunk_tokens.json")
    if not hits:
        raise SystemExit("chunk_tokens.json not found: add the dataset to the notebook (or put the file next to this script)")
    return hits[0]


class ChunkGPT(nn.Module):
    def __init__(self, vocab: int, cfg: dict):
        super().__init__()
        self.tok = nn.Embedding(vocab, cfg["d_model"], padding_idx=PAD)
        self.pos = nn.Embedding(cfg["max_len"], cfg["d_model"])
        layer = nn.TransformerEncoderLayer(cfg["d_model"], cfg["n_head"], 4 * cfg["d_model"], cfg["dropout"],
                                           batch_first=True, norm_first=True)
        self.body = nn.TransformerEncoder(layer, cfg["n_layer"])
        self.norm = nn.LayerNorm(cfg["d_model"])
        self.head = nn.Linear(cfg["d_model"], vocab)

    def forward(self, ids: torch.Tensor) -> torch.Tensor:
        n = ids.shape[1]
        x = self.tok(ids) + self.pos(torch.arange(n, device=ids.device))[None]
        causal = torch.triu(torch.ones(n, n, dtype=torch.bool, device=ids.device), diagonal=1)
        x = self.body(x, mask=causal, src_key_padding_mask=ids == PAD)
        return self.head(self.norm(x))


def batches(seqs: list, weights: list, cfg: dict, device, shuffle: bool):
    if shuffle:                                   # draw with replacement, common chunks more often
        order = random.choices(range(len(seqs)), weights=weights, k=len(seqs))
    else:
        order = list(range(len(seqs)))
    for i in range(0, len(order), cfg["batch"]):
        chunk = [seqs[j] for j in order[i:i + cfg["batch"]]]
        n = max(len(s) for s in chunk)
        yield torch.tensor([s + [PAD] * (n - len(s)) for s in chunk], dtype=torch.long, device=device)


def loss_of(model, ids: torch.Tensor) -> torch.Tensor:
    logits = model(ids[:, :-1])
    return F.cross_entropy(logits.reshape(-1, logits.shape[-1]), ids[:, 1:].reshape(-1), ignore_index=PAD)


@torch.no_grad()
def sample(model, prefix: list, n: int, types: torch.Tensor, cfg: dict, device) -> list:
    """n sequences starting with ``prefix`` (BOS OK P W). The grammar is enforced: after the prefix come
    (object, x, y) triples; EOS is only allowed where an object could start, and not before the first cell."""
    ids = torch.tensor([prefix] * n, dtype=torch.long, device=device)
    done = torch.zeros(n, dtype=torch.bool, device=device)
    want = [T_OBJECT, T_X, T_Y]
    for step in range(cfg["max_len"] - len(prefix)):
        logits = model(ids)[:, -1, :] / cfg["temperature"]
        allowed = types == want[step % 3]
        if step % 3 == 0 and step > 0:
            allowed = allowed.clone()
            allowed[EOS] = True
        logits = logits.masked_fill(~allowed[None, :], -1e9)
        probs = F.softmax(logits, dim=-1)
        sorted_p, sorted_i = probs.sort(dim=-1, descending=True)        # nucleus (top-p) sampling
        keep = sorted_p.cumsum(-1) - sorted_p < cfg["top_p"]
        sorted_p = sorted_p * keep
        pick = torch.multinomial(sorted_p / sorted_p.sum(-1, keepdim=True), 1)
        nxt = sorted_i.gather(-1, pick).squeeze(-1)
        nxt = torch.where(done, torch.full_like(nxt, PAD), nxt)
        ids = torch.cat([ids, nxt[:, None]], dim=1)
        done |= nxt == EOS
        if bool(done.all()):
            break
    out = []
    for row, ok in zip(ids.tolist(), done.tolist()):
        if ok:                                    # sequences that never reached EOS are dropped
            out.append([t for t in row if t != PAD])
    return out


def main() -> None:
    cfg = CFG
    random.seed(cfg["seed"])
    torch.manual_seed(cfg["seed"])
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    data = json.load(open(find_input(), encoding="utf-8"))
    vocab, types = data["vocab"], torch.tensor(data["types"], device=device)
    train = [s for s in data["train"] if len(s) <= cfg["max_len"]]
    weights = [w for s, w in zip(data["train"], data["weights"]) if len(s) <= cfg["max_len"]]
    val = [s for s in data["val"] if len(s) <= cfg["max_len"]]
    print(f"device {device}; vocab {len(vocab)}; train {len(train)}; val {len(val)}")

    model = ChunkGPT(len(vocab), cfg).to(device)
    print("weights:", sum(p.numel() for p in model.parameters()))
    opt = torch.optim.AdamW(model.parameters(), lr=cfg["lr"], weight_decay=0.01)
    log, best, best_state, t0 = [], float("inf"), None, time.time()
    for epoch in range(cfg["epochs"]):
        model.train()
        tot = n = 0
        for ids in batches(train, weights, cfg, device, shuffle=True):
            loss = loss_of(model, ids)
            opt.zero_grad()
            loss.backward()
            nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            opt.step()
            tot, n = tot + loss.item(), n + 1
        model.eval()
        with torch.no_grad():
            v = [loss_of(model, ids).item() for ids in batches(val, [1.0] * len(val), cfg, device, shuffle=False)]
        val_loss = sum(v) / max(1, len(v))
        log.append({"epoch": epoch, "train_loss": round(tot / max(1, n), 4), "val_loss": round(val_loss, 4)})
        if val_loss < best:
            best, best_state = val_loss, {k: t.detach().clone() for k, t in model.state_dict().items()}
        if epoch % 5 == 0 or epoch == cfg["epochs"] - 1:
            print(log[-1], f"{time.time() - t0:.0f} s")
    model.load_state_dict(best_state)
    model.eval()
    print(f"best validation loss {best:.4f} (perplexity {math.exp(best):.2f} per token)")

    index = {w: i for i, w in enumerate(vocab)}
    known = {tuple(s) for s in data["train"]} | {tuple(s) for s in data["val"]}
    generated, stats = {}, {"sampled": 0, "finished": 0, "new": 0, "per_condition": {}}
    for presses in range(cfg["max_presses"] + 1):
        for width in range(1, 17):
            p_tok, w_tok = index.get(f"P{presses}"), index.get(f"W{width}")
            if p_tok is None or w_tok is None:
                continue
            seqs = sample(model, [BOS, index["OK"], p_tok, w_tok], cfg["samples_per_condition"], types, cfg, device)
            new = {tuple(s) for s in seqs} - known
            stats["sampled"] += cfg["samples_per_condition"]
            stats["finished"] += len(seqs)
            stats["per_condition"][f"P{presses} W{width}"] = {"finished": len(seqs), "distinct_new": len(new)}
            for s in new:
                generated[s] = generated.get(s, 0) + 1
    stats["new"] = len(generated)
    print({k: v for k, v in stats.items() if k != "per_condition"})

    out = "/kaggle/working" if os.path.isdir("/kaggle/working") else "."
    json.dump({"config": cfg, "vocab": vocab, "stats": stats, "log": log, "best_val_loss": best,
               "sequences": [list(s) for s in generated]},
              open(os.path.join(out, "generated_chunks.json"), "w", encoding="utf-8"))
    print("wrote", os.path.join(out, "generated_chunks.json"), "- download it and put it in data\\patterns\\v1\\kaggle\\")


if __name__ == "__main__":
    main()
