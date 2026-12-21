# HAG-50 — Validation of `HAG-49` Fixes 1–3 & Hazard Retention Options 1–2 Across All 12 Cached Cubes

- **Work ID:** `HAG-50` (`conv-362a13`)
- **Author:** Mira (`mira-mxtw2kso`)
- **Date:** `2026-12-20`
- **Scope:** All **12** `TASK-012` cached baseline cubes (`8` Pixelland `s00..s07` + `4` Werq `s00..s03`), compared directly against saved `HAG-46` (`s02`, `s05`) and `HAG-48` (other 10 cubes) baselines.
- **Execution & Boundaries:** **Single serial pass, zero tuning** (`run_hag50.py`, pre-run SHA-256 `68be1ea75959fa12f28229ac2dc84c1a8516a52c85ef83cb1fe269a666fbb218`, `gdsim_736907be1139.dll`, **`48.0 s`** total, RAM `5.16 → 5.08 GB` free / `16.65 GB` total). Zero repo/freeze/prior-scratch edits (`git status --short`: `?? .agent-workflow/` only), zero network/spend. **CPU released immediately upon completion.**

---

## 1. Aggregate Comparison (`Raw Original` vs `HAG-46/48 Prior` vs `HAG-50`)

| Aggregate Metric (`N = 12` Cubes) | Raw Original | `HAG-46/48` Prior | **`HAG-50` (Fixes 1–3 + Opts 1–2)** | Delta vs Prior |
|---|---:|---:|---:|---|
| **100% whole `1×1` squares** (`0` sub-block scaled tiles) | `0 / 12` | `12 / 12` | **`12 / 12` (`262/262` blocks)** | Maintained |
| **100% strictly grounded `30×30` `oid=8` spikes** (`half=0`) | `0 / 12` | `12 / 12` | **`12 / 12` (`89/89` spikes)** | Maintained (`0` half-block offsets needed) |
| **Active triggers preserved (`orbs` / `pads` on `orig_route`)** | `12 / 12` | `12 / 12` | **`12 / 12` (`100%`)** | Maintained |
| **Non-empty guardrail** | `12 / 12` | `12 / 12` | **`12 / 12` (`100%`)** | Maintained |
| **Exact original-input replay (`ALIVE + resting_at_exit`)** | `12 / 12` | `10 / 12` (`83.3%`) | **`11 / 12` (`91.7%`)** | **`+1` (`werq_s03` FIXED; `pixelland_s00` still fails)** |
| **Fresh `song_v2._check` (`band=sm`): `PASS / FAIR / ACTIVE`** | `12 / 12` | `12 / 12` | **`12 / 12` (`100%`)** | Maintained |
| **Fresh `s7_tap_windows`: `0` ordinary taps `< 17` ticks** | `12 / 12` | `11 / 12` | **`10 / 12`** | **`-1` regression (`werq_s00`: `0→1`, `62.5 ms`)** |
| **Hazards kept / total (`retention %`)** | `133 / 133` | `74 / 133` (`55.6%`) | **`89 / 133` (`66.9%`)** | **`+15` pure `oid=8` spikes (`+11.3%`, `0` sections lost hazards)** |
| **Mean `pace_gap`** | `0.615` | `0.931` | **`1.004`** | `+0.073` (`werq_s00`/`s03` improved; `pixelland_s00`/`werq_s03` widened) |
| **Dormant pad changes** | — | `0` | **`4`** (`2` buried `werq_s00`, `2` duplicates `pixelland_s01`/`werq_s01`) | Logged explicitly below |

- **Hazard drop breakdown across all 12 cubes (`44` lost / `133` raw):** `20` ungrounded (down from `23+` in prior), `15` non-allow-listed circular saws (all `15` raw saws across the 12 cubes), `6` clearance-blocked (down from `10`), `3` duplicate overlaps (down from `7`).

---

## 2. Per-Section Comparison (`HAG-46/48 Prior` → `HAG-50`, All 12 Cubes)

Equal-scale PNGs (clean & annotated) for every section are saved in `scratch/HAG-50/pngs/<section>_compare_{clean,annotated}.png`.

