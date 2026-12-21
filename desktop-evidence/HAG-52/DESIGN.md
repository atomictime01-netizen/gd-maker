# HAG-52 — Direct 30-Unit Whole-Block & Grounded-Spike Route Design

- **Work ID:** `HAG-52` (`conv-dafcdc`)
- **Author:** Mira (`mira-mxtw2kso`)
- **Date:** `2026-12-20`
- **Method & Boundaries:** Static read only after Jim `HAG-32` timing ended. Zero tests, zero repo changes, zero sealed material, zero network/spend, zero cleanup variants.

---

## 1. Problem Statement & Motivation (Why Direct Synthesis Beats Post-Hoc Snapping)

`HAG-40..51` proved that post-hoc `7.5u → 30u` snapping of Stage-2 outputs (`HAG-50`) reaches `12/12` `100%` whole `1×1` squares, `12/12` grounded `oid=8` spikes (`89/133 = 66.9%`), and `12/12` `PASS/FAIR/ACTIVE`, **but** hits three structural walls that `HAG-51`'s general boundary variants could not resolve simultaneously:
1. **Clipped `c0` entry slivers** (`pixelland_s00`): raw `7.5u` slivers on the left clip seam extend `+22.5u` on a `30u` grid with zero upstream room (`DEAD@745`).
2. **Sloped `7.5u` stairs shrinking orb gaps** (`werq_s00`): ascending `82.5u` stairs shrink a `150u` orb-required gap to `120u`, enabling a `62.5 ms` (`15`-tick) edge jump that skips the `YellowJumpRing` orb and widens `pace_gap` (`1.97 → 2.97`).
3. **Flattened shelves eliminating optional exit jumps** (`werq_s03`, `pixelland_s00`): press-minimizing `sim.search` drops `1` press (`pace_gap` `+1.00`) when quantized shelves bridge over floor spikes or low steps.

**Root cause:** Stage 1 (`contract_v2.py:42-60`, `assemble_v2.py:88`) **already** produces a beat-conditioned route `p = {"yq", "dy", "act"}` (presses, orbs, pads, elevations), while Stage 2 (`assemble_v2.py:91-93`) introduces quarter-block noise and 48 ungrounded hazard/saw classes. **Direct `30u` whole-block synthesis** builds platforms, spikes, and active triggers *directly* on the world `30u` grid `[c0, c1_grid]` from the route + beat constraints, eliminating Stage-2 quantization artifacts at the source (0 GPU).

---

## 2. Architecture: Direct `30u` Platform Spans & Grounded `oid=8` Spikes

### 2.1 Inputs (All Already Available in `music_v2` + Stage 1 / Saved Route)
- **World-aligned stretch bounds:** `c0` (`30u` multiple, `song_v2.py:435-436`) and `c1_grid = floor((b - RESERVE) / 30) * 30` (`nx = (c1_grid - c0) // 30` columns, `ny = 12` rows).
- **Beat & cadence constraints (`music_v2.py:19-33`, `assemble_v2.py:67-75`):** `cond` (`cad`, `int`, `tr`, `band`), section duration `(b - a) / v`, `pace_target = -assemble_v2._score({"pass": True, "presses": 0}, cond, seconds)[2]`, and optional musical beat grid `beat_x = [v * t_beat]` from `tl.beat_period`.
- **Route skeleton (`contract_v2.py:42-60`):** Stage-1 sampled path `p = {"yq", "dy", "act"}` (or verified cube trace during offline dev), providing per-`15u`-step height `y_center = yq * 7.5`, press/jump events (`press_start`, `press_hold`), and explicit allow-listed trigger tokens (`ORB_ACT`, `PAD_ACT`).

### 2.2 Three-Step Direct Construction (0 GPU, World `30u` Grid Native)
1. **Direct `30u` Platform Spans (Zero Sub-Block Remainders):**
   - Segment the route into **flat support spans** (where `|dy| == 0` or local minima with `press_start`) and **airborne arcs** (from `press_start` / `pad_*` / `orb_*` until touchdown).
   - Quantize each support span's elevation *before* placing any geometry onto integer block rows `by ∈ {0..8}` (`y_top = (by + 1) * 30`, or ground `y_top = 0`), enforcing:
     - **Minimum landing width `>= 2` blocks (`>= 60u`)** on every non-ground landing (`route_land_min >= 2.0`), with entry/exit spans snapped strictly inside `[c0 + 30, c1_grid - 30]` (eliminating `c0` boundary slivers like `pixelland_s00`!).
     - **Reachability envelope:** Adjacent step rise `<= +2` blocks (`+60u`) on a standard jump (`<= +3` blocks from a pad/orb); horizontal gap `<= 3` blocks (`90u`) for a flat jump or **`>= 5` blocks (`>= 150u`) whenever an `orb_*` token sits in the gap** (preventing `werq_s00`-style `120u` orb-skips!).
     - **Solid grounded pillars (`by = 0..top`)** beneath platforms unless a floor spike sits under a bridge arch (`by >= 2` with `>= 2`-block clearance).
   - Emit ONLY exact integer `30u` rectangles → `song_v2.tile_rects()` (`song_v2.py:72-80`) produces **`100.0%` `1.0×1.0` `LevelObject(1)` squares** (`0` `"128"`/`"129"` scale keys).
