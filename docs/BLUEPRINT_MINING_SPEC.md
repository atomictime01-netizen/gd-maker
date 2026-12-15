# Blueprint Mining Spec — Extracting Creative Design Patterns from `data/sections/s1/`

> **Purpose:** Turn the 45,647 already-simulated rated levels in `data/sections/s1/` into a **license-clean, original, multi-difficulty library of abstract gameplay blueprints** (`configs/blueprints_s1.json`) that drives the Phrase Composer in `docs/CREATIVE_ARCHITECTURE.md`.  
> **Key Constraint (`CLAUDE.md`):** Zero raw level geometry, zero level IDs, zero creator names are ever exported to `configs/blueprints_s1.json`. Only aggregated structural schemas, transition counts, and statistical distributions—safe to commit and safe for public hosting.  
> **Compute Constraint:** 100% pure Python + NumPy on local CPU (no PyTorch, no Kaggle, reads existing `data/sections/s1/part-*.jsonl.gz` in ~2–4 minutes).

---

## 1. What We Already Have in `data/sections/s1/`

Each line of `data/sections/s1/part-*.jsonl.gz` (`schema: gdmaker.sections/1`, built by `scripts/build_sections.py`) already contains, for every rated & popular level (`≥ 1 star`, `≥ 10,000 downloads`):
- Level metadata: `stars` (`1..10`), `band` (`easy`, `normal`, `hard`, `harder`, `insane`, `demon`), `downloads`, `likes`, `featured`, `epic`, `split` (`train`, `val`, `test`).
- Per eligible section:
  - `mode`, `speed`, `mini`, `upside_down`, `length`, `seconds`,
  - `rects`: merged solid hitboxes `[x0, y0, x1, y1]` (level coords, `y = 0` is ground top),
  - `objects`: `[id, x, y, rot, fx, fy, extra]` (hazards, orbs, pads, portals),
  - For simulated tap-mode sections (`sim == "pass"`): `spawn_y`, `exit_y`, `presses` (`[x, ticks_held, window_ms, early_ticks, late_ticks]`).

**Filter rule:** Use `split == "train"` only (keep `val` and `test` strictly untouched as reference sets for evaluation!). Prefer `featured` / `epic` levels with a mild weight boost (e.g. `2.0x` for featured, `3.0x` for epic) so the mined style reflects well-designed rated levels.

---

## 2. What to Extract Per Section (`scripts/mine_blueprints.py`)

### 2.1 Filter Out Out-of-Reach Clutter First!
Remember the lesson from Copy Mode c2 (`M5_REDESIGN §19`): **42% of rectangles/objects in `s1` are decorative off-path clutter.**
- Replay the section's stored comfortable presses (or approximate path band from `spawn_y` + press points) to get `y_path(x)` per 30-unit column.
- Consider only solids/hazards/orbs/pads within `[-4.5 blocks, +5.5 blocks]` vertically of `y_path(x)` (enough to capture supporting pillars, ground spike beds below, and overhead ceilings above, while ignoring sky-high block art!).

### 2.2 Classify Each Tap-Mode Press Event (Cube, Ball, Robot, Spider)
For each consecutive press `k` (at `x_k`) → `k+1` (at `x_{k+1}`), extract a **Semantic Step**:

```python
@dataclass(frozen=True)
class MinedStep:
    action: str           # "jump_surface" | "jump_pit" | "step_up" | "step_down"
                          # | "orb_yellow" | "orb_pink" | "orb_blue" | "orb_red" | "orb_green" | "orb_black"
                          # | "pad_yellow" | "pad_pink" | "pad_red" | "pad_blue" | "gravity_flip"
    dh_blocks: int        # clamped to [-4, +4]: change in player surface/apex row
    dt_bucket: str        # "burst" (<0.30s) | "tight" (0.30-0.46s) | "beat" (0.46-0.75s) | "space" (0.75-1.3s) | "long" (>1.3s)
    support: str          # "ground" | "floating_deck" | "narrow_pillar" | "bridged_deck" | "terrace_mass"
    has_ceiling: bool     # True if solid exists 2.5 to 5.5 blocks above path over this step
    has_ceiling_hazard: bool  # True if downward hazard hangs from that ceiling
    pit_under: bool       # True if open space / spike bed below player path
```

