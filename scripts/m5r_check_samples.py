r"""Check what the section model wrote (M5 redesign, runs A and B): grammar, playability, rhythm.

Input: section_samples.json from the Kaggle run (kaggle\m5r_section_model.py). Every sample starts with the
conditions and the jump list of a real validation section; the model wrote the layout after it.

For every sample:
  1. well-formed?   section_tokens.decode accepts it (and it ended with EOS)
  2. a copy?        the same layout as the real section it was prompted from
  3. beatable?      the layout is played in the simulator from the entry height in its conditions
  4. inside sm?     every required press tolerates the band's timing error (playability.comfortable)
  5. on rhythm?     it needs as many presses as were asked for, each within the tolerance of its place
                    (D-012: 50 ms)

Usage:  .venv\Scripts\python.exe -I scripts\m5r_check_samples.py runs\kaggle_m5r\A\output\section_samples.json [--workers 4]
Output: check.json next to the input (section_samples_<arm>_<mode>.json gives check_<arm>_<mode>.json).
Run R's stop rule reads m4_strict and m5_of_m4_strict (docs/M5_REDESIGN.md §18).
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from multiprocessing import Pool
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

SYNC_TOLERANCE_S = 0.050      # D-012


def check(task: dict) -> dict:
    from build_sections import play_layout
    from gdmaker import boundaries, playability
    from gdmaker.data import sections as S
    from gdmaker.generate import section_tokens as T
    from gdmaker.ir import taxonomy
    words, real = task["words"], task["real"]
    row = {"words": len(words), "well_formed": False}
    try:
        sec = T.decode(words)
    except (ValueError, IndexError) as e:
        row["why"] = str(e)[:80]
        return row
    row["well_formed"] = True
    ref = T.decode(real)
    row["copy"] = sorted(sec["rects"]) == sorted(ref["rects"]) and sorted(sec["objects"]) == sorted(ref["objects"])
    row["rectangles"], row["objects"] = len(sec["rects"]), len(sec["objects"])
    row["real_rectangles"], row["real_objects"] = len(ref["rects"]), len(ref["objects"])
    row["asked_presses"] = len(sec["presses"])
    if sec["mode"] not in taxonomy.GAME_MODES or sec["speed"] not in taxonomy.UNITS_PER_SECOND or sec["entry"] is None:
        row["sim"] = "not tried"
        return row
    try:
        sub = S.layout_level(sec, sec["mode"], sec["speed"], sec["mini"], sec["upside_down"])
        goal = max(60.0, (sec["length_blocks"] - 1) * 30.0)
        verdict, inputs, built = play_layout(sub, T.STAND_Y + 15.0 * sec["entry"], goal, task["time_limit"])
    except Exception as e:  # noqa: BLE001 - a layout the simulator cannot even build counts as not beatable
        row.update(sim="error", why=f"{type(e).__name__}: {e}"[:80])
        return row
    row["sim"] = verdict
    if verdict != "pass":
        return row
    res = playability.comfortable(sub, inputs, goal_x=goal, built=built)
    rep = res[1] if res is not None else playability.timing_windows(sub, inputs, goal_x=goal, built=built)
    need = [p for p in rep.presses if p.required]
    limit = boundaries.load("sm")["timing"]["min_tap_window_ms"]
    row["needed_presses"] = len(need)
    row["min_window_ms"] = round(min((p.window_ms for p in need), default=9999.0))
    row["inside_sm"] = all(p.window_ms >= limit for p in need)
    per_tick = taxonomy.UNITS_PER_SECOND[sec["speed"]] / 240.0
    tol = SYNC_TOLERANCE_S * taxonomy.UNITS_PER_SECOND[sec["speed"]]
    asked = [x for x in sec["presses"] if x < goal]
    # A press may come anywhere in its window, so it is on the asked place when that place lies inside the
    # window, give or take the tolerance.
    row["on_rhythm"] = len(need) == len(asked) and all(
        p.x - p.early_ticks * per_tick - tol <= x <= p.x + p.late_ticks * per_tick + tol for p, x in zip(need, asked))
    return row


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("samples", type=Path)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--time-limit", type=float, default=5.0)
    args = ap.parse_args()
    data = json.loads(args.samples.read_text(encoding="utf-8"))
    vocab = data["vocab"]
    tasks = [{"words": [vocab[i] for i in s["ids"]], "real": [vocab[i] for i in data["prompts"][s["prompt"]]],
              "time_limit": args.time_limit} for s in data["samples"]]
    with Pool(args.workers) as pool:
        rows = pool.map(check, tasks)
    ok = [r for r in rows if r["well_formed"]]
    tried = [r for r in ok if r.get("sim") in ("pass", "fail", "unknown")]
    passed = [r for r in tried if r["sim"] == "pass"]
    strict = [r for r in passed if r["inside_sm"] and r["needed_presses"] >= 1]

    def share(part, whole):
        return round(len(part) / len(whole), 3) if whole else None

    summary = {
        "samples": len(rows), "well_formed": share(ok, rows),
        "why_not_well_formed": dict(Counter(r.get("why", "?") for r in rows if not r["well_formed"]).most_common(6)),
        "copies_of_their_prompt": share([r for r in ok if r["copy"]], ok),
        "simulated": len(tried), "sim": dict(Counter(r["sim"] for r in tried)),
        "beatable": share(passed, tried),
        "beatable_inside_sm": share([r for r in passed if r["inside_sm"]], tried),
        "on_rhythm_of_beatable": share([r for r in passed if r["on_rhythm"]], passed),
        "on_rhythm_of_beatable_asking_presses": share([r for r in passed if r["on_rhythm"] and r["asked_presses"]],
                                                      [r for r in passed if r["asked_presses"]]),
        # run R's stop rule (docs/M5_REDESIGN.md §18): measure 4 over ALL samples, counting only samples that
        # are beatable inside sm and need at least one press; measure 5 over those
        "m4_strict": share(strict, rows),
        "m5_of_m4_strict": share([r for r in strict if r["on_rhythm"]], strict),
        "median_rectangles_sample_vs_real": [sorted(r["rectangles"] for r in ok)[len(ok) // 2],
                                             sorted(r["real_rectangles"] for r in ok)[len(ok) // 2]] if ok else None,
        "median_objects_sample_vs_real": [sorted(r["objects"] for r in ok)[len(ok) // 2],
                                          sorted(r["real_objects"] for r in ok)[len(ok) // 2]] if ok else None,
        "training": {k: data.get(k) for k in ("best_val_loss", "tokens_per_s", "train_seconds", "sample_seconds", "weights")},
        "loss_first_last": [data["log"][0], data["log"][-1]] if data.get("log") else None,
    }
    out = args.samples.with_name(args.samples.stem.replace("section_samples", "check") + ".json")   # run R: one per file
    out.write_text(json.dumps({"summary": summary, "rows": rows}, indent=1), encoding="utf-8")
    print(json.dumps(summary, indent=1))
    print("->", out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
