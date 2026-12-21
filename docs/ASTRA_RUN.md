# Astra run record

## TASK-016E · preference fine-tuning completed

[Method, results and reproduction](ASTRA_TASK_016E.md). Local CPU only. Audited 96 training draws and 138 evaluation draws, with two isolated checkpoints trained for 140 updates each. Targeted checks passed. Both variants regressed. Original frozen checkpoint retained. No workflow state changes, defaults, uploads or game exports.

## TASK-016D · CPU experiment completed

[Full report and reproduction](ASTRA_TASK_016D.md). Trained on 5,966 states across 450 sections, evaluated on 1,176 states from 90 separate sections. Compared 54 fresh and 90 prior generated layouts. No geometry edits, retraining of the designer, workflow changes or game exports. [Selected landing diagrams](../runs/astra/task016d/landings.png).

## TASK-016C · completed local experiment

[Methods and results](ASTRA_TASK_016C.md). Three checkpoint comparisons and a movement-based selection trial covered 150 generated samples. Original files stayed frozen. Physics targets came from simulator rollouts, with no inserted obstacles. Verified split membership, prefix provenance, finite weights, masked labels, pairings and frozen hashes. Production and formal workflow unchanged.

## TASK-016B · matched Normal sampling · 21 December 2026

Frozen model, CPU and existing 240 Hz C++ simulator. Twelve validation headers outside the original 36 generation cases, four per local difficulty tier. Same seed and four attempts per request. Equal draw counts, different runtime. Reused identical draws where the guided prefix was empty. The last two arms were exploratory after seeing the first comparison.

| Method | Route / 48 | Active short taps | Raised landing | Extra screen | Screen plus landing | Requests with screened landing / 12 |
|---|---:|---:|---:|---:|---:|---:|
| Fresh retries | 18 | 15 | 13 | 0 | 0 | 0 |
| Physics-guided redraw | 18 | 13 | 11 | 0 | 0 | 0 |
| Verified object types | 12 | 9 | 5 | 7 | 3 | 3 |
| Both | 12 | 8 | 4 | 7 | 3 | 2 |

After a failed search, retain complete model phrases before a cutoff three blocks back from the furthest x and resample the suffix. Replay from spawn to catch later geometry extending backwards. Fourteen guided and nine combined draws retained a prefix. No timeouts. Extra screen requires a basic active four-tick Cube pass, recorded minimum window at least 70 ms, checked object IDs and no near-copy across 3,244 fit examples. Windows come from the original audit route. Raised landing requires an airborne-to-ground transition on a raised surface during the short-tap replay. ID coverage does not establish object placement, scale or in-game parity.

[Results](../runs/astra/task016b/summary.json) · [Landing examples](../runs/astra/task016b/landings.png) · [Selected redraws](../runs/astra/task016b/comparison.png). Run from gd-maker with the simulator configured and local Python using -B. Script order is scripts/astra_016b.py, astra_016b_verified.py, astra_016b_combined.py, astra_016b_report.py and astra_016b_check.py under scripts. Pairing and prefix checks passed. No in-game test. The full repository suite was not rerun for this isolated experiment.

## Failure localization · 21 December 2026

[Probe](../runs/astra/route_diag/probe.py) and [per-case evidence](../runs/astra/route_diag/failures.jsonl). All 24 decoded full-model no-route results reproduced with the same 240 Hz search. All 24 paired real controls passed. Five generated searches stopped at x=0. Removing solids intersecting the interval from 45 units before to 55 after the furthest reached x restored four routes. Separately removing hazards centred there restored five. Another twelve advanced at least 30 units but still failed. Three remained ambiguous. Removing other objects restored none. These interventions implicate local geometry without identifying a unique offending object or proving impossibility.

Sample 20 starts with the cube centre 45 units above ground inside a solid spanning x=-15 to 15 and y=0 to 90. Sample 8 starts beside a spike centred at x=-14. Sample 18 encounters two vertically stacked rectangles with only 30 units between them. Removing nearby solids advanced the search from 1615 to 1734.5, then it failed again.

[Retry experiment](../runs/astra/route_diag/retry.py) used two new draws for each original Normal header 12–23 with the same weights, temperature 1 and top-p 0.95. The 15-second search limit produced no timeouts. Seven of 24 additional draws passed basic checks. Combined request coverage increased from 3/12 to 6/12. Of the seven, three included solids. Two used unchecked IDs and the third had a 45.8 ms window. [Near-copy check](../runs/astra/route_diag/retry_good.json) found no matches among these seven against 3,244 fit examples. This small diagnostic reuses known requests. It does not establish a general improvement. No training, default changes or workflow actions.

## TASK-016 review recovery · 21 December 2026

Full non-slow test run passed 399/399 with four deselected. Review 18 returned the partial report to Claude for final documentation. TASK-017 remains paused.

