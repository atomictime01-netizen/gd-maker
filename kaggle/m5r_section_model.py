"""M5 redesign: a generative model of level sections. Runs on Kaggle; NOT on the dev PC (no PyTorch there).

What it does
1. Reads section_tokens.json (made by: scripts/export_section_tokens.py). One training example is one section
   of a rated level as a list of integers:

       BOS conditions  J? | (J n f)* JEND   (R n f n f n f n f | O.. n f n f)*  EOS

   The meaning of the integers lives in gdmaker/generate/section_tokens.py. This script only needs the words
   themselves, which it reads from the vocabulary in the file.
2. Trains a decoder-only transformer to continue such sequences, for a fixed number of minutes. Run R trains two
   models at once, one per GPU of Kaggle's "T4 x2": one on all training levels ("all"), one on a random half of
   them ("half", the file's train_half), to see whether more data still helps.
3. Saves each model's weights (model_<arm>.pt), so that other ways of sampling need no new training.
4. Takes validation sections whose jump list asks for at least one press, keeps their start (conditions and
   jump list) and lets each model write the layout, in three ways (CFG["modes"]):
     rules     T 0.8, with the grammar enforced at every word and the length rule (Grammar below). Decides.
     rules-t1  the same at T 1.0.
     raw       nothing enforced, T 1.0, as in run A.
5. Writes one section_samples_<arm>_<mode>.json per model and way of sampling, in run A's format, so that
   scripts/m5r_check_samples.py reads each one unchanged.

Run A (2026-11-26/27) asked: does the loss fall, are samples well-formed. Run R (2026-11-27) is the one bounded
retry the developer allowed after run A missed its bar; its stop rule is in docs/M5_REDESIGN.md section 18.
Budget: about 75 minutes of a T4 x2 session (60 minutes of training, both models at once, then sampling).
Started without a GPU, it does what NO_GPU below says.
"""
import glob
import json
import math
import os
import random
import re
import threading
import time
import traceback

if os.environ.get("M5R_NO_TORCH"):     # tests on the dev PC import the Grammar only (PyTorch is blocked there)
    torch = nn = F = None
else:
    import torch
    import torch.nn as nn
    import torch.nn.functional as F

CFG = dict(run="R", d_model=256, n_layer=6, n_head=8, dropout=0.1, tokens_per_batch=24000, lr=3e-4, warmup=200,
           train_minutes=60.0, train_minutes_one_gpu=45.0, max_epochs=200, patience=6, seed=0,
           arms=["all", "half"], top_p=0.95, sample_batch=48, sample_max_len=None,
           modes={"rules": dict(temperature=0.8, rules=True, prompts=192),
                  "rules-t1": dict(temperature=1.0, rules=True, prompts=96),
                  "raw": dict(temperature=1.0, rules=False, prompts=96)},
           eos_reach_blocks=2.0, close_after_blocks=10.0)
# Without a GPU the script does one of two things, chosen by NO_GPU. The result is labelled "<run>-<NO_GPU>".
#   "smoke": only proves that the script runs from start to end (a few batches, a few short samples per way of
#            sampling, both models). Says nothing about the model. This is the value kept in the repository.
#   "cpu":   a real but reduced run of the "all" model only (6 hours of training at about 800 tokens/s, 24
#            samples per way of sampling). Set it only in a copy pushed to a CPU kernel.
NO_GPU = "smoke"
NO_GPU_CFG = {"smoke": dict(train_batches=6, max_epochs=1, prompt_cap=4, sample_batch=4, sample_max_len=128),
              "cpu": dict(train_minutes=360.0, arms=["all"], prompt_cap=24, sample_batch=24)}
PAD, BOS, EOS = 0, 1, 2                        # fixed by section_tokens.SPECIAL
X_BASE = -120.0                                # section_tokens.X_BASE: steps to the right start here


