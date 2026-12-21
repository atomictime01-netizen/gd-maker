# HAG-51 — General Boundary & Step-Off Variants on the 3 `HAG-50` Regressions

- **Work ID:** `HAG-51` (`conv-14a073` / `conv-939a9c`)
- **Author:** Mira (`mira-mxtw2kso`)
- **Date:** `2026-12-20`
- **Scope:** Strictly the **3 flagged `HAG-50` cases** (`pixelland_s00 c4`, `werq_s00 c1`, `werq_s03 c7`) × **4 general non-hardcoded boundary/step-off variants** each (`12` evaluations total).
- **Execution & Boundaries:** Single serial pass (`run_hag51.py`, pre-run SHA-256 `b9f51834af15f4b663fb0f3ceeb545d6118b53d3500631e0a9fa702607c56ce8`, **`26.6 s`** total, RAM `5.02 → 4.85 GB` free / `16.65 GB` total). Zero duplicate runs, zero extra variants, zero hardcoded fixes, zero repo/freeze/prior-scratch edits (`git status --short`: `?? .agent-workflow/` only). **CPU released immediately and handed directly to `jim-mxuujmdq` for `HAG-32` (`outbox/hag51-cpu-release-jim.json`).**

---

## 1. General Variants Tested (All Preserve `100%` `1×1` Squares, `100%` Grounded `oid=8` Spikes & Active Triggers)

1. **`V1_top_backed`:** Require raw solid occupancy in the **upper half** of target row `by` (`top_half_occ > 0`) for `backed_cols`, and disallow unbacked upstream (`bx - 1`) extension on Fix-1 snapped-up landings.
2. **`V2_overhang_trim`:** Trim rightmost `backed_col` when its right half is empty (`right_half_occ == 0`) immediately upstream of a floor spike, and step down thin (`occ < 0.50`, `right_half_occ == 0`) `bx == 0` boundary slivers on replay death.
3. **`V3_v1_plus_v2`:** Combined `V1 + V2`.
4. **`V4_v3_plus_bufcol`:** `V3` + also test player-center column `bx_center` in Rule A for low `15u` buffer-landing catches.

---

## 2. Per-Case Results & Honest Failures (`0 / 4` Variants Satisfied All 6 Criteria Simultaneously)

Equal-scale stacked comparison PNGs (clean & annotated: `ORIG` + `V1..V4`) are saved in `scratch/HAG-51/pngs/<case>_variants_{clean,annotated}.png`.

### Case 1 — `pixelland_s00` (cand `4`) | Orig: `p=4, gap=1.13, win=75.0 ms, haz=9` | `HAG-50`: `p=3, gap=2.13, win=270.8 ms, haz=6, DEAD@745`

| Variant | `1×1` Solids | `oid=8` Spikes | Exact Orig Replay | Fresh `_check` (`p` / `gap` / `win`) | Fresh `tap<17` / `4-tap` | Active Triggers | All 6 Criteria? | Failed Criteria |
|---|---:|---:|---|---|---|---|:---:|---|
| `V1_top_backed` | `11/11` | `7` (`+1`) | **`DEAD@745`** | **`PASS/UNFAIR`** (`4` / `1.13` / **`8.3 ms`**) | **`2/3`** / `dead` | `N/A` (0) | **NO** | `orig_replay`, `fresh_fair`, `taps>=70ms` |
| `V2_overhang_trim` | `13/13` | `6` (`0`) | **`DEAD@745`** | `PASS/FAIR` (`3` / `2.13` / `270.8 ms`) | `0/1` / `dead` | `N/A` (0) | **NO** | `orig_replay`, `cadence` |
| `V3_v1_plus_v2` | `11/11` | `7` (`+1`) | **`DEAD@745`** | **`PASS/UNFAIR`** (`4` / `1.13` / **`8.3 ms`**) | **`2/3`** / `dead` | `N/A` (0) | **NO** | `orig_replay`, `fresh_fair`, `taps>=70ms` |
| `V4_v3_plus_bufcol` | `11/11` | `7` (`+1`) | **`DEAD@745`** | **`PASS/UNFAIR`** (`4` / `1.13` / **`8.3 ms`**) | **`2/3`** / `dead` | `N/A` (0) | **NO** | `orig_replay`, `fresh_fair`, `taps>=70ms` |

- **Honest Failure Diagnosis:** `V1/V3/V4` removed unbacked `col 5` (`y=60`), which restored exact cadence (`p=4, gap=1.13`) and recovered `+1` spike (`6 → 7`), **but** forced a tight landing onto `1`-block `col 6` right past the spike at `765`, breaking fresh fairness (`8.3 ms UNFAIR`, `2/3` taps `<17`). `V2`'s `bx == 0` stepdown did not trigger because `col 0`'s combined `[630..645]` occupancy at `by=1` was `0.50` (not `< 0.50`), leaving `V2` identical to `HAG-50`. `V4`'s `bx_center` (`col 2`) catch still could not overcome `col 0`'s `+22.5u` right overhang at the `c0 = 630` boundary.

---

### Case 2 — `werq_s00` (cand `1`) | Orig: `p=3, gap=1.97, win=237.5 ms, haz=6` | `HAG-50`: `p=2, gap=2.97, win=391.7 ms, haz=2, t<17=1`

