"""Audit the actual condition arrays and optionally fit mode-specific activity quintiles."""
import argparse
import json
import shutil
from collections import Counter
from pathlib import Path

import numpy as np

from gdmaker.learned import contract_v2 as C


def blend(relative, activity, cutoffs):
    """Blend zero-based relative labels with training-only activity quintiles."""
    absolute = np.searchsorted(cutoffs, activity, side="right")
    return np.rint(.7 * absolute + .3 * relative).astype(np.int16)


def calibrate(folder, dest, report):
    """Create a separate local experiment. Never relabel the source shards in place."""
    if "train_activity_cutoffs" not in report:
        raise ValueError("requires an export made with --smooth-intensity")
    cuts = report["train_activity_cutoffs"]
    summary = json.loads((folder / "export_summary.json").read_text())
    dest.mkdir(parents=True, exist_ok=False)
    shutil.copyfile(folder / "model_config.json", dest / "model_config.json")
    counts = Counter()
    for split in report["splits"]:
        for file in sorted(folder.glob(f"{split}_*.npz")):
            with np.load(file) as z:
                data = {k: z[k] for k in z.files}
            c = data["cond"]
            for index in np.unique(c[:, 0]):
                m = c[:, 0] == index
                j = C.COND_FIELDS.index("int")
                c[m, j] = blend(c[m, j], data["activity"][m], cuts[C.MODES[index]])
            counts.update((c[:, j] + 1).tolist())
            np.savez_compressed(dest / file.name, **data)
    summary["args"]["out"] = str(dest)
    summary["calibration"] = {"training_quintiles": cuts, "absolute_weight": .7}
    summary["distributions"]["int"] = dict(sorted(counts.items()))
    (dest / "export_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")


def audit(folder):
    summary = json.loads((folder / "export_summary.json").read_text())
    out = {"source_counts": summary["what_happened"], "splits": {}}
    for split in summary["examples"]:
        rows, activity = [], []
        for file in sorted(folder.glob(f"{split}_*.npz")):
            with np.load(file) as z:
                rows.append(z["cond"])
                if "activity" in z:
                    activity.append(z["activity"])
        if not rows:
            raise ValueError(f"missing shards for {split}")
        arr = np.vstack(rows)
        if len(arr) != summary["examples"][split]:
            raise ValueError(f"{split} count mismatch")
        counts = {}
        for mode in summary["args"]["modes"]:
            for band in summary["args"].get("bands") or C.BANDS:
                for speed in C.SPEEDS:
                    key = [C.MODES.index(mode), C.SPEEDS.index(speed), C.BANDS.index(band)]
                    counts[f"{mode}/{band}/{speed}"] = int(np.all(arr[:, :3] == key, axis=1).sum())
        if sum(counts.values()) != len(arr):
            raise ValueError("unexpected conditions")
        out["splits"][split] = dict(total=len(arr), empty=list(counts.values()).count(0),
                                    below_ten=sum(n < 10 for n in counts.values()), counts=counts)
        if split == "train" and activity:
            a = np.concatenate(activity)
            out["train_activity_cutoffs"] = {
                m: np.quantile(a[arr[:, 0] == C.MODES.index(m)], [.2, .4, .6, .8]).tolist()
                for m in summary["args"]["modes"] if np.any(arr[:, 0] == C.MODES.index(m))}
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--calibrate-to", type=Path, help="write calibrated labels to a new directory")
    args = parser.parse_args()
    report = audit(args.folder)
    if args.calibrate_to:
        calibrate(args.folder, args.calibrate_to, report)
    print(json.dumps(report, indent=2))