# ----------------------------------------------------------------------------------------------- the grammar
class Grammar:
    """Which words may come next in the layout part of a section, so that every sample decodes
    (section_tokens.decode) and has the length of its section.

    Layout:  ( R n n n n  |  O<id> [A<deg>] [FX] [FY] [K<key>=<value>]* n n )*  EOS,   n = N<k> F<k>
    - a rectangle (R: step right, bottom, width, height) may not have a width or height of zero;
    - length rule (M5_REDESIGN §18): EOS is not allowed until the layout reaches the section's last
      ``eos_reach_blocks`` blocks; once an item starts more than ``close_after_blocks`` blocks past the end, only
      EOS is allowed; and near the word limit, only EOS is allowed between items.
    Pure Python on word strings, so that it is tested on the dev PC without PyTorch."""

    def __init__(self, vocab: list, eos_reach_blocks: float = 2.0, close_after_blocks: float = 10.0):
        def ids(pattern):
            return [i for i, w in enumerate(vocab) if re.fullmatch(pattern, w)]
        self.vocab = vocab
        self.sets = {
            "N": ids(r"N\d+"), "F": ids(r"F\d+"), "F+": [i for i in ids(r"F\d+") if vocab[i] != "F0"],
            "item": ids(r"R") + ids(r"O\d+"), "EOS": [EOS],
            "A": ids(r"A-?\d+"), "FX": ids(r"FX"), "FY": ids(r"FY"), "K": ids(r"K[^=]+=.*"),
        }
        self.kinds = {                          # kind of position -> allowed word ids
            "item": self.sets["item"], "item+eos": self.sets["item"] + [EOS], "eos": [EOS],
            "N": self.sets["N"], "F": self.sets["F"], "F+": self.sets["F+"],
            "mod0": self.sets["A"] + self.sets["FX"] + self.sets["FY"] + self.sets["K"] + self.sets["N"],
            "mod1": self.sets["FX"] + self.sets["FY"] + self.sets["K"] + self.sets["N"],
            "mod2": self.sets["FY"] + self.sets["K"] + self.sets["N"],
            "mod3": self.sets["K"] + self.sets["N"],
        }
        self.eos_reach, self.close_after = 30.0 * eos_reach_blocks, 30.0 * close_after_blocks

    def start(self, prefix_words: list) -> "Row":
        """The state after a prompt (conditions and jump list, ending with JEND)."""
        length = next(int(w[1:]) for w in prefix_words if re.fullmatch(r"L\d+", w))
        return Row(self, 30.0 * length)


class Row:
    """Where one sample stands in the grammar."""
    MOD_STAGE = {"A": 1, "FX": 2, "FY": 3, "K": 3}

    def __init__(self, g: Grammar, end: float):
        self.g, self.end = g, end
        self.x, self.reach = X_BASE, -1e9       # left edge of the last item; right edge reached so far
        self.item, self.nums, self.stage = None, [], 0     # current item: "R" | "O" | None; numbers read; modifiers
        self.half_n = None                      # the N of a number whose F is still to come
        self.ended_by = None                    # None | "model" | "far past the end" | "word limit"
        self._close = None                      # why only EOS is allowed now, if it is

    def _numbers_needed(self) -> int:
        return 4 if self.item == "R" else 2

    def kind(self, words_left: int) -> str:
        """The kind of word allowed next; ``words_left``: how many words the sample may still have, this one
        included. A rectangle needs 9 words and EOS one more, so items stop 12 words before the limit."""
        self._close = None
        if self.item is None:
            if self.x > self.end + self.g.close_after:
                self._close = "far past the end"
            elif words_left <= 12:
                self._close = "word limit"
            if self._close:
                return "eos"
            return "item+eos" if self.reach >= self.end - self.g.eos_reach else "item"
        if self.half_n is not None:             # the F of a number
            size = self.item == "R" and len(self.nums) >= 2      # width or height of a rectangle
            return "F+" if size and self.half_n == 0 else "F"
        if self.item == "O" and not self.nums and words_left > 5:    # modifiers, while there is room
            return "mod%d" % min(self.stage, 3)
        return "N"

    def push(self, word: str) -> None:
        if self.item is None:
            if word == "EOS":
                self.ended_by = self._close or "model"
                return
            self.item, self.nums, self.stage = ("R" if word == "R" else "O"), [], 0
            return
        if self.half_n is not None:
            self.nums.append(self.half_n * 30.0 + int(word[1:]) / 2.0)
            self.half_n = None
            if len(self.nums) == self._numbers_needed():
                self.x += self.nums[0]
                right = self.x + self.nums[2] if self.item == "R" else self.x + 15.0
                self.reach = max(self.reach, right)
                self.item = None
            return
        if word.startswith("N"):
            self.half_n = int(word[1:])
            return
        head = "A" if word.startswith("A") else "K" if word.startswith("K") else word
        self.stage = 4 if head == "K" else self.MOD_STAGE[head]


