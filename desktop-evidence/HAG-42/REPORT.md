# HAG-42 — Isolated Visual & Physics Pilot (`HAG-40` Whole-Square + Proper-Spike Proposal)

- **Work ID:** `HAG-42` (`conv-318a3b`)
- **Author:** Mira (`mira-mxtw2kso`)
- **Date:** `2026-12-20`
- **Inputs (Read-Only):** Cached `TASK-012` Pixelland baseline cube candidates from `gd-maker/.agent-workflow/deliverables/TASK-012/matched_candidates/pixelland.json.gz` & `steps/pixelland_judged.json`:
  - **`s02`** (section index `2`, baseline candidate `7`, `t = [8.292, 12.439]`, `cube`)
  - **`s05`** (section index `5`, baseline candidate `0`, `t = [20.731, 24.877]`, `cube`)
- **Runtime & Guardrails:** Single lightweight Python process (`OMP/OPENBLAS/MKL_NUM_THREADS=1`), `gdsim_736907be1139.dll`, total runtime `10.1 s`, RAM `1.64 GB -> 1.73 GB` free (`16.65 GB` total). Zero repo/workflow edits (`git status --short`: `?? .agent-workflow/` only), zero blind keys accessed, zero heavy pool sweeps (held for Jim `HAG-41` CPU release). Anti-empty guardrail passed on both sections.

---

## 1. Equal-Scale Visual Deliverables (`scratch/HAG-42/`)

All three panels per section are rendered over the **exact same world window** `[x0 - 30, x1 + 30]` at identical scale (`PX = 0.75`, `TALL = 360u`):

| Section | Panel Size (Clean / Annotated) | Stacked Clean Sheet | Stacked Annotated Sheet | Individual Equal-Scale PNGs |
|---|---|---|---|---|
| **Pixelland `s02` (cand `7`)** | `951×310` / `951×336` px | `s02_compare_clean.png` | `s02_compare_annotated.png` | `s02_01_original_preview.png`, `s02_02_shape_correct_preview.png`, `s02_03_whole_square_canonical.png` |
| **Pixelland `s05` (cand `0`)** | `955×310` / `955×336` px | `s05_compare_clean.png` | `s05_compare_annotated.png` | `s05_01_original_preview.png`, `s05_02_shape_correct_preview.png`, `s05_03_whole_square_canonical.png` |

### Visual Findings Confirmed Directly from PNGs
1. **Panel 1 vs Panel 2 (Renderer Truthfulness):**
   - **`s02`:** The razor-thin vertical red needle at `x=3453.6` in Panel 1 is actually circular saw `oid=185` (`wh=10×40, r=2.85`), and the hanging `oid=218` at `x=3281.1, rot=180°` was mistakenly drawn pointing *up* by `panel()`'s geometry heuristic. Orange tile borders expose **`68/77` (`88.3%`)** sub-block scaled thin rectangles.
   - **`s05`:** The giant floating red triangle at `x=6616.9` in Panel 1 is actually circular saw **`oid=187` (`61×61, r=21.87`)**, and the yellow dot at `x=6856.9` is actually a flat **`oid=35` `YellowJumpPad`** (`25×4`) blocked on its left by a `7.5×7.5` speck (`[6841.9..6849.4]`). Orange tile borders expose **`39/41` (`95.1%`)** sub-block scaled thin rectangles.
2. **Panel 3 (Whole-Square + Grounded `oid=8` Canonicalization):**
   - **100.0% whole `1.0×1.0` square blocks** (`44/44` in `s02`, `14/14` in `s05`; `0` sub-block scaled tiles, `0` specks, `0` notches, `0` slivers).
   - **100.0% standard grounded `30×30` `oid=8` spikes** (`7/7` in `s02`, `6/6` in `s05`; `0` saws, `0` squashed/tiny/floating hazards).
   - Preserves `oid=1594` orb in `s02` and `oid=35` `YellowJumpPad` in `s05` (with the blocking `7.5×7.5` speck removed, the pad becomes genuinely usable!).

---

## 2. Raw Counts & Readability Comparison (Original vs Canonicalized)

