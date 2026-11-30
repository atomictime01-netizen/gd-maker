# M5 redesign: a learned section generator

Status: **approved by the developer on 2026-11-26. Step 1 is passed (sections 13 to 15). Step 2 is done (section 16): measured on the game's own Stereo Madness, the tap limit of the `sm` band is 70 ms, not 45, and timing windows are now measured along a comfortable way of playing, not along the search's path. Step 3 is under way (section 17): the section dataset `s1` is being built (about two days of machine time). Step 4 (run A) ran on 2026-11-27 as a reduced run on a Kaggle CPU: the loss falls, but only 19% of samples are well-formed and none is a beatable section that needs a press, so its decision point is not met (section 17; MODEL_DESIGN "Results per run"). The next step waits for the developer.**

Labels as elsewhere in this repo: `[VERIFIED <date> <how>]`, `[REPORTED <source>]`, `[ASSUMPTION]` (with how it will be tested).

## 1. Summary

- **Today** the generator copies short pieces of real levels and arranges them by rule. Nothing in it is learned. The result is beatable and on the beat but plainer than Stereo Madness.
- **Proposed:** train a model on whole *sections* of rated levels. It writes a new section when told the game mode, speed, difficulty and, the key point, **where the jumps should fall**. The jump positions come from the song. The simulator then keeps only sections that are beatable with jumps on those hits.
- **Unchanged:** music analysis, the section plan, the simulator and validator, the exporter. The copy-based terrain mode stays as the fallback when the model has nothing good to offer.
- **First decision point** is cheap: three measurements on data we already have (section 9, step 1). If they come out badly, the plan changes before any GPU time is spent.

## 2. Why the current approach has run out

| What was tried (2026-11-26) | Outcome | Evidence |
|---|---|---|
| Single real pieces on flat ground (p1, f1) | varied, but as sparse as the baseline: 20 to 32 gameplay objects per 100 blocks against 382 in real levels | MODEL_DESIGN "Results per run" |
| A small model that invents single pieces (g1) | 31% of its pieces are beatable; the level using them was rejected by the developer as random geometry | RESEARCH §2.19, §2.20 |
| Runs of consecutive real pieces on built floors (t1) | 88 objects per 100 blocks; still plain; three pre-set measures fail | RESEARCH §2.21 |
| The same from rated levels only (r0 pilot) | no richer: what survives the filters is the simplest part of a rated level | RESEARCH §2.22 |

**Why copying stalls.** A copied piece is only usable if every object in it can be handled, so each restriction multiplies with the others: 11 object classes, no moved objects, at most 16 blocks wide, playable on its own from a flat run-up. In the rated pilot these threw away 5,807, 3,008 and 1,670 candidate pieces `[VERIFIED 2026-11-26 runs/m5_mine_r0.log]`. Loosening them one at a time is what made the last day feel circular.

**What a model changes.** A model does not need a piece to be reusable as it stands. It needs many examples of what rated gameplay looks like, and it writes something new in that style. Unsupported details in the examples (a block type, a moving decoration) can be simplified in the training data without making the example worthless.

## 3. Goal of M5, restated

**Done means:** for a song, the model-based generator produces levels that

1. the simulator beats, with every required tap inside the `sm` limits (what Stereo Madness asks);
2. have their taps on the song's hits (D-012);
3. are closer to rated levels of the same star range than terrain mode is, on the measures of section 8;
4. are not copies of training levels;
5. the developer, playing them, judges to look and play like a made level.

**Not in M5:** decoration and colour, triggers and moving objects in the output, dual mode, difficulty controls beyond a coarse star range (M6), any web service (M7, M8).

## 4. Data

### 4.1 Sources

- **Only rated levels.** `2026_50k_rated` (53,183 levels, all 39 files on disk) plus the rated levels of the `2024_300k` files we have. The rebuild running now reads 50,118 rated classic-mode levels after removing platformer levels and repeats `[VERIFIED 2026-11-26 runs/build_dataset_r1.log, first line]`.
- **Popularity** is kept as a field (downloads, likes, featured, epic), not only used as a cut. The first cut stays at 10,000 downloads `[ASSUMPTION; the lower quartile of rated levels is 16,418]`. Featured and epic levels can be weighted up later.
- **What rated levels are like** `[VERIFIED 2026-11-26, 3,698 levels of the pilot dataset r0]`:
  - median length 65 s; median 6,800 gameplay objects per level, about 100 per second;
  - 73% of gameplay objects are solid blocks, 21% hazards, 4% slopes, under 2% pads, orbs and portals together;
  - time by mode: cube 37%, ship 20%, ball 12%, UFO 10%, wave 8%, spider 7%, robot 6%;
  - 43 object classes cover 95% of all gameplay objects, 89 cover 99% (of 185 seen);
  - half of all gameplay objects (median 49%) are in a group that some trigger moves;
  - stars: mostly 4 to 9; only 6% of levels are easy or normal (2 to 3 stars).

### 4.2 The unit is a section, and eligibility is judged per section

A level is not thrown away because one part of it uses something we cannot handle. Each level is cut into **sections**: stretches in one game mode, one speed, one gravity and size, split further so that none is longer than about 16 beats of travel. Each section is kept or dropped on its own.

| A section is dropped when | Why |
|---|---|
| it is in dual mode | the simulator does not model dual |
| a trigger that changes the rules is active in it (gravity, teleport, time warp, touch or collision logic) | the stored layout is not the gameplay |
| it has objects under rotate, follow, scale, area or keyframe triggers that the player can touch | the simulator cannot follow them `[VERIFIED gd-levelgen code read, CLAUDE.md]` |
| it has slopes | not on our list of placeable objects yet; revisit after the first model |

Everything else is kept, including sections whose objects are moved by plain move and toggle triggers, after the next step.

### 4.3 Moved objects: use where they end up

Many creators park objects off-screen and slide them into place before the player arrives. The simulator already runs move and toggle triggers. For each such object we take its position **at the moment the player reaches it**. If it is still moving while the player is within reach, the section is dropped; otherwise the object is treated as static at that position. `[ASSUMPTION: this recovers a large share of the 49%; measured in step 1]`

### 4.4 What is stored per section

- the level's ID, stars, downloads, game version (for weighting, splits and the originality check);
- mode, speed, gravity, size at entry; floor height at entry and exit;
- the **collision map** (section 5.1);
- pads, orbs and portals with their type and position;
- the **jump list**: where a player has to press, from the simulator (section 6), or "unknown" when the simulator cannot play the section;
- simple measured labels: objects per block, share of hazards, tightest tap.

### 4.5 Splits and reference sets

- Train, validation and test **by creator**, as now, so one creator's levels never sit on both sides.
- **Reference set A:** the validation sections, grouped by star range, for the "how close to real levels" measures.
- **Reference set B:** a decoded copy of Stereo Madness and of two or three other official-style levels found in the data, measured once with our validator. This fixes the floor for what "beginner level" means in numbers. `[Not done yet: today the 45 ms limit rests on the triple spike alone]`

## 5. Representation

### 5.1 The collision map (SUPERSEDED 2026-11-26 by rectangles, section 15: it lost gameplay in the step 1b test)

Rated levels have about 100 gameplay objects per second, most of them blocks that only build up a shape. Writing those one by one is wasteful and is what made the first model's output look like loose parts.

Instead a section is drawn on a grid of **half-block cells** (15 by 15 units). Each cell is empty, solid, or hazard. The grid records what the player can collide with, not which of 185 block skins was used. Pads, orbs and portals are kept as separate marked points because their exact type and place matter.

- **Why half blocks:** slabs and half spikes are half a block high, and 56% of objects do not sit on the full-block grid in x `[VERIFIED 2026-11-26 r0]`.
- **What is lost:** positions finer than half a block, and the look of the blocks. `[ASSUMPTION: gameplay survives this rounding. Test in step 1: redraw real sections from their map, run the simulator on both versions, and compare the jump lists]`

### 5.2 From grid to tokens

The model reads and writes a section column by column, left to right. A column is written as its solid and hazard stretches from the floor up ("solid rows 0 to 3, hazard row 4"), heights counted **relative to the floor at the section's entry**, so that the same shape at different heights looks the same to the model.

- Expected length: a handful of tokens per column, so 16 beats at normal speed (about 170 columns of half blocks) comes to roughly 1,000 to 2,000 tokens. `[ASSUMPTION; measured in step 1. If it is much more, columns are merged where neighbours repeat]`
- The model's working window must hold one section plus the tail of the previous one, so that sections join up.

### 5.3 What the model is told (conditioning)

In front of every section:

| Field | Values | Where it comes from when generating |
|---|---|---|
| mode | cube, ship (later ball, UFO, robot, spider, wave) | the plan |
| speed | 0.5x to 4x | the plan |
| star range | easy/normal, hard, harder, insane | the user's difficulty choice (coarse in M5) |
| density | low, medium, high | loudness and busyness of the music |
| entry and exit floor height | rows | the previous and next section |
| **jump rhythm** | where presses fall, in beat fractions from the section start | the song's chosen hits |

## 6. The jump rhythm: how music gets in

**The finding that forces this design:** real levels do not follow their songs closely enough to learn sync from level and song pairs (median lift 0.007 against a bar of 0.10, 289 songs) `[VERIFIED 2026-11-26 RESEARCH §2.16]`. So a model cannot be given audio and be expected to learn sync.

**The way round it:**

1. **Training.** Run the simulator through each real section and record where a player has to press (the jump list, with the timing windows we already measure). Train the model to write the section *given* that list. It learns "for presses at these moments, layouts like this fit".
2. **Generating.** The planner picks the hits of the song, exactly as it does today. Those hits are handed to the model as the jump list.
3. **Checking.** The simulator plays the generated section. It is kept only if it is beatable inside the `sm` limits and the presses it needs fall on the requested hits within the D-012 tolerance.

- For ship and wave there are no discrete presses; those sections are conditioned on density and corridor width instead and judged structurally, as today.
- **Main risk:** the simulator cannot play a large share of rated sections, so too few have a jump list. Sections without one are still used, with the rhythm marked "unknown", so the model learns layout from all of them and rhythm from the playable ones. `[ASSUMPTION: enough playable sections exist; counted in step 1]`
- **Second risk:** the simulator's path is one of many. A section may allow other press patterns than the one recorded. That is acceptable for training (the recorded one is a valid one) and is checked again at generation.

## 7. Model, training, generation

### 7.1 Model

A decoder-only transformer, the same kind as the piece model of run g1, larger: about 8 layers, width 384, in the order of 15 million weights. `[ASSUMPTION: sized to train inside a free Kaggle session; the first run decides]`

Why this kind: it reads conditions as a prefix, writes left to right as a level is played, and the grammar of a column can be enforced while sampling, as in g1.

### 7.2 Training plan and budget

| Run | Data | Purpose | Budget |
|---|---|---|---|
| A | cube sections of 2,000 levels | does the loss fall, are samples well-formed, how many tokens per second can a T4 process | under 30 minutes |
| B | all eligible cube sections | first real model | at most 2 GPU-hours; a longer run needs the developer's OK (CLAUDE.md) |
| C | ship added, then the other tap modes | only if B clears its bars | decided after B |

