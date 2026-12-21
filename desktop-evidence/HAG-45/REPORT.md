# HAG-45 — Retained Landing Supports Pilot (`s02` & `s05` Only)

- **Work ID:** `HAG-45` (`conv-ef2f3a` / `conv-5f08bc`)
- **Author:** Mira (`mira-mxtw2kso`)
- **Date:** `2026-12-20`
- **Objective:** Test the `HAG-42` `REPORT.md` landing-mask correction (exempting immediate passive step-off descent ticks `t > i_end, vy <= 0, rx <= rx1 + 30u` from forbidding verified elevated landing supports, plus occupancy-backed column anchoring) on cached `TASK-012` Pixelland baseline cube candidates **`s02` (cand `7`)** and **`s05` (cand `0`)** only.
- **Execution & Boundaries:** Single lightweight process (`OMP/OPENBLAS/MKL_NUM_THREADS=1`, `gdsim_736907be1139.dll`, `29.83 s`, RAM `2.165 -> 2.108 GB` free / `16.648 GB` total). Zero repo/workflow edits (`git status --short`: `?? .agent-workflow/` only), `HAG-42/` frozen untouched, zero blind keys, zero wider sweeps, zero network/spend. **CPU released immediately upon completion.**

---

## 1. Equal-Scale Matched Previews (`scratch/HAG-45/`)

| Section | Panel Size (Clean / Annotated) | Stacked Clean | Stacked Annotated | Individual Equal-Scale PNGs |
|---|---|---|---|---|
| **Pixelland `s02` (cand `7`)** | `951×310` / `951×336` px | `s02_compare_clean.png` | `s02_compare_annotated.png` | `s02_01_original_preview.png`, `s02_02_shape_correct_preview.png`, `s02_03_hag45_retained_landings.png` |
| **Pixelland `s05` (cand `0`)** | `955×310` / `955×336` px | `s05_compare_clean.png` | `s05_compare_annotated.png` | `s05_01_original_preview.png`, `s05_02_shape_correct_preview.png`, `s05_03_hag45_retained_landings.png` |

### Visual Confirmation from PNGs
- **`s02`:** The elevated `y_top=60` pillar (`col 9`, `17` step-off ticks exempted) and the contiguous `y_top=60` platform (`cols 28–29`, `17` step-off ticks exempted) are both cleanly retained as `100%` `1×1` square blocks (`48/48`). The `HAG-42` artificial gap at `x=3450..3510` is gone, restoring a continuous platform matching the original jump rhythm.
- **`s05`:** The final **`3`-block tower (`y_top=90`, `col 37`, `23` step-off ticks exempted)** is cleanly retained (`15/15` `100%` `1×1` squares), eliminating `HAG-42`'s lowered `y=60` roof and restoring the intended 2-step climb (`0 -> 30 -> 90`). The `YellowJumpPad` (`oid=35`) remains preserved and unblocked.

---

## 2. Raw Counts, Readability & Hazards Removed (`Original` vs `HAG-42` vs `HAG-45`)

| Metric | `s02` Orig | `s02` HAG-42 | **`s02` HAG-45** | `s05` Orig | `s05` HAG-42 | **`s05` HAG-45** |
|---|---:|---:|---:|---:|---:|---:|
| Whole `1×1` squares / total solids | `9/77` (`11.7%`) | `44/44` (`100%`) | **`48/48` (`100%`)** | `2/41` (`4.9%`) | `14/14` (`100%`) | **`15/15` (`100%`)** |
| Sub-block scaled tiles / `<1`-blk specks | `68` / `4` | `0` / `0` | **`0` / `0`** | `39` / `5` | `0` / `0` | **`0` / `0`** |
| Hazards kept (all grounded `30×30` `oid=8`) | `12` (`3` std) | `7` (`7` std) | **`6` (`6` std)** | `8` (`4` std) | `6` (`6` std) | **`6` (`6` std)** |
| Hazards removed | — | `5` | **`6`** | — | `2` | **`2`** |
| Orbs / Pads preserved | `1` / `0` | `1` / `0` | **`1` / `0`** | `0` / `1` | `0` / `1` | **`0` / `1`** |
| `notches_per_10` / `slivers_per_10` / `speck_share` | `7.71`/`0.75`/`0.055` | `0`/`0`/`0` | **`0` / `0` / `0`** | `4.71`/`0.74`/`0.110` | `0`/`0`/`0` | **`0` / `0` / `0`** |
| `land_2b_share` / `route_land_min` | `0.044` / `0.25` | `0.778` / `3.00` | **`0.600` / `1.00`** | `0.040` / `0.25` | `0.800` / `2.00` | **`0.500` / `1.00`** |
| `rule_composite_v1` / frozen `ranker` | `2.592` / `-9.250` | `4.067` / `+4.786` | **`3.873` / `+5.173`** | `2.301` / `-11.089` | `3.551` / `+1.539` | **`3.397` / `+0.667`** |

