# ROADMAP — plan and status

**On hold since 23 December 2026 (developer).** TASK-017 is approved (review 19) and the preview has not been played yet. To resume: play it with its `playtest_card.md`, then decide between a larger model and parking this direction. No new task and no GPU run before that.

**23 December 2026 · TASK-017.** A 33 s Pixelland cube preview whose obstacles were all written by the trained structure model `lm_100` is ready for the developer to try: `artifacts/generated/pixelland_lm100_30s/` (start with `playtest_card.md`). Playable (sm) in the simulator, not played, sparse and not on the beat. See [§23](LEARNED_DESIGN_PLAN.md#23-a-joined-preview-drawn-by-the-structure-model-task-017-2026-12-23). Next: the developer's playtest beside `pixelland_wb_v3_30s`; no GPU run before that. TASK-012 is still `HUMAN_INPUT_REQUIRED`.

**21 December 2026 · TASK-016.** Local structural training and five-arm evaluation completed. See [§22](LEARNED_DESIGN_PLAN.md#22-learning-cube-structures-on-the-cpu-task-016-2026-12-21). TASK-016B to 016E (Astra) tried to improve the model and kept the original weights (§22.4). 23 of the 30 samples that failed early die within two blocks: the model ignores the spawn height (§22.2). TASK-012 still awaits human input.

Milestones are sequential gates (from `MASTER_PROMPT.md` §6). Don't start a milestone until the previous one passes, or until the developer accepts a documented shortfall.

**Current milestone: M4 — Training data pipeline** (starting 2026-11-25).
- M3 passed on 2026-11-25: RAIZHELL v3 and Werq v3 played in-game and judged musical and playable.

_M2 summary:_
- **M1 passed on 2026-11-22.** Test level v2 imported and was completed in-game; nothing felt unfair.
- **M2 so far:**
  - `validate()` is built;
  - easy-band limits cover taps, flying gaps and densities;
  - the metrics follow star ratings (exit criterion 2 ✔).
- **Exit criterion 1 met:** the validator agreed with the developer on all 8 test levels (possible vs impossible).

## Status at a glance

| Milestone | Status | Evidence |
|---|---|---|
| M0 Orientation & research | **Exit criteria met** (2026-11-22); the exact game build is confirmed by M1 checklist step 1 | [RESEARCH.md](RESEARCH.md) |
| M1 Level IR, codec, in-game proof | **Passed 2026-11-22** | `artifacts/m1/`, `runs/m1_roundtrip/`, [playtests/](../playtests/) |
| M2 Playability validator & metrics | **Passed 2026-11-22.** Contents: timing windows, structural metrics, easy-band limits (D-010). `validate()` and flying-mode limits not done | `runs/m2_*`, RESEARCH §2.10 |
| M3 Music integration & rule-based baseline | **Passed 2026-11-25** | `artifacts/generated/*_v3_s0`, RESEARCH §2.12–2.14, [playtests](../playtests/2026-11-23_m3_generated.md) |
| M4 Training data pipeline | **Exit criteria met on the agent side 2026-11-26** (rebuild commands, data card, dev subset). Dataset v1: 38,454 levels, 12,171 with static gameplay. Song pilot run: levels follow their songs too weakly to learn sync from them. **Waiting for the developer:** confirm the changed conditioning plan (D-013) | `data/processed/v1/stats.json`, DATASET.md §12–13, RESEARCH §2.16–2.17 |
| M5 Learned gameplay generator | **In progress (started 2026-11-26).** The learned section generator was dropped on 2026-11-29 (run R failed its stop rule). **Now: copy mode** (D-018): real sections of rated levels pasted onto the song, bars C1-C6 in M5_REDESIGN §19; in-game calibration and playtest open. Earlier: M5a pattern library, M5b chunk model, terrain mode (sparse) | M5_REDESIGN §18-19, `data/sections/s1/`, RESEARCH D-018 |
| Trajectory generator (new venture beside copy mode, D-022) | **Slice 0 passed and slice 1 built 2026-12-15 on the agent side** (simulator only; branch `trajectory`, copy mode untouched, tag `copy-c1`). Slice 1 on the five songs: all playable (sm), **bars T1-T7 pass** (T2 = on-hit replay since D-023). **In-game check 2026-12-15 (Pixelland s1):** "not bad, just too simple"; nothing unfair reported ([playtests/2026-12-15_trajectory_s1.md](../playtests/2026-12-15_trajectory_s1.md)). **Slice 1b (2026-12-15, TRAJECTORY_PLAN §12):** denser cube stretches with half-beat orb pairs and more pads; Pixelland and RAIZHELL pass T1-T7, Pixelland 0.98 presses/s of cube (bar 1.0, missed narrowly; s1 0.57), 5 and 7 orb pairs, 7 and 5 pads. **Played 2026-12-15:** livelier but rigid, "blocks and blocks" with no real design, ship the same ([playtests/2026-12-15_trajectory_s1b.md](../playtests/2026-12-15_trajectory_s1b.md)); slice 2 is not started. **Next:** [CREATIVE_PLAN.md](CREATIVE_PLAN.md) (D-024, approved 2026-12-15): design knowledge mined from the rated levels ([BLUEPRINT_MINING_SPEC.md](BLUEPRINT_MINING_SPEC.md)), a phrase composer and an airy clean-grid builder ([CREATIVE_ARCHITECTURE.md](CREATIVE_ARCHITECTURE.md)); **B1 passed (2026-12-15):** 17,356 rated cube sections labelled press by press; rated landings are filled terraces only 14% of the time, ceilings or hanging hazards on a fifth of easy-to-hard jumps, a quarter of presses use orbs (CREATIVE_PLAN §8). **Phase A built (2026-12-15, CREATIVE_PLAN §9):** floors on the grid with the 25 ms margin rule, floating decks, thick and bridged floors, ceilings and hanging spikes (`configs/generate_trajectory_a1.json`); Pixelland and RAIZHELL a1 pass T1-T3 and T5-T7, no cell with two objects; landings 36-46% filled (s1b 89%), ceilings over a quarter of the jumps. Hits now sit as close as 27 ms to a window edge (s1b 50 ms). **Rejected the same day: still "blocks and blocks"**; next to Stereo Madness a1 uses three times the blocks, no repeated patterns, no sky layer, and its ship parts are the untouched baseline corridor ([playtests/2026-12-15_trajectory_a1.md](../playtests/2026-12-15_trajectory_a1.md)). **Design first (D-025, 2026-12-15, CREATIVE_PLAN §10):** new generator `gdmaker/generate/design/` (patterns of thin pieces, ground and sky layers, varied ship obstacles; beats a guide); the first 90 s of Pixelland are playable (sm) in the simulator. **Next:** the developer judges the 30 s samples next to Stereo Madness (`runs/design/sample_d0/`) before whole songs are made. **Developer, 2026-12-15:** wants a trained generator learned from the rated levels (speed changes, traps, every mode, chosen difficulty) instead of hand-written rules: [LEARNED_DESIGN_PLAN.md](LEARNED_DESIGN_PLAN.md), approved the same day with an outside review's five changes. **L1 cube (2026-12-15, §8):** rated cube sections written as steps and built back keep their presses in 75.3% of 490 held-out sections (bar 70%), but **the developer rejected the 12 pairs: watered down**; the rebuilds keep about a third of the structure and three fifths of the hazards near the path. L1 stopped. **L1-grid (same day, §9, an outside review's proposal):** a 2D grid of ±5 blocks around the path keeps the look (97-100% of solids, caves intact) but only 59-68% of sections play the same (bar 80%); the window alone keeps 82%. Stopped. **Canonical s7 (§10, the reviewer's decision):** judged on its own path, 96.0% of cube and 98.9% of ship sections stay beatable, 38 pin types cover all objects; **the developer has not confirmed adopting s7, and no training starts without that**. TASK-003 (§11): exporter, Kaggle trainer, NumPy inference built and tested locally; smoke export 389 examples; nothing uploaded, nothing trained | `docs/TRAJECTORY_PLAN.md` §7, §9, §11; `runs/traj_eval/s1.json`; `artifacts/generated/*_s1_s0/` |
| Learned s7 generator (two-stage path + grid model; tasks reviewed in `.agent-workflow/`) | **Built end to end locally; trained only as a 14-minute pilot; draws no level design yet.** TASK-003: exporter, Kaggle trainer, NumPy inference. TASK-005: v1 export (5,252 examples). 2026-12-18, another agent's session with the developer's OK: private Kaggle upload of v1, pilot and pin16 runs (parity passes; typed F1 3% and 14%). TASK-006: free generation gives spike heaps on bare ground. TASK-007: two sampling faults fixed (decode v2): the right amount of terrain, as ragged lumps. TASK-008: v2 export, 19,113 examples (all 603 easy and 1,954 normal rated levels used), checked locally; trainer v2 settings and Kaggle folders staged. **TASK-009 (2026-12-19):** trainer schedule 15 + 65 minutes, patience 12, at most 400 epochs; **direct full-song generator** `gdmaker/learned/song_v2.py`, `scripts/generate_level.py --s7-direct`: every section drawn by the model, joined at rest states, solids as ordinary blocks, flat stretches counted, whole level validated. On the pilot weights the first 30 s of Pixelland come out playable (sm) in the simulator from 8 of 8 sections, and look like the pilot (lumps in the air): a pipeline proof, **not a level to play**. **TASK-010 (2026-12-19, with the developer's OK in chat):** `s7_v2` uploaded privately (licence unknown), CPU smoke kernel and local parity passed, **first v2 run on a T4: 41 minutes, 0.67 GPU-hours, both stages stopped on patience**. Same seeds and conditions, v1 pilot against v2: equal pass rate (69.8%); v2's paths are better (2.7% of cube paths without a press against 21%), **its grid draws half of v1's terrain and frames no ship section**. Full-length Pixelland and Werq from both weights: all four playable (sm) in the simulator, 3 to 7 flat sections each (5-14% of song time), taps on beats at chance level, 45-84 minutes a level; the pictures are ragged lumps (v1) or near-empty ground (v2). **v2 is not a level-design improvement; none of the four is a level to hand over as finished.** The developer has the first one (Pixelland v1) to try; no result yet. **Next, a decision, not a run:** what the grid model should learn (objective or representation) before any more GPU time; five options, from geometry cleanup to a new representation or a hybrid with the design generator, are listed at the end of LEARNED_DESIGN_PLAN §16. Measured next to Hybrid and Flow (`scripts/s7_benchmarks.py`): top surfaces in runs of three blocks or more 2-16% against 79-84%. **TASK-013 (2026-12-20):** a whole-block cube builder that draws a section from a stage-1 route (ordinary blocks, grounded standard spikes; an outside pilot, reproduced exactly and frozen) holds its gates on ten held-out sections (10 of 10) and gives 33 s of Pixelland that is playable (sm) in the simulator without a flat stand-in (`artifacts/generated/pixelland_wb_v2_30s/`, not played). It misses the press-count bars (0.85 mean, 3.97 largest), has presses that only work held, and its jumps are no closer to the song than chance. Experimental, wired into nothing; the readability pilot (TASK-012) still waits for a person's look (LEARNED_DESIGN_PLAN §19). **TASK-014 (2026-12-20):** a third builder (`whole_block_v3`) gives every jump a real beat or half-beat of the song first and lays the blocks around the place the player is then; a spike is kept only if every tap keeps 10 ticks on both sides. Ten held-out sections: 10 of 10, alive with every press as a 4-tick tap, no hold-only press on its route, 85% of presses within 35 ms of a beat (chance 14%). The joined 33 s of Pixelland (`artifacts/generated/pixelland_wb_v3_30s/`) passes the stricter playtest check in the simulator; not played. Costs: press count slightly worse than v2, two shapes carry the preview. Next: the developer's A/B try of the v2 and v3 previews (LEARNED_DESIGN_PLAN §20). **TASK-015 (2026-12-20), stage 1 of 3, no training:** 8,554 rated cube sections audited (164 training sections set aside as near-copies of validation ones) and written as lists of structures; drawn again from the words alone, 444 of 457 held-out standard sections keep the original's route in the simulator (97.2%, all bars met), after a grid study on training sections and a freeze. It proves a faithful copy, not a generator. TASK-016 waits for an independent review; TASK-012 still waits for a person's look (LEARNED_DESIGN_PLAN §21) | [LEARNED_DESIGN_PLAN.md](LEARNED_DESIGN_PLAN.md) §11-21; `.agent-workflow/claude-reports/`; `.agent-workflow/deliverables/TASK-010/`; `artifacts/generated/{pixelland,werq}_s7_direct_{v1,v2}/` |
| M6 Conditioning & controls | Not started | — |
| M7 Backend service | **First slice built 2026-11-30** at the developer's request, ahead of M6: endpoints in sonora's backend that run `generate_level.py` per job. **Second slice the same day:** jobs kept on disk and listed per analysis, a zip of several levels, the report fields of the copied path. Local only, nothing deployed | ARCHITECTURE "Web tab"; RESEARCH D-019 |
| M8 Frontend | **First slice built 2026-11-30:** tab "Geometry Dash level" in sonora's analysis page (options, progress, download). **Decoration d1** (designed from the song, by a language model or by rules) built the same day and **rejected by the developer in the game** ("no colour", "not pleasing"; `playtests/2026-11-30_decoration.md`). **Decoration d2** (colour rule, gradient blocks, horizon, shapes on the bars) built the same day; **played by the developer: all black**, cause unknown, set aside. **Copied decoration put first** (developer, same day; D-021): picture of the level, sources, earlier levels, zip; driven end to end in a browser; no copied level from the tab has been played | ARCHITECTURE "Decoration d2"; MODEL_DESIGN "Decoration"; RESEARCH §2.27, D-020; checklist below |

## Milestones and exit criteria

### M0 — Orientation and research spike (no product code)
- Exit:
  - [x] `docs/RESEARCH.md` covers every item in MASTER_PROMPT §3, with updated labels (2026-11-22).
  - [x] Reuse/fork/rebuild decisions for codec, object tables, simulator, tokenizer and exporter ([RESEARCH.md §3](RESEARCH.md), D-003 … D-007).
  - [x] A pinned target game version, recorded in `SPEC.md`: **GD 2.2091 Steam/Windows**, with the simulator's physics provisional (D-002). The exact build is confirmed in-game at M1 step 1.
  - [x] A first `docs/ROADMAP.md` (this file).

### M1 — Level IR, codec and in-game proof
- Exit:
  - [x] A hand-written test level using ≥ 4 modes, orbs, pads and speed portals round-trips through the IR, exports, **loads in the developer's game** and plays as intended (developer confirms).
    - **2026-11-22 playtest of v1:**
      - loads in-game ✔;
      - not playable ✘ (section A needed 12–50 ms inputs).
    - **v2 (same day):** every required tap ≥ 142 ms, inside the easy-band limits.
      - Imported ✔ and completed in about 10 attempts ✔; nothing felt unfair ✔ (see [playtests/2026-11-22_m1_test_v2.md](../playtests/2026-11-22_m1_test_v2.md)).
    - Agent side done:
      - `scripts/make_m1_test_level.py` builds the level: cube → ship → ball → UFO → wave → cube, yellow/pink/blue orbs, yellow/pink pads, 0.5×/1×/2× speed portals.
      - It round-trips through the IR and `.gdlvl`.
      - The simulator passes it on the planned route (13 transitions; provisional physics).
      - Exported to `artifacts/m1/gdmaker_m1_test.gdlvl`.
    - **Pending: in-game import and play.**
  - [x] The codec round-trips a sample of real levels within the supported subset: 1,000 random levels (500 per shard, seed 0, 29.1 M objects), 100% full and allow-listed-subset round trip, 0 decode errors (`runs/m1_roundtrip/20261122-212548/`; RESEARCH.md §5).
- Also built:
  - pinned package (`pyproject.toml`, `requirements-lock.txt`), 51 fast tests + 1 slow test;
  - object allow-list with editor snap offsets;
  - simulator build script and bridge (C++ core via MSVC);
  - debug renderer;
  - run manifests.

### M2 — Playability validator and gameplay metrics
- Exit:
  - [x] The validator agrees with the developer's in-game results on a small test set, including deliberately impossible levels: **8/8**, 2026-11-22 ([playtests/2026-11-22_m2_validator_set.md](../playtests/2026-11-22_m2_validator_set.md)).
    - The test set is built: `artifacts/m2/VT1…VT8`, with blind predictions in `artifacts/m2/predictions.json`.
    - Difficulty band: 6/8 clear. VT6 led to the ship limit being lowered to 2 blocks.
  - [x] The metrics show a documented relationship with official difficulty ratings (RESEARCH §2.11).
    - Strongest: mode changes ρ 0.59, 3×/4× speed share 0.55, portals/s 0.51, orbs+pads/s 0.50, hazards/s 0.49 (4,113 rated levels).

### M3 — Music integration and non-learned baseline (first end-to-end slice)
- Exit:
  - [x] For 5 varied songs, the CLI produces levels the validator passes (re-done with v3, 2026-11-25: all 5 playable (easy), all taps on their musical hit): RAIZHELL, Werq, Volatile Reaction, Synthetic 128, Pixelland, all **playable (easy)** on the planned route (2026-11-23).
  - [x] Required inputs line up with beats/accents within a stated tolerance (D-012). **332/332** required taps across the 5 songs have their beat inside the timing window; median offset 2.8–3.1 ms.
  - [x] The developer plays ≥ 2 in-game and agrees they feel synced and playable: RAIZHELL v3 ("seems good") and Werq v3 ("feels musically"), 2026-11-25.
    - 2026-11-23: the levels load and the song plays (D-008 verified); the structure follows the music.
    - 2026-11-25 sync check: no perceivable offset (−60…+60 ms).
    - RAIZHELL sync check: tentative pick B = 0 ms (unshifted), "all feel the same". Beat timing confirmed; no correction.
    - Still open: (a) the developer found the levels "too simple, spikes might have been random", so sync isn't *felt*; (b) completion/fairness not reported.
    - The developer chose to improve musicality first (2026-11-25).
    - **RAIZHELL v2:** 100% of required taps on real musical hits (v1: 44%); playable (easy), synced. Waiting for the replay.

### M4 — Training data pipeline
- Exit: a rebuild-from-scratch command, a data card in `docs/DATASET.md` with statistics, and a small "dev" subset that trains in minutes.

### M5 — Learned gameplay generator
- Exit: on a fixed evaluation set, the model beats the M3 baseline on pre-registered metrics (pass rate, music alignment, controllability error, human-likeness, novelty) without worse playability or originality.

### M6 — Conditioning and controls
- Exit: a controllability report in `docs/MODEL_DESIGN.md`, plus the developer's in-game sign-off on an easy → hard ladder from one song.

### M7 — Backend service / M8 — Frontend
- See MASTER_PROMPT §6. Not before M3 passes.

## Developer setup (answers from 2026-11-22)

| Question | Answer |
|---|---|
| GD version and platform | Steam PC, latest (2.209) |
| Geode | Not installed; willing to install Geode and mods such as GDShare |
| In-game checks | Yes, whenever needed |
| Compute | No NVIDIA GPU (Intel integrated graphics). Heavy compute (training, bulk simulation) goes to free Kaggle/Colab |
| PC | Windows 11 26H2, Intel Core Ultra 5, 15.5 GB RAM, ~200 GB free, Python 3.12.10, MSVC Build Tools 2022. **Smart App Control is on**: it blocks PyTorch DLLs, but not our locally built simulator DLL (see RESEARCH.md §1) |

## M1 plan (confirmed by the developer 2026-11-22; steps 2–8 done on the agent side the same day)

1. **In-game facts (developer, ~10 min).** Do the checklist below: exact version, Steam betas, a native `.gdlvl` export of a tiny level, song-folder naming, a backup. The exported file becomes our format reference.
2. **Package skeleton.** `gdmaker/` package, `pyproject.toml` pinned to Python 3.12, pinned requirements, pytest config; real `setup` and `test` commands in CLAUDE.md.
3. **Vendor and IR.**
   - Vendor gd-levelgen's codec and 2.2081 object tables (MIT header, THIRD_PARTY entry).
   - Define the `LevelIR` dataclasses (settings plus gameplay objects) and an object taxonomy with an M1 **allow-list**: blocks, spikes, jump orbs, pads, 8 mode portals, and gravity, size and speed portals. Only IDs that the simulator models and that are verified in `objects_2.2081.json` (see `research/gd-levelgen.md` §4).
   - Unit tests: IR invariants and a lossless IR ⇄ level-string round trip.
4. **Real-level round trip.** Decode → IR → encode a sample of dataset levels restricted to the allow-list; report the round-trip rate.
5. **`.gdlvl` writer.** Matched key-for-key to the developer's real export; cross-checked by reading it back with gmdkit (MIT) in a test.
6. **Debug renderer.** PNG strip of a level with an optional player path from the simulator (Pillow).
7. **Simulator build script + sanity check.** `scripts/build_simcore.ps1` (finds `vcvars64.bat` with vswhere; output to `artifacts/`). Run the probe on the M1 test level. Full validator interface stays in M2.
8. **M1 test level and in-game proof.**
   - A hand-written level using cube, ship, ball, UFO and wave, plus yellow/pink orbs, yellow/pink pads and 0.5×–2× speed portals.
   - Simulated (provisional) → exported as `.gdlvl` → the developer imports and plays it → logged in the playtest log.
   - It doubles as the first **physics parity check** for each mechanic it uses.

## Next three tasks (M5)

**M5 redesign approved 2026-11-26: [M5_REDESIGN.md](M5_REDESIGN.md)** (a learned section generator; asked for after an outside review of the session). Its section 9 is the task list.

- **Step 1 done, bars not met as measured** (M5_REDESIGN §13): 22% of rated sections are eligible (about 87,000 cube sections); but a search over the whole level reaches only a tenth of it, so few sections got a jump list (19,325 extrapolated, mostly empty), and only 139 sections could be compared for the grid test (76% same presses, bar 90%).
- **Step 1b done (M5_REDESIGN §14):** played section by section, the simulator handles 84% of eligible sections; about 31,800 cube sections with a jump list exist over the rated set (26 hours): bar met. But a section redrawn from the half-block grid keeps its presses in only 38 to 47% of cases (bar 90%): **the grid representation fails.**
- **Step 1c done (M5_REDESIGN §15): step 1 is passed.** Written as rectangles with half-unit edges, 90.7% of sections that need presses keep their number (bar 90%), with no drift towards easier gameplay.
- **Next (redesign §9):** step 2, measure a Stereo Madness copy and other reference levels with the `sm` limits (1 hour); step 3, build the section dataset with jump lists for the whole rated set (about a day of machine time, resumable) and the training file; then run A on Kaggle.
- **Step 2 done (M5_REDESIGN §16):** the game's own Stereo Madness was measured. The old timing measure failed it (17 ms taps on a staircase where players hold the button); the new one (`playability.comfortable`) gives 71 ms at its tightest tap. **`sm` tap limit: 70 ms** (was 45; D-017). The developer's 33 reference levels are verified by ID ([research/reference_levels.md](research/reference_levels.md)).
- **Step 3 under way (M5_REDESIGN §17):** `scripts/build_sections.py --name s1` is building the section dataset (layouts and jump lists for 45,711 rated levels; started 2026-11-26, about a day and a half, resumable by running the same command again).
- **Prepared 2026-11-26:** token format, training-file export, Kaggle script for run A, sample checker; the chain checks out on real sections (M5_REDESIGN §17). **Private upload of the section training file approved by the developer (2026-11-26).**
- **Run A started 2026-11-26 20:52** on the first two data files (1,644 levels, 4,920 training sequences): private dataset `atomictime/gdmaker-sections-s1`, kernel `atomictime/gdmaker-m5r-section-model`. It sat in Kaggle's GPU queue for over an hour (quota was not the cause; a second push changed nothing). Results: M5_REDESIGN §17 when it has run.
  - **2026-11-27 08:15: still queued, nothing has run.** Both pushes (20:52 and 21:57) are still waiting as GPU sessions. A third GPU push was refused with `Maximum batch GPU session count of 2 reached`, so a new push does not replace a queued one. The Kaggle CLI (2.2.5) has no command to cancel a session: the developer cancels the two queued runs on the kernel's page, then run A is pushed again with `--accelerator NvidiaTeslaT4`. Why the first push never started is not known `[ASSUMPTION: a problem on Kaggle's side; the same settings ran at once on 2026-11-25]`.
  - **Smoke test without GPU** (version 3, 08:19): the script now runs a few batches and four samples when it finds no GPU and labels the result `A-smoke`. It started at once, so the queue is a GPU matter, and finished in 12 minutes: the script runs from start to end and the local checker reads its output (M5_REDESIGN §17). It says nothing about the model. At 08:33 a GPU push was still refused (two sessions held).
  - **08:36: the developer cancelled both queued runs; run A pushed again (version 4, `--accelerator NvidiaTeslaT4`).** Still queued at 09:19. Kaggle's own figures (`kaggle quota`, 09:20): 5,473 s of GPU used of 21,600 s allowed this week (6 hours, not 30), nothing reserved, next reset 2026-11-28 08:00 local time. So quota is not used up, but only about 4.5 GPU-hours are left until then `[ASSUMPTION: a 6-hour allowance and a queue that does not move both point to scarce GPUs on Kaggle's side; not confirmed]`.
  - **09:21: reduced run A on a CPU as a hedge** (`A-cpu`, second private kernel `atomictime/gdmaker-m5r-section-model-cpu`, same dataset, same model): 7 hours of training at about 700 tokens/s (about 12 passes over the data; the GPU run would make more), 48 samples, about 9 hours in all. It can answer "does the loss fall, are samples well-formed", not the speed of a T4. Whichever of the two finishes first is checked first.
  - **08:44: the developer rebooted the PC** (commit had reached 62.1 of 63.5 GB: `WSAIFabricSvc` 12.1 GB, about 27 GB of shared memory not attributable without admin rights). After the reboot 9.2 GB. The build was restarted at 08:50 and carries on from file 15.
  - **Export for the comparison is ready, not uploaded** (14 files; numbers in M5_REDESIGN §17).
  - **18:59: the CPU run finished; the GPU run (version 4) was still queued** after more than 10 hours. **Run A result (CPU): the loss falls (4.44 to 1.84, still falling), but only 9 of 48 samples are well-formed and none is a beatable section that needs a press. Step 4's decision point is not met; the next step waits for the developer** (MODEL_DESIGN "Results per run").
  - **18:52: commit was at 49.9 of 59.5 GB** again, this time from Media Player (35.8 GB committed, 6 GB of it in RAM), which had looped a short video since 08:49 to keep the PC awake. Closed at 18:58 with the developer's OK: commit fell to 13.4 GB. `scripts/keep_awake.py` now holds the PC awake while the build runs.
- **Build is slower than estimated:** about 42 hours (3.3 s per level), not 28. After 14.07 h (2026-11-27 07:44) 13 files and 13,289 levels are done, 3.8 s per level, 163 errors; at that pace the whole set takes about 48 hours. After the restart: 23 of 39 files done by 18:52 (9 files, 8,352 levels, 3 errors in 9.9 hours, about 66 minutes per file); the rest should take until about midday on 2026-11-28. It yields 0.95 cube sections with a jump list per level, so the 20,000 bar of step 1 is reached at about 21,000 levels. 142 levels of the first four parts ended as out-of-memory errors; `--retry-errors` redoes them after the build.
  - **Evening: the developer judged the run A pictures** (all 9 well-formed samples next to their real sections) nowhere near real sections, and **chose one bounded retry, run R** (M5_REDESIGN §18): stop rule fixed before the run; if it fails, the learned generator is dropped and terrain mode stays. If Kaggle's GPU queue does not move, push again.
  - **23:30: preparing run R** found that one endless level was 23% of the training data, almost all of it empty sections; the training file now leaves out empty layouts and caps each level at 200 sections (DATASET §15b). New file from 28 data files uploaded as a new private version of `gdmaker-sections-s1`. The script trains an all-levels and a half model at once (this folds in the data-size comparison), saves the weights, and samples with and without the grammar and length rules.
- **Run R** replaces the data-size comparison and run B. Its stop rule decides whether the model continues to step 6 or terrain mode stays the generator.
  - **2026-11-28 22:34: the section build `s1` is finished** (45,647 levels, 30 errors after the retry, 817,240 eligible sections; DATASET §15b).
  - **2026-11-29: run R failed its stop rule** (M5_REDESIGN §18). After about 31 hours in Kaggle's GPU queue it ran in 70 minutes. All 192 deciding samples were well-formed, but only 11.5% were beatable in `sm` with a press (bar 30%) and 9.1% of those pressed on the asked beats (bar 25%). **The learned section generator is dropped; terrain mode stays the generator.** No further training starts without a new plan from the developer.
- **2026-11-29: copy mode (D-018, M5_REDESIGN §19), on the developer's plan.** Real cube sections of rated levels are pasted onto the song: presses on important beats, quiet parts never bare, no two pieces of a level from the same source level. Built: copy index (2,898 sections from 1,544 levels), `gdmaker/generate/copy.py`, `configs/generate_copy_c1.json`, evaluation `scripts/m5_copy_eval.py` (bars C1-C6, fixed before the five songs), calibration level `scripts/make_copy_calibration.py`. First level (synthetic 128 BPM): playable (`sm`) in the simulator, 20/20 aimed presses on their beat. Five-song results: M5_REDESIGN §19.
  - **Four rounds on the five songs (c1 to c4, 2026-11-29/30):** c4 passes C1 (5/5 playable in the simulator), C3 (median 64% of important beats pressed), C5 and C6; C2 fails narrowly (245 of 248 aimed presses confirmed; three songs miss one each) and C4 by 0.09 s on the 40 s test track. Changes made on the way, each after looking at the levels: only content within the player's reach is copied; pieces must not be bare; tap timing is judged per stretch; the hazard-run rule is not applied along a passing path. All in M5_REDESIGN §19.
  - **2026-11-30:** the developer accepted the two narrow misses and set C2 to at least 80% and C4 to at most 4 s; asked for real ship parts and for all kinds of sections. **Ship stretches are now copied too** (670 real ship sections from 486 levels; round c5: all six bars pass, all 15 ship stretches copied). Open of "all sections": the other modes (ball, UFO, wave, robot, spider) and other speeds; saw blades.
  - **2026-11-30, later:** the developer asked for all other modes. Indexes for UFO (381 sections), wave (75), ball (409), robot (18), spider (12) and a wider ship index (1,688); every non-cube stretch gets one of the modes. Round c7: all six bars pass; 14 of 15 mode stretches copied, one robot stretch fell back to the old corridor. **Spider is out** (its sections need no press in the simulator: the drawing probably lost a floor, or the spider's corridor rule is off). The mode indexes use object classes not checked in the game.
  - **Developer, next:** the copy calibration level, then RAIZHELL c7 (checklists below). Bar C7, the developer's verdict, decides.
- **Fixed 2026-11-29:** the "at most 3 hazards in a row" rule no longer counts spike beds under platforms (it judges runs along the passing path). Still open: `gdmaker.sync.measure` uses the old timing windows (copy mode's `measure_aimed` uses the comfortable ones).
- **New risk:** the comfortable-path measure is a simulator result; no in-game test of a jump chain yet. Add one to the next playtest.
- Dataset `r1` (50,109 rated levels) is built.

The older task list below is kept for reference; it is superseded by the redesign.

1. **Developer:**
   - send point 3 of the refinement instructions (the message ended at "3. Introdu");
   - play RAIZHELL t1 (checklist below): it is the first level with slabs, half spikes and stair steps on built floors, none of which has been checked in the game;
   - decide whether more block and spike types may be used (see task 2).
2. **Agent: more object classes.** Allowing every box-shaped block and spike (64 classes instead of 11) about doubles the usable real terrain and gives 2.5 times as many larger pieces (RESEARCH §2.21). Needs: a calibration level for the developer to play, so that the new hitboxes are checked against the game before generated levels rely on them.
3. **Agent: finish what run t1 failed.** Empty stretch over 4 s on one song; variety on very short songs; floors closer to real ones (heights, not only fill from the ground); no-press pieces (pad launches) inside runs; purpose test for single objects.

**Parked (2026-11-26):** the chunk model (M5b). It works technically (31% of its chunks are playable), but the developer's review puts dataset fidelity before invented shapes. Its config (`generate_patterns_g1.json`) is kept for comparison only.

Later levers, in order of expected effect: more object classes on the allow-list (needs in-game hitbox checks), other modes (ball, UFO, wave), decoration.

**M5 status, rated sources (2026-11-26, latest):**
- **Developer decisions (D-016):** sources must be rated and popular levels; the playability bar is what Stereo Madness asks (band `sm`).
- **Done:** all 39 rated files downloaded; per-object `moved` flag so rated levels can be used piece by piece; pilot on 4 files end to end (RAIZHELL r0: playable (sm), synced).
- **Finding:** from rated levels far fewer pieces survive (pilot: 24 runs from 18 levels), and RAIZHELL r0 is not richer than t1. The blockers are moved objects, object classes and piece width, in that order.
- **Running:** full rated rebuild (dataset `r1`). Then: library `r1`, five songs, comparison.
- **Next, to actually get richer levels:** more object classes (calibration level for the developer), pieces wider than 16 blocks, moved objects handled where the mover is simple.

**M5 status, terrain mode (2026-11-26, end of day):**
- **Developer decision:** longer stretches of one real level may be reused (D-015).
- **Built:** runs of consecutive real pieces (3,187 mined, 1,655 placeable from 784 levels) replayed on block floors, re-spaced to the music (`configs/generate_terrain_t1.json`). Purpose test extended to no-press pieces: 1,148 of them were nothing but flat floor.
- **Run t1, five songs:** all playable (easy) and synced; 87.7 objects per 100 blocks against 31.9 (baseline) and 382 (real). Fails: one empty stretch of 4.15 s, variety on the 40 s test track, height-distribution measure. Not played in-game. M5 is not passed.

**M5 status after the developer's review (2026-11-26, later the same day):**
- **Review of RAIZHELL g1:** too many unconventional structures; arbitrary floating blocks without purpose (RESEARCH §2.20). Two rules now apply: dataset fidelity before novelty (reproducing dataset structures is allowed), and every object needs a gameplay purpose.
- **Done in response:** purpose test (`patterns.prune`): 697 of 1,377 real press patterns carried purposeless object groups, 793 groups removed, 921 patterns left. New config f1: real pieces only, no scenery, no model pieces. RAIZHELL f1 is playable (easy) and synced.
- **Honest state:** f1 is clean but as sparse as v4 (20.4 against 21.2 objects per 100 blocks; real levels 382). M5 is not passed.

**M5 status (2026-11-26, before the review):**
- **M5a built and evaluated** (MODEL_DESIGN "Results per run"): 5/5 levels playable (easy) and synced; variety up 4 to 16 times; **density not improved**, so measure 5a fails and M5 is not passed. In-game check open.
- **Library v1:** 2,829 chunks of real levels pass the simulator; 234 were built by 3+ creators and are the only ones placed (D-014).
- **Kaggle:** the CLI on the dev PC is signed in. Private dataset `atomictime/gdmaker-chunks-v1` and private notebook `atomictime/gdmaker-m5b-chunk-model` created with the developer's OK.
- **M5b run g1** (MODEL_DESIGN, RESEARCH §2.19): 31.4% of the model's chunks are playable (easy); 714 usable new shapes, most of them larger than anything in the common real library. RAIZHELL g1: playable, synced, 42 objects per 100 blocks.

## Timeline document and build notes (2026-12-01)

The developer asked for a detailed timeline of the whole project (failed attempts and decisions included), for that file on GitHub, for a quiet "learning blog" section with pictures on the sonora site, and for the public site to be updated.

- **Written:** `..\sonora\docs\GD_LEVEL_GENERATOR_TIMELINE.md` (about 7,000 words, 11 pictures) and the note "Ten days, ten dead ends" at `/notes/geometry-dash-levels`, reached from an 11 px link at the foot of the rail and one line in the level tab. Numbers and quotes were taken from this repo's docs by four read-only passes over ROADMAP, SPEC, the playtests, RESEARCH, M5_REDESIGN, MODEL_DESIGN, DATASET and the research files, then checked against each other; where the docs disagree the timeline uses the vaguer wording.
- **Checked:** type check and linter clean; production build with the hosted settings passes and both notes pages are static; the pages were looked at in a browser at desktop, wide and phone width; sonora's API tests pass (14).
- **Published:** sonora commit `34e64a9` pushed to `main`. Vercel built it as a production deployment (state READY) and https://sonora-nu-indol.vercel.app/notes and /notes/geometry-dash-levels answer 200 with the article's title; the pictures load there (checked in a browser).
- **Not proven:** the level tab on the public site. The public analysis engine was not running during the check (nothing listened on its port), so no analysis and no level was made there. On a public engine the copied option is refused, which leaves bare and designed decoration, the two options the developer set aside (D-021).
- **Disagreements found in our own docs while writing** (not fixed here): the headers of ROADMAP ("Current milestone: M4"), ARCHITECTURE ("M1 in progress"), M5_REDESIGN and MODEL_DESIGN are stale; the copy index after the pad rule is given as "100 sections dropped" and as 2,898 to 2,804; the lost levels of the section build as 134 and as 142; the end of the section build as 22:00 and 22:34; run R's model size as 6.6 M and as 5.6 M weights.

## Web tab, copied decoration: checklist (developer, open since 2026-11-30)

**What is proven:** through the page, against a local sonora with RAIZHELL (first 30 s, difficulty hard): two copied levels in one job, both playable (sm) in the simulator, pending calibration (13 of 13 and 10 of 10 aimed presses on the beat; 9 and 8 source levels; 1,315 and 765 copied objects); the page showed progress, the picture, the song strip, the source list, the install command and the zip; after a page reload during the run it picked the job up again; after a server restart the levels were still listed; one bare level afterwards appeared in the list of earlier levels. sonora's job runner has 3 tests with a stand-in generator. **What is not:** nobody has played a level made through the tab; whether a copied level looks in play like `look.png` (the same renderer's picture of d2 did not match the game); a whole song through the tab since the change (only 30 s); the tab on the developer's own sonora (`npm install` not run there); difficulty, presses and the other options are first values no playtest has judged.

1. **Start the site** as in part B of the next checklist (`uvicorn` in `sonora\backend`, `npm install` once and `npm run dev` in `sonora\frontend`), open http://localhost:3000, upload a song, open the tab "Geometry Dash level".
2. **Generate:** leave "Copied from the source levels" chosen, pick a difficulty you would play, length 60 s for a first try, Generate. Then follow "Into the game" under the result (the song command, with the game closed; then Import).
3. **Look for:**
   - **Page:** does the picture give a fair idea of the level; is the list of source levels useful; is anything missing that you want to choose or see?
   - **Game, look:** does the level look like the picture, and like real levels? Any stretch that is black, plain grey, or has pieces of decoration cut off at a join?
   - **Game, play:** can it be finished; places where you die although the path in the gameplay map looks clear (give the song time); joins between two source levels that cannot be read.
   - **Difficulty:** does the chosen difficulty feel like it?
4. **Report back:** each point, and what to change first.

## Web tab and decoration d2: checklist (developer; part A answered 2026-11-30: d2 is all black in the game)

**What is proven:** the tab was driven in a browser against a local sonora with the synthetic test track (options, progress bar, result panel, preview, download, one run with the designed decoration d1). **Decoration d1 was seen in the game's editor by the developer and rejected** ("no colour", "not pleasing"); its fills, edge lines and glow were drawn as in the picture. Decoration d2 runs end to end (30 s of RAIZHELL through `generate_level.py`: playable in the simulator, synced, run unchanged) and its pictures were looked at by the agent. **What is not:** nobody has seen a d2 level in the game; colour changes and pulses have never been seen in play; the options `presses`, `other_modes`, `length_s` and the difficulty windows are first values that no playtest has judged; the site is not deployed anywhere; the sonora tab itself was not driven again after d2 (its backend lists the d2 looks; the page was not reopened).

**A. The d2 level in the game** (this decides whether the decoration can be trusted). **Result 2026-11-30: failed at the first point. The developer played it: "is it supposed to be all black instead of red, orange, yellow the other bright colors etc.?"** The other points could not be judged. Cause unknown; the tests to run first are in `playtests/2026-11-30_decoration.md`. Set aside by the developer for the copied option. The original checklist, for when d2 shows its colours:

1. **Files,** all in `gd-maker\artifacts\generated\raizhell_d1_s0\`, all the same gameplay, song ID 1600001 (the RAIZHELL file already installed):
   - `raizhell_d1_d2.gdlvl`: the language model's design "Voltage Mirage" (lavender, magenta and cyan blocks on deep blue). Picture: `look_d2.png`. **Play this one.**
   - `raizhell_d1_d2neon.gdlvl`, `raizhell_d1_d2sky.gdlvl`, `raizhell_d1_d2forge.gdlvl`: three looks by the rule-based designer (pictures `look_d2neon.png`, `look_d2sky.png`, `look_d2forge.png`). Sky is the dark-blocks-on-a-bright-background kind. Import one only if its picture appeals.
2. **Import:** in the game: Create, My Levels, Import, pick the file. The level is called "gdmaker RAIZHELL d1 d2" (or "... d2neon" and so on).
3. **Look for,** playing it (the editor shows only the starting colours):
   - **Colour:** is there enough of it now? Do blocks stand off the background everywhere?
   - **Blocks:** do they look like the picture (a gradient, faint seams, a bright edge, a glow)? Do the plain default blocks show through anywhere? Is any floor invisible, or drawn where there is nothing to stand on?
   - **Background:** is the band of light along the ground there? Are the large shapes behind the play pleasant or in the way?
   - **Hazards:** are spikes and saws easy to see everywhere, also in the sky look near the ground?
   - **Beat:** do glow and outlines flash on the beat, and blocks and background on strong beats in the loud parts? Too much, too little?
   - **Sections:** do the colours change when the song moves to another part?
   - **Play:** does it play exactly like the bare version (`raizhell_d1_rectangles.gdlvl`)?
4. **Report back:** each point as described or what you saw instead (a screenshot of anything odd helps), which look you prefer, and what still does not please.

**B. The web tab on your own PC**

1. Start sonora's backend and frontend as its README says (`uvicorn sonora.main:app --port 8000` in `sonora\backend`; `npm install` once and `npm run dev` in `sonora\frontend`). The frontend's packages are not installed on this PC yet: `npm install` puts about 500 MB into `sonora\frontend\node_modules`, inside OneDrive.
2. Open http://localhost:3000, upload a track, open the tab "Geometry Dash level", choose options, Generate.
3. **Look for:** does the form make sense; is anything missing that you want to set; does a level arrive and import.
4. **Report back:** what to add, change or remove in the form.

## Copy mode: calibration and RAIZHELL f1 (full copy) checklist (developer, open since 2026-11-30)

**A. Calibration level** (two minutes; it decides whether copy-mode levels can be trusted at all)

1. **File:** `gd-maker\artifacts\copy_calibration\copy_calibration.gdlvl` (`preview.png` next to it shows what the simulator expects). No song needed.
2. **Import:** GD closed is not required; in the game: Create, My Levels, Import, pick the file.
3. **Look for,** playing normally (4 presses in all):
   - **T1, blocks 12 to 22:** a long low ceiling of ten half-height blocks. Do not press. The cube must run through. Dying at its start = squashed blocks are taller in the game than in the simulator.
   - **T2, blocks 30 to 42:** jump onto the long step (twelve ordinary blocks and a narrow strip at its end). The cube must land on it at its left end, run its whole length and drop off at its right end. Falling through anywhere = report where.
   - **T3, blocks 50 and 53:** two spikes hanging upside down that look as if they touch the cube's top. Do not press. The cube must survive both.
   - **T4, blocks 60 to 61 and 70:** two small ground spikes side by side, then one taller ground spike: one jump each. Do they look and kill like spikes of that size?
4. **Report back:** for each of T1 to T4: as described, or what happened instead (where the cube died, what it looked like).

**B. RAIZHELL c8** (only if A was as described; every stretch is copied from rated levels: cube, wave, cube, ship, cube, robot, cube). c7 was played on 2026-11-30 without A: died at 5 to 6% at a pad that must be jumped over ([playtest log](../playtests/2026-11-30_copy_mode.md)); such sections are no longer used. c8 and Werq c7: fell through floors drawn as one wide stretched block; since c9 rectangles are grids of ordinary blocks

1. **File:** `gd-maker\artifacts\generated\raizhell_f1_s0\raizhell_f1.gdlvl` (the full copy; `game_look.png` in the same folder shows it with the game's sprites), song ID 1600001 (the RAIZHELL file already installed). Pictures: `preview.png` and `stretches\stretch_01_cube.png` to `stretch_07_cube.png` (02 wave, 04 ship, 06 robot), in song order (each copied piece is marked with its source level's ID).
2. **Import** as above.
3. **Look for:** can it be finished; places where the cube dies although the picture's green path looks clear (give the block number from the picture, or the song time); joins between two pieces that feel wrong (a floor that ends, a jump that cannot be read); whether the presses at the strong beats feel on the music; whether it reads as a level built from real levels. Blocks are plain grey: decoration and colours are not copied.
4. **Report back:** finished or not and in how many attempts; the places from point 3; your verdict (bar C7).

The other four c7 levels are next to it (`werq_c7_s0` 1600002: ball, wave, robot; `volatile_reaction_c7_s0` 1600003: UFO, ship; `pixelland_c7_s0` 1600005: robot, ship, ball, wave, UFO; `synthetic_128_c7_s0` 1600004: wave). The mode stretches use saw blades, other spike shapes, gravity portals and blue orbs and pads whose hitboxes nobody has checked in the game: a death that the picture's path does not explain is worth the block number and what the object looked like. After a section that can flip gravity there is a column of blue gravity portals: does the player come out the right way up? In the mode stretches also look for: places the ship cannot get through although the picture's path does; whether the joins between two ship sections (4 open blocks) feel fair.

## RAIZHELL t1 playtest checklist (developer)

1. **File:** `gd-maker\artifacts\generated\raizhell_t1_s0\raizhell_t1.gdlvl` (terrain mode; song ID 1600001, the RAIZHELL file you already installed). `preview.png` in the same folder shows the level. The other four are next to it (`werq_t1_s0`, `volatile_reaction_t1_s0`, `pixelland_t1_s0`, `synthetic_128_t1_s0`), same song IDs as before. f1 (single pieces on flat ground) and the rejected g1 are still there for comparison.
2. **Import:** My Levels → Import. It appears as "gdmaker RAIZHELL t1".
3. **Look for:**
   - the built platforms: stepping up onto them, spikes on top, dropping off the end. Does any step or drop kill you or feel unfair? (Stair steps and drops are new and unchecked in the game.)
   - any object that still has no reason to be there;
   - long flat platform tops: do they feel empty?
4. **Report:** completed (attempts)? Where did you die most (rough time)? Does it read as a built level now, and what is the first thing you would still change?

**g1 review (developer, 2026-11-26):** rejected for its look: too many unconventional structures and arbitrary floating blocks. Whether it was played to the end was not stated. Logged in `playtests/2026-11-26_m5a_patterns.md`.

## Previous: next three tasks (closing M4, opening M5)

1. **Developer decisions:**
   - **Conditioning plan (D-013 update):** music enters through the plan and the placement step (as in M3); the learned model only chooses and chains obstacle patterns. Yes or no?
   - **Kaggle account** for M5 training: do you have one (free)? If not, Colab works too.
   - **More levels:** the rest of `2024_300k` is a 39 GB download (above the 25 GB ask-first limit) for roughly 38,000 more usable static levels. Not needed to start M5; decide after the first model.
   - **In-game:** play Werq v4 (checklist below).
2. **Agent: prepare the M5 training set.** Quality filter in the loader (length 30–300 s, at least 100 gameplay objects: about 4,500 static levels today); re-express each level on its own rhythm grid; write the M5 metrics down before training (playable rate, longest empty stretch, pattern variety, distance to real levels per difficulty).
3. **Agent: first learned model on Kaggle/Colab** (small, minutes on the dev subset first), compared against the M3 baseline on the same five songs.

**M4 status (2026-11-26):**
- **Dataset v1** built from both level sets: 38,454 levels, 12,171 with fully static gameplay (v0 had 53). About 4,500 of the static ones are at least 30 s long with 100+ objects (DATASET.md §12).
- **Song pilot** (approved 2026-11-25): 289 songs analysed, all audio deleted. By the rule fixed in advance the result is **NO-GO** for more songs: median lift 0.007 against a bar of 0.10 (RESEARCH §2.16). The same test on 533 older levels gave 0.000.
- **Exit criteria:** rebuild commands (DATASET.md §8; `[ASSUMPTION: not re-run from an empty folder]`), data card (§12–13), dev subset of 300 static levels (6 MB). Whether it "trains in minutes" is checked at the start of M5.
- **Baseline improved meanwhile:** backlog B-1 done (below).

## Backlog (noted by the developer, to do after the current milestone's core)

- **B-1 No long empty stretches** (2026-11-25, Werq v3): at most ~4 s without something to play. Where the music has no strong accents, fall back to light obstacles on beats. Werq v3 has two 20 s gaps.
  - **Done 2026-11-26** (`Generator._fill_gaps`, `cube.accents.max_empty_s = 4.0`; RESEARCH §2.17). Werq v4: longest stretch 3.9 s (v3: 20.4 s), playable (easy), 43/43 taps on their hit. RAIZHELL, Volatile Reaction and Pixelland were regenerated as v4 too: all playable (easy) and synced, longest stretch 3.6 / 3.4 / 3.7 s (v3: 7.8 / 5.6 / 5.5 s). **In-game check pending** (checklist below).

## Werq v4 playtest checklist (developer)

1. **File:** `gd-maker\artifacts\generated\werq_v4_s0\werq_v4.gdlvl` (song ID 1600002, the Werq file you already installed; nothing new to install). `preview.png` in the same folder shows the level.
2. **Import:** My Levels → Import. It appears as "gdmaker Werq v4".
3. **Look for:** the two long quiet parts of v3 (about 0:42–1:02 and 2:12–2:32) now have single spikes on the beat. Do they feel like part of the music, or like filler?
4. **Report:** completed (attempts)? Any stretch that still feels empty? Any of the new spikes that feels off the beat or unfair?

Optional, same steps: `raizhell_v4_s0\raizhell_v4.gdlvl` (song 1600001), `volatile_reaction_v4_s0\volatile_reaction_v4.gdlvl` (1600003) and `pixelland_v4_s0\pixelland_v4.gdlvl` (1600005), all under `gd-maker\artifacts\generated\`. Their songs are the files you installed for v3. Werq is the one that matters, because it had the long gaps.

## M3 sync check (developer, blind)

1. **Files:** `gd-maker\artifacts\m3_sync\sync_A.gdlvl` … `sync_E.gdlvl`.
   - Each uses the synthetic track (song ID 1600004, already installed).
   - **Don't open `key.json`.**
2. **Import** all five (My Levels → Import). They appear as "gdmaker sync A" … "E".
3. **Play each one without pressing anything:** the cube launches off a yellow pad on every 2nd kick drum by itself (40 s). Watch and listen: does each launch hit the kick?
4. **Report:**
   - the letter that feels **most in time**;
   - for the others, whether the launch comes **before** or **after** the kick;
   - "they all feel the same" is a useful answer too.

## M3 playtest checklist (developer)

1. **Files** (`gd-maker\artifacts\generated\`):
   - `raizhell_faster_phonk_s0\raizhell_faster_phonk.gdlvl` (song ID 1600001);
   - `werq_s0\werq.gdlvl` (song ID 1600002);
   - each folder also has `preview.png`, the level with the simulated path.

   Three more if you have time: `volatile_reaction_s0` (1600003), `synthetic_128_s0` (1600004), `pixelland_s0` (1600005).
2. **Install the songs** (close Geometry Dash first). From the `gd-maker` folder, run each line below once **without `--yes`** (a dry run that only says what it would do), then again **with `--yes`**:
   - `.venv\Scripts\python.exe scripts\install_song.py "C:\Users\atomi\Downloads\RAIZHELL - Faster Phonk NCS - Copyright Free Music.mp3" --id 1600001 --yes`
   - `.venv\Scripts\python.exe scripts\install_song.py "..\sonora\backend\test-audio\werq.mp3" --id 1600002 --yes`

   The script refuses to overwrite any song file it didn't create, and refuses while GD is running.
3. **In GD:**
   - turn on **No Song Limit** in the options, so the game doesn't delete the file;
   - **Import** the `.gdlvl` files (My Levels → Import);
   - on the level's page, **don't press the song's download button**.
4. **Play them:** RAIZHELL is 2:07, Werq is 2:42; practice mode is fine.
5. **Report:**
   - **Song:** does your song play (yes/no)? Does it start in time with the level, or is it early or late?
   - **Feel:** do the jumps land on the beats?
   - **Result:** completed (attempts)? fair/easy?
   - **Anything off:** for example ship sections too boring, or obstacles too close together.

## M2 validator test set — playtest checklist (developer)

1. **Files** (in `gd-maker\artifacts\m2\`): `VT1_easy_cube.gdlvl` … `VT8_wave_squeeze.gdlvl`.
   - Each is 5–20 seconds long.
   - **Don't open `predictions.json` or the PNGs first,** so the check stays blind.
2. **Import:** My Levels → **Import**, once per file (8 imports). Each appears as "gdmaker VT…".
3. **Play each one** (normal mode is fine, practice allowed). Give each level **up to 20 attempts**; if you haven't beaten it by then, stop and call it "not beaten".
4. **Report** for each VT: **beaten / not beaten**, roughly how many attempts, and **fair & easy / possible but hard / felt impossible**. A one-line table is perfect, for example `VT1 beaten 2 fair`.

## M1 playtest checklist (developer)

1. **Files** (in `gd-maker\artifacts\m1\`):
   - `gdmaker_m1_test.gdlvl`: the test level;
   - `gdmaker_m1_test_minimal.gdlvl`: the same level with a minimal key set, only needed if the first won't import;
   - `gdmaker_m1_test.png`: what the level looks like, with the simulated path.
2. **Import:** GD → *Create* → *My Levels* → **Import** → pick `gdmaker_m1_test.gdlvl`. It appears as "gdmaker M1 test v2". You can delete the old "gdmaker M1 test" from My Levels.
   - If the import fails, try `gdmaker_m1_test_minimal.gdlvl` and note any message.
3. **Look for:**
   - **In the editor:** do the objects match the PNG?
   - **Playing it (practice mode is fine)**, about 26 s, in this order:
     - cube, as in v2: single spike, yellow pad over two spikes (no input needed), double spike, yellow orb up onto a 3-block platform, pink pad over one spike;
     - 2× speed → ship tunnel (back to 1× inside);
     - ball (flip up over floor spikes, down under ceiling spikes);
     - UFO over two low pillars (1 and 2 blocks);
     - wave corridor;
     - cube at 0.5×: a blue orb on your path flips you up to the ceiling, a second one flips you back down;
     - 1× and the end.
   - Note anything that feels different from the PNG: a pad or orb launching higher or lower, a portal that doesn't trigger, an unfair death, the wave dying when it touches the ceiling or floor.
4. **Report:**
   - whether the import worked (full or minimal file);
   - the exact game version;
   - whether you completed it (attempts, practice or normal);
   - the section and what happened, for anything that felt off.

I log this in the playtest table below and in the allow-list `parity` fields.

## In-game checklist for the developer (M1 step 1)

Change nothing in `%LOCALAPPDATA%\GeometryDash` except the backup copy in step 5.

1. **Version.**
   - **Do:** open GD and read the version shown in the game. Also check *Steam → Geometry Dash → Properties → Updates* (or *Installed Files*) for the build ID.
   - **Report:** the exact version (2.209 or 2.2091) and the build ID, if shown.
2. **Steam betas.**
   - **Do:** open *Steam → Geometry Dash → Properties → Betas*.
   - **Report:** the list of branches, or "none".
3. **Native export reference file.**
   - **Do:** in *Create → My Levels*, make a new level named `gdmaker-blank`, place 3 ground blocks and 1 spike, and save. Use **Export** in My Levels, then **Import** that same file back.
   - **Copy** the exported file into `gd-maker\playtests\fixtures\` (`*.gdlvl` is git-ignored, so it stays local).
   - **Report:**
     - where the game saved it, and its exact extension;
     - whether re-import worked.
4. **Song folder facts (look only).**
   - **Do:** in the game's settings, find "No Song Limit" and "Change Custom Songs Location". In File Explorer, open `%LOCALAPPDATA%\GeometryDash`.
   - **Report:**
     - whether each of the two settings is on;
     - the *naming patterns* of the audio files you see (e.g. `123456.mp3`, `10001234.ogg`). Don't send the files.
5. **Backup.**
   - **Do:** with GD **closed**, copy the whole `%LOCALAPPDATA%\GeometryDash` folder to a dated folder outside OneDrive (e.g. `C:\GD-backups\2026-11-22\`).
   - **Report:** the backup location. This backup protects you before any later test that touches game files.

## Flow levels: playtest checklist (developer, open since 2026-12-18)

State and background: `docs/CREATIVE_PLAN.md` §11, `docs/ASTRA_RUN.md`. All three are **playable (sm) in the
simulator**; none has been played. Both songs are already installed (1600005 Pixelland, 1600002 Werq).

1. **Files:** `gd-maker\artifacts\generated\pixelland_pulse\pixelland_pulse.gdlvl` (Flow + 4 pads + 2 orbs),
   `...\pixelland_flow\pixelland_flow.gdlvl` (Flow without pads and orbs),
   `...\werq_flow_r2\werq_flow.gdlvl` (a second song; not `werq_flow_s0`).
2. **Import** each as before (the levels' names start with "gdmaker").
3. **Look for:** do the two raised ship entrances in Pixelland (1:39 and 2:32) and the raised exits (1:23 and 2:44; Werq 1:31) feel right; do the spikes on the
   flat ship surfaces help; do pads launch on the beat; **the orbs** (Pixelland 0:30 and 2:51, Werq 2:34): can you
   hit them without thinking about the jump before, or do they feel off the beat; does Werq hold up as well as
   Pixelland Hybrid did.
4. **Report:** which of Pixelland Hybrid, Flow and Pulse you prefer; the first unfair or unreadable place in each
   (time or percent); whether orbs should stay.

## Risk register

| # | Risk | Likelihood | Impact | Mitigation | Status |
|---|---|---|---|---|---|
| R1 | The simulator (built for 2.2081) doesn't match the developer's game (2.209) | Medium | High | Pin a version. In-game check of simulator verdicts at M1/M2. Restrict to mechanics we've verified | Open |
| R2 | Smart App Control blocks native code on the dev PC | Confirmed for PyTorch; **not** for our MSVC-built simulator DLL | Medium | PyTorch on Kaggle/Colab (D-001). Keep the Python simulator engine as a fallback in case SAC starts blocking the DLL | Open (mitigated) |
| R3 | The simulator is too slow for validator-in-the-loop generation | Medium | Medium | Measured in M0: C++ core 9–43× faster than Python, but ship sections still take ~17 s → segment-wise validation, frontier limits | Open |
| R9 | Search false negatives / wrong-route passes in the simulator | Confirmed (M0 probe) | High | Cap ≥ 4000, "unknown" verdict, route check on replay (D-005) | Open |
| R10 | The game rejects our `.gdlvl` files (format undocumented) | Medium | High | Match a real export from the developer's game; `CCLocalLevels.dat` fallback (D-003) | Open |
| R12 | "Simulator passes" ≠ "a human can play it": the search uses frame-perfect (4 ms) inputs | **Confirmed** (M1 playtest) | High | Timing-window check per required tap and easy-band limits (D-010) are built. Flying modes and multi-press sequences are not checked yet | Open (partly mitigated) |
| R13 | The simulator fails real rated levels (7 of 19 easy ones tried) | Confirmed | Medium | Investigated (RESEARCH §2.11): trigger-moved solids (groups) and non-90° rotated solids. Generated levels use neither. Real-level filters must exclude levels whose collidables are in groups | Understood; limits real-level data only |
| R14 | Validator verdicts depend on wall-clock time limits (busy PC → "unknown") | Confirmed | Medium | 900 s safety stop; timeouts reported as unknown, never fail | Mitigated |
| R11 | GD audio start differs from FFmpeg's decode (MP3 encoder delay), breaking the ±20 ms sync | Medium | Medium | M3 playtest asks about it; if needed, a click-track level to measure the offset, then correct with kA13 or a placement shift | Accepted: blind sync check 2026-11-25. No perceivable difference across −60…+60 ms, so no correction applied |
| R15 | Custom song ID 1600001+ might belong to a real Newgrounds song, so the game shows or downloads another song | Low | Low | install_song.py never overwrites foreign files; IDs are configurable. 1600001–1600005 played the local file in-game (2026-11-23) | Mitigated |
| R16 | Generation is slow (5–25 min per song), almost all of it validation of ship sections | Confirmed | Low | Fine for M3. Later: cheaper ship validation (structural + shorter searches) | Open |
| R4 | The learned model produces sparse or safe levels (as gd-levelgen's did) | High | Medium | Rule-based baseline first; plan-driven conditioning; metric-targeted decoding | Open |
| R5 | No paired music–level data | Certain | Medium | Pilot done (289 songs). Pairs exist but carry almost no readable sync (R18), so music enters through the plan instead (D-013 update, awaiting the developer) | Open (changed approach) |
| R17 | Too little clean training data: only ~1% of rated levels are fully static (obstacles moved by triggers) | Confirmed | High | Dataset v1 adds 7 of 66 `2024_300k` shards: 12,171 static levels, about 4,500 of useful length. The other 59 shards (39 GB, ask first) would add roughly 38,000 | Mitigated |
| R18 | Real levels follow their songs too weakly at object level for a model to learn music sync from level↔song pairs | Confirmed (pilot: median lift 0.007 rated, 0.000 older; bar 0.10) | High for the original M5/M6 idea | Keep sync in the planner and placement step, where it is exact and was confirmed in-game; the model learns obstacle patterns only. Possible later: measure presses from simulator replays instead of object positions | Open (plan changed, awaiting the developer) |
| R20 | Levels from the pattern library are more varied but not more built: object density equals the baseline's and is far below real levels | Confirmed (p1; again with f1: 20 objects per 100 blocks against 382) | High (it is what the developer judges by) | Terrain from real sequences of chunks; more object classes. Not: scenery or invented shapes (rejected in the review of g1) | Open |
| R23 | Reusing longer stretches of real levels comes close to rebuilding other players' levels | Open (needs the developer's decision on how long a stretch may be) | Medium | Keep a cap per real level; never redistribute the library; publishing stays the developer's act | Open |
| R21 | Most real-level chunks are one creator's design; placing them would surface other players' work | Confirmed (5,121 of 5,750 distinct chunks) | Medium | Only chunks built by 3+ creators are placed (D-014); rarer ones are training material only | Mitigated |
| R22 | No-press patterns and the newly used objects (slab, half and small spikes, pink pad, ceiling squeezes) have no in-game parity check yet | Open | Medium | Safety margin for no-press chunks; developer playtest of a p1 level; fall back to `min_creators` higher or scenery off | Open |
| R19 | Most static levels are unrated (only about 1 in 28 has stars) and many are tiny or unfinished | Confirmed | Medium | Quality filter (length, object count); difficulty from our own metrics (M2) rather than stars | Open |
| R6 | The user's song cannot play in-game without overwriting a song file or using a mod | Medium | Low | Research options; don't block gameplay work on it | Open |
| R7 | Dataset licence unclear | Certain | Medium | Research/training use only; never redistribute | Open |
| R8 | sonora's time resolution is too coarse for gameplay | Confirmed | Medium | Supplementary onset/downbeat step (D-004); measured 98% of beats within ±20 ms on the synthetic track | Mitigated (verify on real music at M3) |

## Playtest log

| Date | Game version | Level (hash/ID) | Result | Notes |
|---|---|---|---|---|
| 2026-11-25 | Steam 2.209x | RAIZHELL v2 → v3 | v2 "more musical", but the first ship started at the build-up; **v3 "seems good"** (ship on the drop) | Accent placement + build-up/drop rule. [playtests/2026-11-23_m3_generated.md](../playtests/2026-11-23_m3_generated.md) |
| 2026-11-23 | Steam 2.209x | M3 RAIZHELL + Werq (+3 others imported) | **Song plays** after install_song.py; ship arrives on the climax; **beat sync not judgeable** ("too simple, spikes might have been random") | Sync check built (blind offset ladder). [playtests/2026-11-23_m3_generated.md](../playtests/2026-11-23_m3_generated.md) |
| 2026-11-22 | Steam 2.209x | M2 validator set VT1–VT8 | **8/8 agree on possible vs impossible**; 6/8 on difficulty band | Ship easy limit lowered to 2.0 blocks. [playtests/2026-11-22_m2_validator_set.md](../playtests/2026-11-22_m2_validator_set.md) |
| 2026-11-22 | Steam 2.209x (exact build not reported) | `gdmaker_m1_test.gdlvl` v2 (`ee539f32f514`) | **Import OK. Completed in about 10 attempts, nothing unfair** | Wave was new to the developer (most deaths there). 14 objects marked playtest-ok. [playtests/2026-11-22_m1_test_v2.md](../playtests/2026-11-22_m1_test_v2.md) |
| 2026-11-22 | Steam 2.209x (exact build not reported) | `gdmaker_m1_test.gdlvl` v1 | **Import OK. Not completable**: section A (cube 1x) felt impossible | The simulator's path needed 12 ms and 21 ms timing windows. Details: [playtests/2026-11-22_m1_test.md](../playtests/2026-11-22_m1_test.md) |
