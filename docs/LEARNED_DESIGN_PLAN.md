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