# ----------------------------------------------------------------------------------------------- the model
def find_input() -> str:
    hits = glob.glob("/kaggle/input/**/section_tokens.json", recursive=True) + glob.glob("section_tokens.json")
    if not hits:
        raise SystemExit("section_tokens.json not found: add the dataset to the notebook")
    return hits[0]


if torch is not None:
    class SectionGPT(nn.Module):
        def __init__(self, vocab: int, max_len: int, cfg: dict):
            super().__init__()
            self.tok = nn.Embedding(vocab, cfg["d_model"], padding_idx=PAD)
            self.pos = nn.Embedding(max_len, cfg["d_model"])
            layer = nn.TransformerEncoderLayer(cfg["d_model"], cfg["n_head"], 4 * cfg["d_model"], cfg["dropout"],
                                               batch_first=True, norm_first=True)
            self.body = nn.TransformerEncoder(layer, cfg["n_layer"], enable_nested_tensor=False)
            self.norm = nn.LayerNorm(cfg["d_model"])
            self.head = nn.Linear(cfg["d_model"], vocab)

        def forward(self, ids):
            n = ids.shape[1]
            x = self.tok(ids) + self.pos(torch.arange(n, device=ids.device))[None]
            causal = torch.triu(torch.ones(n, n, dtype=torch.bool, device=ids.device), diagonal=1)
            return self.head(self.norm(self.body(x, mask=causal)))


def batches(seqs: list, cfg: dict, device, rng):
    """Batches of sequences of similar length, each holding about `tokens_per_batch` tokens with padding.
    ``rng``: a random.Random to shuffle the batches with, or None for a fixed order."""
    order = sorted(range(len(seqs)), key=lambda i: len(seqs[i]))
    groups, cur, longest = [], [], 0
    for i in order:
        longest = max(longest, len(seqs[i]))
        if cur and longest * (len(cur) + 1) > cfg["tokens_per_batch"]:
            groups.append(cur)
            cur, longest = [], len(seqs[i])
        cur.append(i)
    if cur:
        groups.append(cur)
    if rng is not None:
        rng.shuffle(groups)
    for g in groups:
        n = max(len(seqs[i]) for i in g)
        yield torch.tensor([seqs[i] + [PAD] * (n - len(seqs[i])) for i in g], dtype=torch.long, device=device)


def loss_of(model, ids, amp: bool):
    with torch.autocast("cuda", enabled=amp):
        logits = model(ids[:, :-1])
    return F.cross_entropy(logits.float().reshape(-1, logits.shape[-1]), ids[:, 1:].reshape(-1), ignore_index=PAD)


def sample(model, prefixes: list, max_len: int, temperature: float, top_p: float, device, amp: bool,
           grammar: Grammar = None, masks: dict = None):
    """One continuation per prefix. All rows advance together: while a row is still inside its prefix the next
    word is taken from the prefix, afterwards it is drawn from the model (nucleus sampling). With ``grammar``,
    only the words the grammar allows can be drawn. Returns (rows of ids, how each row ended)."""
    n = len(prefixes)
    longest = max(len(p) for p in prefixes)
    forced = torch.tensor([p + [PAD] * (longest - len(p)) for p in prefixes], dtype=torch.long, device=device)
    plen = [len(p) for p in prefixes]
    plen_t = torch.tensor(plen, device=device)
    ids = forced[:, :1].clone()
    done = [False] * n
    rows = [grammar.start([grammar.vocab[t] for t in p]) for p in prefixes] if grammar else None
    for step in range(1, max_len):
        with torch.no_grad(), torch.autocast("cuda", enabled=amp):
            logits = model(ids)[:, -1, :].float() / temperature
        logits[:, PAD] = -1e9
        kinds = None
        if grammar:
            kinds = [rows[i].kind(max_len - step) if step >= plen[i] and not done[i] else None for i in range(n)]
            allow = torch.stack([masks[k] if k else masks["all"] for k in kinds])
            logits = logits.masked_fill(~allow, -1e9)
        probs = F.softmax(logits, dim=-1)
        sorted_p, sorted_i = probs.sort(dim=-1, descending=True)
        keep = sorted_p.cumsum(-1) - sorted_p < top_p
        sorted_p = sorted_p * keep
        nxt = sorted_i.gather(-1, torch.multinomial(sorted_p / sorted_p.sum(-1, keepdim=True), 1)).squeeze(-1)
        if step < longest:
            nxt = torch.where(step < plen_t, forced[:, step], nxt)
        nxt = torch.where(torch.tensor(done, device=device), torch.full_like(nxt, PAD), nxt)
        ids = torch.cat([ids, nxt[:, None]], dim=1)
        for i, t in enumerate(nxt.tolist()):
            if done[i] or step < plen[i]:
                continue
            if grammar:
                rows[i].push(grammar.vocab[t])
            if t == EOS:
                done[i] = True
        if all(done):
            break
    out = [[t for t in row if t != PAD] for row in ids.tolist()]
    if grammar:
        ends = [r.ended_by or "no end" for r in rows]
    else:
        ends = ["model" if r[-1] == EOS else "no end" for r in out]
    return out, ends


