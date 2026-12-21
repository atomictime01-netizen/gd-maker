# HAG-54 — Isolated Direct Whole-Block Pilot Report (`Pixelland s02` & `s05`)

- **Work ID:** `HAG-54` (`conv-83a4e5`, CPU handoff `conv-bd034b`)
- **Author:** Jim (`jim-mxuujmdq`)
- **Date:** `2026-12-20 UTC`
- **Design Implemented:** Mira's [HAG-52/DESIGN.md](file:///C:/Users/atomi/HarnessAgents/hive/agents/mira-mxtw2kso/scratch/HAG-52/DESIGN.md) (Direct `30u` whole-block platform spans, active triggers only, arc-driven grounded `30×30` `oid=8` spikes — **zero Stage-2 U-Net calls, zero post-hoc snapping, zero fallback counted as success, zero hand fixes**).
- **Scope & Boundaries:** Pixelland `s02` and `s05` ONLY, max `4` deterministic Stage-1 candidates per section (`8` total), serial single-process execution (`148.42 s`, exit `0`), RAM `4.940 → 4.906 GB` free / `16.648 GB` total, unchanged simulator (`gdsim_736907be1139.dll`), zero repo/workflow writes, zero sealed material, zero retraining/network/spend/pushes. **CPU released directly to Mira (`mira-mxtw2kso`) for HAG-55 immediately upon completion.**

---

## 1. Provenance & Reproducibility

