# CLAUDE.md — working rules for this repository

This repo builds a **music-driven Geometry Dash level generator**: song → sonora music analysis → gameplay plan → level → physics validation → in-game export. **Gameplay first; decoration later.** Requirements: `SPEC.md`. Plan and status: `docs/ROADMAP.md`.

The developer works alone, on Windows, with intermediate programming experience. Write code and explanations they can follow and maintain.

## Before you start any task

1. Read `docs/ROADMAP.md` to find the current milestone and its exit criteria. Work only toward that milestone unless the developer says otherwise.
2. Check `docs/RESEARCH.md` and the relevant design doc before re-researching something. Extend them; don't duplicate them.
3. If the task touches music input, read `docs/MUSIC_INTEGRATION.md`. If it touches data, read `docs/DATASET.md`. If it touches the generator, read `docs/MODEL_DESIGN.md`.

## Golden rules

- **Verify, don't assume.** Label every claim in the docs:
  - `[VERIFIED <date> <how>]`: you ran it or read it yourself;
  - `[REPORTED <source>]`: a README, paper or page says so;
  - `[ASSUMPTION]`: your hypothesis, with how it will be tested.

  Never invent sonora internals, dataset fields, object IDs, property keys or physics constants. Look them up in code, data or the verified tables, and cite where they came from.
- **Physics decides playability.** Never call a level "playable" unless the validator passed it and it uses only mechanics the validator models exactly for the pinned game version.
- **Reuse before rebuild.** Check gd-levelgen (MIT), sonora and established GD tooling first. Record every reuse, fork or rebuild decision, with licence and attribution, in `THIRD_PARTY.md` and `docs/RESEARCH.md`.
- **Small vertical slices.** Prefer a crude end-to-end path to a polished component in isolation.
- **No frontend or backend-service work before M3 passes.** If asked, give a thin demo and state plainly what is unproven.

## Hard safety rules

- **Never upload levels to the official Geometry Dash servers.** Publishing is always a manual act by the developer.
- **Never write `CCLocalLevels.dat` or other save files while the game is running.** Always back up first, and tell the developer where the backup is.
- **Never modify the `sonora` repository** without the developer's explicit approval of the specific change. Treat its `result.json` as an external contract.
- **Never commit** datasets, decoded levels, audio, model checkpoints or secrets. `data/`, `runs/`, `artifacts/` and `*.ckpt` are git-ignored.
- **Never redistribute** dataset levels or song audio.
- **Ask first** before:
  - any compute job expected to exceed about 2 GPU-hours;
  - any paid service;
  - any download over about 25 GB;
  - crawling any game server;
  - deleting anything outside this repo's scratch folders.

## Documentation duties

Update the docs **in the same change** as the code they describe.

| Change | Update |
|---|---|
| New finding or experiment | `docs/RESEARCH.md` (with label, command, result) |
| Module boundary, interface or format change | `docs/ARCHITECTURE.md` |
| Data source, filter or schema change | `docs/DATASET.md` |
| Model, representation, conditioning or eval change | `docs/MODEL_DESIGN.md` |
| sonora field use, adapter or time-alignment change | `docs/MUSIC_INTEGRATION.md` |
| Milestone progress, new risk, next tasks | `docs/ROADMAP.md` |
| Requirement, parameter or constraint change | `SPEC.md` (and the decisions log) |
| New command or gotcha | this file |

Decision records are short: context, options, evidence, decision, revisit-if.

## Engineering conventions

- **Language:** Python for the core pipeline (matches sonora and gd-levelgen). Pin the version in the project config once chosen, and keep it compatible with the developer's Windows setup. Frontend stack is decided at M8.
- **Layout:** one package with separate modules for music adapter, IR and codec, planner, generator, validator, exporter, and (later) API. Scripts go in `scripts/`, tests in `tests/`, and configs in `configs/`. Avoid deep frameworks until they are needed.
- **Configs over constants:** generation, training and evaluation settings live in versioned config files. Every run writes a manifest (config, seed, git commit, data manifest hash, game version, sonora schema version).
- **Determinism:** seed everything. Generation must be reproducible from (inputs, parameters, seed, model version).
- **Tests:**
  - codec round-trip, IR invariants and adapter schema handling get unit tests;
  - the validator gets known-pass and known-fail fixture levels;
  - keep small real sonora `result.json` files and short decoded levels as fixtures.

  Tests must run on CPU without the full dataset.
- **Performance work** comes after correctness. Profile before optimising.
- **Explain for the developer:** module docstrings say what the module does and why. Non-obvious GD facts (units, step rates, key meanings) cite their source.

## In-game testing protocol

When an in-game check is needed, give the developer a numbered checklist:

1. the file to use and where it is;
2. how to import it;
3. what to look for;
4. what result to report back.

Log the outcome (date, game version, level ID or hash, result, notes) in `docs/ROADMAP.md` or `playtests/`.

## Commands

Fill these in as soon as each one exists. Remove the placeholders as you go.

