# Creative Level Generation Architecture — Dataset-Driven Set-Piece Synthesis

> **Written:** 2026-12-15 (after visual review of `pixelland slice 1` vs `pixelland slice 1b`, blocks 40–80).  
> **Audience:** Claude Code and the developer.  
> **Core Goal:** Generate **original, creative, well-designed Geometry Dash levels** that draw design intelligence from the **entire 45,647-level rated dataset (`data/sections/s1/`)**—spanning **2★ Easy to 10★ Demon**—without copying raw creator geometry and without collapsing into repetitive brick walls.

---

## 1. The Diagnosis: Why Slice 1b Still Looked Like "Generated Brick Walls"

Slice 0 and Slice 1 solved the **hardest engineering problem**: exact 240 Hz calibration, chain verification, on-hit beat sync, and 100% first-build playability (`docs/TRAJECTORY_PLAN.md §9–11`). **Do NOT throw away the trajectory engine.**

However, the visual comparison of `pixelland slice 1` vs `pixelland slice 1b` exposed **four structural design traps** that tweaking `taps_per_s` alone will never fix:

1. **Goodhart's Law on `T4` (`objects / 100 blocks ≥ 150`):**
   - Filling every elevated terrace solidly down to `y = 0` hit `316` objects/100 blocks on paper, **by turning every platform into a massive 4–5 block tall solid brick monolith** (e.g., 65 identical `ID 1` blocks in one rectangle).
   - Real GD levels (from Stereo Madness up through modern 10★ Demons) are **airy and sculpted**: 1-block-thick floating platforms, thin slabs, narrow 1-block pillars, arched/supported bridges, open sky underneath, and framed tunnels above.
2. **Per-beat independent coin flips cannot create "level design":**
   - Rolling a weighted random die independently on each beat (`stretch.py`) produces random local noise (`wall → 3 spikes → narrow wall → 3 spikes → giant wall`).
   - Creative GD levels are composed in **4-to-16-beat *Set-Pieces* (Phrases)** with deliberate architectural identity, elevation arcs, visual contrast, and musical repetition (`A / A' / B`).
3. **Overlapping `ID 1` seams from fractional-`x` placement:**
   - Because `ID 1` has a bright white border on all 4 sides, overlapping blocks to bridge continuous float anchors (`x(hit) - press_dx`) draws ugly double vertical white lines inside pillars and walls.
   - Real GD levels align structural solids cleanly to the **30-unit editor grid** (at `1x`, ±15 units = ±48 ms max quantization, ~24 ms average—easily inside `140–300 ms` tap windows and verified by on-hit replay!).
4. **Hand-coded "Stereo Madness" rules are a dead-end ceiling:**
   - The developer has the **entire ~45,647 rated GD level dataset** already processed into `data/sections/s1/` (spanning Easy 2★ through Extreme Demon 10★, all game modes, all speeds).
   - Hand-coding 13 basic cube motifs throws away 99% of the creative variety in GD (orb chains, gravity-flip sequences, floating island runs, ceiling tunnels, pad vaults, tight high-CPS timings, mini-mode sections, fast 2×–4× drops).

---

## 2. The Unifying Concept: 3-Layer Creative Architecture

Why did earlier attempts split into two bad extremes?
- **Copy Mode:** Kept 100% of dataset richness, **0% originality/adaptability** (pasted raw creator blocks verbatim).
- **M5 Redesign (`SectionGPT`):** Tried to learn **raw 0.5-unit coordinates** directly → failed physics/sync (`11.5% / 9.1%`).
- **Trajectory Slice 1b:** Kept 100% playability/originality, **~5% architectural creativity** (13 hand-coded brick-wall motifs).

**The solution is to separate *Design Knowledge* (mined from all 45k rated levels) from *Physics Realization* (solved by the trajectory engine):**

