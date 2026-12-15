# Gemini Architectural Advice & Prototype Blueprint — `gd-maker`

> **Updated:** 2026-12-15 (post-Slice 1 in-game playtest of `pixelland_s1.gdlvl`; see **Part 5 & Part 6** for the active next-phase guidance).  
> **Audience:** Claude Code and the developer.  
> **Status:** Parts 1–4 are the original architectural post-mortem and v0 prototype spec (superseded in implementation details by Claude's refined `docs/TRAJECTORY_PLAN.md`, which succeeded on Slice 0 and Slice 1). **Parts 5 and 6** are the active, code-grounded blueprint for **Slice 1b (Cube Pacing & Orbs/Pads)** and **Slice 2 (Modes & Multi-Speed)**.  
> **Rule respect:** Nothing in `gdmaker/` was modified by Gemini; treat all unmeasured claims as `[ASSUMPTION]` until verified per `CLAUDE.md`.

---

## Snapshot: What Is Proven & The Creative Architecture Pivot (2026-12-15)

`docs/TRAJECTORY_PLAN.md §9–11` and `playtests/2026-12-15_trajectory_s1.md` confirmed the trajectory engine works cleanly:
- **Bars T1–T7 all passed** across all 5 benchmark songs on branch `trajectory` (copy mode safely untouched at tag `copy-c1`), with **100% first-build pass rate** (`23/23` stretches) and zero T7 traps.
- **First in-game playtest (`pixelland_s1.gdlvl`):** *"not bad, just too simple"* — zero unfair deaths, no invisible floors, nothing off-beat.
- **Visual review of `pixelland slice 1b` caught a critical trap:** Filling terraces solidly down to `y = 0` to clear `T4 ≥ 150 objects/100 blocks` produced chunky 5-row solid brick monoliths with overlapping `ID 1` seams and repetitive per-beat coin-flip pits.

**READ THESE TWO NEW SPECS FIRST before writing further Slice 1b/Slice 2 code:**
1. **[`docs/CREATIVE_ARCHITECTURE.md`](docs/CREATIVE_ARCHITECTURE.md)** — **Primary Blueprint:** Moves from solid brick walls and 13 hand-coded motifs to **3-Layer Dataset-Driven Set-Piece Synthesis** (airy floating decks / 1-block pillars / supported bridges / slabs / ceiling tunnels on a clean **30-unit grid** with zero overlapping seams, 4–16 beat musical phrase composition, and a full **2★ Easy → 10★ Demon Difficulty Ladder**).
2. **[`docs/BLUEPRINT_MINING_SPEC.md`](docs/BLUEPRINT_MINING_SPEC.md)** — **Dataset Mining Spec:** How to mine all **45,647 rated levels** in `data/sections/s1/` (train split only, pure Python/NumPy on CPU, zero raw geometry/IDs) into `configs/blueprints_s1.json` so the generator learns true creative variety and difficulty scaling from the entire GD dataset—not just Stereo Madness / Back On Track.

Parts 5–6 below remain useful for the exact groove-reference hit picker, orb/pad unlocking, and Slice 2 mode builders, executed inside the cleaner Phase A–D architecture of `docs/CREATIVE_ARCHITECTURE.md`.

---

## Part 1: Root-Cause Post-Mortem — Why Dynamic Generation Failed

Dynamic generation did **not** fail because Geometry Dash is "too hard to generate" or because 60 GPU-minutes wasn't enough. In Run R, the `half` model matched the `all` model (`11.5%` strict pass rate on both, `docs/M5_REDESIGN.md §18`), proving that more data of the same shape would not fix the pipeline.

Six concrete architectural flaws caused the failure:

### 1.1 Solving an Open-Loop *Inverse* Physics Problem
- **What happened:** Because the M4 song pilot showed weak raw alignment between object `x` and audio onsets (`0.007` lift), M5 Redesign put a jump list (`J <dx>`) in the prefix and asked `SectionGPT` to emit raw geometry whose optimal 240 Hz path *happens* to require presses at those exact coordinates with ≥70 ms tolerance.
- **Why it breaks:** GD physics is a knife-edge dynamical system. Standard token cross-entropy treats a 15-unit error on decorative background solidity identically to a 15-unit error that kills the player or collapses a timing window from 120 ms to 12 ms. Without simulator state in the loop, small geometric errors compound catastrophically.

### 1.2 Hostile Tokenization for a 6-Layer Transformer
Inspect `gdmaker/generate/section_tokens.py:43-90` and `kaggle/m5r_section_model.py:45-156`:
1. **Two misaligned base-60 cumulative delta streams:**
   - Every coordinate is split into 2 tokens: `N<blocks>` and `F<half-units 0..59>`. A single rectangle costs **9 tokens** (`R dx_N dx_F y_N y_F w_N w_F h_N h_F`).
   - Jump targets (`J`) are cumulative deltas starting from `0.0` (`section_tokens.py:64-68`).
   - Layout items (`R` / `O`) are cumulative deltas starting from `X_BASE = -120.0` (`section_tokens.py:38,71`).
   - To align obstacle #15 with jump #3, a 6-layer Transformer (`d_model=256`, learned absolute `pos` embeddings) must sum two separate multi-token base-60 streams across hundreds of tokens and offset by `120.0`. That directly explains why rhythm alignment (`m5_of_m4_strict`) collapsed to **9.1%**.
2. **Absolute Y destroyed translation invariance:**
   - `section_tokens.py:75,86` encodes absolute `y + Y_BASE` instead of floor-relative height (reversing the original `M5_REDESIGN.md §5.2` plan). Identical obstacle structures at row 2 vs row 10 became disjoint token patterns.
3. **Grammar forced item spam (46 vs 18 rectangles):**
   - `kaggle/m5r_section_model.py:127` forbids `EOS` until `self.reach >= self.end - 60`. Whenever the model emitted small `dx` advances, the grammar literally forced it to keep spamming rectangles until `reach` crept to the section end, choking the corridor and tanking playability.

### 1.3 Training Data Polluted by 42% Out-of-Reach Junk & Destructive Merging
- **Out-of-reach clutter:** In Copy Mode c2 (`M5_REDESIGN.md §19`), adding `within_reach` (2.5 blocks of the played path) removed **42%** of items (32,727 of 78,120—background block art, spike text like `"NEXTER"`). That filter was **never applied to `section_tokens.py`**, so `SectionGPT` spent ~42% of its capacity modelling off-path clutter.
- **Merged rectangles destroyed block semantics:** `sections.merge_rectangles` (`gdmaker/data/sections.py:371-403`) turns normal 30×30 grid blocks and 3-unit outline strips (`ID 1202`) into arbitrary non-overlapping rectangles—including 0.5-unit slivers. Nobody designs GD levels as 0.5-unit coordinate rectangles.
- **Why the half-block grid failed prematurely (Step 1b):** `sections.py:266` marked a 15×15 cell solid only if `cover >= 0.5`. Thin outline solids (`30×1.5` / `30×3`) cover ~10% of a cell and vanished. Fixing the rasterizer (e.g., marking any collidable top/edge surface as a solid block/slab) was skipped in favour of 0.5-unit rectangles.

### 1.4 Severe Train / Eval Distribution Mismatch
- Only **~6%** of rated levels in `s1` are Easy/Normal (2–3★); 94% are Hard–Demon (4–10★).
- Run R trained on all star ratings (plus many `J?` unknown-rhythm sections), yet evaluated `m4_strict` against **`sm` (Stereo Madness, 70 ms)**—which even 20% of real rated sections fail (`M5_REDESIGN.md §17`).

### 1.5 Missing Middle Layer ("11 Objects on Flat Ground" vs "Raw Sub-Unit Hitboxes")
- M5a/b/c constrained generation to 11 objects on flat ground → flat, sparse (`20–88` vs `382` objects/100 blocks).
- M5 Redesign jumped straight to unconstrained sub-unit geometry → unlearnable by a small open-loop LM.
- **What was never built:** A **parametric structural primitive layer** (30×30 grid platforms, stairs, spike beds, overhangs, orb/pad arcs, sculpted corridors) driven by **forward physics**.

---

## Part 2: Immediate High-ROI Fixes to Existing Code (Optional Before Prototyping)

Before or alongside building the dynamic prototype, four surgical fixes address real bugs/bottlenecks in the current repo:

### 2.1 Remove Redundant Double-Validation in `CopyGenerator.repair` (~2× speedup on cube stretches)
- **Bug:** In `gdmaker/generate/copy.py:595-611`, `cube_segment()` already calls `validate(sub, ...)` in its retry loop and breaks only when `rep.playable` is True (storing nothing on `seg.report`). Then `CopyGenerator.build()` calls `self.repair(seg)` (`copy.py:548`), which **calls `validate(sub, ...)` a second time on the exact same cube stretch** (`copy.py:798-800`)!
- **Fix:** Store `seg.report = rep` at the end of `cube_segment()` (just as `ship_segment()` does at `copy.py:771`) and return early in `repair()` when `seg.report is not None and seg.report.playable`, preserving `self.first_pass` accurately (`copy_log[-1]["attempts"] == 1`).

### 2.2 Tighten `export_checked` Sync/Playability Guarantee
- **Risk:** In `gdmaker/generate/copy.py:498-502`, if the validated presses die on the full-copy objects, `export_checked` accepts *any* passing narrow search (`input_period=4`) without checking `sm` timing windows or aimed-press sync.
- **Fix:** If `replay` of validated presses fails on a piece, immediately fall back **that specific piece** to its validated rectangle/block version (or re-run `comfortable()` on the new path) instead of silently accepting an un-timed alternate path.

### 2.3 Binary-Search Isolation for Black Decoration d2 (`gdmaker/decorate/place.py`)
Do not guess why d2 is black in play (`playtests/2026-11-30_decoration.md`). Generate **four 10-second diagnostic `.gdlvl` files** from one short cube stretch and inspect in GD 2.2091:
1. `diag_1_header_only.gdlvl`: `_header()` `kS38` + `kA6`/`kA7` + decorated structure objects, **zero** triggers (`899` and `1006` omitted).
   - *Tests:* Whether `kS38` channel formatting (`place.py:506-512`) or `solid` z-layer/channel (`place.py:562`, setting `21=fill` on `ID 1` default black blocks) renders correctly in play.
2. `diag_2_colour_triggers.gdlvl`: Add only `899` colour triggers (`place.py:455-458`).
   - *Suspects to compare key-by-key against a real 2.2 rated level:* Does GD 2.2091 require explicit `10` (fade), `23` (target channel), `35` (opacity), or `36`/`62`/`87` defaults? Also check if `x=0` triggers fire differently from `x>0`.
3. `diag_3_pulse_triggers.gdlvl`: Add only `1006` pulse triggers (`place.py:461-466`).
   - *High-priority suspect:* Look at `place.py:463-464`: `1006` omits key `45` (fade-in), key `48` (pulse mode: color vs HSV), key `52` (target type: channel vs group), and key `65`/`66` (main/detail only). If GD 2.2091 defaults any missing pulse-trigger key differently from `gd-levelgen`'s renderer, pulsing channel `1000` (background) or `1`/`4` (blocks) on beats can snap channels to `(0,0,0)`!
4. `diag_4_no_kA6_kA7.gdlvl`: Keep `kA6=0`, `kA7=0` in `_header()` to verify whether `kA6` background IDs (`20`, `39`, etc.) interact with missing ground/BG channels (`1000`, `1001`, `1009`, `1013`, `1014`).

### 2.4 Upgrade `gdmaker/plan.py` to Multi-Speed & True Multi-Mode
Currently `plan.py` emits only `"cube"` and `"ship"` at a single `1x` speed (`plan.py:56-65`).
- Extend `PlanSegment` with `speed: str` (`"0.5x" | "1x" | "2x"` for `sm` band, matching `configs/playability_sm.json:20-24`) chosen from `intensity` + `drop_at_start`:
  - Quiet intro/outro/bridge (`intensity < 0.35`): `"0.5x"` or `"1x"`
  - Verse / build (`0.35 <= intensity < 0.72`): `"1x"`
  - High-energy drop (`intensity >= 0.72` or `drop_at_start`): `"2x"` (with speed portal placed on the downbeat!)
- Add a clean `TimeMap` helper (`t_to_x(t)` and `x_to_t(x)`) that integrates piecewise-linear `UNITS_PER_SECOND[speed]` across `PlanSegment` speed portals so **every** generator (baseline, copy, trajectory) shares one exact song-time ↔ level-x mapping (as originally planned in `docs/ARCHITECTURE.md:267`).

---

## Part 3: Trajectory-First Dynamic Generation (Detailed Prototype Blueprint)

### 3.1 Core Principle: Forward Physics First, Geometry Second

Instead of asking a model to invent geometry and hoping the simulator finds a synced path through it:

```text
MusicTimeline + PlanSegment (mode, speed, target hits & holds)
  │
  ▼  STAGE 1: Action Script & Elevation Curve (Macro Planner)
     Pick musical hit times (beats/accents/holds) and target elevation / motif sequence
     (rule-based in v1; Markov/transition grammar mined from s1 in v2 — pure NumPy, zero PyTorch)
  │
  ▼  STAGE 2: Forward 240 Hz Ribbon + Perturbation Envelope (Exact Physics!)
     Step gdmaker.playability._Engine forward on an empty-air + scheduled-floor/orb/pad world:
       • Nominal path:  P_nom(t)   with taps exactly on the song's hits
       • Early paths:   P_early(t) with each tap shifted -margin_ms (e.g. -45 ms for sm >= 90 ms)
       • Late paths:    P_late(t)  with each tap shifted +margin_ms (e.g. +45 ms)
     Union of player hitboxes across {P_nom, P_early, P_late} = FORBIDDEN_KEEP_OUT_CORRIDOR(x)
  │
  ▼  STAGE 3: Semantic Structural Builder (30x30 Grid Primitives)
     Carve & build dense, real-GD-style structures strictly outside FORBIDDEN_KEEP_OUT_CORRIDOR:
       • Continuous terraced platforms & stairs directly under landing spans (filled to ground or supported)
       • Spike beds / saw pits filling gaps underneath airborne arcs
       • Calibrated hazards forcing each nominal press (so the press is REQUIRED, not optional!)
       • Overhead ceilings / archways / hanging block structures hugging the upper clearance envelope
       • Sight-readability checks (no pad traps, no blind drops, visible landing pads)
  │
  ▼  STAGE 4: Official Validator + Sync Check (Existing Pipeline!)
     Run gdmaker.validate.validate(level, band="sm") + gdmaker.sync.measure(...)
     Because Stage 2 used the exact same 240 Hz physics engine, pass rate should be ~95-100%
     on the FIRST build — and if any edge case trips a rule, locally downgrade/clear that single beat slot.
```

**Why this fixes every failure mode from Part 1:**
- **Original & Hostable:** Zero copied creator levels. 100% original levels using allow-listed 30×30 grid blocks, slabs, spikes, orbs, pads, and portals (`configs/objects_allowlist.json`). Can be hosted on a public server.
- **No Stretched-Block Bug:** All solids are standard 1×1 blocks (`ID 1`) and slabs (`ID 40`) on the 30-unit grid—never wide scaled blocks that fall through GD's spatial culling.
- **No Hairline Slivers:** Every solid is full-grid (30×30 or 30×15), cleanly readable even in bare mode and trivially compatible with decoration.
- **Fast:** Forward stepping a 120-second trajectory takes **< 50 milliseconds** in C++ `FastSimulator` (vs 15–40 minutes of blind retry search).
- **100% Synced & Fair Timing by Construction:** Because the hazard/gap is placed against the `±margin_ms` perturbed envelopes, every required tap automatically has a ≥ `2 * margin_ms` timing window centered on the musical beat!
- **No PyTorch / No Kaggle Queue:** Runs 100% locally in Python + NumPy + the existing MSVC `gdsim_*.dll`.

---

### 3.2 Exact Module Layout to Create

Follow `CLAUDE.md` engineering conventions (clean modules, configs over constants, deterministic seeding, CPU unit tests):

```text
gd-maker/
  configs/
    generate_trajectory_v1.json          # Config for trajectory-first generator (placement = "trajectory")
  gdmaker/
    timemap.py                           # Multi-speed piecewise t <-> x mapping (shared by plan + generators)
    generate/
      trajectory.py                      # Stage 2 (Ribbon + Envelope via _Engine) + TrajectoryGenerator(Generator)
      primitives.py                      # Stage 3 (Semantic 30x30 builders: terrace, gap, orb_chain, pad_launch,
                                         #          overhead_frame, spike_bed, ship/wave/ufo/ball/robot corridors)
      motifs.py                          # Stage 1 (Macro elevation + motif selector; v1 rule-based, v2 s1 Markov)
  scripts/
    mine_motifs.py                       # (Slice 3) Mines elevation/motif transition tables from data/sections/s1/
    m5_traj_eval.py                      # Evaluates trajectory generator on the 5 benchmark songs vs baseline/copy
  tests/
    test_timemap.py                      # Pure Python tests for multi-speed t <-> x
    test_trajectory.py                   # Unit + simulator tests (ribbon tracing, cube/ship/wave generation, sm pass)
```

Wire into `scripts/generate_level.py:92-101` with one clean branch:
```python
elif placement == "trajectory":
    gen = TrajectoryGenerator(tl, cfg, seed=args.seed, root=ROOT)
```

---

### 3.3 Concrete Data Structures & Algorithms (Implementation-Ready Spec)

#### A. Multi-Speed TimeMap (`gdmaker/timemap.py`)

```python
from dataclasses import dataclass
from gdmaker.ir import taxonomy

@dataclass(frozen=True)
class SpeedSpan:
    t0: float
    t1: float
    x0: float
    x1: float
    speed: str
    ups: float          # taxonomy.UNITS_PER_SECOND[speed]

class TimeMap:
    """Piecewise-linear song time (s) <-> level x (GD units) across speed portals."""
    def __init__(self, segments: list[tuple[float, float, str]]):
        # segments: [(t0, t1, speed_name), ...] contiguous starting at t=0.0
        self.spans: list[SpeedSpan] = []
        x = 0.0
        for t0, t1, sp in segments:
            ups = taxonomy.UNITS_PER_SECOND[sp]
            x1 = x + max(0.0, t1 - t0) * ups
            self.spans.append(SpeedSpan(t0, t1, x, x1, sp, ups))
            x = x1

    def x_of_t(self, t: float) -> float: ...
    def t_of_x(self, x: float) -> float: ...
    def speed_at_t(self, t: float) -> str: ...
```

> **Note:** Verify against `sim.replay()` in `test_timemap.py` that placing a speed portal (`speed_0_5x`, `speed_1x`, `speed_2x`) at `x_of_t(seg.t0)` keeps simulated `p.x` within ≤15 units of `x_of_t(tick / 240.0)` over a 60 s multi-speed test level. Remember the portal hitbox trigger offset (~15 units before portal centre); calibrate once in `test_timemap.py`!

---

#### B. Stage 1: Musical Action Script & Macro Elevation Plan (`gdmaker/generate/motifs.py`)

For each **Cube** segment `[t_start, t_end]`:
1. Select target beat hits `H = [(t_i, score_i, is_downbeat, is_kick), ...]` using the proven accent logic from `baseline.py:149-197` + gap-fill so `max_empty_s <= 3.5 s` (never bare).
2. Enforce a **minimum inter-hit physical spacing** per speed (e.g., at 1×, one standard cube jump lasts ~0.42 s ≈ 4.3 blocks; two consecutive ground jumps need ≥0.48 s unless chained as a **staircase hold** or **orb bounce**).
3. Assign each hit `i` a **semantic macro-action** from a clean, readable vocabulary, tracking current floor row `r in [0, max_row]` (e.g. `max_row = 6`):

| Action | Musical Trigger | Floor Delta (`Δrow`) | How It Plays |
|---|---|---|---|
| `jump_flat` | Normal beat / offbeat | `0` | Jump over 1–2 spikes or a 2–3 block pit with spike bed on same terrace height `r`. |
| `step_up` | Rising energy / downbeat | `+1` | Jump up onto a raised terrace (`r + 1`), building continuous stepped platforms. |
| `step_up_2` | Strong downbeat / big accent | `+2` | Jump up onto a +2 terrace (or orb-assisted +3 via `orb_up`). |
| `step_down` | Phrase end / energy dip | `-1` or `-2` | Jump off platform edge over spikes/gap onto a lower terrace (`r - 1` or `r - 2`), or a safe walk-off drop (0-press when no hit is scheduled). |
| `stair_chain` | 2–4 consecutive regular beats | `+1` per beat (capped) | Classic GD staircase (slabs or 2-wide pillars spaced at exact jump cadence—hold or tap on beat!). |
| `orb_bounce` | High-energy / syncopated double hit | `+1` to `+3` or `0` | Jump off a ledge onto a `yellow_orb` (ID 36) or `pink_orb` (ID 141) placed right on the airborne arc at hit `t_{i+1}`, launching onto a high terrace! |
| `pad_launch` | Drop start / big phrasing leap (0-press) | `+2` or `+3` | `yellow_pad` (ID 35) or `pink_pad` (ID 140) on the running terrace—**never** placed under hanging spikes! Lands cleanly on a distant terrace across a spike pit. |

**Key design rule for "looks like a real level":**
- **Never stay on `row = 0` (bare ground) for long stretches!** Even in an easy intro, elevate onto `row = 1..4` terraces with 2–4 block gaps filled with spike beds below, so the level has continuous vertical architecture like Stereo Madness / Polargeist / modern rated levels—not isolated spikes on an empty floor.

---

#### C. Stage 2: Exact Forward Ribbon & Clearance Envelope (`gdmaker/generate/trajectory.py`)

**Do NOT approximate GD physics with hand-coded parabolas.** You already have the exact 240 Hz C++ simulator in `gdmaker.playability._Engine` (`gdmaker/playability.py:68-119`)!

Instead, build the cube segment **incrementally from left to right (action by action)** using `_Engine` directly as a forward oracle:

```python
@dataclass
class CorridorColumn:
    """Grid column c (x in [30*c, 30*(c+1)]): vertical band the player body may occupy."""
    col: int
    y_min: float    # lowest player bottom across {nominal, early, late} paths (level coords)
    y_max: float    # highest player top across {nominal, early, late} paths (level coords)
    floor_row: int | None  # if the player runs/lands on a terrace in this column
```

**Algorithm for a single Cube action `i` (from standing state `S_i` at `(x_i, row_r)`):**
1. **Construct a minimal local "floor + orb/pad" test fixture** containing:
   - The current terrace floor at `row_r` up to the jump-off edge `x_edge`,
   - Any orb (`yellow_orb`/`pink_orb`) or pad (`yellow_pad`/`pink_pad`) scheduled for this action,
   - The target landing terrace at `row_next` starting at `x_land_start` (found automatically in Step 2!).
2. **Trace the nominal jump with `_Engine`:**
   - Start from the saved player state `S_i` (standing on `row_r`).
   - Press at `tick_hit = round(t_hit * 240)` (holding for e.g. 6 ticks = 25 ms, or until landing for a stair chain).
   - Step forward until the player descends back through `y_surface = 30 * row_next + 15` (player centre when standing on `row_next`).
   - That gives the **exact nominal landing coordinate `x_land_nom`** and the exact trajectory curve `{(x(t), y(t))}`!
3. **Trace perturbed trajectories (`±margin_ms`):**
   - For band `sm` (min window 70 ms), pick `margin_ms = 50.0` (so guaranteed window ≥ 100 ms—30 ms of safety buffer above 70 ms!). For `easy` difficulty, pick `margin_ms = 65.0` (≥ 130 ms window).
   - Re-step from `S_i` with press shifted to `tick_hit - margin_ticks` (**early path**) and `tick_hit + margin_ticks` (**late path**).
   - **Landing platform rule:** The target terrace at `row_next` MUST start at or before `min(x_land_early, x_land_nom, x_land_late) - 15` and continue past `max(x_land_early, x_land_nom, x_land_late) + 30`, AND must not wall-bonk the late jump during ascent (`x_terrace_left > x_late_clears_row_next + 8`).
   - **Keep-out corridor:** For every 30-unit column `c` spanned by the jump, update:
     ```python
     # Player hitbox is 30x30 around (x, y) in level coords (ground top = 0)
     y_min[c] = min(y_min[c], min_y_in_col - 15.0 - SAFETY_PAD)   # SAFETY_PAD = 6.0 units
     y_max[c] = max(y_max[c], max_y_in_col + 15.0 + SAFETY_PAD)
     ```
4. **Place the forcing obstacle (so the press is REQUIRED and musically felt):**
   - **Why forcing matters:** If you only build a gapless flat terrace with no hazard, the press is *optional* (the player just walks across and sync fails!).
   - **For `jump_flat`:** Place either:
     - A **gap + spike bed** in `[x_jump_latest + 18, x_land_earliest - 18]` (the cube *must* jump before falling into the pit), OR
     - **1 or 2 spikes** (`ID 8`) on top of the terrace centered inside `[x_jump_latest + 18, x_land_earliest - 18]` where all three paths (`early`, `nom`, `late`) clear the spike hitbox (`y_min[c] > 30*row_r + 22`)!
   - **For `step_up` / `step_up_2`:** The vertical wall of the higher terrace `row_next` naturally forces the jump! Verify that with `hold = False` (no press), the cube hits the side wall of `row_next` and dies—guaranteeing the press is required.
   - **For `orb_bounce`:** Place a pit/spike bed underneath the orb so skipping the orb kills the player; place the `yellow_orb` at `(x_orb, y_orb)` directly on the nominal arc at `t_orb`, and verify both `early` and `late` trajectories pass through the orb's activation radius (~30 units).
   - **For `pad_launch`:** Place `yellow_pad` at `x_pad = x_of_t(t_hit) - 10` on `row_r` (with `snap_y = 2`), carve a spike pit across the jump arc, and land on `row_next` where the un-pressed pad trajectory touches down. **Invariant:** Never place a ceiling or hanging spike within 4 blocks above the pad's arc.
5. **Commit or fallback locally:**
   - Advance `S_{i+1}` to the standing state on `row_next` after `x_land_nom`.
   - If any perturbed path fails to land cleanly (e.g., two beats are too close for `step_up_2`), **immediately downgrade that single action** (`step_up_2` → `step_up` → `jump_flat` → skip hit) *before moving to `i + 1`*. Zero whole-segment retry thrashing!

---

#### D. Stage 3: Making It Look & Feel Like a Real GD Level (`gdmaker/generate/primitives.py`)

This is what separated your M3 baseline (`31.9` objects/100 blocks, "bare") from real rated levels (`382` objects/100 blocks, "built"):

1. **Continuous Filled / Pillared Terraces (Never Floating 1-Block Platforms):**
   - Every terrace at `row_r >= 1` is built as a solid architectural structure of `ID 1` blocks (or `ID 40` slabs for thin steps):
     - Either **solid column fill** down to `row = 0` (`y = 0`), OR
     - **Bridged deck** (1–2 rows thick) with vertical 1-block support columns every 3–5 blocks reaching down to `row = 0` (leaving clean archways underneath).
   - Every pit between terraces (`row_r >= 1`) gets a **ground spike bed** (`ID 8` or `ID 39` half-spikes along `row = 0`) so gaps look deliberate and lethal.

2. **Overhead Architectural Framing (The #1 Visual Missing Piece in M3–M5c!):**
   - Real GD levels aren't just floors—they have **ceilings, hanging pillars, and upper beams** that frame the jump arcs and give a sense of speed and enclosure!
   - Using `CorridorColumn.y_max[c]` from Stage 2, for any stretch of ≥4 columns where `y_max[c]` stays below `top_row * 30 - 60`:
     - Place **overhead block structures** starting at `ceil_row = ceil(y_max[c] / 30) + 1` (at least 1 full block clear of the *highest* perturbed jump apex!) up to `ceil_row + 2`, optionally accented with **downward spikes** (`ID 8`, `rotation=180`) on columns with ≥2 blocks of extra headroom.
   - **Why this works with zero risk:** Because `y_max[c]` is the envelope of `{nominal, early, late}` plus safety padding, overhead structures **never** shrink the timing window and **never** break playability, yet immediately push object density from ~30 to **150–250+ gameplay objects per 100 blocks** with realistic height histograms!

3. **Non-Cube Modes: Musical Trajectory-First Builders (Instead of Static Corridors or Unsynced Copies):**
   - **Ship (`ship_portal` at row 1, 10-block corridor rows `0..9`):**
     - Derive a smooth **target altitude curve `y_target(t)`** directly from the music! Map SONORA's normalized `intensity(t)` (or smoothed spectral centroid / pitch energy from `result.json`) + gentle sine/beat oscillations to `row in [2.0, 7.5]`, clamped to the ship's max vertical climb/dive slope (`dy/dx <= 0.65`).
     - Sculpt **continuous stepped floor and ceiling terrain** around `y_target(x)` with corridor clearance `gap_blocks` (controlled by difficulty: `easy = 4.0`, `normal = 3.5`, `sm/hard = 3.0`, `insane = 2.5` — safely above `playability_sm.json`'s `2.0` minimum!).
     - Place **beat-synced gates/pillars** (1–2 block teeth jutting from floor or ceiling on strong downbeats) and **gravity-flip portals** (`gravity_inverse` / `gravity_normal`) on major phrase changes (always returning to normal gravity before the exit funnel).
   - **Wave (`wave_portal` at row 1, 10-block corridor):**
     - Wave moves at **exact ±45° diagonals** (`|dy/dx| = 1.0` at normal size)!
     - That makes Wave the **easiest mode in GD to generate trajectory-first**: turn every chosen beat/half-beat into a zigzag direction flip (hold on beat `k`, release on beat `k+1`), keeping altitude bounded inside `[2.0, 7.5]`.
     - Carve a corridor of clearance ≥ `3.5` blocks (`sm` minimum is `3.0`) around that exact 45° zigzag using 30×30 stepped blocks (and later 45° slopes once slopes are added to the allow-list!). Every click is **100% locked to the beat**.
   - **UFO (`ufo_portal` at row 1, 10-block corridor):**
     - Simulate a nominal tap-on-beat UFO bounce trajectory using `_Engine` (`tap` on each chosen accent, coasting between taps so altitude stays in `[1.5, 7.5]`).
     - Sculpt floor/ceiling terrain + beat-aligned overhead/underfoot gates leaving ≥ `3.0` blocks vertical clearance (`sm` minimum `2.5`) around the `{nominal, early, late}` envelopes.
   - **Ball (`ball_portal` at row 1, 8-block corridor rows `0..7`):**
     - Ball switches gravity cleanly on beat hits! Trace the alternating floor (`row 0..2`) ↔ ceiling (`row 5..7`) trajectory with `_Engine`, placing spikes/pits behind each flip point so every gravity flip is **required on the beat** with ≥100 ms window.
   - **Robot (`robot_portal` at row 1):**
     - Same exact framework as Cube, except hold duration (`short tap = 4 ticks` vs `long hold = 28 ticks`) maps to musical note/accent strength—short taps for quick jumps, long holds for big 2–3 block terrace leaps!

4. **Sight-Readability Invariants (Lessons from Playtest `2026-11-30_copy_mode.md`):**
   Bake these as hard post-build assertions inside `primitives.py` (tested by pytest):
   - **No pad-skip traps:** Every pad's launch trajectory (with `hold=False`) MUST survive cleanly; never place hazards on the passive pad arc.
   - **No blind drops:** Whenever `row_next < row_r - 2`, place either a visible guide orb/pad or ensure the landing platform is ≥5 blocks wide.
   - **Clean portal entries/exits:** Keep the proven 3-block ceiling entry guard (`baseline.py:297`) and exit funnel (`copy.py:737-739`) with normal-gravity reset (`ID 10`) before every cube portal.
   - **Every hazard is fair:** No unassisted 3-spike runs on the 30-unit grid at `1x` (46 ms < 70 ms `sm` limit); max 2 grid spikes at `1x`, max 1 at `0.5x`, max 3 only at `2x`.

---

#### E. Stage 4 (Slice 3): Data-Driven Human Style Without PyTorch (`gdmaker/generate/motifs.py` + `scripts/mine_motifs.py`)

Once the pure procedural Trajectory-First engine works (Slices 1–2), **how do you get real human pacing and variety from your 45,647 rated levels in `data/sections/s1/` without repeating Run R's mistake?**

**Mine a Macro-Motif Transition Model (NOT raw coordinates):**
1. Write `scripts/mine_motifs.py` to scan the already-built `data/sections/s1/part-*.jsonl.gz` (takes ~2 minutes on CPU; no raw level strings needed, no dataset redistribution!).
2. For each playable cube section with comfortable presses, classify each press transition `(press_k -> press_{k+1})` into a discrete **macro-motif token** `(action_type, delta_row_bucket, gap_beats_bucket, has_overhead)`:
   - e.g. `("step_up", +1, 2_beats, overhead=True)` → `("stair_chain", +1, 1_beat, overhead=False)` → `("orb_bounce", +2, 1.5_beats, overhead=True)` → `("step_down", -2, 2_beats, overhead=False)`
   - Also record empirical distributions per star band (`easy`, `normal`, `hard`, `insane`) of:
     - Terrace elevation histograms,
     - Overhead framing frequency & clearance,
     - Spike-pit vs ground-spike ratio,
     - Mode-change pacing.
3. Save a tiny **~50 KB JSON count table** (`configs/motif_grammar_s1.json` — pure aggregated statistics, contains zero level IDs or raw geometry, safe to commit and host publicly!).
4. At generation time, `motifs.py` samples the next macro-action from `P(next_motif | prev_2_motifs, current_row, energy_bucket, beat_gap, difficulty)` using **smoothed 2nd-order Markov / n-gram probabilities** (pure Python/NumPy, deterministic with `seed`).
   - Result: You get **human rated-level rhythm, elevation phrasing, and structural variety** while `trajectory.py` + `primitives.py` guarantee **100% playability, ≥70 ms fair windows, clean 30×30 blocks, and 100% beat sync**!

---

### 3.4 Starter Config Schema (`configs/generate_trajectory_v1.json`)

```json
{
  "schema": "gdmaker.generate/1",
  "band": "sm",
  "about": "Trajectory-first dynamic generator (v1): forward 240 Hz ribbon + perturbation envelope + 30x30 semantic primitives. Original levels, no copied geometry.",
  "speed": "1x",
  "multi_speed": {
    "enabled": true,
    "low_intensity_max": 0.32,
    "high_intensity_min": 0.72,
    "speeds": {"low": "0.5x", "mid": "1x", "high": "2x"}
  },
  "min_section_s": 8.0,
  "lead_in_s": 2.0,
  "after_portal_s": 1.5,
  "before_portal_s": 1.2,
  "cube": {
    "placement": "trajectory",
    "accents": {
      "min_accent": 0.12,
      "kick_weight": 0.6,
      "downbeat_bonus": 0.25,
      "offbeat_penalty": 0.15,
      "window_s": 4.0,
      "taps_per_s": [0.25, 1.1],
      "busy_onsets_per_s": 6.0,
      "density_curve": 1.6,
      "max_empty_s": 3.5,
      "reuse_patterns": true
    },
    "trajectory": {
      "margin_ms": 50.0,
      "safety_pad_units": 6.0,
      "max_row": 6,
      "min_press_gap_s": 0.48,
      "overhead_framing": true,
      "overhead_min_headroom_blocks": 1.5,
      "fill_style": "pillar_arch",
      "spike_pits": true,
      "allow_orbs": true,
      "allow_pads": true,
      "motif_grammar": null
    }
  },
  "modes": {
    "enabled": ["ship", "wave", "ufo", "ball", "robot"],
    "ship_gap_blocks": 3.2,
    "wave_gap_blocks": 3.6,
    "ufo_gap_blocks": 3.2,
    "ball_corridor_rows": 8
  },
  "repair": {"max_rounds": 8},
  "song": {"custom_song_id": 1600001},
  "drop_refine": {"build_margin": 0.15, "plateau_margin": 0.05, "loudness_window_s": 3.0}
}
```

---

## Part 4: Pre-Registered Evaluation Bars & Vertical-Slice Rollout Plan

Follow `CLAUDE.md`'s rule: **small vertical slices, pre-registered pass marks before running benchmarks, never claim "playable" without validator + in-game verification.**

### Rollout Slices

| Slice | Scope | Deliverable & Automated Gate | Est. Effort |
|---|---|---|---|
| **Slice 0 (Sanity)** | `gdmaker/timemap.py` + `trajectory.py` ribbon tracer on 1 synthetic 128 BPM cube stretch (20 s) | `tests/test_trajectory.py` passes on CPU (`FastSimulator` C++ core): 100% of beats hit, `validate(band="sm")` passes on **first build** with zero retries. | Small |
| **Slice 1 (Cube Dynamic)** | Full Cube Trajectory-First (`jump_flat`, `step_up`, `step_down`, `stair_chain`, `orb_bounce`, `pad_launch`, spike pits, overhead framing) wired into `generate_level.py` | Run on the 5 benchmark songs (RAIZHELL, Werq, Volatile Reaction, Pixelland, Synthetic 128). Must clear Bars T1–T6 below before adding more modes. | Medium |
| **Slice 2 (All Modes + Multi-Speed)** | Trajectory-first Ship (energy-sculpted), Wave (45° beat zigzag), UFO, Ball, Robot + multi-speed `plan.py` (`0.5x`/`1x`/`2x`) | 5/5 songs pass `validate(band="sm")` with ≥3 distinct modes per song, zero fallback to static corridors, generation time < **60 seconds/song** (10–30× faster than Copy Mode!). | Medium |
| **Slice 3 (Human Style Grammar)** | `scripts/mine_motifs.py` → `configs/motif_grammar_s1.json` plugged into `motifs.py` | Object density, height histogram JS-distance, and pattern entropy measurably closer to `s1` rated reference set than Slice 1 and Terrain `t1`, with **0% copied geometry**. | Small–Medium |
| **Slice 4 (In-Game + Deco)** | Fix Decoration d2 via Part 2.3 diagnostic checklist; developer playtests 2 full songs in GD 2.2091 | Developer rubric: synced, readable, fun, feels like a designed level, colours match preview. Then wire `"trajectory"` as default in `sonora` web tab (unlocking public hosting!). | Developer playtest |

### Pre-Registered Bars for Slice 1–2 (`scripts/m5_traj_eval.py`, 5 Benchmark Songs, Band `sm`)

| # | Metric | Bar | Why |
|---|---|---|---|
| **T1** | Whole-level playability (`validate(band="sm")`, **including** whole-level timing!) | **5 / 5 playable** (≥ 90% of segments pass on attempt 1) | Stronger than Copy Mode (which disabled whole-level timing). |
| **T2** | Music sync (`gdmaker.sync.measure`, D-012) | **5 / 5 SYNCED**, ≥ 95% of required taps within ±30 ms of their target hit | Guaranteed by forward ribbon construction. |
| **T3** | Empty stretches (`metrics.empty_stretches`) | **≤ 3.5 s** on every song | Tighter than Copy Mode's 4.0 s bar. |
| **T4** | Structural density (cube sections) | **≥ 150 gameplay objects / 100 blocks** (baseline `31.9`, terrain `87.7`, real `382`) | Ensures terraced platforms + overhead framing look genuinely built. |
| **T5** | Originality | **0 copied pieces**, 100% allow-listed objects (zero `pending_object_classes`!) | Unlocks public hosting & eliminates unchecked hitbox risks. |
| **T6** | Generation speed | **≤ 120 s per full song** (target ~30–60 s) | Makes web-tab iteration practical (vs 15–40 min in Copy Mode). |
| **T7** | Sight-readability + In-game verdict | **0 pad-skip traps**, **0 scaled blocks > 30 units**, developer completes RAIZHELL without unfair deaths | Directly prevents every failure from `playtests/2026-11-30_copy_mode.md`. |

---

## Part 5: Slice 1b — Fixing "Too Simple" (2026-12-15)

### 5.1 Root Cause of "Too Simple" in `pixelland_s1.gdlvl`
`playtests/2026-12-15_trajectory_s1.md` confirmed the trajectory engine works cleanly in-game (zero unfair deaths, zero invisible floor holes, synced on the beat), with one clear design gap: **only 89 cube presses in 157 s (`0.57` clicks/s, median 1.56 s between clicks), 0 orbs, and 1 pad**.

Reading `gdmaker/generate/trajectory/generator.py`, `stretch.py`, and `configs/generate_trajectory_s1.json` reveals the three exact bottlenecks:

1. **Accent-only `pick_hits()` starved click density:**
   - `cube.accents.taps_per_s` is still `[0.1, 0.9]` with `density_curve: 2.0` (`generate_trajectory_s1.json:39-47`). At moderate energy (`w = 0.5`), the target is `0.1 + 0.8 * 0.25 = 0.30` clicks/s (1 click every 3.3 s).
   - `pick_hits()` (`generator.py:42-50`) refuses any beat without a sharp onset spike (`max(acc, low) < min_accent`) and penalizes offbeats (`offbeat_penalty: 0.15`).
   - **Developer direction (2026-12-15):** Use the music analysis as a **reference for pacing, groove, and energy**, not a strict 1-to-1 filter on isolated librosa onset peaks. Fast/energetic sections should carry steady rhythmic click flow even when individual beats don't spike above `min_accent`.
2. **`orb_pairs` got zero triggers across all 5 songs:**
   - `stretch.py:183-185` only triggers `_orb_pair` when two consecutive hits are inside `orb_pairs.gap_s = [0.30, 0.46]` s. Because `pick_hits()` averaged `1.56 s` between hits, almost no consecutive hits fell inside `[0.30, 0.46]` s.
3. **Pads were hard-locked to drops only:**
   - `stretch.py:209` (`if is_pad and hit.kind != "drop": continue`) prevented any non-drop pad from ever being placed, leaving Pixelland (3:54) with **1 pad total**.

### 5.2 Do NOT Tighten Below 70 ms Yet
Pixelland s1 *already* has a tighter median tap window (`242 ms`) than Stereo Madness (`392 ms`). Lowering the `sm` band below `70 ms` creates frustrating, memorization-heavy levels rather than exciting ones. Real Hard/Harder GD gameplay feels lively because of **click density (`1.0–1.8` clicks/s), rhythmic chains, orbs/pads, vertical contrast, speed changes (`2x`), and mode variety**—keep `band = "sm"` (`70 ms`).

### 5.3 Concrete Slice 1b Changes (Cube Pacing + Orbs/Pads + Richer Shapes)

1. **Groove-Reference Hit Picker (`gdmaker/generate/trajectory/generator.py` + `configs/generate_trajectory_s1b.json`):**
   - Raise `taps_per_s` to `[0.55, 1.8]` (or configurable per difficulty preset) and flatten `density_curve` from `2.0` to `1.1–1.2` so mid-energy verses stay lively instead of collapsing to `0.3` taps/s.
   - Lower `offbeat_penalty` from `0.15` to `0.05`.
   - **Add a `groove_fill` stage inside `pick_hits()`** (after picking strong accents, before `_fill_hits` emergency gaps):
     - In stretches where local click density is below `_target_taps_per_s(t)` (especially when `intensity(t) >= 0.40`), promote regular grid **beats** (preferring downbeats, then beats 2/3/4) up to the target density **even if `max(acc, low) < min_accent`**, marked `Hit(t, "groove", score)`.
     - In high-energy stretches (`intensity(t) >= 0.60`), also promote intentional **close pairs** on the beat/half-beat grid (`dt` inside `[0.30, 0.52]` s—which covers consecutive beats at 115–200 BPM and beat+half-beat syncopations) so `chain` and `_orb_pair` regularly fire!
     - Keep all hits snapped to the song's beat/half-beat grid so every click still *feels* locked to the groove, while eliminating dead 1.6 s stretches.

2. **Unlock Orbs (`gdmaker/generate/trajectory/stretch.py`):**
   - Widen `orb_pairs.gap_s` slightly from `[0.30, 0.46]` to `[0.28, 0.52]` (still verified by `_orb_pair`'s simulator + jitter checks!) so consecutive beats on 115–130 BPM tracks (`0.46–0.52 s`) can become jump-to-orb pairs as well as faster tracks.
   - Keep `yellow_orb` (`ID 36`, `playtest-ok`); ensure `_orb_pair` is attempted whenever a close pair occurs in a standing start, targeting at least ~3–8 orb pairs on a full song so orbs can finally be playtested in-game.
   - Add a **multi-orb / orb-after-step** option only after basic `yellow_orb` pairs pass in-game playtesting.

3. **Unlock Pads (`gdmaker/generate/trajectory/stretch.py` + `motifs.py`):**
   - Remove the hard gate `if is_pad and hit.kind != "drop": continue` (`stretch.py:209`).
   - Keep drops at high pad priority (`w *= 1000.0`), and allow non-bypassable calibrated pads (`yellow_pad 35`, `pink_pad 140` — both `playtest-ok`) on regular downbeats/climbs with a controlled weight (e.g. `pad_regular_weight: 0.25`, cooldown ≥ 6 s between pads, only when `row <= 3` so pads launch *up* onto high terraces).
   - Keep all T7 readability invariants (`_jump_does_it` rejects bypassable pads; zero hazards on/above pad arc).

4. **Richer Cube Shapes (all `playtest-ok`: `block 1`, `spike 8`, `yellow_orb 36`, `yellow_pad 35`, `pink_pad 140`):**
   - Raise `max_chain` from `4` to `6` so energetic phrases flow through 3–5 consecutive beat jumps/stairs instead of resetting to flat walking every 2 clicks.
   - Add **landing-spike / tight-terrace motifs** (`p2u1_s1` or `u1` followed immediately by `s1` via chain) and **2-row pit climbs** (`p2u2`, kept only if `calibrate.py` confirms window ≥ 100 ms and T7 clean).
   - Keep `min_floor_blocks` tight (`1–2` blocks) so terraces feel architectural and purposeful rather than long flat runways.

5. **Pre-Registered Slice 1b Gate (Quick Turnaround Before Slice 2):**
   - Run on Pixelland + RAIZHELL first (optionally all 5 songs):
     - **T1–T7 all still pass** (100% `playtest-ok`, 0 copied pieces, 0 T7 traps).
     - Cube click rate on Pixelland rises from `0.57` clicks/s to **`1.0–1.6` clicks/s**.
     - **Orbs ≥ 3** and **Pads ≥ 3** placed and validated on Pixelland/RAIZHELL.
     - Developer playtests one Slice 1b level (or 60–90 s excerpt) to confirm cube pacing now feels fun and engaging.

---

## Part 6: Slice 2 Blueprint — Shaped Flying/Ball Modes & Multi-Speed

Once the Slice 1b cube playtest feels fun, **Slice 2 is the biggest remaining lever for variety** (replacing the 5 plain baseline ship corridors and constant `1x` speed). Keep strictly to `playtest-ok` objects (`block 1`, `spike 8`, `blue_orb 84`, `yellow_orb 36`, `ship/ball/ufo/wave/cube` portals, `speed_0_5x / 1x / 2x`):

### 6.1 Multi-Speed Inside `gdmaker/generate/trajectory/` (Do Not Edit `gdmaker/plan.py`)
- Wrap `make_plan()` inside `gdmaker/generate/trajectory/plan.py` to assign per-segment speeds from `intensity` + `drop_at_start`:
  - Quiet intro/bridge (`intensity < 0.32`): `"0.5x"` or `"1x"`
  - Verse / build: `"1x"`
  - High-energy drop (`intensity >= 0.70` or `drop_at_start`): `"2x"`
- Place the speed portal (`speed_0_5x` 200 / `speed_1x` 201 / `speed_2x` 202) at segment start `x_of_t(t0)`, and calibrate the exact simulator trigger offset in `tests/test_timemap.py` so simulated `p.x` matches `TimeMap.x_of_t(tick / 240.0)` within ≤15 units across speed transitions!
- `calibrate.py` already keys its cache by `speed` — verify `0.5x`, `1x`, and `2x` motifs calibrate cleanly (remember: 2 spikes at `0.5x` is `75 ms`, 1 spike is safer; 3 spikes only at `2x`).

### 6.2 `playtest-ok` Non-Cube Mode Builders (Inside `gdmaker/generate/trajectory/modes.py`)
All mode stretches enter via the proven 3-block entry ceiling guard and exit via the proven funnel + `gravity_normal` (10) + `cube_portal` (12), validated with `validate_quick` (narrow search `input_period=4` first) so runtime stays well under T6 (`≤ 10 min`):

1. **Shaped Ship (`ship_portal` 13, 10-block corridor rows `0..9`):**
   - Compute a smooth target altitude curve `y_target(t)` from SONORA's `intensity(t)` + slow musical phrase waves, clamped to ship climb/dive slope (`|dy/dx| <= 0.55`) inside `row in [2.5, 7.0]`.
   - Build continuous stepped floor and ceiling terrain (full `ID 1` blocks filled to ground/row 9) leaving a **`3.0–3.5` block gap** (above `sm`'s `2.0` min), with beat-aligned 1-block spikes/teeth on strong downbeats where headroom ≥ `4.0` blocks.
2. **Wave (`wave_portal` 660, 10-block corridor rows `0..9`):**
   - Generate a piecewise ±45° zigzag centerline (`|dy/dx| = 1.0`) flipping direction on chosen beats/downbeats while staying inside `row in [2.5, 7.0]`.
   - Carve stepped full-block floor and ceiling corridors leaving **`3.5–4.0` blocks vertical clearance** (above `sm`'s `3.0` min).
3. **UFO (`ufo_portal` 111, 10-block corridor rows `0..9`):**
   - Step `_Engine` forward with a nominal UFO tap script on beats so altitude oscillates cleanly inside `[2.0, 7.5]`; build stepped floor/ceiling + beat gates leaving ≥ `3.0` blocks clearance (above `sm`'s `2.5` min).
4. **Ball (`ball_portal` 47, 8-block corridor rows `0..7`):**
   - Alternate floor (`row 0..2`) and ceiling (`row 5..7`) runs where each chosen beat triggers a required gravity flip (spike/pit placed directly behind each flip point so skipping the flip dies). Reuses the exact `calibrate.py` / `chain.py` on-hit replay logic—**Ball is a tap mode, so T2 on-hit sync works on Ball too!**
   - End with a normal-gravity reset before the cube portal (`CopyGenerator.modes_of` route check).

---

## Current Checklist for Claude (Updated 2026-12-15 — Creative Set-Piece Architecture)

Read [`docs/CREATIVE_ARCHITECTURE.md`](docs/CREATIVE_ARCHITECTURE.md) and [`docs/BLUEPRINT_MINING_SPEC.md`](docs/BLUEPRINT_MINING_SPEC.md) first, then proceed in order:

1. **Get developer sign-off on Decision D-024** (`docs/CREATIVE_ARCHITECTURE.md §3`):
   - Replace solid-fill-to-ground brick monoliths with airy topologies (`floating_deck`, `narrow_pillars`, `bridged_deck`, `slab_run`, sparing `terrace_mass`) + structured **ceiling tunnels** tied to the safe trajectory envelope.
   - Replace the raw `T4 ≥ 150 objects/100 blocks` brick-count metric with structural variety / topology / vertical-range metrics so we never optimize for brick walls again.
2. **Phase A (Airy 30-Unit Grid + Groove Pacing + Orbs/Pads):**
   - Snap structural platforms/pillars cleanly to the **30-unit grid** (eliminating overlapping white `ID 1` seams).
   - Apply Part 5's groove-reference hit picker, unlocked `orb_pairs` (`gap_s` `[0.28, 0.52]`), and unlocked non-drop pads.
   - Re-render Pixelland blocks 40–80 to visually confirm the jump from solid walls to airy, varied GD architecture.
3. **Phase B (Mine All 45,647 Rated Levels in `data/sections/s1/`):**
   - Implement `scripts/mine_blueprints.py` per `docs/BLUEPRINT_MINING_SPEC.md` → `configs/blueprints_s1.json` (pure aggregated phrase blueprints, support topologies, flying profiles, and transition tables across **all star bands `Easy 2★ → Demon 10★`**, zero raw geometry/IDs, CPU-only).
4. **Phase C (Phrase Composer + Slice 2 Modes, Multi-Speed & Calibration):**
   - Build `phrases.py` (4–16 beat set-pieces with contrast + `section.cluster` repetition/escalation) + `modes.py` (shaped Ship with floating islands, Wave, UFO, Ball) + multi-speed `0.5x / 1x / 2x`.
   - Build one 30-second in-game calibration level to verify `slab 40`, `half_spike 39`, `small_spike 103`, `pink_orb 141`, and a single `899` BG/Ground section color trigger.
5. **Phase D (True Difficulty Ladder `Easy → Demon`):**
   - Wire `configs/difficulty_{easy,normal,hard,harder,insane,demon}.json` to sample matching star-tier blueprints from `configs/blueprints_s1.json`, unlocking higher speeds (`3x/4x`), `mini`, gravity flips, and multi-orb chains as each mechanic clears calibration.
   - Keep `copy.py`, `plan.py`, `baseline.py`, and `sonora` untouched until developer approval.