```text
setup:      py -3.12 -m venv .venv
            .venv\Scripts\python.exe -m pip install --no-deps -r requirements-lock.txt
            .venv\Scripts\python.exe -m pip install --no-deps -e .
            .venv\Scripts\python.exe scripts\fetch_external.py                      # gd-levelgen + gdforge at pinned commits
            powershell -ExecutionPolicy Bypass -File scripts\build_simcore.ps1      # simulator core -> %LOCALAPPDATA%\gdmaker\simcore
test:       .venv\Scripts\python.exe -m pytest              # fast suite (325 tests pass on 2026-12-20; 1-15 min depending on the PC's load; add -m "not sim" for the pure-Python ones)
            .venv\Scripts\python.exe -m pytest -m slow      # + full simulator run of the M1 test level (~1 min)
generate:   .venv\Scripts\python.exe scripts\generate_level.py "<audio>" [--seed 0] [--name "..."]   # song -> artifacts\generated\<name>_s<seed>\ (15-40 min)
song:       .venv\Scripts\python.exe scripts\install_song.py "<audio>" --id 1600001 [--yes]   # DEVELOPER ONLY: copies the song into GD's folder (GD closed)
sync-check: .venv\Scripts\python.exe scripts\make_sync_check.py      # blind audio-offset test levels -> artifacts\m3_sync\ (key.json = answers)
            .venv\Scripts\python.exe scripts\make_sync_check.py --audio "<song>" --song-id <id> --name <name>   # same, on any song's detected beats
relink:     .venv\Scripts\python.exe scripts\relink_song.py <level.gdlvl> --id 1600002     # give a level its own song ID
test-level: .venv\Scripts\python.exe scripts\make_m1_test_level.py      # -> artifacts\m1\ (.gdlvl, .png, report)
roundtrip:  .venv\Scripts\python.exe -I scripts\m1_roundtrip_real.py --sample-per-shard 500 --seed 0   # -> runs\m1_roundtrip\
obstacles:  .venv\Scripts\python.exe scripts\m2_obstacle_table.py      # timing window of single obstacles per speed (~1 min)
validate:   .venv\Scripts\python.exe scripts\validate_level.py <file.gdlvl|level.txt> [--band easy]   # -> runs\validate\ (report + preview)
vt-set:     .venv\Scripts\python.exe scripts\make_m2_validator_set.py      # M2 in-game validator set -> artifacts\m2\ 
difficulty: .venv\Scripts\python.exe -I scripts\m2_difficulty_metrics.py --workers 5   # metrics vs stars, ~25 min
study:      .venv\Scripts\python.exe -I scripts\m2_playability_study.py --per-band 150 --sim-hard 60 --workers 5 --time-limit 45   # ~10 min
analyse:    (from ..\sonora) backend\.venv\Scripts\python.exe backend\scripts\analyse_file.py <audio> --mode deep --out <dir>   # deep mode only; sonora's own venv
probe-data: .venv\Scripts\python.exe -I scripts\m0_dataset_probe.py <subcommand>   # M0 research; see docs/research/datasets.md §10
probe-sim:  .venv\Scripts\python.exe scripts\m0_sim_probe.py                        # M0 research; see docs/research/gd-levelgen.md §3
build-data: .venv\Scripts\python.exe -I scripts\build_dataset.py --name r1 --workers 5 --dev-size 50 --subsets 2026_50k_rated 2024_300k --min-stars 1   # CURRENT: rated levels only -> data\processed\r1\ (hours)
            .venv\Scripts\python.exe -I scripts\build_dataset.py --name v1 --workers 4 --dev-size 300   # old: all levels of both sets -> data\processed\v1\ (~2 h 40 min for 11 shards)
song-pilot: .venv\Scripts\python.exe -I scripts\m4_song_pilot.py select|urls|fetch|align      # 300-song pilot (done 2026-11-26); urls + fetch touch RobTop's server and Newgrounds: ASK FIRST
            .venv\Scripts\python.exe -I scripts\m4_song_pilot.py align --dataset v1 --all-levels   # re-test alignment on stored features, no downloads (~8 min)
patterns:   .venv\Scripts\python.exe -I scripts\m5_patterns.py mine --dataset v1 --name v1      # cut chunks and runs out of the static training levels (~4 min)
            .venv\Scripts\python.exe -I scripts\m5_patterns.py measure --name v1 --workers 4 [--reuse]   # simulate each chunk -> data\patterns\v1\library.json (--reuse: only new chunks)
            .venv\Scripts\python.exe -I scripts\m5_patterns.py prune --name v1 --workers 4     # strip object groups without effect on play -> library_purpose.json (~8 min)
            .venv\Scripts\python.exe -I scripts\m5_patterns.py stats --name v1
rated-lib:  .venv\Scripts\python.exe -I scripts\m5_patterns.py mine --dataset r1 --name r1 --min-stars 1 --min-downloads 10000 --allow-moving
            .venv\Scripts\python.exe -I scripts\m5_patterns.py measure --name r1 --band sm --workers 4
            .venv\Scripts\python.exe -I scripts\m5_patterns.py prune --name r1 --workers 4
copy-index: .venv\Scripts\python.exe -I scripts\build_copy_index.py --name s1     # sections copy mode may paste -> data\sections\s1\copy_index.json.gz (~3 min)
mode-index: .venv\Scripts\python.exe -I scripts\build_mode_index.py --name s1 --mode <ship|ufo|wave|ball|spider|robot> --fly --time-limit 12   # real sections of one portal mode -> data\sections\s1\copy_index_<mode>.json.gz (ship 18 min, ball 7, UFO 3, the others under a minute)
generate-c: .venv\Scripts\python.exe scripts\generate_level.py "<audio>" --config configs\generate_copy_c1.json --name "<Song> c1" --song-id <id>   # CURRENT (D-018): real sections pasted onto the song
            bash scripts/run_copy_songs.sh configs/generate_copy_c1.json c1      # the five test songs, one after another (~1 h)
            .venv\Scripts\python.exe -I scripts\m5_copy_eval.py artifacts\generated\<name>_c1_s0 ... --out runs\m5_copy_eval\c1.json   # bars C1-C6
            .venv\Scripts\python.exe scripts\render_stretches.py artifacts\generated\<name>_s0     # close-ups of the cube stretches, piece starts marked -> <folder>\stretches\
            .venv\Scripts\python.exe scripts\render_game_look.py artifacts\generated\<name>_s0     # picture with the game's own sprites and colours -> <folder>\game_look.png
traj-0:     .venv\Scripts\python.exe scripts\traj_slice0.py [--seed 0] [--seconds 20]   # trajectory generator slice 0 (D-022, branch trajectory): 20 s synthetic cube stretch, built once and judged -> artifacts\trajectory\slice0_s<seed>\ (~30 s)
generate-j: .venv\Scripts\python.exe scripts\generate_level.py "<audio>" --config configs\generate_trajectory_s1.json --name "<Song> s1" --song-id <id>   # trajectory generator slice 1 (D-022, branch trajectory): whole song, original terrain on the beat
            bash scripts/run_traj_songs.sh configs/generate_trajectory_s1.json s1      # the five test songs, then bars T1-T7 -> runs\traj_eval\s1.json
            .venv\Scripts\python.exe -I scripts\traj_eval.py artifacts\generated\<name>_s1_s0 ...   # bars T1-T7 on finished levels
            .venv\Scripts\python.exe scripts\generate_level.py "<audio>" --config configs\generate_trajectory_s1b.json --name "<Song> s1b" --song-id <id>   # slice 1b: denser cube, half-beat orb pairs, more pads (TRAJECTORY_PLAN §12)
generate-a: .venv\Scripts\python.exe scripts\generate_level.py "<audio>" --config configs\generate_trajectory_a1.json --name "<Song> a1" --song-id <id>   # D-024 phase A: clean grid, floating floors, ceilings (4-7 min a song)
            .venv\Scripts\python.exe -I scripts\measure_structure.py artifacts\generated\<name>_s0 ... --out runs\structure\<tag>.json   # cube stretches labelled like the rated sections, compared with rated val sections at 1x (~2 min)
generate-d: .venv\Scripts\python.exe scripts\generate_level.py "<audio>" --config configs\generate_design_d1.json --name "<Song> d1" --song-id <id>   # D-025 design-first generator: patterns, ground and sky layers, varied ship (90 s of Pixelland: ~2 min)
flow:       .venv\Scripts\python.exe scripts\generate_level.py "<audio>" --flow [--seconds 60] --name "<Song> Flow" --song-id <id> [--out <new folder>]   # design generator + 3 ranked compositions a stretch + Flow edits (ship spikes, raised portals, pads and orbs on beats); Werq 162 s: 6 min. Exit code 0 = playable (the strict sync line is printed, not a bar), 1 = not playable: read report.json (playable, synced, flow.selected)
            add --s7-model runs\astra\trained   # pace and height cues from verified s7 samples (needs the local pilot weights; not in git)
            .venv\Scripts\python.exe -I scripts\refine_design.py artifacts\generated\<run>_s0 artifacts\generated\<new> --name "<Name>" [--flow]   # the Flow edits on a saved, verified design run; the source stays as it is
            .venv\Scripts\python.exe scripts\astra_compare.py <run folder> <run folder> ...      # same-song design runs side by side
s7-direct:  .venv\Scripts\python.exe scripts\generate_level.py "<audio>" --s7-direct runs\astra\trained [--seconds 30] [--s7-band hard] [--s7-candidates 4] [--name "..."] [--song-id <id>] [--out <new folder>]   # the WHOLE level from the s7 model (gdmaker\learned\song_v2.py; config configs\generate_s7_direct.json; about a minute a section with 4 candidates). Exit code 0 = playable (sm) in the simulator and the written file replays; read summary.json (fallback_bridges, candidate_*_rate) and look at preview.png before saying anything about the level
s7-check:   .venv\Scripts\python.exe -I scripts\astra_validate.py runs\astra\trained --limit 64   # typed object recovery on the same validation masks (pilot; trained16 = pin16)
            .venv\Scripts\python.exe -I scripts\astra_audit.py data\learned\s7_v1               # condition counts of an export; --calibrate-to <new folder> for the blended-intensity experiment
            (weights: runs\astra\trained = the pilot, "v1"; runs\s7_v2\trained = the v2 run of 2026-12-19. A whole song takes 45-85 min)
            .venv\Scripts\python.exe -I scripts\s7_direct_eval.py <run folder> <run folder> ... --out <file.json> [--clean-previews]   # finished --s7-direct runs side by side: candidates, flat sections and their share of song time, ship framing, terrain, repetition, taps against chance, time (seconds; --clean-previews writes preview_clean.png without path and marks)
            .venv\Scripts\python.exe -I scripts\s7_benchmarks.py <run folder> ... --out <file.json> [--previews <folder> --rows 1 4 --group pixelland=<folder name>,<folder name>]   # finished levels of ANY generator from their written files (reads only): replay, pieces and platform runs, standing on blocks, taps on beats and in loud/quiet parts; pictures with and without the path, and the same 267 blocks of several levels stacked (TASK-010: eight levels, under a minute)
            .venv\Scripts\python.exe -I scripts\s7_tap_windows.py <run folder> ... --out <report.json> --summary <table.md> [--workers 4] [--feedback <folder>=<text>]   # finished levels of ANY generator (reads only): every required cube press as a 4-tick tap swept in time, window around the saved start in ticks and ms (pass 17 ticks = 70 ms), hold-only presses apart, press by press against timing_windows and comfortable; sim_playable, passes_playtest_checks and actual_player_feedback kept apart (TASK-011: eight levels, 5 to 10 min with 4 workers)
            .venv\Scripts\python.exe -I scripts\s7_ship_matrix.py --out .agent-workflow\deliverables\TASK-011 [--reuse-paths] [--workers 4]   # ship terrain: 48 paths sampled once from runs\s7_v2\trained (seed 20261218) and saved, then pilot and v2 grid weights x pins joint/after on the same paths; stops if the decoder ran another pin order than asked; solid cells a second before and after pins, corridor and framed rates, simulator pass, failure causes, stage-2 epoch table (34 min on a quiet PC; pilot_after and v2_joint are controls)
readability: .venv\Scripts\python.exe -I scripts\s7_readability_ranker.py eval-pairs --weights .agent-workflow\deliverables\TASK-012\frozen_ranker --pairs <pairs.jsonl> --out <new report.json>   # offline readability ranker (TASK-012; LEARNED_DESIGN_PLAN §18), read-only, next to two fixed rules
            (one JSON object a line: pair_id, category, mode cube|ship, speed, preferred a|b, label_kind, a and b = {rects [[x0,y0,x1,y1]], objects [[id,x,y,rot,fx,fy,[[k,v]]]], spawn_y, length}, trace_xy_a and trace_xy_b = [[x,y]] in LEVEL units or null)
            ... score-cases --weights <folder> --cases <cases file> --out <new file>   # unlabelled cases (schema gdmaker.readability_cases/1): raw scores per id of all three scorers
            .venv\Scripts\python.exe -I scripts\s7_readability_compare.py diagnose --weights <folder> --out <json>   # finished Pixelland and Werq levels, diagnosis only (41 s)
            ... pool --out <folder> --at-most 4 ; ... compare --weights <folder> --pool <folder> --out <folder> --at-most 1   # repeat each until it says complete / prints the table; every step is saved (23 min + 12 min)
            (data and training, only for a NEW experiment in NEW folders: s7_readability_data.py --out <folder> --per-family 60 --seed 20261219 (8 min, resumable) ; s7_readability_ranker.py train --data <folder> --out <folder> --report <folder>)
s7-eval:    .venv\Scripts\python.exe -I scripts\s7_sample_eval.py --tag decode_v2 --out .agent-workflow\deliverables\TASK-007 [--reuse]      # free generation from runs\astra\trained and trained16: 24 conditions x 4 candidates, simulator, sheets next to real sections (17 min on a quiet PC; --reuse redraws from the saved candidates). Stage-2 decoder v2 and stage-1 top_p 1.0 by default since TASK-007
            add --checkpoint v2=runs\s7_v2\trained --data data\learned\s7_v2 --tag <tag> --out .agent-workflow\deliverables\TASK-010   # other weights, same seeds and conditions (TASK-010: pilot arm 10 min, v2 arm 13 min)
            add --decode-mode legacy --tag legacy   # the decoder before TASK-007 (TASK-006's second arm); --decode-options '{"nms_r": 2}' changes v2's settings (infer_v2.DECODE_V2); --stage1-top-p 0.95 = TASK-006's first arm; --path-samples 0 skips the stage-1-only paths
learned-l1: .venv\Scripts\python.exe -I scripts\learned_l1.py fidelity --per-part 60 --parts 30 --seed 7 --out runs\learned\l1_heldout_s7.json   # step language: rated cube sections encoded, rebuilt, played (~3 min)
            .venv\Scripts\python.exe -I scripts\learned_l1.py pictures --src runs\learned\l1_heldout_s7.json   # 12 random rated-vs-rebuilt pairs -> runs\learned\l1_pictures\
learned-grid: .venv\Scripts\python.exe -I scripts\learned_l1_grid.py offsets ; ... run --workers 4 (~70 min) ; ... pictures --variants c15 s7   # L1-grid test (LEARNED_DESIGN_PLAN §9)
            .venv\Scripts\python.exe -I scripts\learned_l1_grid.py diag --workers 4      # search noise and the cost of the ±5-block window alone (~8 min)
            .venv\Scripts\python.exe -I scripts\learned_l1_grid.py vocab                 # canonical pin vocabulary from parts 31-39 -> runs\learned\pin_vocab_s7.json (~3 min)
            .venv\Scripts\python.exe -I scripts\learned_l1_grid.py canonical-check --workers 4   # canonical s7 on 300 held-out cube + 100 ship sections, contact sheet -> .agent-workflow\deliverables\TASK-002\ (§10)
pathgrid:   .venv\Scripts\python.exe -I scripts\export_pathgrid_data.py --max-levels 200 --workers 4 --out data\learned\s7_smoke   # two-stage s7 examples, smoke (~2.5 min; LEARNED_DESIGN_PLAN §11); full export: no --max-levels, --out data\learned\s7_full
            (options: --cap-per-level N picks N sections evenly over each level; --zero-press-cube-keep-rate R keeps that share of no-press cube sections, 0.15 by default, same ones every run; --keep-zero-press-cube keeps all; --max-levels-per-band N)
            .venv\Scripts\python.exe -I scripts\export_pathgrid_data.py --modes cube ship --max-levels-per-band 800 --cap-per-level 6 --zero-press-cube-keep-rate 0.15 --workers 4 --shard-size 2000 --out data\learned\s7_v1   # v1 training set (35 min, 5,252 examples; LEARNED_DESIGN_PLAN §11)
            .venv\Scripts\python.exe -I scripts\pathgrid_roundtrip.py --data data\learned\s7_smoke --workers 4   # each example rebuilt from its labels and played, + stage2_view.png (~2 min)
            .venv\Scripts\python.exe -I scripts\pathgrid_cpu_bench.py [--weights runs\astra\trained --out <file> --note "<what else runs>"]      # NumPy inference timing (random weights, or a checkpoint's), each stage-2 decoder with its number of passes -> cpu_bench.json
            .venv\Scripts\python.exe -I scripts\export_pathgrid_data.py --modes cube ship --max-levels-per-band 3500 --cap-per-level 12 --zero-press-cube-keep-rate 0.15 --workers 4 --shard-size 4000 --out data\learned\s7_v2 --summary <file>   # v2 training set (3 h 41 min with the game running, 19,113 examples, 4.5 MB; LEARNED_DESIGN_PLAN §14). Uploaded privately on 2026-12-19 with the developer's OK: atomictime/gdmaker-s7-v2, licence unknown
            .venv\Scripts\python.exe -I scripts\pathgrid_export_check.py --data data\learned\s7_v2 --out <report.json>   # before an export may leave the PC: identities, paths, values inside the model's classes, counts per condition, load + one batch per mask mode (seconds; exit code 0 = no problem)
            kaggle\train_pathgrid_v1.py: the v2 settings (run "v2", three mask modes, pin weight 4, focal loss off, 15 + 65 minutes, patience 12, at most 400 epochs: TASK-009) ran once on 2026-12-19 (TASK-010: kernels atomictime/gdmaker-pathgrid-v2-smoke and -v2-t4, 41 min on a T4; output in runs\s7_v2\smoke and runs\s7_v2\trained). Kernel folders: runs\kaggle_pathgrid_v2\kernel_smoke, kernel_t4 (README.txt there has the command order). Another upload or kernel run needs the developer's new OK in chat; the repository keeps NO_GPU = "smoke"
mine:       .venv\Scripts\python.exe -I scripts\mine_blueprints.py steps --workers 4   # D-024 step B1: every rated cube section labelled press by press -> data\blueprints\s1_steps.jsonl.gz (~3 min)
            .venv\Scripts\python.exe -I scripts\mine_blueprints.py report              # per-band shares -> runs\blueprints\b1_report.json
calibrate:  .venv\Scripts\python.exe scripts\make_copy_calibration.py      # stretched blocks + ground spikes, for an in-game check -> artifacts\copy_calibration\
generate-t: .venv\Scripts\python.exe scripts\generate_level.py "<audio>" --config configs\generate_terrain_r1.json --name "<Song> r1" --song-id <id>   # terrain mode from rated levels, Stereo Madness limits (before copy mode)
            (configs\generate_terrain_t1.json = t1: same from the unrated v1 library with the easy limits; superseded)
generate-p: .venv\Scripts\python.exe scripts\generate_level.py "<audio>" --config configs\generate_patterns_f1.json --name "<Song> f1" --song-id <id>   # single real pieces on flat ground, every object with a purpose, no scenery
            (configs\generate_patterns.json = p1: pieces built by 3+ creators plus scenery; configs\generate_patterns_g1.json = g1: p1 plus model-invented pieces. Both kept for comparison; the developer rejected their look on 2026-11-26.)
step1:      .venv\Scripts\python.exe -I scripts\m5r_step1.py --shards 8 --per-shard 30 --workers 4 --time-limit 45 --near-s 0.5 --tolerance 7.5 --rated-popular-levels 44172   # M5 redesign step 1 (~40 min; --time-limit 0 = no simulation, ~10 min)
sections:   .venv\Scripts\python.exe -I scripts\build_sections.py --name s1 --workers 4     # section dataset (M5 redesign step 3) -> data\sections\s1\ (FINISHED 2026-11-28; a full build took ~2 days; stop any time, the same command carries on)
            .venv\Scripts\python.exe -I scripts\build_sections.py --name s1 --workers 4 --retry-errors   # AFTER the build: redo levels that ended in an error (out of memory)
            .venv\Scripts\python.exe -I scripts\build_sections.py --name s1 --stats         # numbers from the parts finished so far
            .venv\Scripts\python.exe -I scripts\build_sections.py --name ref_official --files "<GD>\Resources\levels\1.txt" ...   # level files, e.g. the official levels
            .venv\Scripts\python.exe -I scripts\build_sections.py --name ref_candidates --only-shards levels-v1-00000.jsonl --ids <IDs>   # chosen levels (docs\research\reference_levels.md)
keep-awake: .venv\Scripts\python.exe -I scripts\keep_awake.py <pid of the job's main python.exe>   # no idle sleep until that process ends (lid close still sleeps)
tokens:     .venv\Scripts\python.exe -I scripts\export_section_tokens.py --name s1      # training file from the finished parts -> data\sections\s1\kaggle\section_tokens.json
run-A/B:    copy section_tokens.json into runs\kaggle_m5r\dataset\ and kaggle\m5r_section_model.py into runs\kaggle_m5r\kernel\ (both folders hold their metadata json), then inside each folder:
            kaggle datasets create -p .   (first time; later: kaggle datasets version -p . -m "<note>")      # PRIVATE, licence unknown
            kaggle kernels push -p .   ;   kaggle kernels status atomictime/gdmaker-m5r-section-model   ;   kaggle kernels output atomictime/gdmaker-m5r-section-model -p ..\<run>\output
            .venv\Scripts\python.exe -I scripts\m5r_check_samples.py runs\kaggle_m5r\<run>\output\section_samples.json    # grammar, simulator, sm, rhythm
run-R:      kernel folder runs\kaggle_m5r\kernel_R\ (kernel atomictime/gdmaker-m5r-run-r3 since the second 2026-11-28 restart, T4 x2): python -m kaggle.cli kernels push -p . --accelerator NvidiaTeslaT4 -t 8100
            then m5r_check_samples.py on each output\section_samples_<all|half>_<rules|rules-t1|raw>.json -> check_<arm>_<mode>.json; stop rule = m4_strict, m5_of_m4_strict (M5_REDESIGN §18)
step1c:     .venv\Scripts\python.exe -I scripts\m5r_step1c.py --shards 8 --per-shard 30 --workers 4 --steps 1.0 0.5   # sections redrawn from merged rectangles (~11 min)
step1b:     .venv\Scripts\python.exe -I scripts\m5r_step1b.py --shards 8 --per-shard 30 --workers 4 --rated-popular-levels 44172   # each eligible section alone, original vs redrawn (~11 min)
eval-m5:    .venv\Scripts\python.exe -I scripts\m5_eval.py --library v1 --baseline <folders> --model <folders>   # pre-registered M5a measures -> runs\m5_eval\
kaggle:     .venv\Scripts\python.exe -I scripts\m5_patterns.py export-tokens --name v1      # training file -> data\patterns\v1\kaggle\chunk_tokens.json
            kaggle datasets version -p . -m "<note>"          # run INSIDE the folder that holds the file + dataset-metadata.json (see gotcha)
            kaggle kernels push -p .                          # run INSIDE the folder with kaggle\m5b_chunk_model.py + kernel-metadata.json
            kaggle kernels status atomictime/gdmaker-m5b-chunk-model
            kaggle kernels output atomictime/gdmaker-m5b-chunk-model -p .      # -> generated_chunks.json; copy to data\patterns\v1\kaggle\
            .venv\Scripts\python.exe -I scripts\m5_patterns.py measure-generated --name v1 --workers 4 [--limit 4000]   # simulator pass rate of the model
web:        (from ..\sonora\backend)  .venv\Scripts\python.exe -m uvicorn sonora.main:app --host 127.0.0.1 --port 8000
            (from ..\sonora\frontend) npm install   (once; not done on the dev PC yet)   then   npm run dev      # http://localhost:3000, tab "Geometry Dash level"
            .venv\Scripts\python.exe scripts\generate_level.py "<audio>" --config configs\generate_copy_c1.json --options <options.json> --out <folder> [--design-brief <answer.txt>]   # what the web tab runs; options: gdmaker\options.py
            .venv\Scripts\python.exe scripts\decoration_brief.py messages <result.json>      # the task a language model gets for the decoration (no network here)
            .venv\Scripts\python.exe scripts\decoration_brief.py check <answer.txt>          # is a model's answer usable, and what design does it give
web-test:   (from ..\sonora\backend) .venv\Scripts\python.exe -m pytest tests\test_gdlevels.py      # the tab's job runner with a stand-in generator (1 s)
redecorate: .venv\Scripts\python.exe scripts\redecorate.py artifacts\generated\<name>_s0 --tag d2 [--look <kit>] [--rules] [--brief <answer.txt>] [--audio "<song>"]   # dress a finished bare level again (seconds) -> <slug>_d2.gdlvl, look_d2.png, decoration_d2.json
export:     TBD
train:      TBD
```

