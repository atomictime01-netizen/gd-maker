# ROADMAP — plan and status

Milestones are sequential gates (from `MASTER_PROMPT.md` §6). Don't start a milestone until the previous one passes, or until the developer accepts a documented shortfall.

**Current milestone: M3 — Music integration and rule-based baseline** (not started; M2 passed 2026-11-22).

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
| M3 Music integration & rule-based baseline | Not started | — |
| M4 Training data pipeline | Not started | — |
| M5 Learned gameplay generator | Not started | — |
| M6 Conditioning & controls | Not started | — |
| M7 Backend service | Blocked until M3 passes (ideally M6) | — |
| M8 Frontend | Blocked until M3 passes (ideally M6) | — |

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
  - [ ] For 5 varied songs, the CLI produces levels the validator passes.
  - [ ] Required inputs line up with beats/accents within a stated tolerance.
  - [ ] The developer plays ≥ 2 in-game and agrees they feel synced and playable.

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

## Next three tasks (M3)

1. **sonora adapter** (`gdmaker/music/`):
   - read deep `result.json` and check its schema;
   - add the supplementary fine-onset/downbeat step (D-004);
   - produce a `MusicTimeline`;
   - test it on the fixtures and on the RAIZHELL track.
2. **Planner and rule-based generator:**
   - sections → mode/speed;
   - beats/accents → obstacle slots;
   - fill the slots with obstacle-table templates inside the easy limits;
   - validator in the loop (repair or reject).
3. **`generate` CLI** (audio → analysis → level → validation → `.gdlvl` + preview, with the song linked in-game per D-008), then 5 songs and an in-game playtest of at least 2.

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
| R11 | GD audio start differs from FFmpeg's decode (MP3 encoder delay), breaking the ±20 ms sync | Medium | Medium | Click-track test level at M3 | Open |
| R4 | The learned model produces sparse or safe levels (as gd-levelgen's did) | High | Medium | Rule-based baseline first; plan-driven conditioning; metric-targeted decoding | Open |
| R5 | No paired music–level data | Certain | Medium | M4 decision: music through the plan layer, rhythm proxies from levels | Open |
| R6 | The user's song cannot play in-game without overwriting a song file or using a mod | Medium | Low | Research options; don't block gameplay work on it | Open |
| R7 | Dataset licence unclear | Certain | Medium | Research/training use only; never redistribute | Open |
| R8 | sonora's time resolution is too coarse for gameplay | Confirmed | Medium | Supplementary onset/downbeat step (D-004); measured 98% of beats within ±20 ms on the synthetic track | Mitigated (verify on real music at M3) |

## Playtest log

| Date | Game version | Level (hash/ID) | Result | Notes |
|---|---|---|---|---|
| 2026-11-22 | Steam 2.209x | M2 validator set VT1–VT8 | **8/8 agree on possible vs impossible**; 6/8 on difficulty band | Ship easy limit lowered to 2.0 blocks. [playtests/2026-11-22_m2_validator_set.md](../playtests/2026-11-22_m2_validator_set.md) |
| 2026-11-22 | Steam 2.209x (exact build not reported) | `gdmaker_m1_test.gdlvl` v2 (`ee539f32f514`) | **Import OK. Completed in about 10 attempts, nothing unfair** | Wave was new to the developer (most deaths there). 14 objects marked playtest-ok. [playtests/2026-11-22_m1_test_v2.md](../playtests/2026-11-22_m1_test_v2.md) |
| 2026-11-22 | Steam 2.209x (exact build not reported) | `gdmaker_m1_test.gdlvl` v1 | **Import OK. Not completable**: section A (cube 1x) felt impossible | The simulator's path needed 12 ms and 21 ms timing windows. Details: [playtests/2026-11-22_m1_test.md](../playtests/2026-11-22_m1_test.md) |