| Section (Cand) | `1×1` Solids | Hazards (`Orig / Prior → HAG-50`) | Exact Orig Replay (`Prior → HAG-50`) | Fresh `_check` | Presses (`Orig / Prior → HAG-50`) | `pace_gap` (`Prior → HAG-50`) | `min_win_ms` (`Orig / Prior → HAG-50`) | Fresh `tap<17` (`Prior → HAG-50`) | `rule_composite_v1` (`Orig → HAG-50`) | Regressions Flagged |
|---|---:|---|---|---|---:|---:|---:|---|---:|---|
| **`pixelland_s00` (4)** | `13/13` | `9 / 5 → 6` (`+1`) | `DEAD@745 → DEAD@745` | `PASS/FAIR/ACT` | `4 / 4 → 3` | `1.13 → 2.13` | `75.0 / 95.8 → 270.8` | `0 → 0/1` (`dead`) | `2.80 → 3.33` | **`pace_gap_widened (1.13→2.13)`** |
| **`pixelland_s01` (1)** | `32/32` | `7 / 3 → 4` (`+1`) | `ALIVE+REST → ALIVE+REST` | `PASS/FAIR/ACT` | `2 / 2 → 2` | `0.28 → 0.28` | `291.7 / 125.0 → 125.0` | `0 → 0/1` (`dead`) | `2.70 → 4.03` | None |
| **`pixelland_s02` (7)** | `47/47` | `12 / 6 → 8` (`+2`) | `ALIVE+REST → ALIVE+REST` | `PASS/FAIR/ACT` | `5 / 5 → 5` | `0.44 → 0.44` | `237.5 / 220.8 → 220.8` | `0 → 0/3` (`dead`) | `2.59 → 3.88` | None |
| **`pixelland_s03` (1)** | `32/32` | `18 / 9 → 11` (`+2`) | `ALIVE+REST → ALIVE+REST` | `PASS/FAIR/ACT` | `5 / 4 → 5` | `0.56 → 0.44` | `216.7 / 345.8 → 154.2` | `0 → 0/3` (`dead`) | `2.01 → 4.02` | None *(cadence improved)* |
| **`pixelland_s04` (1)** | `13/13` | `8 / 7 → 8` (`+1`, **100%**) | `ALIVE+REST → ALIVE+REST` | `PASS/FAIR/ACT` | `5 / 6 → 6` | `0.87 → 0.87` | `195.8 / 237.5 → 237.5` | `0 → 0/4` (`dead`) | `2.85 → 4.03` | None |
| **`pixelland_s05` (0)** | `15/15` | `8 / 6 → 6` (`0`) | `ALIVE+REST → ALIVE+REST` | `PASS/FAIR/ACT` | `5 / 5 → 5` | `0.13 → 0.13` | `112.5 / 141.7 → 141.7` | `1 → 1/4` (`dead`) | `2.30 → 3.40` | None *(unchanged)* |
| **`pixelland_s06` (3)** | `5/5` | `12 / 8 → 8` (`0`) | `ALIVE+REST → ALIVE+REST` | `PASS/FAIR/ACT` | `5 / 5 → 5` | `0.13 → 0.13` | `125.0 / 100.0 → 100.0` | `0 → 0/4` (`dead`) | `2.82 → 4.20` | None |
| **`pixelland_s07` (5)** | `14/14` | `7 / 4 → 4` (`0`) | `ALIVE+REST → ALIVE+REST` | `PASS/FAIR/ACT` | `4 / 4 → 4` | `1.70 → 1.70` | `333.3 / 220.8 → 220.8` | `0 → 0/2` (`dead`) | `2.38 → 3.60` | None |
| **`werq_s00` (1)** | `28/28` | `6 / 1 → 2` (`+1`) | `ALIVE+REST → ALIVE+REST` | `PASS/FAIR/ACT` | `3 / 1 → 2` | `3.97 → 2.97` | `237.5 / 329.2 → 391.7` | `0 → 1/2` (`dead`) | `1.98 → 3.82` | **`taps_under_17 (0→1, 62.5 ms)`** |
| **`werq_s01` (4)** | `4/4` | `12 / 8 → 9` (`+1`) | `ALIVE+REST → ALIVE+REST` | `PASS/FAIR/ACT` | `5 / 5 → 5` | `0.04 → 0.04` | `145.8 / 141.7 → 141.7` | `0 → 0/4` (`dead`) | `2.75 → 3.45` | None |
| **`werq_s02` (0)** | `5/5` | `19 / 10 → 12` (`+2`) | `ALIVE+REST → ALIVE+REST` | `PASS/FAIR/ACT` | `5 / 4 → 4` | `0.97 → 0.97` | `100.0 / 145.8 → 145.8` | `0 → 0/3` (`dead`) | `2.31 → 3.50` | None |
| **`werq_s03` (7)** | `54/54` | `15 / 7 → 11` (`+4`) | **`DEAD@3837 → ALIVE+REST`** | `PASS/FAIR/ACT` | `4 / 4 → 3` | `0.97 → 1.97` | `216.7 / 162.5 → 204.2` | `0 → 0/2` (`dead`) | `2.33 → 3.91` | **`pace_gap_widened (0.97→1.97)`** |

---

## 3. Active Triggers & Dormant Pad Changes Audit

### Active Triggers (`5/5` Sections with Active Orbs/Pads — 100% Preserved)
| Section | `orig_route` Active Triggers | `HAG-50 same_input` Active Triggers | `HAG-50 fresh _check` Active Triggers |
|---|---|---|---|
| `pixelland_s01` | `YellowJumpPad (1876.81, 47.0)` | `YellowJumpPad (1876.81, 47.0)` (exact match) | `YellowJumpPad (1876.81, 47.0)` (exact match) |
| `pixelland_s07` | `YellowJumpPad (9485.49, 99.5)` | `YellowJumpPad (9485.49, 99.5)` (exact match) | `YellowJumpPad (9485.49, 99.5)` (exact match) |
| `werq_s00` | `YellowJumpRing (855.0, 67.5)` | **`YellowJumpRing (855.0, 67.5)` (restored! `max \|dy\|: 151.4 → 29.4u`)** | `[]` *(fresh 2-press path jumped cleanly over orb)* |
| `werq_s01` | `YellowJumpPad (2100.12, 39.5)` | `YellowJumpPad (2100.12, 39.5)` (exact match) | `YellowJumpPad (2100.12, 39.5)` (exact match) |
| `werq_s03` | `PinkJumpPad (3495.03, 47.0)`, `YellowJumpPad (3892.53, 137.0)` | **BOTH exact match!** | **BOTH exact match!** |