## Known facts and gotchas (append as discovered)

- One GD grid block = 30 units. Object key `1` = object ID, `2` = x, `3` = y. `[REPORTED gd-levelgen levelstring.py; verify at M1]`
- The dataset stores `level_string` as `urlsafe_base64(gzip(text))`. Very old levels may be zlib-compressed or uncompressed. `[VERIFIED README + gd-levelgen codec, 22 Nov 2026]`
- The two subsets of `yusp48/geometry-dash-levels` have different schemas (`level_name` vs `name`, typed vs string numbers). `[VERIFIED first records, 22 Nov 2026]`
- gd-levelgen's simulator targets GD 2.2081, steps at 240 Hz, and does not simulate rotate, follow, scale, area or keyframe triggers. `[REPORTED README + read physics.py]`
- sonora timeline windows are coarse (6 s/3 s deep, 10 s/5 s quick). Beats are individual, and loudness has a 0.1 s hop. `[VERIFIED code read at sonora fa2d957]`
- **Smart App Control is on** on the dev PC. `import torch` (2.15.0+cpu) fails with `OSError: [WinError 4551] An Application Control policy has blocked this file`. Keep local code pure Python + numpy, and send PyTorch work to Kaggle/Colab. Never change this setting; it is the developer's call. `[VERIFIED 2026-11-22]`
- **MSVC Build Tools 2022 are installed but not on PATH** (`C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools`, `cl` 14.44). There is no g++ and no WSL.
  - gd-levelgen's automatic build only knows g++, so build its C++ core with `cl /O2 /std:c++17 /EHsc /fp:precise /LD gdsim.cpp /link /DEF:gdsim.def` after running `vcvars64.bat`, then point `GDGEN_SIM_LIB` at the DLL. Steps: `docs/research/gd-levelgen.md` §2.3.
  - The unsigned DLL **does** load under Smart App Control, **but only if the MSVC linker wrote it outside OneDrive.** A DLL built inside this OneDrive-synced project folder, and any *copy* of a DLL, gets WinError 4551. `[VERIFIED 2026-11-22]`
    - That's why `scripts/build_simcore.ps1` builds straight into `%LOCALAPPDATA%\gdmaker\simcore\`. Never copy the DLL.
    - The first load right after a build can also be refused; a retry seconds later works. The build script does this check for you.
  - Never write build output into `external/`.
  - **Smart App Control can start blocking a DLL that loaded fine before.** It happened on 2026-11-25, two days after the build, after which `generate_level.py` silently ran on Python, timed out on ship sections and reported them "unknown". Re-running `scripts/build_simcore.ps1` fixed it at once. `generate_level.py` now refuses to run without the C++ core unless you pass `--allow-slow`. `[VERIFIED 2026-11-25]`
  - Without the DLL, `gdmaker.sim` falls back to the Python engine. It gives the same results but is ~10–40× slower (the M1 test level: ~1 min with the DLL, much longer without).
- gd-levelgen's simulator:
  - **Search cap:** use `max_frontier >= 4000`. At its default of 256, passable levels can be reported as failing, so a pruned or timed-out "fail" means *unknown*.
  - **"Pass" means alive at the goal x, not the intended route.** Always replay the inputs and check the portals hit and the mode/gravity/speed timeline.
  - **Not modelled:** dual (skipped), mirror and solo (ignored), and every trigger except move/toggle/spawn/stop.
  - **Portal placement:** a portal on the ground must be at row 1 (y = 45) to touch a running cube.

  `[VERIFIED 2026-11-22 scripts/m0_sim_probe.py]`