*(Note: `route_land_min` moved from `3.0`/`2.0` in `HAG-42` to `1.0` in `HAG-45` because the two newly retained elevated supports — `s02` `col 9` at `y=60` and `s05` `col 37` at `y=90` — are each `1` block wide; their adjacent columns remain forbidden by the route clearance mask.)*

### Exact Per-Hazard Removal Audit
- **`s02` — 6 of 12 hazards removed** (`6/6` kept are strictly grounded `30×30` `oid=8`):
  1. `oid=1725` (`30×13`) at `(2928.62, 148.5)` — `dropped_ungrounded` (floating mid-air).
  2. `oid=1725` (`30×13`) at `(3198.62, 6.0)` — `dropped_ungrounded` (occupied by grounded platform `by=0`).
  3. `oid=185` (`10×40`, `r=2.85`) at `(3453.62, 150.0)` — `dropped_saw` (non-allow-listed circular saw).
  4. `oid=458` (`13×12`) at `(3461.12, 5.0)` — `dropped_ungrounded` (**new vs HAG-42:** retaining continuous platform `cols 28–29` solidly filled `by=0..1` beneath the route, eliminating the tiny floor spike buried under that platform).
  5. `oid=218` (`20×19`) at `(3768.62, 69.0)` — `dropped_clearance_blocked` (inside player route box on platform top).
  6. `oid=61` (`30×18`) at `(3798.62, 4.0)` — `dropped_duplicate_overlap` (overlapped canonicalized floor spike at `3795.0, 15.0`).
- **`s05` — 2 of 8 hazards removed** (`6/6` kept are strictly grounded `30×30` `oid=8`, identical to `HAG-42`):
  1. `oid=187` (`61×61`, `r=21.87`) at `(6616.86, 187.5)` — `dropped_saw` (giant floating circular saw).
  2. `oid=1727` (`15×13`) at `(6871.86, 216.0)` — `dropped_ungrounded` (floating mid-air).

---

## 3. Original Input Survival, Independent Fairness, Tap Windows & Cadence (All Failures Preserved)

| Check | `s02` Orig | `s02` HAG-42 | **`s02` HAG-45** | `s05` Orig | `s05` HAG-42 | **`s05` HAG-45** |
|---|---|---|---|---|---|---|
| **Original input survival (`same_input_replay`)** | `ALIVE` (`1030/1030`) | `FAIL (DEAD@3205.2)` | **`FAIL (DEAD @ x=3205.2, tick 526/1030, max \|dy\|=72.21u)`** | `ALIVE` (`1008/1008`) | `ALIVE (resting exit)` | **`ALIVE (1008/1008, reached_x_clear=True, resting_at_exit=False, max \|dy\|=40.82u)`** |
| **`comfortable()` on surviving `orig_inputs`** | `ok=True`, `237.5 ms` | N/A | N/A (`orig_inputs` died) | `ok=True`, `112.5 ms` | `ok=True`, `141.7 ms`, `0/4` taps `<17` | **`ok=True`, `141.7 ms` (`[225.0, 141.7, 141.7, 425.0]`), `0/4` taps `<17`** |
| **Independent `song_v2._check` (`band=sm`)** | `PASS / FAIR / ACTIVE` | `PASS / FAIR / ACTIVE` | **`PASS / FAIR / ACTIVE`** | `PASS / FAIR / ACTIVE` | `PASS / UNFAIR / ACTIVE` | **`PASS / FAIR / ACTIVE`** |
| **Cadence: presses vs `pace_target` (`pace_gap`)** | `5` vs `4.56` (`0.44`) | `6` vs `4.56` (`1.44`) | **`5` vs `4.56` (`0.44` — exact match)** | `5` vs `5.13` (`0.13`) | `4` vs `5.13` (`1.13`) | **`5` vs `5.13` (`0.13` — exact match)** |
| **Independent `_check` `min_window_ms`** | `237.5 ms` | `237.5 ms` | **`220.8 ms`** | `112.5 ms` | `29.2 ms` (`FAIL`) | **`141.7 ms` (wider than orig `112.5 ms`)** |
| **`s7_tap_windows` on fresh `_check` (`<17` ticks / min / med / hold-only)** | `0/3` / `204.2` / `237.5 ms` / `2` hold | `0/1` / — / — / `4` hold | **`0/3` / `220.8` / `237.5 ms` / `2` hold** | `0/4` / `112.5` / `154.2 ms` / `1` hold | `2/4` / `12.5` / `141.7 ms` / `1` hold | **`1/4` (`12.5 ms` at tick `330`, `own_obstacle_ms=1266.7 ms`) / med `225.0 ms` / `2` hold** |
| **`all_4_tick_taps` (`s7_tap_windows`)** | `dead` | `dead` | **`dead`** | `dead` | `dead` | **`dead`** |

