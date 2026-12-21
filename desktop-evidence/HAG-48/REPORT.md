# HAG-48 — Held-Out Generalization Check (`HAG-46` Rules Unchanged on Remaining 10 Cached Baseline Cubes)

- **Work ID:** `HAG-48` (`conv-35d5f3` / `conv-a127cb`)
- **Author:** Mira (`mira-mxtw2kso`)
- **Date:** `2026-12-20`
- **Scope:** All **10 remaining held-out** `TASK-012` cached baseline cube sections (6 Pixelland: `s00, s01, s03, s04, s06, s07`; 4 Werq: `s00, s01, s02, s03`; excluding the 2 development examples `pixelland s02` and `s05`).
- **Rule Integrity & Execution:** Imported `HAG-45` (`pilot_hag45.py`, SHA-256 `e70959e0...`) and `HAG-46` (`pilot_hag46.py`, SHA-256 `2edbe42b...`) **verbatim with runtime SHA-256 lock** (see `hashes_pre_run.json` & `PREFLIGHT.md`). Ran serially in a single lightweight process (`OMP/OPENBLAS/MKL_NUM_THREADS=1`, `gdsim_736907be1139.dll`, **`37.89 s`** total, RAM `1.097 -> 1.33 GB` free / `16.648 GB` total). Original baselines reproduced `10/10` cached `*_judged.json` rows identically. Zero tuning, zero repo/freeze edits (`git status --short`: `?? .agent-workflow/` only), zero pushes. **CPU released immediately upon completion.**

---

## 1. Aggregate Generalization Verdict (10 Held-Out Cubes, Zero Tuning)

| Aggregate Metric | Held-Out Result (`N = 10`) | Raw Original Baseline (`N = 10`) |
|---|---:|---:|
| **100% whole `1×1` square solid blocks** (`0` sub-block scaled tiles) | **`10 / 10` (`100%`)** — `196/196` blocks | `0 / 10` — `30/497` (`6.0%`) blocks |
| **100% strictly grounded `30×30` `oid=8` spikes** (`0` saws / non-30×30 / floating) | **`10 / 10` (`100%`)** — `62/62` spikes | `0 / 10` — `113` hazards (`13` saws, many ungrounded/squashed) |
| **Non-empty guardrail (`blocks > 0` and `hazards > 0`)** | **`10 / 10` (`100%`)** *(caveat: `werq_s00` kept `1` spike)* | `10 / 10` |
| **Fresh `song_v2._check` (`band=sm`): `PASS / FAIR / ACTIVE`** | **`10 / 10` (`100%`)** | `10 / 10` (`100%`) |
| **Fresh `s7_tap_windows`: `0` ordinary taps `< 17` ticks (`< 70 ms`)** | **`10 / 10` (`100%`)** | `10 / 10` (`100%`) |
| **Exact un-retimed original-input replay: `ALIVE + resting_at_exit`** | **`8 / 10` (`80%`)** (`2` failures: `pixelland_s00`, `werq_s03`) | `10 / 10` (`100%`) |
| **Fresh `all_4_tick_taps == alive`** | `1 / 10` (`pixelland_s00` improved `dead -> alive`) | `0 / 10` (`10/10` dead) |
| **`HAG-46` Rule A / Rule B activations** | **`0 / 10` / `0 / 10`** *(all 8 exact passes came from `HAG-45` alone)* | — |
| **Mean `pace_gap` (abs presses minus target)** | `1.061` *(widened primarily by `werq_s00` `+2.00`)* | `0.682` |
| **Total hazards kept / lost (`lost %`)** | `62` kept / `51` lost (`45.1%`: `23` ungrounded, `13` saws, `9` clearance, `6` duplicate) | `113` total |

---

## 2. Per-Section Generalization Results (All 10 Held-Out Cubes, Failures Preserved)

Equal-scale clean & annotated PNGs for every section are saved in `scratch/HAG-48/pngs/<section>_compare_{clean,annotated}.png`.

