# HAG-46 — Preserve Original Route at Walls & Exits (`s02` & `s05` Only)

- **Work ID:** `HAG-46` (`conv-ac9bc6`)
- **Author:** Mira (`mira-mxtw2kso`)
- **Date:** `2026-12-20`
- **Objective:** Fix `HAG-45`'s **`s02` left-wall collision (`DEAD @ x=3205.2`)** and **`s05` descending exit (`resting_at_exit=False`)** using minimal whole-block (`30×30u`) edits on `s02` (cand `7`) and `s05` (cand `0`) only, with **zero further hazard removal** vs `HAG-45`.
- **Execution & Boundaries:** Single lightweight process (`OMP/OPENBLAS/MKL_NUM_THREADS=1`, `gdsim_736907be1139.dll`, `32.21 s`, RAM `2.185 -> 1.987 GB` free / `16.648 GB` total). Isolated `scratch/HAG-46/` only; `HAG-42/`, `HAG-45/`, frozen ranker, and `gd-maker` repo completely untouched (`git status --short`: `?? .agent-workflow/` only). Zero network/spend. **CPU released immediately upon completion.**

---

## 1. Equal-Scale Matched Previews (`scratch/HAG-46/`)

| Section | Panel Size (Clean / Annotated) | Stacked Clean | Stacked Annotated | Individual Equal-Scale PNGs |
|---|---|---|---|---|
| **Pixelland `s02` (cand `7`)** | `951×310` / `951×336` px | `s02_compare_clean.png` | `s02_compare_annotated.png` | `s02_01_original_preview.png`, `s02_02_shape_correct_preview.png`, `s02_03_hag46_wall_exit_fix.png` |
| **Pixelland `s05` (cand `0`)** | `955×310` / `955×336` px | `s05_compare_clean.png` | `s05_compare_annotated.png` | `s05_01_original_preview.png`, `s05_02_shape_correct_preview.png`, `s05_03_hag46_wall_exit_fix.png` |

---

## 2. Minimal Whole-Block Edits Over `HAG-45` (General Algorithmic Rules, 0 Further Hazard Loss)

1. **`s02` (`Rule A: buffer_jump_ceil_snap`) — `+1` whole block at `(bx=17, by=1)` (`[3120.0, 30.0, 3150.0, 60.0]`):**
   - **Root cause found in tick trace:** On `orig_route`, the player held a buffer press (`t=459..478`) while descending onto the fractional `y_top=37.5` sliver (`t=478`, `x=3144.2`). Floor-snapping `37.5 -> 30.0` delayed touchdown to `t=482` (4 ticks *after* `inp` released at `t=479`), so the cube never jumped and slammed into `col 20` at `x=3205.2`.
   - **Minimal edit:** Raising the upstream backed cell `(17, 1)` to `ceil(37.5 / 30) = 60.0` (`48 -> 49` whole `1×1` squares, `0` hazards touched) catches the falling cube from above (`y=75.5` at `t=456`) while `inp=True` is held — restoring the exact buffer jump cleanly over `col 20..22` and all `6` spikes through resting exit!
2. **`s05` (`Rule B: exit_phase_upstream_align`) — `1`-block horizontal shift `(37, 2) -> (36, 2)` (`[7590..7620, 60..90] -> [7560..7590, 60..90]`):**
   - **Root cause found in tick trace:** Retaining the exit `y_top=90` tower on `col 37` (`right=7620`) extended `+20.6u` past the original narrow `7599.4` sliver, leaving tick `1007` (`x=7706.7`) mid-drop at `y=27.4` (`resting_at_exit=False`). Upstream `backed_col` `col 36` (`right=7590`) had only `3` harmless outer-box rising snap-up ticks (`t=883..885`, `ry=102.4..104.1`) and zero inner `9×9` crash-box overlap.
   - **Minimal edit:** Shifting that single top block `(37, 2) -> (36, 2)` (`15 -> 15` whole `1×1` squares, `0` net block delta, `0` hazards touched) drops `max |dy|` from `40.82u` to **`19.39u`** and restores **`resting_at_exit = True` (`y=15.0`)** while keeping the `3`-block tower height (`y=90`) that prevents `HAG-42`'s `29.2 ms` cheese-skip!

---

## 3. Hazard Losses, Exact Original Replay & Fresh Fairness / Tap Results

