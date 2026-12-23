# Learned design generator: plan (approved 2026-12-15 with the review changes of §7; L1 steps and L1-grid both failed, stopped)

**Goal (developer, 2026-12-15):** a generator that makes high-quality levels on its own, learned from the rated
levels, with no language model at generation time. It must handle speed changes, traps, every game mode (cube, ship,
ball, UFO, wave, robot, spider) and a chosen difficulty.

**Starting point:** the design-first generator (D-025, CREATIVE_PLAN §10) already runs without Claude; it is Python
plus the simulator. But its patterns are hand-written rules. This plan replaces the rules with what the rated levels
do, learned by a model, and keeps the parts that make a level fair.

## 1. What failed last time, and what that teaches

Run R (M5_REDESIGN §18, 2026-11-29) trained a 6.6 M-weight transformer on raw geometry: every rectangle and object
written as exact positions, 20 M tokens from 16,546 rated levels. Every sample was well-formed, but only **11.5%** were
beatable inside `sm` and needed a press (bar 30%). Samples were twice as busy as real sections. **The model trained on
half the levels did as well as the one trained on all of them**, so more data of that kind was not the missing piece.

The lesson: a model that writes raw block positions has to learn jump physics from scratch, and does not. It cannot
tell a fair gap from an unfair one by a few units. So in this plan:

1. **The model never writes positions.** It writes the player's steps in a design language (§4): "3 columns on,
   jump, land 1 row higher on a one-tile platform, spikes in the pit", "pink orb", "2x speed portal". A builder turns
   them into blocks.
2. **The builder and the simulator guarantee fairness.** Each phrase the model proposes is built and checked
   (`design.check`); failures are dropped and the best passing candidate is kept (§7.4). A level is never worse than "playable in the simulator",
   whatever the model does. The model's quality decides how good it looks and feels.
3. **The rule-based design generator is the baseline to beat.** If the learned model is not better than d0 in the
   developer's eyes, it has not earned its place.

## 2. What the data holds `[VERIFIED 2026-12-15 data/sections/s1, 45,647 rated levels]`

| | Count |
|---|---:|
| Levels by difficulty | auto 768, easy 778, normal 2,132, hard 12,147, harder 14,020, insane 6,541, demon 9,261 |
| Eligible sections by mode | cube 396,652; ship 130,551; ball 90,927; UFO 87,899; robot 44,623; spider 34,264; wave 29,954; swing 2,370 |
| Levels with a speed change | 40,275 (88%) |
| Levels with 5 or more modes | 33,021 (72%) |
| Sections left out for a moving object near the player | 679,147 (never used so far; how many are traps is not known, see §7.5) |

- Every mode and every speed has tens of thousands of sections. **Easy and normal are scarce** (2,910 levels): a
  model learns them from fewer examples, or learns "hard" and is held to easier limits.
- Sections with moving objects are the largest unused part of the data; some of them hold traps. The simulator models move, toggle, spawn and stop triggers
  `[REPORTED gd-levelgen README; CLAUDE.md]`; rotate, follow, scale and keyframe triggers it does not.

## 3. Design

```text
song ──> music features per beat (sonora) ──┐
difficulty, modes allowed, length ──────────┤
                                            v
     [A] level planner (learned): which mode and speed when, where the quiet and the busy parts go
                                            v
     [B] phrase model (learned): the next phrase in the design language, given mode, speed,
         difficulty, the music under it and the phrases so far
                                            v
     [C] builder (code): phrase -> blocks, spikes, orbs, pads, portals, triggers, on the clean grid
                                            v
     [D] simulator check (code): fair at the chosen difficulty? no -> back to [B], sample again
                                            v
                                     .gdlvl + report
```

- **[A] Level planner.** Learned from the order of sections in the 45,647 levels: mode and speed sequences, how long
  each part lasts, how they line up with the song's sections and loudness. Small model; the music link is weak in real
  levels (RESEARCH §2.16), so music enters as "loud / quiet / drop here", not as exact timing.
- **[B] Step model.** A small transformer (a few million weights) over step tokens (§4). Conditions: mode, speed,
  mini, gravity, difficulty band, and three music proxies that exist both in the training levels and in a song
  (§7.3), plus position in the level. Trained on Kaggle's GPU; at generation it runs on the CPU in plain numpy (no torch on the dev
  PC: Smart App Control). Each phrase is tens of tokens, not thousands, so sampling is fast.
- **[C] Builder.** Extends `design/cube.py` and `design/ship.py` to every mode. Each phrase kind has a few parameters
  (count, spacing, rise, width, gap, hazard placement) the model chooses. Speed changes the spacing of everything
  (a jump at 2x covers more ground).
- **[D] Check and choice.** For each slot the model samples 6-8 candidate phrases; each is built and checked; the
  passing one with the best variety and music fit is kept, not the first that passes (§7.4). `design.check` per phrase, the validator on the whole level, at the difficulty's own limits. Today
  only `easy` and `sm` exist; limits for hard, harder and insane come from what rated levels of that band actually ask
  (the press-by-press labels of step B1 already give tap windows per band).

## 4. The design language: steps along the player's path

**Compositional, not a list of templates** (review point 2, §7.2). A section is written as the steps the player makes
along their path, each a handful of tokens on the clean grid, all relative to where the player is:

```text
prefix:  MODE:<cube|ship|...>  SPEED:<0.5x|1x|2x|3x|4x>  BAND:<auto..demon>  MINI:<0|1>  GRAV:<up|down>
         INT:<1-5>  CAD:<sparse|steady|busy|burst>  TR:<steady|build|drop|break>          (music proxies, §7.3)
step:    DX:<columns since the last step>  ACT:<jump|fall|orb_<colour>|pad_<colour>|portal_<kind>>
         DY:<-5..+5|air>  SURF:<ground|tile1|deck2|deck3|deck4|slab|pillar|terrace|none>
         HAZ:<none|spike1|spike2|spike3|pit|pit_spikes>  FRAME:<open|ceil_low|ceil_mid|hang>
         [TRAP:<kind>]                                                               (L6 only)
```

- No absolute positions anywhere (run R wrote them); a shape reads the same at any height.
- A section is tens of steps, so about 50-150 tokens, against a median of 116 and a tail past 584 in run R. Patterns
  (the same step three times with one thing changing) are sequences the model learns; nothing forces them.