2. **Active Triggers Only (Zero Dormant / Buried Pads):**
   - Emit an orb (`oid ∈ {36, 141, 84, ...}`) or pad (`oid ∈ {35, 140, 67, 1332}`) **ONLY** where `act` carries an explicit `orb_*` / `pad_*` token.
   - Seat every pad flush on its whole-block top (`y = (by + 1)*30 + h/2` or floor `y = h/2`) with `>= 2`-block horizontal spacing (`>= 60u`), guaranteeing zero buried/duplicate dormant pads.
3. **Beat- & Arc-Driven Grounded `30×30` `oid=8` Spikes:**
   - Every airborne jump arc (`press_start`) that does NOT climb a vertical wall (`Δy <= 0`) receives a **grounded `oid=8` spike or 2-spike cluster** (`rot = 0`, centered on `30u` block columns `c0 + bx*30 + 15`) placed directly under the apex of the jump arc (`[x_apex - 15, x_apex + 15]`) on ground (`y = 15`) or on the skipped platform (`y = (by+1)*30 + 15`) — **making every intended press physically required** (eliminating press-minimizing `sim.search` skips like `werq_s03` and `pixelland_s00`!).
   - Place optional ceiling-hung `oid=8` spikes (`rot = 180`) strictly under `>= 2`-block ceiling blocks with `>= 2`-block vertical clearance above the route.
   - Validate each spike against exact GD `oid=8` hurtbox (`6×12`, `taxonomy.info(8)`) + `S.play()` clearance; tune spike count / double-spike vs single-spike choices to match `pace_target` (`|presses - pace_target| <= 1.0`, beat-aligned jump takeoffs within `±1` `30u` block of `beat_x`).

---

## 3. Exact Insertion Point & Fallback Path

- **Insertion Point (Isolated, Non-Breaking, Off by Default):**
  - **Primary hook:** `gdmaker/learned/assemble_v2.py:78-97` (`generate(..., builder="stage2" | "whole_block_v1")`) and `gdmaker/learned/song_v2.py:320-338` (`model_sampler(..., builder=...)`).
  - When `builder == "whole_block_v1"` (for `mode == "cube"`):
    1. Keep Stage 1 sampling unchanged (`assemble_v2.py:88`: `paths = [stage1.sample(...) for _ in range(n)]`).
    2. Bypass Stage 2 `decode_section` + `assemble` (`assemble_v2.py:91-93`) and call new module `gdmaker/learned/whole_block_v1.build_layout(path, cond, n_steps, c0_offset, beat_xs)` returning the exact same `{"rects", "objects", "spawn_y", "length"}` schema consumed by `song_v2.build_piece()` (`song_v2.py:346-378`).
    3. `song_v2._check()` (`song_v2.py:381-387`), `accept()` (`song_v2.py:447-450`), `s7_tap_windows.measure()`, and `validate_quick(band="sm")` remain **100% unchanged** — zero downstream stitcher/validator surgery required!
- **Three-Tier Fallback Path (Never Silently Emptying a Section):**
  1. **Tier 1 (Multi-Candidate Selection):** Sample `N` (`8`, plus `10` on retry, matching `song_v2.py:456`) Stage-1 paths → direct whole-block layouts; filter by `pass`, `fair` (`band="sm"`), `active`, `taps_under_17 == 0`, and rank by `(-pace_gap, min_window_ms, rule_composite_v1)`.
  2. **Tier 2 (Optional Post-Hoc Fallback):** If all `N` direct whole-block candidates fail on a section, fall back to `HAG-50`-style canonicalized Stage 2 (if enabled) OR a deterministic beat-paced whole-block cube template (using `gdmaker/generate/design/` whole-block patterns, `100%` `1×1` squares + `oid=8` spikes) — keeping the whole-block invariant intact.
  3. **Tier 3 (Existing Safety Net):** Only if Tiers 1–2 fail `accept()` inside `song_v2.generate_song` (`song_v2.py:486-493`), use the existing logged `EMPTY` bridge (`fallback_bridges` counter tracked explicitly as a metric gate, target `0`).