```text
┌──────────────────────────────────────────────────────────────────────────────┐
│ LAYER 1: ABSTRACT BLUEPRINT LIBRARY (Mined from ALL 45,647 rated levels s1) │
│  • NOT raw rectangles, NOT level IDs — pure abstract design knowledge        │
│  • Grouped by difficulty tier (Easy 2-3★, Hard 4-5★, Insane 6-9★, Demon 10★) │
│  • Contains: Phrase Archetypes, Support Topologies, Cadence Patterns,        │
│    Elevation Arcs, Orb/Pad/Gravity Combos, Framing Styles, Mode Transitions  │
└───────────────────────────────────────┬──────────────────────────────────────┘
                                        │ samples coherent 4–16 beat phrases
                                        ▼
┌──────────────────────────────────────────────────────────────────────────────┐
│ LAYER 2: MUSICAL PHRASE COMPOSER (Uses SONORA as a creative reference)       │
│  • Breaks each song section into 4- or 8-bar musical phrases                 │
│  • Picks contrasting Set-Piece Blueprints matching energy, tempo & star tier │
│  • Repeats & escalates phrases on matching SONORA clusters (A -> A' -> B)    │
│  • Drives groove-reference click density (not strict isolated accent peaks)  │
└───────────────────────────────────────┬──────────────────────────────────────┘
                                        │ hands phrase blueprint + beat targets
                                        ▼
┌──────────────────────────────────────────────────────────────────────────────┐
│ LAYER 3: CLEAN 30-UNIT GRID ARCHITECTURAL REALIZER + 240 Hz TRAJECTORY CHECK │
│  • Builds airy, varied geometry: floating decks, 1-block pillars, slabs,     │
│    supported bridges, ceiling tunnels, orb chasms, pad vaults, mode sections │
│  • Zero overlapping block seams (clean 30-unit grid)                         │
│  • Verified by _Engine calibration, chain jitter checks, on-hit replay,      │
│    and band playability limits (scaling cleanly from Easy 120ms to Demon)    │
└──────────────────────────────────────────────────────────────────────────────┘
```

**Why this achieves real creativity AND 100% originality:**
Just as a human creator learns *ideas* from playing 10,000 levels ("a floating 1-block pillar climb into a yellow orb over a spike pit, landing inside a 3.5-block ceiling tunnel with inverted spikes"), the generator mines **abstract multi-beat phrase blueprints** from all 45,647 rated levels and **synthesizes them fresh** on the clean 30-unit grid to fit the user's song, tempo, energy, and chosen difficulty.

---

## 3. Architectural Geometry: Breaking Out of Solid Brick Walls

Replace `terrain.Course`'s single solid-fill assumption with **5 distinct, clean 30-unit-grid Structural Topologies** (every single one uses standard grid blocks with **zero overlapping seams**):

| Topology | Geometry (30×30 Grid) | Visual Feel & When to Use |
|---|---|---|
| **`floating_deck`** | 1-block-thick horizontal row at `row` only; **open air underneath** (optional spike bed on `row 0` across pits). | Classic GD airy platforming (Stereo Madness, Back On Track, modern 4–10★). **Primary default (~40% of phrases).** |
| **`narrow_pillars`** | Clean `1`-wide or `2`-wide vertical columns (`row 0..r`) standing in a spike bed with open air between columns. | Rhythmic pillar staircases, high-speed hops, dramatic climbs. |
| **`bridged_deck`** | 1-block-thick horizontal deck at `row` with `1`-block-wide support columns every 4–5 blocks (open archways underneath). | Long elevated runs & landings without 65-block solid monoliths. |
| **`slab_run`** | Thin half-height slabs (`ID 40`, after 1-minute in-game calibration check!) suspended in open air. | Fast staircases, light stepping stones, quick vertical weaves. |
| **`terrace_mass`** | Solid filled blocks down to `row 0`. | Used **sparingly (~15–20%)** for heavy bass drops or grounded starts—never the whole level. |

