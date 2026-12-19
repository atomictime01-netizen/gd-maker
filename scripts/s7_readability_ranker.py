"""Train, freeze and use the readability ranker (TASK-012, parts C and D; docs/LEARNED_DESIGN_PLAN.md §18).

    python -I scripts\\s7_readability_ranker.py train --data <folder of s7_readability_data.py> --out <new folder>
    python -I scripts\\s7_readability_ranker.py eval-pairs --weights <frozen_ranker> --pairs <jsonl> --out <json>
    python -I scripts\\s7_readability_ranker.py score-cases --weights <frozen_ranker> --cases <json> --out <json>

A ranker gives a layout one number; of two layouts of the same section the higher one should read as clearer. It is
trained on pairs (Bradley-Terry: the chance that a beats b is sigmoid(score a - score b)). Pure NumPy, one thread.

``train``: the scaler sees only train rows, the model is chosen only on val, internal_test and held_out_family are
scored once after that. Everything is then frozen: SHA-256 of weights, scaler, config and of the three source files.

``eval-pairs`` reads one pair a line: pair_id, category, mode, speed, preferred ("a", "b" or null), label_kind, a, b
(layouts: rects, objects, spawn_y, length), trace_xy_a, trace_xy_b (or null; level units, floor at y = 0), notes.
``score-cases`` reads unlabeled cases (``gdmaker.readability_cases/1``) and writes the raw score of every case.
Both check the frozen files first, use all three scorers (the ranker and the two fixed rules) and never overwrite.
"""
from __future__ import annotations

import os
for _v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(_v, "1")

import argparse  # noqa: E402
import gzip  # noqa: E402
import hashlib  # noqa: E402
import io  # noqa: E402
import json  # noqa: E402
import sys  # noqa: E402
import zipfile  # noqa: E402
from collections import defaultdict  # noqa: E402
from pathlib import Path  # noqa: E402

import numpy as np  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from gdmaker.learned import readability as R  # noqa: E402

