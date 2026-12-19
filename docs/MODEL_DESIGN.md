# MODEL_DESIGN — generation approach

> **2026-11-26, M5 redesign steps 2 and 3:** the `sm` tap limit is 70 ms and windows are measured with `playability.comfortable` (D-017). The training data of the section model is the section dataset `data/sections/s1` (layouts as rectangles, jump lists of comfortable presses); format and decisions in [M5_REDESIGN.md](M5_REDESIGN.md) §16 and §17.

> **Proposed next (2026-11-26, awaiting the developer's approval): [M5_REDESIGN.md](M5_REDESIGN.md)**, a model that writes whole sections in the style of rated levels, told where the jumps should fall. Nothing of it is built. Everything below describes what exists today.

Status (2026-11-26, end of day): **the current generator config is `configs/generate_terrain_t1.json` (terrain mode): cube sections are runs of consecutive pieces of real levels, in their real order and relative heights, on block floors, re-spaced to the music.** Every object has passed the purpose test; no scenery; no model-invented pieces. Five songs: all playable (easy) and synced, three times denser than the baseline, still four times sparser than real levels. M5 is not passed (three pre-registered measures fail, no in-game check).

Before that (same day, after the developer's review of RAIZHELL g1): `configs/generate_patterns_f1.json`, the same pieces placed singly on flat ground: clean but as sparse as the baseline.

Earlier status: **M3 rule-based baseline built (2026-11-23). M5a pattern library built (2026-11-26): cube obstacles come from chunks of real levels. M5b chunk model trained once on Kaggle (2026-11-26): it generates new chunks, 31% of which pass the simulator. M5 not passed: levels are more varied but still far sparser than real ones.** The baseline is the benchmark every learned model must beat (MASTER_PROMPT §6, M3/M5).

## Candidate approaches (to compare at M5)

| Family | Notes | Status |
|---|---|---|
| Rule/template-based baseline (M3) | Music → plan → calibrated templates on beats → validator repair | **Built 2026-11-23** (see below) |
| Autoregressive tokens over gameplay-only events | Grid- or beat-relative positions; event + beat-shift tokens | **First version built 2026-11-26 (M5b)** at chunk scale: see "The M5b chunk model". Whole-level version: candidate |
| Hierarchical planner + local pattern model | Plan layer sets mode/density; small model fills segments | Candidate |
| Retrieval of human patterns + constraint assembly | Patterns mined from the dataset, assembled to fit the plan | **Built 2026-11-26 (M5a)**, see "The M5a pattern generator" |
| Small diffusion / masked grid model | Segment-level infill | Candidate |

Literature notes that shape this choice: [research/literature.md](research/literature.md) (summary in [RESEARCH.md](RESEARCH.md)).

**Provisional direction (D-009, 2026-11-22):** a staged pipeline.
1. *Placement* from the music, done by the planner (rule-based; the baseline and the learned model share this stage).
2. *Choice* of object/mode/y for each slot: templates at M3, a small learned model at M5.
3. *Validate and repair* against the simulator.

Why:
- DDC splits "where" from "what".
- Beat-aligned representations gave large gains (2311.13687: triplet F1 59.2 vs 9.2).
- gd-levelgen's end-to-end model under-produced gameplay.

An end-to-end event-token model stays as an M5 comparison. `[REPORTED literature; ASSUMPTION that it transfers]`

## The M3 baseline (built)

- **Placement (where), v2 (2026-11-25):** on the music's accents (`cube.placement = "accents"`, RESEARCH §2.13).
  - beats and half-beats with a real hit, strongest first;
  - the density target follows loudness and busyness;
  - repeated sections reuse their pattern.
- **Placement (where), v1:** every `stride` beats, counted from the downbeats (still available as `placement = "stride"`).
  - stride 4 when the section's loudness intensity is < 0.45, else 2 (`configs/generate_easy.json`);
  - drops get a yellow pad, whose launch is on the beat.
- **Choice (what):** a seeded weighted draw among easy templates. Weights: spike 5, double 2, step 1, orb_up 1. Doubles only at intensity ≥ 0.75 and mostly on strong accents.
- **Modes:** intro and outro are cube; middle sections alternate ship/cube. Ship sections are 9-block corridors with 3-block pillars on every 2nd beat.
- **Sync by construction:** the template's calibrated press point (simulator) is placed on the beat.
- **Repair:**
  - each segment is validated alone (easy band, expected route);
  - the template nearest the problem is downgraded (orb/step/double → spike) or removed;
  - up to 12 rounds.
- **Results:** RESEARCH §2.12–2.14. This is the benchmark the M5 learned model must beat. M3 passed 2026-11-25 with v3 (accents + build-up/drop rule).
- **Gap filling (B-1, 2026-11-26):** after the accents are placed, any stretch longer than `cube.accents.max_empty_s` (4 s) gets a single spike on a beat near its middle, downbeat preferred, repeated until no gap is longer or nothing fits. At the two ends of a section only half the allowance is left, so two sections meeting can't add up to a long gap (`Generator._fill_gaps`; these obstacles are marked `kind="fill"`). The pattern remembered for repeated sections holds accent obstacles only, so fills never get copied onto a section that has real hits. `metrics.empty_stretches(level)` reports the longest stretches with nothing to react to, and `report.json` carries it as `longest_empty_stretches_s`. Pre-register "longest empty stretch" as an M5 metric too.

## The M5a pattern generator (built 2026-11-26)

Code: `gdmaker/data/chunks.py` (cutting), `gdmaker/generate/patterns.py` (measuring, library), `gdmaker/generate/assemble.py` (placing), `configs/generate_patterns.json`. Everything else is the M3 baseline: plan, ship sections, repair, validation.

- **Cutting.** Cube stretches of real static levels are cut at *rest spots* (three or more columns of flat floor with four free rows above). Heights are stored relative to the entry floor, so a chunk from a raised platform can stand on the ground.
- **Measuring.** Each distinct chunk is simulated alone: playable (easy), press points = centres of the timing windows, pressing every press at its centre survives, length up to the landing. No-press chunks must also survive with thickened hazards.
- **Placing.** For each musical hit, strongest first (same candidates and density target as the baseline):
  - size class by the hit: off-beats and quiet sections get *small* patterns (at most 2 columns, one press), the biggest downbeat hits *big* ones (3 to 16 columns), the rest *medium* (at most 6 columns);
  - the first press goes on the hit; further presses must each fall within 35 ms of a beat or half-beat after one common shift, and well inside their window;
  - weighted draw: more creators = more likely; already used in this level = less likely;
  - footprint from the first press to the landing plus one block, at least 2 blocks from its neighbours.
- **Gap fills** (B-1) use small patterns instead of always a single spike.
- **Scenery.** No-press patterns (blocks to run under, pads over spikes) are added last, up to 3 per 10 s, left edge on a beat. They never count as "something to play".
- **Which chunks:** only those built by 3 or more creators (D-014): 123 press patterns and 111 scenery patterns today.
- **Repair:** a pattern that makes its segment fail is replaced by a single spike, then removed; scenery is removed straight away.

**What it cannot do (honest limits):**
- It still builds on flat ground: obstacles with gaps between them, not continuous terrain. Chunks wider than 16 blocks are not cut, and nearly all large chunks are one-offs.
- Only 11 object classes. Two thirds of the gameplay objects in real cube stretches are other classes (outline blocks, ground spikes).
- Only cube sections. Ship sections are the baseline's corridor; ball, UFO, wave, robot and spider are not generated at all.
- No decoration.

## Terrain mode (M5c, built 2026-11-26)

Code: `gdmaker/data/chunks.py` (`sequence_of_region`, `runs_of_items`), `gdmaker/generate/terrain.py`, `configs/generate_terrain_t1.json`. Decision D-015.

- **Run:** the pieces between the rest spots of one real cube stretch, in order, each with the change of floor height after it; includes plain steps up and plain drops.
- **Kept from the real level:** the pieces (purpose-tested), their order, the height each stands on relative to the start of the run.
- **Adapted:** the flat floor between two pieces is as long as it takes for the next piece's first press to land on the next chosen hit. Floors above the ground are plain blocks filled down to the ground; the three columns a rising piece ends on are filled too, so nothing floats and nothing is hollow.
- **Hits:** as in the baseline (strongest first, as dense as the music is busy), at least 0.5 s apart, plus a beat wherever more than 4 s would stay empty.
- **Choosing runs:** weight = (distinct pieces)² × (1 + 4 × height changes) ÷ (1 + times its pieces were already used in this level); a run is not reused while unused ones remain. Without the variety term one piece was used 21 times; without the height term most sections stayed flat (RESEARCH §2.21).
- **Ends:** a run that is used up, or would climb above 5 rows, ends: the floor stops, the cube drops to the ground, the next run starts there.
- **When a piece does not fit on its hit** (too close to the last one or to the section end): the most common small piece goes on that hit instead, on the current floor, and the run continues at the next hit.
- **Safety net:** each section is validated alone; a failing one is rebuilt from other runs up to 3 times, then replaced by single patterns on flat ground.

**Honest limits:**
- Only 235 of the 1,655 placeable runs have three or more distinct pieces; the rest repeat one or two small pieces. That is what the 11 allowed object classes and the easy band leave of real levels.
- The floors are plain block fill. Real levels build their floors from many block types and at many heights.
- No-press pieces (pad launches) inside a run cut the run; they are not placed yet.
- Ship sections are still the baseline's corridor; no other modes.

## The M5b chunk model (first run 2026-11-26)

Code: `gdmaker/generate/chunk_tokens.py` (chunk ↔ integers), `kaggle/m5b_chunk_model.py` (training and sampling, runs on Kaggle), `scripts/m5_patterns.py export-tokens | measure-generated | similarity`, `configs/generate_patterns_g1.json`.

- **Why a model at all:** the chunks several creators share are small. Large structures are one creator's design and are not placed (D-014). A model trained on all chunks can produce large shapes that nobody built.
- **Representation.** One chunk = `BOS, OK|NOK, P<presses>, W<columns>, (O<object:rotation:flip>, X<step right from the previous cell>, Y<height above the entry floor>) per cell, EOS`. Cells are sorted left to right, bottom to top. 496 tokens (every value seen in at least 3 chunks). `OK/NOK`, `P` and `W` come from the simulator measurement and are the control handles: at sampling time we ask for "playable, k presses, w columns".
- **Training data:** 5,046 chunks for training and 282 for validation (5%, by hash of the chunk); both playable and unplayable ones, drawn in proportion to the square root of the number of creators (capped at 20). 317 chunks with a rare value and 105 longer than 128 tokens are left out. No audio: sync comes from placement.
- **Model:** decoder-only transformer, 4 layers, width 192, 4 heads, 2.0 M weights. AdamW, learning rate 3e-4, batch 128, 60 epochs; the weights with the best validation loss are kept.
- **Decoding constraints:** the grammar is enforced while sampling (after the four prefix tokens only object, x, y in turn; `EOS` only where an object could start), nucleus sampling with p = 0.95, temperature 1.0. Physics is not enforced while sampling; every sample is measured in the simulator afterwards.
- **Use in the generator** (`cube.patterns.generated`): generated chunks that pass the simulator join the pools if they have at least 4 objects and share at most half of their cells (Jaccard index 0.5) with any real chunk built by fewer than 3 creators.

## Representation and tokenisation
See "The M5b chunk model" for the chunk-level tokens. A whole-level representation is not designed yet.

## Conditioning scheme

**Evidence (M4 song pilot, RESEARCH §2.16):** in real levels paired with their real songs, object positions carry almost no readable onset-level information (median lift 0.007 on 299 rated levels and 0.000 on 533 older ones, against a pre-set bar of 0.10), and no coarse link between object density or speed and the song's energy.

**Proposed scheme (D-013 update; needs the developer's confirmation before M5 starts):**
- **Music enters through the plan, not through training pairs.** The planner turns the song into a time grid of *slots* (hit times and strengths, section, intensity, mode), as it does today.
- **The learned model fills the slots:** given the slot grid plus difficulty controls, it chooses which obstacle pattern goes where and how patterns chain. It learns that from the static-gameplay levels in dataset v1, re-expressed on each level's own rhythm grid (object spacing in beats), which needs no audio. `[ASSUMPTION: that such a grid can be recovered from object spacing; first M5 experiment]`
- **Sync stays guaranteed by construction** (calibrated press points on hits, D-012), and playability by the validator.
- **Not ruled out:** coarse music conditioning (energy → density) if a cleaner measurement later finds it in the data.

## Training recipe and budget
- Compute: free Kaggle/Colab (developer decision, 2026-11-22). The dev PC has no NVIDIA GPU, and Smart App Control blocks PyTorch there.
- Any single job expected to exceed ~2 GPU-hours needs the developer's approval.
- **M5b run g1 (2026-11-26):** Kaggle T4, 11.5 min in total = about 0.2 GPU-hours (4 min training, 7 min sampling 25,600 sequences). Private notebook `atomictime/gdmaker-m5b-chunk-model`, private dataset `atomictime/gdmaker-chunks-v1`.

## Decoding constraints
- Chunk model: grammar mask while sampling, simulator selection afterwards (see "The M5b chunk model").
- Section model, run R: grammar, no zero-size rectangle, and a length rule, enforced word by word (see "Results per run", run R).
- Placement: sync tolerance, footprint gaps, orb/pad budget, then validate-and-repair per segment (M3/M5a).

## Evaluation metrics (to pre-register before M5)
_Draft list from the M0 literature review; finalise at M3/M5_ (full table: [research/literature.md](research/literature.md) "(e) Metrics to pre-register"):

| Metric | What it measures |
|---|---|
| Validator pass rate | Reported **before and after repair**, so a strong repair step can't hide a weak model; "unknown" verdicts reported separately |
| Music alignment | Share of required inputs within ±tolerance of a beat/onset (candidates: 30 ms and 1 beat); section-density vs loudness correlation |
| Audio dependence | True vs shuffled audio (for any model that takes music features) |
| Controllability | Realised vs requested density/difficulty (rank correlation, MAE) |
| Degeneracy / coverage | Hazards, orbs and portals per 100 beats vs human levels; loop collapse; extreme-density windows |
| Human-likeness | Distribution distance of pattern/spacing statistics to human levels; small blinded playtest |
| Novelty | Nearest-training-level distance; duplicate rate |
| Cost | Generation time per song; GPU-hours per training run |

Splits are by song and by creator/level ID.

### M5a pre-registration: pattern library (written 2026-11-26, before any pattern level was generated)

**What is being tested.** Candidate "retrieval of human patterns + constraint assembly": short cube chunks cut from real static levels (`gdmaker.data.chunks`), each measured alone in the simulator (`gdmaker.generate.patterns`), then placed by the M3 planner so that their presses land on the music. Ship sections are unchanged. A generative chunk model trained on Kaggle (M5b) will be judged on the same measures.

**Fixed evaluation set.** The five songs of M3 (RAIZHELL, Werq, Volatile Reaction, Pixelland, Synthetic 128), seed 0, easy band, speed 1x. Baseline = the v4 levels (Synthetic 128: v3, which v4 would not change), config `configs/generate_easy.json`.

| # | Measure | How it is computed | Bar for "beats the baseline" |
|---|---|---|---|
| 1 | Playability | `validate(level, band="easy")` on the whole level; share of segments playable **before** repair and after; "unknown" counted separately | 5/5 levels playable (easy) after repair (baseline: 5/5). Before-repair rate reported, no bar |
| 2 | Music alignment | D-012 (`gdmaker.sync`): every required tap has its target inside its timing window; median offset at most 50 ms. Also reported: maximum offset, share within 30 ms | 5/5 levels SYNCED (baseline: 5/5). The offsets may get larger than the baseline's 3 ms, because a multi-press chunk can only be shifted as a whole; they must stay inside the D-012 tolerance |
| 3 | No empty stretches | `metrics.empty_stretches` | Longest stretch at most 4.0 s in every level (baseline: 3.9 s) |
| 4 | Variety | Distinct obstacle patterns per level (cube sections); Shannon entropy of pattern use, in bits | At least 3 times the baseline's distinct count on every song (the baseline has at most 5 templates) |
| 5 | Human-likeness | Cube sections only, against the cube stretches of real static levels in the **validation** split (same length/object filter): (a) gameplay objects per 100 blocks, (b) Jensen-Shannon distance between the histograms of object height (rows 0-9) | Closer to the real levels than the baseline on both (a) and (b), on the mean over the five songs |
| 6 | Originality | From the library's source records: seconds of the longest stretch of a generated level that comes from one training level; number of chunks taken from the same training level | No stretch longer than 2.0 s from one level; at most 3 chunks from the same level per generated level. (The baseline copies nothing.) |
| 7 | Cost | Wall time per song | Reported; no bar |
| 8 | In-game | The developer plays at least one level (checklist in ROADMAP) | Beatable, nothing unfair, and it "looks more like a designed level" than v4 |

- **Not measured at M5a:** controllability (there are no new controls yet; M6) and audio dependence (the chunks never see audio; sync comes from placement).
- **Known weakness of measure 5:** real levels contain many object classes the generator may not place yet (outline blocks, ground spikes: about two thirds of the objects in real cube stretches of the dev subset). So "closer than the baseline" is a low bar; the absolute distance is reported too.
- **Exit of M5** needs measures 1-6 and 8 to hold. Measure 6 is the "without worse originality" condition of the milestone.

## Results per run

### M5a pattern library, run p1 (2026-11-26)

`[VERIFIED 2026-11-26 runs/m5_eval/20261126-061548/eval.md; levels in artifacts/generated/*_p1_s0]` Five songs, seed 0, `configs/generate_patterns.json`, library v1 (234 patterns built by 3+ creators). Baseline: the v4 levels (Synthetic 128: v3).

| Song | Playable (easy) | Segments playable before repair | Taps on their hit | Max offset | Longest empty stretch | Distinct obstacle patterns (baseline) | Scenery pieces | Objects per 100 blocks (baseline) | Time (baseline) |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Synthetic 128 | yes | 3/3 | 16/16 | 32 ms | 3.3 s | 14 (4) | 6 | 40.7 (58.5) | 2 min (3) |
| RAIZHELL | yes | 7/7 | 40/40 | 5 ms | 3.9 s | 39 (3) | 20 | 32.2 (21.2) | 7 min (16) |
| Werq | yes | 8/8 | 47/47 | 8 ms | 3.4 s | 23 (3) | 24 | 22.5 (23.2) | 11 min (32) |
| Volatile Reaction | yes | 8/8 | 45/45 | 5 ms | 3.4 s | 30 (4) | 21 | 31.3 (32.2) | 12 min (21) |
| Pixelland | yes | 12/12 | 89/89 | 25 ms | 3.7 s | 65 (4) | 39 | 31.5 (24.3) | 11 min (27) |

Against the pre-registered bars:

| # | Measure | Result | Bar met? |
|---|---|---|---|
| 1 | Playability | 5/5 playable (easy); 38/38 segments playable before any repair; no "unknown" | **Yes** |
| 2 | Music alignment | 5/5 SYNCED; median offsets 2.5 to 3.2 ms; largest 32 ms; 235 of 237 taps within 30 ms | **Yes** |
| 3 | No empty stretches | longest 3.9 s | **Yes** |
| 4 | Variety | 14 to 65 distinct obstacle patterns per level against 3 to 4; entropy 3.8 to 5.9 bits against 0.7 to 1.6 | **Yes** (at least 3.5 times on every song) |
| 5a | Objects per 100 blocks | model 31.6, baseline 31.9, real levels 382 | **No.** Not closer than the baseline, and both are 12 times sparser than real levels |
| 5b | Height histogram (JS distance to real levels) | model 0.455, baseline 0.543 | Yes, but see the note |
| 6 | Originality | no chunk traceable to one or two training levels (all were built by 3+ creators) | **Yes** |
| 7 | Cost | 2 to 12 min per song, about half the baseline's time (the timing-window speed-up helps both) | reported |
| 8 | In-game | not played yet | open |

- **M5 is not passed.** Measure 5a fails and measure 8 is open.
- **What 5a says in plain words:** the new levels are far more varied, but they are not more *built*. A pattern is a few objects, like a template was; the space between obstacles is still bare ground. Real cube sections have about 12 times as many gameplay objects per block, because they are continuous terrain. This is the number behind "still bare bones".
- **Note on 5b:** in real levels 45% of the gameplay objects sit in row 9 or higher and all land in the histogram's last bin, so the registered measure is dominated by one bin. Restricted to rows 0 to 8 (post hoc, not registered) the distances are 0.102 (model) and 0.280 (baseline).
- **Before-repair rate of the baseline** was not recorded in the v4 reports, so it cannot be compared; the code records it from now on.

### M5b chunk model, run g1 (2026-11-26)

`[VERIFIED 2026-11-26 runs/kaggle_m5b/output/ (training log, generated_chunks.json), runs/m5_measure_generated.log, data/patterns/v1/kaggle/generated_library.json]`

| Measure | Result |
|---|---|
| Validation loss (cross-entropy per token) | 2.32 after epoch 0, best 1.150 at epoch 25 (perplexity 3.16), 1.26 at epoch 59: it overfits after about 25 epochs |
| Sampling | 25,600 sequences asked (400 for each of 4 press counts × 16 widths); 25,490 finished; 23,199 not in the training data; 21,114 distinct chunks; 0 malformed |
| **Simulator pass rate** (random sample of 4,000) | **31.4% playable (easy)** = 1,254 chunks. Real chunks: 49% (2,829 of 5,750) |
| Why the others fail | cannot be passed 1,472; outside the easy limits 1,207; dies with centred presses 49; no safety margin 16; unknown 2 |
| Control: number of presses asked = measured | 59% of the playable ones |
| Size | 739 of the 1,254 are at least 6 columns wide (real chunks built by 3+ creators: 6) |
| Similarity to the nearest one-off real chunk (Jaccard) | median 0.47; 63% at most 0.5; 4.9% above 0.8 (near-copies, not used) |
| Usable in the generator (4+ objects, similarity at most 0.5) | 714 (356 no-press, 282 one press, 73 two, 3 three) |

**One level with them** (`RAIZHELL g1`, `configs/generate_patterns_g1.json`, seed 0) against p1 and v4 `[VERIFIED 2026-11-26 runs/generate_raizhell_g1.log, m5_eval]`:

| RAIZHELL | Playable (easy) | Before repair | Taps on their hit | Max offset | Longest empty stretch | Distinct obstacle patterns | Objects per 100 blocks |
|---|---|---:|---:|---:|---:|---:|---:|
| v4 (baseline) | yes | not recorded | 39/39 | 4 ms | 3.6 s | 3 | 21.2 |
| p1 (real chunks) | yes | 7/7 | 40/40 | 5 ms | 3.9 s | 39 | 32.2 |
| g1 (real + generated) | yes | 7/7 | 40/40 | 22 ms | 3.5 s | 40 | 42.0 |

- 27 of the 58 patterns placed in g1 came from the model.
- **Reading:** the model works as a source of new, larger shapes, and a third of what it produces is playable without any physics knowledge built in. Density rises (21 → 32 → 42 objects per 100 blocks) but real levels have 382: the level is still obstacles on flat ground.
- **Not done:** the other four songs with g1 (only RAIZHELL was run); a pass rate per condition; any tuning (epochs, size, temperature). Some generated shapes look scruffy in the preview (loose floating pieces, a cloud of spikes in mid-air); nothing filters for looks.

### Fidelity config, run f1 (2026-11-26)

After the developer's review (RESEARCH §2.20): dataset fidelity before novelty, every object with a gameplay purpose.

| RAIZHELL | Pieces | Scenery | Model-invented pieces | Distinct obstacle patterns | Objects per 100 blocks | Playable (easy) | Taps on their hit |
|---|---:|---:|---:|---:|---:|---|---:|
| v4 (baseline) | 40 templates | 0 | 0 | 3 | 21.2 | yes | 39/39 |
| p1 | 41 + 20 scenery | 20 | 0 | 39 | 32.2 | yes | 40/40 |
| g1 (reviewed and rejected) | 40 + 20 scenery | 20 | 27 | 40 | 42.0 | yes | 40/40 |
| **f1** | 39 | 0 | 0 | 39 | 20.4 | yes | 39/39 |

`[VERIFIED 2026-11-26 m5_eval on artifacts/generated/raizhell_{v4,p1,g1,f1}_s0]`

- **What changed for f1:** library `library_purpose.json` (921 real patterns after the purpose test), pieces from any number of creators, scenery off, generated pieces off.
- **Reading:** f1 obeys both rules of the review, and keeps the variety (39 distinct patterns against 3). It does not look more built than v4: same density. Only RAIZHELL was generated.
- **Against the pre-registered measure 5a** (density closer to real levels than the baseline): f1 fails it, like p1.

### Terrain mode, run t1 (2026-11-26)

`[VERIFIED 2026-11-26 runs/m5_eval/20261126-094034/eval.md; levels in artifacts/generated/*_t1_s0]` Five songs, seed 0, `configs/generate_terrain_t1.json`. Baseline: the v4 levels (Synthetic 128: v3).

| Song | Playable (easy) | Sections playable on the first build | Taps on their hit | Max offset | Longest empty stretch | Distinct obstacle patterns (baseline) | Objects per 100 blocks (baseline) | Real levels used | Time |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Synthetic 128 | yes | 3/3 | 12/12 | 4 ms | 3.3 s | 7 (4) | 153 (59) | 4 | 1 min |
| RAIZHELL | yes | 7/7 | 37/37 | 33 ms | 3.9 s | 18 (3) | 69 (21) | 12 | 5 min |
| Werq | yes | 6/8 | 47/47 | 5 ms | 3.9 s | 23 (3) | 76 (23) | 12 | 5 min |
| Volatile Reaction | yes | 8/8 | 41/41 | 4 ms | 4.15 s | 19 (4) | 67 (32) | 14 | 7 min |
| Pixelland | yes | 11/12 | 72/72 | 64 ms | 3.7 s | 40 (4) | 73 (24) | 23 | 11 min |

(Sections include the ship sections. All 23 cube sections were built as terrain; three needed a second build.)

Against the pre-registered bars:

| # | Measure | Result | Bar met? |
|---|---|---|---|
| 1 | Playability | 5/5 playable (easy); 35/38 sections on the first build; no "unknown" | **Yes** |
| 2 | Music alignment | 5/5 SYNCED; medians 2.3 to 3.1 ms; one tap in Pixelland 64 ms and two in RAIZHELL up to 33 ms from their hit (each hit still inside its timing window) | **Yes** by D-012; the 64 ms tap is worse than anything in the baseline |
| 3 | No empty stretches | 3.3 to 3.9 s on four songs; **4.15 s on Volatile Reaction** | **No** (one song, by 0.15 s) |
| 4 | Variety | 18 to 40 distinct patterns on four songs (5 to 10 times the baseline); **Synthetic 128: 7 against 4** | **No** on Synthetic 128 (a 40 s track with 12 pieces); yes on the other four |
| 5a | Objects per 100 blocks | model 87.7, baseline 31.9, real levels 382 | **Yes**, for the first time: closer than the baseline. Still more than 4 times sparser than real levels |
| 5b | Height histogram (JS distance to real levels) | model 0.604, baseline 0.543 | **No**: farther. The fill puts most blocks in rows 0 to 3; real levels have 45% of their objects in row 9 and above |
| 6 | Originality | by design a level now contains runs of real levels (D-015): 4 to 23 real levels per song, one run each | not comparable with the bar written before D-015 |
| 7 | Cost | 1 to 11 min per song | reported |
| 8 | In-game | not played | open |

- **M5 is not passed:** measures 3, 4 and 5b fail and 8 is open.
- **What improved over f1:** the density measure (5a) flips from fail to pass, and every cube section has built floors.
- **Not checked:** whether the 64 ms tap in Pixelland feels off; whether long plain platform tops read as empty in play (the empty-stretch measure counts a block floor as "something").

### M5 redesign, run A (reduced, on a CPU), 2026-11-27

`[VERIFIED 2026-11-27 runs/kaggle_m5r/A-cpu/output/ (Kaggle log, section_samples.json, check.json); scripts/m5r_check_samples.py --workers 2 --time-limit 60]` Kernel `atomictime/gdmaker-m5r-section-model-cpu`, version 1, `NO_GPU = "cpu"`. Same model and training file as run A (M5_REDESIGN §17): 5,613,225 weights; 4,920 training sequences, 1,484,270 tokens, from the first two data files of `s1`. The GPU run A was still queued on Kaggle when this one finished, so this is the run A result for now.

| Measure | Result |
|---|---|
| Training | 7.4 h on a Kaggle CPU, 832 tokens/s, 15 passes over the data (about 22 million tokens) |
| Validation loss (per token) | 4.44 after the first pass, **1.84 after the last** (perplexity 6.3); it fell on every pass and was still falling by 0.04 to 0.06 per pass. Training loss is the same (1.85), so no overfitting |
| Sampling | 48 samples, one per validation section with a jump list, no grammar mask; 2.2 h. 39 ended with EOS, 9 ran to the 1,024-word cap |
| **Well-formed** | **9 of 48 (19%)** |
| Why the others are not | a rectangle of width or height 0 (never in the data): 14; no end within 1,024 words (their real sections have 85 to 639 words): 9; a broken number or a stray word: 16. The slip comes after a median of 33 rectangles and objects written correctly |
| Copies of their prompt | 0 |
| The 9 well-formed ones | median 64 words against 258 for their real sections; two are empty (no rectangle, no object) |
| Simulator | 5 beatable, 4 not. **All 5 beatable ones need no press** (two are empty). The four well-formed samples whose jump list asks for presses (1, 3, 7, 8) are an empty layout and three that cannot be beaten |

- **Decision point of step 4 (M5_REDESIGN §9: "loss falls; samples are well-formed"): half met.** The loss falls cleanly. The samples are not well-formed, and not one of the 48 is a beatable section that needs a press. By the redesign's rule, nothing after this step starts without the developer.
- **Reading:** the model learns the token format: it writes dozens of correct rectangles and objects in a row. But after 15 passes it still slips once per section on average, often on something the data never contains (a zero size), and it does not know when to stop. The loss was still falling, so this model is undertrained, not at its limit `[ASSUMPTION: more training and the 6.8 times larger 14-file export would raise the rate; not tested]`.
- **Not known from this run:** the speed of a T4 (needed to budget run B); what a grammar mask at sampling would give (it removes every malformed sample by construction, but not the layouts that never end or cannot be beaten). The script does not save the trained weights, so trying a different way of sampling needs a new training run.
- **The developer's verdict on pictures** (`runs\kaggle_m5r\A-cpu\images\`, all 9 well-formed samples next to their real sections, 2026-11-27): not what is wanted, nowhere near real sections. What the pictures show: when the model writes anything, it is a few floating pieces in the first blocks; no ground to run on; the jump list is ignored.

### M5 redesign, run R (the one bounded retry), prepared 2026-11-27

Decided by the developer after run A; the stop rule is fixed in M5_REDESIGN §18 before the run. Changes against run A:

- **Data:** the run R training file (DATASET §15b): 28 data files, empty layouts left out, at most 200 sections per level; 20.2 M training words, 10 times run A's file.
- **Two models at once** on Kaggle's T4 x2 (one thread per GPU): all training levels, and a random half of them (`train_half`). Same size as run A (6 layers, width 256, 5.6 M weights), 60 minutes of training each.
- **Weights saved** (`model_<arm>.pt` in the output).
- **Decoding constraints** (`Grammar` in `kaggle/m5r_section_model.py`, tests in `tests/test_section_grammar.py`): at every word only what can follow in a well-formed section; no rectangle of zero width or height; EOS only once the layout reaches the section's last 2 blocks; EOS forced once an item starts more than 10 blocks past the end, or 12 words before the 1,024-word limit. Three ways of sampling the same prompts: `rules` T 0.8 (decides), `rules-t1`, `raw` (as run A).
- **Prompts:** validation sections whose jump list asks for at least one press (run A also used sections that ask none).
- **Result (2026-11-29): failed; the learned section generator is dropped** (numbers in M5_REDESIGN §18). The rules made every sample well-formed, and validation loss fell to 1.148 (all) and 1.203 (half), but the "all" model with `rules` gave 11.5% beatable-with-a-press samples (bar 30%) and 9.1% on rhythm (bar 25%). Its sections are about twice as busy as real ones (median 46 rectangles against 18). The half model scored the same, so more data of this kind would not obviously help. `[VERIFIED 2026-11-29 scripts/m5r_check_samples.py]`

### Copy mode instead of a model (2026-11-29, D-018)

After run R the developer chose to copy real stretches instead of generating them. There is no learned part: the generator chooses among real sections of rated levels (copy index, DATASET §15c) by how their presses fit the song's grid, moves them to the current height and validates every cube stretch. Representation, scoring and bars: M5_REDESIGN §19; code: `gdmaker/generate/copy.py`. The section dataset built for the model is what makes it possible: every section there already carries its layout and its comfortable presses.

### Decoration d1: a language model chooses, code places (2026-11-30, D-019)

- **What is generated:** not gameplay. A *design* for the look of an already validated bare level: one of eight kits, three scenes (quiet, medium, loud parts) of seven colours each, up to three background motifs per scene, and three amounts (glow, pulse, density).
- **Conditioning:** the song as sonora measured it: the six dimensions, the ten strongest moods, key, tempo, closest genres, the energy curve and the section list (`design.song_summary`). The model is sonora's free one (Pollinations, model name as sonora configures it); it is used as it is, nothing is trained.
- **Representation:** a JSON object in a fixed form (`design.prompt`). The model never names an object ID, a key or a position.
- **Checks on the model's output:** `design.clean` (ARCHITECTURE "Decoration d2"). Anything unknown is dropped, anything unreadable refuses the whole brief, and the rules take over.
- **Baseline to beat:** the rule-based designer (`design.from_rules`: kit from mood scores, base hue from the song's key, louder scenes brighter and more saturated). **No comparison has been run:** whether the model's designs are better than the rules' is unknown.
- **Evaluation so far:** unit tests (the design is always readable; the placer adds only decoration; same seed, same level), `same_play` on every run, and pictures looked at by the agent. **Missing:** the developer's in-game verdict (ROADMAP checklist A), any measure of "fits the music", any comparison of kits or of model against rules.
- **d2 in the game (2026-11-30): all black.** The developer played a d2 level and saw black where the design has vivid colours. The design step did its job (the colours in `decoration_d2.json` of that level are vivid); what the placer writes is not shown by the game as the renderer shows it. Cause unknown; decoration is set aside for the copied option (D-021). No statement about d2's look holds until that is found.
- **d1 rejected, d2 (2026-11-30, D-020):** the developer saw d1 in the game: "no colour", "not pleasing". The model had done what its task said (very dark fill, dark background). Changed for d2: the task asks for colour and names the two ways to get it (vivid blocks on dark, or dark blocks on a vivid background); `design.repair_scene` enforces a block/background contrast of 3 and at least one vivid colour on the model's answer and on the rules alike; the rule-based designer turns the blocks 25 to 50 degrees away from the background's hue per kit. The model's first d2 answer for RAIZHELL ("Voltage Mirage": lavender, magenta, cyan blocks on deep blue) passed the checks without a repair to blocks or background `[VERIFIED 2026-11-30, one answer]`. One answer is not an evaluation.
- **Known limits:** one structure style for every kit (gradient fill, seams, bright edge, glow); hazards keep the game's default look; no moving decoration, no alpha or move triggers, no particles; the eight kits are hand-made lists of background shapes, so "world class" decoration, as experienced creators build it block by block, is far beyond this version.

### Trajectory generator: original terrain on the beat (2026-12-15, D-022)

A rule-based generator family beside copy mode (copy mode is untouched and stays the fallback). No learned part.

- **What is generated:** cube stretches of original terrain: terraces of plain blocks filled to the ground (decision B, option 2), spike beds in the pits, spikes on floors, yellow pads on drops, yellow orbs in jump-to-orb pairs. Ship stretches use the baseline corridor (slice 2 will shape them).
- **Conditioning:** the baseline planner (sections, modes, drops) and accent scoring (sonora beats, onset strength, kick, downbeats, local density target).
- **Representation:** motifs (`Motif(gap, dh, top, pad, orb)`): one press (or a pad launch, or a jump and an orb) between two places where the player stands. Whether a motif exists at all, and where its window is, is measured in the simulator (`calibrate.py`, `chain.py`), never assumed from its shape.
- **Placement:** every press's window centre on its hit: rest-to-rest motifs from their calibration, close hits as chains measured for the song's own hit times, two hits 0.3-0.46 s apart as a jump to an orb (developer note 3). Code: `gdmaker/generate/trajectory/`; plan, slices and bars: `docs/TRAJECTORY_PLAN.md`.
- **Evaluation:** slice 0 bars S0-1..S0-5 (passed, seeds 0-4); slice 1 bars T1-T7 on the five test songs (`scripts/traj_eval.py`). **Missing:** any in-game play.
- **Known limits:** one speed (1x); flying parts are the baseline corridor; hits closer than 0.3 s are not served; the motif vocabulary is small (pits up to 4 blocks, rises up to 2 rows by jump); no decoration.

## Failure analysis

### Why M5a does not look like a designed level yet (2026-11-26)

0. **(Added after the review of g1.)** Filling the gaps with no-press "scenery" and model-invented shapes made levels denser but read as random geometry. Half of the pieces cut from real levels also carried stray objects from neighbouring structures. Both are now removed (f1). What remains true is point 1.
0b. **(Added after terrain mode, run t1.)** Joining pieces into runs on built floors raised density from 20 to 88 objects per 100 blocks, but the runs available in the 11 allowed object classes are mostly plain (two thirds of them repeat one or two small pieces), and the floors are uniform block fill. The next lever is the object set: allowing every box-shaped block and spike would about double the usable real terrain (RESEARCH §2.21), but none of those classes has been checked in the game.
1. **Patterns stand alone on flat ground.** The generator leaves gaps of bare ground between obstacles. Real levels chain structures: the exit platform of one is the entry floor of the next. The chunks are cut exactly between such rest spots, so chaining them at changing floor heights, with blocks filled in underneath, is the direct next step ("terrain mode").
2. **Only small shapes are common.** The 3-creator rule (D-014) keeps mostly one- to four-object shapes; larger structures are one-offs. New large shapes have to come from a model (M5b), not from copying.
3. **Narrow object set.** 11 classes; real cube stretches use others for two thirds of their objects.
4. **Only cube sections changed.** Ship corridors are the baseline's; other modes are absent.

_Earlier failure notes: none._

**Learned two-stage s7 model (2026-12-15, TASK-003):** a path/action transformer and a path-conditioned MaskGIT U-Net;
schema, sizes, conditioning and the trainer/inference weight contract are in LEARNED_DESIGN_PLAN §11. Built and
tested locally; not trained (needs the developer's OK for the upload and GPU time).
**Since 2026-12-18:** two checkpoints were trained by another agent (LEARNED_DESIGN_PLAN §12). The grid is
decoded with `decode_chunk(mode="v2")` (random reveal order at temperature 1, the pin loss weight taken out of
the logits, non-maximum suppression, polish passes), and the trainer has a second objective (three mask modes;
a focal pin loss exists and is off for the first run), run once on 2026-12-19 (§16): §13, with the settings and the larger
training set `s7_v2` (19,113 examples) in §14; a whole level drawn by the model, section by section (`gdmaker/learned/song_v2.py`, `--s7-direct`), in §15; **the first v2 run and its comparison with the pilot in §16** (2026-12-19: better paths, sparser and no more structured terrain, not a level-design improvement). Evaluation of free generation: `scripts/s7_sample_eval.py`; report the
active pass rate, solid share and, for ship, the framed rate, next to the real sections' values.

