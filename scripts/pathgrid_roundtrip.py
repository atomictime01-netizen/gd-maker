"""Round trip of exported s7 examples, no model involved (TASK-003): each example's own labels -> assemble_v2 ->
simulator. Measures what the export and the 40-row path-relative window lose for play, and draws a few examples.

    python -I scripts/pathgrid_roundtrip.py --data data/learned/s7_smoke --workers 4
        [--out .agent-workflow/deliverables/TASK-003]

Writes roundtrip_summary.json and stage2_view.png (examples: the section assembled from its labels, and the
path-relative 40 x columns grid stage 2 sees: solid grey, pins coloured by kind, hitbox core blue, under-ground brown).
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from multiprocessing import Pool
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def _examples(data: Path):
    from gdmaker.learned import dataset_v2 as D
    for f in sorted(data.glob("*.npz")):
        with np.load(f) as z:
            arr = {k: z[k] for k in z.files}
        for j in range(len(arr["yq0"])):
            yield f.name, j, D.unpack(arr, j)


def _job(args):
    data, name, j = args
    from gdmaker.learned import assemble_v2 as A
    from gdmaker.learned import contract_v2 as C
    from gdmaker.learned import dataset_v2 as D
    cfg = json.loads((Path(data) / "model_config.json").read_text(encoding="utf-8"))
    with np.load(Path(data) / name) as z:
        e = D.unpack({k: z[k] for k in z.files}, j)
    c = dict(zip(C.COND_FIELDS, e["cond"]))
    lay = A.assemble(e["grid"], e["yq0"], e["dy"], C.PinIndex(cfg["pins"]))
    r = A.verify(lay, C.MODES[c["mode"]], C.SPEEDS[c["speed"]], e["fix"], mini=bool(c["mini"]),
                 upside_down=bool(c["upside"]))
    return {"mode": C.MODES[c["mode"]], "pass": bool(r.get("pass")),
            "presses_orig": int((e["act"] == C.ACT_ID["press_start"]).sum()), "presses": r.get("presses")}


def _sheet(data: Path, out: Path, n: int = 4):
    from PIL import Image, ImageDraw

    from gdmaker.data.sections import layout_level
    from gdmaker.learned import assemble_v2 as A
    from gdmaker.learned import contract_v2 as C
    from gdmaker.render import render_level
    cfg = json.loads((data / "model_config.json").read_text(encoding="utf-8"))
    pins = C.PinIndex(cfg["pins"])
    exs = list(_examples(data))
    rng = np.random.default_rng(20261215)
    pick = [exs[i] for i in rng.choice(len(exs), size=min(n, len(exs)), replace=False)]
    hz = set(pins.hazard_types())
    tiles = []
    for k, (_name, _j, e) in enumerate(pick):
        c = dict(zip(C.COND_FIELDS, e["cond"]))
        mode = C.MODES[c["mode"]]
        lay = A.assemble(e["grid"], e["yq0"], e["dy"], pins)
        f = out / f"_tile_{k}.png"
        render_level(layout_level(lay, mode, C.SPEEDS[c["speed"]], bool(c["mini"]), bool(c["upside"])), f,
                     scale=0.5, row_width_px=int(min(lay["length"], 1800) * 0.5) + 120,
                     title=f"example {k + 1}: {mode} {C.SPEEDS[c['speed']]} {C.BANDS[c['band']]}, INT {c['int'] + 1} "
                           f"{C.CADS[c['cad']]} {C.TRS[c['tr']]} - assembled from its exported labels")
        g = e["grid"]
        ncol = g["solid"].shape[0]
        col_yq = C.column_rows(C.path_rows(e["yq0"], e["dy"]), ncol)
        img = np.full((C.H, ncol, 3), 250, np.uint8)
        img[C.ground_mask(col_yq)] = (190, 160, 120)
        img[list(C.HITBOX_ROWS), :] = (170, 200, 255)
        img[g["solid"].T > 0] = (90, 90, 100)
        p = g["pin"].T
        img[np.isin(p, list(hz))] = (220, 40, 40)
        img[(p > 0) & ~np.isin(p, list(hz))] = (40, 170, 60)
        grid_img = Image.fromarray(img[::-1]).resize((min(ncol, 480) * 3, C.H * 3), Image.NEAREST,
                                                     box=(0, 0, min(ncol, 480), C.H))
        tiles.append((Image.open(f), grid_img))
    wid = max(max(a.width, b.width) for a, b in tiles) + 20
    hei = sum(a.height + b.height + 40 for a, b in tiles) + 40
    sheet = Image.new("RGB", (wid, hei), (255, 255, 255))
    d = ImageDraw.Draw(sheet)
    d.text((10, 8), "TASK-003 stage-2 view: each section assembled from its exported labels (top) and the "
                    "path-relative 40-row grid stage 2 learns (bottom; grey solid, red hazard, green orb/pad/portal, "
                    "blue hitbox core, brown under the ground; first 480 columns)", fill=(0, 0, 0))
    y = 30
    for a, b in tiles:
        sheet.paste(a, (10, y))
        y += a.height + 4
        sheet.paste(b, (10, y))
        y += b.height + 36
        a.close()
    sheet.save(out / "stage2_view.png")
    for f in out.glob("_tile_*.png"):
        f.unlink()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(ROOT / "data" / "learned" / "s7_smoke"))
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--out", default=str(ROOT / ".agent-workflow" / "deliverables" / "TASK-003"))
    args = ap.parse_args()
    data, out = Path(args.data), Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    jobs = [(str(data), name, j) for name, j, _e in _examples(data)]
    t0 = time.time()
    with Pool(args.workers) as p:
        rows = p.map(_job, jobs)
    s = {"seconds": round(time.time() - t0), "what": "each exported example assembled from its own labels and played"}
    for m in ("cube", "ship"):
        rs = [r for r in rows if r["mode"] == m]
        s[m] = {"n": len(rs), "pass": round(sum(r["pass"] for r in rs) / max(1, len(rs)), 3)}
        if m == "cube":
            s[m]["same_presses_pm1_of_all"] = round(sum(
                r["pass"] and r["presses"] is not None and abs(r["presses"] - r["presses_orig"]) <= 1
                for r in rs) / max(1, len(rs)), 3)
    (out / "roundtrip_summary.json").write_text(json.dumps(s, indent=1), encoding="utf-8")
    print(json.dumps(s, indent=1))
    _sheet(data, out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