### Dormant Pad Changes (`4` Total Across All 12 Cubes — Zero Active Pads Touched)
1. **`werq_s00` (`2` dropped):** `YellowJumpPad (727.5, 99.5)` and `YellowJumpPad (735.0, 99.5)` — `dropped_dormant_buried_in_solid` (buried inside the Fix-1 snapped `y_top=120.0` roof; eliminating the `HAG-48` auto-bounce shortcut!).
2. **`pixelland_s01` (`1` dropped):** `YellowJumpPad (1891.81, 47.0)` — `dropped_dormant_duplicate` (`15u` from active `YellowJumpPad (1876.81, 47.0)`).
3. **`werq_s01` (`1` dropped):** `YellowJumpPad (2077.62, 32.0)` — `dropped_dormant_duplicate` (`22.5u` from active `YellowJumpPad (2100.12, 39.5)`).

---

## 4. Honest Regressions & Remaining Failure Diagnostics

1. **`pixelland_s00` (Sole remaining exact-replay failure `DEAD@745` + `pace_gap` regression `1.13 → 2.13`):**
   - **Why `orig_inputs` still failed (`11/12`):** `col 0` (`[630..660, 0..60]`) sits directly on the `c0 = 630` left clip boundary (no upstream column `bx_up = -1` exists for Rule B), and the `t=549` (`x=712.7`) low `15u` buffer step's raw solid `[727.5..735]` lay in `col 3` (`[720..750]`, already solid/next platform) rather than `col 2` (`[690..720]`), so Rule A did not place `(2, 0)`.
   - **Why `pace_gap` widened (`p = 4 → 3`):** Fix 1 snapped the second platform (`y_top = 52.5 → 60.0`) up by `+7.5u`, letting fresh `_check` clear the section in `3` wide presses (`min_window_ms = 270.8 ms` vs `95.8 ms` prior, `0/1` short taps, `all_4_tick_taps = dead` vs `alive` in `HAG-48`).
2. **`werq_s00` (`taps_under_17` regression `0 → 1`):**
   - Fix 1 + Fix 2 + Option 1 **succeeded** at eliminating the dormant-pad shortcut (`max |dy| 151.4 → 29.4u`, `same_input` activates `YellowJumpRing` identically, hazards `1 → 2`, presses `1 → 2`, `pace_gap 3.97 → 2.97`, `min_window_ms 329.2 → 391.7 ms`).
   - **Honest regression:** On the `2`-press fresh `_check` route (and `same_cm`), `press #2` (`tick=635, x_local=824.4`, jumping off the `y=90` ledge over the gap) has `tap_ms = own_obstacle_ms = 62.5 ms` (`15` ticks, just `7.5 ms` under the `17`-tick / `70 ms` short-tap threshold!).
3. **`werq_s03` (`pace_gap` regression `0.97 → 1.97` despite huge wins):**
   - Fix 1 + Fix 3 + Option 1 **fixed `werq_s03`'s exact replay death (`DEAD@3837 → ALIVE+REST`, `same_cm = 204.2 ms, 0/2` taps `<17`)** AND recovered **`+4` pure `oid=8` spikes (`7 → 11`)** with both active pads preserved!
   - **Honest regression:** Because the right-hand `y=90` platform quantized smoothly to the exit drop, fresh `_check` (which minimizes presses) solved the section in `3` wide presses (`min_window_ms = 204.2 ms, 0/2` taps `<17`) instead of `4` (`pace_gap 0.97 → 1.97`).

---

## 5. Summary Verdict

`HAG-50` validates **`HAG-49` Fixes 1–3 + Options 1–2** with strong net gains and zero tuning across all 12 cubes: **`12/12` `100%` whole `1×1` squares**, **`12/12` `100%` grounded `30×30` `oid=8` spikes** (`+15` spikes recovered: `74 → 89 / 133`, `55.6% → 66.9%`, `0` sections losing hazards), **`12/12` active triggers preserved**, **`12/12` `PASS/FAIR/ACTIVE`**, **`11/12` exact original-input `ALIVE+REST`** (`werq_s03` fixed; `werq_s00` dormant-pad shortcut eliminated), with **3 transparent regressions** (`pixelland_s00` & `werq_s03` `-1` press `pace_gap` widening under press-minimizing `_check`, plus `werq_s00` `62.5 ms` short tap on `press #2`) and `pixelland_s00` remaining the sole `1/12` exact-replay death.