**How to classify `support` from `rects` under `(x, y_feet)`:**
1. If `y_feet <= 5`: `"ground"`.
2. Otherwise, find the solid rectangle supporting `y_feet` (`r.y1 ≈ y_feet`, `r.x0 <= x <= r.x1`):
   - If `r.y0 > 15` (open air underneath the platform!) → **`"floating_deck"`** (or `"slab_run"` if `r.y1 - r.y0 <= 18`).
   - Else if `r.x1 - r.x0 <= 65` (≤ 2 blocks wide, extending down) → **`"narrow_pillar"`**.
   - Else if there is an open void below neighbouring columns of the same deck height → **`"bridged_deck"`**.
   - Else → **`"terrace_mass"`**.

### 2.3 Group Consecutive Steps into Abstract Phrase Blueprints (Length 3–8 Steps)
This is what unlocks **creative phrasing** instead of 1-beat coin flips!
- Slide a window of `3` to `6` consecutive `MinedStep`s over each playable section.
- Canonicalize each window into a **Phrase Signature** (ignoring absolute height and absolute `x`!):
  - `dominant_support`: most common `support` in the phrase (`floating_deck`, `narrow_pillar`, `bridged_deck`, `terrace_mass`, `ground`)
  - `ceiling_mode`: `"none"` | `"tunnel"` (ceiling on ≥60% of steps) | `"partial"`
  - `arc_shape`: `"climb"` (`sum(dh) >= +2`), `"descend"` (`sum(dh) <= -2`), `"arch"` (goes up then down), `"valley"` (goes down then up), `"flat_weave"`
  - `step_pattern`: tuple of `(action, dh_blocks, dt_bucket)` (length 3–6)
  - `mechanics_used`: set of special objects (`yellow_orb`, `blue_orb`, `yellow_pad`, etc.)
