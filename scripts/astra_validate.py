"""Score typed object predictions on the same held-out masks for each checkpoint."""
import argparse
import importlib.util
import json
import os
from pathlib import Path

import numpy as np

from gdmaker.learned import contract_v2 as C
from gdmaker.learned.music_v2 import models


def trainer():
    os.environ["PATHGRID_NO_TORCH"] = "1"
    path = Path(__file__).resolve().parents[1] / "kaggle" / "train_pathgrid_v1.py"
    spec = importlib.util.spec_from_file_location("array_loader", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def evaluate(folder, data, limit):
    loader = trainer()
    store = loader.load_split(str(data), "val")
    _, net = models(folder)
    cfg = json.loads((folder / "model_config.json").read_text())
    # a checkpoint's own config also records how it was trained ("training"); that is not part of the data contract
    contract = lambda c: {k: v for k, v in c.items() if k != "training"}
    if contract(cfg) != contract(json.loads((data / "model_config.json").read_text())):
        raise ValueError("model and dataset configurations differ")
    counts = dict(hits=0, actual=0, predicted=0, solid_intersection=0, solid_union=0)
    rng = np.random.default_rng(1)
    ids = np.random.default_rng(42).permutation(len(store["cond"]))[:limit]
    for i in ids:
        cond = dict(zip(C.COND_FIELDS, store["cond"][i].tolist()))
        s = loader.stage2_sample(store, i, rng, cfg["stage2"]["n_type"], False)
        x = net.inputs(*(s[k][None] for k in ("solid_in", "pin_in", "hitbox", "ground", "act")))
        logits = net.forward(x, net.cond_vector(cond)[None])
        mask = s["masked"]
        solid, pin = s["tgt"][:2, mask]
        p = logits["pin"][0].argmax(0)[mask]
        b = logits["solid"][0].argmax(0)[mask]
        counts["hits"] += int(((pin > 0) & (pin == p)).sum())
        counts["actual"] += int((pin > 0).sum())
        counts["predicted"] += int((p > 0).sum())
        counts["solid_intersection"] += int((b & solid).sum())
        counts["solid_union"] += int((b | solid).sum())
    return dict(examples=len(ids), **counts,
                precision=counts["hits"] / max(1, counts["predicted"]),
                recall=counts["hits"] / max(1, counts["actual"]),
                typed_f1=2 * counts["hits"] / max(1, counts["actual"] + counts["predicted"]),
                solid_iou=counts["solid_intersection"] / max(1, counts["solid_union"]))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("folder", type=Path)
    ap.add_argument("--data", type=Path, default=Path("data/learned/s7_v1"))
    ap.add_argument("--limit", type=int, default=None)
    args = ap.parse_args()
    print(json.dumps(evaluate(args.folder, args.data, args.limit), indent=2))
