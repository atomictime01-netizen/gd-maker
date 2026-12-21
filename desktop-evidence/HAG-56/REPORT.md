# HAG-56 — Frozen 10-Section Holdout Regression of Unchanged `HAG-54` Direct Whole-Block Builder

- **Work ID:** `HAG-56` (`conv-6a65a9`, CPU handoff `conv-a76f77`)
- **Author:** Jim (`jim-mxuujmdq`)
- **Date:** `2026-12-20 UTC`
- **Scope:** Strictly the **10 remaining `HAG-50` cached cubes** (`pixelland s00, s01, s03, s04, s06, s07` + `werq s00, s01, s02, s03`), `4` deterministic Stage-1 candidates per section (`40` candidates total), using the **UNCHANGED** `HAG-54` builder (`scratch/HAG-54/whole_block_v1.py`) and selection (`(-pace_gap, min_window_ms, rule_composite_v1)`).
- **Boundaries & Execution:** Regression only — **zero tuning, zero fallback wins, zero sealed material, zero repo/workflow writes, zero network/spend/pushes.** Single serial pass (`347.3 s`, exit `0`, RAM `4.696 → 2.972 GB` free / `16.648 GB` total, `gdsim_736907be1139.dll`), atomic per-section checkpoints (`checkpoints/<sec>.json` + `metrics.json`). **CPU released directly to Mira (`mira-mxtw2kso`) for HAG-58 immediately upon completion.**

---

## 1. Pre-Run & Post-Run Hash Verification (`hashes_unchanged: True`)

| File | Pre-Run SHA-256 | Post-Run SHA-256 | Match |
|---|---|---|---|
| `HAG-54/whole_block_v1.py` (unchanged frozen builder) | `0390c2da0b615180a8a9e812f668825868247d8299fee3095821c5d41d47a6ea` | `0390c2da0b615180a8a9e812f668825868247d8299fee3095821c5d41d47a6ea` | **EXACT** |
| `HAG-56/run_hag56.py` (frozen regression runner) | `19742d1e335701d890ae885541ffb01240df18ba497aa01f51359ea37bbddfdf` | `19742d1e335701d890ae885541ffb01240df18ba497aa01f51359ea37bbddfdf` | **EXACT** |
| `runs/s7_v2/trained/stage1_weights.npz` | `55c724fc56f64fd8041a6d57a0fa70b0b248dd8519d56bc9ba089bc2f746b869` | `55c724fc56f64fd8041a6d57a0fa70b0b248dd8519d56bc9ba089bc2f746b869` | **EXACT** |
| `runs/s7_v2/trained/model_config.json` | `2ee1e05e1c5dc59c4580f3afa8e460d03eeb3187c03669d024afacd035cc87d0` | `2ee1e05e1c5dc59c4580f3afa8e460d03eeb3187c03669d024afacd035cc87d0` | **EXACT** |

---

## 2. Aggregate Regression Summary (`N = 10` Holdout Cubes, `40` Candidates) vs. `HAG-50`

| Metric | `HAG-50` (Same 10 Cubes) | **`HAG-56` Unchanged Direct (`10` Best / `40` Cands)** | Verdict vs `HAG-50` & `HAG-52` Gates |
|---|---:|---:|---|
| **Sections with Tier-1 Pass (0 fallbacks)** | `10 / 10` (post-hoc) | **`10 / 10` (`100%`)** | **PASS** (`0` failed sections) |
| **Candidates Tier-1 Pass / Evaluated** | — | **`31 / 40` (`77.5%`)** (`4` build fail, `5` gate fail) | Full failure log in §4 |
| **100% `1×1` Whole Solids & Grounded `oid=8`** | `10 / 10` | **`10 / 10`** (`36/36` built cands) | **PASS** (`0` scaled tiles, `0` ungrounded) |
| **Intended / Saved Replay (`ALIVE + REST`)** *(separate)* | `9 / 10` (`pixelland_s00` `DEAD@745`) | **`10 / 10` best** (`36 / 36` built cands) | **IMPROVED (+1: `pixelland_s00` fixed!)** |
| **Fresh `_check` (`PASS/FAIR/ACTIVE+REST`)** *(separate)* | `10 / 10` | **`10 / 10` best** (`34 / 36` built cands) | **PASS** (`2` pad-only cands `p=0` inactive) |
| **Fresh `s7_tap_windows`: `0` taps `< 17` ticks** | `9 / 10` (`werq_s00` `62.5 ms`) | **`10 / 10` (`100%`)** (`9 / 10` `all_4_tick_taps=alive`!) | **IMPROVED (+1: `werq_s00` fixed!)** |
| **Mean `min_window_ms`** | `199.2 ms` | **`298.4 ms`** (`+99.2 ms`) | **IMPROVED** (`100% >= 291.7 ms`) |
| **Cadence: Mean `pace_gap` (Max `pace_gap`)** | **`1.1484`** (`2.9651`) | **`2.2234`** (`4.1307`) | **REGRESSED (`+1.075` mean; FAILS `HAG-52` `<=0.75 / <=1.50` gate!)** |
| **Total Grounded `oid=8` Hazards** | **`75`** (mean `7.5`) | **`44`** (mean `4.4`; `werq_s00` has **`1`**) | **REGRESSED (`-31` spikes; `werq_s00` fails `>=4` gate!)** |
| **Trigger Use (Best 10 / All 40 Cands)** | `5` active sections | **Best: `3/3` active (`int=3, fr=3, 0` dormant)**; All: `20` emitted (`3` fresh-skipped) | **0 dormant on best** (`3` skipped-pad cands rejected by gate) |
| **Repeated Layouts (Canonical `c0`-rel SHA-256)** | — | **`0` duplicates** (`36/36` built unique; `10/10` best unique) | **PASS (0 repeated layouts)** |
| **Height Diversity (`maxH` / `levels` / `route_land_min`)** | `route_land_min` down to `1.0` | **`maxH` hist `{1: 3, 2: 7}`** (`levels {1: 3, 2: 7}`); **`min(route_land_min) = 2.0`** | **Landings PASS (`>=2.0`); height capped at `<=2` on best** *(cands reached `maxH=3..4`)* |