### Preserved Failures & Subtle Diagnostics
1. **`s02` original input replay STILL FAILED (`DEAD @ x=3205.2`, tick `526/1030`):** Retaining the `y=60` pillar and `cols 28–29` restored exact cadence (`presses=5`, `pace_gap=0.44`, `0/3` short taps `<70 ms`, `min_window_ms=220.8 ms`) under fresh `_check`, **but** exact un-retimed `orig_inputs` still hit the left face of the `y=90` tower at `x=3205.2`. Root cause: `col 20` (`[3210..3240]`) contained a `7.5×15` corner of the original tower (`[3236.1..3243.6, 60..75]`), so `occ[20, 2] > 0` placed `col 20` and moved the `y=90` left wall `33.6u` upstream from `3243.6`.
2. **`s05` `same_input_replay` `resting_at_exit = False`:** Although `orig_inputs` survived all `1008/1008` ticks and passed `playability.comfortable()` with `min_required_window_ms = 141.7 ms` (`0/4` taps `<17` ticks), the retained `col 37` (`y=90`) right edge (`x=7620`) carried the cube `~20u` further right than the original narrow `7599.4` sliver, so at tick `1008` (`x=7706.7`) the cube is still descending toward ground rather than already resting (independent `_check` rests cleanly at exit).
3. **`s05` fresh `_check` `s7_tap_windows` `1/4` tap `<17` ticks (`tick=330`, `tap_ms=12.5 ms`):** The obstacle itself is wide open (`own_obstacle_ms = 1266.7 ms`; all actual obstacle taps are `225.0 / 141.7 / 254.2 ms`); `press #1` (`tick=330`) is narrowed to `12.5 ms` solely because `s7_tap_windows` freezes the next saved `hold` press (`tick=398`), whereas the surviving `orig_inputs` comfortable path has `0/4` taps `<17` ticks (`min = 141.7 ms`).

---

## 4. Verdict

- **Hypothesis CONFIRMED:** Retaining verified elevated landing supports via passive step-off exemption fixed **`s05`'s independent fairness failure** (`PASS/UNFAIR 29.2 ms -> PASS/FAIR 141.7 ms`) AND restored **exact baseline cadence on BOTH sections** (`s02`: `5` presses, `gap 0.44`, `220.8 ms`, `0/3` short taps; `s05`: `5` presses, `gap 0.13`, `141.7 ms`) while keeping **`100%` whole `1×1` squares (`48/48`, `15/15`)** and **`100%` strictly grounded `30×30` `oid=8` spikes (`6/6`, `6/6`)**.
- **Remaining Honest Limits:** Exact un-retimed original input survival is still fragile to `30u` wall-phase shifts (`s02` `DEAD@3205.2`, `s05` `resting_at_exit=False`), so canonicalized candidates require fresh `song_v2._check` re-solving; and `s05`'s fresh solver path still produced `1` coupled `12.5 ms` tap-window artifact (`own_obstacle_ms=1266.7 ms`) alongside `all_4_tick_taps = dead` (same as both raw originals).