# ----------------------------------------------------------------------------------------------- one model
def run_arm(arm: str, model, device, cfg: dict, data: dict, out_dir: str, results: dict) -> None:
    """Train one model, save it, sample it every way, write its files. Errors are kept in ``results``."""
    tag = f"[{arm}]"
    try:
        if device.type == "cuda":
            torch.cuda.set_device(device)
        amp = device.type == "cuda"
        rng = random.Random(cfg["seed"])
        vocab, max_len = data["vocab"], int(data["max_words"])
        train = data["train"] if arm == "all" else [data["train"][i] for i in data["train_half"]]
        val = data["val"]
        print(tag, f"train {len(train)} sequences, {sum(len(s) for s in train)} tokens; val {len(val)}", flush=True)
        model.to(device)
        opt = torch.optim.AdamW(model.parameters(), lr=cfg["lr"], weight_decay=0.01)
        scaler = torch.cuda.amp.GradScaler(enabled=amp)
        log, best, best_state, since_best, step = [], float("inf"), None, 0, 0
        t0, seen = time.time(), 0
        for epoch in range(cfg["max_epochs"]):
            model.train()
            tot = n = 0
            for ids in batches(train, cfg, device, rng):
                step += 1
                for g in opt.param_groups:
                    g["lr"] = cfg["lr"] * min(1.0, step / cfg["warmup"])
                loss = loss_of(model, ids, amp)
                opt.zero_grad()
                scaler.scale(loss).backward()
                scaler.unscale_(opt)
                nn.utils.clip_grad_norm_(model.parameters(), 1.0)
                scaler.step(opt)
                scaler.update()
                tot, n, seen = tot + loss.item(), n + 1, seen + int((ids != PAD).sum())
                if n >= cfg.get("train_batches", 10 ** 9) or time.time() - t0 > cfg["train_minutes"] * 60:
                    break
            model.eval()
            with torch.no_grad():
                v = [loss_of(model, ids, amp).item() for ids in batches(val, cfg, device, None)]
            val_loss = sum(v) / max(1, len(v))
            log.append({"epoch": epoch, "train_loss": round(tot / max(1, n), 4), "val_loss": round(val_loss, 4),
                        "seconds": round(time.time() - t0)})
            print(tag, log[-1], flush=True)
            if val_loss < best:
                best, since_best = val_loss, 0
                best_state = {k: t.detach().clone() for k, t in model.state_dict().items()}
            else:
                since_best += 1
            if since_best >= cfg["patience"] or time.time() - t0 > cfg["train_minutes"] * 60:
                break
        train_seconds = time.time() - t0
        tokens_per_s = seen / max(1e-9, train_seconds)
        model.load_state_dict(best_state)
        model.eval()
        weights = sum(p.numel() for p in model.parameters())
        print(tag, f"best validation loss {best:.4f} (perplexity {math.exp(best):.2f} per token); "
                   f"{tokens_per_s:.0f} tokens/s over {train_seconds:.0f} s", flush=True)
        torch.save({"state_dict": {k: t.cpu() for k, t in best_state.items()}, "cfg": cfg, "vocab": vocab,
                    "max_len": max_len, "arm": arm, "best_val_loss": best},
                   os.path.join(out_dir, f"model_{arm}.pt"))

        # prompts: validation sections whose jump list asks for at least one press; keep up to and with JEND
        index = {w: i for i, w in enumerate(vocab)}
        jend, jump = index["JEND"], index["J"]
        with_rhythm = [s for s in val if jend in s and jump in s]
        random.Random(cfg["seed"]).shuffle(with_rhythm)
        grammar = Grammar(vocab, cfg["eos_reach_blocks"], cfg["close_after_blocks"])
        masks = {"all": torch.ones(len(vocab), dtype=torch.bool, device=device)}
        for kind, allowed in grammar.kinds.items():
            m = torch.zeros(len(vocab), dtype=torch.bool, device=device)
            m[allowed] = True
            masks[kind] = m
        sample_len = cfg["sample_max_len"] or max_len
        files = {}
        for mode, how in cfg["modes"].items():
            prompts = with_rhythm[:min(how["prompts"], cfg.get("prompt_cap", 10 ** 9))]
            prefixes = [s[:s.index(jend) + 1] for s in prompts]
            limit = max(sample_len, max(len(p) for p in prefixes) + 40)
            t1, rows, ends = time.time(), [], []
            for a in range(0, len(prefixes), cfg["sample_batch"]):   # small batches: attention memory grows with length squared
                r, e = sample(model, prefixes[a:a + cfg["sample_batch"]], limit, how["temperature"], cfg["top_p"],
                              device, amp, grammar if how["rules"] else None, masks)
                rows, ends = rows + r, ends + e
            samples = [{"prompt": i, "prefix_len": len(prefixes[i]), "ids": row, "ended_by": ends[i]}
                       for i, row in enumerate(rows)]
            ended = {k: ends.count(k) for k in sorted(set(ends))}
            print(tag, f"{mode}: {len(rows)} samples in {time.time() - t1:.0f} s; ended by {ended}", flush=True)
            name = f"section_samples_{arm}_{mode}.json"
            json.dump({"config": cfg, "arm": arm, "mode": mode, "sampling": how, "weights": weights, "log": log,
                       "best_val_loss": best, "tokens_per_s": tokens_per_s, "train_seconds": train_seconds,
                       "sample_seconds": time.time() - t1, "vocab": vocab, "prompts": prompts, "samples": samples},
                      open(os.path.join(out_dir, name), "w", encoding="utf-8"))
            files[mode] = name
        results[arm] = {"best_val_loss": best, "tokens_per_s": tokens_per_s, "train_seconds": train_seconds,
                        "epochs": len(log), "files": files}
    except Exception as e:          # noqa: BLE001 - keep the other model running; report at the end
        traceback.print_exc()
        results[arm] = {"error": f"{type(e).__name__}: {e}"}