- Aggregate counts of identical **Phrase Signatures** across the training set per `(mode, star_band)`!
- Keep only blueprints observed in **at least `min_creators = 3` distinct creators** (or aggregated statistics)—this guarantees **100% originality** (reusable idiomatic GD grammar, never one creator's proprietary level!).

### 2.4 Mine Flying / Wave Corridor Profiles (Ship, UFO, Wave)
For every eligible `ship`, `ufo`, and `wave` section in `s1` (per `star_band` and `speed`):
- Measure along the corridor (`10` blocks high):
  - **Vertical path oscillation:** distribution of altitude changes (`dy/dx` slope quantiles, peak-to-peak height range, wave/turn period in seconds).
  - **Corridor tightness:** quantiles (`p10, p25, p50, p75`) of vertical open gap in blocks.
  - **Obstacle style mix:** share of columns with `floor_only`, `ceiling_only`, `both_pinch` (tunnel), `floating_island` (middle block the player flies over OR under!), and `gravity_flip` portals.
  - Note that **`floating_island` in ship/UFO** (a suspended block in the middle of the corridor with space above/below) is one of the coolest, easiest-to-build features of real GD flying sections!

### 2.5 Mine Macro-Level Pacing & Transition Statistics (Per `star_band`)
Also store clean summary tables per `band` (`easy`, `normal`, `hard`, `harder`, `insane`, `demon`):
1. **Elevation histogram** (`row 0..8` distribution of player standing height).
2. **Support topology mix** (e.g., what % of rated `4–5★` cube sections are `floating_deck` vs `narrow_pillar` vs `terrace_mass` vs `ceiling_tunnel`!).
3. **Click density & timing window quantiles** (`presses_per_s` p25/p50/p75; `window_ms` p10/p25/p50).
4. **2nd-order Markov transition table** `P(next_phrase_archetype | prev_archetype, current_row_bucket, energy_bucket)` so adjacent phrases flow naturally like real levels.
5. **Mode & speed mix** per star band (e.g. share of `0.5x / 1x / 2x / 3x / 4x`, share of `cube / ship / ball / ufo / wave / robot / spider`).

---

## 3. Output Schema (`configs/blueprints_s1.json`)

Target size: **~100–300 KB** compressed/JSON—small enough to commit in git, fast to load in < 20 ms, zero dataset dependencies at generation time:

```json
{
  "schema": "gdmaker.blueprints/1",
  "source_dataset": "s1 (train split only; aggregated statistics, no level IDs or raw geometry)",
  "bands": {
    "easy": {
      "cube": {
        "presses_per_s": {"p25": 0.6, "p50": 0.9, "p75": 1.2},
        "window_ms": {"p10": 110, "p25": 180, "p50": 340},
        "support_mix": {"floating_deck": 0.42, "narrow_pillar": 0.18, "bridged_deck": 0.15, "terrace_mass": 0.15, "ground": 0.10},
        "ceiling_rate": 0.22,
        "elevation_hist": [0.15, 0.22, 0.24, 0.18, 0.12, 0.06, 0.03],
        "phrases": [
          {
            "id": "cube_easy_001",
            "creators": 42,
            "dominant_support": "floating_deck",
            "ceiling_mode": "none",
            "arc_shape": "climb",
            "mechanics": ["yellow_orb"],
            "steps": [
              ["jump_pit", 1, "beat"],
              ["jump_pit", 1, "beat"],
              ["orb_yellow", 2, "tight"],
              ["step_down", -2, "space"]
            ]
          }
        ],
        "transitions": { "...": "..." }
      },
      "ship": { "gap_blocks": {}, "obstacle_mix": {}, "slope_quantiles": {} },
      "wave": { "...": "..." },
      "ufo":  { "...": "..." },
      "ball": { "...": "..." }
    },
    "normal": { "...": "..." },
    "hard":   { "...": "..." },
    "harder": { "...": "..." },
    "insane": { "...": "..." },
    "demon":  { "...": "..." }
  }
}
```
*(Numbers in the schema snippet above are illustrative placeholders; actual values come directly from running `scripts/mine_blueprints.py` on `data/sections/s1/`.)*

---

## 4. How the Trajectory Generator Consumes `blueprints_s1.json`

1. User chooses `difficulty` (`easy` .. `demon`), `modes`, `song`.
2. `phrases.py` splits each stretch into 4-to-8-bar musical phrases aligned to SONORA's downbeats.
3. For each phrase, `phrases.py` filters `blueprints["bands"][difficulty][mode]["phrases"]` to those whose `mechanics` are currently `playtest-ok` (so newly calibrated mechanics automatically unlock more of the mined blueprint library with zero code rewrites!) and whose `arc_shape` fits the current row and musical energy.
4. `stretch.py` realizes the chosen phrase's `steps` on the **clean 30-unit grid** using the phrase's `dominant_support` (`floating_deck`, `narrow_pillar`, `bridged_deck`, `slab_run`, `terrace_mass`) and `ceiling_mode` (`tunnel` / `none`), aligning presses to the song's groove-reference beats and verifying every chain/orb/pad with `_Engine` + `on-hit replay`.
5. If a single step in a phrase can't fit the exact beat interval or window floor, degrade *that step* locally (keeping the phrase's topology and visual identity intact!) rather than reverting the whole stretch to flat walls.

---

## 5. Why This Solves Both Creativity AND Scalability

- **No hand-coding bottleneck:** Want more creative orb combos, gravity-flip ball patterns, or 8★ Insane gameplay? You don't hand-code Stereo Madness clones—you mine them directly from all 45,647 rated levels in `s1`, verify the mechanics once in-game, and let the 240 Hz trajectory engine realize them cleanly on any song!
- **True originality:** Every phrase is synthesized from abstract `(support, arc, cadence, framing)` schemas on the clean 30-unit grid to match *your* song's BPM and structure—zero copied levels, zero copyright blockers, 100% hostable on SONORA's public site.
- **Measurable evaluation (Slice 3):** Compare generated levels against `s1`'s held-out `val` split on **support-topology mix, elevation histogram, ceiling rate, phrase entropy, and click-rate distribution** per star band—no more Goodhart's Law on raw brick-wall object counts!