### Architectural Framing (Requires New Developer Decision D-024)
Real GD levels don't leave the top 70% of the screen completely empty sky. Propose **Decision D-024** to update Decision B for the trajectory generator:
- **Replace the raw `T4 ≥ 150 objects/100 blocks` metric** (which accidentally incentivized giant brick walls!). Measure **structural variety** instead: distinct topologies used, vertical range, orb/pad/mode variety, and ceiling-tunnel usage.
- **Allow structured architectural framing** tied directly to the trajectory envelope (never random floating junk!):
  - **Ceiling Tunnels:** A clean 1-block-thick ceiling `3.5–4.5` blocks above a `floating_deck` or `bridged_deck` for a full 4-to-8-beat phrase, with inverted spikes (`ID 8`, `rotation=180`) only where headroom above the simulated jump apex is ≥ `1.5` blocks (verified by `_Engine` so it never shrinks the tap window!).
  - **Overhanging Archways / Gates:** 2–3 block upper beams framing pad launches or orb jumps (respecting the T7 rule: never low enough to kill a pad arc or trap the player!).
  - **Under-platform Spike Beds & Obstacles:** Keep open-air pits lined with ground spikes (`row 0`) beneath floating platforms so the danger below is visually unmistakable.

### Clean 30-Unit Grid Alignment (Eliminating Double White Seams)
- Snap structural floor/pillar columns strictly to integer multiples of `GRID = 30.0` (`col * 30 + 15`).
- Why sync still holds:
  - At `1x` speed (`311.58` u/s), snapping a motif anchor to the nearest 30-unit grid cell moves `press_x` by at most `±15` units (`±48 ms`, mean `±24 ms`).
  - At `2x` speed (`387.42` u/s), max shift is `±38 ms` (mean `±19 ms`).
  - Because `on-hit replay` (D-023) verifies that pressing on the **exact musical beat** survives every stretch, grid-aligned motifs stay 100% synced *and* look razor-sharp in-game with zero overlapping block borders!
  - Orbs (`36`, `84`, `141`…) and pads (`35`, `140`…) can snap to the 15-unit half-grid (standard GD editor practice) for fine-tuned chain/orb timing.

---

## 4. Phrase-Level Creative Composition (How Levels Feel *Designed*)

Instead of rolling a random 1-beat motif at each click, `compose_stretch` becomes a **two-level composer**:

### Level A: Phrase Plan (4 to 8 Bars per Phrase)
Split each cube (or ball/mode) stretch into musical phrases aligned to SONORA's downbeats (e.g., 4-bar phrases ≈ `6–8 s` at 128 BPM). For each phrase, pick a **Phrase Blueprint** sampled from the mined `s1` library (`docs/BLUEPRINT_MINING_SPEC.md`) filtered by `(difficulty_band, energy_bucket, mode)`:

Example Phrase Archetypes (mined from `s1`, not limited to Stereo Madness):
1. **Airy Pillar Staircase (`narrow_pillars`):** 3–5 consecutive 1-block-wide pillars climbing `+1` row per beat, ending in a dramatic drop or pad vault.
2. **Floating Island Weave (`floating_deck` / `slab_run`):** Alternating 2–4 block floating platforms weaving up and down (`+1, 0, -1, +2`) over a continuous spike bed.
3. **Orb Chasm Phrase (`floating_deck` + `orb_pairs` / `orb_chains`):** Launch off a floating ledge into 1–2 mid-air orbs (`yellow_orb`, `blue_orb` gravity flip on Hard+, `pink/red/black` on Harder+) across a wide spike chasm onto an elevated landing.
4. **Ceiling Tunnel Run (`floating_deck` + `ceiling_tunnel`):** Enclosed 4-block-high corridor with floor spikes, inverted ceiling spikes, and quick hops—classic GD tension!
5. **Pad Vault & Drop (`pad_launch` + `bridged_deck`):** Yellow/pink pad launching over a tall spire onto a high deck, followed by a fast descent or orb catch.
6. **High-CPS Technical Chain (Harder / Insane / Demon tiers):** Tighter ground/orb/gravity-flip micro-chains (`0.25–0.40 s` cadence, `45–70 ms` windows, `2x–3x` speed) mined directly from 6–10★ sections of `s1`.

