# MODEL_DESIGN — generation approach

Status: **skeleton (M0).** No model work happens before M3's rule-based baseline exists; the baseline is the benchmark every learned model must beat (MASTER_PROMPT §6, M3/M5).

## Candidate approaches (to compare at M5)

| Family | Notes | Status |
|---|---|---|
| Rule/template-based baseline (M3) | Music → plan → templates/search → validator repair | Planned |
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

## Representation and tokenisation
_TBD (M4/M5)._

## Conditioning scheme
_TBD (M4 decision on how music conditioning is learned without paired audio)._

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