SCORERS = ("ranker", "rule_single_continuity", "rule_composite_v1")
CODE = ("gdmaker/learned/readability.py", "scripts/s7_readability_data.py", "scripts/s7_readability_ranker.py")
TIE = 1e-9
LINEAR_L2 = (1e-4, 1e-3, 1e-2, 1e-1)
MLP_GRID = [(h, l2) for h in (16, 32) for l2 in (1e-3, 1e-2, 1e-1)]
MLP_STEPS, MLP_RATE = 600, 0.02


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def code_sha(rel: str) -> str:
    """Line endings do not count: git may change them on checkout."""
    return hashlib.sha256((ROOT / rel).read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def write_json(path: Path, value) -> None:
    path.write_text(json.dumps(value, indent=1) + "\n", encoding="utf-8")


def write_npz(path: Path, arrays: dict) -> None:
    """An .npz whose bytes depend on the arrays only (no time stamps)."""
    with zipfile.ZipFile(path, "w", zipfile.ZIP_STORED) as z:
        for name in sorted(arrays):
            buf = io.BytesIO()
            np.lib.format.write_array(buf, np.asarray(arrays[name]), allow_pickle=False)
            z.writestr(zipfile.ZipInfo(name + ".npy", (1980, 1, 1, 0, 0, 0)), buf.getvalue())


# ---------------------------------------------------------------- training
def pair_arrays(d: dict, split: str, key: str = "x"):
    """(rows of the preferred side, rows of the other side, the pairs) of one split."""
    ps = [p for p in d["pairs"] if p["split"] == split]
    X = np.array([r[key] for r in d["rows"]], float)
    good = [p[p["preferred"]] for p in ps]
    bad = [p["b" if p["preferred"] == "a" else "a"] for p in ps]
    return X[good], X[bad], ps


def balance(ps: list) -> np.ndarray:
    """Every category of every mode counts the same; the mean weight is 1."""
    keys = [(p["category"], p["mode"]) for p in ps]
    n = defaultdict(int)
    for k in keys:
        n[k] += 1
    w = np.array([1.0 / n[k] for k in keys])
    return w * len(w) / w.sum()


def log_loss(margin: np.ndarray, w: np.ndarray) -> float:
    return float((w * np.logaddexp(0.0, -margin)).sum() / w.sum())


def fit_linear(D: np.ndarray, w: np.ndarray, l2: float) -> dict:
    """Newton's method on the convex loss; the bias cancels in every difference and stays 0."""
    k = D.shape[1]
    v, w = np.zeros(k), w / w.sum()
    for _ in range(50):
        p = 1.0 / (1.0 + np.exp(np.clip(D @ v, -60, 60)))
        g = -(D * (w * p)[:, None]).sum(0) + l2 * v
        H = (D * (w * p * (1 - p))[:, None]).T @ D + l2 * np.eye(k)
        step = np.linalg.solve(H, g)
        step *= min(1.0, 5.0 / max(1e-12, float(np.abs(step).max())))
        v = v - step
        if np.abs(step).max() < 1e-9:
            break
    return {"w": v, "b": np.zeros(())}


def fit_mlp(Za: np.ndarray, Zb: np.ndarray, w: np.ndarray, hidden: int, l2: float, seed: int) -> dict:
    """One tanh layer, full-batch Adam with a fixed number of steps."""
    rng = np.random.default_rng([seed, hidden])
    P = {"W": rng.normal(0, 1 / np.sqrt(Za.shape[1]), (Za.shape[1], hidden)), "b": np.zeros(hidden),
         "v": rng.normal(0, 1 / np.sqrt(hidden), hidden)}
    m1, m2 = ({k: np.zeros_like(a) for k, a in P.items()} for _ in range(2))
    w = w / w.sum()
    for t in range(1, MLP_STEPS + 1):
        ha, hb = np.tanh(Za @ P["W"] + P["b"]), np.tanh(Zb @ P["W"] + P["b"])
        c = -w / (1.0 + np.exp(np.clip((ha - hb) @ P["v"], -60, 60)))
        da, db = c[:, None] * (1 - ha ** 2) * P["v"], c[:, None] * (1 - hb ** 2) * P["v"]
        G = {"W": Za.T @ da - Zb.T @ db + l2 * P["W"], "b": da.sum(0) - db.sum(0), "v": (ha - hb).T @ c + l2 * P["v"]}
        rate = MLP_RATE * (1 - t / (MLP_STEPS + 1))
        for k in P:
            m1[k] = .9 * m1[k] + .1 * G[k]
            m2[k] = .999 * m2[k] + .001 * G[k] ** 2
            P[k] = P[k] - rate * (m1[k] / (1 - .9 ** t)) / (np.sqrt(m2[k] / (1 - .999 ** t)) + 1e-8)
    return P


def train_model(d: dict, seed: int) -> tuple[dict, dict, dict]:
    """(weights, scaler, choice). Both forms of every train pair are used: with and without the player's route."""
    two = [[pair_arrays(d, s, key) for key in ("x", "x_no_route")] for s in ("train", "val")]
    (A, B, ps), (Va, Vb, vs) = [(np.vstack([p[0] for p in q]), np.vstack([p[1] for p in q]), q[0][2] + q[1][2])
                                for q in two]
    rows = np.array([r[key] for r in d["rows"] if r["split"] == "train" for key in ("x", "x_no_route")], float)
    std = rows.std(0)
    scaler = {"mean": rows.mean(0), "std": np.where(std < 1e-6, 1.0, std)}

    def z(x):
        return np.clip((x - scaler["mean"]) / scaler["std"], -5, 5)

    w, vw = balance(ps), balance(vs)
    tried = []
    for kind, args in [("linear_bt", (l2,)) for l2 in LINEAR_L2] + [("mlp_bt", a) for a in MLP_GRID]:
        wt = fit_linear(z(A) - z(B), w, *args) if kind == "linear_bt" else fit_mlp(z(A), z(B), w, *args, seed)
        m = R.rank_scores(wt, scaler, Va) - R.rank_scores(wt, scaler, Vb)
        tried.append({"kind": kind, "l2": args[-1], "hidden": args[0] if kind == "mlp_bt" else None,
                      "val_log_loss": log_loss(m, vw), "val_accuracy": float((m > TIE).mean()), "weights": wt})
    best = min(tried, key=lambda t: t["val_log_loss"])
    choice = {"rule": "lowest val log loss (categories and modes weighted equally)",
              "chosen": {k: v for k, v in best.items() if k != "weights"},
              "tried": [{k: v for k, v in t.items() if k != "weights"} for t in tried]}
    return best["weights"], scaler, choice


# ---------------------------------------------------------------- measuring
def all_scores(X: np.ndarray, frozen: dict) -> dict:
    return {"ranker": R.rank_scores(frozen["weights"], frozen["scaler"], X), **{k: f(X) for k, f in R.RULES.items()}}


def summary(margins: np.ndarray, sources=None) -> dict:
    """Accuracy with a tie counted as wrong, tie rate, mean margin; 95% interval by drawing whole sources again."""
    if not len(margins):
        return {"pairs": 0}
    right = margins > TIE
    out = {"pairs": len(margins), "accuracy": float(right.mean()), "tie_rate": float((np.abs(margins) <= TIE).mean()),
           "mean_margin": float(margins.mean())}
    if sources is not None:
        groups = defaultdict(list)
        for r, s in zip(right, sources):
            groups[s].append(r)
        n = np.array([[sum(g), len(g)] for g in groups.values()], float)
        rng = np.random.default_rng(0)
        draws = [n[rng.integers(len(n), size=len(n))].sum(0) for _ in range(1000)]
        out["accuracy_95"] = [float(q) for q in np.percentile([a / b for a, b in draws], [2.5, 97.5])]
    return out


def report_split(d: dict, split: str, frozen: dict) -> dict:
    out = {}
    for form, key in (("with_route", "x"), ("without_route", "x_no_route")):
        A, B, ps = pair_arrays(d, split, key)
        sa, sb = all_scores(A, frozen), all_scores(B, frozen)
        src = np.array([p["source_id"] for p in ps])
        res = {}
        for s in SCORERS:
            m = sa[s] - sb[s]

            def part(test):
                k = np.array([test(p) for p in ps], bool)
                return summary(m[k])

            res[s] = {"all": summary(m, src), "by_mode": {v: part(lambda p: p["mode"] == v) for v in ("cube", "ship")},
                      "by_category": {c: part(lambda p: p["category"] == c) for c in sorted({p["category"] for p in ps})},
                      "by_damage": {c: part(lambda p: p["what"] == c) for c in sorted({p["what"] for p in ps})}}
        out[form] = res
    return out


def summary_md(rep: dict) -> str:
    L = ["# Readability ranker against two fixed rules", "",
         "Labels are synthetic proxies: the script that damaged a layout says the undamaged one is clearer. "
         "No player judged these pairs, so the numbers show agreement with that script, not with players.", "",
         f"Chosen on val: `{rep['choice']['chosen']['kind']}`, L2 {rep['choice']['chosen']['l2']}, "
         f"hidden {rep['choice']['chosen']['hidden']}. A tie counts as wrong.", ""]
    for split in ("internal_test", "held_out_family"):
        for form in ("with_route", "without_route"):
            r = rep["splits"][split][form]
            if not r["ranker"]["all"]["pairs"]:
                continue
            L += [f"## {split}, {form.replace('_', ' ')}", "", "| | pairs | " + " | ".join(SCORERS) + " |",
                  "|---|---:|" + "---:|" * len(SCORERS)]

            def row(name, get):
                cells = [get(r[s]) for s in SCORERS]
                if cells[0]["pairs"]:
                    L.append(f"| {name} | {cells[0]['pairs']} | " + " | ".join(f"{c['accuracy']:.3f}" for c in cells) + " |")

            row("all", lambda q: q["all"])
            L.append("| 95% interval | | " + " | ".join("{:.3f} to {:.3f}".format(*r[s]["all"]["accuracy_95"])
                                                        for s in SCORERS) + " |")
            L.append("| tie rate | | " + " | ".join(f"{r[s]['all']['tie_rate']:.3f}" for s in SCORERS) + " |")
            L.append("| mean margin (own scale) | | " + " | ".join(f"{r[s]['all']['mean_margin']:.3f}" for s in SCORERS) + " |")
            for v in ("cube", "ship"):
                row(v, lambda q: q["by_mode"][v])
            for c in r["ranker"]["by_category"]:
                row(c, lambda q: q["by_category"][c])
            L.append("")
    return "\n".join(L)


# ---------------------------------------------------------------- the frozen folder
FROZEN = ("weights.npz", "scaler.npz", "model_config.json")


def load_frozen(folder: Path, check_code: bool = True) -> dict:
    """Weights and scaler after every check; SystemExit says what does not match."""
    folder = Path(folder)
    man = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    if set(man["files_sha256"]) != set(FROZEN):
        raise SystemExit(f"manifest.json must name exactly {', '.join(FROZEN)}")
    for name, want in man["files_sha256"].items():
        if sha(folder / name) != want:
            raise SystemExit(f"{folder / name} is not the frozen file (SHA-256 differs from manifest.json)")
    if man["feature_schema_version"] != R.FEATURE_SCHEMA_VERSION or man["feature_names"] != list(R.FEATURE_NAMES):
        raise SystemExit(f"the ranker was made for {man['feature_schema_version']}, the code has {R.FEATURE_SCHEMA_VERSION}")
    if check_code and code_sha(CODE[0]) != man["code_sha256"][CODE[0]]:
        raise SystemExit(f"{CODE[0]} changed since the freeze: its numbers may mean something else to the ranker")
    out = {"manifest": man, "manifest_sha256": sha(folder / "manifest.json")}
    for name in ("weights", "scaler"):
        with np.load(folder / f"{name}.npz", allow_pickle=False) as f:
            out[name] = {k: f[k] for k in f.files}
    return out


def cmd_train(a) -> int:
    if a.out.exists():
        raise SystemExit(f"{a.out} exists; a frozen ranker is never overwritten")
    raw = (a.data / "pairs.json.gz").read_bytes()
    man = json.loads((a.data / "dataset_manifest.json").read_text(encoding="utf-8"))
    if hashlib.sha256(raw).hexdigest() != man["data_sha256"]:
        raise SystemExit("pairs.json.gz is not the file of dataset_manifest.json")
    # training needs the numbers only: every drawn layout is dropped as it is read (about half of the memory)
    d = json.loads(gzip.decompress(raw), object_hook=lambda o: {k: v for k, v in o.items() if k != "case"})
    if d["feature_schema_version"] != R.FEATURE_SCHEMA_VERSION or d["feature_names"] != list(R.FEATURE_NAMES):
        raise SystemExit("the data was measured with another feature schema: build it again")
    if any(man["source_overlap"].values()):
        raise SystemExit("sources overlap between splits")
    weights, scaler, choice = train_model(d, a.seed)
    frozen = {"weights": weights, "scaler": scaler}
    splits = {s: report_split(d, s, frozen) for s in ("val", "internal_test", "held_out_family")}
    a.out.mkdir(parents=True)
    write_npz(a.out / "weights.npz", weights)
    write_npz(a.out / "scaler.npz", scaler)
    write_json(a.out / "model_config.json", {
        "kind": choice["chosen"]["kind"], "l2": choice["chosen"]["l2"], "hidden": choice["chosen"]["hidden"],
        "seed": a.seed, "mlp_steps": MLP_STEPS, "mlp_rate": MLP_RATE, "input_clip": 5.0,
        "feature_schema_version": R.FEATURE_SCHEMA_VERSION, "feature_names": list(R.FEATURE_NAMES)})
    write_json(a.out / "manifest.json", {
        "schema": "gdmaker.readability_ranker/1", "files_sha256": {f: sha(a.out / f) for f in FROZEN},
        "code_sha256": {c: code_sha(c) for c in CODE}, "data_sha256": man["data_sha256"], "data_seed": d["seed"],
        "seed": a.seed, "feature_schema_version": R.FEATURE_SCHEMA_VERSION, "feature_names": list(R.FEATURE_NAMES),
        "label_kind": d["label_kind"], "sources": man["sources"], "pairs": man["pairs"],
        "source_overlap": man["source_overlap"], "choice": choice,
        "accuracy": {s: {f: {k: splits[s][f][k]["all"] for k in SCORERS} for f in splits[s]} for s in splits},
        "frozen": "never trained again after this; blind or outside pairs are only scored"})
    rep = {"schema": "gdmaker.readability_report/1", "weights_sha256": sha(a.out / "weights.npz"),
           "label_kind": d["label_kind"], "choice": choice, "splits": splits}
    if choice["chosen"]["kind"] == "linear_bt":
        rep["linear_weights_per_std"] = dict(sorted(zip(R.FEATURE_NAMES, weights["w"].tolist()), key=lambda t: -abs(t[1])))
    if a.report:
        a.report.mkdir(parents=True, exist_ok=True)
        write_json(a.report / "ranker_vs_rules_report.json", rep)
        (a.report / "ranker_vs_rules_summary.md").write_text(summary_md(rep), encoding="utf-8")
    print(summary_md(rep))
    return 0


# ---------------------------------------------------------------- pairs and cases from outside
PAIR_KEYS = ("pair_id", "category", "mode", "speed", "preferred", "label_kind", "a", "b")


def read_pairs(path: Path) -> list:
    out, seen = [], set()
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        p = json.loads(line)
        missing = [k for k in PAIR_KEYS if k not in p]
        if missing:
            raise SystemExit(f"{path.name} line {n}: missing {missing}")
        if p["preferred"] not in ("a", "b", None) or p["mode"] not in ("cube", "ship"):
            raise SystemExit(f"{path.name} line {n}: preferred must be a, b or null and mode cube or ship")
        if p["pair_id"] in seen:
            raise SystemExit(f"{path.name} line {n}: pair_id {p['pair_id']} appears twice")
        seen.add(p["pair_id"])
        out.append(p)
    return out


def eval_pairs(pairs: list, frozen: dict) -> dict:
    X = {s: np.array([R.vector(R.case_from_layout(p[s], p["mode"], p["speed"], p.get(f"trace_xy_{s}"), p["pair_id"]))
                      for p in pairs]).reshape(-1, len(R.FEATURE_NAMES)) for s in "ab"}
    sa, sb = all_scores(X["a"], frozen), all_scores(X["b"], frozen)
    rows, margins = [], {s: [] for s in SCORERS}
    for i, p in enumerate(pairs):
        row = {k: p[k] for k in ("pair_id", "category", "mode", "label_kind", "preferred")}
        for s in SCORERS:
            m = float(sa[s][i] - sb[s][i])
            row[s] = {"a": float(sa[s][i]), "b": float(sb[s][i]), "choice": "tie" if abs(m) <= TIE else "a" if m > 0 else "b"}
            margins[s].append(m if p["preferred"] == "a" else -m)
        rows.append(row)
    known = np.array([p["preferred"] is not None for p in pairs], bool)

    def over(test):
        k = known & np.array([test(p) for p in pairs], bool)
        return {s: summary(np.array(margins[s])[k]) for s in SCORERS}

    return {"all": over(lambda p: True), "by_mode": {v: over(lambda p: p["mode"] == v) for v in ("cube", "ship")},
            "by_category": {c: over(lambda p: p["category"] == c) for c in sorted({p["category"] for p in pairs})},
            "by_label_kind": {c: over(lambda p: p["label_kind"] == c) for c in sorted({p["label_kind"] for p in pairs})},
            "unlabeled": int((~known).sum()), "pairs": rows}


def score_cases(doc: dict, frozen: dict) -> list:
    if doc.get("schema") != R.CASES_SCHEMA:
        raise SystemExit(f"expected schema {R.CASES_SCHEMA}, got {doc.get('schema')}")
    ids = [c.get("id") for c in doc["cases"]]
    if None in ids or len(set(ids)) != len(ids):
        raise SystemExit("every case needs an id of its own")
    X = np.array([R.vector(c) for c in doc["cases"]]).reshape(-1, len(R.FEATURE_NAMES))
    s = all_scores(X, frozen)
    return [{"id": i, "scores": {k: float(s[k][n]) for k in SCORERS}, "features": dict(zip(R.FEATURE_NAMES, X[n].tolist()))}
            for n, i in enumerate(ids)]


def cmd_outside(a) -> int:
    if a.out.exists():
        raise SystemExit(f"{a.out} exists; nothing is overwritten")
    frozen = load_frozen(a.weights)
    src = a.pairs if a.cmd == "eval-pairs" else a.cases
    head = {"weights_sha256": frozen["manifest"]["files_sha256"]["weights.npz"],
            "manifest_sha256": frozen["manifest_sha256"], "input": src.name, "input_sha256": sha(src),
            "feature_schema_version": R.FEATURE_SCHEMA_VERSION, "scorers": list(SCORERS),
            "note": "higher = clearer; compare only layouts of the same section; a tie counts as wrong"}
    if a.cmd == "eval-pairs":
        res = {"schema": "gdmaker.readability_eval/1", **head, **eval_pairs(read_pairs(src), frozen)}
        print(json.dumps(res["all"]))
    else:
        res = {"schema": "gdmaker.readability_scores/1", **head,
               "cases": score_cases(json.loads(src.read_text(encoding="utf-8")), frozen)}
        print(f"{len(res['cases'])} cases scored")
    a.out.parent.mkdir(parents=True, exist_ok=True)
    write_json(a.out, res)
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("train")
    t.add_argument("--data", type=Path, required=True)
    t.add_argument("--out", type=Path, required=True)
    t.add_argument("--report", type=Path, help="folder for ranker_vs_rules_report.json and ranker_vs_rules_summary.md")
    t.add_argument("--seed", type=int, default=0)
    for name, flag in (("eval-pairs", "--pairs"), ("score-cases", "--cases")):
        p = sub.add_parser(name)
        p.add_argument("--weights", type=Path, required=True)
        p.add_argument(flag, type=Path, required=True)
        p.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    return cmd_train(a) if a.cmd == "train" else cmd_outside(a)


if __name__ == "__main__":
    raise SystemExit(main())
