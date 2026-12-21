import gzip
import hashlib
import json
import sys
import time
from pathlib import Path
import numpy as np

gd = Path(r"C:\Users\atomi\OneDrive\Documents\ClaudeCodePro\sonora-root\gd-maker")
sys.path.insert(0, str(gd))
from gdmaker.learned import contract_v2 as C, infer_v2 as I

m50 = json.loads(
    Path(r"C:\Users\atomi\HarnessAgents\hive\agents\mira-mxtw2kso\scratch\HAG-50\metrics.json").read_text(encoding="utf-8")
)
for sk in ("pixelland_s02", "pixelland_s05"):
    s = m50["sections"][sk]
    print(f"=== HAG-50 {sk} ===")
    print("  orig counts:", s["original"]["counts"])
    print("  orig check:", {k: s["original"]["check"][k] for k in ("pass", "fair", "active", "presses", "pace_target", "pace_gap", "min_window_ms", "activated_triggers", "short_tap")})
    print("  hag50 counts:", s["hag50"]["counts"])
    print("  hag50 same_input:", {k: s["hag50"]["same_input_replay"][k] for k in ("alive_full_inputs", "resting_at_exit", "last_x_world", "activated_triggers")})
    print("  hag50 check:", {k: s["hag50"]["check"][k] for k in ("pass", "fair", "active", "resting_at_exit", "presses", "pace_target", "pace_gap", "min_window_ms", "activated_triggers", "short_tap")})
    print("  hag50 scores:", {k: s["hag50"]["scores"][k] for k in ("rule_composite_v1", "route_land_min", "land_2b_share", "hazard_grounded_share", "big_piece_share", "speck_share", "slivers_per_10", "notches_per_10") if k in s["hag50"]["scores"]})

folder = gd / "runs" / "s7_v2" / "trained"
w1_sha = hashlib.sha256((folder / "stage1_weights.npz").read_bytes()).hexdigest()
print("\nStage1 weights SHA256:", w1_sha)
cfg = json.loads((folder / "model_config.json").read_text(encoding="utf-8"))
with np.load(folder / "stage1_weights.npz") as z:
    w1 = I.Weights({k: z[k] for k in z.files})
s1 = I.Stage1(cfg["stage1"], w1)

with gzip.open(gd / ".agent-workflow" / "deliverables" / "TASK-012" / "matched_candidates" / "pixelland.json.gz", "rt", encoding="utf-8") as f:
    pool = json.load(f)

t0 = time.perf_counter()
for k in (2, 5):
    r = pool["requests"][k]
    rng = np.random.default_rng(20261219 + k)
    print(f"\n=== Stage 1 samples for pixelland_s0{k} (steps={r['steps']}, yq0={r['yq']}, cond={r['cond']}) ===")
    for ci in range(4):
        p = s1.sample(r["cond"], r["yq"], r["steps"], rng, temperature=1.0, top_p=1.0)
        acts = [C.ACTS[int(a)] for a in p["act"]]
        non_none = [(i, acts[i], int(p["yq"][i]), int(p["dy"][i])) for i in range(len(acts)) if acts[i] != "none"]
        pstarts = [x for x in non_none if x[1] == "press_start"]
        triggers = [x for x in non_none if x[1].startswith("orb_") or x[1].startswith("pad_") or x[1].endswith("_flip")]
        print(f"  cand {ci}: yq_min={int(p['yq'].min())} yq_max={int(p['yq'].max())} press_starts={len(pstarts)} {[(x[0], x[2]) for x in pstarts]} triggers={triggers}")
print(f"Stage 1 sampling 8 candidates elapsed: {time.perf_counter()-t0:.2f}s")
