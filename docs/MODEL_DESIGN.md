# MODEL_DESIGN — generation approach

Status: **M3 rule-based baseline built (2026-11-23); no learned model yet (M5).** The baseline is the benchmark every learned model must beat (MASTER_PROMPT §6, M3/M5).

## Candidate approaches (to compare at M5)

| Family | Notes | Status |
|---|---|---|
| Rule/template-based baseline (M3) | Music → plan → calibrated templates on beats → validator repair | **Built 2026-11-23** (see below) |
| Autoregressive tokens over gameplay-only events | Grid- or beat-relative positions; event + beat-shift tokens | Candidate |
| Hierarchical planner + local pattern model | Plan layer sets mode/density; small model fills segments | Candidate |
| Retrieval of human patterns + constraint assembly | Patterns mined from the dataset, assembled to fit the plan | Candidate |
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

## Representation and tokenisation
_TBD (M4/M5)._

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

## Decoding constraints
_TBD._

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

## Results per run
_None yet._

## Failure analysis
_None yet._