### Level B: Musical Coherence & Contrast Rules
- **No monotony:** Adjacent phrases MUST differ in either **topology** (`floating_deck` → `ceiling_tunnel` → `narrow_pillars`) or **vertical direction** (climbing phrase → high plateau/orb phrase → descending phrase).
- **Musical Call-and-Response (`section.cluster`):** When SONORA tags two sections with the same `cluster` (e.g., Verse 1 & Verse 2, or Chorus 1 & Chorus 2), reuse the **phrase archetype sequence** from the first occurrence and apply an **escalation transform** on the repeat (e.g., `+1` elevation, swap `s1`→`s2`, add ceiling framing, or bump speed `1x`→`2x`).
- **Groove-Reference Hit Selection:** Use SONORA's beats, tempo, and energy as the *reference grid* (not strict accent-only filtering!). Match each phrase's **mined cadence pattern** from `s1` (e.g. steady 1-beat drive, beat+half-beat syncopation, 3-click burst + breather) scaled to the section's loudness and target difficulty's clicks/sec.

---

## 5. Multi-Difficulty Ladder (`Easy 2★` → `Demon 10★`) Built In From Day One

The generator must not be hard-wired to Stereo Madness (`sm` = 70 ms, `1x` speed, 5 basic objects). Every difficulty band becomes a **declarative profile** (`configs/difficulty_<band>.json`) paired with **star-matched blueprints mined from `s1`**:

| Difficulty | `s1` Blueprint Pool | `min_window_ms` | Target Clicks/s | Speeds | Mechanics Unlocked | Flying Gap (Ship / UFO / Wave) |
|---|---|---|---|---|---|---|
| **Easy (2–3★)** | `2–3★` | `100 ms` | `0.6 – 1.1` | `0.5x, 1x` | `block`, `spike`, `slab*`, `yellow_orb`, `yellow/pink_pad` | `3.5 / 3.5 / 4.0` |
| **Normal (3–4★)** | `3–4★` | `85 ms` | `0.9 – 1.4` | `0.5x, 1x` | `+ short chains (3–4)`, ceiling tunnels | `3.2 / 3.2 / 3.6` |
| **Hard (4–5★)** | `4–6★` | `70 ms` (`sm`) | `1.1 – 1.8` | `0.5x, 1x, 2x` | `+ orb pairs, blue_orb* gravity flips, ball/wave/ufo, chains (5–6)` | `2.6 / 2.8 / 3.2` |
| **Harder (6–7★)** | `6–8★` | `55 ms` | `1.4 – 2.2` | `1x, 2x, 3x*` | `+ double-orb chains, pink/red_orb*, gravity portals, spider/robot*` | `2.2 / 2.4 / 2.6` |
| **Insane (8–9★)** | `8–9★` | `42 ms` | `1.8 – 2.8` | `1x, 2x, 3x*` | `+ mini portal*, black/green_orb*, rapid mode switches` | `1.8 / 2.0 / 2.2` |
| **Demon (10★)** | `10★` | `28 ms` | `2.4 – 4.0` | `1x, 2x, 3x*, 4x*` | Full verified mechanic set, high-CPS orb/gravity/mini sequences | `1.4 / 1.7 / 1.7` |

> `*` **Calibration Gate (`CLAUDE.md` golden rule):** Any object class not yet marked `playtest-ok` in `configs/objects_allowlist.json` (`slab 40`, `half_spike 39`, `small_spike 103`, `pink_orb 141`, `red_orb 1333`, `green_orb 1022`, `black_orb 1330`, `size_mini 101`, `speed_3x/4x`, `robot_portal 745`, `spider_portal 1331`) is unlocked **only after passing a single 30-second in-game calibration level** (`scripts/make_mechanic_calibration.py`). One 2-minute playtest by the developer unlocks an entire tier of mechanics safely!