| Section (Cand) | `1×1` Solids (Orig → Canon) | Hazards (Orig → Canon; Lost Reasons) | Exact Orig Replay (`cm_ms` if alive) | Fresh `_check` (`pass/fair/act`) | Presses (`Orig → Canon` / Target) | `pace_gap` (`Orig → Canon`) | `min_window_ms` (`Orig → Canon`) | Fresh `tap<17` / `4-tap` | `rule_composite_v1` (`Orig → Canon`) |
|---|---:|---|---|---|---|---:|---:|---|---:|
| **`pixelland_s00` (4)** | `8/37 → 12/12` | `9 → 5` (`-4`: 3 ungr, 1 clr) | **`FAIL: DEAD@745`** | `PASS/FAIR/ACT` | `4 → 4` / `5.13` | `1.13 → 1.13` | `75.0 → 95.8` | `0/4` / `alive` | `2.80 → 3.39` |
| **`pixelland_s01` (1)** | `4/54 → 23/23` | `7 → 3` (`-4`: 3 ungr, 1 clr) | `ALIVE+REST` (`125.0`) | `PASS/FAIR/ACT` | `2 → 2` / `2.28` | `0.28 → 0.28` | `291.7 → 125.0` | `0/1` / `dead` | `2.70 → 3.99` |
| **`pixelland_s03` (1)** | `3/78 → 34/34` | `18 → 9` (`-9`: 6 ungr, 3 clr) | `ALIVE+REST` (`345.8`) | `PASS/FAIR/ACT` | `5 → 4` / `4.56` | `0.44 → 0.56` | `216.7 → 345.8` | `0/3` / `dead` | `2.01 → 4.01` |
| **`pixelland_s04` (1)** | `5/29 → 14/14` | `8 → 7` (`-1`: 1 dup) | `ALIVE+REST` (`237.5`) | `PASS/FAIR/ACT` | `5 → 6` / `5.13` | `0.13 → 0.87` | `195.8 → 237.5` | `0/4` / `dead` | `2.85 → 4.01` |
| **`pixelland_s06` (3)** | `3/17 → 5/5` | `12 → 8` (`-4`: 2 saw, 2 ungr) | `ALIVE+REST` (`100.0`) | `PASS/FAIR/ACT` | `5 → 5` / `5.13` | `0.13 → 0.13` | `125.0 → 100.0` | `0/4` / `dead` | `2.82 → 4.20` |
| **`pixelland_s07` (5)** | `0/30 → 14/14` | `7 → 4` (`-3`: 2 saw, 1 ungr) | `ALIVE+REST` (`304.2`) | `PASS/FAIR/ACT` | `4 → 4` / `5.70` | `1.70 → 1.70` | `333.3 → 220.8` | `0/2` / `dead` | `2.38 → 3.60` |
| **`werq_s00` (1)** | `3/52 → 28/28` | `6 → 1` (`-5`: 2 saw, 2 ungr, 1 clr) | `ALIVE+REST` (`391.7`) | `PASS/FAIR/ACT` | **`3 → 1`** / `4.97` | `1.97 → 3.97` | `237.5 → 329.2` | `0/1` / `dead` | `1.98 → 4.40` |
| **`werq_s01` (4)** | `0/37 → 4/4` | `12 → 8` (`-4`: 3 dup, 1 saw) | `ALIVE+REST` (`141.7`) | `PASS/FAIR/ACT` | `5 → 5` / `4.96` | `0.04 → 0.04` | `145.8 → 141.7` | `0/4` / `dead` | `2.75 → 3.45` |
| **`werq_s02` (0)** | `1/23 → 7/7` | `19 → 10` (`-9`: 4 saw, 3 ungr, 2 clr) | `ALIVE+REST` (`145.8`) | `PASS/FAIR/ACT` | `5 → 4` / `4.97` | `0.03 → 0.97` | `100.0 → 145.8` | `0/3` / `dead` | `2.31 → 3.63` |
| **`werq_s03` (7)** | `3/140 → 55/55` | `15 → 7` (`-8`: 3 ungr, 2 saw, 2 dup, 1 clr) | **`FAIL: DEAD@3837`** | `PASS/FAIR/ACT` | `4 → 4` / `4.97` | `0.97 → 0.97` | `216.7 → 162.5` | `0/2` / `dead` | `2.33 → 3.61` |

*(Combined with the 2 dev cubes `pixelland s02` and `s05`: **`12/12` `PASS/FAIR/ACTIVE`** under fresh `_check`, **`10/12` `ALIVE+REST`** under exact un-retimed original inputs, **`12/12` `100%` whole `1×1` squares**, **`12/12` `100%` grounded `oid=8` spikes**.)*

---