| Metric | `s02` Original (cand `7`) | `s02` Canonicalized | `s05` Original (cand `0`) | `s05` Canonicalized |
|---|---:|---:|---:|---:|
| Solid rectangles (`rects`) | 52 (`49` sub-30u) | **9 (`0` sub-30u)** | 29 (`28` sub-30u) | **5 (`0` sub-30u)** |
| Solid `LevelObject(1)` total | 77 | **44** | 41 | **14** |
| Whole `1.0×1.0` square blocks | `9` (`11.7%`) | **`44` (`100.0%`)** | `2` (`4.9%`) | **`14` (`100.0%`)** |
| Sub-block scaled thin rects (`128`/`129`) | `68` (`88.3%`) | **`0` (`0.0%`)** | `39` (`95.1%`) | **`0` (`0.0%`)** |
| Solid area (blocks) | 28.56 | 44.00 | 12.59 | 14.00 |
| `< 1`-block speck components | 4 | **0** | 5 | **0** |
| Hazards total | 12 | **7** | 8 | **6** |
| Standard `30×30` `oid=8` spikes | 3 | **7 (`100%`)** | 4 (`1` half-sunk `y=7.5`) | **6 (`100%`)** |
| Circular saws (`info.radius`) | 1 (`oid=185`) | **0** | 1 (`oid=187`) | **0** |
| Non-`30×30` rect hazards | 8 | **0** | 3 | **0** |
| Sideways (`90°`/`270°`) hazards | 0 | **0** | 0 | **0** |
| Strictly grounded hazards | 7 / 12 | **7 / 7 (`100%`)** | 5 / 8 | **6 / 6 (`100%`)** |
| Orbs / Pads preserved | `1` orb / `0` pad | **`1` orb / `0` pad** | `0` orb / `1` pad | **`0` orb / `1` pad** |
| `notches_per_10` / `slivers_per_10` / `speck_share` | `7.71` / `0.75` / `0.055` | **`0.00` / `0.00` / `0.000`** | `4.71` / `0.74` / `0.110` | **`0.00` / `0.00` / `0.000`** |
| `land_2b_share` / `route_land_min` | `0.044` / `0.25` | **`0.778` / `3.00`** | `0.040` / `0.25` | **`0.800` / `2.00`** |
| `big_piece_share` / `hazard_grounded_share` | `0.346` / `0.500` | **`0.773` / `1.000`** | `0.000` / `0.625` | **`0.714` / `0.833`** |
| `rule_composite_v1` / frozen `ranker` score | `2.592` / `-9.250` | **`4.067` / `+4.786`** | `2.301` / `-11.089` | **`3.551` / `+1.539`** |

*(Hazard drops audited in `metrics.json`: `s02` dropped 5 = 1 saw `185`, 2 ungrounded `1725`, 1 clearance-blocked `218` at `y=69`, 1 duplicate overlap `61`; `s05` dropped 2 = 1 saw `187`, 1 ungrounded `1727` at `y=216`.)*

---

## 3. Physics & Replay Verdicts (Including Failures & Root Causes)

| Test | `s02` Original | `s02` Canonicalized | `s05` Original | `s05` Canonicalized |
|---|---|---|---|---|
| **Same-input replay (`orig_inputs`)** | `ALIVE` (`1030/1030`) | **`FAIL (DEAD @ x=3205.2, tick 526/1030)`** | `ALIVE` (`1008/1008`) | **`PASS (ALIVE 1008/1008, resting exit, max \|dy\|=28.98u)`** |
| **`playability.comfortable` on surviving `orig_inputs`** | `ok=True`, min `237.5 ms` | N/A (same-input died) | `ok=True`, min `112.5 ms` | **`ok=True`, min `141.7 ms` (`[225.0, 141.7, 141.7, 425.0]` ms; `0/4` taps `<70 ms`)** |
| **Fresh `song_v2._check` (`band=sm`)** | `PASS / FAIR / ACTIVE` | **`PASS / FAIR / ACTIVE`** | `PASS / FAIR / ACTIVE` | **`PASS / UNFAIR (fair=False) / ACTIVE`** |
| Fresh `_check` presses vs `pace_target` | `5` vs `4.56` (`gap 0.44`) | `6` vs `4.56` (`gap 1.44`) | `5` vs `5.13` (`gap 0.13`) | `4` vs `5.13` (`gap 1.13`) |
| Fresh `_check` `min_window_ms` | `237.5 ms` | **`237.5 ms`** | `112.5 ms` | **`29.2 ms` (FAILS `>= 70 ms` band)** |
| `s7_tap_windows` (`< 17` ticks / `4`-tick taps) | `0/3` / `dead` (`2` hold-only) | `0/1` / `dead` (`4` hold-only) | `0/4` / `dead` (`1` hold-only) | `2/4` / `dead` (`1` hold-only) on 4-press path; **`0/4` on surviving `orig_inputs`** |