- gd-levelgen's `scripts/gd_save.py` only runs under WSL (`wslpath`). It needs a Windows port before use.
- Reference clones live in `external/` (git-ignored). Pinned commits are in `THIRD_PARTY.md`.
- sonora runs without torch: CLAP is skipped cleanly, and no beat, loudness, section or event field depends on it. Use **deep mode only** for gameplay, because quick mode returns no sections and no events. `[VERIFIED 2026-11-22, 18 runs; see docs/research/sonora.md]`
- sonora's `beats` lag the true onsets by about +18 ms (synthetic track; +17/+23 ms median on real tracks), and `fingerprint.bpm` is rounded to the tempo-lag grid (129.2 reported for 128). Fit tempo from the beat times yourself. `[VERIFIED 2026-11-22 scripts/measure_sonora_timing.py]`
- sonora's `download_models.py` fails on this PC with `SSL: CERTIFICATE_VERIFY_FAILED`. Running it with `truststore` injected (OS trust store, verification still on) works without editing sonora. `[VERIFIED 2026-11-22]`
- **"Simulator passes" is not "a human can play it."** The search has 4.2 ms precision and happily uses frame-perfect tricks; the first M1 test level was unplayable because of that.
  - A generated level counts as **playable (easy)** only if it also passes `gdmaker.boundaries` with `configs/playability_easy.json`: every required tap tolerates ≥ 100 ms, plus the structural limits. `[VERIFIED 2026-11-22 playtest; D-010]`
  - Timing windows are only meaningful for tap modes (cube, ball, robot, spider). In UFO, ship and wave, single presses look optional, so those sections aren't checked yet.
- **Search time limits are wall-clock time.** On a busy PC a search can hit the limit and turn "pass" into "unknown". Keep `time_limit` generous (the validator uses 900 s), don't run validations alongside heavy background jobs, and never treat a timeout as "fail". `[VERIFIED 2026-11-22]`
- **Holding the button makes the cube jump again the moment it lands,** at a physics-timed moment. Any check that coarsens input timing must account for this; the coarse-grid idea failed because of it (RESEARCH §2.11).
- **Flying modes are judged structurally** (tightest gap per section, `gdmaker.metrics.flying_gaps`): per-press timing windows can't judge them.
- **Physics facts measured in the simulator (1× unless stated)** `[VERIFIED 2026-11-22 scripts/m2_obstacle_table.py; matched in-game for the yellow pad]`:
  - a plain yellow pad lands the cube 5.5 blocks after the pad (it clears 2 spikes right after it, not 4);
  - triple spike: 46 ms window; quadruple: impossible at 0.5×/1×;
  - double spike at 0.5×: 75 ms;
  - an orb on the running path (row 1) one block before a 3-block platform: one click, 162 ms.