---

## 4. Holdout Protocol & Quantitative Promotion Gates vs `HAG-50`

### 4.1 Strict Dev / Holdout Split (Preventing Overfitting)
- **Dev Set (`2` sections):** `pixelland s02, s05` (used only for algorithm bring-up & unit tests).
- **Primary Held-Out Set (`10` cached `TASK-012` cubes):** `pixelland s00, s01, s03, s04, s06, s07` + `werq s00, s01, s02, s03` — **code frozen & SHA-256 hashed BEFORE running** (same discipline as `HAG-48`).
- **Fresh Generalization Holdout (Phase 2, after Primary passes):** At least **2 unseen songs** (`0` overlap with `pixelland`/`werq` pools) + full stitched whole-level replay (`song_v2.generate_song` + `validate_quick(band="sm")`), strictly excluding sealed blind evaluation assets.

### 4.2 Quantitative Gates vs `HAG-50` Baseline (`N = 12` Cubes)

Every promotion gate must pass simultaneously (no tradeoff hiding):

| Gate Dimension | `HAG-50` Measured Baseline (`N = 12`) | **Direct `whole_block_v1` Promotion Gate** | Notes |
|---|---|---|---|
| **Geometry Invariants** | `12/12` `100%` `1×1` squares (`0` scaled), `12/12` `100%` grounded `oid=8` spikes | **`100%` (`12/12`)** `1×1` squares, **`100%` (`12/12`)** grounded `oid=8` spikes, `0` specks/notches/slivers, `route_land_min >= 2.0` | Strictly non-negotiable; zero `"128"`/`"129"` keys. |
| **Replay & Resting Exit** | `11/12` orig `ALIVE+REST` (`pixelland_s00` `DEAD@745`); `12/12` fresh resting | **`12/12` (`100%`)** stitched/section `ALIVE + resting_at_exit = True` (0 `c0`-sliver or exit-descent failures) | Direct route synthesis must replay cleanly on its own intended press sequence & join seamlessly via `accept()`. |
| **Fresh Fairness & Timing (`band=sm`)** | `12/12` `PASS/FAIR/ACTIVE`; **`10/12`** `0` taps `<17` (`s05`, `werq_s00` failed) | **`12/12` (`100%`)** `PASS/FAIR/ACTIVE`, **`12/12` (`100%`)** `0` ordinary taps `< 17` ticks (`>= 70 ms`), `min_window_ms >= 90 ms` median | Strictly beats `HAG-50` (`10/12 → 12/12`) on `>= 70 ms` ordinary taps; track `all_4_tick_taps` improvement honestly. |
| **Hazard & Trigger Retention / Density** | `89/133` (`66.9%`) kept (`mean 7.4` spikes/section; `werq_s00` `2`); `12/12` active triggers | **`>= 1` required obstacle per intended jump** (`>= 4` grounded `oid=8` spikes/section on steady/busy cube, `0` sparse `<= 2`-spike sections like `werq_s00`), **`0` dormant/buried pads**, `100%` emitted triggers active | Prevents empty/thin sections without forcing noisy raw clutter (`saws` / mid-air specks stay `0`). |
| **Cadence (`pace_gap`)** | Mean `pace_gap = 1.004` (`orig = 0.615`; `3` sections `>= 1.97`: `pixelland_s00`, `werq_s00`, `werq_s03`) | **Mean `pace_gap <= 0.75`** (beats `HAG-50`'s `1.004`, approaching raw `0.615`) AND **max single-section `pace_gap <= 1.50`** (`0` `werq_s00`/`werq_s03` press-collapse outliers) | Directly enforces that every beat-driven jump arc is backed by a required obstacle. |
| **Fallback Bridges (Stitched)** | N/A (section-only) | **`0` flat `EMPTY` fallback bridges** on held-out cube sections | Verified on full stitched level in Phase 2. |

### 4.3 Out of Scope (Explicitly Deferred)
- Ship-mode direct `30u` corridor synthesis (separate Phase 3 design after cube gates pass; `HAG-52` targets cube first).
- Retraining Stage 1 or Stage 2 weights (0 GPU until direct route-to-whole-block synthesis is validated offline).