---

## 3. Per-Section Holdout Table (`HAG-50` vs. `HAG-56` Unchanged Direct Best)

Equal-scale 3-panel PNGs (`1. RAW STAGE-2` / `2. HAG-50 SNAPPED` / `3. HAG-56 DIRECT`, clean & annotated) saved in `scratch/HAG-56/pngs/<sec>_compare_{clean,annotated}.png`.

| Section | Pass Cands (`Best`) | `1×1` Solids | `oid=8` Hazards (`H50 → H56`) | Triggers (`em / int / fr`) | Intended Replay (`H50 orig → H56 int`) | Fresh `_check` (`p`, `pace_gap`: `H50 → H56`) | `min_win_ms` (`H50 → H56`) | `tap<17` (`H50 → H56`) | `maxH` | Layout SHA |
|---|---|---|---|---|---|---|---:|---|---:|---|
| **`pixelland_s00`** | `2/4` (`c1`) | `7/7` | `6 → 4` | `1 / 1 / 1` | **`DEAD@745 → OK+REST`** | `p=3→1` (`2.13 → 4.13`) | `270.8 → 350.0` | `0 → 0` | `1` | `630831c2` |
| **`pixelland_s01`** | `3/4` (`c1`) | `38/38` | `4 → 4` | `0 / 0 / 0` | `OK+REST → OK+REST` | `p=2→3` (`0.28 → 0.72`) | `125.0 → 291.7` | `0 → 0` | `2` | `ad4f66c5` |
| **`pixelland_s03`** | `4/4` (`c0`) | `20/20` | `11 → 4` | `0 / 0 / 0` | `OK+REST → OK+REST` | `p=5→3` (`0.44 → 1.56`) | `154.2 → 291.7` | `0 → 0` | `2` | `bcfbdd9d` |
| **`pixelland_s04`** | `3/4` (`c0`) | `34/34` | `8 → 6` | `0 / 0 / 0` | `OK+REST → OK+REST` | `p=6→4` (`0.87 → 1.13`) | `237.5 → 291.7` | `0 → 0` | `2` | `be60ac0e` |
| **`pixelland_s06`** | `4/4` (`c0`) | `33/33` | `8 → 4` | `0 / 0 / 0` | `OK+REST → OK+REST` | `p=5→3` (`0.13 → 2.13`) | `100.0 → 291.7` | `0 → 0` | `2` | `768939fa` |
| **`pixelland_s07`** | `4/4` (`c1`) | `39/39` | `4 → 4` | `0 / 0 / 0` | `OK+REST → OK+REST` | `p=4→3` (`1.70 → 2.70`) | `220.8 → 291.7` | `0 → 0` | `2` | `1476452e` |
| **`werq_s00`** | `2/4` (`c1`) | `3/3` | `2 → 1` | `0 / 0 / 0` | `OK+REST → OK+REST` | `p=2→1` (`2.97 → 3.97`) | `391.7 → 295.8` | **`1 → 0`** | `1` | `8e87239c` |
| **`werq_s01`** | `3/4` (`c3`) | `20/20` | `9 → 4` | `0 / 0 / 0` | `OK+REST → OK+REST` | `p=5→3` (`0.04 → 1.96`) | `141.7 → 291.7` | `0 → 0` | `2` | `ae561d96` |
| **`werq_s02`** | `3/4` (`c2`) | `34/34` | `12 → 7` | `1 / 1 / 1` | `OK+REST → OK+REST` | `p=4→3` (`0.97 → 1.97`) | `145.8 → 291.7` | `0 → 0` | `2` | `ed380dcf` |
| **`werq_s03`** | `3/4` (`c1`) | `10/10` | `11 → 6` | `1 / 1 / 1` | `OK+REST → OK+REST` | `p=3→3` (`1.97 → 1.97`) | `204.2 → 295.8` | `0 → 0` | `1` | `05a6ae52` |

---

