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
test:       .venv\Scripts\python.exe -m pytest              # fast suite (~2 s)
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
build-data: .venv\Scripts\python.exe -I scripts\build_dataset.py --name v1 --workers 4 --dev-size 300   # both level sets -> data\processed\v1\ (~2 h 40 min for 11 shards)
song-pilot: .venv\Scripts\python.exe -I scripts\m4_song_pilot.py select|urls|fetch|align      # 300-song pilot (done 2026-11-26); urls + fetch touch RobTop's server and Newgrounds: ASK FIRST
            .venv\Scripts\python.exe -I scripts\m4_song_pilot.py align --dataset v1 --all-levels   # re-test alignment on stored features, no downloads (~8 min)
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
- sonora wall time is 21–69 s per song, mostly process start-up (the 228 MB ffmpeg build takes ~7 s to start, Python imports ~12 s). `[VERIFIED 2026-11-22]`