All on the developer's Kaggle account through the CLI, private dataset and notebook, as in run g1. The training file holds collision maps and jump lists, no level IDs.

### 7.3 Generating a level

1. Song → analysis → plan (modes, speeds, hits), as today.
2. For each section: write the conditions, sample several candidates (start with 8).
3. Turn each candidate's collision map into objects: plain blocks, slabs and spikes from the allow-list. Solid areas are filled, so nothing floats by construction.
4. Simulate. Keep candidates that are beatable in the `sm` limits with presses on the requested hits. Among those, prefer the one closest to the requested density.
5. If none passes, sample again with fewer requested presses; after a fixed number of tries use terrain mode for that section.
6. Join sections, validate the whole level, measure sync, export.

The purpose rule of the developer's review holds automatically for blocks (a filled shape is surface or wall). For hazards the existing purpose test is applied to the result: a hazard group whose removal changes nothing is removed.

## 8. Evaluation, fixed before training

**The benchmark does not change between runs.** A generator version is compared on exactly this:

- **Songs:** RAIZHELL, Werq, Volatile Reaction, Pixelland, Synthetic 128; seed 0; star range "easy/normal"; band `sm`.
- **Compared against:** baseline v4, terrain from rated levels (run r1, once the rebuild is done), and reference sets A and B.

| # | Measure | How | Bar for the model-based generator |
|---|---|---|---|
| 1 | Playability | whole level through the validator, band `sm` | 5 of 5 levels playable (sm) |
| 2 | Music sync | D-012; also the largest single offset | 5 of 5 synced; no tap further than 50 ms from its hit |
| 3 | No empty stretch | `metrics.empty_stretches` | at most 4.0 s in every level |
| 4 | Raw pass rate | share of sampled sections that are beatable in `sm`, before any selection | reported; at least 30% for run B to count as working (run g1: 31% for small pieces) |
| 5 | Rhythm control | of the beatable samples, share whose presses match the requested hits | reported; at least 25% `[ASSUMPTION; first number of its kind]` |
| 6 | Density | gameplay objects per 100 blocks in cube sections | closer to reference set A (same star range) than terrain r1 |
| 7 | Shape | distance between height distributions of collision cells, generated against reference A | closer than terrain r1 |
| 8 | Variety | distinct column patterns per 100 blocks; share of a level made of its single most repeated 8-block window | closer to reference A than terrain r1 |
| 9 | Originality | longest stretch of a generated section that matches any training section cell for cell | under 8 blocks in at least 95% of sections `[ASSUMPTION: threshold reviewed after run B]` |
| 10 | Floor of difficulty | tightest tap and longest spike run, against reference B | no harder than Stereo Madness for the "easy/normal" range |
| 11 | In-game | the developer plays at least two levels with the checklist | beatable, fair, and "looks like a made level" |

- Measures 6 to 8 are computed on **collision maps** for generated and real levels alike, so block skins and decoration do not distort them. This replaces the height measure of 2026-11-26, which one overflow bin dominated.
- Results go into MODEL_DESIGN "Results per run", including the failures, as before.

## 9. Order of work and decision points

| Step | What | Result that decides the next step | Rough time |
|---|---|---|---|
| 1 | **Three measurements on data we have** (after the rated rebuild): (a) share of rated sections that stay eligible, with and without settled positions; (b) share of eligible cube sections the simulator can play, so that a jump list exists; (c) does a section redrawn from its collision map play the same; tokens per section | (a) and (b) together must leave at least about 20,000 cube sections with a jump list `[ASSUMPTION for a useful first model]`; (c) at least 90% of redrawn sections keep the same number of presses. **If not: stop and report.** | half a day, CPU only |
| 2 | Reference set B: measure a Stereo Madness copy and the other official-style levels | the `sm` limits are confirmed or corrected | 1 hour |
| 3 | Section dataset and training file; unit tests for cutting, map round trip, tokens | — | 1 day |
| 4 | Run A on Kaggle | loss falls; samples are well-formed | 1 hour |
| 5 | Run B; sample; simulate; measures 4 and 5 | **bars 4 and 5 met → continue. Not met → report with the failure analysis; terrain mode stays the generator** | half a day |
| 6 | Generator integration, five songs, full table | measures 1 to 10 | 1 day |
| 7 | Developer plays two levels | measure 11 | — |

Each step ends with a short written result. Nothing after a failed decision point is started without the developer saying so.

## 10. Risks