---

## 6. Visual Polish Without Breaking Play (Official-Level Feel)

Before revisiting complex d2 decoration, two lightweight, low-risk visual upgrades immediately lift bare levels from "debug grid" to "clean official GD":
1. **Simple Section Color Triggers (Channel `1000` BG + `1001` Ground + `1009` Ground2 only):**
   - Test **one single 899 color trigger** in a 10-second calibration level first (confirming GD 2.2091 shows the color shift in play—unlike d2 which stacked 16 channels + pulse triggers untested).
   - Once verified, shift BG/Ground hue cleanly on SONORA section starts and drops (matching the song's mood/energy).
2. **Clean Grid Block Skins (from `objects_2.2081.json`):**
   - Once verified in calibration, allow 3–4 classic GD `30×30` solid block skins (plain border, brick, grid, outline-top) so floating decks, pillars, and ceilings have distinct visual texture without changing any hitboxes.

---

## 7. Phased Rollout Plan (Building Directly on Claude's Existing `trajectory` Branch)

Do **not** discard Slice 0/1 code—evolve `gdmaker/generate/trajectory/` incrementally while keeping `copy.py` untouched at tag `copy-c1`:

| Phase | Goal | Concrete Deliverables | Gate / Exit Criterion |
|---|---|---|---|
| **Phase A (Grid + Airy Geometry + Decision D-024)** | Kill the brick walls & glitch seams immediately | 1. Developer approves D-024 (floating platforms, structured ceiling tunnels, replace raw `T4` brick-count bar).<br>2. Update `terrain.py` to clean **30-unit grid** placement (zero overlapping `ID 1` seams) + support `floating_deck`, `narrow_pillars`, `bridged_deck`, `ceiling_tunnel`, `terrace_mass`.<br>3. Add groove-reference hit density + unlock `orb_pairs` & non-drop pads. | Visually compare Pixelland blocks 40–80: airy floating platforms + pillars + tunnels + orbs/pads, zero overlapping seams, T1–T3/T5–T7 pass. |
| **Phase B (Dataset Blueprint Miner on `s1`)** | Learn creative variety & difficulty profiles from all 45,647 rated levels | Build `scripts/mine_blueprints.py` per `docs/BLUEPRINT_MINING_SPEC.md` → outputs `configs/blueprints_s1.json` (pure aggregated stats & phrase schemas per star band `2★–10★`, zero raw geometry/IDs). | Report mined distributions across `easy / hard / harder / insane / demon` (topologies, elevation arcs, cadences, orb/pad/framing rates). |
| **Phase C (Phrase Composer + Slice 2 Modes & Multi-Speed)** | Creative set-piece levels across modes & speeds | 1. Phrase-level composer (`phrases.py`) sampling mined `s1` blueprints with musical contrast + `section.cluster` repetition.<br>2. `playtest-ok` shaped **Ship, Wave, UFO, Ball** (`modes.py`) + multi-speed `0.5x / 1x / 2x` (`TimeMap`).<br>3. One 30-second in-game calibration level for `slab 40`, `half_spike 39`, `small_spike 103`, `pink_orb 141`, and a single `899` BG color trigger. | 5/5 benchmark songs pass T1–T3/T5–T7 with ≥3 modes/song, varied set-piece silhouettes, developer playtests RAIZHELL + Pixelland. |
| **Phase D (Difficulty Ladder: Easy → Demon)** | Generate genuinely harder levels on demand | Config profiles `configs/difficulty_{easy,normal,hard,harder,insane,demon}.json` sampling the matching `s1` star-tier blueprints + calibration level for `red/green/black orbs`, `mini`, `3x/4x`, `robot/spider`. | Same song generates measurably distinct Easy (3★) vs Hard (5★) vs Insane (8★) vs Demon (10★) levels (monotone CPS, window width, speed, mechanic richness). |