| Metric | `s02` Orig | `s02` HAG-45 | **`s02` HAG-46** | `s05` Orig | `s05` HAG-45 | **`s05` HAG-46** |
|---|---:|---:|---:|---:|---:|---:|
| Whole `1×1` squares / total solids | `9/77` (`11.7%`) | `48/48` (`100%`) | **`49/49` (`100%`)** | `2/41` (`4.9%`) | `15/15` (`100%`) | **`15/15` (`100%`)** |
| Sub-block scaled tiles / `<1`-blk specks | `68` / `4` | `0` / `0` | **`0` / `0`** | `39` / `5` | `0` / `0` | **`0` / `0`** |
| Grounded `30×30` `oid=8` spikes kept | `12` (`3` std) | `6` (`6` std) | **`6` (`6` std)** | `8` (`4` std) | `6` (`6` std) | **`6` (`6` std)** |
| **Further hazards removed vs `HAG-45`** | — | — | **`0`** (`6/12` vs orig) | — | — | **`0`** (`2/8` vs orig) |
| Orbs / Pads preserved | `1` / `0` | `1` / `0` | **`1` / `0`** | `0` / `1` | `0` / `1` | **`0` / `1`** |
| **Exact orig replay: alive / ticks** | `True` (`1030/1030`) | `False` (`DEAD@3205.2`) | **`True` (`1030/1030`)** | `True` (`1008/1008`) | `True` (`1008/1008`) | **`True` (`1008/1008`)** |
| **Exact orig replay: `resting_at_exit` / last `(x, y)`** | `True` (`3859.5, 15.0`) | `False` (`3205.2, 52.3`) | **`True` (`3859.52, 15.0`)** | `True` (`7706.7, 15.0`) | `False` (`7706.7, 27.4`) | **`True` (`7706.7, 15.0`)** |
| Exact orig replay: `max \|dy\|` | `0.00u` | `72.21u` | `61.06u` | `0.00u` | `40.82u` | **`19.39u`** |
| **`comfortable()` on surviving orig inputs (`min_ms` / `<17` taps)** | `237.5 ms` / `0/3` | N/A (dead) | **`220.8 ms` / `0/3`** (`[237.5, 220.8, 241.7, 387.5]`) | `112.5 ms` / `0/4` | `141.7 ms` / `0/4` | **`141.7 ms` / `0/4`** (`[225.0, 141.7, 141.7, 425.0]`) |
| **Fresh `song_v2._check` (`band=sm`)** | `PASS / FAIR / ACTIVE` | `PASS / FAIR / ACTIVE` | **`PASS / FAIR / ACTIVE` (`resting_at_exit=True`)** | `PASS / FAIR / ACTIVE` | `PASS / FAIR / ACTIVE` | **`PASS / FAIR / ACTIVE` (`resting_at_exit=True`)** |
| Fresh `_check`: presses vs `pace_target` (`gap`) | `5` vs `4.56` (`0.44`) | `5` vs `4.56` (`0.44`) | **`5` vs `4.56` (`0.44`)** | `5` vs `5.13` (`0.13`) | `5` vs `5.13` (`0.13`) | **`5` vs `5.13` (`0.13`)** |
| Fresh `_check`: `min_window_ms` | `237.5 ms` | `220.8 ms` | **`220.8 ms`** | `112.5 ms` | `141.7 ms` | **`141.7 ms`** (wider than orig) |
| Fresh `_check`: `s7_tap_windows` (`<17` ticks / min / med / hold) | `0/3` / `204.2` / `237.5 ms` / `2` | `0/3` / `220.8` / `237.5 ms` / `2` | **`0/3` / `220.8` / `233.3 ms` / `2`** | `0/4` / `112.5` / `154.2 ms` / `1` | `1/4` / `12.5` / `225.0 ms` / `2` | **`1/4` / `12.5` / `225.0 ms` / `2`** |
| `all_4_tick_taps` (`s7_tap_windows`) | `dead` | `dead` | **`dead`** (same as orig) | `dead` | `dead` | **`dead`** (same as orig) |
| `rule_composite_v1` / frozen `ranker` | `2.592` / `-9.250` | `3.873` / `+5.173` | **`3.801` / `+4.760`** | `2.301` / `-11.089` | `3.397` / `+0.667` | **`3.397` / `+0.667`** |

### Preserved Caveats / Failures (Honest Accounting)
- **Zero failures remain on exact original-input replay + resting exit OR fresh `song_v2._check` fairness/cadence** on either `s02` or `s05`!
- **Two honest caveats preserved from `HAG-45`/originals:**
  1. **`s05` fresh `_check` `s7_tap_windows` reports `1/4` tap `<17` ticks** (`12.5 ms` at `tick=330`, `own_obstacle_ms=1266.7 ms`, narrowed only by the fixed next hold at `tick=398`; all actual obstacle taps are `225.0 / 141.7 / 254.2 ms`, and the surviving original-input `comfortable()` path has **`0/4` taps `<17` ticks**, `min=141.7 ms`).
  2. **`all_4_tick_taps = dead`** on both `s02` and `s05` (matching both raw original candidates, which contain `1–2` hold-only buffer presses).
  3. **Hazard losses vs raw original** remain unchanged from `HAG-45` (`0` further hazards removed): `s02` `6/12` (`1` saw `185`, `3` ungrounded `1725×2`/`458`, `1` clearance-blocked `218`, `1` duplicate `61`); `s05` `2/8` (`1` saw `187`, `1` mid-air ungrounded `1727`).
