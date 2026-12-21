"""Can a small model write cube sections in the structure words, better than counting word sequences does? (TASK-016;
docs/LEARNED_DESIGN_PLAN.md §22.) Local CPU, NumPy, one process, no network.

    .venv\\Scripts\\python.exe -I scripts\\cube_struct_lm_eval.py cohort        # who is trained on -> cohort_manifest.json
    ... tune                        # n-gram settings on dev (training creators held back), seconds
    ... pilot --name a --minutes 5 [--d 128 --layers 3 --drop 0.15 --no-walk]   # model settings, on dev only
    ... train --share 1.0           # also 0.5 and 0.25: same settings, same number of steps
    ... pick                        # sampling temperature / top_p, on dev headers
    ... freeze                      # settings and weights hashed BEFORE the first look at validation
    ... score                       # validation: negative log probability by band, shuffled context
    ... sample ; ... audit --minutes 60     # 36 sections an arm, then each rendered, searched and tapped (resumable)
    ... summary ; ... sheets        # -> .agent-workflow\\deliverables\\TASK-016\\

Weights and level-derived text stay in runs\\learned\\cube_struct_lm_v1\\ (git-ignored).
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
from collections import Counter
from pathlib import Path

os.environ.setdefault("OPENBLAS_NUM_THREADS", "4")          # faster here than all six (measured 2026-12-20)
import numpy as np  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import cube_struct_audit as A  # noqa: E402
import cube_struct_eval as E  # noqa: E402
from gdmaker.learned import cube_struct as CS  # noqa: E402
from gdmaker.learned import cube_struct_lm as M  # noqa: E402

RUN = ROOT / "runs" / "learned" / "cube_struct_lm_v1"
OUT = ROOT / ".agent-workflow" / "deliverables" / "TASK-016"
BANDS, CAP, PER_CREATOR, SEED = M.BANDS, 1100, 4, 20261220
SHARES = (0.25, 0.5, 1.0)
PER_CELL = 4                      # sections for each band and local difficulty: 3 x 3 x 4 = 36 an arm
TAP_WIDE_MS = 17 * 1000 / 240     # 17 ticks, 70.8 ms
ARMS = ("lm_100", "ngram", "strange_history", "lm_100_plain", "real")


def save_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=1), encoding="utf-8")


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def log(name: str, row: dict) -> None:
    RUN.mkdir(parents=True, exist_ok=True)
    with open(RUN / name, "a", encoding="utf-8") as f:
        f.write(json.dumps(row) + "\n")


# ---------------------------------------------------------------- cohort
def raw_rows() -> list[dict]:
    """One light row a section: words, split, creator and the stored presses a second (nothing else of the presses)."""
    words = {E.key(r): r for r in E.lines(A.DATA / "tokens.jsonl")}
    out = []
    for sec in A.load_index():
        w = words[E.key(sec)].get("tokens")
        out.append({"key": E.key(sec), "band": sec["band"], "split": sec["split"], "standard": sec["standard"],
                    "creator": sec["creator"], "n": len(w) if w else None, "words": w,
                    "rate": len(sec["presses"]) / max(0.1, float(sec["seconds"] or 0))})
    return out


def cohort(args) -> None:
    man = E.frozen()                                                         # TASK-015's files are untouched
    rows = raw_rows()
    by = {r["key"]: r for r in rows}
    dup = read_json(A.DATA / "duplicates.json")
    quarantined = {tuple(k) for k in dup["quarantined"]}
    cluster = {tuple(int(x) for x in k.split("/")): v for k, v in dup["cluster"].items()}
    s = M.split_rows(rows, quarantined, cluster, CAP)
    fit = [by[k] for k in s["fit"]]
    edges = [float(v) for v in np.quantile([r["rate"] for r in fit], [1 / 3, 2 / 3])]
    vocab = M.Vocab.build([r["words"] for r in fit])
    parts = {"fit": fit, "dev": [by[k] for k in s["dev"]], "val": [by[k] for k in s["val"]]}
    RUN.mkdir(parents=True, exist_ok=True)
    with open(RUN / "cohort.jsonl", "w", encoding="utf-8") as f:
        for part, rs in parts.items():
            for r in rs:
                f.write(json.dumps({"key": r["key"], "part": part, "band": r["band"], "level": M.bucket(r["rate"], edges),
                                    "creator": r["creator"], "words": r["words"]}) + "\n")
    save_json(RUN / "vocab.json", vocab.words)

    def count(rs):
        return {"all": len(rs), **{b: sum(r["band"] == b for r in rs) for b in BANDS}}

    def cells(rs):
        return {b: {v: sum(r["band"] == b and M.bucket(r["rate"], edges) == v for r in rs) for v in M.LEVELS} for b in BANDS}

    creators = {p: {r["creator"] for r in rs} for p, rs in parts.items()}
    epoch = M.epoch_rows(fit, np.random.default_rng(0), PER_CREATOR)
    unknown = [r for r in parts["val"] if r["words"] and any(w not in vocab.at for w in r["words"][M.HEADER:])]
    val_ok = [r for r in parts["val"] if r["words"]]
    out = {"schema": "gdmaker.cube_struct_lm_cohort/1", "written": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
           "cube_struct_sha256": E.sha(E.FROZEN["cube_struct.py"]), "cube_struct_unchanged_since_TASK_015": True,
           "representation": {"variant": man["chosen_variant"], "settings": man["settings"]},
           "supported": "cube, 1x, normal size, normal gravity (the 'standard' rows of TASK-015)",
           "standard_training_rows": count([r for r in rows if r["standard"] and r["split"] == "train"]),
           "left_out": [{"why": w, "band": b, "rows": n} for (w, b), n in sorted(s["dropped"].items())],
           "fit": {"rows": count(fit), "creators": len(creators["fit"]), "words": sum(r["n"] for r in fit), "cells": cells(fit)},
           "dev": {"rows": count(parts["dev"]), "creators": len(creators["dev"]), "words": sum(r["n"] for r in parts["dev"]),
                   "use": "training creators held back for settings, early stopping and sampling choices"},
           "val": {"rows": count(parts["val"]), "creators": len(creators["val"]), "cells": cells(parts["val"]),
                   "cannot_be_written": len(parts["val"]) - len(val_ok), f"over_{CAP}_words_kept": count([r for r in val_ok if r["n"] > CAP]),
                   "sections_with_an_unknown_word": len(unknown),
                   "unknown_words": sum(w not in vocab.at for r in val_ok for w in r["words"][M.HEADER:])},
           "shared_creators": {f"{a}_{b}": len(creators[a] & creators[b]) for a, b in (("fit", "dev"), ("fit", "val"), ("dev", "val"))},
           "quarantined_rows_used": len(quarantined & (set(s["fit"]) | set(s["dev"]))),
           "word_cap": CAP, "vocabulary": len(vocab), "vocabulary_rule": "words seen at least twice in fit; others are <unk>",
           "local_difficulty": {"measure": "stored required presses a second of the section", "edges": edges, "names": M.LEVELS,
                                "note": "a request given to the model as one of three classes; no press, time or route is an input"},
           "sampling": {"bands": "the same number of sections of each band in an epoch", "sections_per_creator_per_band_and_epoch": PER_CREATOR,
                        "sections_in_an_epoch": count(epoch)},
           "nested": {str(x): {"rows": count(M.nested(fit, x)), "words": sum(r["n"] for r in M.nested(fit, x))} for x in SHARES},
           "played_before_training": "TASK-015 replayed 182 of the training sections with their original presses (182 survive, "
                                     "4-tick taps included where the original allows them); the others are written and "
                                     "readable but untested"}
    tested = {E.key(r) for r in E.lines(E.STUDY)}
    out["fit"]["rows_replayed_in_TASK_015"] = sum(r["key"] in tested for r in fit)
    save_json(OUT / "cohort_manifest.json", out)
    print(json.dumps(out, indent=1))


def load(parts=("fit", "dev", "val")) -> tuple[M.Vocab, dict]:
    """Examples by part; a section that could not be written (words null) is left out here and counted in the summary."""
    vocab, out = M.Vocab(read_json(RUN / "vocab.json")), {p: [] for p in parts}
    with open(RUN / "cohort.jsonl", encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            if r["part"] in parts and r["words"]:
                out[r["part"]].append(M.Example(tuple(r["key"]), r["band"], r["level"], r["creator"], r["words"], vocab))
    return vocab, out


# ---------------------------------------------------------------- numbers
def nll(examples, per_word: list[np.ndarray]) -> dict:
    """Per group: mean negative log probability a word, perplexity, first guess right; with and without the words the
    vocabulary lacks. ``per_word``: (2 or 1, words) arrays as ``M.score`` gives."""
    out = {}
    for g in ("all", *BANDS):
        at = [i for i, e in enumerate(examples) if g in ("all", e.band)]
        lp = np.concatenate([per_word[i][0] for i in at])
        known = np.concatenate([examples[i].ids[M.HEADER:] != 0 for i in at])
        out[g] = {"sections": len(at), "words": len(lp), "nll": round(float(-lp.mean()), 4), "perplexity": round(float(np.exp(-lp.mean())), 3),
                  "unknown_words": int((~known).sum()), "nll_known_words": round(float(-lp[known].mean()), 4),
                  "nll_a_section": round(float(np.mean([-per_word[i][0].mean() for i in at])), 4)}
        if per_word[at[0]].shape[0] > 1:
            out[g]["accuracy"] = round(float(np.concatenate([per_word[i][1] for i in at]).mean()), 4)
    return out


def ngram_scores(ng: M.NGram, examples, first_guess: bool = False) -> list[np.ndarray]:
    out = []
    for e in examples:
        lp = np.log(ng.probs(e)[M.HEADER:])
        if first_guess:
            near = np.r_[0, e.feats[:-1, 3]]
            hit = [int(np.argmax(ng.next(e.ids[:i], e.cond, int(near[i])))) == e.ids[i] for i in range(M.HEADER, len(e.ids))]
            out.append(np.stack([lp, np.array(hit, float)]))
        else:
            out.append(lp[None])
    return out


def balanced(res: dict) -> float:
    return float(np.mean([res[b]["nll"] for b in BANDS]))


def tune(args) -> None:
    vocab, ex = load(("fit", "dev"))
    rows = []
    for order in (4, 8, 12, 16, 24):
        for disc in (0.75, 0.9, 0.98):
            for cw in (4, 9, 13) if order > 13 else (2, 4, 9) if order > 9 else (1, 2, 3):
                t = time.time()
                ng = M.NGram(order, disc, cw).fit(ex["fit"], len(vocab))
                r = nll(ex["dev"], ngram_scores(ng, ex["dev"]))
                rows.append({"order": order, "discount": disc, "cond_words": cw, "balanced": round(balanced(r), 4),
                             **{g: r[g]["nll"] for g in r}, "seconds": round(time.time() - t, 1)})
                print(rows[-1], flush=True)
    best = min(rows, key=lambda r: r["balanced"])
    save_json(RUN / "ngram_tune.json", {"on": "dev", "rows": rows, "best": {k: best[k] for k in ("order", "discount", "cond_words")}})
    print("best", best, E.memory())


# ---------------------------------------------------------------- training
def run_training(name: str, fit, dev, vocab, cfg: dict, steps: int, minutes: float, drop: float, lr: float, every: int,
                 decay: float) -> dict:
    """Trains, looks at dev every ``every`` steps and keeps the weights that were best there (mean of the three bands)."""
    p, rng, opt = M.init(cfg, SEED), np.random.default_rng(SEED), None
    opt = M.Adam(p, decay)
    best, keep, hist, t0, n, words, step, losses, low = math.inf, None, [], time.time(), sum(v.size for v in p.values()), 0, 0, [], 99.0
    while step < steps and time.time() - t0 < minutes * 60:
        for b in M.train_batches(fit, rng, PER_CREATOR):
            rate = lr * min(1.0, (step + 1) / 200) * (0.05 + 0.95 * 0.5 * (1 + math.cos(math.pi * min(1.0, step / steps))))
            loss, g = M.loss_and_grads(p, cfg, b, drop, rng)
            opt.step(p, g, rate)
            losses.append(loss)
            words += int(b["score"].sum())
            step += 1
            if step % every == 0 or step == steps:
                r = nll(dev, M.score(p, cfg, dev))
                mem = E.memory()
                low = min(low, mem["ram_free_gb"])
                row = {"step": step, "train": round(float(np.mean(losses)), 4), "dev": round(balanced(r), 4),
                       **{f"dev_{k}": r[k]["nll"] for k in r}, "words": words, "seconds": round(time.time() - t0), **mem}
                hist.append(row)
                losses = []
                print(name, row, flush=True)
                if row["dev"] < best:
                    best, keep = row["dev"], {k: v.copy() for k, v in p.items()}
            if step >= steps or time.time() - t0 >= minutes * 60:
                break
    info = {"name": name, "parameters": n, "steps": step, "words_read": words, "seconds": round(time.time() - t0), "best_dev": best,
            "best_step": min(hist, key=lambda h: h["dev"])["step"], "drop": drop, "lr": lr, "decay": decay, "seed": SEED,
            "fit_sections": len(fit), "lowest_free_ram_gb": low, "history": hist}
    M.save(RUN / f"{name}.npz", keep, cfg, vocab, {k: v for k, v in info.items() if k != "history"})
    return info


def pilot(args) -> None:
    vocab, ex = load(("fit", "dev"))
    cfg = M.config(len(vocab), args.d, args.layers, args.heads, 4 * args.d, not args.no_walk)
    info = run_training(f"pilot_{args.name}", ex["fit"], ex["dev"], vocab, cfg, args.steps, args.minutes, args.drop, args.lr, args.every,
                        args.decay)
    log("pilots.jsonl", {"config": cfg, **info})


CHOICE = RUN / "choice.json"              # {"config": {...}, "steps", "drop", "lr", "decay"}: written after the pilots


def train(args) -> None:
    c = read_json(CHOICE)
    vocab, ex = load(("fit", "dev"))
    fit = M.nested([{"band": e.band, "creator": e.creator, "key": e.key, "e": e} for e in ex["fit"]], args.share)
    info = run_training(f"lm_{round(args.share * 100)}", [r["e"] for r in fit], ex["dev"], vocab, c["config"], c["steps"], args.minutes,
                        c["drop"], c["lr"], c["every"], c["decay"])
    path = RUN / "train_log.json"
    have = read_json(path) if path.exists() else {}
    have[info["name"]] = info
    save_json(path, have)


def baseline(vocab, fit) -> M.NGram:
    return M.NGram(**read_json(RUN / "ngram_tune.json")["best"]).fit(fit, len(vocab))


# ---------------------------------------------------------------- freezing
FROZEN = OUT / "frozen_manifest.json"


def frozen_files() -> dict:
    return {"cube_struct.py": E.FROZEN["cube_struct.py"], "cube_struct_lm.py": ROOT / "gdmaker" / "learned" / "cube_struct_lm.py",
            "cohort.jsonl": RUN / "cohort.jsonl", "vocab.json": RUN / "vocab.json", "ngram_tune.json": RUN / "ngram_tune.json",
            "choice.json": CHOICE, "pick.json": RUN / "pick.json",
            **{f"lm_{round(x * 100)}.npz": RUN / f"lm_{round(x * 100)}.npz" for x in SHARES}}


def freeze(args) -> None:
    if FROZEN.exists() or (RUN / "val_scores.json").exists():
        raise SystemExit("frozen already, or validation was looked at")
    pick_ = read_json(RUN / "pick.json")
    save_json(FROZEN, {"schema": "gdmaker.cube_struct_lm_freeze/1", "written": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                       "sha256": {k: E.sha(p) for k, p in frozen_files().items()}, "sampling": pick_["chosen"],
                       "seeds": {"sections": SEED, "arms": ARMS}, "per_band_and_difficulty": PER_CELL,
                       "headers": "validation sections in the order of a hash of their identity, four for each band and local "
                                  "difficulty; only the 13 header words and the two classes are given"})
    print(FROZEN.read_text(encoding="utf-8"))


def frozen() -> dict:
    man = read_json(FROZEN)
    bad = [k for k, p in frozen_files().items() if E.sha(p) != man["sha256"][k]]
    if bad:
        raise SystemExit(f"changed since the freeze: {bad}")
    return man


# ---------------------------------------------------------------- validation scores and the shuffled context
def spliced(e, history: list[list[str]], vocab, cond: int | None = None, header: list[str] | None = None):
    """The second half of a section after another first half: (example, number of words of the second half)."""
    ph = M.phrases(vocab.decode(e.ids))
    tail = [w for q in ph[len(ph) // 2:] for w in q]
    head = header or vocab.decode(e.ids[:M.HEADER])
    n = M.Example(e.key, e.band, e.level, e.creator, head + [w for q in history for w in q] + tail, vocab)
    n.cond = e.cond if cond is None else cond
    return n, len(tail)


def context_arms(examples, vocab) -> dict:
    """The same target words (each section's second half) after different contexts. Partners are other validation
    sections of the same band, fixed by the seed."""
    rng, arms = np.random.default_rng(SEED), {k: [] for k in ("matched", "other_section", "own_out_of_order", "nothing",
                                                             "wrong_condition")}
    for e in examples:
        ph = M.phrases(vocab.decode(e.ids))
        first = ph[:len(ph) // 2]
        same = [o for o in examples if o.band == e.band and o.key[0] != e.key[0]]
        other = M.phrases(vocab.decode(same[int(rng.integers(len(same)))].ids))[:-1]
        other = (other * (1 + len(first) // max(1, len(other))))[:len(first)]
        far = [o for o in examples if o.cond // 3 != e.cond // 3 and o.cond % 3 != e.cond % 3]
        wrong = far[int(rng.integers(len(far)))]
        wrong_head = vocab.decode(wrong.ids[:M.HEADER])
        arms["matched"].append(spliced(e, first, vocab))
        arms["other_section"].append(spliced(e, other, vocab))
        arms["own_out_of_order"].append(spliced(e, [first[i] for i in rng.permutation(len(first))], vocab))
        arms["nothing"].append(spliced(e, [], vocab))
        arms["wrong_condition"].append(spliced(e, first, vocab, wrong.cond, wrong_head))
    return arms


def context_scores(p, cfg, examples, vocab) -> dict:
    out, per = {}, {}
    for name, pairs in context_arms(examples, vocab).items():
        s = M.score(p, cfg, [x for x, _ in pairs])
        tails = [v[0][-n:] for v, (_, n) in zip(s, pairs)]
        per[name] = np.array([t.mean() for t in tails])
        out[name] = {g: round(float(-np.concatenate([t for t, e in zip(tails, examples) if g in ("all", e.band)]).mean()), 4)
                     for g in ("all", *BANDS)}
    for name in per:
        if name != "matched":
            out[name]["sections_where_matched_is_better"] = round(float((per["matched"] > per[name]).mean()), 4)
            out[name]["difference_a_section_95"] = interval(per["matched"] - per[name], examples)
    return out


def interval(diff, examples, n: int = 2000) -> list[float]:
    """95% interval of the mean difference, resampling whole levels (sections of one level are alike)."""
    levels: dict = {}
    for d, e in zip(diff, examples):
        levels.setdefault(e.key[0], []).append(float(d))
    groups, rng = list(levels.values()), np.random.default_rng(0)
    sums, sizes = np.array([sum(g) for g in groups]), np.array([len(g) for g in groups])
    pick_ = rng.integers(0, len(groups), (n, len(groups)))
    m = sums[pick_].sum(1) / sizes[pick_].sum(1)
    return [round(float(v), 4) for v in np.quantile(m, [0.025, 0.975])]


def score(args) -> None:
    frozen()
    vocab, ex = load(("fit", "val"))
    val, t0 = ex["val"], time.time()
    res: dict = {"sections": len(val), "models": {}, "against_ngram_95": {}}
    got = {"ngram": ngram_scores(baseline(vocab, ex["fit"]), val, first_guess=True)}
    for x in SHARES:                            # the baseline is also counted on the same smaller sets
        name = f"lm_{round(x * 100)}"
        p, cfg, _v, _i = M.load(RUN / f"{name}.npz")
        got[name] = M.score(p, cfg, val)
        if x < 1:
            part = M.nested([{"band": e.band, "creator": e.creator, "key": e.key, "e": e} for e in ex["fit"]], x)
            got[f"ngram_{round(x * 100)}"] = ngram_scores(baseline(vocab, [r["e"] for r in part]), val)
    short = [i for i, e in enumerate(val) if len(e.ids) <= CAP]
    for name, s in got.items():
        res["models"][name] = nll(val, s)
        res["models"][name][f"all_up_to_{CAP}_words"] = nll([val[i] for i in short], [s[i] for i in short])["all"]
        if name.startswith("lm"):
            for g in ("all", *BANDS):
                at = [i for i, e in enumerate(val) if g in ("all", e.band)]
                d = np.array([(s[i][0] - got["ngram"][i][0]).mean() for i in at])
                res["against_ngram_95"].setdefault(name, {})[g] = {"mean_gain_a_section": round(float(d.mean()), 4), "interval": interval(d, [val[i] for i in at]),
                                                                   "sections_better": round(float((d > 0).mean()), 4)}
    p, cfg, _v, _i = M.load(RUN / "lm_100.npz")
    res["context"] = context_scores(p, cfg, val, vocab)
    res["context_targets"] = "the second half of every section, the same words in every arm"
    res["seconds"] = round(time.time() - t0)
    save_json(RUN / "val_scores.json", res)
    print(json.dumps(res, indent=1), E.memory())


# ---------------------------------------------------------------- sampling
def headers(examples, seed: str, per_cell: int) -> list:
    out = []
    for b in BANDS:
        for lv in M.LEVELS:
            rs = sorted((e for e in examples if e.band == b and e.level == lv), key=lambda e: M.rank(f"{seed}:{e.key[0]}:{e.key[1]}"))
            out += rs[:per_cell]
    return out


def generate(arm: str, heads, vocab, fit, temperature: float, top_p: float, seed: int) -> list[dict]:
    out = []
    if arm in ("lm_100", "lm_100_plain", "strange_history"):
        p, cfg, _v, _i = M.load(RUN / "lm_100.npz")
    elif arm == "ngram":
        ng = baseline(vocab, fit)
    by_band = {b: [vocab.decode(e.ids) for e in fit if e.band == b] for b in BANDS} if arm == "strange_history" else {}
    for i, e in enumerate(heads):
        head, t0 = vocab.decode(e.ids[:M.HEADER]), time.time()
        rng = np.random.default_rng([seed, i])
        if arm == "real":
            g = {"tokens": vocab.decode(e.ids), "ended": True, "given": M.HEADER, "sampled": len(e.ids) - M.HEADER, "supplied_by_code": 0}
        else:
            nxt = (M.ngram_writer(ng, vocab, e.cond) if arm == "ngram" else
                   M.strange_history_writer(p, cfg, vocab, e.cond, by_band[e.band], np.random.default_rng([seed, i, 7]))
                   if arm == "strange_history" else M.lm_writer(p, cfg, vocab, e.cond))
            g = M.write(nxt, head, vocab, rng, temperature, top_p, CAP)
        out.append({"arm": arm, "n": i, "band": e.band, "level": e.level, "header_of": e.key, "temperature": temperature, "top_p": top_p,
                    "write_seconds": round(time.time() - t0, 2), **g})
    return out


# ---------------------------------------------------------------- what a sentence is worth
def floor_under(rects, x: float, feet: float) -> float:
    """Length of the level floor at ``feet`` around x; tops within two units that touch are one floor."""
    if feet <= 2.0:
        return math.inf
    runs: list = []
    for a, c in sorted((r[0], r[2]) for r in rects if abs(r[3] - feet) <= 2.0):
        if runs and a <= runs[-1][1] + 1.0:
            runs[-1][1] = max(runs[-1][1], c)
        else:
            runs.append([a, c])
    return max((c - a for a, c in runs if a - 15.5 <= x <= c + 15.5), default=0.0)


def judge(row: dict, types, search_s: float | None = None) -> dict:
    """Rendered from its words alone, then one search (TASK-015's ``fresh_route``), then 4-tick taps. Every sentence gets
    a verdict; nothing is repaired or tried again."""
    from gdmaker.ir import taxonomy
    out: dict = {k: row[k] for k in ("arm", "n", "band", "level")}
    out.update(words=len(row["tokens"]), supplied_by_code=row["supplied_by_code"], valid=False, playable=False, active=False, taps=False)
    if not row["ended"]:
        return {**out, "failed": f"no END within {CAP} words"}
    try:
        sec = CS.render(row["tokens"], types, CS.CHOSEN)
    except (CS.TokenError, ValueError, KeyError, IndexError) as e:
        return {**out, "failed": f"unreadable: {type(e).__name__}: {e}"[:160]}
    if not sec["length"] > 0 or any(not all(map(math.isfinite, r)) for r in sec["rects"]):
        return {**out, "failed": "unreadable: no length"}
    sec["i"] = sec["id"] = 0
    out["valid"] = True
    near_end = [r for r in sec["rects"] if r[0] > sec["length"] + 60]
    cats = Counter(taxonomy.category(int(o[0])) for o in sec["objects"])
    ph = M.phrases(row["tokens"])
    kinds = Counter(q[0][2:] for q in ph if q[0].startswith("S:"))
    out["content"] = {"structures": len(ph) - 1, "solids": dict(kinds), "beds": sum("EVERY" in q for q in ph), "hazards": cats["hazard"],
                      "pads": cats["pad"], "orbs": cats["orb"],
                      "portals": sum(v for k, v in cats.items() if k.startswith("portal") or k in ("speed", "teleport")),
                      "objects": len(sec["objects"]), "checked_objects": sum(int(o[0]) in CS.VERIFIED_IDS for o in sec["objects"]),
                      "solids_past_the_end": len(near_end)}
    if search_s:
        E.SEARCH_S = search_s
    r = E.fresh_route(sec)
    out["search"], out["seconds"] = r["status"], r["seconds"]
    if r["status"] != "verified":
        return {**out, "failed": f"search: {r['status']}", "reached": round(r.get("max_x", 0) / sec["length"], 3)}
    run = r["run"]
    out.update(playable=True, exit_mode=run["end"]["mode"], windows_ms=r["windows_ms"], how=r["how"], presses=len(E.presses_of(r["inputs"])),
               acting=len(run["acts"]), pads_orbs_used=len(run["used"]),
               route=E.pack(r["inputs"]), ticks=len(r["inputs"]))
    feet = [y - 15.0 for y in run["y"]]
    stays = A.stands(run["x"], feet, sec["rects"])
    land = [floor_under(sec["rects"], s[0], s[2]) for s in stays[1:]]
    out["landing_blocks"] = [None if math.isinf(v) else round(v / 30, 2) for v in land]       # None: the ground
    tops = sorted({round(s[2]) for s in stays})
    out["floors"] = {"stays": len(stays), "heights": sum(i == 0 or b - tops[i - 1] > 2 for i, b in enumerate(tops)),
                     "span_blocks": round((max(tops) - min(tops)) / 30, 2) if tops else 0.0}
    ceiling = E.framing(sec, sec, run)
    out["ceiling_share"] = round(ceiling["columns"] / max(1, math.ceil(sec["length"] / 5)), 3)
    out["tightest_ms"] = min(r["windows_ms"]) if r["windows_ms"] else None
    out["active"] = bool(r["windows_ms"])                                   # a required press: something kills without it
    tap = E.acting_taps(run, r["inputs"])
    _s, built, eng = E.engine_for(sec)
    out["taps"] = tap is not None and E.same_exit(run, E.run(eng, built, tap, float(sec["length"])))
    return out


def good(r: dict) -> bool:
    """Plays, asks for a press, works with ordinary taps and stays a cube."""
    return bool(r["playable"] and r["active"] and r["taps"] and r["exit_mode"] == "cube")


SETTINGS = ((1.0, 1.0), (1.0, 0.95), (0.9, 0.95), (0.8, 0.95))


def pick(args) -> None:
    """Sampling settings from dev headers (18 each, other seed than the audit). Rule, fixed beforehand: most sections that
    play, ask for a press and work with taps; ties go to the less sharpened setting."""
    vocab, ex = load(("fit", "dev"))
    types, heads = E.load_types(), headers(ex["dev"], "pick", 2)
    have = {(r["t"], r["p"], r["n"]) for r in E.lines(RUN / "pick_rows.jsonl")}
    for t, tp in SETTINGS:
        if all((t, tp, i) in have for i in range(len(heads))):
            continue
        for row in generate("lm_100", heads, vocab, ex["fit"], t, tp, SEED + 1):
            if (t, tp, row["n"]) not in have:
                log("pick_rows.jsonl", {"t": t, "p": tp, **judge(row, types, 20.0)})
    rows, table = E.lines(RUN / "pick_rows.jsonl"), []
    for t, tp in SETTINGS:
        rs = [r for r in rows if (r["t"], r["p"]) == (t, tp)]
        table.append({"temperature": t, "top_p": tp, "n": len(rs), "valid": sum(r["valid"] for r in rs), "playable": sum(r["playable"] for r in rs),
                      "good": sum(good(r) for r in rs if r["playable"])})
        print(table[-1])
    best = max(table, key=lambda r: (r["good"], r["temperature"], r["top_p"]))
    save_json(RUN / "pick.json", {"on": "dev headers", "search_seconds": 20, "table": table,
                                  "chosen": {k: best[k] for k in ("temperature", "top_p")}})
    print("chosen", best)


def sample(args) -> None:
    man = frozen()
    vocab, ex = load(("fit", "val"))
    heads = headers([e for e in ex["val"] if len(e.ids) <= CAP], "audit", PER_CELL)
    path = RUN / "samples.jsonl"
    if path.exists():
        raise SystemExit("samples exist: they are drawn once")
    rows = []
    for arm in ARMS:
        t, tp = (1.0, 1.0) if arm in ("lm_100_plain", "real") else (man["sampling"]["temperature"], man["sampling"]["top_p"])
        t0 = time.time()
        rows += generate(arm, heads, vocab, ex["fit"], t, tp, SEED)
        print(arm, round(time.time() - t0, 1), "s", E.memory(), flush=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


def audit(args) -> None:
    frozen()
    types, t0 = E.load_types(), time.time()
    have = {(r["arm"], r["n"]) for r in E.lines(RUN / "audit.jsonl")}
    todo = [r for r in E.lines(RUN / "samples.jsonl") if (r["arm"], r["n"]) not in have]
    for k, row in enumerate(sorted(todo, key=lambda r: (r["n"], r["arm"]))):
        if time.time() - t0 > args.minutes * 60:
            print("stopped at the time given;", len(todo) - k, "left", E.memory())
            return
        log("audit.jsonl", judge(row, types))
    print("audit complete", E.memory())


def copies(args) -> None:
    """Nearest training section of every sample, by words and by TASK-015's picture windows (its near-copy rule)."""
    frozen()
    vocab, ex = load(("fit",))
    types = E.load_types()
    lib = M.Library([(e.key, vocab.decode(e.ids)) for e in ex["fit"]], vocab)
    fit = {e.key for e in ex["fit"]}
    pics = {E.key(r): A.windows(r) for r in A.load_index() if E.key(r) in fit}
    out = []
    for row in E.lines(RUN / "samples.jsonl"):
        got = {"arm": row["arm"], "n": row["n"], "band": row["band"], **lib.compare(row["tokens"])}
        try:
            sec = CS.render(row["tokens"], types, CS.CHOSEN) if row["ended"] else None
        except (CS.TokenError, ValueError, KeyError, IndexError):
            sec = None
        if sec is not None:
            phase = int(next(w for w in row["tokens"] if w.startswith("PHASE:"))[6:]) * CS.UNIT
            w = A.windows({**sec, "x0": phase})
            alike = {k: A.alike(w, v) for k, v in pics.items()}
            best = max(alike, key=lambda k: alike[k][0])
            got["picture"] = {"nearest": best, "same": round(alike[best][0], 4), "windows": sum(w.values()),
                              "near_copy_of": next((k for k, v in pics.items() if A.is_near_duplicate(w, v)), None)}
        out.append(got)
    save_json(RUN / "copies.json", out)
    for arm in ARMS:
        rs = [r for r in out if r["arm"] == arm]
        print(arm, "jaccard median/max", np.median([r["jaccard"] for r in rs]), max(r["jaccard"] for r in rs), "longest run",
              np.median([r["longest_run"] for r in rs]), max(r["longest_run"] for r in rs), "near copies",
              sum(bool(r.get("picture", {}).get("near_copy_of")) for r in rs))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=("cohort", "tune", "pilot", "train", "pick", "freeze", "score", "sample", "audit", "copies"))
    ap.add_argument("--minutes", type=float, default=60.0)
    ap.add_argument("--share", type=float, default=1.0)
    ap.add_argument("--name", default="a")
    ap.add_argument("--d", type=int, default=128)
    ap.add_argument("--layers", type=int, default=3)
    ap.add_argument("--heads", type=int, default=4)
    ap.add_argument("--drop", type=float, default=0.15)
    ap.add_argument("--decay", type=float, default=0.02)
    ap.add_argument("--lr", type=float, default=1.5e-3)
    ap.add_argument("--steps", type=int, default=1500)
    ap.add_argument("--every", type=int, default=100)
    ap.add_argument("--no-walk", action="store_true")
    args = ap.parse_args()
    globals()[args.command](args)