def main() -> None:
    cfg = dict(CFG)
    n_gpu = torch.cuda.device_count() if torch.cuda.is_available() else 0
    if n_gpu == 0:
        cfg.update(NO_GPU_CFG[NO_GPU], run=f'{cfg["run"]}-{NO_GPU}')
        print(f"NO GPU: {NO_GPU} run,", NO_GPU_CFG[NO_GPU])
    elif n_gpu == 1:
        cfg["train_minutes"] = cfg["train_minutes_one_gpu"]
    print("GPUs:", n_gpu, [torch.cuda.get_device_name(i) for i in range(n_gpu)], "; config:", cfg, flush=True)
    data = json.load(open(find_input(), encoding="utf-8"))
    print("file info:", data.get("info"), flush=True)
    assert data["vocab"][PAD] == "PAD" and data["vocab"][BOS] == "BOS" and data["vocab"][EOS] == "EOS"
    out_dir = "/kaggle/working" if os.path.isdir("/kaggle/working") else "."
    models = {}
    for arm in cfg["arms"]:             # built one after the other on the CPU: the same start for both arms
        torch.manual_seed(cfg["seed"])
        models[arm] = SectionGPT(len(data["vocab"]), int(data["max_words"]), cfg)
    if n_gpu:
        torch.cuda.manual_seed_all(cfg["seed"])
    print("weights per model:", sum(p.numel() for p in models[cfg["arms"][0]].parameters()), flush=True)
    results = {}
    t0 = time.time()
    if n_gpu >= 2:                      # one model per GPU, at the same time
        threads = [threading.Thread(target=run_arm, args=(arm, models[arm], torch.device(f"cuda:{k}"), cfg, data,
                                                          out_dir, results)) for k, arm in enumerate(cfg["arms"])]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
    else:
        device = torch.device("cuda:0" if n_gpu else "cpu")
        for arm in cfg["arms"]:
            run_arm(arm, models[arm], device, cfg, data, out_dir, results)
    summary = {"run": cfg["run"], "gpus": n_gpu, "seconds": round(time.time() - t0), "arms": results,
               "file_info": data.get("info")}
    json.dump(summary, open(os.path.join(out_dir, "run_summary.json"), "w", encoding="utf-8"), indent=1)
    print("summary:", json.dumps(summary)[:2000], flush=True)
    if any("error" in r for r in results.values()):
        raise SystemExit("an arm failed; see above")


if __name__ == "__main__":
    main()
