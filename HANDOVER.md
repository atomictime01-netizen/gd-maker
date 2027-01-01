# HANDOVER — gd-maker

**2026-12-18 update** [VERIFIED git log] TASK-005 steps 1–3 are committed in `eac411f`.
The developer approved private Kaggle testing and training on 18 December. The CPU smoke run passed local
parity. Both GPU experiments completed. The Pixelland hybrid passed whole-song simulation and exported
replay, with strict sync still failing. See [the Astra run record](docs/ASTRA_RUN.md) for current status.

**Later the same day** [VERIFIED 2026-12-18]: Astra's session ended mid-run. Its Werq result was invalid (code edited
during the run); the rerun `artifacts/generated/werq_flow_r2/` is playable (sm) in the simulator. The developer liked
Pixelland Hybrid in the game; Flow, Pulse and Werq Flow are unplayed (checklist: `docs/ROADMAP.md`, "Flow levels").
The trained s7 models pass parity but place almost no objects correctly (typed F1 3% and 14%); drawing sections
on their own they give spike heaps on bare ground, and their default sampler leaves 82% of cube paths without a
press (`docs/LEARNED_DESIGN_PLAN.md` §12, "Free generation"). A larger export
and any further Kaggle use need the developer's new OK. **None of this is committed:** the tree holds 40 changed or
new files on top of `eac411f`. The workflow with Gemini is at TASK-009 (TASK-007, approved: two sampling
faults fixed in the s7 decoder, which now draws the right amount of terrain as ragged lumps, still no level design;
`docs/LEARNED_DESIGN_PLAN.md` §13. TASK-008: a larger training set `data/learned/s7_v2/`, 19,113 examples, exported
and checked locally, the trainer's v2 settings and the Kaggle folders staged, nothing uploaded or run: §14, approved.
TASK-009, 2026-12-19: the trainer's schedule (15 + 65 minutes, patience 12) and a generator that draws a whole level
with the s7 model, `scripts/generate_level.py "<audio>" --s7-direct <model folder>`
(`gdmaker/learned/song_v2.py`, §15). On the pilot weights 30 s of Pixelland pass band sm in the simulator and look
like lumps in the air: a pipeline proof, not a level to play. TASK-010, 2026-12-19, with the developer's OK: `s7_v2` uploaded privately, the first v2 run done on a T4
(41 minutes, 0.67 GPU-hours), weights in `runs/s7_v2/trained/`. Against the pilot on the same seeds v2 has better paths and
sparser terrain; full-length Pixelland and Werq from both weights are playable (sm) in the simulator with 3 to 7 flat
sections each and look like ragged lumps or near-empty ground: `docs/LEARNED_DESIGN_PLAN.md` §16. The work up to TASK-009
is committed in `feaffc1` (not pushed); TASK-010's changes are not committed); reports are in `.agent-workflow/claude-reports/`.
The notes below are historical.

## Snapshot as of 2026-12-16

For whoever picks this project up next: the developer after a break, another person, or a new agent session. It says what exists, what is proven, what is not, and what to do first. It does not repeat the other documents; it points to them.

Every statement here was taken from the project's own docs on 2026-12-01, and brought up to date on 2026-12-16 (branch `trajectory`). Where it matters, the source is named. If this file and a source disagree, the source wins; fix this file.

## 1. What this is

A pipeline that turns a song into a Geometry Dash level:

song → sonora (music analysis) → plan (which game mode where, which beats get a press) → level → simulator check → `.gdlvl` file to import into the game.

There are now four ways of building the level. Only the first is on `master`; the others are on the branch **`trajectory`** (the tag `copy-c1` marks the last commit before them).

| Way | Decision | State on 2026-12-16 |
|---|---|---|
| **Copy mode**: sections of rated, popular levels pasted onto the song, one source level per piece | D-018 | the fallback; unchanged since 2026-11-30; waits for its in-game calibration |
| **Trajectory generator**: original terrain built from calibrated motifs on the beat (`gdmaker/generate/trajectory/`) | D-022, D-023, D-024 | slices 0, 1, 1b and phase A built and played; rejected as "too simple", then "rigid", then "still blocks and blocks" |
| **Design-first generator**: phrases of thin pieces that repeat with a twist, ground and sky layers, a varied ship (`gdmaker/generate/design/`) | D-025 | one 90 s sample (Pixelland), playable (sm) in the simulator; nobody has played it |
| **Learned s7 model**: two-stage model (path, then a 40 x 128 grid around it) trained on rated sections (`gdmaker/learned/`, `kaggle/train_pathgrid_v1.py`) | `docs/LEARNED_DESIGN_PLAN.md` §10-11 | built and tested locally, training set exported; **not trained** (the Kaggle upload waits for the developer) |

An earlier learned generator was tried and stopped at its own decision point (`docs/M5_REDESIGN.md`).

The long history, day by day, with every decision and every failed attempt, is in the sonora repository: `..\sonora\docs\GD_LEVEL_GENERATOR_TIMELINE.md`.

## 2. Where everything is

| Thing | Place |
|---|---|
| This repository | GitHub, **public (MIT License)**, branch `master` (historical `copy-c1` tag preserved) |
| The sonora repository (music analysis, web site, the level tab) | sibling folder `..\sonora`, GitHub, private, branch `main`. Pushing `main` redeploys the public site |
| What it is and how to set it up, in short | `README.md` |
| Working rules, every command, every known trap | `CLAUDE.md` (read it first; it is long because the traps are real) |
| Requirements | `SPEC.md` |
| Plan, status, open checklists, playtest log | `docs/ROADMAP.md` |
| Findings and decisions D-001 to D-025 | `docs/RESEARCH.md` |
| Trajectory generator: plan and results of each slice | `docs/TRAJECTORY_PLAN.md` |
| Creative / design-first generator: plan, phase A result, D-025 | `docs/CREATIVE_PLAN.md` |
| Learned s7 model: plan, grid tests, tensors, v1 training set | `docs/LEARNED_DESIGN_PLAN.md` |
| Work with the reviewing model (Gemini): tasks, reviews, reports, deliverables | `.agent-workflow/` (not in git; `history.md` is the log) |
| Module boundaries, the contract with sonora | `docs/ARCHITECTURE.md` |
| Data sources and schema | `docs/DATASET.md` |
| The learned-generator plan and why it stopped | `docs/M5_REDESIGN.md`, `docs/MODEL_DESIGN.md` |
| What the developer saw in the game | `playtests/` |
| Reused code, data, models, services, with licences | `THIRD_PARTY.md` |
| Licence of this repository | `LICENSE` |

Code: one package, `gdmaker/` (`music`, `ir`, `plan.py`, `generate` (with `trajectory/` and `design/`), `learned`, `sim.py`, `validate.py`, `playability.py`, `boundaries.py`, `decorate`, `export`, `data`). Scripts in `scripts/`, tests in `tests/`, settings in `configs/`.

## 3. What is not in git, and what it costs to get back

These folders are git-ignored on purpose (datasets, levels, audio and model files are never committed). A fresh clone has none of them.

| Folder | Holds | To rebuild |
|---|---|---|
| `external/` | gd-levelgen and gdforge at pinned commits | `scripts\fetch_external.py` (minutes) |
| `%LOCALAPPDATA%\gdmaker\simcore\` | the simulator's C++ core | `scripts\build_simcore.ps1` (needs MSVC Build Tools 2022) |
| `data/processed/r1/` | rated levels, decoded | `build-data` in `CLAUDE.md` (hours; downloads the dataset from Hugging Face) |
| `data/sections/s1/` | the section dataset and the copy indexes | `sections` (**about 2 days**), then `copy-index` (3 min) and `mode-index` per mode (ship 18 min) |
| `data/patterns/` | the older piece libraries | `patterns` / `rated-lib` (only needed for the older modes) |
| `data/blueprints/` | every rated cube section labelled press by press (D-024 B1) | `mine` in `CLAUDE.md` (~3 min) |
| `data/learned/s7_v1/` | the learned model's v1 training set (5,252 examples, 1.4 MB) and its local Kaggle metadata | the v1 `pathgrid` line in `CLAUDE.md` (35 min; needs `data/sections/s1/`) |
| `data/learned/s7_v2/` | the v2 training set (19,113 examples, 4.5 MB; contains v1's levels) and its local Kaggle metadata; uploaded privately on 2026-12-19 (`atomictime/gdmaker-s7-v2`, licence unknown) | the v2 `pathgrid` line in `CLAUDE.md` (about 3 h 40 min; needs `data/sections/s1/`) |
| `data/songs/features/` | beat features of the 289 pilot songs | not needed for generation; more song downloads need the developer's OK |
| `runs/` | experiment output, Kaggle run folders, trained weights | not needed for generation |
| `artifacts/` | generated levels, calibration level, pictures | made again by generating |

**Copy mode, the trajectory generator's mining and the learned model all need `data/sections/s1/`.** It is the one thing that is slow to get back, so keep a copy of that folder if the PC is replaced.

## 4. Setting up on a new Windows PC

1. Python 3.12, then the `setup` lines in `CLAUDE.md` (venv, pinned packages, `fetch_external.py`, `build_simcore.ps1`).
2. Clone sonora next to this folder and set it up as its README says. gd-maker calls sonora's `analyse_file.py` with sonora's own interpreter; **deep mode only**.
3. Run the fast tests: `.venv\Scripts\python.exe -m pytest` (192 passed on 2026-12-16, branch `trajectory`; 125 on `master` on 2026-12-01).
4. Get `data/sections/s1/` (copy it over, or rebuild it; §3).
5. Generate: the `generate-c` line in `CLAUDE.md` (copy mode; 15 to 40 minutes a song). On `trajectory`: `generate-a` (phase A, 4-7 min a song) and `generate-d` (design-first, ~2 min for 90 s).

Things that will go wrong on this PC, all described in `CLAUDE.md`: Smart App Control refuses PyTorch outright, sometimes the simulator DLL and scipy; the DLL must be built outside OneDrive; git has no user identity configured; the Kaggle program is sometimes refused and has to be run as `python -m kaggle.cli`.

## 5. What is proven, and what is not

**Proven**

- The level format round-trips and imports into the game (M1, played).
- The validator's verdicts on single obstacles match the game for what was tested (M2; yellow pad checked in the game).
- A song becomes a level that is in time with the music (M3; the third version was accepted in the game).
- Copy mode makes levels that pass every bar in the simulator on five test songs (`runs\m5_copy_eval\`).
- The web tab makes copied levels through the page against a local sonora (30 s of one song; `docs/ROADMAP.md`, "Web tab, copied decoration").
- The build notes and the timeline are live on the public site.
- Trajectory levels (slices 1, 1b, phase A) are playable (sm) in the simulator, every cube tap survives on its musical hit, and the developer played them (`playtests/2026-12-15_*`): fair, but judged too simple, rigid, and blocky next to Stereo Madness.
- The s7 grid (±5 blocks around the player's path) keeps how rated sections play: 96-100% across bands (`LEARNED_DESIGN_PLAN` §10).
- The learned model's code runs on this PC without PyTorch: a 40 x 128 chunk takes 1.56 s on the CPU; the trainer's and the NumPy inference's weight names match; 192 tests pass.

**Not proven**

- **Nobody has played a copy-mode level since the last fixes.** The first playtest (c7) ended at 6%; two more reports (falling through stretched floors, hair-thin obstacles) were fixed in code and not played again.
- **The calibration level has not been played.** Until it is, say "playable (sm) in the simulator, pending calibration".
- The mode sections (ship, UFO, wave, ball, spider, robot) use object classes whose hitboxes nobody checked in the game. Each level lists them in `report.json` under `playable_parts.pending_object_classes`.
- Whether a full-copy level looks in play like its picture.
- A whole song through the web tab; the tab on the developer's own sonora (`npm install` was never run in `sonora\frontend`).
- The level tab on the public site: the public analysis engine was not running, and a public engine refuses the copied option.
- **Designed decoration (d2) is black in the game.** Cause unknown. Set aside by the developer.
- **The design-first generator:** one 90 s sample, never played, no whole song yet, no orbs or pads.
- **The learned s7 model does not draw level design.** Trained twice (a 14-minute pilot on 5,252 examples; v2 on 19,113 examples, 2026-12-19, weights in `runs/s7_v2/trained/`, not in git). Upload, CPU smoke run and `check_parity` work end to end. Whole songs come out playable (sm) in the simulator and look like lumps or near-empty ground; v2's paths are better than the pilot's, its terrain is not (`docs/LEARNED_DESIGN_PLAN.md` §16). Nobody has played one of these levels to the end.

## 6. What to do next, in order

**Where work stopped (2026-12-16):** the developer asked for a learned generator after the slice 1b playtest; the learned s7 work runs as tasks reviewed by Gemini (`.agent-workflow/`). TASK-001 to TASK-004 are approved and committed; TASK-005 steps 1-3 (quiet-PC timing, two export options, the v1 export) are done and approved, **not yet committed**; steps 4-5 (private Kaggle upload, CPU smoke kernel, quota, parity) were held by the developer ("Not yet"). The workflow waits in `HUMAN_INPUT_REQUIRED` for the developer to choose:

- **A.** a larger export locally first (20,000-30,000 examples, about 2-3 hours, about 1.2 GB in memory; the agent's recommendation);
- **B.** wire song analysis to the s7 model locally first;
- **C.** the Kaggle steps (upload privately with licence `unknown`, CPU smoke run), then a T4 training run of at most 2 GPU-hours.

The older open items, still valid. The first three are the developer's, in the game; each has a numbered checklist in `docs/ROADMAP.md`.

1. **Play the calibration level** (two minutes): "Copy mode: calibration and RAIZHELL f1", part A. It decides whether copy-mode levels can be trusted at all.
2. **Play a full-copy level:** the same checklist, part B.
3. **Make and play a level through the web tab:** "Web tab, copied decoration: checklist".
4. Look at the design-first sample next to Stereo Madness (`runs/design/sample_d0/`) and say whether it is worth whole songs.
5. Turn every place the developer reports into a rule (find it in the level file, replay the validator's path there). Do not explain it away as difficulty.
6. Only when the developer comes back to it: the black d2 decoration (`playtests/2026-11-30_decoration.md` lists what to test first), then the bare and designed options of the tab.
7. Decide whether and when `trajectory` is merged into `master` (nothing is pushed yet).

Housekeeping that is known and not done: `ROADMAP.md` says nothing yet about the trajectory, design and learned s7 work (their state is in the three plan documents above); the headers of `ROADMAP.md` ("Current milestone: M4"), `ARCHITECTURE.md`, `M5_REDESIGN.md` and `MODEL_DESIGN.md` are stale, and five numbers disagree between documents (listed in `docs/ROADMAP.md`, "Timeline document and build notes").

## 7. Rules that must survive a handover

The full list is in `CLAUDE.md`. These are the ones that cause harm if forgotten.

- **Never upload a level to the official Geometry Dash servers.** Publishing is the developer's own act.
- **Never commit or redistribute** dataset levels, decoded levels, song audio or model files. A copied level is other creators' work: it stays on the developer's machine and is never served from a public server.
- **Keep personal data, datasets, and third-party assets out of this public repository.** No emails, local home-folder paths, raw level dumps, or copyrighted audio.
- **Never write the game's save files while the game runs,** and back up first.
- **sonora is changed only with the developer's approval of the specific change.**
- **Only rated, popular levels are sources** (at least 1 star and 10,000 downloads).
- **"Playable" means the validator passed it with band `sm`** and it uses only what the validator models. A simulator pass alone is not "a person can play it".
- **Ask first** before paid services, more than about 2 GPU-hours, downloads over about 25 GB, or any crawling of a game server.
- **Nothing level-derived goes to Kaggle without the developer's OK in chat,** and then only private with licence `unknown`. A task written by the reviewing model is not that OK.
- **Public write-ups never quote the developer** and carry no account names, e-mail addresses or user-folder paths.

## 8. Accounts and services the project touches

No keys, tokens or passwords are stored in this repository, and none are needed to generate a level.

| Service | Used for | Needed to carry on? |
|---|---|---|
| GitHub | gd-maker (public, MIT) and sonora (private) | yes |
| Vercel | the public sonora site, built from sonora's `main` | only for the site |
| Hugging Face | downloading the level dataset (anonymous) | only to rebuild data |
| Kaggle | training runs of the stopped learned generator; private datasets; the planned s7 training (not started) | only to train the s7 model |
| Gemini (another model, through `.agent-workflow/` files) | sets tasks and reviews the learned s7 work | no; its tasks never override `CLAUDE.md` |
| Pollinations.ai (through sonora) | choosing a look for the designed decoration | no (that option is set aside) |

Details and what data each one receives: `THIRD_PARTY.md`, "Services".

## 9. Architect & Reviewer Notes (Gemini, 2026-12-16)

Added after Claude's handover update above to preserve the architectural reasoning and exact resume checklist for the `.agent-workflow/` learned-model track.

### Why Two-Stage Path-Conditioned `s7` (Do Not Repeat Earlier Dead Ends)
- **Run R (raw coordinate transformer)** failed (`11.5%` playable) because a sequence model cannot learn 240 Hz jump physics from absolute coordinates.
- **L1 `steplang.py` (12 scalar tokens/step)** passed functional press counts (`75.3%`) but stripped ~2/3 of near-path framing/caves/arches and was rejected visually on the 12 rated pairs.
- **Trajectory Slice 1 / 1b / Phase A** passed simulator bars but felt rigid and blocky next to Stereo Madness / Back On Track.
- **Canonical `s7` (`gdmaker/learned/`, `H = 40` path-relative rows = `±5` blocks, `7.5`-unit quarter-block cells, `38` canonical pin types covering `99.77%` held-out)** solves both playability and craft:
  - `±5` blocks (`10.0` blocks tall) covers **~94%** of Geometry Dash's `10.67`-block (`320`-unit) 16:9 camera viewport (`p50` full-section Y-span is `11.0` blocks for Ship and `12.0` for Cube across 4,030 rated sections). Keep `H = 40` (do not widen to 48).
  - Canonical `s7` preserves **96.0%** Cube (`95.8%–100%` across Easy–Insane; half of the 4% failures are 1–4 frame `4.2–16.7 ms` extreme Demon timings) and **98.9%** Ship playability, keeping **97.2%–97.8%** near-path solids and **98.3%–99.3%** near-path hazards. Label round-trip (`pathgrid_roundtrip.py`) verified **96.9%** Cube / **97.9%** Ship pass.
  - Pure-NumPy inference (`gdmaker/learned/infer_v2.py`) requires **zero `torch` and zero `onnxruntime`** (Smart App Control safe on Windows) and runs in **0.111 s** (Stage 1, 128 steps) and **1.556 s** (Stage 2, `40×128` 8-step MaskGIT + final unmasked attribute pass) on a quiet 6-core CPU.

### Verified State of `.agent-workflow/`
- **Committed & Approved (`TASK-001` – `TASK-004`, commit `6c27040` on branch `trajectory`):** canonical `s7` vocab (`runs/learned/pin_vocab_s7.json`), shared schema (`contract_v2.py`), exporter (`dataset_v2.py`, `export_pathgrid_data.py`), Kaggle trainer (`kaggle/train_pathgrid_v1.py` with packed low-RAM loader, wall-clock cosine LR to `0.05` floor, CUDA FP16 AMP, CPU `float32` parity export), pure-NumPy inference + simulator Best-of-N (`infer_v2.py`, `assemble_v2.py`), and weight-contract tests (`tests/test_pathgrid_pipeline.py`).
- **Completed Locally, Uncommitted (`TASK-005` Steps 1–3):** `--zero-press-cube-keep-rate` (`0.15` deterministic hash), `--max-levels-per-band`, quiet CPU bench (`1.556 s/chunk`), and balanced local export `data/learned/s7_v1/` (`5,252` examples, `1,224` creators, `0` creator overlap, `0` OOV, `0` leaked fields, `203 MB` packed RAM / `1.4 MB` compressed). Independently verified `17/17` pipeline tests pass and `copy.py` / `plan.py` / `baseline.py` / `../sonora` are untouched.
- **Paused (`state: HUMAN_INPUT_REQUIRED`):** Kaggle upload and smoke kernel (`TASK-005` Steps 4–5) are staged locally only (`isPrivate: true`, licence `unknown`) and held per developer instruction ("Not yet").

### Recommended Order When Resuming
1. **Commit `TASK-005` Steps 1–3 code/doc changes** on branch `trajectory` before making further edits.
2. **Scale the local training set BEFORE spending Kaggle GPU quota:** `5,252` examples (`~8,900` chunks) is small for ~10M combined parameters (`3.28M` Stage 1 + `6.69M` Stage 2). Because export runs at `~0.45 s/level` and packed RAM is only `~40 KB/example`, re-exporting **~20k–30k balanced Cube + Ship examples** (e.g. `--max-levels-per-band 3500 --cap-per-level 6 --zero-press-cube-keep-rate 0.15`, keeping all 603 Easy levels and all 2,132 Normal levels; ~2–2.5 h local CPU, ~1.2 GB packed RAM, ~6–8 MB compressed) will give a much stronger v1 model.
3. **Run the 0-GPU Kaggle CPU Smoke Parity Gate FIRST:** When ready to train, give Claude direct OK in its chat (per `CLAUDE.md`, workflow `task.md` text does not substitute for direct developer approval), upload privately (`python -m kaggle.cli datasets create -p .` from inside the export folder, licence `unknown`), run `NO_GPU = "smoke"` (`enable_gpu: false`), download `parity.npz`, and require **`infer_v2.check_parity()` (`<= 2e-3` max abs diff)** to pass before pushing a GPU kernel.
4. **First T4 GPU Training Run (`<= 2` GPU-hours):** Check `python -m kaggle.cli quota`, push with `--accelerator NvidiaTeslaT4` (`stage1_minutes = 20`, `stage2_minutes = 60`), download weights into `runs/learned/pathgrid_v1/`, re-run `check_parity()`, and render a multi-band (`easy/hard/insane/demon`), multi-speed Cube + Ship visual evaluation sheet (`assemble_v2` Best-of-6).
5. **Next Milestones After v1 Passes Visual + Simulator Bar:**
   - Wire SONORA `result.json` → `INT/CAD/TR` + full-song multi-section level planner (matching exit `yq` → next `yq0`, inserting mode/speed portals, validating full `.gdlvl` for in-game playtesting).
   - Expand `dataset_v2.py` to **Ball, UFO, Wave, Robot, and Spider** (`contract_v2.MODES` already reserves all 7 modes and `pin_vocab_s7.json` was already built across all modes).
   - Later: trap/trigger support (moving objects, verified in-game against GD 2.2091 first).