| Variant | `1×1` Solids | `oid=8` Spikes | Exact Orig Replay | Fresh `_check` (`p` / `gap` / `win`) | Fresh `tap<17` / `4-tap` | Active Triggers (`YellowJumpRing`) | All 6 Criteria? | Failed Criteria |
|---|---:|---:|---|---|---|---|:---:|---|
| `V1_top_backed` | `28/28` | `2` (`0`) | `ALIVE+REST` | `PASS/FAIR` (`2` / `2.97` / `391.7 ms`) | **`1/2`** (`62.5 ms`) / `dead` | Preserved (`orig`/`same`; skipped on `fresh`) | **NO** | `cadence`, `taps>=70ms` |
| `V2_overhang_trim` | `28/28` | `2` (`0`) | `ALIVE+REST` | `PASS/FAIR` (`2` / `2.97` / `391.7 ms`) | **`1/2`** (`62.5 ms`) / `dead` | Preserved (`orig`/`same`; skipped on `fresh`) | **NO** | `cadence`, `taps>=70ms` |
| `V3_v1_plus_v2` | `28/28` | `2` (`0`) | `ALIVE+REST` | `PASS/FAIR` (`2` / `2.97` / `391.7 ms`) | **`1/2`** (`62.5 ms`) / `dead` | Preserved (`orig`/`same`; skipped on `fresh`) | **NO** | `cadence`, `taps>=70ms` |
| `V4_v3_plus_bufcol` | `28/28` | `2` (`0`) | `ALIVE+REST` | `PASS/FAIR` (`2` / `2.97` / `391.7 ms`) | **`1/2`** (`62.5 ms`) / `dead` | Preserved (`orig`/`same`; skipped on `fresh`) | **NO** | `cadence`, `taps>=70ms` |

- **Honest Failure Diagnosis:** All 4 variants produced the exact same `28/28` geometry as `HAG-50`. Why didn't `V1` (`top_half_occ > 0`) exclude `col 10` (`[930..960, 0..90]`)? Because the raw ascending stair `[952.5..960.0, 45.0..82.5]` rises to `y = 82.5` (inside the upper half `75..90` of `by = 2`), so `top_half_occ[10, 2] > 0` still qualified `col 10`! That kept the gap at `120u` (`810 → 930`), allowing fresh `_check` to skip the `YellowJumpRing` orb with a tight `62.5 ms` (`15`-tick) edge jump (`p = 2` instead of `3`).

---

### Case 3 — `werq_s03` (cand `7`) | Orig: `p=4, gap=0.97, win=216.7 ms, haz=15` | `HAG-50`: `p=3, gap=1.97, win=204.2 ms, haz=11, ALIVE+REST`

| Variant | `1×1` Solids | `oid=8` Spikes | Exact Orig Replay | Fresh `_check` (`p` / `gap` / `win`) | Fresh `tap<17` / `4-tap` | Active Triggers (`Pink`+`Yellow` Pads) | All 6 Criteria? | Failed Criteria |
|---|---:|---:|---|---|---|---|:---:|---|
| `V1_top_backed` | `54/54` | `11` (`0`) | `ALIVE+REST` | `PASS/FAIR` (`3` / `1.97` / `204.2 ms`) | `0/2` / `dead` | BOTH preserved & activated | **NO** | `cadence` (`p=3` vs `4`) |
| `V2_overhang_trim` | `52/52` | **`12` (`+1`)** | `ALIVE+REST` | `PASS/FAIR` (`3` / `1.97` / `204.2 ms`) | `0/2` / `dead` | BOTH preserved & activated | **NO** | `cadence` (`p=3` vs `4`) |
| `V3_v1_plus_v2` | `52/52` | **`12` (`+1`)** | `ALIVE+REST` | `PASS/FAIR` (`3` / `1.97` / `204.2 ms`) | `0/2` / `dead` | BOTH preserved & activated | **NO** | `cadence` (`p=3` vs `4`) |
| `V4_v3_plus_bufcol` | `52/52` | **`12` (`+1`)** | `ALIVE+REST` | `PASS/FAIR` (`3` / `1.97` / `204.2 ms`) | `0/2` / `dead` | BOTH preserved & activated | **NO** | `cadence` (`p=3` vs `4`) |

- **Honest Failure Diagnosis:** `V2/V3/V4` improved hazard retention further (**`11 → 12/15` = `80%` pure `oid=8` spikes!**) with zero regressions (`ALIVE+REST`, `PASS/FAIR 204.2 ms`, `0/2` taps `<17`, both active pads preserved). However, the right-end shelf `col 32` (`[4350..4380, 0..60]`) still had nonzero `right_half_occ` from lower descending slivers (`y < 60`), so `V2` did not trim `col 32`, and press-minimizing `sim.search` still dropped off `x=4380` over the `(4395, 15)` floor spike in `3` presses instead of `4`.

---

## 3. Conclusion

- **Honest Result:** **`0 / 3` flagged cases** satisfied all 6 criteria simultaneously under the 4 general boundary/step-off variants tested (`V1..V4`).
- **Key Takeaway:** `V2` (`overhang_trim`) was completely safe (no new regressions, `+1` spike on `werq_s03` to `12/15`), while `V1` (`top_backed`) caused a **severe fairness regression** on `pixelland_s00` (`270.8 ms → 8.3 ms UNFAIR`). Across the full 12-cube suite, **`HAG-50` remains the best single clean baseline** (`12/12` `100%` `1×1` squares, `12/12` grounded `oid=8` spikes, `89/133` hazards, `12/12` `PASS/FAIR/ACTIVE`, `11/12` exact orig `ALIVE+REST`, `10/12` zero taps `<17`), and these 3 remaining edge cases expose genuine limits of post-hoc `7.5u → 30u` snapping (clipped `c0` boundary slivers, `82.5u` sloped stairs shrinking an orb gap to `120u`, and press-minimizing `sim.search` skipping optional exit jumps on flattened shelves) — supporting the `HAG-40` architectural conclusion that **upstream whole-block (`30u`) representation** is the clean long-term fix rather than stacking deeper post-hoc heuristics.