- **A `.gdlvl` carries only the song ID, never the audio.** The song plays in-game only after `install_song.py` has copied it to `%LOCALAPPDATA%\GeometryDash\<id>.mp3`. `[VERIFIED developer 2026-11-23]`
- **Pass absolute audio paths to sonora.** sonora runs from its own folder; `generate_level.py` resolves the path for you.
- **Every generated level needs its own custom song ID** (one audio file per ID in GD's folder). Use `--song-id` or `relink_song.py`.
- **Generation is slow** (RAIZHELL, 127 s of music: about 17 min). Almost all of that is simulator validation of ship sections, where the search frontier stays at its cap. Run songs one at a time: parallel jobs can hit the wall-clock search limits.
- **Never copy audio into GD's song folder from an agent session.** `scripts/install_song.py` exists for the developer to run, with GD closed.
- **Editor snapping:** the editor puts most objects at the cell centre (y mod 30 = 15), but pads sit 2–3 units above the cell bottom (yellow/pink 2, red 2.5, blue 3), half spikes at 6 and small spikes at 9. The allow-list's `snap_y` holds these values, and `LevelBuilder` applies them. `[VERIFIED 2026-11-22: 250 rated levels]`
- New 2.209 levels have `kA32` (fix gravity bug) and `kA39` (fix radius collision) **on**; an absent key means off. `LevelSettings` defaults follow the absent meaning; `new_level_settings()` follows the new-level default. `[REPORTED 2.209 export sample; confirm with the developer's own export]`
- **gmdkit** (a test-only dependency) must be installed with `--no-deps`: its metadata lists the obsolete `typing` backport.
- yusp48 `2024_300k`: `demon`, `auto`, `two_player`, `verified_coins` and `is_gauntlet` are false for every record. Use `stars == 10` for demon. Metadata `objects` is 0 for most pre-2.1 levels and capped at 65,535, so count after decoding. `[VERIFIED 2026-11-22 docs/research/datasets.md]`
- gd-levelgen's simulator does **not** model dual mode, despite its README (`gdgen/sim/collide.py` `UNSUPPORTED_TYPES`, `gdsim.cpp`). Keep dual portals out of generated levels until that's fixed. `[VERIFIED 2026-11-22 code read]`
- The local `huggingface_hub` has no token, so dataset downloads run anonymously (fine for public repos). Run data scripts with `python -I` so data folders stay off the import path.
- **Real levels follow their songs only weakly at object level.** Pilot on 289 songs: median lift 0.007 (rated) and 0.000 (older levels) against a pre-set bar of 0.10, so no more songs were downloaded. Don't plan on learning fine music sync from level↔song pairs; sync comes from the planner and placement. `[VERIFIED 2026-11-26 RESEARCH §2.16]`
- **Object time is not press time.** In real levels orbs, pads and portals match the music best about 80 ms *before* the player's centre reaches them. Any future alignment measure must allow for that. `[VERIFIED 2026-11-26]`
- **Song downloads are capped by the developer:** the 300-song pilot is finished; more songs need a new explicit OK. Audio is deleted right after analysis, and only beat/onset features are kept (`data/songs/features/`).
- **Dataset v1** has 38,454 levels, of which 12,171 have fully static gameplay; 12,118 of those come from `2024_300k`, which is almost entirely unrated. `[VERIFIED 2026-11-26 data/processed/v1/stats.json]`
- **Bash heredocs can mangle long Python edit scripts** (backslashes, and once a quoting error on a long one). Write such scripts with the Write tool into the scratchpad and run them from there.
- **Real cube gameplay is continuous terrain, not single obstacles on bare ground.** Cutting "isolated obstacles" finds almost nothing new; cut at flat-floor rest spots instead (`gdmaker/data/chunks.py`). `[VERIFIED 2026-11-26 RESEARCH §2.18]`
- **Two thirds of the gameplay objects in real cube stretches are outside the 11 object classes chunks may contain** (outline blocks 506/508/468, ground spikes 61/9). Widening that set is the main lever for a richer library; each new class needs its hitbox checked in-game first. `[VERIFIED 2026-11-26 dev subset]`
- **Developer's level-design rules (2026-11-26, review of RAIZHELL g1; RESEARCH §2.20):**
  - **Dataset fidelity before novelty.** Reproducing real dataset structures is explicitly allowed; only minor modifications (spacing, heights, sequencing, combining compatible structures). No invented shapes by default.
  - **Every object needs a gameplay purpose.** No floating blocks, no scenery, nothing placed to fill space. Test: remove a group of objects; if presses, timing windows and landing do not change, it must go (`patterns.prune`).
  - This replaced the earlier 3-creator rule (`cube.patterns.min_creators` is 1 in the f1 config). Still in force: pieces at most 16 blocks wide, at most 3 per real level and never two in a row; the dataset and the library are never redistributed.
- **Two thirds of the chunks cut from real levels carry objects that do nothing** (2,187 of 3,274; 1,148 no-press chunks were nothing but flat floor with things around it): cutting by columns takes pieces of neighbouring structures along. Always use `library_purpose.json`, not `library.json`, for generation. `[VERIFIED 2026-11-26]`
- **Only rated and popular levels are sources** (developer, 2026-11-26; D-016): at least 1 star and 10,000 downloads. Mine with `--min-stars 1 --min-downloads 10000 --allow-moving`; never go back to the unrated `v1` library for new levels.
- **New levels are judged with band `sm`** (`configs/playability_sm.json`: what Stereo Madness asks, **70 ms per tap** since 2026-11-26), not `easy`. Say "playable (sm)" in reports.
- **Stereo Madness, measured** (`Resources\levels\1.txt`): 77 required cube taps, tightest 71 ms, median 392 ms. Its triple spikes are **26 units apart** (75 ms on flat ground); a triple on the 30-unit grid is 46 ms and outside `sm`. `[VERIFIED 2026-11-26 M5_REDESIGN §16]`
- **The game's own levels** are in `C:\Program Files (x86)\Steam\steamapps\common\Geometry Dash\Resources\levels\<n>.txt` (1 = Stereo Madness, 2 = Back On Track, 3 = Polargeist), in the dataset's format. Read them in place; never copy them into the repo.
- **Never judge a real level with `playability.timing_windows` alone.** The search lands at the very end of platforms and presses for one tick, so jump chains look like 17 ms taps. Use `playability.comfortable` (the validator does). `[VERIFIED 2026-11-26 D-017]`
- **The rule "at most 3 hazards in a row" misfired on spike beds under platforms** (Stereo Madness tripped it). Changed 2026-11-30: with a passing path, `boundaries.check_structure` does not apply the rule at all (a row longer than a plain jump can clear was crossed with help; the timing check judges whether a jump is fair: a grid triple spike is still rejected, for its 46 ms tap). Without a passing path it counts every row, as before. A first fix (count only rows the player comes at from their own floor) still failed real spike pits under platforms (Pixelland c3).
- **Stars and difficulty:** easy 2, normal 3, hard 4-5, harder 6-7, insane 8-9, demon 10 `[VERIFIED 53,183 rated records]`. Level names repeat (the rated set has other levels called Bloodbath, Cataclysm, Nine Circles): **identify levels by ID.** The developer's reference levels with IDs: `docs/research/reference_levels.md`.
- **Section dataset (`scripts/build_sections.py`):** the jump list is measured on the stored layout, with comfortable presses; a split stretch is cut where the player stands; the layout keeps objects from 30 units before the section's start (the platform under the player's feet). A part file is only renamed from `.tmp` when it is complete.
- **An "error" record in a section part is not a verdict on the level.** On 2026-11-26 the PC ran out of memory for a few minutes (commit 60 of 65 GB; the build's four workers hold about 0.3 GB each, the Windows service `WSAIFabricSvc` held 9.9 GB) and 134 levels in a row ended as `MemoryError` or `Windows Error 0xe06d7363`. Finished parts are skipped on a restart, so redo them with `--retry-errors` once the build is not running. `[VERIFIED 2026-11-26 part levels-v2-00001]`
- **Rated data files hold very different numbers of selected levels** (363 in the first, 1,500 in the second): estimate build time per level (about 3.3 s with 4 workers), not per file.
- **A background command with a `timeout` is killed at that time.** Start day-long jobs as a background command without one.
- **Rated levels are almost never fully static** (1.3%). Use the per-object `moved` column and reject pieces, not levels. In the pilot, "moved object" was the largest single reason a piece was dropped (5,807), ahead of object class (3,008) and width (1,670).
- **`build_dataset.py` needs about 4 minutes per rated file** with 5 workers and reads levels on demand; do not load all level strings in memory (16 GB RAM).
- **Text files written by Python on Windows have CRLF line ends;** strip `\r` before feeding names to `xargs` (the first rated download fetched nothing because of it).
- **M5 follows `docs/M5_REDESIGN.md`** (approved 2026-11-26): a learned section generator with fixed decision points. A failed decision point means stop and report; do not start the next step on your own.
- **A simulator search over a whole rated level is close to useless:** it reaches a median of 10% of the level and stops, in 4 of 5 levels, inside something we exclude anyway (slopes, moving objects, rule triggers). Measure and label rated gameplay section by section, each started at its own entry height (`Level.spawn_y`). `[VERIFIED 2026-11-26 M5_REDESIGN §13]`
- **Played one at a time, the simulator handles 84% of eligible rated sections** (`scripts/m5r_step1b.py`, spawn height via `built.spawn_y`); about 31,800 cube sections with at least one required press exist over the rated set, median 2.2 s long. `[VERIFIED 2026-11-26]`
- **M5 representation = rectangles on a 0.5-unit grid** (`gdmaker.data.sections.merge_rectangles`, `sub_level_rect`): touching solids merged, real edges; hazards, pads, orbs and portals keep their object. 90.7% of sections that need presses keep their number (2.5 units: 86%; 5 units: 80%). A rectangle is drawn as one block with scale-x/scale-y keys 128/129. `[VERIFIED 2026-11-26 M5_REDESIGN §15]`
- **Do not draw rated gameplay on a half-block grid.** With a "cell is solid if half covered" rule, thin outline blocks vanish and off-grid blocks shift; only 38-47% of sections keep their required presses, and gameplay gets easier. Keep real edges. `[VERIFIED 2026-11-26 M5_REDESIGN §14]`
- **Only 2,566 of 50,109 rated levels are easy or normal.** Rated data is mostly hard to demon.
- **Longer stretches of one real level may be reused** (developer, 2026-11-26; D-015). Terrain mode replays runs of consecutive pieces; the dataset and library are still never redistributed.
- **Most real runs in our object set are plain:** 84% of pieces are followed by no height change, and 1,420 of 1,655 placeable runs use only one or two distinct pieces. Run choice must favour variety and height changes, or the level is a row of identical spikes (first two terrain attempts). `[VERIFIED 2026-11-26 RESEARCH §2.21]`
- **A background shell command that starts a job with `&` returns at once** and the completion notice comes before the job is done. Run the job directly in the background command, and when waiting on a log, key the wait on text only the new run writes.
- **`FastSimulator.view()` is slow** (copies ~60 fields per call). `gdmaker.playability` reads x/dead/mode straight from the C struct; timing windows got about 9 times faster with identical results. `[VERIFIED 2026-11-26, 22 chunks]`
- **`.jsonl.gz` dataset lines use compact JSON** (`"static_gameplay":true`, no space). A text pre-filter must match that spelling.
- **The Kaggle CLI (2.2.5) is installed and signed in on the dev PC** (`kaggle config view` shows the username; never open the files in `%USERPROFILE%\.kaggle\`). Kaggle work goes through the CLI; the in-app browser is not signed in. `[VERIFIED 2026-11-26]`
- **A new `kaggle kernels push` does not replace a queued run, and at most 2 GPU batch sessions may exist.** Two pushes of run A sat queued for over 11 hours; a third was refused with `Maximum batch GPU session count of 2 reached`. The CLI has no cancel command: the developer cancels queued runs on the kernel's page. To restart a queued run from the CLI, delete its kernel (`python -m kaggle.cli kernels delete <owner>/<slug> -y`; only for a kernel with no output worth keeping) and push the folder under a new slug. `NvidiaTeslaT4` is the only GPU the CLI knows (P100 is retired and runs on T4). Do not push a GPU kernel a second time while the first is queued. Name the GPU with `--accelerator NvidiaTeslaT4`. `[VERIFIED 2026-11-27]`
- **`kaggle/m5r_section_model.py` without a GPU runs a smoke test only** (a few batches, four samples, result labelled `<run>-smoke`). A CPU session starts at once and shows whether the script runs; it says nothing about the model.
  - With `NO_GPU = "cpu"` it makes a reduced real run instead (since run R: the "all" model only, 6 h of training, 24 samples per way of sampling; label `<run>-cpu`). The repository keeps `"smoke"`; only the copy in `runs\kaggle_m5r\kernel_cpu\` (kernel `atomictime/gdmaker-m5r-section-model-cpu`, `enable_gpu` false) is changed, with `sed 's/^NO_GPU = "smoke"$/NO_GPU = "cpu"/'`.
- **`kaggle.exe` can be refused with "Permission denied"** (seen 2026-11-27 after a reboot; it had worked an hour earlier `[ASSUMPTION: Smart App Control]`). `C:\Users\atomi\AppData\Local\Programs\Python\Python312\python.exe -m kaggle.cli <args>` does the same and works. A watch loop built on `kaggle` then never ends, so build watches on the `python -m kaggle.cli` form.
- **`kaggle quota` shows the GPU seconds used and allowed this week.** On 2026-11-27 the allowance was 6 hours (21,600 s), not 30, with the reset on Saturday 00:00 UTC. Check it before planning GPU runs. `[VERIFIED 2026-11-27]`
- **`WSAIFabricSvc` leaks memory** (9.9 GB after six days, 12.1 GB after seven; 0.01 GB after a reboot). When commit runs out, the build loses levels to `MemoryError` and Claude Code crashes. Check with the developer before a long job if the PC has been up for days. `[VERIFIED 2026-11-27]`
- **Don't keep the PC awake with a looping video in Media Player:** on 2026-11-27 it committed 35.8 GB in 10 hours (6 GB of it in RAM) and pushed commit to 49.9 of 59.5 GB during the build. Use `scripts/keep_awake.py`. When commit runs high, list processes by private memory before blaming the build. `[VERIFIED 2026-11-27]`
- **Run A's version of `kaggle/m5r_section_model.py` did not save the trained weights;** since run R it writes `model_<arm>.pt` to the output. Model files stay in `runs\` and are never committed.
- **One endless level was a quarter of the section training data** (759,352 blocks, 11,327 empty sections). Section counts per level vary wildly in rated data; the training file now drops empty layouts and caps each level at 200 sections. Check a new export's `info` for any single source dominating. `[VERIFIED 2026-11-27]`
- **When the PC is short of memory the Kaggle CLI itself fails with `MemoryError`.** A watch loop must match Kaggle's status words exactly (`COMPLETE`, `ERROR`, `CANCEL`), not the word "error". `[VERIFIED 2026-11-27]`
- **`kaggle datasets create -p <relative path with slashes>` fails** on Windows (it builds a temp file name from the path). `cd` into the folder and use `-p .`. `[VERIFIED 2026-11-26]`
- **Anything uploaded to Kaggle stays private, and level-derived data needs the developer's OK first** (given on 2026-11-26 for `chunk_tokens.json`, and on 2026-11-26 for the section training file `section_tokens.json`; nothing else). Use licence `unknown`, never the CLI template's default CC0: the levels are other players' work.
- **Smart App Control also refuses scipy's DLLs on their first load after a while** (2026-11-29: `_upfirdn_apply`, then `_biasedurn`, `_tools`, one per try; `generate_level.py` died in the music step). Importing a few times (`python -I -c "import scipy.signal, scipy.stats, scipy.ndimage, scipy.interpolate"`) until it prints ok fixed it; nothing was reinstalled. `[VERIFIED 2026-11-29]`
- **Copy mode (D-018) uses stretched blocks and ground spikes 9/61 that no in-game test has checked yet.** The validator only accepts them when the generator passes `extra_ids` / `extra_keys` (`CopyGenerator.validate_extra()`); `scripts/validate_level.py` on a copy-mode level needs the same. Until the copy calibration level is played, say "playable (sm) in the simulator, pending calibration".
- **The section dataset only marks a standing exit when it shortened the section** (`cut_at_rest`). Most standing exits are unmarked: `build_copy_index.py` replays the stored presses to find every place the player stands (`rests`). 685 sections die on that replay (presses the comfortable pass dropped as unneeded were needed after all) and are left out. `[VERIFIED 2026-11-29]`
- **The preview renderer now draws scale keys** (32, 128, 129). Older previews of copy-mode levels showed each stretched block as a 1 x 1 square.
- **Stopping a background batch does not stop what it started.** After stopping `run_copy_songs.sh` its bash and both `python.exe` of the running song lived on, and the script went on to the next song. Find them by command line (`Get-CimInstance Win32_Process`, look for `run_copy_songs` and `generate_level.py`) and stop exactly those process IDs; never stop every `python.exe`. `[VERIFIED 2026-11-29]`
- **Do not edit `gdmaker/generate/copy.py` or its config while a song batch runs:** every song is a new process and would pick up the change, so the five levels would not be made by the same code.
- **Copy mode judges tap timing per cube stretch, not on the whole level** (M5_REDESIGN §19): timing windows depend on the path the search finds, and the whole-level path differs from the stretch's. A copy-mode level's `report.json` has `playable_parts` (whole level, every stretch alone, entries standing).
- **Real sections carry much that the player never touches** (42% of rectangles and objects: scenery made of solid blocks, lettering made of spikes). The copy index keeps only what comes within 2.5 blocks of the played path.
- **Ship searches: use a narrow search first.** 1,000 states and the input free every 4 ticks (`validate_quick`, or `find_path(max_frontier=1000, input_period=4)`) passed 20 of 20 real ship sections in about 3 s each; 4,000 states at every tick passed none of them in 10 s. Take only "pass" from the narrow search; anything else goes to the full search. The earlier advice "max_frontier >= 4000" is about not trusting a *fail*. `[VERIFIED 2026-11-30]`
- **A ship portal fixes a 10-block corridor:** bottom = portal y minus 5 blocks, rounded down to a block, never below the ground `[REPORTED gd-levelgen sim/collide.py _corridor]`. Copy mode moves every real ship section so that its own corridor lands on ours (portal on the ground: the 10 blocks above the ground). Starting the simulator in ship mode takes the corridor from the spawn height instead, so a section can only be flown alone from its portal's height.
- **"The level is rated, so the section passes" holds for ship sections (517 of 520 flown pass) but not for cube sections drawn statically (85% of decided ones pass).** Copy mode pastes first and validates every stretch. `[VERIFIED 2026-11-30]`
- **Key 111 on a mode portal is free mode only when its value is 1.** It is often present with 0. `[VERIFIED 2026-11-30: 209 of 3,263 ball portals in 12 dataset parts carry 111 = 1]`
- **The section dataset's own test runs of ball and spider sections mostly started at another height than the portal's** (the height the player left the section before), and the simulator takes the corridor from the start height. For anything that depends on the corridor, fly the section again from the portal's height (`build_mode_index.py`).
- **The mode indexes accept object classes nobody checked in the game** (every hazard of the object table, gravity portals, blue orbs and pads): the developer's call of 2026-11-30 ("use all sections"). The cube index does not. A copy-mode level lists what it uses in `report.json` under `playable_parts.pending_object_classes`; say "playable (sm) in the simulator" and name that list when reporting.
- **A ball or spider turns gravity over with every press,** so `Trace.route()` of a ball stretch has many entries. Copy mode compares routes by modes only (`CopyGenerator.modes_of`) and puts normal-gravity portals after every section that can flip gravity.
- **A fair timing window is not a readable obstacle.** First in-game playtest of copy mode (RAIZHELL c7, 2026-11-30): a pad under hanging spikes that must be jumped over; all six bars had passed, the developer could not get past 6%. `build_copy_index.py` now drops sections where the path jumps over a pad. When the developer reports a place like this, find it in the level file, replay the validator's path there, and turn it into a rule; do not explain it away as difficulty. `[VERIFIED playtests/2026-11-30_copy_mode.md]`
- **Smart App Control blocks a different scipy DLL each time** (2026-11-30: `scipy.spatial` `messagestream`; a background generation died at once and its completion notice looked like a normal finish). Before a generation, import `scipy.signal, scipy.stats, scipy.ndimage, scipy.interpolate, scipy.spatial, librosa` a few times until it prints ok, and read the job's first lines, not only its exit code.
- **Never draw a solid as a block stretched beyond a block.** In the game the developer fell through floors that were one block stretched over dozens of blocks (Werq c7, RAIZHELL c8, 2026-11-30); the simulator calls them solid. `[ASSUMPTION: the game only collides with objects positioned near the player]` Copy mode lays rectangles as grids of ordinary blocks (`copy.rect_objects`), scaling only the leftover strip down. `data.sections.layout_level` still draws one stretched block per rectangle: fine for the simulator, never for a level that goes into the game.
- **An in-game check that is skipped costs more than it saves.** The calibration level had a test for stretched blocks; generated levels were played before it. Ask for the calibration result before handing over a level that uses something new.
- **Copy mode writes two levels since the full copy** (`cube.copy.full_copy`, 2026-11-30): `<name>.gdlvl` holds the source levels' own objects (the one to play), `<name>_rectangles.gdlvl` the rectangle version the simulator validated. `preview.png` and the stretch close-ups show the rectangle version; `scripts/render_game_look.py` shows the exported one. Tap timing and sync are measured on the rectangle version.
- **"No scenery" no longer applies to copied pieces** (developer, 2026-11-30: "just do full copy"): decoration and colours of the source come along. It still applies to anything the generator adds itself.
- **gd-levelgen can draw levels with the game's sprites** (`gdgen/render.py` Renderer) and resolve colour/alpha/toggle triggers at an x (`VisualState`). Set `GD_RESOURCES` to the Windows path of the game's Resources folder (its default is a WSL path); `render_game_look.py` does that.
- **The web tab lives in the sonora repository** (`backend/sonora/gdlevels.py`, `frontend/src/components/gd/GeometryDashTab.tsx`; approved by the developer on 2026-11-30 for exactly that). The two repositories only share a command line, `PROGRESS a/b text` lines and the output folder (ARCHITECTURE "Web tab"). Any other change to sonora still needs a new approval. Nothing is deployed; deploying is the developer's decision.
- **`sonora\frontend` has no `node_modules` on the dev PC.** The tab was checked from a copy of the frontend outside OneDrive (`npm ci` there, `SONORA_API_URL` pointed at a test backend). `npx tsc` inside a folder without packages silently fetches an unrelated package called `tsc`.
- **gd-maker's own scipy is blocked for good by Smart App Control** (since 2026-11-30; importing again no longer helps, nor did reinstalling the pinned version). `gdmaker/music/supplement.py` runs itself under sonora's interpreter when that happens, so generation works; anything else in gd-maker that needs scipy or librosa does not. Local code that only needs numpy is unaffected.
- **Decoration (gdmaker.decorate) may only add objects of type Decoration and colour/pulse triggers,** never touch a playable object beyond a colour key (21) and a layer key (24), and never place anything after the level's last object (the game ends a level at its last object). `decorate()` and `same_play()` enforce all three; keep it that way when adding to the placer.
- **Decoration facts looked up in rated levels (RESEARCH §2.26):** an even scale is key 32 alone, an uneven one keys 128 + 129 without 32; a pulse trigger aimed at a colour channel has no key 52; a hazard's hitbox is smaller than its picture (a ground spike's starts 9 units above the floor). Look new object IDs up the same way (count them in rated levels, look at the sprite) before using them.
- **Dark blocks on a dark background is "no colour"** (developer on decoration d1 in the game, 2026-11-30). Rated levels have bright or vivid blocks (56%), or dark blocks on a vivid background (RESEARCH §2.27). `design.repair_scene` enforces: block/background contrast of at least 3, one of the two vivid, background luminance at most 0.32. Do not loosen it without the developer's verdict; a new look must pass `tests/test_decorate.py::_reads_and_has_colour`.
- **A scene in one hue reads as one colour,** however saturated. Keep blocks and background 25 degrees or more apart in hue (kit `block_turn`).
- **Ask a shape whether it is thin, not a rectangle of it.** `merge_rectangles` cuts irregular blocks into narrow columns; d1 painted those as bright bars (`place.thin_rects` is the fix).
- **The game's editor shows a level's starting colours only** and draws a vertical guide line for every trigger. A screenshot from the editor says nothing about colour changes or pulses; ask for a look in play.
- **Look at a decoration at the game's size, not only as a strip of the whole level:** cut the level to about 19 blocks, move earlier colour triggers to its start and render at scale 2 (what the agent did for d2; not a script in the repo yet).
- **A language model's answer is data.** The decoration brief is parsed, checked and repaired (`design.clean`); the model never names object IDs, keys or positions. Do not widen what it may decide without a check for it.
- **Decoration d1 was rejected in the game; d2 came out all black when the developer played it** (2026-11-30: "is it supposed to be all black instead of red, orange, yellow the other bright colors"). The cause is not known; `playtests/2026-11-30_decoration.md` lists what to test first. Say "decorated (d2): black in the game, not usable yet". `configs/decoration_d1.json` stays as the record of d1; nothing loads it.
- **A picture from the renderer does not show what the game shows in play.** `look_d2.png` had vivid colours and the game was black. gd-levelgen's renderer agreed with the game's editor on d1's starting colours; nothing we write into colour or pulse triggers has been confirmed in play. Never report a look as working from a picture alone.
- **The site's priority is the copied decoration** (developer, 2026-11-30: "carry on building the site, prioritising the 'copied decorations' option over the bare and bare with new decorations options. We can modify the latter later"). Do not start on the designed decoration's fault unless the developer comes back to it.
- **A copy-mode `report.json` has `credits`** (pieces in song order and source levels with name, ID, stars; `gdmaker/generate/credits.py`) **and `look`** (`look.png`, drawn for a full copy and for a decorated level). Level names come from the raw dataset records (`SourceLevels.info`); the dataset has no creator names, only `player_id`. `[VERIFIED 2026-11-30 raw record fields of both subsets]`
- **sonora keeps every level job in `<data_dir>/gd_levels/<job>/job.json`** and lists an analysis's jobs again after a reload or restart; a job that was running when the server stopped shows as failed. Job folders made before 2026-11-30 have no `job.json` and are not listed.
- **sonora's own scipy can be refused by Smart App Control too** (2026-11-30: uvicorn died at import on `scipy.optimize._moduleTNC`). Importing once more with sonora's interpreter (`backend\.venv\Scripts\python.exe -c "import scipy.signal, scipy.optimize, librosa, sonora.main"`) and starting the server again worked.
- **The trajectory generator (D-022) lives beside copy mode, never inside it.** Work on the branch `trajectory`; do not edit `copy.py`, its configs or indexes, `plan.py` or `baseline.py` for it (wrap them instead). The tag `copy-c1` is the last commit before the venture.
- **A cube walking off a terrace crosses a 2-block pit one row lower, and a 2- or 3-block pit two rows lower, by falling, with no press** (calibration at 1x, 2026-12-15). A drop over a pit is only a press when the pit is wider; `trajectory.calibrate` rejects any motif that survives without a press, so never add one on the strength of its shape. `[VERIFIED 2026-12-15 gdmaker.generate.trajectory.calibrate]`
- **A pad that a plain jump could replace is a pad the path will jump over** (Werq s1, 2026-12-15: a yellow pad before a 2-block pit with a 1-row rise; the validator jumped over it and the next press became an off-beat 54 ms window). `trajectory.calibrate` keeps a pad motif only if no single press crosses its pit with the pad taken away. An orb alone above a pit is never touched by the press that clears it: orbs only come in jump-to-orb pairs. `[VERIFIED 2026-12-15]`
- **`sync.measure` (bar T2, D-012) times taps on the search's raw path, not the comfortable one.** In a chain, the
  second press's window then depends on where the search pressed the first time (up to ~190 ms off the hit), so a
  tap can be "off the beat" on a level that a player pressing every hit clears (Pixelland s1, 2026-12-15). Before
  calling a trajectory level off-beat, look at `traj_eval.py`'s on-hit replay, which is bar T2 for the trajectory
  generator since D-023 (developer, 2026-12-15); other generators keep `sync.measure`. `[VERIFIED 2026-12-15]`
- **Jump-to-orb pairs fit a half-beat, never a beat, and only over pits no single press crosses** (slice 1b,
  2026-12-15): a jump is over after ~0.43 s at 1x, and the validator's search skips an orb it can jump past (it then
  judges a frame-perfect jump). `calibrate.plain_jump_crosses` is the check; pads follow the same rule. `[VERIFIED 2026-12-15]`
- **`traj_eval.py` counted pads as presses until 2026-12-15,** and its old `chains` field is chained presses, not
  chains. Slice 1's numbers in `runs/traj_eval/s1.json` still carry the old count (90 "presses" = 89 presses + 1 pad).
- **Calibration rejects windows under 70 ms** (`calibrate.MIN_WINDOW_MS`, slice 1b); before that a 25-42 ms case
  calibrated "ok" and only the composer's 100 ms floor kept it out.
- **A section's geometry is not its path.** Rated sections carry scenery far from the player; compare heights,
  ceilings and landings along the replayed path (`gdmaker.data.steps`), never over all of a section's rectangles. A
  first comparison of "height span" made that mistake and was withdrawn (CREATIVE_PLAN §2). `[VERIFIED 2026-12-15]`
- **The simulator says which orbs and pads a press used:** `FastSimulator.view(state)["activated"]` holds the indexes
  into `built.objects` of activated orbs and pads (`touched_rings` only means the player is inside a ring).
  `[VERIFIED 2026-12-15 gdmaker/data/steps.py]`
- **27% of played rated cube sections die when their stored comfortable presses are replayed** (8,147 of 29,508
  normal-size sections, all speeds), and 35% of played cube sections start mini or upside down. Mining from the
  section dataset sees the rest only. `[VERIFIED 2026-12-15 scripts/mine_blueprints.py]`
- **A stretch that passes alone can fail inside the whole level** (RAIZHELL a1, 2026-12-15): the whole-level search
  reaches a stretch on a different path (a press 260 ms early, then a press held into an orb) and the next press had
  33 ms. The trajectory generator validates the whole level itself since phase A (`repair.whole_level_rounds`) and
  leaves out orb pairs one held press clears. `[VERIFIED 2026-12-15]`
- **On the clean grid a hit is not the centre of its window** (phase A, `trajectory.grid`): it is at least
  `margin_ms` (25 ms) inside both edges; on Pixelland a1 the closest is 28 ms. `sync.measure` then reports ~27 ms
  median offsets on a level whose on-hit replay passes; read `traj_eval.py`, not that line.
- **`traj_eval.py` counts cells with two objects and blocks off the grid** (`A_overlapping_cells`,
  `A_blocks_off_grid`, bar `A_clean_grid`) only inside the stretches the trajectory composer built (2 blocks past a
  cube portal to 5 blocks before a ship's entry); the ship corridors are the baseline's and were never on the grid.
- **Design first (D-025, developer 2026-12-15):** gameplay design and creativity decide; beats are a reference point.
  Do not judge the design generator by on-hit sync or window margins; band `sm` still decides fairness. Look at the
  level next to Stereo Madness (`runs/design/sample_*`) before reporting numbers.
- **A design phrase is checked from the last column of the phrase before it, standing on its entry row**
  (`design.cube._check_phrase`); a check started at the previous phrase's start failed phrases whose presses were fine,
  because the simulator's path through the earlier phrase differed. `[VERIFIED 2026-12-15]`
- **Tune the step builder on one sample, judge it on another** (L1, 2026-12-15): the fixes were tried on seed
  20261215 and the bar was measured on seed 7, which no fix saw. Keep that split when changing `steplang.py`; report
  the held-out number.
- **A press only exists because something kills the player without it.** The step builder learned this the hard
  way: rebuilt sections without the threat (replay without the press, see where the player dies: `steplang.threats`)
  or with spikes on the ground under a gap 20 blocks up needed no press at all. A generated phrase has the same need.
- **What lies far from the player's path still shapes play.** Cutting a rated section to ±5 blocks around its path,
  with exact geometry, changed how 18% of sections play (L1-grid diagnostic, 2026-12-15): roofs and walls out of
  reach close other routes, and without them the search skips orbs and presses. Any representation that crops to the
  path must be tested for this.
- **Read player fields through `playability._Engine.view(state)`, never `eng.s.view(...)`:** only the C++ engine
  has `view()`; without the DLL `_Engine` falls back to the Python simulator and `eng.s.view` raises
  `AttributeError` (found by review, TASK-002). `steplang.ENGINE` picks the engine for the step builder; tests set
  `"python"` to cover the fallback.
- **Ship sections in the section dataset were never simulated** (`sim` is empty for all 61,987 ship sections of the six rated parts 31-36 counted on 2026-12-15):
  fly them yourself from their portal's height (`learned_l1_grid.fly`, `build_mode_index.py`).
- **Ship sections are framed with blocks 2 units thick;** a grid that keeps thin pieces one cell thick makes their
  near-path solid area several times larger (canonical s7 check). Compare added area with that in mind.
- **The two-stage s7 model's weight names are a contract:** `kaggle/train_pathgrid_v1.STAGE*_WEIGHT_SPEC` and
  `gdmaker/learned/infer_v2.stage*_spec` must stay equal (`tests/test_pathgrid_pipeline.py`); change both or neither.
  Before using trained weights, run `infer_v2.check_parity(<output folder>)` on the trainer's `parity.npz`.
- **The section dataset's level `band` can be "auto",** which the s7 schema leaves out (24 of 200 smoke levels).
- **The section search is deterministic:** searching the same section again gave the same presses, orbs and pads in
  300 of 300 sections. A difference after redrawing is the redrawing, not noise.
- **A jump pressed while still in the air waits for the landing and leaves from there** (`steplang._takeoff`): find
  a jump's take-off after the player has stood, not at the press x. Pads throw the player as they touch them, before
  the player's centre reaches the pad.
- **RAIZHELL's audio moved** to `C:\Users\atomi\Downloads\Music\Songs\` (2026-12-15); `run_copy_songs.sh` still names the old place, `run_traj_songs.sh` the new one (override with `RAIZHELL=...`).
- **A cube jump at 1x (one-tick press, flat ground):** apex 63.8 units above the floor after 51 ticks, lands 133.7 units (103 ticks, 0.43 s) after the press. `[VERIFIED 2026-12-15 simulator replay]`
- sonora wall time is 21–69 s per song, mostly process start-up (the 228 MB ffmpeg build takes ~7 s to start, Python imports ~12 s). `[VERIFIED 2026-11-22]`
- **A page in the hidden browser pane stands still** (sonora's analysis page stayed on "Loading analysis…" for a minute while every request had answered). Taking a screenshot wakes it. Do not read that as a fault of the site. `[VERIFIED 2026-11-30]`
- **Test levels made through the tab on 2026-11-30** (RAIZHELL, first 30 s, hard, copied): `artifacts\generated\web_raizhell_30s_copied_1\` and `..._2\`, song ID 1600001. Nobody has played them.
- **The project's history is written up in the sonora repository** (developer's request, 2026-12-01): `..\sonora\docs\GD_LEVEL_GENERATOR_TIMELINE.md` (long: day by day, every decision, every failed attempt) and the site's Build notes (`frontend/src/lib/notes/gd-levels.ts`, shown at `/notes`; pictures in `frontend/public/notes/gd-levels/`). Both copy their numbers and quotes from this repo's docs: correct a number here first, then there. Neither may carry account names, e-mail addresses or user-folder paths, no screenshot may show the developer's own library, and **neither quotes the developer** (their request, 2026-12-01; the quotations in the first version were taken out): tell a verdict in our own words.
- **Pushing sonora's `main` redeploys the public site** (Vercel is connected to the GitHub repository, which is private; the site is public). The public analysis engine is a separate instance on this PC that only runs while the developer's start script runs; a push does not touch it.
- **git has no user identity configured on the dev PC.** A commit fails with "Author identity unknown". sonora's earlier local commits use the GitHub noreply identity of the account; pass that with `git -c user.name=... -c user.email=...` rather than changing the configuration.
- **gd-maker has a private GitHub repository since 2026-12-01** (`origin`, branch `master`; created at the developer's request). It must stay private: the docs name the developer's accounts and folders, and the hard rules on datasets, levels and audio apply to every push. Push only when the developer asks. sonora's repository does not contain gd-maker, only the tab that starts it.
- **`README.md`, `HANDOVER.md` and `LICENSE` exist since 2026-12-01** (developer's request; sonora got its own `HANDOVER.md` and `LICENSE` the same day, also all rights reserved). `README.md` is the short introduction and setup: keep its state table and setup steps in step with `HANDOVER.md` and the `setup` commands here. `HANDOVER.md` is a snapshot (state, what is proven, what to do first, what a fresh clone lacks): update its date and sections 5 and 6 when a playtest result or a milestone changes them. `LICENSE` is "all rights reserved" (the agent's choice for a private repository, not yet confirmed by the developer); the vendored gd-levelgen files keep their MIT licence. Changing to an open licence is the developer's decision and would not cover the dataset, copied level sections or songs.
- **2026-12-18: another agent (Astra) worked on this repo for a session;** its record is `docs/ASTRA_RUN.md`, read it before touching the design generator's Flow path or the s7 runs. Its trained weights and Kaggle run folders are in `runs\astra\` (not in git).
- **The developer approved the private Kaggle upload of `data\learned\s7_v1`, CPU checks and at most two free GPU-hours on 2026-12-18** `[REPORTED docs/ASTRA_RUN.md; given in Astra's session]`. That approval is used up: a new upload (e.g. a larger export) or more GPU time needs a new OK in chat. On the account `[VERIFIED 2026-12-18]`: dataset `atomictime/gdmaker-s7-v1` private, licence unknown; kernels `astra-pathgrid-cpu`, `-pilot`, `-pin16` private and COMPLETE; weekly GPU allowance now 30 h (0.33 h used).
- **The s7 models do not draw levels yet.** Pilot and pin16 pass parity but recover 3% and 14% (typed F1) of masked objects on validation; in `--s7-model` runs the samples only steer pace and height of the first phrase of a stretch. Do not describe a Flow or Hybrid level as "model-generated".
- **A run that was started before an edit is not a test of the edit, even when it ends after it.** Astra's Werq Flow run loaded `generate_level.py` at its start and imported the edited `flow.py` six minutes later; its "Flow edits failed" was the old loop. Check a result's start time against the files' times, and rerun.
- **Flow's pads fire on their beats (4-6 ms early); its orbs need a jump first.** `orb_up` is an orb one row up before a 3-block platform: nobody reaches the platform from a run. On the beat the orb works only if the jump before it is tapped about 110-190 ms earlier (Werq); a jump that peaks at the orb carries the player over it and the press does nothing. `flow.beat_replay` tests the orb on its beat and may move that jump; `flow.activations` says what a replay really used.
- **`scripts/generate_level.py` has no default config with `--flow`** (it takes `generate_design_d1.json`); without `--flow` it is still `generate_easy.json`.
- **`export_pathgrid_data.py` refuses an output folder that already holds shards.** New options: `--bands`, `--smooth-intensity`, `--reserve-test` (for a model trained from scratch only). An export of other bands overlaps v1's levels: never join it with v1.
- **`werq.mp3` is installed as song 1600002 and Pixelland as 1600005** `[VERIFIED 2026-12-18 SHA-256 of the files in GD's folder against re-encodes]`. `artifacts\generated\werq_flow_s0\` is the invalid run; `werq_flow_r2\` is the one to play.
- **Sample the s7 path model with `top_p` 1.0.** A cut at 0.95 removes the rare press start: 82% of cube paths come out without a press, against 21% without the cut and 12-24% in the training sections `[VERIFIED 2026-12-18 TASK-006]`. Since TASK-007 1.0 is the default of `infer_v2.Stage1.sample` and `assemble_v2.generate` (so also of the `--s7-model` cues of a Flow run); do not put a cut back.
- **An s7 pass rate means nothing without the active rate.** 93% of the pilot's free-generation candidates pass, 10% of its cube candidates pass with a required press. Report `active_pass_rate` and `empty_flat_rate` from `scripts/s7_sample_eval.py`, and look at the sheets. For ship sections even "active" says little (a row of spikes on the ground under the ship counts).
- **What the first s7 checkpoints draw (LEARNED_DESIGN_PLAN §12):** no floors, platforms or ship corridors (solid cells a second are a fifth of real sections' or less); hazards as heaps (pin16: nine times the pilot's); orbs, pads and portals unrelated to the path. They must not draw level geometry. (The missing amount and the heaps were sampling faults, fixed in TASK-007's decoder; the missing design was not: see below.)
- **The s7 grid has two decoders** (`infer_v2.Stage2.decode_chunk(mode=...)`, TASK-007): `"v2"` is the default everywhere (`decode_section`, `assemble_v2.generate`, so also `--s7-model` Flow cues); `"legacy"` reproduces TASK-006 exactly. Load weights with `infer_v2.load_models(folder)`: a `Stage2` built by hand has no training facts and v2 then leaves the pin loss weight in the logits (four or sixteen times too many pins).
- **Do not anneal or lower the sampling temperature of a sparse grid, and do not reveal the most confident cells first.** Both starve the rare class: a model that says "solid: 0.2" in every cell ends with 5% solid cells either way. v2's defaults (`patch` 1, temperatures 1.0, `pin_temp` 1.0) were measured against the real sections; `pin_temp` 0.7 removes six of seven hazards. `[VERIFIED 2026-12-18 LEARNED_DESIGN_PLAN §13]`
- **`pins="after"` (terrain first, then pins) only works on weights trained with the "terrain" and "pins" masks** (`CFG["s2_mask_modes"]`, recorded in `model_config.json` `training`). On the pilot and pin16 it floods the grid; `"auto"` picks the right one.
- **A loss weight or focal loss on the pins must be taken out again when sampling** (`pin_prior`, read from the checkpoint by default). pin16's spike heaps were its weight of 16, not its design. `[VERIFIED 2026-12-18]`
- **Decode v2 gives the first checkpoints the right amount of terrain, not its shape:** ragged lumps in the air, no floor, platform run or corridor; hazards ignore the terrain. The rule "they must not draw level geometry" stands. For ship sections report `ship_framed_rate` (solid above and below the path); `ship_corridor_rate` is met by lumps (pilot 94%, real sections 72%).
- **`scripts/s7_sample_eval.py` writes to `.agent-workflow\deliverables\TASK-007\` by default and uses decode v2;** give `--tag` so an arm does not overwrite another. TASK-006's files are in their own folder and are not touched.
- **The PC's load shows in `pathgrid_cpu_bench.py`, and it changes within minutes:** a forward pass took 0.17 s, 0.47 s and 0.58 s in three runs of one evening (2026-12-18, game running, memory sometimes full), a v2 chunk 1.9 s to 6.0 s. Say what was running (`--note`) and read `chunk_in_forward_passes_of_its_round` (old decoder 9.6, v2 11.7, v2 with pins afterwards 14.3).
- **The s7 export's speed depends on the levels and the PC:** v2 (16,557 levels, 4 workers, the game running) took 3 h 41 min, about 2 s a level at first and under 1 s later; an early estimate of nine hours was wrong. It writes its summary only at the very end and cannot be resumed (a folder with shards is refused). Do not lower its priority: BelowNormal cost a third of its speed and the game kept its core anyway. `[VERIFIED 2026-12-19]`
- **`export_summary.json`'s own checks are not proof:** `oov_examples_written` is a constant 0 and `leaked_fields` only compares key names. Run `scripts/pathgrid_export_check.py` on an export before asking for an upload. `[VERIFIED 2026-12-18 code read]`
- **`data\learned\s7_v2` contains v1's levels** (same creator split, so v1's val creators are val creators in v2). Never join the two. It has 19,113 examples, not the 25,000-30,000 first expected: the rated set has only 603 easy and 1,954 normal levels, all of them used. It packs to 725 MB in the trainer's memory. `[VERIFIED 2026-12-19]`
- **The kernel folders in `runs\kaggle_pathgrid_v2\` hold a copy of the trainer.** After any edit of `kaggle\train_pathgrid_v1.py`, copy it there again before a push (the manifest in `.agent-workflow\deliverables\TASK-009\` has the SHA-256 they were staged with; the trainer changed again in TASK-009).
- **`scripts/generate_level.py` exits with 0 for a playable design-first level** (placement `design`, which `--flow` needs) since 2026-12-18, whatever the strict sync line says; copy, trajectory, terrain and pattern runs still need the strict sync for 0, and an unplayable level is always 1 (`exit_code()` in the script, tested in `tests/test_flow.py`).
- **`--s7-direct` draws the whole level with the s7 model** (`gdmaker/learned/song_v2.py`, TASK-009; LEARNED_DESIGN_PLAN §15); `--s7-model` is still only cues for a Flow run. With the pilot weights the result is a pipeline proof: the first 30 s of Pixelland pass band sm in the simulator from 8 of 8 sections and look like lumps in the air with a few spikes (`artifacts\generated\pixelland_s7_direct_pilot_smoke\`). Do not hand such a level over as something to play; say "playable (sm) in the simulator", name `pending_object_classes`, and read `fallback_bridges`, the three `candidate_*_rate` and the picture first. `[VERIFIED 2026-12-19]`
- **`--s7-band` is not a playability band.** It is the difficulty class the model is conditioned on (easy to demon); the level is judged with the config's `band` (`sm`). There is no `configs\playability_hard.json`.
- **A candidate that passes the simulator can ask for an 8 ms tap** (5 of 22 passing pilot candidates were under 70 ms). The stitcher only chooses candidates that keep the band's limits for one stretch (`check_piece(limits=...)`, `fair` in the log); do not go back to choosing by "passes".
- **Band sm counts every portal of a stack (`portals_per_s` at most 1.17) and allows 10 mode changes.** A join that lands every ship section as a cube fails both; ship sections of one plan segment are joined as a ship lying on the corridor's floor, and an exit stack is as few portals as cover the height (cube portals: 4 over the 10-block corridor). `[VERIFIED 2026-12-19]`
- **A ship lying on the floor of its corridor has its centre at y = 15, like a standing cube; "on ground" is also true for a ship pressed against the ceiling** (y = 261.7), so test the height too. A level started in ship mode at ground height has the same corridor (0 to 300) as a ship portal on the ground at y = 45. `[VERIFIED 2026-12-19 simulator]`
- **The C++ search always starts at the level's start state** (`FastSimulator.find_path` takes no state). To search from a later moment, build the piece as its own level entered in a known rest state (what `song_v2.check_piece` does), then replay the joined inputs on the real level.
- **Scale keys are written with six decimals** (`128` = 0.166667 for a 5-unit strip): a tiled rectangle is right to about a thousandth of a unit, not exactly.
- **A model candidate can be empty after cutting to its stretch** (everything it drew lay in the lead-in or across a seam). It still "passes"; `sections_with_model_content` counts the sections that hold something, and a level without any is never called playable.
- **The first v2 run of the s7 model is done (TASK-010, 2026-12-19; LEARNED_DESIGN_PLAN §16).** Weights: `runs\s7_v2\trained\` (parity passes; not in git); the pilot `runs\astra\trained` is "v1". On the account: dataset `atomictime/gdmaker-s7-v2` and kernels `atomictime/gdmaker-pathgrid-v2-smoke`, `-v2-t4`, all private. The developer's OK of 2026-12-19 (that upload, at most two GPU-hours) is used: 0.67 GPU-hours spent; another upload or run needs a new OK in chat.
- **v2 is not a level-design improvement over the pilot.** Same pass rate on the same seeds (69.8%); its paths are better (2.7% of cube paths without a press), its grid draws half of the pilot's terrain and frames no ship section, and more of its cube passes need a tap under 70 ms. The rule stands: the s7 models must not draw the geometry of a level meant to be played. Compare weights only with the same seed, conditions, decoder and candidate count (`s7_sample_eval.py --checkpoint <name>=<folder>`), and look at the sheets.
- **Both training stages of the v2 run stopped on patience, long before their time budgets** (stage 1 after 6 minutes, stage 2 after 34; best stage-2 epoch 10 of 23). Stage 2's auxiliary loss rises from then on while the solid and pin losses still fall. A longer budget changes nothing; read `metrics.json` before asking for more GPU time.
- **A whole-level repair must lay flat every section a round flags.** Fixing one a round left five tap windows after two rounds on a 57-section level (`pixelland_s7_direct_v1_repair1`, kept as the record). `song_v2.py` does that since TASK-010 and `configs\generate_s7_direct.json` allows 4 rounds; every flat section carries the round and the reason in `summary.json` `repairs`.
- **Report a `--s7-direct` level's flat sections as a share of song time too** (`scripts\s7_direct_eval.py`: `flat_share_of_song_time`), and its taps against chance (`share_with_a_beat_in_the_window` next to `share_expected_by_chance`): a quarter of the taps of an unsynced level have a beat in their window anyway.
- **A full-length `--s7-direct` level takes 45 to 85 minutes** on this PC with the game running (47 to 115 s a section with 4 candidates); the same song and code differed by 40% between two runs. Run them one after another and nothing heavy beside them.
- **`np.exp` overflow warnings from `infer_v2.py` (SiLU) appear with the v2 weights.** The value is right (the limit is 0) and parity passes; do not silence them by clipping without re-running `check_parity`.
- **The developer has `artifacts\generated\pixelland_s7_direct_v1\pixelland_s7_v1.gdlvl` to try in the game** (2026-12-19; told what to expect). When a result comes, log it in `playtests\`; its 46 object classes never checked in the game are in LEARNED_DESIGN_PLAN §16.
- **How far the model's levels are from designed ones, in three numbers** (`scripts\s7_benchmarks.py`, 2026-12-19): solid area in pieces of four blocks or more 41-46% against 73-74% (Hybrid, Flow); top surfaces in runs of three blocks or more 2-16% against 79-84%; cube standing time on blocks 6-18% against 44-53%. Use these, not the pass rate, to say whether new weights draw more like a level.
- **In an `s7_eval_candidates_*.json` row, `seconds` is the section's length, not a run time.** An arm's wall time is in the summary (`checkpoints.<name>.seconds`); the pilot and v2 arms of TASK-010 took 6 to 8 s a candidate, model and simulator together.
- **`scripts\astra_validate.py` compares a checkpoint's config with the data's without the checkpoint's `training` record** (since TASK-010; it refused the v2 weights before). On 64 validation sections of `s7_v2`: typed F1 0.032 (pilot), 0.153 (pin16), 0.110 (v2).
- **14 of the 18 sections that the whole-level check laid flat in the four TASK-010 levels had a second fair candidate.** Trying the next-best one before laying a section flat is not built (`song_v2.py`); it is the cheapest way to lower the flat share.
- **A tap check on every press fails every level we have, the liked one included** (`scripts\s7_tap_windows.py`, 2026-12-19): taps with a window under 70 ms are 22-24% of the required cube presses in Hybrid, Flow and Pulse and 27-46% in the s7 model's levels (20-21% against 24-35% on the own obstacle alone). Six of the eight levels do replay with every cube press as a 4-tick tap; the two s7 v2 levels die at their one hold-only press. Do not turn it into a yes/no gate; compare the share, and set a threshold only on levels someone has played.
- **A short-tap window is one of two kinds: say which.** `own_obstacle_ms` is the obstacle alone; `tap_ms` is the sequence window with the next saved press fixed (Pixelland s7 v1 press 0: 320.8 ms against 4.2 ms). A press held from a cube into a ship portal is a flying input: `s7_tap_windows.py` leaves it as saved and lists it under `mode_crossing_presses`.
- **`comfortable` reporting no window under 70 ms does not mean a player who taps has 70 ms.** It widens a window by pressing earlier and holding (median 45-51 ticks earlier, 34.5-42 held, on the presses where it and the tap disagree and it holds longer; `how_comfortable_presses_where_it_holds_longer`); 24 to 50 presses a level are wide for it and under 70 ms for a 4-tick tap. Keep `sim_playable`, `passes_playtest_checks` and `actual_player_feedback` as three separate statements in any report.
- **v2's thin ship terrain is not the pin order; the v2 paths and the v2 grid weights both have a part** (`scripts\s7_ship_matrix.py`, same 48 v2 paths): 64-65 solid cells a second with pins joint or after, framed rate 0; the pilot 156-159 on those paths as trained, and 278 on its own paths in TASK-010 (a separate run: do not turn the two steps into shares). Pilot against v2 grid weights still mixes training data, mask modes and saved epoch. The pilot with pins "after" floods (727 a second, 17% pass) and is only a control. The pass rate (85-88%) does not show any of it.
- **A decode arm must prove which pin order it ran.** `pins: auto` resolves from the weights' training record (`two_phase`); `s7_ship_matrix.py` counts pin passes a chunk (8 = joint, 3 = after) and raises on a mismatch. Do the same in any new comparison of decoder settings.
- **The stage-2 loss curve cannot say why a model draws little.** v2 was saved at epoch 10 of 23; solid plus pin loss was 3% lower at epoch 16 and no later checkpoint was kept. Save more than the best-by-sum checkpoint in the next run if the epoch choice is to be tested.
- **The readability ranker (TASK-012) is frozen and used by nothing.** Never retrain it or edit `gdmaker/learned/readability.py` while its weights are in use: `load_frozen` refuses changed feature code. Its labels are synthetic proxies, so its 97-98% is agreement with the damage script, not with players. `[VERIFIED 2026-12-20]`
- **The readability ranker alone lets flat filler beat drawn cube sections** (18-67% of comparisons in the four s7 levels). Put the simulator, band and `is_active` checks in front of any readability score.
- **Ship sections of s7 v2 leave a selector almost nothing to choose from:** 0 to 2 of 8 candidates are active (framed on both sides). "No difference between selectors" on ships means untested.
- **`spawn_y` is a world height (level y + 90); rectangles, objects and traces are level units.** Never guess the frame of a trace from `spawn_y`: 105 is an ordinary ship height in level units.
- **Long jobs die when the PC runs out of commit memory** (0.4 GB left on 2026-12-20; Claude Code also stops background commands then). Cut a job into saved steps and check the free commit memory before each.