| Risk | Likelihood | What it would look like | Answer |
|---|---|---|---|
| Too few rated sections can be simulated, so few jump lists | medium | step 1 (b) well under the bar | train layout on all sections and rhythm on the playable ones; or relax to unrated but popular levels for rhythm only (developer's call) |
| The half-block grid changes how sections play | low to medium | step 1 (c) fails | quarter-block grid for hazards only; or keep exact x for hazards as extra tokens |
| The model's sections are beatable but bland | medium | measures 6 to 8 not better than terrain | more data weight on featured levels; larger window; this is the main thing run B is for |
| The model memorises training sections | low to medium | measure 9 fails | creator-level splits are already in place; dropout; reject near-copies at generation |
| Rhythm control is weak | medium | measure 5 low | more candidates per section (costs time); train longer on sections with a jump list |
| Free compute is not enough | low | run B cannot finish inside the budget | smaller model first; ask the developer before any longer run |
| Simulator and game disagree on new block shapes | low | a level beatable in the simulator fails in the game | output uses only allow-listed objects; developer playtest (measure 11) |

## 11. What stays, what is retired

- **Stays:** `gdmaker.music`, `gdmaker.plan`, `gdmaker.sim`, `gdmaker.validate`, `gdmaker.sync`, export; the purpose test; terrain mode as fallback and as the comparison.
- **Reused in a new role:** the cutter's region and floor logic (to cut sections), the measurement code (to make jump lists), the Kaggle workflow.
- **Retired from the generator, kept in the repo for comparison:** single-pattern placement (p1, f1) and the piece model (g1).

## 12. Decisions needed from the developer

1. **Approve this direction:** a model that writes new sections in the style of rated levels. This reverses "reproduce, do not invent" for the generator itself; reproduction remains the fallback.
2. **First scope:** cube and ship only, other modes after run B. Or all tap modes from the start (more data preparation before the first result).
3. **Popularity cut:** keep 10,000 downloads, or raise it, or featured levels only.
4. **Compute:** runs A and B as budgeted above on your Kaggle account; private upload of the training file (collision maps and jump lists, no level IDs).
5. **Point 3 of the refinement instructions** of 2026-11-26 is still missing (the message ended at "3. Introdu"). If it concerns how levels should be built, it belongs in section 7.3.

## 13. Step 1 result (2026-11-26): bars not met as measured; (b) and (c) need a better method

`[VERIFIED 2026-11-26 runs/m5r_step1/20261126-124800 (a), runs/m5r_step1/20261126-133901 (b, c); scripts/m5r_step1.py --shards 8 --per-shard 30 --near-s 0.5 --tolerance 7.5 --time-limit 45]` Sample: 240 rated levels with at least 10,000 downloads from 8 of the 39 files; 4,781 sections of at least 1 s; 16,073 s of gameplay. The full set has 44,172 such levels.

### (a) Eligible sections

| Definition | Share of sections |
|---|---:|
| no moved object at all | 11.8% |
| moved objects settled, strict (still for 0.75 s, no shift) | 16.9% |
| moved objects settled, looser (still for 0.5 s, shift up to 7.5 units; objects that never enter the map ignored) | **22.0%** (21.1% of the seconds) |

- By mode (looser definition): cube 24.9%, spider 26.0%, ball 23.6%, robot 23.4%, ship 22.1%, UFO 14.2%, wave 9.2%.
- Per level: 1.96 eligible cube sections, 6.4 s of eligible cube gameplay. Over the full set: about 87,000 eligible cube sections, about 78 hours.
- Sections lost to one reason alone: object moving while the player is near 736 (15%); slope 669 (14%); rotate/follow/scale/area/keyframe 345 (7%); rule-changing trigger 177 (4%); dual 44 (1%).
- **Slopes are the cheapest gain:** the simulator models them; they are excluded only because the grid cannot draw them. With slope cells eligibility would be about 36%.
- Tokens: median 140 per eligible section, 476 at the 90th percentile, 66 per second of gameplay. Well inside the planned window.

### (b) Sections the simulator can play

Method used: one search over the **whole level** (45 s limit), then count the eligible sections the found path got through.

| | |
|---|---:|
| Search verdicts on 240 levels | fail 126, unknown 100, pass 14 |
| Share of a level the search reaches | median 10%, mean 20% |
| Eligible cube sections the path got through | 22.3% |
| Cube sections with a jump list per level | 0.44 |
| Extrapolated to the full set | **19,325** (bar: about 20,000) |

- **The count is just under the bar, and what was counted is poor:** the sections reached are the first ones of each level. Their median length is 0.57 s, and 217 of 272 need no press at all. As training material for jump rhythm they are close to worthless.
- **Why the search gets no further:** in 194 of the 240 levels it stops inside a section that is not eligible anyway (slope 67, object moving while the player is near 49, rule-changing trigger 39, rotate/follow/scale triggers 33, dual 6). Only 32 stop inside an eligible section. The first ineligible section starts, at the median, right at the start of the level. So this method measures "how early does a level contain something we exclude", not "can the simulator play the eligible sections".
- **Verdict:** bar not met, and the method cannot answer the question. The eligible sections must be simulated **one by one**, each started at its own entry height (the simulator has a spawn-height setting in both engines `[VERIFIED gd-levelgen sim/fast.py:216, sim/collide.py:167]`).

### (c) Does the redrawn level play the same

Method used: the whole level redrawn from its grid, searched again, required presses per section compared.

| | |
|---|---:|
| Sections of at least 1 s reached in both versions (tap modes) | 139 |
| Same number of required presses | **76.3%** (bar: 90%) |
| Within one press | 85.6% |
| All reached sections, including shorter ones: same number | 332 of 374 (89%) |
| Levels where the redrawn version is searched at least as far | 69.6% |

- **Bar not met.** In about a quarter of the compared sections the half-block grid changes the number of presses.
- **Caveats:** only 139 sections could be compared, all from the first tenth of their levels, and the two searches may pick different routes. The redrawn level also differs outside eligible sections (moving objects removed), which cuts its search short for unrelated reasons.
- **Verdict:** bar not met; evidence thin. Re-measure per section, and with hazards kept at their exact place instead of snapped to the grid, to see whether solids or hazards cause the difference.

### What this means

- **No training yet.** The redesign's own rule applies: a failed decision point stops the plan until the developer says how to go on.
- **Not a verdict on the idea:** (a) shows enough eligible material (about 87,000 cube sections). (b) and (c) failed to measure what they were meant to, because a rated level almost always contains something excluded early on, and one search over the whole level stops there.
- **Proposed step 1b** (half a day, CPU only): simulate each eligible section on its own, started at its entry floor height, original and redrawn; count sections with a non-empty jump list; compare presses per section; try exact hazard positions. Same bars as before.
- **Also learned:** only 2,566 of the 50,109 rated levels are easy or normal (2 to 3 stars) `[VERIFIED 2026-11-26 data/processed/r1/stats.json]`. The first model will mostly see hard to demon gameplay; the star-range condition and the simulator filter have to do the work of keeping output beginner-friendly.

## 14. Step 1b result (2026-11-26): (b) met, (c) failed

`[VERIFIED 2026-11-26 runs/m5r_step1b/20261126-143948; scripts/m5r_step1b.py --shards 8 --per-shard 30 --rated-popular-levels 44172]` Same 240 levels as step 1. Each eligible section of at least 1 s in a tap mode (810 sections: cube 470, ball 133, robot 78, spider 74, UFO 55) was made a level of its own, started at a guessed entry height, and searched (10 s limit). 11 minutes with 4 workers.

### (b) Can the simulator play the eligible sections: yes

| | |
|---|---:|
| Sections the simulator plays | 680 of 810 (84%); cube 81%, ball 96%, spider 96%, UFO 80%, robot 71% |
| Entry height that worked | first guess 530, second 92, third or later 58 |
| Played sections that need no press at all | 325 (48%) |
| Cube sections played **and** needing at least one press | 173, that is 0.72 per level |
| Extrapolated to the 44,172 rated, popular levels | **31,841 cube sections with a jump list, about 26 hours** (bar: about 20,000) |

- **Bar met.**
- **What that material is like:** short (median 2.2 s; a tenth under 1.2 s, a tenth over 5.5 s) and hard: 171 of the 173 come from levels of 4 stars or more, 37 from demons. Easy and normal levels contribute almost nothing.
- **Caveat:** the entry height is a guess (portal height, then floors, then the ground). A section that only works when entered mid-jump is counted as not playable; one that works from a floor the real player never stands on is counted as playable.

### (c) Does a section redrawn from the half-block grid play the same: no

Of the 680 sections played in their original form:

| | Hazards snapped to the grid | Hazards at their exact place |
|---|---:|---:|
| Still playable after redrawing | 91% | 88% |
| Same number of required presses | 65% | 69% |
| The original's own inputs survive | 74% | 74% |
| **Same number of presses, among sections that need presses** | **38%** | **47%** |

- **Bar (90%) clearly missed.**
- **The grid makes sections easier, not just different:** mean required presses fall from 1.55 to 1.11; 141 sections lose presses, 40 gain. The number of sections needing a press drops from 305 to 217.
- **Likely cause** `[ASSUMPTION, from the rule and the object statistics; not isolated yet]`: a cell counts as solid only when blocks cover at least half of it. Thin pieces such as the outline blocks (30 by 1.5 and 30 by 3 units), which are among the most used objects in rated levels and form many of their surfaces and edges, cover a tenth of a cell and vanish. Blocks off the half-block grid (56% of objects in x) move by up to 7.5 units. Keeping hazards exact recovers only part (38% to 47%), so solids are the larger share.
- **What it would mean to ignore it:** measuring the jump list on the redrawn version instead would be self-consistent, but leaves about 19,900 cube sections with presses (17 hours), just under the bar, and trains the model on gameplay that is systematically blander than the real levels. That defeats the purpose.

### Verdict and proposal

- **Stop rule applies again:** no training.
- **The idea survives, the representation does not.** There is enough playable, eligible material ((a) and (b)). The half-block collision grid of section 5.1 does not preserve it.
- **Proposed step 1c** (a few hours, CPU only): replace the cell grid by **exact rectangles**. Touching solids are merged into rectangles and written with their real edges, rounded to 2.5 units; hazards, pads, orbs and portals keep their class and place. Then repeat (c) with the same 90% bar, and count tokens again. If rectangles also fail the bar, the fallback is to write objects one by one (longer sequences, known to be exact).
- **Unchanged decisions:** rated sources, the `sm` limits, cube first.

## 15. Step 1c result (2026-11-26): rectangles with half-unit edges pass; step 1 is passed

`[VERIFIED 2026-11-26 runs/m5r_step1c/20261126-152354 (steps 2.5 and 5), runs/m5r_step1c/20261126-153448 (steps 1 and 0.5); scripts/m5r_step1c.py]` Same 240 levels, same per-section method and same bar as step 1b. Solids are merged into rectangles with their real edges (`sections.merge_rectangles`, `sections.sub_level_rect`); everything is rounded to a chosen step.

| Rounding step (units) | Redrawn section still playable | **Same number of presses, among the 354 sections that need presses** (bar 90%) | The original's own inputs survive (same sections) | Mean required presses, original → redrawn |
|---|---:|---:|---:|---:|
| half-block grid (step 1b) | 91% | 38% | 54% | 1.55 → 1.11 |
| rectangles, 5 | 97.2% | 80.2% | 53% | 1.63 → 1.62 |
| rectangles, 2.5 | 98.5% | 86.2% | 61% | 1.66 → 1.66 |
| rectangles, 1 | 98.7% | 87.6% | 84% | 1.68 → 1.67 |
| **rectangles, 0.5** | **98.7%** | **90.7%** | **86%** | 1.68 → 1.69 |

- **Bar met at a step of 0.5 units**, narrowly. The drift towards easier gameplay is gone at every step.
- **About 91% looks like the ceiling of this test,** not of the representation: at 0.5 units the geometry is all but identical, yet 9% of sections still differ in their press count. Remaining causes `[ASSUMPTION, not separated]`: two searches may take different routes through the same section; merged rectangles lose the one-way flag of platforms.
- **Decision: the representation is rectangles with edges on a 0.5-unit grid.** This replaces section 5.1 (collision map) and 5.2 (column tokens).

**What a section looks like in this form** (675 playable sections) `[VERIFIED same runs]`:
- median 12 rectangles and 18 hazards; a tenth of the sections have more than 79 rectangles or 94 hazards;
- one rectangle stands for 4.1 solid objects on average;
- **tokens:** a coordinate on a 0.5-unit grid needs two tokens (which block, where inside it). That gives 8 tokens per rectangle and 5 per hazard, pad, orb or portal: median 301 tokens per section, 1,113 at the 90th percentile, 170 per second of gameplay; 4% of sections exceed 2,000 tokens and would be left out or split.

**Step 1 as a whole: passed.**

| Question | Answer | Bar |
|---|---|---|
| (a) eligible material | 22% of sections; about 87,000 cube sections | enough for (b) |
| (b) playable by the simulator, with at least one press | about 31,800 cube sections, 26 hours | 20,000: met |
| (c) representation keeps gameplay | 90.7% with half-unit rectangles | 90%: met |

**What it costs to build the full section dataset** `[ASSUMPTION from the timing of these runs]`: cutting, settling and simulating took about 14 processor-seconds per level here (with the redraw checks, which production does not need, and 10 s search limits). With a 3 s limit and no redraw checks, about 8. For 44,172 levels that is roughly a day on this PC with 4 to 5 workers. It can run in chunks and be resumed.

**Things step 1 showed that the model design must take into account:**
- sections are short (median 2.2 s for cube sections with presses), so the model's window should hold several consecutive sections of a level, not one;
- half of the playable sections need no press; they are needed too (the stretches between jumps), but the jump-rhythm condition is only informative on the other half;
- the material is hard: almost nothing comes from easy or normal levels. Beginner-friendly output will depend on the star-range condition, the simulator filter and the `sm` limits, and may need the easy levels weighted up;
- slopes cost 14% of sections and are the first extension to consider.

## 16. Step 2 result (2026-11-26): the `sm` limits corrected on the real Stereo Madness

`[VERIFIED 2026-11-26: Resources/levels/1.txt, 2.txt, 3.txt of the installed game, read in place; runs/validate/official/1_report.json; data/sections/ref_official; tests/test_metrics_playability.py]`

**Source.** No copy from the dataset was needed: the game keeps its own levels in `Resources\levels\<n>.txt`, in the dataset's format. Level 1 is Stereo Madness.

**First result: our own measure failed the game's first level.** The whole level passes the simulator (84.7 s, cube 70%, ship 30%). But of its 77 required cube taps, 34 measured under 45 ms, many at 17 ms.

- **Cause 1, where the search lands.** On the staircase of slabs (four blocks apart, each one block higher) the search's path lands on the last 5 units of every slab, which leaves 4 ticks for the next jump. `timing_windows` measured each press with all others fixed where the search put them.
- **Cause 2, one-tick presses.** The search presses for a single tick. A player holds the button on such a staircase and the cube jumps as it lands (CLAUDE.md gotcha). A one-tick press in the air is simply lost.
- **A plain "centre every press" pass makes it worse:** on that staircase each jump travels 118 units and the slabs are 120 apart, so centring halves the window at every step.

**Fix: `gdmaker.playability.comfortable`.** Presses are gone through from left to right. Each is moved to the middle of the widest range of moments that keep the player alive up to the next press; the next one is measured from the state that results. In cube mode a press may start in the air and be held until the jump. If a choice leaves the next press with no working moment (a jump that then misses its orb), the search's own moment and the quarter points are tried. Flying parts keep their inputs. The validator's timing check uses it (`boundaries.check_timing`).

| Level (official) | Cube sections played | Required taps | Tightest three (ms) | Median (ms) |
|---|---:|---:|---|---:|
| 1 Stereo Madness, whole level | - | 77 | 71, 88, 142 | 392 |
| 1 Stereo Madness, by sections | 8 of 9 | 65 | 71, 75, 88 | 388 |
| 2 Back On Track, by sections | 10 of 10 | 83 | 75, 75, 117 | 408 |
| 3 Polargeist, by sections | 8 of 10 | 89 | 54, 54, 71 where re-timing worked | 250 |

- **The tightest taps of Stereo Madness are its two triple spikes: 71 and 88 ms.** They are not three spikes on the editor's grid: the spikes sit 26 units apart, not 30. Alone on flat ground that squeezed triple tolerates 75 ms; a triple on the 30-unit grid tolerates 46 ms.
- **Decision (D-017): the `sm` tap limit is 70 ms** (was 45, an assumption taken from the grid triple spike). A grid triple spike is therefore outside "what Stereo Madness asks"; a squeezed one is inside.
- **Polargeist** (the third level, rated Normal) asks more: its orb clicks tolerate about 54 ms. One of its sections could not be re-timed and still shows artefacts (4 to 42 ms). The band stays pegged to Stereo Madness, as the developer decided.
- **Known false alarm, not fixed yet:** the structural rule "at most 3 hazards in a row" counts a bed of spikes under platforms as one run. Stereo Madness trips it (runs of 7, 25, 52 and 84). In the `sm` band the rule adds nothing to the timing check at 0.5x and 1x (four spikes cannot be jumped there). It must be fixed before model-made sections are validated (step 6).
- **Not changed:** the sync measure (`gdmaker.sync`) still uses the old windows. For generated levels, which have single obstacles after a run-up, both methods agree (grid triple: 46 ms either way).

**The developer's 33 reference levels** (three per difficulty; [research/reference_levels.md](research/reference_levels.md)): all found, 32 ratings confirmed by ID in the 2024 metadata, one unrated there (Crazy Time), creator names not checkable. Run through the section builder (3 minutes):

| | |
|---|---:|
| Sections | 1,974; eligible 1,124 (57%) |
| Dropped for | slopes 594, objects moving near the player 284, objects the simulator cannot follow 148, dual 52, rule triggers 32 |
| Tap-mode sections simulated | 284: 227 played, 37 not, 20 ran out of time |
| Cube sections with a jump list | 70 (305 presses) |
| Timing window of those presses | 5th percentile 38 ms, lower quartile 162 ms, median 267 ms |

- **The measured windows do separate difficulty:** median 388 ms in Level Easy (3 stars, 69 presses) and 350 ms in End Of Line (3 stars, 55), against 58 ms in dinosaur (8 stars, 7 presses) and 46 ms in Bloodbath (extreme demon, 9 presses). Small samples; material for M6, not a result yet.
- **Single tightest values are noisy** (12 ms in Sonar, 8 ms in Level Easy): one odd route is enough. Use percentiles, not minima, for difficulty.
- **Famous hard levels give little cube material:** Bloodbath 5.5 s of 112 s; eleven of the 33 give none.

## 17. Step 3 (2026-11-26, under way): the section dataset

`[VERIFIED 2026-11-26 scripts/build_sections.py, tests/test_sections.py; trial runs data/sections/ref_official and ref_candidates]`

**What is stored per level** (`data/sections/<name>/part-*.jsonl.gz`, schema `gdmaker.sections/1`, one level per line):

- labels: level ID, stars, band, downloads, likes, featured, epic, game version, creator, split (by creator), the two physics settings of the level header;
- every section: mode, speed, size, gravity, start x, length, seconds, and the reasons if it is not eligible;
- for every eligible section, any mode: the **layout** (section 15): `rects` (solids merged into rectangles on a 0.5-unit grid) and `objects` (hazards, pads, orbs, portals), x counted from the section's start, objects kept from 30 units before the start to 60 after the end;
- for eligible sections of at least 1 s in a tap mode: `sim` (pass, fail, unknown), the entry height that worked (`spawn_y`), the height at which the player leaves (`exit_y`), and the **jump list** `presses`: x, ticks held, timing window in ms, ticks of slack before and after. When the section was not played, the entry heights that were tried (`heights`), so that a later pass can try again with more time.
- objects are stored ready for tokens: rotation in whole degrees, scale in steps of 0.05, and of the other keys only those the simulator reads (multi-activate, passable, free mode, teleport keys). Colours and layers are dropped.

**Decisions taken while building it:**

- **The jump list is measured on the stored layout,** not on the original objects. It is then exactly true for what the model is trained to write. (The original is not simulated again: section 15 measured that 90.7% keep their presses.)
- **Presses are the comfortable ones** (section 16): window middles, with press-and-hold in cube mode. The search's own presses sit at the late edge of each window and would teach a rhythm nobody plays.
- **A section ends where the player stands.** When a stretch in one mode is split, the cut is moved back (up to 1.5 s) to the last moment the played path stands on something, and the next section starts there at that height. The entry state is then known exactly. Before: 23 of 29 official cube sections playable; after, with the next point: 26.
- **The layout keeps the platform under the player's feet at the start** (objects ending up to 30 units before x = 0). Without it a player who starts on the last bit of a platform falls.
- **UFO** presses are stored as the search made them (its taps have no usable window). Ship and wave sections get a layout and no jump list.
- **All tap modes are simulated now,** although the first model is cube only, so that the day of machine time is spent once.

**Build:** `scripts/build_sections.py --name s1`, 45,711 rated and popular levels selected from the metadata (the 39 rated files and the rated levels of the eight `2024_300k` files on disk). One part file per data file, so the run can be stopped and started again. Started 2026-11-26 17:40.

- **Speed** `[VERIFIED 2026-11-26 runs/build_sections_s1.log, first two parts]`: 2.8 and 3.3 seconds of wall time per level with 4 workers (363 levels in 1,011 s; 1,500 in 5,004 s), so about 42 hours for the whole set. Data files hold very different numbers of selected levels; an earlier estimate of 28 hours came from timing the first, small file.
- **Errors are not verdicts** `[VERIFIED 2026-11-26]`: 134 consecutive levels of the second part (records 998 to 1,134 of 1,500) ended as `MemoryError` or `Windows Error 0xe06d7363` (a C++ allocation failure in the simulator core). The PC was out of memory for a few minutes: 60 of 65 GB committed, of which the build's workers hold about 0.3 GB each. `--retry-errors` redoes such records in finished parts; run it after the build. Tested on a six-level copy with two records spoiled by hand: both came back identical to the originals (sections, verdicts, presses, rectangles).

**Token format** (`gdmaker/generate/section_tokens.py`, tested for an exact round trip in `tests/test_sections.py`):

```text
BOS  M:<mode> V:<speed> [MINI] [FLIP]  B:<band>  L<length in blocks>  E<entry height>|E?
     J? | (J <n> <f>)* JEND                                        the jump list
     ( R <n> <f> <n> <f> <n> <f> <n> <f>                           rectangle: step right, bottom, width, height
     | O<id> [A<degrees>] [FX] [FY] [K<key>=<value>]* <n> <f> <n> <f> )*   object: step right, height
EOS
```

- A number is two words: whole blocks (`N<k>`) and half-units inside the block (`F0` to `F59`). Positions are exact and the vocabulary stays small.
- Each rectangle or object is written as its distance to the right of the one before it, so a shape reads the same wherever it stands.
- `J?` = the simulator did not play the section (layout is learned, rhythm is unknown). `JEND` alone = played, no press needed.
- **Changed from section 5:** heights are absolute, not relative to the entry floor, and the entry height is given as a condition instead (`E`). It is only known for played sections. `[ASSUMPTION: simpler and exact; revisit if the model fails to reuse shapes at different heights]`
- **Changed from section 5.3:** presses are given as distances in units, not beat fractions. At generation a hit time times the speed gives the same number.
- **First scope:** one section per sequence. Several consecutive sections in one window (section 15's note) is left for after run A.

**Training file** (`scripts/export_section_tokens.py` -> `data/sections/s1/kaggle/section_tokens.json`): vocabulary, training and validation sequences as integers, shuffled, split by creator; test levels are not exported; no level IDs, names or creators. A played section whose presses could not be re-timed is written with an unknown rhythm. `[VERIFIED tests/test_sections.py]`

- **`train_half`** (added 2026-11-27 for the data-size comparison): the positions in `train` of the sequences from a random half of the training levels (seeded). A run that trains on these alone shows what half the data is worth, with the same vocabulary and the same validation set as the run on everything. `[VERIFIED tests/test_sections.py]`
- **Second export, 14 data files, 2026-11-27 08:55** (not uploaded yet): 13,119 levels (944 skipped: errors and test levels); 59,714 cube sections, of which 3,016 not expressible, 4,607 too long, 1,897 training and 125 validation sequences with a rare word; 48,236 training sequences from 8,707 levels (29,690 with a jump list, 10,092,104 tokens; median 116 words, 90% under 584); 1,833 validation sequences (864 with a jump list); 2,717 words; 46.3 MB. The half holds 4,353 levels, 18,663 sequences and 5,142,438 tokens. `[VERIFIED export output]` Open question: sequences with a jump list are far more frequent per level than in the first four files (0.95 per level); check with `--stats` before drawing conclusions from it.

**Self-check of the whole chain** `[VERIFIED 2026-11-26 runs/kaggle_m5r/selfcheck/check.json; scripts/m5r_check_samples.py on 80 real training sections fed in as if the model had written them]`:

| Check | Real sections, read back from their tokens |
|---|---:|
| Well-formed | 100% |
| Beatable from the stored entry height | 100% |
| Needs the presses of its own jump list (D-012 tolerance) | 97.5% (95% of those that ask for presses) |
| Inside the `sm` limits | 80% |

- These are the ceilings for the model's measures 4 and 5. The last row says a fifth of rated cube sections is tighter than Stereo Madness, as expected of rated levels.

**First export, one data file only (341 levels)** `[VERIFIED 2026-11-26; too little for run A]`: 1,261 eligible cube sections; left out: 130 longer than 1,024 words (10%), 36 not expressible (3%), 300 for a rare word (the share falls as data grows); 780 training sequences, 374 with a jump list; median 203 words, 90th percentile 677.

**Run A** (prepared 2026-11-26): `kaggle/m5r_section_model.py` (6 layers, width 256, 12 minutes of training, then 384 samples prompted with the conditions and jump lists of validation sections, no grammar mask so that well-formedness is measured). The developer approved the private upload of the training file on 2026-11-26.

- **Pushed 2026-11-26 20:52, not run by 2026-11-27 08:35.** The training file comes from the first two data files (1,644 levels; 4,920 training and 297 validation sequences; 146 validation sections have a jump list, so 292 samples will come out, not 384). Two GPU pushes are still queued on Kaggle and hold both GPU slots (ROADMAP).
- **Smoke test without GPU, 2026-11-27** `[VERIFIED kernel version 3, runs\kaggle_m5r\A-smoke\output]`: the script ran from start to end on Kaggle for the first time (5,613,225 weights; six batches, one validation pass, four samples, file written; 702 tokens/s on the CPU, so a real run needs the GPU). `scripts/m5r_check_samples.py` read the file and judged all four samples malformed, as expected of an untrained model. This shows that the script and the checker work together; it says nothing about the model.
- **Reduced run A on a CPU, 2026-11-27 09:21 to 18:59** `[VERIFIED runs\kaggle_m5r\A-cpu\output; full table in MODEL_DESIGN "Results per run"]`: same model and training file, 7.4 hours of training (15 passes, 832 tokens/s), 48 samples. Validation loss fell on every pass, from 4.44 to 1.84, and was still falling. **Only 9 of 48 samples are well-formed** (14 contain a rectangle of zero size, 9 never end, 16 break the grammar after a median of 33 correct items), and none of the 48 is a beatable section that needs a press. **Step 4's decision point is not met:** the loss falls, the samples are not well-formed. The GPU run A (version 4) was still queued at 18:52 after more than 10 hours; at 12 minutes of training it would likely see a similar amount of data `[ASSUMPTION: T4 speed unknown]`.

**Still to do in step 3:** the numbers of the finished dataset here: sections per mode and band, words per section, share left out.

## 18. One bounded retry (run R), decided 2026-11-27

**Context.** The developer looked at pictures of all nine well-formed run A samples next to the real sections they were prompted from (`runs\kaggle_m5r\A-cpu\images\`) and judged them nowhere near real sections: when the model wrote anything, it was a few floating pieces in the first blocks. Run A was a cut-down CPU run (a fraction of the planned training, 2 of the data files, loss still falling, no rules at sampling), so it cannot say whether the approach works. **Decision (developer, 2026-11-27): one bounded retry, with the stop rule below fixed before it runs.** If Kaggle's GPU queue does not move, the developer asked for the run to be pushed again.

**Found while preparing it: one level was a quarter of the training data** `[VERIFIED 2026-11-27 on the 14-part export]`. A rated 5-star level 759,352 blocks long gave 11,360 sections, 11,327 of them with an empty layout (nothing in 67 blocks). Over the export, 13,158 of 48,236 training sequences (27%) had an empty layout, 82.7% of them from that one level. A model trained on this learns that "write nothing" is a common section. Run A's file (the first two data files) did not contain that level. Fix in the training file (`section_tokens.training_file`): sections with an empty layout are left out, and no level gives more than 200 sections (a random 200 when it has more). Both are counted in the file's `info`.

**What changes against run A** (`kaggle/m5r_section_model.py`, run "R"):

- **Data:** every data file finished when the run is prepared, with the fix above.
- **Two models at once,** one per GPU of Kaggle's T4 x2: one on all training levels, one on a random half (`train_half`), same vocabulary and validation set. This folds in the data-size comparison (step 2 of the old plan): if the half model is about as good as the full one, more data will not help either.
- **Training:** 60 minutes per model on two GPUs (45 each if only one GPU is given, one after the other), early stop after 6 passes without improvement. Session limit 2 h 15 min, so the run cannot exceed the 2 GPU-hour budget by much.
- **The trained weights are saved** with the output, so other sampling settings can be tried without training again.
- **Three ways of sampling, same prompts:**
  - `rules` (decides): T = 0.8, top-p 0.95, with the grammar enforced at every word (only words that can come next in a well-formed section, no rectangle of zero width or height) and a length rule: the end word is not allowed until the layout reaches the section's last 2 blocks (95.5% of real sections do; most of the rest end on a long empty stretch, so a looser rule would not catch many more), and the section is closed once an item starts more than 10 blocks past the section's end (1 real section in 1,000 reaches that far) `[VERIFIED 2026-11-27 on 20,000 training sequences of the run R file]`. The grammar accepts every one of 2,000 real training sequences word by word (`tests/test_section_grammar.py`). 192 prompts.
  - `rules-t1`: the same at T = 1.0. 96 prompts.
  - `raw`: no rules, T = 1.0, as in run A, so that the two runs can be compared. 96 prompts.

**Stop rule, fixed before the run.** Run R counts as working only if the model trained on all levels, sampled with `rules`, meets all three:

1. **Measure 4, made stricter:** at least 30% of all samples are beatable in the simulator, inside `sm`, **and need at least one press**. Every prompt is a validation section whose jump list asks for at least one press (run A also used sections that ask none, and counted empty layouts as beatable).
2. **Measure 5:** at least 25% of those beatable samples press where their jump list asks (D-012, 50 ms).
3. **The developer's verdict:** pictures of 12 samples, chosen at random before anyone looks, each next to its real section. The developer judges whether they are on the way to real sections.

**If any of the three fails, the learned section generator is dropped:** terrain mode stays the generator, and no further training run starts without a new plan from the developer. The half model, `rules-t1` and `raw` are reported but do not decide.

- **Smoke test, 2026-11-27 23:36 to 23:51** `[VERIFIED runs\kaggle_m5r\R-smoke\output, CPU kernel version 2]`: the script ran from start to end on Kaggle on the new file: both models (6,604,341 weights each), six batches each, weights saved, all three ways of sampling, nine files written. With the rules, all samples of the untrained model decode (`m5r_check_samples.py`: well-formed 1.0); without them, none do. Says nothing about the model.
- **GPU run pushed 2026-11-27 23:53** as kernel `atomictime/gdmaker-m5r-run-r` (T4 x2, session limit 8,100 s); queued at once. Run A's GPU version 4 was still queued, after 15 hours.
- **Restarted 2026-11-28 01:57** (developer's instruction: restart if it queues too long). It was still queued after 2 hours, so the kernel `gdmaker-m5r-run-r` was deleted (it had no output) and the same folder was pushed as `atomictime/gdmaker-m5r-run-r2`, with the same script, data and settings. That kernel was also queued at once. `NvidiaTeslaT4` is the only GPU the CLI knows (P100 is retired and runs on T4), so changing the accelerator was not an option. `[VERIFIED 2026-11-28 kaggle CLI 2.2.5 source]`
- **Restarted again 2026-11-28 04:01** as `atomictime/gdmaker-m5r-run-r3` (run-r2 deleted after 2 hours in the queue, no output). Queued at once again. The m5b GPU kernel that ran on 2026-11-25 had the same settings (GPU on, internet off), so the settings are not the cause. Other people reported Kaggle GPU kernels stuck in QUEUED for hours in November 2026 `[REPORTED GitHub issues found by web search, 2026-11-28]`. Restarts stop here: run-r3 waits until after the weekly quota reset (2026-11-28 08:00 local, 00:00 UTC). Run A's version 4 on `gdmaker-m5r-section-model` has been queued since 2026-11-27 08:36 and still takes one of the two GPU slots.
- **Run A's GPU version 4 ran after all (2026-11-28, about 06:09-06:24 local),** after about 21.5 hours in the queue, so the GPU queue does move. The developer had said to delete that kernel to free its slot; by the time of the check it was COMPLETE, so the developer was asked again and confirmed; the kernel was deleted at 07:13 local, after its output was saved. A new push from `runs\kaggle_m5r\kernel\` would create it afresh. Its output is kept in `runs\kaggle_m5r\A_gpu_v4\` (`section_samples.json` 1.0 MB, Kaggle's log, and the stream log as `log.json`). `[VERIFIED 2026-11-28 kaggle CLI status, files, logs, quota]`
  - It is run A's old setup on the data of that time (2 part files: 1,644 levels, 4,920 training sequences, 1.48 M tokens; 5.6 M weights). On the GPU: 56 epochs in 588 s, 143,932 tokens/s, best validation loss 1.4083 (perplexity 4.09 per token); sampling made 146 samples per pass, 121 and 127 of them ended with EOS. GPU quota used: 0.25 h.
  - It is not part of run R's stop rule, and its samples have not been checked yet (`m5r_check_samples.py` should not run alongside the section build: search limits are wall-clock time).
- **2026-11-28 08:14:** run-r3 still queued after 4 h 13 min, past the weekly quota reset (30 h of GPU free again). Not restarted: version 4 above shows the queue does move, and a new push would start at the back of it. It is watched for up to 24 more hours.
- **2026-11-29 08:16:** run-r3 still queued after 28 hours. On the developer's instruction the reduced CPU run was pushed (kernel `atomictime/gdmaker-m5r-section-model-cpu` version 3, `NO_GPU = "cpu"`, otherwise the same script as run R; session limit 43,200 s). It started at once. It trains only the "all" model (6 h) and makes 24 samples per way of sampling, so its results are labelled `<run>-cpu` and are a weaker read than the GPU run; run-r3 stays queued.
- **Pictures for the verdict, fixed before the run finished (2026-11-28 02:10):** 12 samples from `section_samples_all_rules.json`, chosen by `random.Random(20261128).sample(range(n_samples), 12)`, all drawn, none swapped. Each picture shows the real section it was prompted from above the model's section. A sample's items that lie more than 6 blocks past the end or 20 blocks up are left out of the view; the title says how many. (2026-11-29: the view was first cut at a fixed height and left sections that are played high up off the picture; it now follows the real section's blocks and path, at most 22 blocks high. The picks did not change.)

**Result of run R (2026-11-29). The stop rule fails; the learned section generator is dropped.** `[VERIFIED 2026-11-29 scripts/m5r_check_samples.py on runs\kaggle_m5r\R\output\]`

- **How it ran:** run-r3 waited about 30.8 hours in Kaggle's GPU queue, then ran from 10:49 to 11:59 local on 2x T4. Data: 28 part files (16,546 training levels, 68,521 sequences, 20.2 M tokens; the half model 34,392 sequences). 6.6 M weights per model. Each model trained 60 minutes: "all" 134,872 tokens/s, 25 epochs, best validation loss 1.1483 (perplexity 3.15); "half" 127,943 tokens/s, best 1.2030 (3.33). Weights kept as `model_all.pt` and `model_half.pt` (not committed).
- **The deciding file** (`all`, `rules`, 192 samples): every sample well-formed, none a copy of its prompt; simulator pass 58, fail 134; beatable 30.2%, beatable inside `sm` 27.6%.
  1. **Measure 4 (strict): 11.5%** against the bar of 30%. **Fails.**
  2. **Measure 5: 9.1%** of those press where their jump list asks, against the bar of 25%. **Fails.**
  3. The developer's pictures (`runs\kaggle_m5r\R\images\`) were sent for completeness; the rule has already failed on 1 and 2.
- The samples are much busier than real sections: median 46 rectangles against 18 in the real section, 42 objects against 33.
- **Reported, not deciding:** half/rules 11.5% and 0.0%; all/rules-t1 7.3% and 14.3%; half/rules-t1 11.5% and 9.1%; all/raw 3.1% and 0.0%; half/raw 9.4% and 0.0%. Half the levels did about as well as all of them, so more data of this kind is not the missing piece.
- **Decision, per the rule fixed before the run:** terrain mode stays the generator. No further training starts without a new plan from the developer. The reduced CPU run (`gdmaker-m5r-section-model-cpu` version 3), started at 08:16 while run-r3 was still queued, cannot change this.
- **Reduced CPU run, finished 2026-11-29 16:57** `[VERIFIED runs\kaggle_m5r\cpu\output, m5r_check_samples.py]`: at 926 tokens/s (GPU: 134,872) the "all" model saw less than one epoch in 6 h; validation loss **2.2041**, against 1.1483 on the GPU. Rules, 24 samples: all well-formed, simulator 5 pass and 19 fail, **m4_strict 4.2%**, m5_of_m4_strict 0.0%; median 85 rectangles against 18 in the real section, 3 objects against 33. Rules-t1: m4_strict 0.0%. Raw: no sample well-formed. A weaker model than run R, as expected; it confirms the decision and adds nothing new.

## 19. Copy mode: real sections pasted onto the song (developer's plan, 2026-11-29)

**Context.** Run R failed (§18), so nothing is generated any more. The developer (2026-11-29): *"Go ahead with the copying of level portions instead of generating them"*, and, on the music: *"at important beats, u may structure presses to match them, but for those song areas which do not have important beats, they should still have something (a copied section from a level based on the data at its present), it should not be barebones."* And: *"mix and mash a lot such that no 2 sections are from the same level yet still being playable."* Decision record D-018 (RESEARCH).

**What is copied.** Pieces of the finished section dataset s1 (§17): real cube stretches from rated, popular levels, stored as rectangles and objects, with the presses a comfortable player makes and how much timing error each tolerates. `scripts/build_copy_index.py` keeps the ones a level can take as they are and writes `data/sections/s1/copy_index.json.gz` (git-ignored):

- cube, 1x, normal size and gravity; simulator pass; every press tolerates at least 70 ms (`sm`), or no press at all; 1 to 8 s;
- no portal inside, no gravity-flipping orb or pad, no teleport/passable/multi-activate keys, no slope;
- hazards only when their hitbox in the game's object table is identical to an allowed spike's (written as that spike), on the 90-degree grid and not scaled. **Ground spikes 9 and 61** (and their hitbox twins) are also taken, *pending* their in-game check;
- the stored presses are replayed on the cleaned layout; the replay records every place where the player stands with the button up (**rests**) and how low and high the player goes. A piece starts at the section's entry or at a rest and ends at a rest, so pieces join standing.

First index `[VERIFIED 2026-11-29 build_copy_index.py]`: 2,898 sections from 1,543 levels; 2,864 end standing at least 1 s in; 895 need presses (from 601 levels, median 6 presses), the rest need none; about 290 minutes of play. The biggest losses: other speeds or sizes (75,763; copy mode is 1x only for now), hazards without an allowed twin (9,333: mostly saw blades and other pit spikes), presses tighter than 70 ms (5,164), portals inside (4,803).

**How a cube stretch of the song is filled** (`gdmaker/generate/copy.py`, placement `copy`):

1. *Important beats*: grid hits (beats, half-beats) whose accent score (as in the pattern modes) is in the song's top share (`important_quantile`).
2. Pieces are laid left to right, back to back. For each slot, candidate pieces (seeded random sample) are tried at a few start offsets (at most `max_gap_s` of flat floor before them). Score: important beats that get a press within the sync tolerance, plus other hits that get a press, minus presses that land off the beat grid, minus important beats inside the piece that get no press, minus the gap. Where the music is quiet, scores are small and any piece with something to play fits; none is left bare.
3. **Heights.** The piece is moved up or down so that its entry height is the height the player stands at. If the player touched the ground in the original, the ground is rebuilt under the piece as one block (only then: it is the floor the piece is played on). Pieces are never moved below the ground, and the player stays within `max_height_blocks`.
4. **Mix.** No two pieces in a level come from the same source level (a level copied from another counts as that one).
5. Each cube stretch is validated (`sm`); a piece where the player dies or a limit is broken is replaced by the next best, up to `retries` times.

Ship stretches stay as before. Copy mode needs two changes to the validator: stretched blocks (scale keys 128/129 on block 1) and the pending ground spikes are accepted, and the "at most 3 hazards in a row" rule only counts a row the player runs at on its own floor, not a spike bed under a platform (§16 known false alarm).

**Bars, fixed before the five songs are generated** (RAIZHELL, Werq, Volatile Reaction, Pixelland, synthetic 128 BPM; same songs as t1 and r0):

| # | Measure | Bar |
|---|---|---|
| C1 | Playable (`sm`): whole level passes the validator | 5 of 5 |
| C2 | Synced: every press the generator aimed at a hit is on it (`gdmaker.sync`, 50 ms) | 5 of 5 |
| C3 | Important beats in cube stretches that get a press within 50 ms | at least 40% (median of the 5) `[ASSUMPTION: first value; reported per song]` |
| C4 | No stretch without something to play, cube parts | longest at most 2.5 s (t1/r0 allowed 4 s) |
| C5 | Built, not bare: share of cube length covered by copied pieces | at least 85% |
| C6 | Mix: pieces from distinct source levels | 100% (a rule, checked) |
| C7 | The developer's verdict after playing RAIZHELL in the game | decides |

**Bars changed by the developer on 2026-11-30**, after the c4 results ("For C2 make it at least 80%, for C4 make it at most 4secs"): **C2: in every song at least 80% of the aimed presses are on their hit** (was: every aimed press, in all five songs); **C4: longest stretch without something to play at most 4.0 s** (was 2.5 s). `scripts/m5_copy_eval.py` uses the new values; the tables below state which bars each run was judged by. Under the new bars c4 passes all six: its lowest C2 share is 22/23 = 0.957 and its longest empty stretch 2.59 s `[VERIFIED runs\m5_copy_eval\c4_new_bars.json]`. The runs c1 to c4 above were judged by the old bars.

The in-game check comes first: **a calibration level** (`scripts/make_copy_calibration.py`) with stretched blocks and the two ground spikes, built so that a wrong hitbox kills or blocks where the simulator says it does not.

### First run, c1 (2026-11-29 18:59-19:59) `[VERIFIED runs\m5_copy_eval\c1.json, scripts\m5_copy_eval.py]`

| Song | C1 playable | C2 aimed on beat | C3 important pressed | C4 longest empty (cube) | C5 covered | C6 distinct | Pieces |
|---|---|---|---|---|---|---|---|
| RAIZHELL | yes | 31/31 | 0.633 | 9.74 s | 0.956 | 1.0 | 25 |
| Werq | yes | 52/52 | 0.809 | 4.47 s | 0.959 | 1.0 | 37 |
| Volatile Reaction | **no** | 43/59 | 0.413 | 3.45 s | 0.949 | 1.0 | 27 |
| Pixelland | **no** | 71/72 | 0.507 | 14.89 s | 0.870 | 1.0 | 51 |
| Synthetic 128 | yes | 19/19 | 0.680 | 2.27 s | 0.933 | 1.0 | 12 |

**Bars: C1 fails (3/5), C2 fails (3/5), C3 passes (median 0.633), C4 fails (14.89 s), C5 passes (0.870), C6 passes.** Three causes, found by looking at the levels:

1. **Content far from the played path.** Real sections carry solid blocks and spikes dozens of blocks above or below where the player goes (in one RAIZHELL piece, the word "NEXTER" written in spikes; elsewhere scenery built from solid blocks). It was copied with the piece, so the stretch near the player was empty (RAIZHELL: 9.7 s at the start) and it broke the purpose rule. **Fix:** the index replay records the band the player's centre passes through per 30-unit column; a rectangle or object is copied only if it comes within 2.5 blocks of that band (`build_copy_index.within_reach`). 32,727 of 78,120 items (42%) in 1,402 of the 2,898 sections were out of reach.
2. **A stretch left half empty.** In Pixelland's first stretch no candidate fitted after 18 s (the "never bare" join rule plus the height the player had reached), and the generator stopped: 14.9 s of flat ground. **Fix:** when nothing fits, the join rule is relaxed first; if the player is above the ground, the floor ends there, the player drops to the ground and pieces continue (a *drop*, logged).
3. **The timing check lost its comfortable path for the whole level.** In Volatile Reaction one press, the first after a ship stretch (85.6 s), had no working moment in `playability.comfortable` (each stretch had passed alone). `comfortable` then returned nothing and every press of the level was judged on the search's raw path: 10 violations from block 26 on, 4 to 46 ms, and 16 aimed presses counted as missed. **Fix** (D-017 amended): that one press keeps the search's moment and window (`PressWindow.retimed` False) and the pass carries on from the search's state after it. The whole test suite passes unchanged.

The bars stay as they are; the second run (c2) uses the same config and songs with these three fixes.

### Second run, c2 (2026-11-29 20:17-21:24) `[VERIFIED runs\m5_copy_eval\c2.json]`

| Song | C1 playable | C2 aimed on beat | C3 important pressed | C4 longest empty (cube) | C5 covered | C6 distinct | Pieces |
|---|---|---|---|---|---|---|---|
| RAIZHELL | yes | 26/26 | 0.533 | 7.64 s | 0.987 | 1.0 | 25 |
| Werq | **no** (one tap 42 ms at block 562) | 50/51 | 0.787 | 4.17 s | 0.958 | 1.0 | 35 |
| Volatile Reaction | yes | 43/47 | 0.476 | 4.22 s | 0.949 | 1.0 | 29 |
| Pixelland | **no** (one tap 4 ms at block 1330) | 68/71 | 0.479 | 5.03 s | 0.949 | 1.0 | 51 |
| Synthetic 128 | yes | 17/18 | 0.560 | 2.53 s | 0.859 | 1.0 | 11 |

**Bars: C1 fails (3/5), C2 fails (1/5), C3 passes (0.533), C4 fails (7.64 s), C5 passes (0.859), C6 passes.** Not yet analysed. Each failing level now fails on one tap, not ten; the stretches passed alone, so the open suspects are joins between cube stretches and the whole-level search path. Next: look at those taps and at RAIZHELL's 7.6 s (ends at 115.9 s, the last stretch), then decide with the developer whether to fix and run c3.

### What c2 showed, and the third round (c3, 2026-11-29 night)

Looked at on the c2 levels `[VERIFIED report.json of raizhell_c2_s0, copy index]`:

1. **RAIZHELL's 7.6 s of nothing was two copied "pieces" with nothing in them.** One section was a row of thin pillars under the player's feet 41 blocks up (moved down, they end below the ground), the other one rectangle below the ground. Two bugs let them through: only the gaps *between* things were limited, not a piece's own empty start and end; and every rectangle end counted as something to react to. **Fix:** the index stores the band the player passes through (`path_band`); a rectangle end counts only where the rectangle stands in the player's way (its height range overlaps the player's body or the block above it); lead, inner gap and tail of a piece must each stay under `max_empty_s`. 15,029 of 17,939 piece cuts pass, from 819 source levels.
2. **The two failed taps (Werq 42 ms, Pixelland 4 ms) and the missed aimed presses were inside stretches that had passed alone.** Timing windows depend on the path the search happens to find (D-017: a lower bound); the whole-level search finds another path than the stretch's. **Change:** in copy mode tap timing is judged stretch by stretch, where each stretch is validated alone. The whole level is still searched for survival, the planned route and the structural limits, and a new check plays on without input from each portal and requires the player to be standing where the first piece begins (`CopyGenerator.entries_standing`), because that is how the stretch was validated. "Playable" = whole level passes + every stretch passes alone + every entry standing. Aimed presses are measured against the stretch's own comfortable windows; in the first `aim_retries` (2) attempts a piece whose aimed press is not on its hit is banned and the stretch laid again, later misses are counted (C2).
3. **Bare floor at cube/cube joins of the plan** (Werq: 4.2 s; no portal there, but the quiet seconds around a portal were kept). **Fix:** neighbouring cube segments of the plan are laid as one stretch.
4. **Plain pieces.** Some real stretches are single spikes far apart. A richness term prefers pieces with more rectangles and objects within reach (`weights.rich` 0.6, full from 6 items per second, the median of all pieces).
5. `scripts/render_stretches.py` draws each cube stretch close up with a line where every piece starts (source level ID and stars); `scripts/make_copy_calibration.py` was run: the calibration level passes in the simulator as designed (no press in the tunnel or under the hanging spikes).

The bars are unchanged. C1 and C2 are now measured as described in point 2: a change of the measure made after seeing results, stated here so the c3 numbers are read with it in mind.

### Third run, c3 (2026-11-29 23:42 to 2026-11-30 01:07) `[VERIFIED runs\m5_copy_eval\c3.json]`

| Song | C1 playable | C2 aimed on beat | C3 important pressed | C4 longest empty (cube) | C5 covered | C6 distinct | Pieces |
|---|---|---|---|---|---|---|---|
| RAIZHELL | yes | 33/33 | 0.533 | 2.34 s | 0.968 | 1.0 | 29 |
| Werq | yes | 54/54 | 0.680 | 2.34 s | 0.947 | 1.0 | 42 |
| Volatile Reaction | yes | 56/62 | 0.540 | 2.37 s | 0.965 | 1.0 | 37 |
| Pixelland | **no** | 54/61 | 0.411 | 28.56 s | 0.774 | 1.0 | 40 |
| Synthetic 128 | yes | 17/20 | 0.600 | 2.26 s | 0.824 | 1.0 | 10 |

**Bars: C1 fails (4/5), C2 fails (2/5), C3 passes (0.540), C4 fails (28.56 s; the other four are at most 2.37 s), C5 fails (0.774; synthetic 0.824), C6 passes.** What the logs show `[VERIFIED report.json of pixelland_c3_s0]`:

1. **Pixelland's stretch from 114 to 152 s ran out of attempts** (7) and was cut after 3 pieces: 28.6 s of bare floor. Six of the seven failures were the hazard-run rule ("7, 10, 13 hazards in a row need a plain jump") on spike pits that the player crosses on platforms, coming from the pit's own floor, which is exactly what my path test of the day before still counted. **Change:** along a passing path the rule is not applied at all. A row longer than a plain jump can clear was crossed with help; whether a possible jump is fair is the timing check's job (a triple spike on the grid is still rejected: 46 ms). Without a passing path the rule is as before. `retries` goes from 6 to 12, and a piece that failed in one stretch is not tried again in later ones.
2. **"Entry not standing" in Pixelland was a false alarm:** a pad at the very start of the first piece had launched the cube before the place the check looked at. The check now looks before the piece's own content.
3. **Aimed presses counted as missed** (Volatile Reaction 6, Pixelland 7, synthetic 3) were judged by the timing windows of the search's path, which is not the copied way of playing. **Change:** the stretch is replayed with the copied pieces' own presses, each aimed press moved exactly onto its hit (`CopyGenerator._aims_by_script`); a hit is confirmed if the player survives. That is the definition of "on the beat" tested directly. The windows stay as a fallback.
4. Synthetic's C5 (0.824): the track is 40 s long with two short cube stretches; the uncovered share is the room left at their ends, about 1 s each.

### Fourth run, c4 (2026-11-30 01:13 to 02:28) `[VERIFIED runs\m5_copy_eval\c4.json]`

| Song | C1 playable | C2 aimed on beat | C3 important pressed | C4 longest empty (cube) | C5 covered | C6 distinct | Pieces |
|---|---|---|---|---|---|---|---|
| RAIZHELL | yes | 39/39 | 0.767 | 2.34 s | 0.948 | 1.0 | 29 |
| Werq | yes | 52/53 | 0.720 | 2.46 s | 0.948 | 1.0 | 43 |
| Volatile Reaction | yes | 56/56 | 0.587 | 2.38 s | 0.932 | 1.0 | 32 |
| Pixelland | yes | 76/77 | 0.548 | 2.41 s | 0.951 | 1.0 | 52 |
| Synthetic 128 | yes | 22/23 | 0.640 | 2.59 s | 0.874 | 1.0 | 11 |

**Bars: C1 passes (5/5), C2 fails (2/5: three songs have one aimed press each that is not confirmed on its hit; 245 of 248 over the five), C3 passes (median 0.640), C4 fails by 0.09 s (2.59 s on the 40 s test track; the four real songs are at most 2.46 s), C5 passes (0.874), C6 passes.** "Playable" here is simulator-only and uses the per-stretch timing judgement introduced after c2; stretched blocks and ground spikes 9/61 are not checked in the game yet.

- The copied presses themselves, replayed as they are, pass 13 of the 20 stretches; in the other 7 something at a join or the sub-tick phase differs, and the aimed presses there were confirmed by the timing windows of the search's path instead `[VERIFIED "script" entries of the five report.json]`.
- 167 pieces in the five levels, every one from a different source level within its level. No stretch was cut; 12 rebuilds in all.
- Generation takes 4 to 23 minutes per song.

**State of the bars after four rounds:** four pass; C2 and C4 fail narrowly. I stop iterating here: the remaining misses are single presses and a tenth of a second, and bar C7, the developer playing the levels, is the one that decides. Open before that: the calibration level in the game.

### Ship stretches copied too (2026-11-30)

**Developer, after the c4 pictures:** the two bars that still fail are acceptable; but "why is the rocket portion just generic go up and go down to avoid the top and bottom blocks? Surely the levels copied have more depth to that", and then: "Go ahead and use all sections from all datasets. As for the simulator, u might want to assume all the sections pass the simulator since they are verified (double check this)."

**The double check** `[VERIFIED 2026-11-30]`:

- A rated level was beaten by its creator in the game. What is copied is not that level but a static drawing of one section: moving parts where they are when the player is near, no triggers, only allowed object classes, neighbours replaced. For cube sections the section dataset shows what that costs: of the sections where the simulator reached a verdict, 150,156 pass and 26,241 do not (85% against 15%; DATASET §15b). So "it is verified, so it passes" is not safe for the drawing, and every finished stretch is still validated.
- For ship sections the assumption nearly holds: of the 520 candidates that start at their own ship portal, **517 pass** when flown alone and 3 stay undecided (`build_ship_index.py --fly`). Another 153 kept sections continue a ship part; the simulator cannot be started in their corridor at another height than the portal's, so they are taken on trust and checked when their stretch is validated.
- That check only became possible with other search settings. A ship search with 4,000 states and the input free at every tick passed 0 of 20 sampled sections in 10 s each; with 1,000 states and the input free every 4 ticks (60 times a second) it passed 20 of 20 in about 3 s each `[VERIFIED scratch probe, same 20 sections]`. `validate_quick` tries the narrow search first and falls back to the full one. A path found by the narrow search is a real path; only "pass" is taken from it.

**Ship index** (`scripts/build_ship_index.py` -> `data/sections/s1/copy_index_ship.json.gz`): ship sections at 1x, normal size and gravity, 1.5 to 8 s, whose corridor is known (the ship portal that opened the part is in an eligible section and not in free mode), cleaned like cube sections, **clipped to the corridor** (the ship cannot leave it, so everything outside has no purpose), tightest squeeze at least 2 blocks (`sm`), at least 4 rectangles or objects. **670 sections from 486 rated levels, 1.1 hours of flying; median tightest squeeze 3.0 blocks.** Dropped on the way: other speed/size/gravity 109,499; length 11,612 (most ship sections of the dataset are shorter than 1.5 s); corridor unknown 3,125; hazard without an allowed twin 3,035 (saw blades above all); free-mode portal 1,614; portal inside 1,537.

**How a ship stretch is laid** (`CopyGenerator.ship_segment`, `ship.placement = "copy"`): entry portal on the ground as before, which makes the 10 blocks above the ground the corridor. Each copied section is moved so that the bottom of its own corridor in the source level lies on the ground: it sits in our corridor exactly as it sat in its own [REPORTED corridor rule: gd-levelgen `_corridor`, bottom = portal y minus 5 blocks, rounded down to a block, not below the ground]. Sections follow each other with 4 blocks of open corridor between them; 5 open blocks after the entry portal; the old funnel and cube portal at the end. Sections are drawn at random (seeded), richer ones more often, never two from one source level, and no source level that a cube piece of the same level uses. Ship sections are not placed by the music. The stretch is validated; a section where the ship dies or the corridor rule is broken is banned and the stretch laid again; after 6 rebuilds the stretch falls back to the old corridor with pillars (logged as `fallback`).

First level (synthetic 128 BPM, c5): playable (`sm`, simulator) in 151 s of generation (226 s before: the narrow search is faster on the whole level too); the ship stretch is three real sections from 10-, 5- and 6-star levels.

**Not done yet of "all sections":** the other modes (ball, UFO, wave, robot, spider) and other speeds. The section dataset has them (eligible: ball 90,927, UFO 87,899, robot 44,623, spider 34,264, wave 29,954 over all speeds; DATASET §15b), and the tap modes among them were played when the dataset was built. Using them needs the plan to choose those modes (today it only alternates cube and ship) and, for other speeds, a time map with speed portals.

### Fifth run, c5: cube and ship stretches copied (2026-11-30 07:19 to 07:59) `[VERIFIED runs\m5_copy_eval\c5.json]`

Judged by the bars the developer set on 2026-11-30 (C2 at least 0.80 per song, C4 at most 4.0 s).

| Song | C1 playable | C2 aimed on beat | C3 important pressed | C4 longest empty (cube) | C5 covered | C6 distinct | Pieces (ship) | Generation |
|---|---|---|---|---|---|---|---|---|
| RAIZHELL | yes | 38/38 | 0.767 | 2.35 s | 0.957 | 1.0 | 36 (7) | 382 s |
| Werq | yes | 51/51 | 0.720 | 3.33 s | 0.957 | 1.0 | 51 (10) | 494 s |
| Volatile Reaction | yes | 58/58 | 0.635 | 2.85 s | 0.922 | 1.0 | 44 (12) | 466 s |
| Pixelland | yes | 79/80 | 0.534 | 3.38 s | 0.946 | 1.0 | 66 (12) | 881 s |
| Synthetic 128 | yes | 22/23 | 0.640 | 2.59 s | 0.874 | 1.0 | 14 (3) | 150 s |

**All six bars pass:** C1 5/5 (simulator, timing per stretch); C2 lowest share 0.957; C3 median 0.640; C4 3.38 s; C5 0.874; C6 1.0 over cube and ship pieces together (211 pieces).

- **All 15 ship stretches are copied** (44 real ship sections; none fell back to the old corridor; 4 of the 15 needed one rebuild). Ship stretches are covered to 76 to 88% by copied sections; the rest is the open corridor at the portals and between sections.
- **Generation is about twice as fast** as c4 (150 to 881 s against 226 to 1,392 s): the narrow search decides the whole-level check and the ship stretches quickly.
- **C4 is now measured along the simulated path.** Measured as before (a stretched block only counts when it reaches below row 3), Werq has 5.03 s of "nothing" and fails the 4 s bar: that stretch is one real piece with three presses and its own platforms, played 3 blocks above the ground. With `metrics.empty_stretches(level, trace=...)` a rectangle end counts where it stands in the player's way at that height; Werq is then 3.33 s. The same measure is stricter elsewhere (Volatile Reaction 2.85 s against 2.17 s). This is a change of the measure made after seeing a result; both numbers are stated for that reason.
- Not in the game yet: the calibration level and RAIZHELL c5 are the open checks (ROADMAP checklist).

### All portal modes (2026-11-30, developer: "Add all other modes")

**Indexes** (`scripts/build_mode_index.py --mode <mode> --fly --time-limit 12`, which replaces `build_ship_index.py`; one file per mode, `data/sections/s1/copy_index_<mode>.json.gz`) `[VERIFIED 2026-11-30 runs\mode_indexes.log]`:

| Mode | Candidates after the static filters | Kept | From levels | How shown passable | Main losses at this step |
|---|---|---|---|---|---|
| ship | 1,919 | 1,688 | 1,232 | 1,414 flown, 274 continuations on trust | 195 tighter than 2 blocks, 36 undecided |
| UFO | 528 | 381 | 308 | 305 flown, 76 on trust | 140 tighter than 2.5 blocks, 7 undecided |
| wave | 127 | 75 | 59 | 56 flown, 19 on trust | 52 tighter than 3 blocks |
| ball | 1,025 | 409 | 398 | all flown and timed | 278 with a press under 70 ms, 244 undecided, 94 not at their portal |
| spider | 98 | 12 | 12 | all flown and timed | 65 undecided by the narrow search |
| robot | 37 | 18 | 18 | all flown and timed | 10 with a press under 70 ms, 9 undecided |

- **Wider object rules for these indexes** (the developer's "use all sections"; the cube index is unchanged): every hazard class of the game's object table is taken with the table's hitbox (saw blades above all), not only the hitbox twins of allowed spikes; gravity portals and gravity-flipping orbs and pads inside a section are kept. That raised the ship index from 670 to 1,688 sections and made a ball index possible at all (97 candidates before, 1,025 after). **None of these classes has been checked in the game by us** (10 to 68 classes per index: ship 68, ball 66, UFO 64, wave 44, robot 31, spider 10); a level's report lists the ones it uses (`playable_parts.pending_object_classes`).
- **Two mistakes of mine found on the way:** a portal counted as "free mode" whenever key 111 was present, also with value 0; and ball and spider sections were first taken from the dataset's own test runs, which mostly started at another height than the portal's and so in another corridor (47 ball and 3 spider sections). They are flown again from the portal's height.
- **Thin modes:** spider (12) and robot (18). Spider: the narrow search decides only a third of the candidates. Robot: only sections whose portal stands on the ground are taken, because the robot has no corridor to lay it by. Both are used, with few sections to choose from.

**In the generator** (`CopyGenerator.build`, `ship_segment`, `ship.copy.modes`): the plan still alternates cube and "ship" segments; every "ship" segment gets one of the modes that have sections, in a seeded order, each once before any repeats. A mode stretch is laid like a ship stretch: entry portal of the mode on the ground, sections moved onto the corridor that portal gives (ball 8 blocks, spider 9, the others 10), 4 open blocks between sections, the funnel and a cube portal at the end. New: after a section that can turn gravity over (every ball and spider section; any section with a gravity portal, blue orb or pad) a column of normal-gravity portals puts it back, and a normal-gravity portal sits in the exit opening, so the next section and the cube never start upside down. The route is checked by modes only (cube, the mode, cube; the right way up at the end), since a ball flips with every press. Tap timing is checked in ball, spider and robot stretches; flying modes are judged by their tightest squeeze, as before. Orbs, pads and portals per stretch stay under 85% of the band's density limits. A stretch that cannot be validated falls back to the old ship corridor.

First level, RAIZHELL c6: cube, ball, cube, wave, cube, ship, cube; playable (`sm`, simulator) in 345 s; 38/38 aimed presses on their hit.

### Rounds c6 and c7: every stretch copied, all modes (2026-11-30) `[VERIFIED runs\m5_copy_eval\c6.json, c7.json]`

**c6** (10:21 to 11:00): 5/5 playable (`sm`, simulator), all six bars pass (C2 lowest 0.957, C3 0.64, C4 3.73 s, C5 0.874, C6 1.0), no fallback. Two things seen in it:

1. The mode order was shuffled by the seed alone, so every song got ball, wave, ship first; UFO and spider only appeared in Pixelland (five slots), robot nowhere. **Fix:** the order depends on the song too.
2. **Spider sections are not trusted.** In Pixelland's spider stretch the simulated path runs flat along the bottom of the corridor, under rows of half spikes that sit one block higher, as if on a floor; no press is needed. 10 of the 12 spider sections are like that `[VERIFIED copy_index_spider: presses = 0 in 10 of 12]`. Either the drawing lost the floor those spikes stand on, or the corridor rule for the spider (9 blocks) is off by a block; that cannot be settled without the game. **Fix:** tap-mode sections must need at least one press per 4 s in the simulator (ball 351 of 409, robot 18 of 18, spider 2 of 12), and a mode with fewer than 6 usable sections is not used: **spider is out for now.**

**c7** (11:02 to 11:54), judged by the developer's bars of 2026-11-30:

| Song | Modes between the cube stretches | C1 | C2 | C3 | C4 | C5 | C6 | Pieces (mode) | Generation |
|---|---|---|---|---|---|---|---|---|---|
| RAIZHELL | wave, ship, robot | yes | 39/39 | 0.767 | 2.35 s | 0.948 | 1.0 | 38 (9) | 345 s |
| Werq | ball, wave, robot | yes | 52/53 | 0.720 | 3.20 s | 0.948 | 1.0 | 54 (11) | 688 s |
| Volatile Reaction | UFO, ship corridor (fallback), ship | yes | 53/53 | 0.556 | 2.76 s | 0.942 | 1.0 | 45 (10) | 857 s |
| Pixelland | robot, ship, ball, wave, UFO | yes | 73/74 | 0.507 | 3.38 s | 0.940 | 1.0 | 69 (14) | 1,046 s |
| Synthetic 128 | wave | yes | 22/23 | 0.640 | 2.59 s | 0.874 | 1.0 | 13 (2) | 141 s |

**All six bars pass:** C1 5/5; C2 lowest 0.957; C3 median 0.640; C4 3.38 s; C5 0.874; C6 1.0 (219 pieces, cube and mode pieces together).

- 14 of the 15 mode stretches are copied. **One fell back to the old ship corridor:** a 28 s robot stretch in Volatile Reaction, where seven attempts each had a robot press under 70 ms on the search's path (4 to 67 ms). With 18 robot sections there is little to swap in.
- Each level uses 9 to 19 object classes that are not on the allow-list (hitboxes from the game's object table), listed in `report.json`.
- "Playable" is the simulator's verdict with timing judged per stretch. Nothing of copy mode has been played in the game yet.

### First in-game playtest of copy mode (2026-11-30, RAIZHELL c7) and round c8

Log: [playtests/2026-11-30_copy_mode.md](../playtests/2026-11-30_copy_mode.md). The developer died at 5 to 6% on every attempt. At that place a copied piece has a yellow pad on the floor under a block with hanging spikes; touching the pad throws the cube into the spikes, and the validator's path jumps over the pad without touching it. The level did what the simulator said; the way through is one a player does not look for.

- **Rule added:** `build_copy_index.py` drops a section when the comfortable path passes less than 2.5 blocks above a pad without touching it. 100 sections; the cube index has 2,804 (2,898 before).
- **RAIZHELL c8** `[VERIFIED m5_copy_eval.py on raizhell_c8_s0]`: playable (`sm`, simulator), aimed presses 32/33, important beats 0.667, longest empty cube stretch 3.87 s, covered 0.942, 39 pieces from 39 levels; modes wave, ship, robot. The other four songs were not regenerated.
- **What this says about the bars:** C1 to C6 all passed for c7, and the level could not be played past 6% by its first player. The bars measure what the simulator can do in fair time; they do not measure whether a player can see what to do. Bar C7 (the developer's verdict) is the one that counts, and each such place found in play becomes a rule.
- The developer also asked about the white outlines: every rectangle is one default block stretched, whose outline stretches with it. Cosmetic; not changed.
- The calibration level has not been played yet.

### In the game, wide stretched blocks are not solid everywhere (2026-11-30): rectangles become grids of blocks

Second playtest report of the day ([log](../playtests/2026-11-30_copy_mode.md)): in Werq c7 and RAIZHELL c8 the developer fell through a floor he was standing on. Every rectangle had been one block stretched to its size, up to 79 blocks wide; the simulator takes that as solid everywhere. `[ASSUMPTION]` the game only collides with objects positioned near the player, so far from its centre a very wide object is not there.

- **Change:** a rectangle is laid as a grid of ordinary blocks, the leftover column and row scaled down (`rect_objects`). Section 15's finding stands (rectangles with real edges keep the presses); only the drawing changes. Levels have 2 to 3 times as many objects.
- The empty-stretch measure along the path now merges the blocks back into rectangles before it looks at their ends (otherwise every block seam would count as something to react to).
- The calibration level is rebuilt with the same drawing: T1 is ten blocks squashed to half height, T2 twelve ordinary blocks and a strip 0.4 blocks wide.
- Round **c9**: all five songs regenerated with this and with the pad rule.

**Round c9 result** `[VERIFIED runs\m5_copy_eval\c9.json]` (pad rule, rectangles as grids of blocks): 5/5 playable (`sm`, simulator), no mode stretch fell back; C2 lowest 0.97, C3 median 0.60, C5 0.884, C6 1.0 pass; **C4 fails: 5.67 s** in Volatile Reaction (the other four at most 3.97 s; bar 4.0 s), not looked into yet. In the game RAIZHELL c9 was played far enough for a third report: thin, almost invisible obstacles, and the question why the level looks generated ([log](../playtests/2026-11-30_copy_mode.md)). The answer is in the drawing: only the reachable hitboxes are copied, merged into rectangles and redrawn as default blocks. Proposed to the developer: paste the source levels' own objects; decision open.

### Full copy: the source levels' own objects (2026-11-30, developer: "just do full copy")

After RAIZHELL c9 the developer asked why the level "seems generated instead of a simple mix and match" ([playtest log](../playtests/2026-11-30_copy_mode.md), third report). It was: only the reachable hitboxes were copied, merged into rectangles and redrawn as default blocks. Decision: paste the source's own objects, decoration and colours included. **This lifts the rule of 2026-11-26 "no scenery, every object needs a gameplay purpose" for copied pieces** (it still holds for anything the generator adds itself).

**How** (`gdmaker/data/source.py`, `CopyGenerator._source_objects`, `cube.copy.full_copy`):

- Every piece is laid twice. The **rectangle version** is what the simulator validates, as before. The **exported level** gets, for the same stretch of the source level, the level's own solids, hazards, orbs, pads and gravity portals where they stand when the player is level with them (the section dataset's `settle`), and its decoration unless a move/toggle/spawn/stop trigger drives it or it is invisible there. Triggers, other portals, collectibles and unknown objects are left out. The blocks the generator adds itself (rebuilt ground, floor between pieces, funnels, portals, gravity resets) stay plain.
- **Colours.** For each object its main and detail colour are read as the source level has them when the camera reaches it: its colour channels advanced by its colour, alpha and toggle triggers up to there `[REUSED gd-levelgen render.py VisualState, parse_colors, default_channels; MIT]`. Each distinct colour (rgb, opacity, blending) becomes one channel of the new level (1 to 999), so pieces from different levels cannot disturb each other. At the start of every piece four colour triggers set background, ground, line and second ground to the source's colours there. Fades are taken as finished; pulses, moving and rotating parts are frozen or missing.
- **Is the exported level the validated one?** The validated path is replayed on the exported level; if the player dies, a narrow search looks for any way through; a piece where neither works goes back to its rectangle version (`report.json` -> `export.check`).
- **Pictures:** `scripts/render_game_look.py` draws a level with the game's own sprites and colours `[REUSED gd-levelgen Renderer; reads the installed game's sprite sheets in place]`.
- The raw level files must be on disk (`data/raw/yusp48`, 23 GB); a lookup of where each level sits is built once (`data/sections/s1/raw_offsets.json`, about 3 minutes) and one of where each section starts (`section_x0.json`, 100 s).

**First full copies** `[VERIFIED generate_level.py output, 2026-11-30]`:

| Level | Objects (decoration) | Colours | Validated path replayed on the export | Search on the export | Pieces back to rectangles | Generation |
|---|---|---|---|---|---|---|
| Synthetic 128 f1 | 4,500 (2,974) | 27 | dies at x 5455 | pass | 0 | 110 s |
| RAIZHELL f1 | 9,460 (5,365) | 39 | dies at x 888 | pass | 0 | 204 s |

- **Honest state:** on both levels the frame-exact path of the rectangle version does not survive on the exported level, and a fresh search does. So the two are not physically identical (the rectangles round edges to half a unit, leave out what is out of reach, and are clipped to the corridor in the mode stretches); the exported level is passable in the simulator, but **tap timing and sync were judged on the rectangle version**, not on what is exported. Not looked into further yet.
- The pictures show source levels' lettering and signatures (a creator's name, "THANK YOU") inside the pieces: more of other players' work than before. The levels stay on the developer's PC (D-015, D-018).
- Not played in the game yet in this form.