### Exact Root-Cause Diagnosis of the Two Failures
1. **`s02` Same-Input Replay Failure (`DEAD @ x=3205.2`) — Grid-Phase Wall Shift + Trailing-Edge Clearance Mask:**
   - The original `s02` relied on a razor-thin `7.5×90u` tower at `[3243.6..3251.1]` and a `22.5×60u` pillar at `[2868.6..2891.1]`.
   - Two mechanisms broke exact un-retimed replay: (a) the conservative solid-clearance mask marked column `bx=9` (`by=1`) forbidden because the player's trailing edge descended off `[2868.6..2891.1]` inside `[2880..2910]`, dropping that `2`-block pillar to `1` block (`y_top=30`); (b) snapping `[3243.6..3251.1]` to whole-block column `bx=20` (`[3210..3240]`) moved its left wall `33.6u` earlier, so the original jump hit its face at `x=3205.2`.
   - Crucially, **fresh `song_v2._check` PASSED AND WAS FAIR (`min_window_ms = 237.5 ms`, matching original)**, proving the canonicalized `s02` geometry is genuinely playable and comfortable when re-solved.
2. **`s05` Fresh `S._check` Fairness Failure (`fair=False, min_window_ms=29.2 ms`) — `sim.search` Press-Minimization Cheese-Skip Triggered by Dropped 3rd Block:**
   - Canonicalized `s05` **SURVIVED exact same-input replay (`1008/1008` ticks, resting exit)**, and `playability.comfortable()` on that exact surviving `orig_inputs` path achieved **`min_required_window_ms = 141.7 ms` (`[225.0, 141.7, 141.7, 425.0]`, WIDER than original `112.5 ms`, with `0/4` short taps `< 70 ms`)**!
   - Why did fresh `song_v2._check` return `fair=False (29.2 ms)`? Because the trailing-edge clearance mask dropped the final `3`-block tower (`y_top=90`, `[7584.4..7599.4]`) down to `2` blocks (`y_top=60`, `[7560..7620]`). That lowered height made it *just barely* possible for `sim.search` (which minimizes press count: `4 < 5`) to skip the `1`-block step `[7470..7530]` with a single tight `29.2 ms` (`7`-tick) jump from ground (`x=7451`) straight onto `y=60` — and `song_v2._check` only evaluates fairness on the single minimum-press path `sim.search` returns!
   - Notably, the canonicalized `YellowJumpPad` (`oid=35`) worked cleanly on the fresh path (auto-bouncing once the blocking `7.5×7.5` speck was removed), and both canonicalized full-height `30×30` double-spike pairs had wide `>= 141.7 ms` timing windows!

---

## 4. Verdict & Actionable Recommendations

- **Visual Verdict:** **STRONG PASS.** Both `s02` and `s05` prove that truthful rendering immediately explains the giant/needle triangles (saws `187`/`185` + `rot=180` heuristic bug), and whole-square `30×30` + grounded `oid=8` canonicalization completely eliminates all three human-reported defects (`100%` `1×1` squares, `100%` grounded `oid=8` spikes, `0` specks/slivers/notches) without emptying sections.
- **Physics Verdict:** **MIXED / DIAGNOSTICALLY DECISIVE (2 Fixable Mechanisms Exposed):**
  1. **Landing-mask refinement needed before pool-scale testing:** The solid-clearance mask should allow a landing cell `(bx, by)` whose top `y_top = (by+1)*30` matches a verified landing height even if the player's trailing edge drops off that platform into adjacent `x` — fixing BOTH the dropped `y_top=60` pillar in `s02` and the dropped `y_top=90` tower in `s05` (which removes the `29.2 ms` cheese-skip in `s05`!).
  2. **Same-input replay vs re-solve:** Because `7.5u -> 30u` snapping shifts wall edges by up to `±15–30u`, canonicalized candidates should be verified by **fresh `S._check`** (and when `same_input_replay` survives with wider comfort than a press-minimizing cheese-skip, `S._check` / canonicalization testing should be aware of that `sim.search` quirk).
- **Next Gate:** Hold any 20-section / 160-candidate pool sweep until Jim releases CPU from `HAG-41` and `god` approves the next isolated test (e.g., landing-mask fix + cube/ship cached pool survival test).