## 4. Complete Failure & Ignored-Token Diagnostics (All 40 Candidates)

### A. All `9` Failed Candidates (`9 / 40 = 22.5%` — Zero Fallbacks Counted)
1. **`BUILD_FAILED: no_usable_stage1_events_in_margin` (`4` candidates):**
   - `pixelland_s00 c3`, `werq_s00 c2`, `werq_s00 c3`, `werq_s01 c0`.
   - **Root cause:** On `s00` sections, `c0 = 630.0` (2 s lead-in) trims the first `21` blocks of the 95-step Stage-1 span, leaving only `~18` grid columns (`nx`); combined with `bx_lo = 2`, `bx_hi = nx - 7`, and `span_needed = 6..10`, all Stage-1 events fell outside `[bx_lo, bx_hi]`!
2. **`FAILED_GATES: fresh_check_inactive` (`2` candidates):**
   - `pixelland_s00 c0`, `werq_s02 c0`.
   - **Root cause:** Only a single `pad` survived margin filtering (`0` manual jumps), so both intended replay and fresh `_check` cleared with `p = 0` (`is_active == False`).
3. **`FAILED_GATES: dormant_or_skipped_trigger_on_fresh_check` (`3` candidates):**
   - `pixelland_s01 c3` (`trig 2 -> fresh 1`), `pixelland_s04 c2` (`trig 1 -> fresh 0`), `werq_s03 c2` (`trig 2 -> fresh 1`).
   - **Root cause:** Ground-level `PinkPad`/`YellowPad` had a `2–3`-block gap that press-minimizing `sim.search` could jump cleanly *over* (skipping the pad).

### B. Ignored Stage-1 Tokens Across All `40` Candidates (`142` Total Filtered)
- **`outside_safe_margin`: `76`** (`53.5%` — largest single cause of `pace_gap` collapse!)
- **`too_close_to_prev`: `35`** (`24.6%` — `MIN_GAP = 6..10` blocks rejects `4–5`-block Stage-1 jump chains!)
- **`unsupported_in_cube_whole_block_v1`: `23`** (`16.2%` — `12` `grav_flip`, `4` `speed_change`, `3` `pad_blue`, `1` `size_flip`, `1` `orb_blue`, `1` `orb_green`, `1` `orb_black`)
- **`insufficient_exit_runway`: `8`** (`5.6%`)
- **By action:** `press_start` (`85`), `grav_flip` (`12`), `pad_yellow` (`10`), `orb_yellow` (`9`), `press_start+orb_yellow` (`5`), `pad_pink` (`4`), `speed_change` (`4`), `synth_jump+orb_yellow` (`4`), `pad_blue` (`3`), others (`1` each).

---

## 5. Honest Verdict & Next Engineering Priorities (No Tuning Done Here)

- **What `whole_block_v1` (unchanged HAG-54) ALREADY proves on unseen holdout:**
  - `10/10` Tier-1 section pass (`0` fallbacks), `10/10` `100%` `1×1` squares & grounded `oid=8` spikes, `10/10` `ALIVE+REST` on intended replay (fixing `pixelland_s00`), `10/10` `PASS/FAIR/ACTIVE+REST` + `0` short taps `< 17` ticks (fixing `werq_s00`), `9/10` `all_4_tick_taps = alive`, `0` repeated layouts (`36/36`), `min(route_land_min) = 2.0`, `0` dormant triggers on all 10 selected best sections, and massive tap-window headroom (`298.4 ms` mean vs `199.2 ms` in HAG-50).
- **Why unchanged `whole_block_v1` FAILS promotion today (must NOT promote without a v2 pass):**
  - **Cadence & obstacle density regressed sharply** (`mean pace_gap = 2.2234` vs `HAG-50`'s `1.1484` and `HAG-52`'s `<= 0.75` target; `44` vs `75` spikes; `werq_s00` only `1` spike and `p = 1`) because `bx_hi = nx - 7` + `MIN_GAP = 6..10` discarded `119` valid Stage-1 press/trigger tokens (`76` margin + `35` spacing + `8` exit)!
  - **Height diversity on selected best sections stayed `1..2` blocks** (even though `s06 c3` reached `maxH = 4` and `s06 c1`/`s07 c0`/`werq_s03 c0` reached `maxH = 3`, because pad candidates had fewer manual presses and lost on `-pace_gap`).
- **Clear, surgical fixes for a future `whole_block_v2` (NOT applied here):**
  1. Tighten margins (`bx_lo = 1`, `bx_hi = nx - 4` for ground jumps) and normal jump spacing (`6 → 4..5` blocks — we have `~190 ms` of spare tap-window headroom above `100 ms`!).
  2. Guard ground pads with a `>= 5`-block spiked pit or raised ceiling/wall so `sim.search` cannot jump over a pad (`eliminating the 3 skipped-trigger failures`).
  3. On `s00` sections (`c0 = 630`), align Stage-1 step coordinates to `c0` (or sample `n_steps` matching `[c0, c1_grid]`) instead of losing `21` blocks of Stage-1 events to lead-in clipping!