- Only what the player meets is described: solids, hazards, orbs and pads near the replayed path. Scenery and block
  art (42% of a rated section's rectangles are out of reach of the path, CLAUDE.md) are left out on purpose.
- The builder turns steps back into blocks: the floor the player runs on, the gap or pit under a jump, the surface
  they land on, spikes where the step says, a ceiling or hanging spikes above, orbs and pads where the press is.

**Fidelity check before any training:** rated sections written as steps and rebuilt by the builder must play like the
originals. If the language cannot describe real levels, a model trained on it cannot produce them.

**As built for cube in L1** (`gdmaker/learned/steplang.py`; the sketch above was the starting point). Twelve tokens a
step; heights in half blocks, because rated floors sit on the half-block grid:

```text
prefix:  MODE SPEED BAND MINI GRAV  E:<entry height>  ES:<entry surface>  [INT CAD TR: music proxies, not yet filled]
step:    DX:<columns since the last step>  ACT:<jump|fall|orb_<colour>|pad_<colour>>
         LAND:<half blocks to where the player next stands, or air>  LDX:<columns to the landing column, or -1>
         SURF:<ground|solid|deck|slab|thick|none>  PIT:<0|1>  HAZ:<0-4 hazards under the jump>
         CEIL:<0-5 rows of headroom, or none>  HANG:<0|1>
         THR:<none|spike|wall>  TDX:<columns to it>  TH:<its height>       (what the press saves the player from)
```

What L1 showed the language needs, in the order the fixes were found (§8): the **threat** of a press (replay the
section without that press and see what kills the player: a press only exists because something kills without it),
the **landing column** (without it pillar courses came back as wide platforms), and **deadly gaps** (spikes under every
gap, on a deck under a high gap: a pit 20 blocks up with spikes on the ground kills nobody).

## 5. Steps and decision points

Each bar is fixed here, before the step runs. A failed bar means stop and report, as in M5.

| Step | What | Where | Bar to pass |
|---|---|---|---|
| L1 | Write rated cube and ship sections as steps, all speeds and bands; build them back | dev PC, no GPU | cube: ≥ 70% of played sections, rebuilt from their steps, stay beatable with the same press count (±1) and the same orbs and pads; ship: ≥ 70% of sections rebuilt stay flyable; the developer looks at 12 random rebuilt sections next to the originals |
| L2 | Train the step model, cube and ship, all difficulties | Kaggle GPU, ≤ 2 h (ask first) | on 200 held-out prompts, ≥ 60% of first-sampled phrases pass `design.check`; whole levels always end playable after resampling; if the passing samples lean plain, one round of fine-tuning on simulator-checked rich samples (≤ 30 min GPU, ask first) |
| L3 | Generate three songs; blind comparison with the rule-based d0 | dev PC | the developer prefers the learned levels on at least 2 of 3 songs without knowing which is which |
| L4 | Level planner, speed portals, difficulty limits for hard to insane | dev PC + Kaggle | levels at four chosen difficulties; tap windows match the band's rated levels (median within 20%); one in-game playtest per band |
| L5 | Every other mode (ball, UFO, wave, robot, spider) | same as L1-L2 per mode | L1's fidelity bar per mode, then an in-game playtest |
| L6 | Traps | same | each trap kind checked in the game first (the simulator's move triggers have not been compared with the game); then the L1 bar |

L1 is the step that decides whether the approach can work, and it needs no GPU. L2 starts only after L1 passes and
the developer agrees to the GPU time.

## 6. Risks

- **Kaggle's GPU queue** held run R for 30 hours. If it does it again, Colab or a paid GPU are options; both are the
  developer's call.
- **Easy and normal are rare** in rated data. The model may only learn them weakly; the difficulty limits and the
  check still keep them fair.
- **Traps the simulator gets wrong** would be unfair in the game. Hence the in-game check per trap kind before use.
- **The weak music link** in real levels (RESEARCH §2.16): the model learns design from levels and loudness from the
  song, not exact timing; beats stay a guide (D-025).
- **The language may be too narrow,** and the model's levels then all look alike. L1's fidelity bar and the
  developer's look at rebuilt sections catch that before training.

## 7. Review of 2026-12-15 (an outside model's review, pasted by the developer) and what changed

1. **L1's bar.** "≤ 5% of blocks left over" would fail for the wrong reason: much of a rated section is scenery the
   player never touches. L1 now judges what matters to play: beatable, same presses (±1), same orbs and pads.
2. **Steps, not templates.** A model choosing among ten named patterns can only shuffle them. The language is now
   per step along the path (§4), so orb chains, gravity flips and pad launches compose freely.
3. **Music has to exist in training too.** The rated levels come without their audio (the 289-song pilot showed the
   level-song link is weak anyway, RESEARCH §2.16). The model is conditioned on three proxies computed the same way
   on both sides:
   - `INT` 1-5: in training, the section's activity (presses per second, hazards per second, speed) ranked within its
     own level; at generation, loudness ranked within the song.
   - `CAD`: in training, the gaps between presses (sparse, steady, busy, burst; the B1 gap buckets); at
     generation, onset rate and tempo.
   - `TR`: in training, the change of speed or activity against the section before; at generation, sonora's drops
     and section changes.
   Beats stay a guide in the builder (D-025): where a phrase starts and how its repeats are spaced.
4. **Not the first survivor.** Rejecting failures until one passes favours safe, plain phrases. The generator samples
   6-8 candidates per slot and keeps the best passing one by variety and music fit; L2 may add one round of
   fine-tuning on simulator-checked samples that are both fair and rich.
5. **Moving objects are not all traps.** The review says most are scenery sliding in or platforms bobbing
   `[REPORTED review, not measured]`. L6 keeps only triggers that change the play (taking the trigger away changes
   survival or the presses), sorts them into kinds (falling block, rising spike, toggled bridge, sliding platform),
   gives the player time to react, and checks each kind in the game first.

The schema carries mode, speed, band, mini and gravity from the start, and L1 mines every speed and band, so L4 and L5
do not need a new schema.

## 8. L1 cube result (2026-12-15)

**Bar met on the sections the language covers.** `[VERIFIED 2026-12-15 scripts/learned_l1.py fidelity --per-part 60
--parts 30 --seed 7 -> runs/learned/l1_heldout_s7.json]`

- Sample: 1,800 played rated cube sections that need a press, 60 from each of 30 rated part files, every speed and
  band. Seed 7 was never used while the builder was being fixed: every fix was tried on a different sample (seed
  20261215, 480 sections, 129-131 encoded; 41% at the start, 66% after the last fix). So 75% is not a number the
  fixes were fitted to.
- **490 encoded, 369 rebuilt sections play the same: 75.3% (bar 70%).** Per speed 74-82% (0.5x 74%, 1x 75%, 2x 74%,
  3x 78%, 4x 81%); per band 65% (insane) to 85% (easy). Median 55 tokens a section (run R: 116).
- Failures: plays differently 60 (mostly an orb the rebuilt section lets the player skip), no landing 49 (the builder
  found no column for the landing the step asks for, mostly after pads), not beatable 9, dies before an orb 3.
- **"Same" means:** beatable, presses within one of the original (but at least one if it needed any), the same number
  of orbs and pads used. With one or two presses, ±1 is lenient (2 presses rebuilt with 1 counts as same).
- **The developer's look:** 12 sections picked at random from the held-out sample (seed 20261215) next to their
  originals, `runs/learned/l1_pictures/pair_01..12.png` (10 of the 12 count as same). Sections high above the ground
  are drawn lowered; the title says by how much. What to expect: the rebuild keeps the play (where you jump, land,
  use an orb), not the look; scenery, block art and wide spike beds under platforms are not in the language.

**Coverage is the open problem, not fidelity.** Only 27% of played cube sections can be written as steps at all
(490 of 1,800):

| Not encoded | Sections of 1,800 |
|---|---|
| Starts mini or upside down | 651 |
| Stored presses die on replay (a fault of the stored presses, CLAUDE.md) | 259 |
| Gravity flips (blue orbs and pads) | 169 |
| Height change over six blocks in one step | 104 |
| Size, dual, mirror or upside-down portal inside | 91 |
| Dash and spider orbs | 34 |
| Step longer than 40 columns | 2 |

At this share the whole rated set gives roughly 28,000 cube sections as step sequences `[ASSUMPTION: 27% of the
~104,000 played cube sections; to be counted by the export]`. Mini (14% of the sample) needs only the builder and the
player to run mini; upside-down sections (16%) could be mirrored. Both would widen what the model can make (the
developer asked for gravity and size changes), and both are cheaper than any training.

**Developer's look (2026-12-15): failed.** The developer's verdict on the 12 pairs, in our words: the rebuilds are a
watered-down version of the originals, stripped of what makes the stretch fun. That fails the third part of the L1
bar, so L1 stops here and nothing further starts without the developer's choice.

What the rebuilds lose, measured on 120 held-out sections that count as "same" `[VERIFIED 2026-12-15 scratch script
l1_loss.py over runs/learned/l1_heldout_s7.json; "near" = within 2.5 blocks of the replayed path]`:

| Near the player's path | Rated (mean, median) | Rebuilt (mean, median) | Rebuilt has fewer in |
|---|---|---|---|
| Hazards | 11.6, 6 | 7.2, 5.5 | 62 of 120 |
| Hanging hazards | 1.6, 0 | 0.5, 0 | 27 of 120 |
| Solid pieces (merged rectangles) | 20.6, 10.5 | 6.7, 6 | 75 of 120 |
| Tightest comfortable tap | median 181 ms | median 158 ms | looser in 50 of 120 |

So the rebuilds are not easier (their tightest taps are, if anything, tighter); they are **thinner**: about a third of
the solid structure and three fifths of the hazards around the path, and a third of the hanging spikes. The
language describes only what forces a press; what the player sees, reads and passes close to (spike rows framing a
corridor, hanging spikes along a ceiling, the sculpted shapes around a jump, repeated motifs) is not in it.

**Lesson for any bar:** "same presses, orbs and pads" was the wrong fidelity measure: the minimal section that forces
those presses passes it by construction. A fidelity bar has to measure the stretch's content around the path too
(hazards, solids, hanging hazards near the path within a set share of the original), or a picture review first.


## 9. L1-grid: is a 2D grid around the player's path a faithful representation? (bars fixed 2026-12-15, before the run)

**Why.** After §8's rejection the developer passed on an outside review (Gemini) proposing a two-stage model: stage 1
writes the player's path and actions (the path part of the step language), stage 2 fills a 2D grid around that path
(solids, hazards, orbs, pads) with the path's own cells kept empty. Before any GPU time, the representation is tested
the way §8 was: rated sections written into it and drawn back must play and look like the originals.

**Checked before the run.** onnxruntime loads under Smart App Control `[VERIFIED 2026-11-22, SPEC.md]`. The review's
reading of November's failure is half right: the half-block grid lost thin outline blocks (cover ≥ 0.5) **and** moved
off-grid edges by up to 7.5 units (M5_REDESIGN §14); even exact rectangles rounded to 5 units kept only 80.2% of
press counts (§15, against 90.7% at 0.5 units). A 15-unit grid can therefore be expected to struggle with bar (a).

**The representation tested** (`gdmaker/learned/pathgrid.py`):
- the original's own path (the simulator's comfortable run), and a window of ±5 blocks above and below it per column;
  everything outside the window is dropped;
- solids as cells of the grid inside the window, then merged into rectangles to draw; three variants: 15-unit cells
  with "solid if more than 5% covered" (the review's proposal), 15-unit cells with edges rounded to the grid and thin
  pieces kept one cell thick ("snap"), and 7.5-unit cells with snapped edges (for comparison only);
- hazards, orbs, pads and portals as pins: their object ID, rotation in quarter turns, flips and a size class (scale
  rounded to 0.5, 0.75, 1, 1.25, 1.5, 2), at the grid point nearest to their position less the ID's usual offset
  inside a cell (taken from rated sections outside the sample).

**Sample:** the 1,800 held-out sections of §8 (seed 7, all of them: mini and upside-down sections included, since the
grid does not care), and the same 12 sections as the §8 pictures.

**Bars (per variant; the 15-unit cover variant is the proposal, the others are information):**
- (a) ≥ 80% of the sections the simulator plays in their original form are beatable after redrawing with the same
  required presses (±1, at least one if the original needs one) and the same orbs and pads used;
- (b) near the original path (within 2.5 blocks), the redrawn section keeps ≥ 80% of the original's solid area and
  ≥ 80% of its hazards;
- (c) the developer looks at the same 12 pairs and finds that they keep what makes each stretch what it is.

A failed bar means stop and report; no training starts on this representation without all three.

### L1-grid result (2026-12-15): bar (b) met, **bar (a) failed in every variant**; stopped

`[VERIFIED 2026-12-15 scripts/learned_l1_grid.py run -> runs/learned/l1_grid.json, 71 min with 4 workers]` 1,800
held-out sections; 1,799 played in their original form and judged (1,066 normal, 446 mini, 287 upside down: the grid
handles all of them, against 27% for the steps).

| Variant | (a) plays the same (bar 80%) | Beatable | (b) solid kept near path | Solid added | (b) hazards kept |
|---|---|---|---|---|---|
| c15: 15-unit cells, > 5% covered (the proposal) | **59.3%** | 88.7% | 100% | +25% | 97.7% |
| s15: 15-unit cells, edges rounded | 62.8% | 91.5% | 97.1% | +15% | 97.7% |
| s7: 7.5-unit cells, edges rounded | 68.0% | 95.3% | 97.2% | +6% | 98.3% |

- Faster sections fare worse (s7: 0.5x 75%, 1x 72%, 2x 63%, 3x 58%, 4x 55%); mini and upside-down sections like the
  rest (68% and 65%).
- **The redrawn sections are easier, the same way in every variant:** among beatable ones, required presses fall
  from 3.1 to 2.6 per section and orbs used from 0.95 to 0.67; the tightest tap loosens from 137 to 150-154 ms
  (medians). The main failures are an orb the search no longer needs, then fewer presses.
- **Where it comes from** (diagnostic on every 6th judged section, 300 sections `[VERIFIED 2026-12-15
  runs/learned/l1_grid_diag.json]`): searching the original again gives the same result in 100% (the search is
  deterministic, so this is not noise); **the ±5-block window alone, with exact geometry, keeps only 82%**. What lies
  further than 5 blocks from the path shapes play: it closes the other routes (a cave's roof over an orb, a wall that
  forces the orb). The grid's rounding costs a further 14 (7.5 units) to 23 points (15 units).
- **Pins need a big vocabulary:** object ID x turn x flips x size gives 2,021 classes, 1,842 of them to cover 99% of
  pins; a model would have to factor them.
- The 12 pairs (`runs/learned/l1_grid_pictures/`, rated / c15 / s7), checked by the agent on pairs 5, 7 and 9: nothing
  is thinned out as in §8 (pair 5's cave, orbs and spike rows are all there; pair 9 is identical in both), but c15
  coarsens thin work into slabs (pair 7: rows of small bricks become solid columns and floors; c15 not beatable, s7 the
  same). The developer's look (bar c) is still open.
- The review's reading of November's failure did not hold: with thin blocks kept (c15 keeps 100% of solid area),
  the 15-unit grid is still far from the bar.

A failed bar means stop and report: no training on this representation. Open for the developer: whether to test the
grid once more without the window (full section height; 7.5 and 5 units), to accept the easier redrawn sections as
training targets, or to leave the learned route.

## 10. Canonical s7 grid, cube and ship (TASK-002, 2026-12-15)

**Decision taken by the orchestrating reviewer (Gemini, TASK-001 review), not by the developer:** adopt the s7 grid
(7.5-unit cells, edges rounded, ±5-block window) as the stage-2 representation and judge it on its **own**
comfortable path instead of "plays like the original" (§9 bar (a), which s7 missed at 68.0%). This sets aside the
stop rule of §9; **the developer has not confirmed it, and no training starts without that confirmation.**

**Canonical pins** (`pathgrid.canonical_key`, `pathgrid.Vocab`; `scripts/learned_l1_grid.py vocab`):
- hazards: one type per hitbox (box width x height; the simulator ignores a hazard's skin and flips,
  gd-levelgen `sim/level.py make_phys_object`); saws: one type, variant = radius;
- orbs, pads, mode/gravity/size/speed/mirror/dual portals, teleports, slopes: one type per family, variant = the exact
  object, so none of them changes;
- a pin = (type, variant, quarter turns, flip x, flip y, size class), drawn with the commonest object of its
  (type, variant); offsets per (type, variant).
- `[VERIFIED 2026-12-15 runs/learned/pin_vocab_s7.json]` built from all 334,989 sections with objects in rated parts
  31-39 (no held-out sample uses them): **38 types cover 100% of 12,735,602 pins** (raw: 2,021 classes). Heads: type
  38, variant 72 (slopes; saws 21, portal modes 8), turns 4, flips 2 + 2, size 7. On the held-out pins below 99.77%
  are in the vocabulary (12 of 392 sections hold an object seen only there; such pins are kept exactly and counted,
  `oov`, so an exporter can leave those sections out).

**Check on held-out sections** `[VERIFIED 2026-12-15 scripts/learned_l1_grid.py canonical-check -> runs/learned/l1_grid_canonical.json, 667 s with 4 workers]`
(parts 1-30; cube: 300 of the §8 sample; ship: 100 sections that start at their own portal, flown from its height,
narrow search then a wider one; bars set by the task):

| | Cube (300 judged) | Ship (92 of 100 flown in their original form) |
|---|---|---|
| Beatable / flyable on its own path | **96.0%** (bar 90%) | **98.9%** (bar 85%) |
| Solid area kept near the path | 97.8% (+5.2% added; bar 95%) | 96.3% (+8.0% added; bar 90%) |
| Hazards kept near the path | 98.3% (bar 95%) | 95.8% (bar 90%) |
| Plays like the original (§9 bar (a), for information) | 67.7% | 91.3% (same orbs and pads) |

Difficulty of the 288 beatable cube sections, original vs redrawn on its own comfortable path: required presses
3.03 → 2.67; sections using an orb 50.3% → 43.4% (orbs used 0.93 → 0.72); median tightest tap 154 → 163 ms; 93.8%
still need a press. Cube by speed: 0.5x 94%, 1x 95%, 2x 98%, 3x 100%, 4x 91% (11); mini 95%, upside down 98%.

**Seen on the contact sheet** (`.agent-workflow/deliverables/TASK-002/canonical_s7_cube_ship.png`, 6 + 6): near the
path shapes, spikes, orbs and pads survive (cube 5, ship 3 and 6 near-identical); the window drops everything further
than 5 blocks from the path, which in some sections is a large part of what one sees (cube 4 loses most of its far
platforms; cube 6 a spike row high up; ship 4 a large block above). Whether that matters for the look is the
developer's call (§9 bar (c), still open). Thin ship framing (2 units) is drawn one cell thick (7.5 units).

## 11. Two-stage s7 model: tensors and weight contract (TASK-003, 2026-12-15; built locally, NOT trained)

**Status:** code, local smoke exports and CPU timing only. **No data has been uploaded and no GPU run has
started.** Both wait for the developer's explicit command in chat (CLAUDE.md: level-derived data on Kaggle; GPU time);
per Gemini's review r3, the developer asked to hold them until after a PC reset. **s7 with H = 40 rows (±5 blocks) is
adopted as the training representation** `[REPORTED Gemini review r3 of TASK-003, 2026-12-15: decided by Gemini under
the developer's delegation; not confirmed by the developer in Claude's chat]`; do not widen it to 48 rows. Files: `gdmaker/learned/contract_v2.py` (the schema everyone shares), `dataset_v2.py` +
`scripts/export_pathgrid_data.py` (examples), `kaggle/train_pathgrid_v1.py` (trainer), `infer_v2.py` (NumPy
inference), `assemble_v2.py` (layout + simulator), `tests/test_pathgrid_pipeline.py`.

**Conditions** (every example, indices; `contract_v2.COND_FIELDS`): mode (all 7 reserved; v1 = cube, ship), speed (5),
band (6), mini, upside down, INT 1-5, CAD (sparse/steady/busy/burst), TR (steady/build/drop/break), entry height of the
feet in blocks (0-16), length in steps // 16 (0-16). The proxies as built (`dataset_v2` docstring): INT = (required
presses + hazards near the path) per second, ranked within the level; CAD = median gap between press starts (B1
buckets); TR = activity against the level's previous section. The TR cut-offs are an `[ASSUMPTION]`.

**Stage 1** (path and actions), causal transformer, 3.28 M parameters (d 256, 4 layers, 4 heads, ff 1024, GELU tanh,
pre-norm, learned positions to 257). One step = 15 units of x (two s7 columns), up to 256 steps. Position 0 = sum of
the condition embeddings; position p >= 1 = step p-1 as dy + action + feet height after it; output p = step p:
- `dy`: change of the player's centre in 7.5-unit rows, -8..+8 (17 classes); each step aims at the true height, so a
  clamped step is caught up later (clamped: 0.22% of smoke steps);
- `act` (19 classes): none, press_start, press_hold, orb yellow/pink/blue/green/red/black/dash/other, pad
  yellow/pink/blue/red/other, grav_flip, size_flip, speed_change (orbs and pads come from the simulator's
  `activated` list; when several happen in one step, orbs > pads > portal events > press start > hold).

**Stage 2** (the grid), U-Net, 6.69 M parameters: widths 64/128/192/256 over 40x128 -> 20x64 -> 10x32 -> 5x16, one
residual block per level (GroupNorm 8, SiLU, FiLM from the conditions), self-attention (4 heads) over the 80
bottleneck tokens. A chunk is 40 rows x 128 columns of 7.5-unit cells; in each column, row 20 starts at the stage-1
centre height, so the rows are ±5 blocks around the path. Input channels (31, in this order): hitbox core (rows 19-20),
signed row (r-20)/20, under the ground, known, solid state one-hot (empty/solid/mask), pin-type embedding (16), action
embedding (8, on the hitbox rows). Heads per cell: solid (2), pin type (none + 38), and where there is a pin: variant
(up to 72, masked to the type's own), quarter turns (4), flip x, flip y, size class (7). Training: MaskGIT (cosine mask
ratio) with the first 0..32 columns given whole half the time; pin types weighted x4 against "none". Decoding: 8
steps, cosine schedule; hard rules at every step: no solid and no hazard/saw/slope on the hitbox core (orbs, pads,
portals allowed), nothing under the ground, variants only among their type's. Longer sections: chunks every 96
columns, each given the previous chunk's last 32 columns.

**Weight contract:** `kaggle/train_pathgrid_v1.STAGE1_WEIGHT_SPEC/STAGE2_WEIGHT_SPEC` (name -> shape, checked against
the PyTorch modules' `state_dict` before export) equal `infer_v2.stage1_spec/stage2_spec`, and the NumPy passes read
every weight (`tests/test_pathgrid_pipeline.py`). The trainer also writes `parity.npz` (fixed inputs and its own
outputs); `infer_v2.check_parity(folder)` must pass before any trained weights are used. Not yet run: there are no
trained weights.

**Measured locally** `[VERIFIED 2026-12-15]`:
- smoke export (`export_pathgrid_data.py --max-levels 200`, 142 s, 4 workers): 389 examples (295 cube, 94 ship) from 200
  levels; 103 creators, none on both sides; no ID, name or creator field written; 4 cube sections dropped for a pin
  outside the vocabulary, 24 levels for band "auto"; 90.8% of pathgrid's window solid cells fall inside the 40 path
  rows; hitbox core solid in 0.11% of its cells, hazard in 0.008%;
- round trip with no model (`pathgrid_roundtrip.py`: each example's own labels -> assemble -> simulator): cube 96.9%
  pass (87.1% with the same presses ±1), ship 97.9%;
- CPU (`pathgrid_cpu_bench.py`, random weights of the real sizes): stage 1, 128 steps 0.15 s; stage 2, one 40x128
  chunk with 8 steps 1.9 s (target 5 s); a two-chunk section 3.9 s; six candidates of a chunk at once 14.5 s.

**Pre-Kaggle hardening (TASK-004, 2026-12-15)** `[VERIFIED tests/test_pathgrid_pipeline.py]`:
- the trainer keeps the shards' packed arrays (`load_split`: one concatenated array per key, global offsets) and slices
  an example when a batch is built; no per-example copies;
- the learning rate warms up linearly, then decays by **wall-clock share** of each stage's minutes (cosine) to 5% of its
  base, never to zero (the old version assumed 4 steps a second and would have reached zero within minutes on a T4);
- on CUDA, float16 autocast with a GradScaler; `parity.npz` stays float32 on the CPU; the pin class weight is built once;
- decoding reads variant, turns, flips and size from **one more pass over the finished grid** when it holds a pin
  (the last loop pass still saw its last revealed cells as masked): steps + 1 forward passes, steps without pins;
- TR compares with section i-1 of the level even when i-1 was not exported (another mode, not played): then both
  sections' hazards per second (`dataset_v2.static_activity`); "steady" only for a first section. On 40 levels: steady
  10 of 38 (was 353 of 389, 91%, before), drop 18, break 7, build 3. The cut-offs stay an `[ASSUMPTION]`;
- `--cap-per-level N` picks N candidate sections evenly over the level (first and last kept);
- cube sections whose comfortable run needs no press are dropped (`--keep-zero-press-cube` keeps them). This removes
  about half of the played cube sections (35 of 61 candidates on 40 levels; 138 of 279 cube examples of the TASK-003
  smoke set had no press-start step).

**v1 training set (TASK-005, 2026-12-15)** `[VERIFIED export_summary.json]`: `export_pathgrid_data.py --modes cube ship
--max-levels-per-band 800 --cap-per-level 6 --zero-press-cube-keep-rate 0.15 --workers 4 --shard-size 2000 --out
data\learned\s7_v1` read all 39 rated parts in 35 min. Levels passed: 800 each of normal to demon and **603 easy (all
the rated easy levels the section dataset has)**; 4,603 levels gave **5,252 examples** (train 4,811, val 441; cube
3,757, ship 1,495), 1,224 creators, none on both sides, no ID, name or creator written, OOV 0. Bands: demon 1,289,
harder 993, hard 961, insane 836, normal 644, easy 529; speeds 0.5x 1,343, 1x 2,151, 2x 847, 3x 695, 4x 216; TR
steady 1,596 (30%), drop 2,086, break 1,037, build 533. Size: 1.4 MB compressed, 203 MB packed in memory
(`load_split`); 379k steps, 758k columns, ~8,900 chunks of 128. Dropped: 2,970 no-press cube sections (518 kept by
the 15% rule), 1,377 over the per-level cap, 305 not played, 131 OOV. **That is a small set for 10 M parameters**
(on average 1.1 examples a level). New options: `--zero-press-cube-keep-rate` (share kept, chosen by a hash of level
and section: the same sections every run and worker; `--keep-zero-press-cube` = 1.0) and `--max-levels-per-band N`
(read from each line's `band` before parsing; other bands, such as "auto", are skipped; stops when every band is full).
Quiet-PC CPU timing (after the reboot): stage 1 128 steps 0.11 s, one 40x128 chunk with 8 steps and the final pass
**1.56 s**.

**Known gaps:** the hitbox core is 2 rows for every size and
mode; act pins are conditioning only (stage 2 is not forced to put an orb where stage 1 pressed one: the simulator
check catches a mismatch).

## 12. First training runs on Kaggle: pilot and pin16 (2026-12-18, run by another agent)

Record and commands: `docs/ASTRA_RUN.md`. The developer approved the private upload of `s7_v1`, CPU checks and at
most two free GPU-hours that day `[REPORTED docs/ASTRA_RUN.md]`.

- **Gate passed** `[VERIFIED 2026-12-18, check_parity re-run locally]`: the CPU smoke kernel and both trained
  checkpoints match the NumPy inference (largest difference 4.8e-6 against 2e-3). The trainer-to-`infer_v2` weight
  contract holds on real weights.
- **Pilot** (`runs/astra/trained`, 5 min stage 1 + 14 min stage 2 on a T4, v1 data): path validation loss 0.724,
  82.99% height-change accuracy; grid validation loss 1.154, 98.23% solid accuracy, **2.27% of pins with the right
  type** `[REPORTED metrics]`.
- **pin16** (`runs/astra/trained16`, pin loss weight 4 -> 16): on the same 64 validation sections and masks, typed
  objects recovered: pilot 10 of 575 (precision 20%, recall 1.7%, F1 3.2%), pin16 79 of 575 (precision 14%, recall
  13.7%, F1 14.0%; 473 false placements); solid IoU 85% for both `[REPORTED scripts/astra_validate.py]`.
- **What that means:** the path model and the solid mask learn; the model does not yet place hazards, orbs and pads.
  Empty cells dominate the grid. This is masked recovery with the true path given, not free generation: **no
  generated section from these weights has been judged yet** beyond the pace cues used in the "Hybrid" level
  (CREATIVE_PLAN §11), where the model draws nothing.
- **Not tried:** the larger export (20-30k examples) both reviewers recommended before spending GPU time; training
  resampling (`coverage_power`, added to the trainer, off in both runs); the low-band export with smoothed intensity
  labels (`data/learned/astra_low_cpp`, an experiment that overlaps v1's levels and must not be joined with it).
- **New in the code:** `learned/music_v2.py` (a song plan to s7 conditions and bounded section requests),
  `assemble_v2._score` prefers the candidate whose press count fits the requested cadence and intensity (a rest
  may have zero presses), trainer metric `typed_pin_precision`, exporter options `--bands`, `--smooth-intensity`,
  `--reserve-test`.

### Free generation from both checkpoints (TASK-006, 2026-12-18)

`[VERIFIED 2026-12-18 scripts/s7_sample_eval.py, local CPU, seed 20261218; numbers in
.agent-workflow/deliverables/TASK-006/s7_eval_summary.json and s7_eval_summary_topp1.json]` The first judgement of
sections the models draw themselves: stage-1 path, stage-2 grid, `assemble`, played by the simulator. Cube (80 steps
from the ground) and ship (64 steps) x easy, hard, insane, demon x 1x, 2x, 3x, 4 candidates a condition = 96
candidates a checkpoint; the same random seed per condition for both. Two arms: the sampler as `assemble_v2.generate`
uses it today (`top_p` 0.95), and stage 1 without the nucleus cut (`top_p` 1.0).

| | pilot, default | pin16, default | pilot, stage-1 top_p 1.0 | pin16, stage-1 top_p 1.0 |
|---|---|---|---|---|
| candidates that pass (all 96) | 92.7% | 87.5% | 70.8% | 69.8% |
| conditions with a passing candidate (best of 4) | 24 of 24 | 24 of 24 | 24 of 24 | 23 of 24 |
| cube: pass | 91.7% | 87.5% | 45.8% | 54.2% |
| cube: pass **with a required press** (active) | 10.4% | 16.7% | 27.1% | 39.6% |
| cube: conditions with an active pass (of 12) | 4 | 6 | 9 | 11 |
| cube: flat path or no press | 85.4% | 83.3% | 25.0% | 16.7% |
| ship: pass (all of them "active" by the task's rule) | 93.8% | 87.5% | 95.8% | 85.4% |

- **The default pass rate is the pass rate of empty sections.** With `top_p` 0.95, 82% of 600 sampled cube paths
  a checkpoint have no press (54% at 1x, about 95% at 2x and 3x), against 12-24% in the training sections of those
  speeds. The path model has not collapsed: without the cut it gives 21% press-free paths and 0.81 presses a second
  (training sections: 0.59-0.90 by speed). A press start is rare at any single step, so the nucleus cut removes it.
  **Any use of stage 1 should sample with `top_p` 1.0**; the default in `infer_v2.Stage1.sample` and
  `assemble_v2.generate` was not changed in this task (it is 1.0 since TASK-007, §13).
- **Stage 2 does not build terrain.** Solid cells a second in active passing cube sections (top_p 1.0): pilot 26,
  pin16 9; training sections 128-221. In ship sections: pilot 57, pin16 8; training 204-453. No candidate has a floor,
  a platform run or a ship corridor; solids come as scattered fragments. The 85% solid IoU of the masked check was
  earned with most cells given.
- **Hazards are clutter, and pin16 has far more of it.** Active passing cube sections (top_p 1.0): pilot 3.1
  hazards a second (training 2.9-9.5), pin16 26.8, most of it overlapping spikes heaped on the ground and in mid-air
  (one failed pin16 candidate holds 519). pin16's tightest tap is under 70 ms in 10 of its 19 active cube passes (pilot: 3 of 13),
  so most are outside band `sm`. pin16's higher active rate is bought with clutter, not with design.
- **Every failure but two is a hazard failure:** of 76 failed candidates over both arms, 74 pass once hazards and
  saws are removed and 2 (pilot) fail on solids alone. Failed pin16 candidates have 11-18 hazards within 2 blocks
  before and 4 after the place the search stops; pilot 4-5.
- **Orbs, pads and portals are not tied to the path.** Cube, top_p 1.0, 48 candidates: stage 1 asked for 27 (pilot)
  and 30 (pin16) orb or pad events; stage 2 drew 51 and 272 orbs and pads; the passing candidates' paths used 4 and
  30. pin16 puts mode, gravity or speed portals into 36 of 48 cube sections.
- **Difficulty:** without the cut, stage 1's press rate follows the band asked (cube, 150 paths a band: easy 0.70,
  hard 0.77, insane 0.83, demon 0.95 presses a second for pilot; training 0.70, 0.83, 0.79, 0.86). Stage 2's hazard
  density does not follow it in any arm beyond what 12 candidates a band can show (cube, pilot, top_p 1.0: 3.5, 6.0,
  5.6, 4.4 a second; training 2.9, 5.6, 7.7, 9.5). CAD is nearly ignored: training sections labelled steady or busy
  are press-free in 1-2% of cases, the paths asked for them in 21%.
- **Ship numbers say little.** A ship must press to stay in the air, and the task's "active" rule (a hazard or two
  solids) is met by a row of spikes on the ground under it. No generated ship section has a corridor; do not read
  94% as ship gameplay.
- **Pictures** (same folder): `s7_cube_samples.png`, `s7_ship_samples.png` (a real validation section, then the best
  candidate of each checkpoint, per band at 1x and 2x), `..._topp1.png` for the second arm, `s7_failures*.png`. Next
  to the real sections the generated ones are spike heaps on bare ground.
- **Limits of this check:** 4 candidates a condition, so per-band figures rest on 12 candidates; "pass" is alive
  at the end, not on stage 1's route (press counts of stage 1 and the simulator agree in 13 of 22 passing pilot cube
  candidates at top_p 1.0); `assemble_v2.verify` accepts object classes nobody checked in the game.
- **What it means for the plan:** the weak part is stage 2 (terrain and typed objects), as the masked check said;
  the path model is usable once sampled without the cut. A pin loss weight alone trades missing objects for clutter.
  Nothing here supports letting these weights draw level geometry; the design generator stays the baseline.

## 13. Sampling faults, decode v2 and the next training objective (TASK-007, 2026-12-18; local CPU only)

Nothing was uploaded and nothing was trained: both checkpoints of §12 were sampled again with a corrected sampler.
Files: `.agent-workflow/deliverables/TASK-007/` (`s7_eval_summary_decode_v2.json`, `s7_eval_summary_legacy.json`,
the picture sheets of both, `cpu_bench_v2.json`).

### What was wrong with the sampling, and what was not

1. **Stage 1, `top_p` 0.95** (§12): now 1.0 by default in `infer_v2.Stage1.sample` and `assemble_v2.generate`.
2. **Stage 2 revealed the cells it was surest of first, and those are the empty ones.** `[VERIFIED 2026-12-18,
   tests/test_pathgrid_pipeline.py and a constant-probability model]` With a model that says "solid with probability
   0.2" for every cell, the old decoder ends with 5.0% solid cells, because each pass keeps the cells that drew
   "empty" (confidence 0.8) and draws the others again; at 0.1 it ends with 2.1%, at 0.4 with 22%. The trained
   models themselves are calibrated: with everything masked the pilot's mean solid probability is 11.7% in cube
   chunks (true share 9.3%) and 11.6% in ship chunks (14.9%); pin16's 8.0% and 10.2%
   `[VERIFIED 2026-12-18, 30 cube + 30 ship validation chunks]`. The terrain was lost in the decoder, not in the
   weights.
3. **A pin loss weight is a bias at sampling time.** A class weight of w in the cross-entropy multiplies the odds
   of every pin type against "none" by w. Half of the cells masked, expected pins against true pins at the masked
   cells: pilot (w = 4) 659 against 180 in cube chunks and 1,193 against 465 in ship chunks; with log 4 subtracted
   from the pin logits 182 against 180 and 353 against 465; pin16 with log 16 subtracted 207 against 180 and 373
   against 465 `[VERIFIED 2026-12-18, same 60 chunks]`. pin16's spike heaps were this bias, drawn out by sampling.
4. **Not usable on these weights: "terrain first, pins afterwards".** The review proposed to hide every pin while
   the terrain is drawn and to place pins on the finished terrain. Neither state occurs in v1 training (solid and
   pin are always hidden in the same cells, and no loss is taken at known cells). Measured on the pilot
   `[VERIFIED 2026-12-18, same chunks]`: with every solid given and every pin hidden it expects 11,054 pins where
   335 are true (3,116 after the weight correction; ship 11,812 against 912) and recovers 0.0-0.3% of them by
   type; with every pin hidden and half of the solids given, solid accuracy falls from 98.4% to 96.6% and the false
   solid mass rises from 936 to 3,361 cells (ship 854 to 2,335). In free generation that order floods the grid
   (probe: 278 solid cells a second in cube sections and 812 in ship sections; real 155 and 270). The decoder can
   do it (`pins="after"`), and does so on its own only for weights trained for it (below).

### Decode v2 (`infer_v2.Stage2.decode_chunk(mode="v2")`, the default; `mode="legacy"` is the old one, unchanged)

- **Terrain:** the free cells are revealed in a random order (cosine schedule over `steps`); each revealed cell
  is drawn from the model's own probability at temperature 1, so the share of solid cells is what the model
  predicts. `patch` > 1 reveals square patches with one random number a patch.
- **Pins:** for weights trained with one shared mask (`pins="joint"`, what `"auto"` picks for both checkpoints) a
  cell's pin is drawn in the same pass as its solid, the state the weights know. The loss weight and, for a focal
  loss, its exponent are taken out of the pin logits first (`pin_prior="auto"` reads them from `model_config.json`
  `training`, else from `metrics.json`); `pin_min_p` can blank cells where a pin is unlikely.
- **Rules:** hitbox rows and ground as before; `portal_mode` never drawn (a mode portal inside a cube or ship
  section changes the mode the section was asked for); non-maximum suppression: of the hazards and saws within
  `nms_r` = 3 cells of each other only the likeliest stays, and of pins of one other type within 1 cell; pins of
  the left context always stay.
- **Polish:** `polish_steps` = 2 passes that hide specks, pinholes and half of the edge cells again and take the
  model's likelier answer with all the rest known.
- **Details:** variant, turn, flips and size from one more pass over the finished grid (as before).
- **Defaults were chosen on the pilot against the real sections' numbers**, 6 conditions x 4 paths, no simulator
  `[VERIFIED 2026-12-18]`: share of solid cells among the free cells, cube / ship (real 9.9% / 12.9%): cell by cell
  8.0% / 13.7%; patches of 2: 5.5% / 12.5%; 16 steps instead of 8: 7.3% / 12.4%. Without the polish 14% of the
  solid cells are specks (real 2%), with it 2-3%. In the first round (2 paths a condition) annealing the
  temperature from 0.9 to 0.25, as the task suggested, drew 31 solid cells a second in cube sections where
  temperature 1 drew 50 (a sharpened distribution is the same bias towards "empty"; on the constant-probability
  model above it ends with 5.7%), and a pin temperature of 0.7 left 0.4 hazards a second where 1.0 leaves 2.9-3.2
  (real 5.0). So the defaults are `patch` 1, temperatures 1.0, `pin_temp` 1.0; the task's values stay available
  as options.
- **Cost:** 8 reveal passes + 2 polish passes + 1 detail pass = 11 forward
  passes a chunk (old decoder 9; `pins="after"` 14).
  `[VERIFIED 2026-12-18 scripts/pathgrid_cpu_bench.py --repeats 5 --weights runs/astra/trained, cpu_bench_v2.json]`
  On the pilot's weights, one 40 x 128 chunk: v2 1.909 s, the old decoder
  1.569 s, `pins="after"` 2.358 s (target: under 5 s),
  with a forward pass at 0.167 s. The game was running on the PC; two earlier timings the
  same evening, with memory nearly full, had a forward pass at 0.47-0.58 s and v2 between 2.8 and 6.0 s a chunk.
  The figure that does not move with the load is the chunk's time in forward passes of the same minute: v2
  11.73, old 9.58.

### Before and after (same 24 conditions x 4 candidates, same seeds, stage-1 `top_p` 1.0 in both)

`[VERIFIED 2026-12-18 scripts/s7_sample_eval.py --tag decode_v2, and --decode-mode legacy --tag legacy run right
after it on the same loaded PC]` The old-decoder run gave the same 96 layouts, verdicts and press counts per
checkpoint as TASK-006's second arm, so the PC's load did not move a verdict and "old decoder" below is §12's
`top_p` 1.0 column with the new measures added.

| | pilot, old decoder | pilot, **v2** | pin16, old decoder | pin16, **v2** | real sections |
|---|---|---|---|---|---|
| all 96: candidates that pass | 70.8% | 69.8% | 69.8% | 74.0% |  |
| all 96: pass with real play (TASK-006's rule) | 61.5% | 63.5% | 62.5% | 66.7% |  |
| cube: pass | 45.8% | 50.0% | 54.2% | 52.1% |  |
| cube: pass **with a required press** (active) | 27.1% | 37.5% | 39.6% | 37.5% |  |
| cube: conditions with an active pass (of 12) | 9 | 10 | 11 | 9 |  |
| cube: flat path or no press | 25.0% | 16.7% | 16.7% | 16.7% |  |
| cube: active passes with a tap under 70 ms | 3 | 4 | 10 | 6 |  |
| cube: solid cells a second, every candidate | 21 | 128 | 9 | 61 | 128-221 by band |
| cube: solid share of the free cells | 1.4% | 8.2% | 0.7% | 4.0% | 9.1-11.3% |
| cube: hazards a second, every candidate | 4.9 | 5.1 | 26.1 | 6.2 | 2.9-9.5 |
| cube: solid cells that are specks | 11.9% | 2.9% | 21.4% | 4.0% | 1.6-2.7% |
| cube: failures by cause | 24 hazards, 2 solids | 15 hazards, 9 solids | 22 hazards | 20 hazards, 2 solids, 1 other objects |  |
| ship: pass | 95.8% | 89.6% | 85.4% | 95.8% |  |
| ship: **corridor rate** (task's measure) | 14.6% | 93.8% | 0.0% | 64.6% | 57-79% by band, 72% overall |
| ship: corridor and pass | 14.6% | 83.3% | 0.0% | 60.4% |  |
| ship: framed rate (solid above and below) | 0.0% | 14.6% | 0.0% | 0.0% | 16-44%, 37% overall |
| ship: solid cells a second, every candidate | 55 | 278 | 9 | 121 | 204-453 |
| ship: solid share of the free cells | 2.6% | 14.1% | 0.5% | 6.4% | 8.5-14.7% |
| ship: hazards a second, every candidate | 7.8 | 10.7 | 28.7 | 11.0 | 9.7-32.9 |

- **The terrain is there in amount, not in shape.** The pilot now draws 128
  solid cells a second in cube sections (21 before; real 128-221) and
  278 in ship sections (55;
  real 204-453), in pieces of block size (specks 2.9% of the cells, before
  11.9%). On the sheets these pieces are ragged lumps, mostly hanging in the
  air: there is still no floor the cube runs on, no platform run and no clean corridor. The amount was a sampling
  fault; the shape is the model.
- **The task's ship measure is easy to meet.** A solid within 4 blocks of the path in 30% of the columns holds
  for 93.8% of the pilot's ship candidates, more than for real ship sections
  (72%), because lumps anywhere near the path count. The stricter measure (a solid above and below the path in
  30% of the columns) gives 14.6% for the pilot and
  0.0% for pin16 against 37% for real ship sections. Read the framed rate.
- **Hazards are no longer heaps.** pin16 drew up to 519 hazards in one cube candidate
  with the old decoder and at most 39 now; its rate fell from
  26.1 to 6.2 a second (real
  2.9-9.5), and the two checkpoints now sit close together (cube 5.1 and 6.2, ship 10.7 and 11.0 a second), as
  the weight correction says they should. Hazards are still placed without regard to the terrain (spikes in
  mid-air): the weights are the same ones that recover 3% and 14% of masked objects by type (§12).
- **Active cube passes rose for the pilot** (27.1% to
  37.5%; 13 to 18 of 48) and
  **fell slightly for pin16** (39.6% to 37.5%),
  whose earlier rate was bought with clutter (§12): its active passes with a tap under 70 ms went from
  10 to 6. With 48 cube candidates a checkpoint, a difference of five
  candidates is within what chance gives.
- **Solids now cause failures:** 9 of the pilot's 24
  failed cube candidates fail on the terrain alone (2 of
  26 before): lumps in the way of the path. The pilot's ship pass rate fell from 95.8% to 89.6% for the same
  reason and for more hazards near the path.
- **Orbs and pads are still unrelated to the path:** pilot, cube: stage 1 asked for 27
  events, stage 2 drew 71, the passing candidates used 5.
- **pin16 draws half the terrain of the pilot** under the same decoder (cube
  61 against 128 solid
  cells a second): its cold-start solid probability is lower too (8.0% against 11.7%). The pilot is the better of
  the two for terrain.
- **What it means:** the two sampling faults explain the missing terrain mass and the spike heaps of §12, and they
  are fixed without training. They do not explain the missing design. These weights still must not draw level
  geometry; the design generator stays the baseline.
- **Limits:** as in §12 (4 candidates a condition, "pass" is not stage 1's route, unchecked object classes);
  the decoder's settings were chosen on the pilot with the same real-section numbers this table reports, on other
  seeds and without the simulator; `--path-samples 0` was used, stage 1 alone is unchanged from §12.

### The training objective for the next run (in `kaggle/train_pathgrid_v1.py`; NOT uploaded, NOT run)

- **Three ways to mask a chunk**, `CFG["s2_mask_modes"]` = joint 0.2, terrain 0.4, pins 0.4: "joint" is the v1
  recipe; "terrain" hides every free pin and a share of the solids (what the decoder sees while it draws terrain
  first); "pins" gives every solid and hides a share of the pins (what it sees while it places pins on finished
  terrain). The task named two modes (joint and pins, half each); "terrain" was added because drawing the terrain
  with all pins hidden is a state of its own, and item 4 above shows what an unseen state costs. The solid loss is
  taken where the solid was hidden, the pin and detail losses where the pin was hidden. `{"joint": 1.0}`
  reproduces v1's masks and random stream exactly (tested).
- **Focal pin loss**, `CFG["pin_focal_gamma"]` = 2.0 with `pin_weight` 4.0 as the task asked (set to 0.0, off, for
  the first v2 run: §14): each cell's pin loss
  is scaled by (1 - p of the true class)^2. It bends the probabilities the model reports, like a class weight
  does; `infer_v2._unfocal` takes it out again (the stationarity of the correction is unit-tested). Whether a
  focal loss helps typed recovery is untested.
- **The checkpoint says how it was trained:** `model_config.json` gets `training` (pin weight, focal exponent,
  mask shares); `infer_v2.training_of` reads it and the decoder then removes the right bias and draws pins after
  the terrain only if both new modes were trained.
- **Checked locally:** `py_compile`, the mask tests and the weight contract with `PATHGRID_NO_TORCH=1`. The loss
  code itself (PyTorch) has never run: the first thing a new run must pass is the CPU smoke kernel and
  `check_parity`. Both need the developer's OK in chat, like any upload or GPU time.

## 14. The v2 training set and the settings of the first v2 run (TASK-008, 2026-12-18/19; local CPU only)

Nothing in this section was uploaded, pushed or trained. The export, the check, the Kaggle folders and the trainer
settings are on the PC; an upload and any kernel run need the developer's OK in chat.

### The export `data/learned/s7_v2/` `[VERIFIED 2026-12-19 export_summary.json + scripts/pathgrid_export_check.py]`

```text
.venv\Scripts\python.exe -I scripts\export_pathgrid_data.py --modes cube ship --max-levels-per-band 3500 --cap-per-level 12 --zero-press-cube-keep-rate 0.15 --workers 4 --shard-size 4000 --out data\learned\s7_v2 --summary .agent-workflow\deliverables\TASK-008\s7_v2_export_summary.json
.venv\Scripts\python.exe -I scripts\pathgrid_export_check.py --data data\learned\s7_v2 --out .agent-workflow\deliverables\TASK-008\s7_v2_load_check.json
```

It took **3 h 41 min** (13,244 s) with 4 workers on a PC that also ran the game (v1: 35 min). The speed changed
with the levels: about 2 s a level in the first ten minutes, 0.4 to 1 s later.

| | v1 | v2 |
|---|---|---|
| levels per band allowed / sections per level | 800 / 6 | 3,500 / 12 |
| levels read (train + val) | 4,603 | 16,557 |
| levels that passed the band cap: easy, normal, hard, harder, insane, demon | 603, 800, 800, 800, 800, 800 | 603, 1,954, 3,500, 3,500, 3,500, 3,500 |
| examples (train + val) | 4,811 + 441 = 5,252 | 17,312 + 1,801 = **19,113** |
| creators (train / val / in both) | 1,107 / 117 / 0 | 3,050 / 324 / **0** |
| cube / ship examples | 3,757 / 1,495 | 13,892 / 5,221 |
| by band: easy, normal, hard, harder, insane, demon | 529, 644, 961, 993, 836, 1,289 | 593, 2,183, 3,316, 3,342, 4,626, 5,053 |
| by speed: 0.5x, 1x, 2x, 3x, 4x | 1,343 / 2,151 / 847 / 695 / 216 | 4,032 / 7,332 / 3,460 / 2,974 / 1,315 |
| steps / grid columns / chunks of 128 columns | 379,459 / 757,832 / 8,899 | 1,353,247 / 2,702,902 / 31,683 |
| shards on disk (compressed) | 1.3 MB | **4.52 MB** (5 train + 1 val; folder 4.54 MB) |
| packed in memory by `load_split`: train / val | 184.2 / 19.1 MB | **651.0 / 74.0 MB** (725.0 MB together) |
| peak while loading the train split / seconds | 210.5 MB / 1.7 s | 743.9 MB / 3.2 s |

- **It is 3.6 times v1, not the 5 times (25,000 to 30,000 examples) the task expected.** The command is the
  task's, unchanged. The rated set has no more easy and normal levels to give: all 603 easy and all 1,954 normal
  levels were read, so only the four upper bands reached their cap of 3,500. More examples would have to come from
  more sections per level (13,090 sections were dropped by the cap of 12) or from the upper bands, which would
  tilt the set further away from easy.
- **Balance** (train split, cube / ship per band): easy 442 / 60, normal 1,583 / 305, hard 2,485 / 587, harder
  2,322 / 746, insane 2,902 / 1,237, demon 2,836 / 1,807. Every one of the twelve band x mode cells, the five
  speeds, the five intensity ranks (4,599 / 1,941 / 6,033 / 1,941 / 4,599 over both splits), the four cadences
  (sparse 6,231, steady 4,347, busy 2,279, burst 6,256) and the four transitions (steady 5,819, build 1,914, drop
  7,585, break 3,795) has examples in both splits. It is not even: easy is 3% of the examples (v1: 10%), and easy
  ship has 60 train and 7 val sections. Per-band results of a v2 model on easy will be noisy.
- **What happened to the candidates:** cube 28,199, exported 13,892; zero presses 12,879 (2,229 kept); not played
  638 (2.3%; v1 2.4%); a pin outside the vocabulary 686; longer than 256 steps 104. Ship 6,008, exported 5,221;
  not played 751 (**12.5%; v1 8.2%**); a pin outside the vocabulary 36. The search limit is 20 s of wall-clock
  time and the PC was loaded, which can account for the higher ship share `[ASSUMPTION: not re-run on a quiet PC]`;
  it costs examples, it does not make a wrong one.
- **The content matches v1's:** press starts per 100 steps 9.28 (v1 train 9.92), solid share of the grid cells
  0.089 (0.092), 3,625 mini and 3,454 upside-down sections in the train split.
- **v2 contains v1's levels** (same parts, read in the same order, same creator split by hash, so v1's validation
  creators are validation creators in v2). Never join the two, and do not score a v2 model on v1's val split as if
  it were new data.

### The check before an export may leave the PC (`scripts/pathgrid_export_check.py`, new)

The exporter's own summary cannot be the proof: its `oov_examples_written` is a constant 0 and its leak check
only compares key names. The check reads the folder as it would be uploaded and, with the trainer imported under
`PATHGRID_NO_TORCH=1`, loads it the way the kernel does. On `s7_v2` `[VERIFIED 2026-12-19]`: exit code 0, no problem.

- **Identity:** only export files in the folder (`model_config.json`, `export_summary.json`,
  `dataset-metadata.json`, shards); every shard holds exactly `dataset_v2.pack`'s 14 whole-number arrays; no key
  in any JSON names a level, a level name, a creator, a player or a user; no absolute path and no PC user name in
  any text.
- **Contract:** every condition value inside its range, every pin id inside the vocabulary (so no example with an
  unknown pin), variant, rotation, flips, size and action inside their classes, |dy| within the limit, offsets
  consistent with the arrays.
- **Loading:** `load_split` on train and val with the packed size and the peak measured, one stage-1 batch and
  one stage-2 chunk in each of the three mask modes, each checked against that mode's rule (joint: pins hidden
  where solids are; terrain: every free pin hidden; pins: no solid hidden).
- It passes on v1 as well, and tests plant twelve faults (a level id key, a path, an unknown pin, a value out of
  range, a foreign file and others) that it must find.

### Settings of the first v2 run (`kaggle/train_pathgrid_v1.py` `CFG`; decided by the reviewer after TASK-007)

| Setting | Value | Why |
|---|---|---|
| `run` | `"v2"` | output label |
| `s2_mask_modes` | joint 0.2, terrain 0.4, pins 0.4 | the three states the v2 decoder puts the model in (§13) |
| `pin_weight` | 4.0 | as the pilot |
| `pin_focal_gamma` | **0.0** (was 2.0 in §13) | the masks and the larger set are the change under test; a focal loss on top could not be told apart. The loss code stays and is tested |
| `stage1_minutes` / `stage2_minutes` | **15 / 65** (20 / 65 until TASK-009) | 80 minutes of training, under 2 GPU-hours with start-up, validation and export |
| `patience` / `max_epochs` | **12 / 400** (5 / 200 until TASK-009) | so that the clock, not an early stop, normally ends a stage (below) |
| `NO_GPU` | `"smoke"` | a session without a GPU only proves the script runs |

- **With the first settings, patience and not the clock would probably have ended both stages**
  `[ASSUMPTION from the pilot's metrics.json]`. An epoch is one pass over the train examples. The pilot's stage 2
  did 4.1 steps a second and stopped by patience (5 epochs) at epoch 19, before its 14 minutes; with 17,312
  examples an epoch is 361 steps, about 90 s, so 65 minutes hold about 44 epochs. Stage 1 stopped at epoch 62
  after 73 s; at that speed 20 minutes were more than `max_epochs` = 200 allowed (roughly 12 to 14 minutes). The
  learning rate decays by the share of the minutes used, so a stage that stops early stops with a high rate.
- **Changed in TASK-009 (2026-12-19; the reviewer's decision after TASK-008):** `patience` 5 -> 12, `max_epochs`
  200 -> 400, `stage1_minutes` 20 -> 15. Twelve epochs without a better validation loss are about 18 minutes of
  stage 2 at the pilot's speed, and 400 epochs are more than either stage's minutes hold, so the clock is the
  normal end and the rate has decayed by then `[ASSUMPTION: the speed on v2's data is the pilot's; the run will
  show]`. Nothing else in `CFG` changed; the staged kernel copies were made again (same SHA-256 as the
  repository's trainer, `.agent-workflow/deliverables/TASK-009/kaggle_staging_manifest.json`). Still not run.
- The PyTorch code of the three mask modes has still never run. The CPU smoke kernel and `check_parity` come
  first.

### Staged for the upload (local only, git-ignored)

- `data/learned/s7_v2/dataset-metadata.json`: title `gdmaker s7 v2`, id `atomictime/gdmaker-s7-v2`, private,
  licence `unknown`. The upload would carry the shards, `model_config.json`, `export_summary.json` (counts and
  the command line, no identities) and this file.
- `runs/kaggle_pathgrid_v2/kernel_smoke/` (`atomictime/gdmaker-pathgrid-v2-smoke`, no GPU) and `kernel_t4/`
  (`atomictime/gdmaker-pathgrid-v2-t4`, GPU): each a copy of the trainer (same SHA-256 as the repository's) and
  a `kernel-metadata.json` (private, internet off, dataset source `atomictime/gdmaker-s7-v2`). `README.txt` there
  gives the order of the commands. If the trainer changes, copy it again.
- **Kaggle quota** `[VERIFIED 2026-12-18, read-only `python -m kaggle.cli quota`]`: GPU 0.33 h used, 29.67 h of
  30 h left; the week ends 2026-12-19 00:00 UTC, after which the allowance starts again.

## 15. A whole level drawn by the model: the direct full-song generator (TASK-009, 2026-12-19; local CPU only)

`gdmaker/learned/song_v2.py` (`generate_song`) and `scripts/generate_level.py "<audio>" --s7-direct <model folder>`
turn a song's plan into one level in which every solid, hazard, orb and pad is the model's. Nothing of the design
generator is used; the stitcher adds only the portals of the joins. **It was built and tried on the pilot weights,
which draw no level design (§12, §13): what it proves is the pipeline, not a level.** The v2 weights do not exist
yet (§14: nothing uploaded, nothing trained).

### How sections are joined

- **Sections:** `music_v2.requests` cuts each plan segment into spans of at most 8 beats (cube) or 50 blocks
  (ship), each with its conditions (mode, speed, the band asked for, intensity, cadence, transition). One speed for
  the whole level; x = speed x time; a section's objects stay inside its own stretch of the song.
- **Candidates:** N samples a section (`assemble_v2.generate`, stage-1 `top_p` 1.0, decode v2), default 4.
  Solids are cut at the stretch's two edges; an object is kept only if its whole box lies inside (nothing reaches
  across a seam). The model's own mode, speed, dual, mirror and teleport objects are left out and counted
  (`left_out`): the plan owns mode and speed, the simulator does not model the other three.
- **Solids are ordinary blocks** (`tile_rects`, which calls copy mode's `rect_objects`): `pathgrid.decode` merges
  cells into large rectangles, and a block stretched beyond a block is not solid in the game far from its centre
  (playtests/2026-11-30_copy_mode.md). Leftover strips are scaled down (keys 128/129), never up. The simulator
  checks the tiled level, the one that is written. `[VERIFIED 2026-12-19 tests/test_song_v2.py: tiled and
  stretched versions of the same rectangles play tick for tick the same]`
- **Rest states:** every join goes through a known state: a cube running on the ground, or, between two ship
  sections of the same plan segment, a ship lying on the floor of its corridor (both with their centre at y = 15,
  normal gravity, normal size) `[VERIFIED 2026-12-19 simulator]`. After a section's content come, each in a column
  36 units wide, a stack of normal-gravity portals (only if the content holds something that can turn gravity:
  portals 11 and 2926, blue and green orbs, the gravity dash orb, the blue pad), a stack of normal-size portals
  (only after a mini portal) and, when a ship stretch ends, a stack of cube portals; then at least 60 units of free
  ground. A stack covers every height the player can be at, box touching box, so no path can miss it. A ship
  stretch drawn in three sections is one ship stretch in the level: one portal in, one stack out.
- **Each candidate is played alone, from the rest state it is entered in,** in its own frame (the C++ search
  cannot start from a given state; a level started in ship mode at ground height has the corridor of a ship
  portal on the ground). The search must pass the content and the exit portals; from the content's end nothing is
  pressed; the run is followed until the player rests again. Cube inputs are made comfortable
  (`playability.comfortable`). The candidate is then held against **what the band asks of one stretch**: every
  required cube tap tolerates the band's time (sm: 70 ms), a ship never has less room than the band's narrowest
  gap (sm: 2 blocks). A candidate that passes the simulator but not the band is logged `fair: false` and not
  chosen: one such section would make the whole level "not playable (sm)".
- **Choice:** among the fair ones, active before quiet (cube: a required press; ship: solids above and below the
  flown path in 30% of the columns), then `assemble_v2._score` (presses against the pace the music asks for,
  window). The chosen piece is replayed inside the level built so far with every input so far; only then is it
  taken.
- **No hidden failures:** if no candidate is taken, one retry with new samples and two more candidates; then a
  flat stretch (only the join's portals), counted in `fallback_bridges` with its reason. The flat stretch goes
  through the same checks.
- **The whole level** goes through `validate_quick` with the band (its own search, its own comfortable pass, the
  structural limits). If it faults a place inside a section, that section is laid flat and the level checked again
  (`repair_rounds`, default 2; counted like any flat stretch). **Playable** = the validator passes, the modes come
  in the planned order, and at least one section holds something the model drew. `scripts/generate_level.py` then
  reads the written `.gdlvl` back and replays both the sections' own inputs and the validator's path on it; its
  exit code is 0 only if all of that holds.
- **Two bands, two meanings:** `--s7-band` (easy to demon) is the difficulty class the model is conditioned on;
  the config's `band` (`sm`) is the playability band the level is judged with. There is no playability band
  called "hard".

### What the two limits of band sm did to the design `[VERIFIED 2026-12-19, first trial on the pilot weights]`

The first version landed every ship section as a cube and stacked portals 60 units apart. A 14 s trial then failed
band sm on `portals_per_s` (1.82 against 1.17; `metrics.summary` counts every portal of a stack), and a whole song
would have broken `max_mode_changes` (10) with two changes per ship section. Hence: ship sections of one segment
stay in ship mode, and a stack is as few portals as cover the height (a cube-portal stack over the 10-block
corridor is 4 portals).

### Results on the pilot weights (`runs/astra/trained`, the 14-minute pilot; NOT v2 weights)

| | Pixelland, first 30 s (`--s7-band hard --s7-candidates 4`, seed 0) | synthetic 20 s plan with a ship segment (3 candidates, seed 1) |
|---|---|---|
| plan | one cube segment, 8 sections | cube 6 s, ship 9 s, cube 5 s: 7 sections |
| candidates tried | 38 (one section needed the retry) | 21 |
| pass the simulator alone | 57.9% | 90.5% |
| ... and the band's limits for one stretch | 44.7% | 71.4% |
| ... and are active | 31.6% | 57.1% |
| sections from the model / flat | 8 / 0 (6 of the chosen are active) | 6 / 1 |
| whole-level check | passes at once | faulted the last cube section (a 4 ms tap on its own path; alone the section had 175 ms), laid flat, then passes |
| mode changes, join portal columns | 0, 2 (two normal-gravity stacks) | 2, 3 (ship portal; gravity stack + cube stack) |
| objects | 782: 679 blocks (largest scale 1.0), 81 hazards, 4 orbs, 6 pads, 11 portals | 591: 501 blocks, 72 hazards, 1 orb, 5 pads, 11 portals |
| verdict | playable (sm) in the simulator; the written file replays | playable (sm) in the simulator |
| time | 552 s with the game running | 272 s |

`[VERIFIED 2026-12-19: artifacts/generated/pixelland_s7_direct_pilot_smoke/ (report.json, summary.json);
.agent-workflow/deliverables/TASK-009/ (smoke_preview.png, smoke_summary.json, ship_join_trial.json and .png)]`

- **What the pictures show:** the pilot's lumps in the air, the player running on the ground under them and
  jumping a few spikes; in the ship stretch a line flown between lumps. No floor, no platform run, no corridor.
  That is §13's finding again, now over a whole excerpt. **Neither level is for play, and "playable (sm)" here says
  only that a fair path exists.**
- Five of the 22 passing candidates of the 30 s run asked for a tap of 8 to 29 ms; without the band's limits per
  candidate the level would have failed at the end.
- Both levels use object classes no in-game test has checked (ground spikes 9 and 61 and other hazards, the
  normal-gravity portal, blue pads, green orbs: `pending_object_classes` in the log), and scale keys 128/129 on
  leftover strips; the validator is told to accept exactly those (`accepted_beyond_allowlist`).
- **Not built:** speed changes inside a level (the plan has one speed), other modes than cube and ship
  (`music_v2.requests` refuses them), a second choice when the whole-level check faults a section (it is laid flat;
  the next-best candidate is not tried), any use of the song inside a section beyond its conditions.

## 16. The first v2 training run, and v1 against v2 (TASK-010, 2026-12-19; one T4 run, the rest local CPU)

The developer approved in chat on 2026-12-19: the private upload of `s7_v2` (licence unknown), a CPU smoke kernel,
and the 15 + 65 minute T4 schedule with at most two free GPU-hours. All verdicts below are the simulator's; nobody
has played any of these levels. "v1" is the 14-minute pilot (`runs/astra/trained`), "v2" the new run
(`runs/s7_v2/trained`). Both older checkpoints and every earlier generator are untouched.

### The run `[VERIFIED 2026-12-19 Kaggle CLI, kernel log, metrics.json]`

- `scripts/pathgrid_export_check.py` on `data/learned/s7_v2`: exit code 0 (17,312 train, 1,801 val). Dataset
  `atomictime/gdmaker-s7-v2`: private, licence unknown, 8 files.
- CPU smoke kernel `atomictime/gdmaker-pathgrid-v2-smoke`: COMPLETE; its `parity.npz` passes the local NumPy
  inference (stage 1 7.2e-07, stage 2 4.6e-06 at most). Only then was the GPU kernel pushed, once.
- T4 kernel `atomictime/gdmaker-pathgrid-v2-t4`: pushed 20:46 UTC on 2026-12-18, COMPLETE 41 minutes later. The
  weekly counter went from 0.33 h to 1.00 h: **0.67 GPU-hours** of the two allowed. The trainer does not log how
  many devices it saw; the counter charged the wall time once.
- **Both stages stopped on patience, not on the clock.** Stage 1: 91 epochs in 358 s, best at epoch 78 (val 0.8535,
  `dy_acc` 0.813). Stage 2: 23 epochs in 2,017 s, best at epoch 10 (val 1.1727: solid 0.0371, pins 0.1011,
  auxiliary 2.069; solid accuracy 0.986, pin accuracy on pins 0.055, typed pin precision 0.222). After epoch 10
  the auxiliary loss rose (2.07 to 2.48) while the solid and pin losses still fell a little: the sum that decides
  the best epoch is led by the auxiliary term. More minutes would not have helped this schedule.
- Local parity of the downloaded weights: passes (stage 1 5.7e-06, stage 2 3.8e-06). Files and SHA-256 prefixes:
  `stage1_weights.npz` `55c724fc56f64fd8`, `stage2_weights.npz` `afa1ab23a1d6f0c2`, `parity.npz` `479b46aefa7c6b4a`,
  `model_config.json` `2ee1e05e1c5dc59c`.
- The v2 export has no test split: its validation set chose the best epoch, so no number here is a held-out one.

### Free generation, v1 against v2 (`scripts/s7_sample_eval.py --tag task010`; seed 20261218, 24 conditions x 4 candidates, decoder v2, `pins` "auto") `[VERIFIED 2026-12-19 s7_eval_summary_task010.json]`

| | v1 pilot | v2 | real sections |
|---|---|---|---|
| pass, all 96 candidates | 0.698 | 0.698 | |
| pass, best of 4 | 1.000 | 0.958 | |
| active pass, all / best of 4 | 0.635 / 0.917 | 0.698 / 0.958 | |
| cube: pass / active pass / empty and flat | 0.500 / 0.375 / 0.167 | 0.521 / 0.521 / 0.000 | |
| cube passes with every tap at 70 ms or more | 20 of 24 | 16 of 25 | |
| cube active passes that are also fair | 14 | 16 | |
| ship: pass | 0.896 | 0.875 | |
| ship: corridor rate / framed rate | 0.938 / 0.146 | 0.458 / 0.000 | 0.58-0.74 / 0.22-0.35 |
| solid cells a second, cube / ship | 128 / 278 | 104 / 73 | 135-243 / 212-427 |
| solid share of the free cells | 0.111 | 0.055 | |
| solid area in big pieces / in specks | 0.908 / 0.026 | 0.856 / 0.044 | about 0.95 / 0.016-0.024 |
| hazards a second | 7.9 | 5.9 | |
| stage-1 cube paths without a press | 0.21 | 0.027 | 0.12-0.25 |
| stage-1 cube paths: presses a second, vertical travel in blocks | 0.81, 4.5 | 1.15, 7.9 | travel 7.2-10.8 |
| orbs / pads a passing path used | 1 / 4 | 7 / 13 | |

The two overall pass rates are equal by chance: the pass pattern is the same in only 6 of the 24 conditions.

- **The path model got better.** v2's cube paths almost always hold a press, move up and down like the real
  sections, and use orbs and pads three to seven times as often.
- **The grid model did not.** v2 draws less than half of v1's terrain, a third to a fifth of what real ship
  sections have, frames no ship section at all, and its pieces are a little more ragged. On the sheets
  (`s7_cube_samples_task010.png`, `s7_ship_samples_task010.png`) both draw small lumps and spikes; neither draws a
  floor, a platform run or a corridor.
- **v2's cube sections are harder to keep fair:** 9 of its 25 cube passes need a tap under 70 ms (v1: 4 of 24).
- **The decoder order is not the cause** (`--decode-options '{"pins": "joint"}' --tag task010_pinsjoint`, v2 only):
  82 solid cells a second against 89, framed rate 0.000, pass 0.688, cube pass 0.438 against 0.521. "After" stays
  v2's order.

### Four full-length levels (`scripts/generate_level.py <song> --s7-direct <weights> --s7-band hard --s7-candidates 4`, seed 0) `[VERIFIED 2026-12-19 report.json of each run + scripts/s7_direct_eval.py]`

Pixelland is 234 s (57 sections: 38 cube, 19 ship), Werq 162 s (44 sections: 28 cube, 16 ship). Every level ended
with exit code 0: playable (sm) in the simulator, modes as planned, the written file read back with the same
objects and both the stitched inputs and the validated path alive to the end.

| | Pixelland v1 | Pixelland v2 | Werq v1 | Werq v2 |
|---|---|---|---|---|
| sections from the model | 50 of 57 | 54 of 57 | 40 of 44 | 38 of 44 |
| laid flat (all cube) | 7 | 3 | 4 | 6 |
| share of song time laid flat | 12.4% | 5.3% | 9.3% | 13.7% |
| of those, by the whole-level check | 7 | 2 | 3 | 6 |
| candidates tried | 258 | 240 | 200 | 182 |
| pass alone / also fair / also active | 0.671 / 0.554 / 0.391 | 0.742 / 0.629 / 0.338 | 0.645 / 0.545 / 0.330 | 0.802 / 0.692 / 0.352 |
| cube candidates: pass / fair | 0.566 / 0.412 | 0.652 / 0.488 | 0.522 / 0.390 | 0.729 / 0.559 |
| ship candidates: pass / fair and active | 0.908 / 0.421 | 0.934 / 0.039 | 0.906 / 0.281 | 0.922 / 0.031 |
| passes outside the band (tap under 70 ms) | 30 | 27 | 20 | 20 |
| chosen sections that are active | 0.90 | 0.69 | 0.93 | 0.63 |
| tightest chosen cube tap, ms | 70.8 | 79.2 | 87.5 | 70.8 |
| ship: mean framed share of the path | 0.372 | 0.112 | 0.391 | 0.096 |
| ship sections framed over 30% / 60% of the path | 0.895 / 0.000 | 0.158 / 0.000 | 0.812 / 0.062 | 0.125 / 0.000 |
| ship: tightest gap, blocks | 2.25 | 2.17 | 2.25 | 2.50 |
| solid area, blocks per 100 blocks of level | 79.8 | 43.7 | 78.3 | 39.2 |
| solid area in specks / in pieces of 4 blocks or more | 0.113 / 0.416 | 0.120 / 0.455 | 0.135 / 0.414 | 0.120 / 0.421 |
| top surface lying in runs of 3 blocks or more | 0.030 | 0.148 | 0.022 | 0.158 |
| cube standing time spent on blocks, not on the level floor | 0.063 | 0.178 | 0.057 | 0.111 |
| repetition: mean closest match between two sections | 0.122 | 0.155 | 0.121 | 0.127 |
| required taps with a beat in their window / expected by chance | 0.260 / 0.259 | 0.335 / 0.287 | 0.238 / 0.289 | 0.306 / 0.317 |
| objects (blocks / hazards / portals) | 6,913 (5,812 / 827 / 183) | 3,856 (2,935 / 789 / 73) | 4,704 (3,920 / 604 / 103) | 2,183 (1,622 / 481 / 45) |
| generation time | 2,671 s | 3,753 s | 5,048 s | 3,949 s |

Definitions: "fair" = the band's limits hold for the stretch alone (every required tap 70 ms or more); "active" =
a cube section with a required press, or a ship section with solids above and below at least 30% of its path
(`song_v2.is_active`; stricter for ships than `s7_sample_eval.py`'s "active"). "Pass alone" is the generator's own
count; `s7_direct_eval.py` takes off the candidates that later failed the replay inside the level (one each in
Pixelland v1 and Werq v2). Repetition is the Jaccard overlap of solid cells on a block grid.

- **Fallbacks are tap windows.** 18 of the 20 flat sections were laid flat by the whole-level check for a tap of 4
  to 63 ms on the path the whole-level search took; two because no candidate was fair in two attempts. No ship
  section was laid flat. One repair round was enough in every level.
- **Nothing repeats, because nothing is a pattern:** no section shares half its blocks with another; the levels
  are varied in the way noise is.
- **The music does not show in the taps.** The share of taps with a beat in their window is what chance gives
  (reference, same songs: Pixelland Flow and Hybrid 131 of 222 on a beat with a 50 ms median offset; Werq Flow
  52 of 127). Expected: no press is aimed at a beat, and the song only sets the section's conditions.
- **Time:** 47 to 115 s a section on this PC with the game running; the same code and candidate count gave
  2,671 s and 3,753 s on one song, so load decides more than the weights (v2's decoder makes three more passes).
  For comparison the Hybrid level took 2,110 s and a Flow level 347 s.
- **What the pictures show** (`preview.png`, and `preview_clean.png` without path and marks): v1's levels are
  ragged lumps with spikes, the cube path mostly on the level floor, ships flown through loose lumps; v2's are
  much emptier, with a few short flat ledges, and its ship stretches cross almost bare air. Each v2 level has one
  staircase of fragments climbing far out of reach. None looks like a designed level.
- **Object classes never checked in the game** (`pending_object_classes`, 53 over the four levels): 9, 10, 11, 39,
  61, 67, 88, 89, 99, 101, 135, 141, 178, 179, 185, 187, 218, 243, 244, 323, 343, 363, 368, 458, 667, 680, 918,
  919, 989, 1022, 1327, 1328, 1330, 1332, 1333, 1338, 1339, 1582, 1594, 1703, 1712, 1713, 1714, 1725, 1726, 1727,
  1729, 1733, 1735, 1736, 1744, 2926, 3610.

### A fault found on the way: the whole-level repair fixed one section a round

The first v1 Pixelland run ended NOT PLAYABLE with five tap windows left after two repair rounds
(`artifacts/generated/pixelland_s7_direct_v1_repair1/`, kept as the record). The whole-level check reports every
violation; the loop laid flat only the first. It now lays flat every section a round flags
(`song_v2.py`, each repair carries its `round`), and `configs/generate_s7_direct.json` allows 4 rounds. All four
levels above were made by the fixed code. `scripts/generate_level.py --s7-direct` also prints the sync line
(report only) and writes `sync`, `seconds` and `written_file` into its reports.

### What the reviewer's task file asked for beyond the above (same day)

**pin16 as a third arm of the free generation** (`--checkpoint pin16=runs/astra/trained16 --tag task010_pin16`, same
seed, conditions, decoder and candidate count) `[VERIFIED 2026-12-19 s7_eval_summary_task010_pin16.json]`:
pass 0.740 of 96 (best of 4: 1.000), active pass 0.667; cube pass 0.521, active 0.375, 17% empty and flat; ship
pass 0.958, corridor rate 0.646, framed rate 0.000; solid cells a second 61 (cube) and 121 (ship); 19 of its 25
cube passes keep every tap at 70 ms or more. So pin16 passes most often and asks least: like the pilot it leaves a
sixth of its cube sections empty. Pins per candidate and kinds of them: pilot 21.8 and 12.0 types, pin16 23.0 and
10.7, v2 17.4 and 8.6. v2 with joint pins against v2 with pins after the terrain: cube pass 0.438 against 0.521,
cube passes with fair taps 11 of 21 against 16 of 25, ship pass 0.938 against 0.875: a small gain for cube
sections from the two-phase order, none in the amount or shape of terrain. An arm takes 5.9 to 7.7 s a candidate,
model and simulator together.

**The same masked cells, three checkpoints** (`scripts/astra_validate.py <weights> --data data/learned/s7_v2
--limit 64`: 64 validation sections of `s7_v2`, the v1 way of masking, most likely class per cell)
`[VERIFIED 2026-12-19 same_mask_*.json]`:

| | pilot | pin16 | v2 |
|---|---|---|---|
| pins predicted / right, of 537 masked pins | 20 / 9 | 468 / 77 | 137 / 37 |
| precision / recall | 0.450 / 0.017 | 0.165 / 0.143 | 0.270 / 0.069 |
| typed F1 | 0.032 | 0.153 | 0.110 |
| solid IoU on the masked cells | 0.822 | 0.817 | 0.854 |

v2 names three times the pilot's pins at half its precision and fills solids a little better; pin16 still finds
the most pins, by guessing many. None recovers more than one masked object in seven. The split is a fixed hash of
the creator (`dataset_v2.creator_split`), the same in both exports, so no validation creator of `s7_v2` was in
v1's training set and the comparison is fair to the two v1 checkpoints `[VERIFIED code read; the shards keep no
creator]`. `astra_validate.py` now compares a checkpoint's config with the data's without the checkpoint's own
`training` record (it refused the v2 weights before).

**Thin places of the validation set:** of the 60 cells mode x speed x band, 8 hold no validation section and 11
more hold fewer than ten (easy ship at 2x, 3x and 4x: none). There is no test split. Every number of this section
is a validation number or a count on generated samples.

### Next to the Flow and Hybrid levels (`scripts/s7_benchmarks.py`, each level from its written file) `[VERIFIED 2026-12-19 v2_vs_benchmarks.json]`

Every file was read back and its saved presses replayed: alive past the goal, the saved route, largest block scale
1.0, band sm passed, in all eight levels. The Flow, Hybrid and Pulse levels and their folders were only read.

| | Pixelland v2 | Pixelland v1 | Pixelland Hybrid | Pixelland Flow | Werq v2 | Werq v1 | Werq Flow r2 |
|---|---|---|---|---|---|---|---|
| solid area, blocks per 100 blocks (whole level) | 37.0 | 61.8 | 64.0 | 65.0 | 30.2 | 61.7 | 62.3 |
| of it in specks under one block | 0.120 | 0.113 | 0.000 | 0.000 | 0.120 | 0.135 | 0.000 |
| of it in fragments of 1 to 3 blocks | 0.329 | 0.353 | 0.259 | 0.261 | 0.327 | 0.336 | 0.266 |
| of it in pieces of 4 blocks or more | 0.455 | 0.416 | 0.741 | 0.739 | 0.421 | 0.414 | 0.734 |
| top surface lying in runs of 3 blocks or more | 0.148 | 0.030 | 0.790 | 0.789 | 0.158 | 0.022 | 0.841 |
| platform run, median / longest, blocks | 0.5 / 13 | 0.5 / 10 | 2 / 69 | 2 / 69 | 0.5 / 12 | 0.25 / 4 | 2 / 45 |
| cube standing time on blocks | 0.178 | 0.063 | 0.444 | 0.453 | 0.111 | 0.057 | 0.534 |
| free height around the cube path, median, blocks | 5.0 | 4.5 | 4.0 | 4.0 | 6.25 | 4.25 | 4.0 |
| ship: tightest gap, blocks | 2.17 | 2.25 | 4.0 | 3.3 | 2.5 | 2.25 | 4.3 |
| orbs and pads / gravity and size portals | 56 / 48 | 76 / 158 | 0 / 0 | 0 / 0 | 32 / 30 | 61 / 88 | 3 / 0 |
| required taps on a beat | 53 of 158 | 26 of 100 | 131 of 222 | 131 of 223 | 26 of 85 | 20 of 84 | 52 of 127 |
| median offset from the beat, ms | 121 | 146 | 50 | 50 | 114 | 133 | 81 |
| required taps a second, loudest / quietest third | 0.71 / 0.47 | 0.43 / 0.27 | 1.04 / 0.54 | 1.05 / 0.56 | 0.88 / 0.11 | 0.65 / 0.11 | 1.25 / 0.17 |
| song section boundaries with a change within 1 s | 9 of 11 | 8 of 11 | 9 of 11 | 9 of 11 | 3 of 7 | 3 of 7 | 5 of 7 |
| taps under 70 ms on the search's raw path | 0.228 | 0.320 | 0.198 | 0.197 | 0.212 | 0.274 | 0.213 |
| generation time, s | 3,753 | 2,671 | 2,110 | (an edit of Hybrid) | 3,949 | 5,048 | 347 |

- **This is the measure of the gap.** A designed level keeps three quarters of its solids in pieces of four
  blocks or more, four fifths of its top surfaces in runs a cube can stand on, and the cube stands on blocks half
  of the time. The model's levels: two fifths, 2% to 16%, and 6% to 18%. Its typical "platform" is half a block.
- v2 has more standable runs than v1 (15% against 3%) and half the stacked gravity and size portals, and it is
  still nowhere near the designed levels.
- The loud-against-quiet contrast and the section boundaries come from the plan, which all generators share
  (ship sections sit in the quiet parts of Werq); they are not something the model learned.
- "Taps under 70 ms on the raw path" is the same in all seven (a fifth to a third): it describes the search, not
  the levels. The band is decided on the validator's comfortable path, which all pass.
- Pictures: `.agent-workflow/deliverables/TASK-010/previews/`, for each level `full_<name>_annotated.png` (path,
  section starts) and `full_<name>_clean.png` (nothing drawn over the level), and `span_<song>_row<n>_*.png`: the
  same 267 blocks of each level of a song stacked at the same zoom (rows 1 and 4).
- **Not measured:** how a run's time divides between the model and the simulator (the runs did not log it),
  and CPU time per chunk for the new weights (`pathgrid_cpu_bench.py` was not rerun).

### Reading

v2 is not a level-design improvement over the pilot. More data and the new masks taught the path model the
presses; the grid model learned to draw less. Its pin accuracy on masked pins is 5%, its best epoch is the tenth,
and what it draws is sparser and no more structured. The limit is the grid model's objective or its representation,
not the minutes: the next step is a decision about that model, not a longer run. Until then the rule of §12
stands: the s7 models must not draw level geometry for a level that is meant to be played.

### What could come next (options for the reviewer and the developer; nothing is started)

1. **Geometry cleanup of what the model draws** (the step planned as TASK-011): remove specks, objects far from
   the path, stacked portals. Cheap and local. It cannot supply what is missing: specks are 12% of the solid area,
   and floors, platform runs and corridors are absent, not hidden. Expect tidier pictures and the same three
   numbers of the table above.
2. **Try the second fair candidate before laying a section flat** (`song_v2.py`): 14 of the 18 sections the
   whole-level check laid flat had one. Lowers the flat share of song time; changes nothing about the drawing.
3. **Change what the grid model is trained and chosen on, then one more run:** pick the stage-2 epoch on the solid
   and pin losses (the auxiliary loss decided this run and rose after epoch 10), and judge checkpoints by sample
   numbers (solid cells a second, framed rate, top surface in runs) instead of loss. Needs a new OK for GPU time.
4. **Change the representation:** platform runs and rectangles as units instead of cells, with the path's contact
   points as hard conditions. The largest step; the only one aimed at the gap itself.
5. **Hybrid:** keep v2's path model, which did improve, and let the design generator (Flow) build terrain under
   its paths. No training.

Recommended order (the implementer's view): the developer's playtest verdict on one model-drawn level first; then
2 (small), and a decision between 4 and 5. Not 1 alone, and not 3 without 4.

## 17. Two diagnostics before any change: short taps on every press, and ship terrain by weights and pin order (2026-12-19, TASK-011)

Measurements only. No generator default, validator rule, weight or level was changed. Everything is a simulator
verdict except the two lines of player feedback quoted in the table. Files:
`.agent-workflow/deliverables/TASK-011/` (`tap_windows_report.json`, `tap_windows_summary.md`,
`ship_shared_paths_v2_s20261218.npz`, `ship_matrix_report.json`, `ship_matrix_summary.md`, `pytest_full.txt`).

### 17.1 Short taps on every required cube press (`scripts/s7_tap_windows.py`)

**What is measured.** A cube press here is a press during which the player is a cube on every held tick and at
the release. A press that starts as a cube and is still held in a ship (the hold into a ship portal, 1 to 4 a
level) is a flying input: it is left as saved, listed as `mode_crossing_presses` and not measured. For each
required cube press of the saved route, the press is replaced by a tap of 4 ticks
(17 ms at 240 ticks a second) and moved earlier and later, one tick at a time; every other input stays as saved. A
start tick counts when the player survives to the next landing and through the following press (a death that comes
after the next press is a failure of this tap). The window is the unbroken run of good start ticks that contains
the saved start; other runs are not counted. Pass: 17 ticks (70 ms). A press that only works held is counted apart
as "hold only". The same press is then compared with the saved route's own window (`timing_windows`) and with the
`comfortable` route's. The all-taps replay plays the whole level once with every cube press made exactly 4 ticks
(longer ones cut, shorter ones lengthened, a released tick kept before the next press) and everything else as
saved. Three fields are kept apart for each level: `sim_playable`, `passes_playtest_checks`,
`actual_player_feedback`.

```
.venv\Scripts\python.exe -I scripts\s7_tap_windows.py artifacts\generated\<level folder> ... --out <report.json> --summary <table.md> [--workers 4] [--feedback <folder>=<text>]
```

Eight levels, 4 workers, 611 s (second run, after the review of report 12; the first took 277 s).

| level | required cube presses | taps under 70 ms (sequence window) | share | of them under 70 ms on their own obstacle | share | only in sequence | shortest, ms | saved route: under 70 ms | comfortable: under 70 ms | all-taps replay | cut / lengthened / mode-crossing kept |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Pixelland s7 v1 | 103 | 47 | 0.456 | 36 | 0.350 | 11 | 4.2 | 32 | 0 | alive | 3 / 0 / 4 |
| Pixelland s7 v2 | 163 (1 hold only) | 52 of 162 | 0.321 | 41 | 0.253 | 11 | 4.2 | 36 | 0 | dead at 208.1 s, as a cube | 2 / 0 / 2 |
| Pixelland Hybrid | 225 | 50 | 0.222 | 44 | 0.196 | 6 | 8.3 | 44 | 0 | alive | 0 / 0 / 2 |
| pixelland_flow | 224 | 49 | 0.219 | 44 | 0.196 | 5 | 8.3 | 44 | 0 | alive | 0 / 0 / 3 |
| pixelland_pulse | 213 | 51 | 0.239 | 44 | 0.207 | 7 | 8.3 | 43 | 0 | alive | 2 / 0 / 3 |
| Werq s7 v1 | 85 | 27 | 0.318 | 22 | 0.259 | 5 | 4.2 | 23 | 0 | alive | 0 / 86 / 2 |
| Werq s7 v2 | 90 (1 hold only) | 24 of 89 | 0.270 | 21 | 0.236 | 3 | 4.2 | 18 | 0 | dead at 161.9 s, as a cube | 1 / 0 / 1 |
| Werq Flow | 130 | 31 | 0.238 | 27 | 0.208 | 4 | 4.2 | 27 | 0 | alive | 1 / 0 / 2 |

- **All eight levels are playable in the simulator and all eight fail this check** (`sim_playable` true,
  `passes_playtest_checks` false), because each has taps with a window under 70 ms.
- **Six of the eight replay to the end with every cube press as a 4-tick tap.** The two that die are the s7 v2
  levels, each at its one hold-only press (Pixelland v2 press 1217, saved 8 ticks; Werq v2 press 915, saved 68
  ticks; in both a tap one tick later works). Almost every saved cube press is already a tap: 0 to 3 a level had
  to be cut, and Werq s7 v1's 86 presses of 1 or 2 ticks were lengthened. (Report 12 said all eight die; that
  replay cut the holds into ship portals, which killed the ship. Corrected.)
- **The check is stricter than the one human verdict we have.** Pixelland Hybrid was played on 2026-12-18 and held
  the player's attention; 22% of its taps have a window under 70 ms. So "a tap under 70 ms exists" does not
  separate a level a player liked from one they did not. What differs is the share: 22% to 24% in the designed
  levels (Hybrid, Flow, Pulse, Werq Flow), 27% to 46% in the model's. On the own obstacle alone: 20% to 21%
  against 24% to 35%.
- **`comfortable` reports no window under 70 ms in any level, and that is not a contradiction.** It widens a
  window by pressing earlier and holding. On the presses where it says 70 ms or more, the tap sweep says less and
  it holds longer than the saved press (13 to 46 presses a level), it presses a median of 45 to 51 ticks earlier
  (means 46.3 to 56.3) and holds a median of 34.5 to 42 ticks (means 34.4 to 42.8); the range is over the eight
  levels. On all required presses it holds longer (27 to 113 a level): medians of 46 to 69 ticks earlier and 31
  to 36.5 ticks held (`comfortable.how_comfortable_presses_where_it_holds_longer` in the report). A player who
  taps does not get that window. Presses where `comfortable` says 70 ms or more and the tap sweep says less: 44, 49, 49, 49, 50, 25,
  24, 29 (in the table's order). Its one-pass route does not replay in one go on any of the eight.
- **Two kinds of window, kept apart.** `own_obstacle_ms` judges a tap on its own obstacle only (up to where the
  next saved press starts). `tap_ms` judges it to the check point with the next press fixed at its saved tick: a
  sequence window. A tap can be wide on its obstacle and narrow in sequence, because moving it makes the next
  saved press miss (`narrowed_by_the_next_saved_press`).
- **Pixelland s7 v1, the opening the developer played:** press 0 (block 18.9) is wide on its own obstacle,
  320.8 ms (saved route 320.8 ms, `comfortable` 320.8 ms with a 4-tick press); its 4.2 ms is a sequence window
  only, set by press 1 staying at its saved tick. Presses 1 and 2 are the tight ones on their own obstacle:
  press 1 16.7 ms (own obstacle and tap; `comfortable` 312.5 ms, held 33 ticks), press 2 at block 27 29.2 ms
  (own obstacle and tap; `comfortable` 420.8 ms, held 52 ticks). The developer died near block 27. One
  observation, not a rule.
- Limits: cube presses only; a tap is 4 ticks, a real tap is longer and varies; one saved route a level; two
  levels have player feedback, and only one was played to the end.

### 17.2 Ship terrain: two sets of weights, two pin orders, the same paths (`scripts/s7_ship_matrix.py`)

**What is measured.** 48 ship paths (12 ship conditions x 4) are sampled once from the v2 path model
(`runs/s7_v2/trained`, seed 20261218) and saved. The grid model of the pilot (`runs/astra/trained`) and of v2 then
draws terrain on these same paths with the pins placed jointly with the terrain ("joint") or after it ("after").
The script counts the pin passes the decoder actually ran (8 a chunk = joint, 3 = after) and stops if that is not
the order asked for. Each candidate is decoded a second time with pins forbidden, for the solid cells before pins.

```
.venv\Scripts\python.exe -I scripts\s7_ship_matrix.py --out .agent-workflow\deliverables\TASK-011 [--reuse-paths] [--workers 4]
```

34 minutes for the four arms on a quiet PC (406, 629, 426 and 571 s).

| arm | trained for this order | pin order run | solid cells a second before pins | after pins | corridor rate | framed rate | pass, all 48 | pass, best of 4 | failures: hazards / solids / other |
|---|---|---|---|---|---|---|---|---|---|
| pilot_joint | yes | joint | 155.8 | 158.9 | 0.708 | 0.042 | 0.875 | 1.0 | 4 / 2 / 0 |
| pilot_after (control) | no | after | 727.3 | 727.3 | 1.0 | 0.583 | 0.167 | 0.5 | 31 / 8 / 1 |
| v2_joint (control) | no | joint | 63.6 | 64.1 | 0.312 | 0.0 | 0.875 | 1.0 | 3 / 2 / 1 |
| v2_after | yes | after | 65.4 | 65.4 | 0.354 | 0.0 | 0.854 | 1.0 | 5 / 2 / 0 |

Corridor: a solid within 4 blocks of the path in at least 30% of the columns. Framed: a solid above and below the
path in those columns. Corridor and pass together: 0.604, 0.167, 0.229, 0.229; framed and pass: 0.042, 0.083, 0, 0.

- **The pin order is ruled out.** On the same 48 paths v2 draws 64 to 65 solid cells a second with pins joint or
  after and frames nothing in either. Pins add at most 3 cells a second; the difference is there before any pin is
  placed.
- **On the same paths the two grid models differ:** the pilot draws 156 to 159 solid cells a second as trained
  (framed rate 0.042), v2 64 to 65 (framed 0).
- **The paths are not ruled out; they are implicated too.** This matrix uses one path set (v2's), so it holds the
  paths fixed and cannot test them. Set next to TASK-010 (§16), where the pilot's grid model drew on the pilot's
  own paths:

  | grid model | paths | run | solid cells a second | corridor rate | framed rate |
  |---|---|---|---|---|---|
  | pilot, joint | pilot's | TASK-010 | 278.2 | 0.938 | 0.146 |
  | pilot, joint | v2's | TASK-011 | 158.9 | 0.708 | 0.042 |
  | v2, after | v2's | TASK-011 | 65.4 | 0.354 | 0.0 |

  The same pilot weights draw less on v2's paths, and v2's weights draw less again on those paths. Both the v2
  path model and the v2 grid model take part in the TASK-010 ship regression. The first step compares two
  separate runs (other paths, other random numbers in the decode), so the two steps are not shares of one total
  and no percentage is given for either.
- **What the pilot-against-v2 comparison of grid weights still mixes:** the training data (`s7_v1` against
  `s7_v2`), the mask modes (joint only against 0.2 / 0.4 / 0.4), and the saved epoch (14 of 20 against 10 of
  23). It says the two sets of weights differ, not which of the three made the difference.
- **v2 is thinnest at 3x speed:** 35 to 36 solid cells a second against 73 to 87 at 1x and 2x.
- **`pilot_after` floods, as known** (727 cells a second, 45% of the free cells, 17% pass). It is a control: those
  weights were never trained for that order. Its framed rate of 0.583 is not a result to aim for.
- **The pass rate does not see the difference:** 85% to 88% in the three arms that do not flood, best of 4 always
  1.0. Empty space is easy to fly through. Most failures are hazards (3 to 5 of 48), 2 are solids.
- **Stage-2 training curve of v2** (`runs/s7_v2/trained/metrics.json`, 23 epochs, full table in the report): the
  saved epoch is 10, the lowest validation sum (1.1727: solid 0.0371, pin 0.1011, auxiliary 2.069; pin accuracy on
  pins 0.055, typed pin precision 0.222). After it the auxiliary loss rises to 2.48 while solid falls to 0.0334
  (epoch 22) and solid plus pin to 0.1343 (epoch 16, 3% under epoch 10). The pilot's saved epoch (14 of 20) has
  higher solid and pin losses (0.0471, 0.1059), on other validation data, and draws 2.4 times the terrain.
  **The curve cannot show why the terrain got sparse, and it cannot clear the epoch choice either:** the losses
  of later epochs differ by a few percent, no later checkpoint was saved, and loss does not tell how much a model
  draws. Whether a later epoch draws more is untested.
- Limits: 48 paths from one seed and one path model; simulator searches of 20 s; nothing played.

### 17.3 What this changes

Nothing in the code path of a level. For the decision of §16: the pin order is ruled out as the cause of the thin
ship terrain; the v2 paths and the v2 grid weights are both implicated; option 3's "choose the epoch differently"
stays open, because no later checkpoint exists to test it. A tap check on
every press cannot be switched on as a gate as it stands, because the levels a player liked fail it too. A share
(for example "no more than a quarter of taps under 70 ms") or a rule on the presses of the first seconds would
need more played levels to set.

## 18. An offline readability ranker: pilot, frozen, not wired into anything (TASK-012, 2026-12-19/20; local CPU only)

Why: on Pixelland s7 v2 the developer said that jagged, uneven fragments make hazards and landings hard to predict. The
pilot asks whether structural numbers plus a small ranker can prefer the readable layout of two. **No generator default
changed. Nobody has judged or played any of this.** Files: `.agent-workflow/deliverables/TASK-012/`.

### 18.1 Features and rules (`gdmaker/learned/readability.py`)

27 numbers, schema `gdmaker.readability_features/3`, each described in `FEATURES` in the code: platform continuity
(6), slivers and specks (4), hazard separation (4), landing space and ship framing (7), variation and "is anything built"
(5), and the mode. Two rules fixed beforehand serve as the bar to beat: `rule_single_continuity` (long top runs + big
pieces - specks) and `rule_composite_v1` (five plain means). Both subtract 3 when nothing is built.
Input traces are in level units (floor at 0). Without a trace no landing is invented.

### 18.2 Data, labels and splits (`scripts/s7_readability_data.py`)

- 540 sources in nine families (60 each), drawn by the script; no level, dataset, generator run or game file is read.
  31 were dropped because the search found no route. Damaged copies of a source (fragments, slivers, crowded hazards,
  cut landings, flattened or emptied) make 16,218 pairs.
- **Every label is a synthetic proxy:** the script that damaged a layout says the undamaged one is clearer.
- Splits go by source before any copy is made; two whole families (`halfstep`, `ship_islands`) are held out. No source
  is in two splits. Cube damage keeps the same presses in the simulator; ship lines are drawn, not flown.

### 18.3 The ranker against the rules (`scripts/s7_readability_ranker.py`)

Chosen on `val` by lowest log loss: a network with 16 hidden units (`mlp_bt`, L2 0.001) over the linear form. Share of
pairs ordered as labelled, with route:

| | pairs | ranker | continuity rule | composite rule |
|---|---:|---:|---:|---:|
| internal test | 1,820 | 97.5% | 85.3% | 93.6% |
| held-out families | 3,860 | 98.5% | 88.4% | 93.6% |
| internal, anti_empty_flat | 291 | 99.7% | 96.2% | 98.3% |
| internal, deliberate_variation | 169 | 100% | 97.6% | 100% |
| internal, hazard_separation (weakest) | 291 | 90.7% | 34.0% | 74.6% |

Damage and test pairs come from the same script, so this says the ranker learned that script, not that it knows what a
player finds readable.

Frozen on 2026-12-20, never trained again (`frozen_ranker/`; SHA-256):
`weights.npz` `e3de36c91fb8ec95deec341d129aca73e52c29fb7db4e476ac174f69c5323262`,
`scaler.npz` `5b03fce35ec8fa944ac62e82038efdf01e6d0802cc63fcdcd8b8f211dc6060f0`,
`model_config.json` `ef0427047f171889e64fbebdcfbf42410ae6d177a47d1d036e18bd46f9f1ff56`,
`manifest.json` `72e41beed70ae0eda0b784f9e64534b223fb63749e0c1a5a2a798cc2dcf6a73a`.

**This is the second freeze.** A review (HAG-27) found faults in the features of the first (weights `69726cb9...`):
spikes on bare ground counted as "flat", a guess from `spawn_y` could move a correct trace into the floor, a ship line
inside a block counted as framed, and hazards at different heights were compared. They were fixed, the data was built
again with the same seed, and there was one new training. The first Pixelland/Werq diagnosis had been seen by then; the
fixes come from the review only. The first freeze is kept in `superseded_freeze_1/`.

### 18.4 Diagnosis on finished levels (never used for training or tuning)

Median scores in windows of about 4 s:

| | ranker | continuity rule | composite rule |
|---|---:|---:|---:|
| Pixelland Hybrid / Flow / Pulse | 0.27 / 0.27 / 0.20 | 1.34 / 1.34 / 1.36 | 3.54 / 3.54 / 3.57 |
| Pixelland s7 v2 / v1 | -9.49 / -11.24 | 0.37 / 0.18 | 2.44 / 2.11 |
| Werq Flow r2 | 0.22 | 1.53 | 3.57 |
| Werq s7 v2 / v1 | -9.12 / -11.46 | 0.00 / 0.22 | 2.40 / 2.03 |

- Designed levels score above both s7 versions for all three scorers, in cube and ship alike.
- **The ranker alone does not keep flat filler from winning.** A flat section scores above a drawn cube section of the
  same level in 26% of comparisons (Pixelland v2), 52% (Pixelland v1), 18% (Werq v2) and 67% (Werq v1). For both rules
  it is 0%, which their fixed penalty of 3 all but guarantees. Why the ranker does it was not
  examined. Any use of it needs the "has content" constraint in front.

### 18.5 Three selectors on one pool (`scripts/s7_readability_compare.py`)

20 sections (12 cube, 8 ship) of Pixelland and Werq, 8 candidates each from `runs/s7_v2/trained`, drawn once. First come
simulator pass, band `sm`, mode and join, active content, and presses near the pace asked for; only then may a selector
choose.

| cube sections, mean of first choices | baseline | composite rule | ranker |
|---|---:|---:|---:|
| sections switched, of 12 | - | 5 | 8 |
| area in pieces of 4 blocks or more | 0.34 | 0.42 | 0.46 |
| area in specks | 0.12 | 0.17 | 0.10 |
| loose slivers per 10 blocks | 0.89 | 0.64 | 0.71 |
| unclear hazard gaps | 0.40 | 0.34 | 0.47 |
| shortest landing, blocks | 0.92 | 1.52 | 0.65 |

- The ranker is mixed: bigger pieces and fewer specks, but less clear hazard gaps and shorter landings than the
  baseline. In Pixelland section 5 it took the visibly more cluttered candidate (slivers 1.98 against 0.74 per 10).
- **Ship: no selector changed anything.** The 8 ship sections had 0 to 2 active candidates each (none in 4), so there
  was next to nothing to choose from. Ship selection is untested, not "equal".
- No flat or inactive candidate was chosen over an active one.
- Joined levels, all six: `sim_playable` true, `passes_playtest_checks` false (taps under 70 ms: 9 to 10 of 33 to 37 in
  Pixelland, 1 to 2 of 11 to 12 in Werq), `actual_player_feedback` "unplayed". In Werq every arm has section 2 laid flat
  by the whole-level tap check.

### 18.6 What this decides

Nothing yet. Open gates before any default change or fine-tuning: the independent blind set (HAG-20), scored on the
frozen files, and a person's look at `human_review/` (clean, annotated and blinded A/B sheets with `blind_key.json`).
On this evidence the ranker is not better than the composite rule for choosing among s7 candidates, whatever its
synthetic score; with these candidates even the best choice is still fragments.

## 19. A whole-block cube builder from stage-1 routes: reproduced, frozen, ten held-out sections, a joined preview (TASK-013, 2026-12-20; local CPU only)

Why: §16 to §18 say the grid model draws fragments. An outside pilot (HAG-54 to HAG-60, evidence copied to
`desktop-evidence/`) skipped the grid: it reads a stage-1 route of the v2 model and draws the section itself, as
ordinary 30-unit blocks and standard spikes (object 8) that stand on the ground or on a block. Its second version
adds jumps until the press count reaches the section's target and places jumps on sixteenths of the section. This
task brought that builder into the repository unchanged, reproduced it, froze it, ran it on the ten sections the
first version had been judged on, measured what the pilot had not (press times against the song, whether each jump
is needed), and joined 33 seconds of Pixelland. **Experimental: wired into nothing, no default changed, nobody has
played any of it. TASK-012 stays `HUMAN_INPUT_REQUIRED`.** Files: `.agent-workflow/deliverables/TASK-013/`.

### 19.1 What was built

- `gdmaker/learned/whole_block_v2.py`: the pilot's file, byte for byte (SHA-256 `eae0cab9…f2db`, equal to
  `desktop-evidence/HAG-60/whole_block_v2.py`); its function is still called `build_whole_block_v1`. Not imported by
  `assemble_v2`, `song_v2`, `infer_v2` or `generate_level.py` (a test checks that).
- `scripts/wb_v2_eval.py` (`repro`, `freeze`, `ten`): the pilot's runner with paths inside the repository, one saved
  file a section, a memory check before each. The pass rule is the pilot's: every block whole, every spike a grounded
  standard spike, the builder's own presses survive and end standing, a fresh search passes band sm with a required
  press and ends standing, no ordinary tap under 17 ticks, every orb and pad used on both routes. A section without a
  passing candidate gets no piece; there is no flat stand-in.
- `scripts/wb_v2_report.py` (`compare`, `join`, `card`) and `tests/test_whole_block_v2.py` (13 tests).

### 19.2 Reproduction and freeze

`[VERIFIED 2026-12-20 scripts/wb_v2_eval.py repro -> hag60_repro_metrics.json]` Pixelland sections 2 and 5, seed
20261219, 4 candidates, temperature 1.0, top_p 1.0: 8 of 8 candidates pass; the chosen pieces have 5 presses each,
tightest window 291.7 ms, press gaps 0.4383 and 0.1307; all blocks whole, all spikes grounded standard spikes, no
unused trigger. Every value of the pilot's `metrics.json` that is not a run time is equal (request, place, the four
candidates' counts, routes, checks and scores). Then `freeze` wrote `frozen_manifest.json` (builder, runner, stage-1
weights `55c724fc…`, model config `2ee1e05e…`, both request files, the rule weights' manifest) before the ten
sections ran; `ten`, `compare` and `join` refuse to run when one of them changed. Nothing was tuned afterwards.

### 19.3 Ten held-out sections against the first version (HAG-56)

`[VERIFIED 2026-12-20 scripts/wb_v2_eval.py ten (613 s), scripts/wb_v2_report.py compare -> wb_v2_vs_hag56_10sec.json,
wb_v2_vs_hag56_summary.md]` Pixelland sections 0, 1, 3, 4, 6, 7 and Werq 0 to 3. Both versions drew the same forty
routes (40 of 40 candidates have the same press and trigger tokens), so the difference is the press scheduling alone.

| chosen piece of each section | v1 (HAG-56) | v2 |
|---|---|---|
| sections with a passing candidate (flat stand-ins: none) | 10 of 10 | 10 of 10 |
| candidates passing every gate | 31 of 40 | 33 of 40 |
| builder's presses survive and end standing; fresh search fair, active, standing | 10, 10 | 10, 10 |
| sections without an ordinary tap under 17 ticks | 10 | 10 |
| alive with every press as a 4-tick tap | 9 | 6 |
| presses that only work held | 1 | 5 |
| press count, mean absolute error (bar 0.75) | 2.22 | **0.85** |
| press count, largest error (bar 1.50) | 4.13 | **3.97** |
| mean tightest window | 298 ms | 293 ms |
| spikes (all grounded standard spikes) | 44 | 66 |
| steady or busy sections with four spikes or more | 8 of 9 | 7 of 9 |
| tallest block top 1 / 2 / 3 blocks | 3 / 7 / 0 pieces | 2 / 7 / 1 |

- The scheduling does what it was built for where the route leaves room: eight sections come within 0.44 of a press of
  their target. **Both press-count bars are still missed**, because of two sections: Pixelland 0 (2 presses for a
  target of 5.1) and Werq 0 (1 for 5.0), whose content starts two seconds into the song so that much of the stretch
  is lead-in. The builder adds at most one jump per six columns of room.
- The seven failing candidates of v2: four routes with no usable event inside the margins, three with an orb or pad
  the fresh search does not use. Tokens left out over all forty: 76 outside the safe margin, 35 too close to the
  event before, 23 of a kind the builder does not draw (gravity, size, speed, blue and pink pads and orbs), 8 without
  room to land before the exit. Each is saved with its step and reason.
- **More presses cost short-tap room.** Five presses in four chosen pieces only work held (v1: one), and four chosen
  pieces die when every press is a 4-tick tap (v1: one). The pilot's gate counts ordinary taps under 17 ticks (none),
  not hold-only presses.
- **Every jump is needed.** Each of the builder's presses taken out alone and the piece replayed: all 17 added jumps
  and all 24 jumps the route asked for kill the player when left out. The spikes are what makes them so.

### 19.4 The presses are not on the music

`[VERIFIED 2026-12-20, same files; beats and onsets from gdmaker.music.build_timeline, cached in music/]` Press time =
the tick of the press in the replay, the level starting with the song. Each press against the nearest beat,
half-beat, onset and accent (an onset in the strongest third of the onsets within 4 s of it), next to the share a
random moment of the section reaches.

| the 41 builder presses of the ten chosen v2 pieces | median distance | within 35 ms (chance) | within 70 ms (chance) |
|---|---|---|---|
| beat | 132 ms | 15% (14%) | 27% (28%) |
| half-beat | 67 ms | 20% (28%) | 51% (56%) |
| any onset | 83 ms | 22% (23%) | 39% (45%) |
| accent | 334 ms | 2% (8%) | 7% (16%) |
| the builder's own lattice | 33 ms | 51% (29%) | 78% (57%) |

The 17 added jumps alone: half-beat 60 ms median, 29% within 35 ms (chance 28%); accent 6% (8%). The fresh search's
presses and v1's are the same picture. **"Half-beat scheduling" is a lattice of the section, not of the song:** a
section's sixteenths have about a half-beat's length (259 ms against 261 ms on Pixelland), but sections start where
sonora's sections start, not on a beat, so the lattice lies 8 to 121 ms (median per section) from the real half-beats;
and the builder places the obstacle's column on the lattice, not the press. No statement about sync can be made for
this builder beyond "not better than chance".

### 19.5 Thirty-three seconds of Pixelland, joined

`[VERIFIED 2026-12-20 scripts/wb_v2_report.py join (683 s) -> artifacts/generated/pixelland_wb_v2_30s/, copy in the
deliverables]` The eight cube sections (0 to 33.2 s) joined by song_v2's rule, without editing song_v2: each section
is built from the place the level so far leaves the player, its four candidates judged again there, the best passing
one replayed inside the level so far, and taken only if the player stands at its end. All eight sections got a piece
from the builder on the first choice; no flat stand-in.

- File `pixelland_wb_v2_30s.gdlvl`, song ID 1600005, 316 objects: 260 ordinary blocks (all 1 x 1), 55 standard
  spikes, 1 pink pad; no object class outside the allow-list.
- Read back from disk: the stitched inputs of the fresh searches and the builder's own stitched presses both run past
  the goal (35 presses each). `validate_quick`, band sm: pass, no violation: **playable (sm) in the simulator.**
- Short taps on the joined level: 0 of 31 ordinary taps under 17 ticks, tightest 191.7 ms, median 295.8 ms; **4
  presses only work held** (at 10.5, 15.4, 30.2 and 31.4 s), so the level dies when every press is a 4-tick tap and
  `passes_playtest_checks` is false. `actual_player_feedback`: unplayed.
- Presses against the song over the whole level: half-beat 26% within 35 ms (chance 27%), beat 14% (14%).
- What the picture shows (`preview_clean.png`, `preview_annotated.png` with path, presses, section starts, beats and
  accents): rising steps of whole blocks with one or two spikes on each, readable where the s7 grid drew lumps; the
  same step-and-spike shape in every section; two seconds of flat ground at the start, most of section 1 flat, and a
  flat run of several blocks at every section change.

### 19.6 What this decides

Nothing about defaults. The builder is a much more readable cube stretch than anything the grid model drew, it
reproduces, and it holds its gates on held-out sections. Against the bars of the handover it misses the press count
(0.85 and 3.97 against 0.75 and 1.50), it adds hold-only presses, and its jumps have no measurable relation to the
music. Open: a person's look at the previews and, if the developer wants, a try of the level with
`playtest_card.md`; whether to anchor the lattice on real beats and place the press (not the column) on it; what to
do with a section whose stretch is mostly lead-in; variety between sections.

## 20. Whole-block builder v3: the press on a real beat, every press a short tap (TASK-014, 2026-12-20; local CPU only)

Why: §19 ended with three faults of the second builder: its jumps were no closer to the song than chance (it put the
obstacle's column on sixteenths of the section, and sections do not start on beats), the added jumps brought presses
that only work held, and the playtest check failed on the joined preview. This task built a third builder that
starts from the other end: first the moment of the song, then the blocks. **Experimental: wired into nothing, no
default changed, nobody has played any of it. v2's files and deliverables are untouched (their hashes are in v3's
freeze). TASK-012 stays `HUMAN_INPUT_REQUIRED`.** Files: `.agent-workflow/deliverables/TASK-014/`.

### 20.1 What was built

- `gdmaker/learned/whole_block_v3.py` (`build_whole_block_v3`). It reads the same stage-1 route events as v2
  (`whole_block_v2.extract_route_events`, imported, not copied) and then:
  1. **Slots.** Every beat of the song and every middle between two beats at which the player is inside the
     section's safe part is a slot. The player's place at a time needs no search at a fixed speed
     (x = start + speed x time), so a slot is a time, a tick and an x at once.
  2. **Schedule.** Route events keep their order and each gets a slot; jumps are added until the press count
     reaches the section's target. A dynamic programme picks the cheapest assignment: a beat with a strong onset
     within 35 ms costs 0, a plain beat 0.25, a half-beat with a strong onset 0.6, a plain half-beat 1.0; moving a
     route event away from where the route had it costs 0.25 per half-beat squared; two presses are at least one
     flight apart (0.48 s after a jump, 0.60 after a pink pad, 0.78 after another pad, 0.97 after a jump to an orb).
     If the target does not fit, fewer jumps are added; a route event that fits nowhere is logged
     (`no_musical_slot`). A route without usable events is still a failure, never a section of added jumps alone.
  3. **Terrain around the press.** Each jump becomes one of four shapes, chosen from the route's own height at
     that moment (also for added jumps, which v2 always built one block high): a step up, a spike on the ground, a
     two-column gap between decks, one block down over a spike. The take-off column is the one that puts the press
     in the middle of the range in which a 4-tick tap clears that shape (table below), so a press anywhere in a
     column has at least 16 ticks on both sides. Pads and orbs of the route keep v2's geometry; an orb is pressed
     where the jump passes it, which is the one press not on a slot.
  4. **Spikes with room.** A spike is kept only if the piece still plays with each nearby press 10 ticks earlier
     and 10 ticks later, all presses being 4-tick taps.
  5. **Only needed presses.** A press the piece can be finished without is taken out of the route again.
- `scripts/wb_v3_eval.py` (`dev`, `freeze`, `run`): v2's runner imported, with a stricter pass rule. On top of v2's
  gates the builder's own route must be alive with every press as a 4-tick tap, have no hold-only press (reason
  `hold_only_press_detected`) and no tap under 17 ticks. Among passing candidates the choice is by the builder's own
  press count, then the widest tightest tap window, then the rule score. No flat stand-in.
- `scripts/wb_v3_report.py` (`compare`, `join`, `card`) and `tests/test_whole_block_v3.py` (13 tests).

Where a 4-tick tap may lie in front of each shape `[VERIFIED 2026-12-20 simulator sweep at 1x, scratch script; x of
the tap relative to the start of the take-off column]`:

| shape | tap range, units | ticks | flight, ticks |
|---|---|---|---|
| step up one block (wall two columns on) | -76 to +45 | 94 | 89 |
| the same with a spike on the ground before the wall | -76 to +15 | 71 | 89 |
| one spike on the ground two columns on | -28 to +45 | 57 | 103 |
| two spikes (columns 2 and 3) | +1 to +45 | 35 | 103 |
| gap of two columns between decks, spikes in it | -63 to +45 | 84 | 103 |
| one block down over a spike two columns on | -45 to +45 | 70 | 114 |
| one block down, spike only in the next column | no press needed: walking off clears it | | |
| two blocks down over spikes (v2's layout) | no press needed in any variant | | 123 |

So v2's two-block step down never forced its jump, and v3 does not build one.

### 20.2 Development, freeze

The builder was tried on Pixelland sections 2 and 5 only (the two development sections of the outside pilot):
8 of 8 candidates passed on the first run and nothing was tuned afterwards. One decision was taken there, before
the freeze: **which route the tap rule is applied to.** On v3's pieces the search's own route still shows hold-only
presses (1 or 2 a piece), because the search presses when it likes, often early and held into the landing. That
says what the search did, not what the level asks: the builder's route proves the piece can be finished with short
taps, each with room. The gate is therefore on the builder's route, and the search's route is reported next to it.
`freeze` then wrote `frozen_manifest.json` (both builders, both runners, stage-1 weights, model config, request
files, rule weights, both songs' beat and onset files, and the builder's settings); `run`, `compare` and `join`
refuse to run when one of them changed.

### 20.3 Ten held-out sections, three builders

`[VERIFIED 2026-12-20 scripts/wb_v3_eval.py run (288 s for twelve sections), scripts/wb_v3_report.py compare ->
wb_v3_vs_v2_vs_hag56_10sec.json, wb_v3_vs_v2_vs_hag56_summary.md]` Same sections, seeds and settings as §19.3; 40
of 40 candidates have the same stage-1 press and trigger tokens as v2's.

| | v1 (HAG-56) | v2 | v3 |
|---|---|---|---|
| candidates passing every gate | 31 of 40 | 33 of 40 | 35 of 40 |
| sections with a passing piece (flat stand-ins: none) | 10 | 10 | 10 |
| route measured | the search's | the search's | **the builder's** (the search's) |
| alive with every press as a 4-tick tap | 9 | 6 | **10** (5) |
| presses that only work held | 1 | 5 | **0** (10) |
| taps under 17 ticks | 0 | 0 | **0** (0) |
| tightest tap window, ms | 291.7 | 195.8 | **187.5** (158.3) |
| presses in the ten pieces | 27 | 41 | **39** (38) |
| press count, mean absolute error, ten sections | 2.22 | 0.85 | **1.03** (1.13) |
| press count, largest error, ten sections | 4.13 | 3.97 | **3.97** (3.97) |
| press count, mean absolute error, eight body sections | 1.77 | 0.17 | **0.41** (0.53) |
| press count, largest error, eight body sections | 2.70 | 0.44 | **0.97** (1.28) |
| spikes, all standing on something | 44 | 66 | 62 |
| steady or busy sections with 4 spikes or more | 8 of 9 | 7 of 9 | 7 of 9 |
| all blocks whole, no unused orb or pad | 10, 10 | 10, 10 | 10, 10 |
| pieces by tallest block top (1 / 2 / 3 blocks) | 3 / 7 / 0 | 2 / 7 / 1 | 2 / 2 / 6 |

v3's five rejections: four routes without a usable event (the same four as v1 and v2) and one orb the search did
not use. No candidate was rejected by the new tap rules: the builder already refuses a spike that takes a tap's
room. The eight body sections leave out Pixelland 0 and Werq 0, whose content starts 2 s into the song.

**The press count got a little worse than v2's** (0.41 against 0.17 on the body sections; three sections are one
press short). A press now needs a free beat or half-beat a full flight after the one before, and a press that is not
needed is taken out; v2 could put a jump on any sixteenth. All 39 presses are needed (16 added, 23 from the route).

**The search's route on v3's pieces has more hold-only presses than on v2's** (10 against 5). This is the number
that speaks against v3 and it is reported, not gated: see §20.2 for why, and §20.6 for what would settle it.

### 20.4 The presses are on the music

`[VERIFIED 2026-12-20 same files]` Each press of the chosen pieces against the song, next to the share a random
moment of the section would reach:

| presses | n | within 35 ms of a beat (chance) | of a beat or half-beat (chance) | of an onset (chance) | of a strong onset (chance) |
|---|---|---|---|---|---|
| **v3, the builder's presses** | 39 | **84.6% (13.8%)** | **94.9% (27.7%)** | 74.4% (23.1%) | 25.6% (8.3%) |
| v3, added jumps only | 16 | 93.8% (13.8%) | 100% (27.8%) | 81.2% (22.8%) | 37.5% (8.7%) |
| v3, jumps the route asked for | 23 | 78.3% (13.8%) | 91.3% (27.7%) | 69.6% (23.4%) | 17.4% (8.1%) |
| v3, the search's presses on the same pieces | 39 | 43.6% (13.8%) | 46.2% (27.7%) | 35.9% (23.1%) | 12.8% (8.3%) |
| v2, the builder's presses | 41 | 14.6% (13.8%) | 19.5% (27.8%) | 22.0% (22.8%) | 2.4% (8.2%) |
| v1, the search's presses | 27 | 11.1% (13.8%) | 18.5% (27.8%) | 22.2% (23.2%) | 11.1% (8.2%) |

33 of the 39 presses are on a beat, 3 on a half-beat, 3 are orb presses in mid-jump (the only ones off the grid;
within 70 ms the half-beat share is 100%). Median distance to the nearest beat: 0.0 ms (v2: 131.8). This is by
construction, so the number proves the mechanism works and nothing more: **whether it feels on the music is a
question for a player.** Two cautions. sonora's beats lag the true onsets by about 18 ms (CLAUDE.md), and the
presses sit on the detected beats, not 18 ms before them. And to reach its beat a route event was moved by 120 ms in
the median and by up to 868 ms: the route's own timing is only loosely kept.

Even the search's free route lands on beats three times as often as chance on these pieces: the obstacles now sit
where a beat's jump clears them.

### 20.5 Thirty-three seconds of Pixelland, joined

`[VERIFIED 2026-12-20 scripts/wb_v3_report.py join (221 s) -> artifacts/generated/pixelland_wb_v3_30s/, copy in the
deliverables]` Eight sections, each built from the place the level so far leaves the player; in every section the
first candidate in the frozen order joined. The joined route is the builder's taps. 340 objects: 281 ordinary
blocks, 57 standard spikes, one yellow pad, one yellow orb; no object class unchecked in the game.

| | v2 preview (§19.5) | v3 preview |
|---|---|---|
| read back from the file and replayed past the goal | alive | alive (35 presses, none held longer than 4 ticks) |
| validator, band sm (its own search) | playable | playable |
| alive with every press as a 4-tick tap | no (dies) | yes |
| presses that only work held | 4 | 0 |
| taps under 17 ticks | 0 of 31 | 0 of 35 |
| tightest tap window | 191.7 ms | 187.5 ms (median 304.2) |
| `passes_playtest_checks` | false | **true** |
| presses within 35 ms of a beat (chance) | no closer than chance | 97.1% (13.5%) |
| ... of a beat or half-beat (chance) | | 100% (27.0%) |
| ... of a strong onset (chance) | | 28.6% (9.3%) |

34 of the 35 presses are on beats, one is the orb press. `sim_playable` true, `passes_playtest_checks` true,
`actual_player_feedback` unplayed: three separate statements. The search's own route through the same level also
replays past the goal.

What the picture shows (`preview_annotated.png`): from section 2 on, rows of low platforms with spike pairs between
them, a jump on every beat for four or five beats, then a rest at the section change. Shapes used: 17 steps up, 12
deck gaps, 4 steps down, one pad, one orb jump; no spike on bare ground made it into this level. It reads as one
idea repeated; it is denser and more regular than v2's preview, and less varied than a designed level.

### 20.6 What this decides

Nothing about defaults. Against the task's bars: alive with every press as a 4-tick tap on all ten sections and the
preview, no hold-only press and no tap under 17 ticks on the builder's route, beat and half-beat shares far above
chance, `passes_playtest_checks` true. Not gained: the press count (a little worse than v2), variety (two shapes
carry the preview), and the route's own timing (events are moved to beats).

Open, in the order they matter:

1. **A playtest of the two previews, A (v2) and B (v3)**, with `playtest_card.md`. Everything in §20.4 is a
   construction; only a player can say whether a tap on every beat with these shapes feels like the song.
2. Whether the gate should also ask the search's route for zero hold-only presses. It would reject most pieces of
   every builder so far; a better test is a search restricted to short taps, which does not exist yet.
3. Variety: the schedule prefers beats so strongly that half-beats and rests inside a section are rare; shapes
   follow the route's height, which mostly climbs.
4. The 18 ms beat lag, and sections whose stretch is mostly lead-in (unchanged from §19).

## 21. Real cube sections written as structures, drawn again from the words alone (TASK-015, 2026-12-20; local CPU only)

Why: §16 and §18 to §20 all ended at the same wall. The s7 grid draws lumps, and the hand-written builders draw a
few shapes over and over. Before anything is trained again, the thing to be learned needs a form that keeps what a
real section is made of. This task asks one question: **can a rated cube section be written as a short list of
structures, drawn again from that list alone, and still be the same section to play?** It is stage 1 of 3: no
training, no GPU, nothing uploaded, wired into nothing. **TASK-012 stays `HUMAN_INPUT_REQUIRED`; the next stage
(TASK-016) waits for an independent review of this one.** Files: `.agent-workflow/deliverables/TASK-015/`. Level
geometry stays in `data/learned/cube_struct_v1/` (git-ignored).

### 21.1 The sections (`scripts/cube_struct_audit.py`)

Source: the 8,554 cube sections screened in `runs/astra/cube_audit/` (read only), joined with the section dataset.
`[VERIFIED 2026-12-20 cube_struct_audit.py index, duplicates]`

| | easy | normal | hard |
|---|---|---|---|
| training rows, standard / other | 310 / 204 | 625 / 593 | 2,903 / 3,009 |
| validation rows, standard / other | 39 / 27 | 97 / 92 | 321 / 334 |
| training rows set aside as near-duplicates | 32 | 38 | 94 |
| training rows left (of them standard) | 482 (278) | 1,180 (589) | 5,818 (2,824) |

- "Standard" = 1x, normal size, normal gravity. All 8,554 rows joined and their signatures agree; no creator is in
  both splits (1,932 training, 244 validation creators).
- **Near-duplicates:** 403 pairs, 61 of them across the splits, in 89 clusters. The largest cluster has 93 sections
  from 72 levels and matches sections of the game's own first levels: remakes. Validation keeps its rows, the 164
  matching training rows are set aside. Mirrored or re-scaled copies are not found.
- **What is unknown stays unknown.** Stored rectangles are merged collision surfaces, so block borders and block
  scales of the source are `unknown`. A neighbouring section that was never played is `unknown`, not a rest (4,229 of
  8,554 sections before, 4,850 after). The stored `ms` is the smallest rounded window of the dataset build and may
  need a held button.
- **Clutter flag, advisory, used by nothing:** raised only when three things come together: small floating pieces the
  route never uses, abrupt size changes among them, and take-offs or landings that are blurred by such a piece or lie
  on a floor level for less than a block. Spikes, small pieces or varied sizes alone never raise it. Limits are the
  75th percentile of 90 training sections with a floor. Easy A and Easy B: not flagged; 90 other training sections:
  0 flagged; the opening of `pixelland_s7_direct_v1`: flagged (4 of 21 stretches, three of them the first 60 blocks).
  **The "blurred" part was redefined after it failed to react to that opening,** so the opening is a development
  case, not evidence; the 90 sections had no part in the limits, but a flag that never fires on them says nothing yet
  about how often it would be right. `[VERIFIED 2026-12-20 cube_struct_audit.py clutter]`

### 21.2 The words (`gdmaker/learned/cube_struct.py`)

- A section becomes a head (speed, size, gravity, entry height, length) and one phrase a structure, left to right.
  Solids are named by their part in the terrain (pillar, platform, stone, deck, ledge, overhead), objects by collision
  type, and a row of equal hazards is one phrase ("bed").
- A place is a grid step plus, when the grid is off by more than a tolerance, a fine offset in half units. Sizes are
  real sizes, never grid cells. A solid may say that it touches an earlier one, so that no gap opens between them.
- The renderer reads words only. Scenery more than six blocks above or below the original's route is left out and
  counted; so are object types seen fewer than five times in training.
- Left and right edges within 1.5 units of each other are drawn together outwards; heights are never touched. Two
  earlier rules that moved edges inwards or changed a top broke sections, Easy A among them.
- 114 object types; only 4 of them have been checked in the game. Everything below is about the simulator.

### 21.3 Which grid, chosen on training sections only (`cube_struct_eval.py study`, `study_report`)

182 training sections: Easy A, Easy B and 60 a band, half for choosing and half for confirming. For each, one fresh
search of the **original**; the same button presses are then replayed on the rebuilt section. A new route on the
rebuilt section never counts. Criteria were set before the study: survival and short taps 97% (each band 93%), solid
overlap and hazard match 93% (90%), both references survive.

| setting | same route survives, choosing / confirming half | 4-tick taps kept | solid overlap | hazard match | words, all sections | faithful |
|---|---|---|---|---|---|---|
| source coordinates (control) | 100% / 100% | 100% / 100% | 0.998 / 0.999 | 0.996 / 1.000 | 67,073 | yes |
| 30 units | 73.3% / 80.0% | 73.0% / 78.9% | 0.937 / 0.940 | 0.825 / 0.866 | 67,073 | no |
| 15 units | 82.2% / 92.2% | 83.2% / 93.3% | 0.968 / 0.968 | 0.978 / 0.987 | 67,073 | no |
| 30 units, offsets over 2 units written | 96.7% / 96.7% | 100% / 96.7% | 0.991 / 0.994 | 0.996 / 1.000 | 70,015 | no |
| 15 units, offsets over 2 units written | 95.6% / 97.8% | 98.9% / 96.7% | 0.989 / 0.993 | 0.996 / 1.000 | 69,170 | no |
| **30 units, offsets over 1 unit written** | **100% / 100%** | **100% / 100%** | 0.995 / 0.997 | 0.996 / 1.000 | 70,533 | **yes, chosen** |
| 15 units, offsets over 1 unit written | 98.9% / 100% | 98.9% / 100% | 0.993 / 0.996 | 0.996 / 1.000 | 69,807 | yes |

`[VERIFIED 2026-12-20 resolution_study.json]` A plain block grid breaks a quarter of real sections and a plain
half-block grid one in eight, as §14 and §15 of M5_REDESIGN found in another way. Writing the few offsets that matter
costs 5% more words and breaks none of the 180. So the block grid is right as a **language**, not as a rounding.

"4-tick taps" here means: a tap of 4 ticks at each tick where the button really did something on the original's route,
at the same ticks on both versions. Simply cutting each press of the route to 4 ticks was tried first and rejected: a
press held in the air and acting at the landing is lost that way, and 36 of 40 **originals** died on it. Both numbers
are in the files.

**Freeze.** `frozen_manifest.json` holds the SHA-256 of both scripts, the screened list, the joined sections and the
type table, the matching rules, the bars and twelve validation sections for pictures. It was written twice: the first
was void because a change of default values had altered the plain grids of the study (a unit test caught it). No
validation section had been run by then, and settings, rules, bars and picture sections are the same in both.

### 21.4 Held-out result: every bar met on the standard sections (`cube_struct_eval.py val`)

910 validation sections, no creator shared with training, the 457 standard ones first. One fresh search of each
original, then the same presses on the version drawn from words. `[VERIFIED 2026-12-20
reconstruction_val_summary.json; simulator only, nothing here was played]`

| 457 standard sections | all | easy (39) | normal (97) | hard (321) | bar, all / each band |
|---|---|---|---|---|---|
| original has a fresh verified route | 100% | 100% | 100% | 100% | 90 / 85% |
| the same route survives on the rebuilt section | 97.2% (444) | 94.9% (37) | 99.0% (96) | 96.9% (311) | 95 / 90% |
| 4-tick taps still work (447 originals where they do) | 98.9% | 100% | 100% | 98.4% | 95 / 90% |
| solid overlap near the route | 0.996 | 0.996 | 0.998 | 0.996 | 0.90 / 0.85 |
| hazard match, one to one | 1.000 | 1.000 | 1.000 | 0.9995 | 0.90 / 0.85 |

- The other 453 sections (other speed, small, upside down; no bar applies): 97.6% survive (442), taps 99.1%, overlap
  0.995, hazards 1.000.
- Easy has 39 sections: one more failure there moves the share by 2.6 points. Its 94.9% meets the band's bar of 90%
  and says little more.
- **Mechanics, standard sections:** pads 792 of 792, orbs 348 of 348, portals 597 of 597, hazards 11,795 of 11,823;
  the same pads and orbs are used in 450 of 456 sections; 3,320 of 3,321 landing places are kept where the player
  lives; 22,876 of 22,893 columns with a ceiling over the route keep it.
- The section that could not be written is a failure in the survival share. It has no shape or tap to measure, so it
  is missing from the other three shares; counted as zero there, every bar would still be met.

### 21.5 The 13 failures, and what was not changed

Each was rebuilt again with other settings, for diagnosis only. **Nothing was changed after validation was seen.**
`[VERIFIED 2026-12-20 scratch script on the 13 sections]`

| cause | sections | evidence |
|---|---|---|
| an offset of one unit or less was dropped | 6 | survives when every offset is written |
| edges drawn together (within 1.5 units) | 5 | survives in source coordinates without that step |
| entry height rounded to half a unit (169.4) | 1 | dies in every setting; the rounding is the only loss left `[ASSUMPTION]` |
| entry below the ground (-45) | 1 | the words have no negative height; four training sections have the same |

The training sample of 182 showed none of these: a fault in one section of forty is easy to miss there. The obvious
next setting (every offset written, no drawing together, signed entry height at a tenth of a unit) costs about 4% more
words by the training figures. It is a new setting: it needs its own training check and its own freeze, and these 457
sections have now been looked at.

### 21.6 Words for all 8,554 sections (`cube_struct_report.py extract`, `audit`, `summary`)

- 8,549 of 8,554 written and readable by the renderer; the 5 left out start below the ground (easy 1 of 580, hard 4 of
  6,567). 2,292 are kept whole, because the dataset's own presses die on replay and give no route to cut around.
  Only the 910 validation and 182 training sections were replayed after drawing; the rest were drawn, not played.
- Words a section: median 277, one in ten over 752, one in a hundred over 2,636, longest 17,479. Structures: median
  34, 95th percentile 131. The long ones are outlines made of dozens of slivers: the first easy picture that fails has
  3,772 words for 6.7 seconds.
- Training vocabulary: 1,349 words, 531 of them seen fewer than ten times; 27 of 909 validation sections hold a word
  training never had. 73,247 of 322,026 objects are of a type checked in the game.
- **The level's band says little about a section.** Required presses a second, median: easy 1.04, normal 1.04, hard
  1.05; tightest fresh window, validation: 163, 167, 163 ms; hazards a second 6.1, 6.7, 7.0. A model told only "easy"
  would learn next to nothing from it. `[VERIFIED 2026-12-20 dataset_audit.json]`

### 21.7 What this decides

- Yes: real cube sections survive being written as structures and drawn again, in the simulator, on creators no choice
  was based on.
- It does **not** show that a model can write such a list, that a new list would be playable or good to look at, or
  that anything here plays the same in the game. A copy that is faithful is the floor under a generator, not one.
- Before training (recommendation, not started): decide about the new setting of §21.5 on training sections; cap the
  length or leave out sliver outlines; give the model measured local difficulty instead of the level's band.

## 22. Learning Cube structures on the CPU (TASK-016, 2026-12-21)

The frozen NumPy model has 780,728 parameters. The fit, development and validation sets contained 3,244, 297 and 457 sections. One validation section could not be encoded. On the remaining 456, lower average negative log likelihood per word means better prediction.

| Training sections | 810 | 1,621 | 3,244 | Full n-gram baseline |
|---|---:|---:|---:|---:|
| Loss | 1.708 | 1.490 | 1.369 | 1.872 |

The full model won in each band. Predicting the second half from the real history scored 1.364 versus 1.404 with the history reordered and 1.745 with another section's history. This establishes contextual prediction. It leaves the quality of generated routes open.

Each of five arms used 36 matched requests. Of 36 full-model samples, 34 decoded, 24 decoded without a route, ten played and seven required input, accepted short taps and exited in Cube. Six of those seven met the 17-tick threshold. Three also used only game-checked object IDs by the audit's object counts (Easy 3 and 5, Normal 17). This is a preliminary screen only. Sample 24 triggered the near-copy rule and had no passing active route. Do not discard it from the denominator.

The n-gram yielded one basic pass, altered history nine, unrestricted sampling three and real sections 25. With only 36 requests per arm, generation has yet to show a gameplay advantage from the correct history. The model supplied the structures without inserted obstacles. The requested local difficulty uses a press-rate class, so this experiment does not establish learned music alignment.

Before a joined preview, diagnose the 24 search failures, then measure a frozen sampling policy on fresh Normal requests. Compare against baseline and altered history, retain failed attempts, reject near-copies and verify exits and landings. Keep TASK-017 conditional. See [full measurements](../.agent-workflow/deliverables/TASK-016/lm_eval_summary.md).

### 22.1 How it was built (`gdmaker/learned/cube_struct_lm.py`, `scripts/cube_struct_lm_eval.py`)

- **Words:** TASK-015's frozen `g30_fine1` words. Vocabulary: the 888 words seen at least twice in the fit sections, others are `<unk>` (40 validation words in 20 sections). The 13 header words (band, speed, phase, spawn height, length) are given and never scored.
- **Model:** a causal transformer with hand-written forward and backward passes in NumPy: 2 layers, width 160, 4 heads, feed-forward 640, rotary positions, 780,728 parameters. Two extra inputs: a learned class for band x local difficulty, and four numbers derived only from earlier words (blocks left, last solid top, gap, near the end). Local difficulty = the section's stored required presses a second, cut at the fit sections' terciles (0.83 and 1.24 a second); no press, time or route is a model input. `[VERIFIED 2026-12-20 tests/test_cube_struct_lm.py: finite-difference gradients with and without dropout, KV cache equal to the full pass]`
- **Data:** 3,244 fit sections (958 creators) and 297 dev sections (108 other training creators), no quarantined row, no shared creator with the 457 validation sections. Each epoch has the same number of sections of each band and at most 4 sections of one creator and band. 25% and 50% are nested subsets with the same mix.
- **Training:** Adam (weight decay 0.02), learning rate 3e-3 with warm-up and cosine decay, dropout 0.2, 4,000 steps of about 2,048 scored words for every share; the step that was best on dev is kept. 100%: 39 min, 50%: 26 min, 25%: 31 min on the 6-core CPU, OpenBLAS limited to 4 threads (faster here than 6), lowest free RAM 1.04 GB. Settings came from four 10-minute pilots on dev; dropout 0.2 itself was not piloted.
- **Baseline:** interpolated Kneser-Ney n-gram with the same band x difficulty class, best of 45 settings on dev (order 24, discount 0.98, class kept for 13 context words).
- **Sampling:** temperature 1.0, top_p 0.95, chosen on 18 dev headers per setting by a rule fixed beforehand; every arm except `lm_100_plain` uses it. Nothing is added, removed or drawn again: unreadable, never-ending and unpassable samples stay in the denominator. Settings and weights were hashed (`frozen_manifest.json`) before validation was scored.

### 22.2 Most failed samples die at their first block (entry diagnostic, 2026-12-21)

30 of the 180 samples had no route and a search that reached less than 10% of the section: `lm_100` 11, `lm_100_plain` 9, altered history 9, n-gram 1, real sections 0. Each was replayed from the start with the button released and with it held. `[VERIFIED 2026-12-21 a read-only replay of the saved samples; nothing was sampled or changed]`

| | Early failures (30) | Later failures (37) | Real sections (35) |
|---|---:|---:|---:|
| Dead within 2 blocks, released and held | 23 | 0 | 0 |
| A solid where the player appears | 11 | 2 | 0 |
| Died on a hazard (released) | 10 | 22 | - |

The model writes the first structures without placing them against the spawn height the header gives: a wall through the player, spikes at the starting spot, no floor under the cube. The same headers give the real sections no such trouble. Proposed next diagnostic, before a joined preview: count on every raw sample a solid overlapping the spawn, a hazard within one block of the spawn at the player's height, and death within two blocks for released and held input, beside the same counts on real sections. Two ways to act on it, for Gemini to choose: give the model the support the player starts on (TASK-015 keeps the platform under the feet from 30 units before the start) as context words, or sample the entry with a geometry check and report that yield apart from the raw one.

### 22.3 Reading the numbers

- "Good" (route, a required press, 4-tick taps, ends as a cube) does not include the 17-tick window: `lm_100` hard sample 35 passes with a 4 ms tightest window.
- The strict screen in Astra's cross-check (at least 70 ms, only game-checked object IDs, no near-copy flag) leaves the model 3 of 36 and the real sections 3 of 36. The ID part removes 22 of the 25 good real sections, so it is a safety screen, not a quality bar. The model's 3 are flat ground with spikes; 2 of the real 3 have platforms or pillars.
- The model's only good sample with solids and a window over 70 ms is Normal 14 (221 ms): floating steps over a spike floor. It shares 22% of its 8-word runs and a 43-word run with level 159932 section 13, which has the same idea; the near-copy rule does not flag it.
- The near-copy flag on `lm_100` hard 24 is a row of spike groups on flat ground: 9 picture windows and 5% shared 8-word runs. A simple pattern, not one section copied.
- The `real` arm writes the real sections through the model's vocabulary; real 11 holds a word seen only once in fit and became unreadable. Real sections are 25 good of 35 readable for that reason, not because the section is broken.
- With another section's history the model wrote as many good sections as with its own (9 against 7): context helps prediction (1.364 against 1.745) but not yet generation.
- The n-gram breaks early: 14 of its 29 unreadable samples break at the first word after the header or point before the first solid. It does not know where in the sentence it is.

### 22.4 What was tried on this model afterwards (TASK-016B to 016E, 2026-12-21)

Another agent (Astra) ran four CPU follow-ups on the frozen model; the records are [ASTRA_RUN.md](ASTRA_RUN.md) (016B), [016C](ASTRA_TASK_016C.md), [016D](ASTRA_TASK_016D.md) and [016E](ASTRA_TASK_016E.md). Their conclusions `[REPORTED those files]`: fine-tuning on the entry, on movement or on simulator feedback did not improve raw generation; choosing among several draws helps, but cannot rescue a request whose draws all fail; keep the original weights. TASK-017 below uses the original weights and best-of-16.

## 23. A joined preview drawn by the structure model (TASK-017, 2026-12-23)

**Result.** The first 33 s of Pixelland as a cube level in which every block, spike, pad and orb was written by `lm_100` (§22). All five sections found a candidate that passes every check, with no flat stand-in. The file replays past its goal, `passes_playtest_checks` is true in the simulator, and nobody has played it. It is sparse and not on the beat: 69% of the ride is on bare ground. `[VERIFIED 2026-12-23 scripts/cube_struct_lm_preview.py build; joined_report.json]`

Files: `artifacts/generated/pixelland_lm100_30s/` (level, report, pictures, `playtest_card.md`), copied to `.agent-workflow/deliverables/TASK-017/`. No GPU, no training, wired into nothing.

### 23.1 What the model did and what code did

- **The model** wrote 16 candidates for each of five sections (temperature 1.0, top_p 0.95, fixed seeds). Every request was the same header (Normal, 1x, start on the ground, 50 blocks) with a local difficulty of low, mid, mid, mid, high.
- **Code** threw away what failed, chose one candidate, moved it as a whole to its place in the song and left flat ground between sections. It added, moved and removed no obstacle; the report compares the written objects with the ones the words draw.
- **A candidate must:** end and be readable; stay in its slot; hold no portal; have a way through; survive with every press as a 4-tick tap; leave a cube standing on the ground when the next section begins; need a press; have no hold-only press and no tap under 17 ticks (70.8 ms); and be no near-copy of a training section (TASK-015's rule).
- **The choice** among those that pass: objects checked in the game first, then the most kinds of structure near the route, then floor heights, then required presses, then the lowest number.
- The slot, the length asked for and the ways of finding a route were settled on other seeds before the script was hashed (`frozen_manifest.json`). The build ran once.

### 23.2 Yield

| Section | Song | Passing of 16 | Chosen | What it holds | Taps | Shared 8-word runs with the nearest training section |
|---|---|---:|---:|---|---:|---:|
| 0 | 2.1-8.3 s | 3 | 1 | long low platform, blocks and spikes overhead | 1 | 5% |
| 1 | 8.3-14.5 s | 6 | 9 | orb over spikes, a deck, ten floating stones, a pad | 2 | 13% |
| 2 | 14.5-20.7 s | 6 | 12 | three pairs of spikes on flat ground | 3 | 7% |
| 3 | 20.7-26.9 s | 4 | 8 | six spikes on flat ground | 5 | 1% |
| 4 | 26.9-33.2 s | 7 | 13 | platform, then rising stones over a spike floor | 5 | 26% |

26 of 80 passed. Thrown away, by the first check failed: 20 no route, 10 a portal, 7 a tap under 17 ticks, 6 dead with 4-tick taps, 4 outside the slot, 2 never ended, 2 near-copies, 2 not standing at the end, 1 unreadable. The yield is not comparable with §22's 7 of 36: the request here is one easy header, and the checks differ.

### 23.3 Next to the rule-built preview

| | `pixelland_wb_v3_30s` (§20) | `pixelland_lm100_30s` |
|---|---:|---:|
| Objects (blocks) | 340 (281) | 113 (66) |
| Required taps | 35 | 16 |
| Tightest tap window (median) | 187.5 ms (304.2) | 79.2 ms (145.8) |
| Taps within 35 ms of a beat (chance) | 97% (14%) | 12% (14%) |
| Within 35 ms of a beat or half-beat (chance) | 100% (27%) | 31% (27%) |

Both: alive with 4-tick taps, no hold-only press, no tap under 17 ticks. The model has no audio input; its taps meet the beat as often as chance.

### 23.4 What the pictures show

- **Much of what the model draws is not played.** The player stands on 7 of its 25 solid structures. In section 1 the route drops off the deck and runs on the ground under the floating stones: 7.2 s without a tap (from 9.7 s). Passing every check does not mean the drawn structure is used; Astra saw the same (016C, 016D).
- **The empty ground is mostly the model's own.** It leaves 8 to 24 blocks before its first structure in the chosen sections; code adds 10 to 26 blocks of run-up (26 is the song's lead-in).
- **Sections 2 and 3 are spikes on flat ground.** Every candidate of theirs with more structure either failed or used an object nobody has checked in the game; the choice rule puts checked objects first. Section 2's candidate 15 had ten pillars, nine taps and six heights, but used object 39; it also shares a run of 78 words, nearly half of what it holds, with one training section.
- **Section 4 is the best one and the closest to a source:** 26% of its 8-word runs and a run of 37 words are shared with level 159932 section 13, which has the same rising stones over spikes. The near-copy rule does not flag it.

### 23.5 For the next step `[ASSUMPTION: untested]`

The cheapest gains need no training: count how much of the drawn structure the route uses, and prefer candidates where it is high; check object 39 in the game, which opens the richer candidates. Whether a larger model is worth GPU time should wait for the developer's playtest.