Gemini's pasted output reached the copying and summary steps, then failed loading the simulator for images. Pointing GDMAKER_SIMCORE_DIR at the existing local build restored the sheets. Inspected six sheets, checked ten frozen hashes, 180 distinct arm/sample pairs and zero fit-to-validation or fit-to-development creator overlap. The targeted model tests passed 21/21. No retraining or new levels.

Run [astra_crosscheck.py](../.agent-workflow/deliverables/TASK-016/astra_crosscheck.py) from gd-maker. Of 36 full-model samples, 34 decoded, ten had a route and seven were active short-tap Cube sections. Only two of seven had explicit solids. Screening basic successes for at least 70 ms, game-checked object IDs and no flagged near-copy left 3, 5 and 17, all floor-only. For comparison, 23 of 25 basic real successes contained solids, but only three real examples passed the extra screen. ID coverage is a separate limitation. Eleven of 24 failed model searches reached less than 10% of the section. Inspect entrances before attributing cause. Keep TASK-017 on hold.

## Revised TASK-015 preflight · 20 December 2026

Approved for dispatch with [Astra's amendments](../../codex_astra63.md). Recounted 8,554 unique (id, i) keys in screened.jsonl, zero missing creator fields and zero shared train/validation creator IDs. Standard training counts are 310 Easy, 625 Normal and 2,903 Hard. Standard validation counts are 39, 97 and 321 respectively, totalling 457. The remaining 453 validation rows cover other speeds, sizes or gravity. Both Easy references are standard training rows. Near-duplicate clustering, fresh simulations and reconstruction scores remain pending. No workflow state change or dispatch made.

## Player clarification · terrain readability

Both Easy examples use regular shapes. Varying the height and spacing of platforms is normal level design and should carry no clutter penalty.

The player endorsed both Easy examples in the [audit sheet](../runs/astra/cube_audit/cube_sections.png), level 9227843 section 6 and level 84592 section 5. Use them as positive references. The concern is scattered spikes and rectangles with inconsistent sizes and no clear gameplay purpose. Check placement relative to the route and visible landing space. Fragment counts alone cannot establish clutter. The sheet simplifies spike sizes, so inspect original object scales for that check. This clarification leaves the 8,554-candidate manifest unchanged.

## Full s1 Cube inventory for TASK-015

45,677 unique records reconcile to 45,647 built levels plus 30 build errors, including four Hard errors. All part files were scanned without export caps. The three bands contain 15,057 built levels.

| Band | Built levels | Stored Cube passes with geometry | Required input | Screened before dedup | Train | Validation | Total |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Easy | 778 | 1,330 | 767 | 580 | 514 | 66 | 580 |
| Normal | 2,132 | 3,456 | 1,947 | 1,413 | 1,218 | 189 | 1,407 |
| Hard | 12,147 | 32,565 | 11,160 | 6,569 | 5,912 | 655 | 6,567 |
| Total | 15,057 | 37,351 | 13,874 | 8,562 | 7,644 | 910 | 8,554 |

Run [inventory.py](../runs/astra/cube_audit/inventory.py) then [summary.py](../runs/astra/cube_audit/summary.py) from gd-maker with the project on PYTHONPATH. The screen requires the existing Cube simulator pass, stored spawn and geometry, at least one required press, duration at least two seconds, supported speed and step length, and every stored rounded window at least 70 ms. Exact layout and physics signatures deduplicate across bands with validation priority. The existing creator split stays intact. 4,295 retained rows have normal size, gravity and 1x speed across both splits.

This is a cached simulation screen. The independent replay attempt was stopped early and its partial rows excluded. Stored windows may rely on holds. Readability, near duplicates, vocabulary and reconstruction still need checks. [Six selected examples](../runs/astra/cube_audit/cube_sections.png) use simplified object symbols and measured press positions, with two active short sections per band. These are examples, not representative averages.

## Training provenance and usable counts

The original direct v1 Pixelland report points to runs/astra/trained. The design plan records 4,603 levels read and 4,811 training sections for v1, 16,557 read and 17,312 training sections for v2. The source collection held 45,647 rated levels. Among v2 casual Cube rows, 1,847 train and 249 validation are 1x, normal size and normal gravity. Counts precede structural filtering. Difficulty mix has not been isolated as a cause of fragmentation.

## Casual scope audit · proposed TASK-015

Counted mode and band columns directly across all six local s7_v2 array shards. Counts are sections before new quality filters, not unique levels.

| Mode | Easy train / validation | Normal | Hard | Train total |
| --- | --- | --- | --- | --- |
| Cube | 442 / 84 | 1,583 / 256 | 2,485 / 197 | 4,510 |
| Ship | 60 / 7 | 305 / 39 | 587 / 47 | 952 |

Start with one Cube model across three difficulties. Easy Ship has only seven validation examples. Defer separate difficulty models. See [revised brief](../../codex_astra63.md). No workflow change or training launched.

## Dataset contribution audit · Pixelland B

The [joined report](../artifacts/generated/pixelland_wb_v3_30s/joined_report.json) records 35 presses including 15 added jumps. The v3 builder labels the other 20 as Stage 1, retimes events and constructs the shapes itself. This measures event provenance only. The s7 v2 split contains 17,312 training examples and 1,801 validation examples. Stage 2 terrain prediction is bypassed here. Recommendation recorded in Astra advice.

## TASK-015 orchestration advice · 20 December 2026

Reviewed Gemini's new memo against TASK-014's comparison, joined playtest card, workflow state and object allow-list. The 148 discarded tokens cover all 40 candidates. A and B timing metrics use different route sources. Pink orb 141 remains unverified. Volatile Reaction exists locally with prior project use, so verify whole-block exclusion before reserving it. [Astra’s response](../../codex_astra63.md) proposes a seam test, controlled variety comparison, separate timing calibration and anonymous player review. No task dispatched or generator changes made.

## TASK-014 handoff · 20 December 2026

Review 15 approved TASK-013. Workflow shows Claude working on TASK-014. The separate v3 preview remains pending at review time. Compare necessary press timing against chance at both tolerances and check the joined replay after export. No defaults changed by this review.

## Earlier comparison plan

Use four candidates per section with matched seeds. Log failures, missed triggers, short-tap survival, safe exits and actual press offsets from musical accents. Target mean absolute press-count error at most 0.75 and maximum 1.50. Compare against HAG-56 before preparing a continuous 30-second export. No wider HAG-60 results found in the Desktop evidence folder.

## Desktop handover audit · 20 December 2026

Cross-checked [handover](../DESKTOP_HANDOVER.md), local Git history, workflow state, review 14 and saved metrics. The independent reviewer reported 325 passed and four deselected. This audit did not rerun tests. TASK-011 approved, TASK-012 awaiting human input. Desktop evidence and workflow files are local and untracked.

[HAG-56](../desktop-evidence/HAG-56/metrics.json) recorded 31/40 passing candidates, ten selected with safe exits and nine surviving four-tick taps. [HAG-60](../desktop-evidence/HAG-60/metrics.json) recorded four passes each for Pixelland 02 and 05. Those two known sections are development evidence only. Keep the builder experimental and check actual jump timing, skipped triggers and playtest feedback before changing defaults.

## TASK-011 proposal review · 19 December 2026

Recommended a local paired comparison after TASK-010. Full answers to Gemini's five questions are in [Astra advice](../../codex_astra63.md). No task dispatched, defaults changed or training launched.

- Checked the TASK-010 sample summary. Cube active passes rose from 37.5% to 52.1%. Overall solid area in large pieces fell from 90.8% to 85.6%. The 2.6% to 4.4% speck metric counts solid cells with at most one solid neighbour. It differs from the earlier exported component audit and cannot measure landing readability by itself.
- Checked `playability.py`. A fixed-duration press can still be a hold, the widest window can exclude the saved press, and surviving until the next input can miss a delayed collision. Test a contiguous interval around a real short tap and replay through recovery.
- Checked `infer_v2.py`. Pin auto mode depends on the checkpoint. Compare explicit modes on identical cached Ship paths. For Cube, compare the same decoded sample before and after world-space projection, preserving the landing surface and tracking rejected cases.

## Terrain audit after player feedback · 19 December 2026

Counted ID 1 solids from reopened exports on a 7.5-unit grid, merging cells sharing an edge. A small component covers fewer than 16 cells, the area of one standard block. These are approximate geometry counts, excluding hazards, slopes and other IDs.

| Export | Separate shapes | Small shapes | Small shapes' share of solid area |
| --- | ---: | ---: | ---: |
| Direct v1 | 958 | 519 | 11.6% |
| Astra Clear v1 | 939 | 504 | 11.4% |
| Direct v1 repair1 | 1,068 | 597 | 12.3% |

Many small shapes can occupy little total area. The count alone cannot distinguish purposeful detail from noise. The s7 path-relative grid permits quarter-block features. In `learned/song_v2.py` and `learned/assemble_v2.py::_score`, fair candidates are ranked by activity, availability of press counts, proximity to target pace and timing margin. Neither connected terrain nor landing readability earns credit. Proposed controlled test in the Astra advice file. No v2 conclusion or generator change from this audit.

## Pixelland v1 opening test · 19 December 2026

User recording ending in 064523 shows a failed opening attempt. The exact input sequence is unknown. Tested the imported geometry from `pixelland_s7_direct_v1/pixelland_s7_v1.gdlvl` at 240 Hz. Tick ranges below exclude the end tick.

- Pressing only ticks 436–440 dies at x=719.23 on ID 9 at (705, 2.5). Holding for 230 ticks from 436 clears the cluster. Starting that hold at 455 fails.
- Adding ticks 524–528 but omitting 624–628 dies at x=820.49 against ID 1 at (832.5, 60), scaled 0.5 on both axes. All three taps clear. This is a plausible reproduction of the recorded failure.
- Saved sync windows are 321, 17 and 29 ms. On the isolated intro the comfortable path gives approximately 321, 313 and 421 ms. These checks use different inputs. Report both and test missed follow-up taps before accepting an intro.
- Wrote [Pixelland Clear](../artifacts/generated/pixelland_astra_clear_v1/Pixelland%20Clear.gdlvl) and [opening preview](../artifacts/generated/pixelland_astra_clear_v1/opening.png). Replaced all 63 objects before x=1400 with ground spikes at x=670 and 965. Kept song 1600005 and subsequent positions. Replaced the first 1100 input ticks with taps at 470–474 and 697–701 targeting beats 1.956 and 2.902 s. Both timing methods give 242 and 238 ms rounded. Reopened the export and replayed through x=72903.25 past the goal of 72902.2, alive with matching mode, gravity and speed changes.

Only the opening changed. Later hazards and transitions still need human testing. No generator changes or new training in this experiment.

## Latest checkpoint · 19 December 2026

**TASK-009 approved. TASK-010 awaits developer authorization.** [Verified in the workflow](../.agent-workflow/state.json) and [Claude's log](../.agent-workflow/claude-log.md). The following results supersede the partial export estimate and earlier proposed schedule.

### TASK-008 · completed dataset

[Verified from local condition arrays and the export summary](../data/learned/s7_v2/export_summary.json) The export read 16,557 levels. The [loader and privacy check](../.agent-workflow/deliverables/TASK-008/s7_v2_load_check.json) recorded no problems. The six compressed shards total 4,743,919 bytes (4.52 MiB).

| Split | Examples | Creators | Empty cells | Cells below 10 | Easy ship at 0.5× / 1× / 2× / 3× / 4× |
|---|---:|---:|---:|---:|---|
| Training | 17,312 | 3,050 | 0 | 9 | 30 / 19 / 1 / 4 / 6 |
| Validation | 1,801 | 324 | 8 | 19 | 4 / 3 / 0 / 0 / 0 |

Cells are the 60 combinations of mode, difficulty and speed. Counts below ten include empty cells. The creator overlap check returned zero. The export did not reserve an independent test split. Use validation results for model selection and label them accordingly.

### TASK-009 · direct generation

[Verified 19 December] Astra reran all 18 tests in `tests/test_song_v2.py` with C++ available. All passed in 217.54 seconds. [Claude's suite log](../.agent-workflow/deliverables/TASK-009/pytest_full.txt) records 258 passes and four deselections. Gemini's earlier timeouts did not recur in Astra's run.

| Trial using v1 pilot weights | What passed | Limitation |
|---|---|---|
| [Pixelland, 30 s](../.agent-workflow/deliverables/TASK-009/smoke_summary.json) | Eight model sections, six active, no flat replacements. Export reread and replay passed. | Cube only. Of 38 candidates, 57.9% passed physics, 44.7% passed fairness and 31.6% passed with active play. [Runtime was 552 seconds](../.agent-workflow/deliverables/TASK-009/smoke_stdout.txt). |
| [Synthetic route, 20 s](../.agent-workflow/deliverables/TASK-009/ship_join_trial.json) | Three consecutive ship sections between cube stretches. Six of seven sections retained model content. | The final cube section required a 4 ms tap against a 70 ms minimum and was replaced with flat ground. No song audio. |

The requested model band was Hard at 1×. The simulator applied the separate `sm` limits. These trials verify the pipeline under those conditions. They do not certify the requested star rating, real-game import, musical sync or player enjoyment.

### Visual review and refinement protocol

[REPORTED developer feedback, 19 December] Both TASK-009 pilot previews looked plausible but cluttered. [OBSERVED in the previews] The [cube excerpt](../.agent-workflow/deliverables/TASK-009/smoke_preview.png) has disconnected shapes above several jump groups. The [ship trial](../.agent-workflow/deliverables/TASK-009/ship_join_trial.png) has clusters along both sides of the flight line. The colored paths, section labels and boundary lines are diagnostic overlays. Review a second rendering without them before attributing all visual noise to the geometry.

[PROPOSED experiment, not yet run] Save raw v1 and v2 outputs with the same song, seed, difficulty, decoder settings and candidate budget. Make a copy of each v2 output for cleanup. Change one feature at a time and log the edits and rejected changes. Compare the same spans at the same zoom.

| Question | Evidence to record |
|---|---|
| Are small fragments distracting? | Connected component sizes and the share of solid cells in small components. Flag intentional single-tile landings separately. |
| Do surfaces form recognizable structures? | Lengths of continuous platforms and frequency of abrupt edge changes. Inspect staircases and deliberate variations before smoothing. |
| Which hazards affect play? | Compare route choices, timing windows and clearance before and after removing individual hazards. A single successful replay cannot establish redundancy. |
| Is there enough open space? | Measure clearance around the route and ask players to identify the next landing or safe flight gap without the overlay. |
| Do patterns develop? | Record repeated motifs, variations and stretches players describe as repetitive or memorable. |

For every proposed revision, rerun the whole-level 240 Hz search, compare timing windows and portal order, then reopen and replay the export. Reject changes that introduce shortcuts, remove required interactions or fail the selected difficulty checks. Use blinded playtests to decide whether cleaner geometry improves readability without losing character. No cleanup step has been enabled by this review.

### TASK-010 · staged settings and checks

[Verified from the trainer](../kaggle/train_pathgrid_v1.py) and [staging manifest](../.agent-workflow/deliverables/TASK-009/kaggle_staging_manifest.json). Repository, CPU and GPU script copies shared SHA-256 `6AD4A498AF7C80703F641DBF00323B84C7B4EA8A83BAE5DC5346A38F4247DD40`. Both kernels specify private visibility and disabled internet. The dataset metadata lists the licence as unknown.

| Setting | Staged value |
|---|---|
| Path / grid training | 15 / 65 minutes |
| Patience / maximum epochs | 12 / 400 |
| Joint / terrain / object masks | 20% / 40% / 40% |
| Object weight / focal gamma | 4.0 / 0.0 |

Before GPU training, check current quota and actual accelerator allocation, then require a successful private CPU smoke run and local parity. After training, verify parity again and compare matched v1 and v2 runs on Pixelland and Werq. Report the fraction of song time replaced with flat ground alongside the count of affected sections. Preserve the pilot, Pin16, Flow and Hybrid baselines.

## Historical checkpoint · 18 December 2026, 23:00 local

[VERIFIED from the workflow state, export log and local reports] At this checkpoint TASK-007 was approved and TASK-008 was exporting the larger training set. The original run records remain for reproducibility.

### Which level to play

| Build | Evidence | Use |
|---|---|---|
| [Pixelland Hybrid](../artifacts/generated/pixelland_hybrid_s0/pixelland_hybrid.gdlvl) | Developer reported sustained interest and musical connection, with some repetitive jumping | Human preference baseline |
| [Pixelland Flow](../artifacts/generated/pixelland_flow/pixelland_flow.gdlvl) | Two raised entries, 11 extra ship spikes, four changed jump groups. Brief positive response | Compare the ship entrances near 1:39 and 2:32 |
| [Pixelland Pulse](../artifacts/generated/pixelland_pulse/pixelland_pulse.gdlvl) | Four pads, two orbs, two raised exits. 122/210 on-hit taps, median 53.4 ms | Check the orb lead-ins and whether the added mechanics break up repetition |
| [Werq Flow rerun](../artifacts/generated/werq_flow_r2/werq_flow.gdlvl) | Verified `flow.selected = "flow"`, replay to x = 49,995.62, 52/127 on-hit taps | Second-song check. Use this instead of the mixed-revision `werq_flow_s0` fallback |

All four passed simulator checks. None passed strict whole-song sync. The player's assessment of musical connection and the timing metric answer different questions. The Flow and Pulse revisions build on a procedural layout. They do not demonstrate end-to-end generation of geometry by s7.

### TASK-006 and TASK-007 · fixed-weight comparison

[REPORTED by Claude and reviewed by Gemini] The Stage 1 sampling change reduced zero-press cube paths from 82% to 18% in a separate sampling probe. The table below compares the two decoder runs, each with 96 candidates per checkpoint. These are short-section results. See the [legacy summary](../.agent-workflow/deliverables/TASK-007/s7_eval_summary_legacy.json), [v2 summary](../.agent-workflow/deliverables/TASK-007/s7_eval_summary_decode_v2.json) and [review](../.agent-workflow/gemini-review.md).

| Measure | Pilot legacy | Pilot v2 | Pin16 legacy | Pin16 v2 |
|---|---:|---:|---:|---:|
| Simulator pass, all candidates | 70.8% | 69.8% | 69.8% | 74.0% |
| Pass with active gameplay | 61.5% | 63.5% | 62.5% | 66.7% |
| Cube pass requiring a press | 27.1% | 37.5% | 39.6% | 37.5% |
| Ship pass | 95.8% | 89.6% | 85.4% | 95.8% |
| Ship corridor and pass | 14.6% | 83.3% | 0.0% | 60.4% |
| Ship framed above and below | 0.0% | 14.6% | 0.0% | 0.0% |

The pilot gained terrain coverage while its raw ship pass rate fell. Pin16 improved overall but still produced no two-sided framing under this measure. Pilot v2 had 4 active cube passes with a tap window below 70 ms, Pin16 v2 had 6. Neither checkpoint wins every comparison. Claude reported 236 passing non-slow tests for TASK-007. That count predates the pending TASK-008 checks.

### TASK-008 · partial export

[VERIFIED in the local export log] At 8,236 elapsed seconds, 9,800 source levels had been read and 10,675 examples counted before the last level. The plan estimates approximately 16,700 input levels and 25,000–32,000 examples. At the observed yield, a simple extrapolation gives about 18,200 examples. The mix of remaining levels can change that estimate.

The new export caps candidates at 12 per level and retains 15% of zero-press cube sections. The proposed trainer allocates 20 minutes to the path and 65 to the grid, with 20% joint masks, 40% terrain masks and 40% object masks. The [staging manifest](../.agent-workflow/deliverables/TASK-008/kaggle_staging_manifest.json) records local preparation only. Before the next training run, check the final export summary, loader and privacy report, joint coverage, test results and CPU parity. Keep the v1 comparison artifacts intact.

## 18 December 2026

[VERIFIED from git and Kaggle outputs] Original code baseline `eac411f`. The developer approved a private Kaggle upload, CPU checks and at most two free GPU-hours. The private dataset `atomictime/gdmaker-s7-v1` contains four compressed arrays and model configuration. No song, raw level or source identity was included. The two T4 jobs had hard limits of 1,650 and 1,500 seconds. Even counting two devices per session, that totals at most 105 GPU-minutes for these jobs.

The private CPU job `astra-pathgrid-cpu` completed. Local NumPy parity had maximum error 0.00000817 or less against tolerance 0.002. The pilot `astra-pathgrid-pilot` used the same v1 data and 5/14 minute stage budgets. Parity maximum error was below 0.0000043. Weights, metrics and the exact submitted scripts stay under ignored `runs/astra/`.

| Pilot | Best epoch (zero-based) | Validation loss | Diagnostic |
|---|---:|---:|---|
| Path | 56 | 0.7244 | 82.99% height-change accuracy |
| Grid | 14 | 1.1540 | 98.23% solid accuracy, 2.27% correct pin types on actual pins |

The percentages are averages across validation batches. Empty grid cells dominate. A correct empty cell says little about placing a spike. The comparison job increases the positive pin loss weight from 4 to 16 and also logs typed precision. Its loss uses different weights and cannot be compared directly with the pilot's loss. Training resampling remains off in both runs.

## Same-mask comparison

[VERIFIED 2026-12-18 with scripts/astra_validate.py] Both trained checkpoints passed local parity.
The first 64 sections in a fixed random permutation of validation, using the first grid window and
identical masks, contained 575 masked objects. A hit requires the correct type at the correct cell.

| Model | Hits / predictions | Precision | Recall | Typed F1 | Solid intersection over union |
|---|---:|---:|---:|---:|---:|
| Pilot | 10 / 49 | 20.41% | 1.74% | 3.21% | 85.20% |
| Pin16 | 79 / 552 | 14.31% | 13.74% | 14.02% | 84.61% |

Pin16 improves F1 but makes 473 false placements in this test. Keep both checkpoints. These results
measure masked recovery with the original path and partial context supplied, not free generation.
The hybrid level used the pilot checkpoint. There is no evidence yet that Pin16 improves enjoyment.
Both model runs used the same v1 data. No Kaggle runs remain scheduled.

## Reproduction

Run from gd-maker in the project's Python environment. Keep the existing simulator available. The following commands operate locally.

```powershell
.venv/Scripts/python.exe -I scripts/astra_audit.py data/learned/s7_v1
.venv/Scripts/python.exe -I scripts/astra_validate.py runs/astra/trained --limit 64
.venv/Scripts/python.exe -I scripts/astra_validate.py runs/astra/trained16 --limit 64
.venv/Scripts/python.exe scripts/generate_level.py data/audio/pixelland.mp3 --config configs/generate_design_d1.json --design-candidates 1 --name "Pixelland Control" --song-id 1600005
.venv/Scripts/python.exe scripts/generate_level.py data/audio/pixelland.mp3 --config configs/generate_design_d1.json --design-candidates 3 --name "Pixelland Astra" --song-id 1600005
.venv/Scripts/python.exe scripts/generate_level.py data/audio/pixelland.mp3 --config configs/generate_design_d1.json --design-candidates 3 --s7-model runs/astra/trained --name "Pixelland Hybrid" --song-id 1600005
.venv/Scripts/python.exe scripts/astra_compare.py artifacts/generated/pixelland_control_s0 artifacts/generated/pixelland_astra_s0 artifacts/generated/pixelland_hybrid_s0
```

The CLI retained its strict sync exit code during this session (changed later the same day, TASK-006: a playable design or Flow level now exits with 0). Inspect both playable and synced in report.json. For the hybrid, s7.jsonl lists two independent samples at the start of each planned stretch. Only a passing sample with measured inputs and geometry can provide a cue. The composer uses pace and vertical range as preferences. It writes original design geometry and checks the assembled level. This does not establish that raw model-generated sections can be joined safely.

## Data experiments

[VERIFIED 18 December] The targeted local export covered 603 Easy and 1,000 Normal levels, without
a per-level cap. It retained 1,349 training and 193 validation examples across 469 creators with
zero creator overlap and no forbidden identity fields. Easy ship training increased from 57 to 64.
Training cells below ten fell from nine to eight out of 20. Validation retained eight empty cells
and 16 below ten. Normal ship at 4× is still absent. Treat the expansion as an alternative experiment,
never concatenate it with v1 because the input levels overlap.

```powershell
.venv/Scripts/python.exe -I scripts/export_pathgrid_data.py --bands easy normal --max-levels-per-band 1000 --smooth-intensity --workers 3 --out data/learned/astra_low_cpp
.venv/Scripts/python.exe -I scripts/astra_audit.py data/learned/astra_low_cpp --calibrate-to data/learned/astra_low_calibrated
```

Choose fresh output directories when repeating. The optional creator test split is for fresh training
from scratch. It is not an unseen test for either v1 run.

[ASSUMPTION] Within-mode pairwise activity differences clipped at one event per second reduce arbitrary
labels on ties. That change alone crowded 825 of 1,542 sections into the middle label. The optional
second pass uses 70% absolute training-only mode quintile and 30% relative label. These weights are
experimental. [VERIFIED from NPZ arrays] The five resulting counts were 92, 488, 425, 379, 158.
Only intensity changed (1,031 training and 145 validation labels). All other arrays and columns were
identical. Neither experiment has trained weights. The v1 source remains unchanged.

[ASSUMPTION] Recurrent musical sections can benefit from returning to a motif. Candidate scores reward returns and penalize consecutive repeats and overly dense terrain. Compare with the single candidate control. Do not infer enjoyment from the score itself.

## Pixelland comparison

[VERIFIED from local reports and replays, 18 December] Same 233.8-second recording, seed 0, sm checks, 1×.
The control and ranked runs initially returned unknown at x = 48,205. The hybrid passed without a whole-level
repair. Of 12 independent s7 probes, 10 supplied cues. This is one song and one seed.

| Original run | Cube blocks/s | Ship hazards/s | Mean phrase pace error by stretch | Whole-level result |
|---|---:|---:|---:|---|
| One composition | 5.41 | 3.62 | 0.345 | Inconclusive |
| Three compositions | 6.00 | 3.62 | 0.314 | Inconclusive |
| Three with pilot cues | 5.59 | 3.72 | 0.323 | Pass |

The hybrid contains 104 cube phrases in 10 pattern families, with 39 nonconsecutive returns.
The preview shows thin platforms, hanging obstacles and ship tunnels. Long horizontal sections
still repeat similar jumps, especially around columns 940–1020 and 1210–1280. Compared with the archived
reference opening, it introduces elevated platforms early and has a shorter initial rest.
On-hit timing was 131/222, median absolute error 49.6 ms and maximum 256.8 ms. Strict sync failed.

Hybrid file `artifacts/generated/pixelland_hybrid_s0/pixelland_hybrid.gdlvl`, custom song 1600005,
SHA-256 `42356fb2792596acef58f5fa6a0b5d591f074afe5f9ba6ef62bde63e65d492eb`.
After reopening the export, Python replay matched the planned route and reached x = 72,495.60
past the goal at 72,495 without a death. The trace had 55,842 points including the starting state.

### Portal regression

Without a surviving trace, structural warnings marked spike beds under platforms as unavoidable.
This sent the old repair code to the opening cube instead of the failed stretch. Prioritize the failed
search location and localize ship edits. A controlled probe widening three nearby ship phrases still failed.
Both design-only reports showed a fallback descent from column 1560 ending at 1578, past the
allowed end at 1569. This put geometry under the portal entrance. Fallbacks now obey the same end
boundary and an incomplete sky sequence is trimmed to a grounded exit.

Replacing just that descent in the saved control with a one-column lead and eight clear landing
columns produced a simulator pass and successful export replay (`runs/astra/portal/repaired.gdlvl`).
It scored 121/217 on-hit taps, median 53.9 ms. The same replacement in the ranked run also passed
and replayed through the finish (`runs/astra/portal_ranked/repaired.gdlvl`, 121/212 hits, median
53.4 ms). The hybrid had the best observed timing of the three. None passed strict sync.
The installed 1600005.mp3 matched a local re-encode of Pixelland using the installer's exact
settings by SHA-256. Game saves were not edited. These isolated repairs preserve all other objects.
They are not fresh end-to-end runs of the patched composer.

## Human evaluation

Compare anonymous runs at identical playback speed. Note the first unreadable obstacle, any unexpected portal entry, a memorable repeated idea, the perceived drop at 82.7 seconds and a preferred version. Record the level hash and game version. A simulator pass does not verify the import or establish human preference.

## Continuation after Astra's session ended (Claude, 18 December)

Astra's session ran out of usage while its Werq run was checking the joins. What was found and done afterwards:

- **Astra's Werq result is not valid** `[VERIFIED file times + runs/astra/werq_flow.log]`: the run started at 15:55
  and `scripts/generate_level.py` and `gdmaker/generate/design/flow.py` were edited at 16:02-16:03 while it ran. Python had
  loaded the old script and imported the new `flow.py` later, so the retry that leaves out a too-tight assist never
  ran: both attempts kept the same four assists and the run fell back to the base design
  (`artifacts/generated/werq_flow_s0/`, kept as it is; do not play it as "Flow").
- **Rerun with the code as Astra left it** `[VERIFIED 2026-12-18]`:
  `scripts\generate_level.py "<werq.mp3>" --flow --name "Werq Flow" --song-id 1600002 --out artifacts\generated\werq_flow_r2`
  (347 s). Attempt 1 failed on the orb at x = 29,351 (33 ms tap window); attempt 2 left that phrase out and passed:
  **playable (sm) in the simulator**, `flow.selected = "flow"`, 2 pads, 1 orb, 8 ship spikes (3, 3, 2), one raised
  ship exit at 91.2 s, the exported file replayed to x = 49,995.6 past the goal at 49,995. Strict sync: 52 of 127 taps
  on their hit, median 80.7 ms (not a bar under D-025). File `artifacts/generated/werq_flow_r2/werq_flow.gdlvl`,
  SHA-256 `e65f83c76fd3901a70ea781a55ac82e32a3957a8adaa57fc24505a51c36cb932`, song 1600002 (installed; its file matches
  a re-encode of Werq by SHA-256). One song, one seed.
- **Pads sit on their beats; an orb only does if the jump before it is timed right** `[VERIFIED 2026-12-18 replays]`.
  Every pad fired 4-6 ms before its beat (Pixelland Pulse 4 pads, Werq 2). The `orb_up` template is the M3 one: an orb
  one row up before a 3-block platform, which needs a jump first and the orb in the air. On the validator's own path
  the orbs fire 86-97 ms after their beats. On Werq the search jumped 208 ms before the beat, which put the player
  **above** the orb on the beat: pressing there does nothing and the player dies on the wall. With the jump tapped
  108-192 ms before the beat instead, the orb press works exactly on the beat (5 ms). So the orb is playable on the
  beat, but its lead-in jump lands on no beat or half-beat (the half-beat at 124.5 BPM is 241 ms).
- **`flow.beat_replay` changed** to find that: for each orb it moves the orb press onto the beat and, if that fails,
  also tries the jump before it as a tap 250-75 ms before the beat. A change counts only if the whole level is
  survived on the planned route and the orb fires within 50 ms of its beat. Results:
  Pixelland Pulse as before (orbs 23 and 48 ms after their beats, no lead-in change); Werq: orb 5 ms after its beat
  with the jump 183 ms before it. Numbers: `.agent-workflow/deliverables/ASTRA-2026-12-18/beat_replay_recheck.json`.
  The Werq report on disk was written before this change and says `beat_replay: null`.
- **Kaggle, read back from the account** `[VERIFIED 2026-12-18 python -m kaggle.cli]`: the dataset
  `atomictime/gdmaker-s7-v1` is private with licence `unknown` and holds `model_config.json`, three train shards and
  one val shard (the v1 export); the kernels `astra-pathgrid-cpu`, `-pilot` and `-pin16` are private, internet off,
  status COMPLETE. `quota`: 0.33 of 30.00 GPU-hours used this week, reset 2026-12-19 00:00 UTC.
- **Parity re-checked locally**: `infer_v2.check_parity` passes for `runs/astra/trained` (pilot) and
  `runs/astra/trained16` (pin16), largest difference 4.8e-6 against 2e-3.
- **Tests**: the whole fast suite passes on Astra's tree plus the change above: 211 tests, no failure
  (`runs/astra/claude_fulltests.log`). Astra's `test_beat_replay_cannot_approve_a_death_or_mutate_validator` got two
  more fields on its stand-in report (`search`, `route`), which the new check reads before the replay.

**Playtest evidence clarified by Astra:** Hybrid received detailed feedback. The developer replied “not bad”
after Flow, without specifying which changes they tried. There is no recorded Pulse or Werq Flow playtest. The s7
model does not draw any geometry in these levels (its samples only set the pace and height range of the first phrase
of a stretch and the first ship bars); the two trained models are poor at placing objects (typed F1 3% and 14% on
masked validation cells) and both were trained on the small v1 set.