- **Reproducible runner:** [pilot_hag54.py](file:///C:/Users/atomi/HarnessAgents/hive/agents/jim-mxuujmdq/scratch/HAG-54/pilot_hag54.py) (`SHA-256: 31a6c4e709259c4320c6191c8fa0b3e93ddc94e7828d2224c60021b0051645bb`)
- **Direct builder:** [whole_block_v1.py](file:///C:/Users/atomi/HarnessAgents/hive/agents/jim-mxuujmdq/scratch/HAG-54/whole_block_v1.py) (`SHA-256: 0390c2da0b615180a8a9e812f668825868247d8299fee3095821c5d41d47a6ea`)
- **Stage-1 local NumPy model (read-only):** `C:\Users\atomi\OneDrive\Documents\ClaudeCodePro\sonora-root\gd-maker\runs\s7_v2\trained\`
  - `stage1_weights.npz` SHA-256: `55c724fc56f64fd8041a6d57a0fa70b0b248dd8519d56bc9ba089bc2f746b869` (exact match to `TASK-012` `pixelland.json.gz`)
  - `model_config.json` SHA-256: `2ee1e05e1c5dc59c4580f3afa8e460d03eeb3187c03669d024afacd035cc87d0`
  - Sampling: `temperature=1.0`, `top_p=1.0`, deterministic seeds `20261219 + section_index` (`20261221` for `s02`, `20261224` for `s05`).
- **Simulator & Baselines (read-only):** `gdsim_736907be1139.dll`, `TASK-012` `pixelland.json.gz`, Mira `HAG-50/metrics.json`.
- **Full structured output & log:** [metrics.json](file:///C:/Users/atomi/HarnessAgents/hive/agents/jim-mxuujmdq/scratch/HAG-54/metrics.json), [pilot.log](file:///C:/Users/atomi/HarnessAgents/hive/agents/jim-mxuujmdq/scratch/HAG-54/pilot.log).
- **Equal-scale before/after PNGs** (`1. RAW STAGE-2` / `2. HAG-50 SNAPPED` / `3. HAG-54 DIRECT`):
  - [pixelland_s02_compare_clean.png](file:///C:/Users/atomi/HarnessAgents/hive/agents/jim-mxuujmdq/scratch/HAG-54/pngs/pixelland_s02_compare_clean.png), [pixelland_s02_compare_annotated.png](file:///C:/Users/atomi/HarnessAgents/hive/agents/jim-mxuujmdq/scratch/HAG-54/pngs/pixelland_s02_compare_annotated.png)
  - [pixelland_s05_compare_clean.png](file:///C:/Users/atomi/HarnessAgents/hive/agents/jim-mxuujmdq/scratch/HAG-54/pngs/pixelland_s05_compare_clean.png), [pixelland_s05_compare_annotated.png](file:///C:/Users/atomi/HarnessAgents/hive/agents/jim-mxuujmdq/scratch/HAG-54/pngs/pixelland_s05_compare_annotated.png)

---

## 2. Best Tier-1 Direct Whole-Block (`HAG-54`) vs. `HAG-50` Baseline

Saved/intended-route replay (`intended_replay`) is reported **completely separately** from fresh independent fairness (`S._check`, `band="sm"`).

| Metric | `pixelland_s02` `HAG-50` | **`pixelland_s02` `HAG-54` (`s1_c3`)** | `pixelland_s05` `HAG-50` | **`pixelland_s05` `HAG-54` (`s1_c0`)** |
|---|---:|---:|---:|---:|
| **Tier-1 Pass (No Fallback)** | post-hoc snapped | **`4 / 4` PASS** (selected `c3`) | post-hoc snapped | **`4 / 4` PASS** (selected `c0`) |
| **`1×1` Whole Solids (`0` scaled)** | `47/47` (`100%`) | **`30/30` (`100%`)** | `15/15` (`100%`) | **`35/35` (`100%`)** |
| **Hazards (`30×30` grounded `oid=8`)** | `8/8` (`100%` grd) | **`8/8` (`100%` grd)** | `6/6` (`100%` grd; `0.83` R-feat) | **`6/6` (`100%` grd; `1.00` R-feat)** |
| **Triggers Emitted / Active / Dormant** | `1` orb / `0` act / `1` dormant | **`1` YellowOrb / `1` act (int & fresh) / `0` dormant** | `1` pad / `0` act / `1` dormant | **`0` emitted / `0` dormant** *(c1/c2 had `1/1` active YellowOrb)* |
| **Saved / Intended Replay + Rest** | `ALIVE + REST` (`same_input`) | **`ALIVE + REST`** (`4` req presses, `min_win=291.7 ms`, `0` taps `<17`, YellowOrb active) | `ALIVE + REST` (`same_input`) | **`ALIVE + REST`** (`4` req presses, `min_win=291.7 ms`, `all_4_tick_taps=alive`, `0` taps `<17`) |
| **Fresh `_check` (`band=sm`)** | `PASS / FAIR / ACTIVE + REST` | **`PASS / FAIR / ACTIVE + REST`** | `PASS / FAIR / ACTIVE + REST` | **`PASS / FAIR / ACTIVE + REST`** |
| **Cadence (`presses` / `target` / `pace_gap`)** | `5` / `4.56` / **`0.44`** | `4` / `4.56` / **`0.56`** (`+0.12`) | `5` / `5.13` / **`0.13`** | `4` / `5.13` / **`1.13`** (`+1.00` — see §4) |
| **Fresh `min_window_ms`** | `220.8 ms` | **`291.7 ms`** (`+70.9 ms`) | `141.7 ms` | **`291.7 ms`** (`+150.0 ms`, `2.06×`) |
| **Fresh `s7_tap_windows`: `taps<17` / `min_tap_ms`** | `0/3` / `204.2 ms` (`dead`) | **`0/3` / `291.7 ms`** (`dead` on orb hold) | **`1/4` FAIL** (`12.5 ms`!) | **`0/4` PASS / `291.7 ms` (`all_4_tick_taps=alive`!)** |
| **Landings (`route_land_min` / `land_2b_share`)** | `1.0` / `0.70` | **`6.0` / `1.00`** | `1.0` / `0.50` | **`4.0` / `1.00`** |
| **Readability (`big_piece` / `top_run_3b` / `notches` / `specks` / `slivers`)** | `0.87 / 0.59 / 0 / 0 / 0` | **`1.00 / 1.00 / 0 / 0 / 0`** | `0.73 / 0.00 / 0 / 0 / 0` | **`1.00 / 1.00 / 0 / 0 / 0`** |
| **`hazard_gap_unclear_share`** | `0.00` | `0.14` *(1 pit spike adjacent to 2-high wall)* | `0.00` | **`0.00`** |
| **`rule_composite_v1`** | `3.8760` | **`4.3065`** (`+0.4305`) | `3.3973` | **`4.2917`** (`+0.8944`) |

**Key wins vs `HAG-50`:**
1. **Eliminates `pixelland_s05`'s short-tap failure:** `taps_under_17_ticks` drops from **`1/4` (`12.5 ms`) → `0/4` (`291.7 ms` min, `all_4_tick_taps = alive`)**, while raising `min_window_ms` from `141.7 → 291.7 ms` and `rule_composite_v1` from `3.40 → 4.29`.
2. **Activates `YellowJumpRing` cleanly on `pixelland_s02` (`c3`):** `1/1` active orb on both intended replay and fresh `_check` (`0` dormant triggers, vs `HAG-50`'s dormant floating orb on `s02` and dormant floor pad on `s05`).
3. **Perfect architectural geometry:** `1.00` `big_piece_share`, `1.00` `top_run_3b_share`, `1.00` `land_2b_share`, `route_land_min = 4.0–6.0` (vs `1.0`), `0` notches/specks/slivers, `100%` `1×1` squares and grounded `oid=8` spikes.

---

## 3. All 8 Evaluated Candidates (Complete Failure & Provenance Log)

Zero candidates failed strict Tier-1 build/replay/fairness/tap/trigger invariants (`8/8` PASS, `0` fallbacks used). All filtered/ignored Stage-1 tokens are logged transparently below:

| Sec | Cand (Seed) | Status | `1×1` | `oid=8` | Triggers (`int/fr`) | Intended Replay | Fresh `_check` | `p` (`pace_gap`) | `min_win` / `tap<17` / `4t` | `landMin` | `comp_v1` | Stage-1 Tokens Filtered / Ignored (Reasons) |
|---|---|---|---|---:|---|---|---|---|---|---:|---:|---|
| `s02` | `c0` (`20261221`) | PASS | `8/8` | `3/3` | `0 (0/0)` | `OK+REST` (`2p`) | `PASS/FAIR+REST` | `2` (`2.56`) | `295.8` / `0` / `alive` | `3.0` | `4.052` | `pad_blue@76`, `grav_flip@82,90` (unsupported); `press@47` (`too_close_to_prev`) |
| `s02` | `c1` (`20261221`) | PASS | `34/34` | `4/4` | `0 (0/0)` | `OK+REST` (`3p`) | `PASS/FAIR+REST` | `3` (`1.56`) | `291.7` / `0` / `alive` | `5.0` | `4.250` | `orb_red@74` (`outside_safe_margin`); `press@39` (`too_close_to_prev`) |
| `s02` | `c2` (`20261221`) | PASS | `34/34` | `4/4` | `0 (0/0)` | `OK+REST` (`3p`) | `PASS/FAIR+REST` | `3` (`1.56`) | `291.7` / `0` / `alive` | `6.0` | `4.250` | `grav_flip@61` (unsupported); `press@23,38,42` (`too_close_to_prev`) |
| **`s02`** | **`c3` (`20261221`, BEST)** | **PASS** | **`30/30`** | **`8/8`** | **`1 YellowOrb (1/1)`** | **`OK+REST` (`4p`)** | **`PASS/FAIR+REST`** | **`4` (`0.56`)** | **`291.7` / `0` / `dead`** | **`6.0`** | **`4.307`** | `press@73,81` (`outside_safe_margin`) |
| **`s05`** | **`c0` (`20261224`, BEST)** | **PASS** | **`35/35`** | **`6/6`** | **`0 (0/0)`** | **`OK+REST` (`4p`)** | **`PASS/FAIR+REST`** | **`4` (`1.13`)** | **`291.7` / `0` / `alive`** | **`4.0`** | **`4.292`** | `speed_change@82` (unsupported); `press@49` (`too_close_to_prev`) |
| `s05` | `c1` (`20261224`) | PASS | `8/8` | `6/6` | `1 YellowOrb (1/1)` | `OK+REST` (`3p`) | `PASS/FAIR+REST` | `3` (`2.13`) | `300.0` / `0` / `dead` | `3.0` | `4.069` | `press@7` (`outside_safe_margin`); `grav_flip@66` (unsupported); `press@57` (`too_close_to_prev`) |
| `s05` | `c2` (`20261224`) | PASS | `11/11` | `6/6` | `1 YellowOrb (1/1)` | `OK+REST` (`3p`) | `PASS/FAIR+REST` | `3` (`2.13`) | `295.8` / `0` / `dead` | `3.0` | `4.094` | `pad_yellow@4` (`outside_safe_margin`); `orb_dash@80`, `speed_change@91` (unsupported); `orb_yellow@42` (`too_close_to_prev`) |
| `s05` | `c3` (`20261224`) | PASS | `13/13` | `3/3` | `0 (0/0)` | `OK+REST` (`2p`) | `PASS/FAIR+REST` | `2` (`3.13`) | `295.8` / `0` / `alive` | `3.0` | `4.088` | `pad_yellow@4`, `press@81,94` (`outside_safe_margin`); `press@45,62` (`too_close_to_prev`) |

---

## 4. Honest Gaps & Refinements Needed Before Frozen 10-Section Holdout

1. **Cadence (`pace_gap`) under-density on `s05` (`1.13` vs `HAG-50`'s `0.13`, mean across 2 sections `0.85` vs `HAG-52`'s `<= 0.75` target):**
   - Root cause is directly visible in the ignored-token log: conservative `MIN_GAP = 6` blocks (`12` Stage-1 steps) and `bx_hi = nx - 7` (`6`-block exit margin) dropped 1–2 valid Stage-1 `press_start`s per candidate (e.g., `s05 c0` dropped `step 49`, `s02 c3` dropped `step 73`).
   - Because achieved tap windows are enormous (`291.7–300.0 ms`, `3×` the `100 ms` floor!) and landings are `3–6` blocks wide (vs `2.0` minimum), relaxing normal jump spacing from `6 → 5` blocks (and `bx_hi` from `nx - 7 → nx - 5` for ground jumps) will recover the 5th press on `s05` while keeping `min_window_ms >= 150 ms` and `route_land_min >= 2.0`.
2. **Orb pit `hazard_gap_unclear_share` (`0.14` on `s02 c3`, `0.20` on `s05 c2`):**
   - Placing a floor spike in the rightmost pit column flush against a `+2`-block landing wall triggers `hazard_gap_unclear_share`; skipping the final pit spike column (or keeping a 1-block flat apron) keeps the orb pit `100%` unskippable (`5` spikes) while returning `hazard_gap_unclear_share` to `0.00`.
3. **Unsupported Stage-1 tokens (`grav_flip`, `pad_blue`, `orb_dash`):**
   - `3/8` Stage-1 routes emitted `grav_flip`/`pad_blue` or `orb_dash`, which `whole_block_v1` explicitly ignores and logs rather than emitting ungrounded gravity corridors. Worth keeping logged and preferring non-flip candidates (or adding explicit cube gravity-ceiling support in a later slice).
4. **Beat alignment (`beat_offsets_blocks`):**
   - Current pilot preserved raw Stage-1 `bx` without snapping takeoffs to the 8-beat grid (`beat_offsets_blocks` ranged `0.09–2.64` blocks). Optional `±1`–`2`-block beat quantization (`HAG-52 §2.2`) is an easy next improvement.
5. **Pilot scope:** Only the `2` designated dev sections (`pixelland s02`, `s05`) were run; the `10` primary holdout sections (`HAG-52 §4.1`) remain strictly untouched for frozen holdout evaluation.