## 3. Honest Failure & Limitation Analysis (Verified from PNGs)

1. **`2/10` Exact Original-Input Replay Failures (`HAG-46` Rules A & B triggered `0/10` times):**
   - **`pixelland_s00` (`DEAD @ x=745`, `pngs/pixelland_s00_compare_annotated.png`):** Quantizing the narrow `15u` entry sliver at `x=630` (`y_top=60`) to a full `30u` block (`[630..660]`) delayed step-off slightly mid-section, causing the cube to land late at `x=730` and miss the ground jump before the second platform. Because `delta_y == 0` (not floor-snapped) and the delay occurred mid-section (not at exit), neither Rule A nor Rule B applied. Fresh `_check` still passed cleanly with identical cadence (`p=4 == 4`), wider timing (`95.8 ms` vs `75.0 ms` orig), `0/4` short taps, and `all_4_tick_taps = alive`.
   - **`werq_s03` (`DEAD @ x=3837`, `pngs/werq_s03_compare_annotated.png`):** Quantizing the irregular pre-pad ledge just before the elevated `YellowJumpPad` (`x=3892.5, y=137`) shifted its approach edge slightly upstream, catching the un-retimed incoming arc right before the pad. Fresh `_check` still passed cleanly using both elevated pads (`PinkJumpPad` + `YellowJumpPad`) with identical cadence (`p=4 == 4`), `162.5 ms`, and `0/2` short taps.
   - **Takeaway on `HAG-46` Rules A & B:** Rules A and B did **not** generalize to the two held-out exact-replay failures (`0/10` triggers), while `HAG-45`'s base whole-block + retained-landing rules already achieved **`8/10` exact replay + resting exit** and **`10/10` fresh `PASS/FAIR/ACTIVE`** with **`10/10` zero taps `< 70 ms`**.
2. **Cadence / Hazard-Thinning Outlier — `werq_s00` (`pngs/werq_s00_compare_annotated.png`):**
   - `werq_s00` lost `5/6` hazards (`2` floating saws, `2` ungrounded spikes, `1` clearance-blocked spike -> `1` floor spike left), and its presses dropped **`3 -> 1`** (`pace_gap 1.97 -> 3.97`).
   - Visual inspection confirms **why**: the raw candidate had two overlapping elevated `YellowJumpPad`s (`y=99.5`, `7.5u` apart) buried inside a jagged `105u`-tall platform; snapping that platform down to `y_top=90.0` exposed the pads cleanly above the top surface, so the cube auto-bounced across the entire gap (skipping the yellow orb). This confirms Assumption #1 from `PREFLIGHT.md` (elevated raw pads not re-grounded or checked against quantized top heights can alter cadence).
3. **Hazard Retention Rate (`62/113 = 54.9%` kept, `51/113 = 45.1%` lost):**
   - Over two-thirds of removed hazards (`36/51 = 70.6%`) were genuinely non-allow-listed circular saws (`13`, e.g., `4` giant floating saws in `werq_s02`, `2` in `werq_s03` drawn as giant red triangles in Panel 1) or floating/ungrounded hazards (`23`). The remaining `15/51` were `9` clearance-blocked and `6` duplicate overlaps (`dx < 29u`).
   - Every section improved markedly on readability (`rule_composite_v1` rose on **`10/10`** sections, e.g., `pixelland_s03` `2.01 -> 4.01`, `pixelland_s06` `2.82 -> 4.20`, `werq_s00` `1.98 -> 4.40`), with `0` notches, `0` specks, and `0` slivers across all 10 sections.

---

## 4. Conclusion

Unchanged `HAG-45`/`HAG-46` whole-block + grounded `oid=8` canonicalization **generalizes strongly to unseen cached cube sections** under independent simulator verification: **`10/10` `PASS/FAIR/ACTIVE`**, **`10/10` zero short taps `< 70 ms`**, **`10/10` `100%` whole `1×1` squares**, **`10/10` `100%` grounded `oid=8` spikes**, and **`8/10` exact un-retimed original-input survival with resting exit**. The two honest gaps to address before any production or ship-mode expansion are: (1) elevated-pad interaction with quantized platform heights (`werq_s00` `p=3 -> 1`), and (2) confirming that fresh `S._check` re-solving (not exact un-retimed replay, which sits at `8/10` on held-out cubes) is the right verification contract after `7.5u -> 30u` grid quantization.
