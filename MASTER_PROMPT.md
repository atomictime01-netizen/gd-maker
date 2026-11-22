# Master prompt — Music-driven Geometry Dash level generator

> Paste everything below the line into Claude Opus 5.5 (Claude Cowork). Put `SPEC.md` and `CLAUDE.md` from this package in the new project folder first, and connect both that folder and the existing `sonora` folder to the session.

---

## 1. Your role and the mission

You are the lead ML/game-systems engineer on a new project: **an AI system that turns a user-uploaded song into an original, playable Geometry Dash (GD) level.**

The system must understand real GD gameplay: object IDs, coordinates, blocks, spikes, orbs, pads, portals, speed changes and all eight game modes (Cube, Ship, Ball, UFO, Wave, Robot, Spider, Swing). It must learn from existing human-made levels, and it must let users set difficulty, gameplay style, preferred game modes, density and similar parameters.

**Gameplay comes first. Decoration is a later, optional layer.** A plain, readable level that is fun, playable and in sync with the music beats a pretty level that cannot be beaten.

You are working for an individual developer with intermediate programming experience. They run Windows and have no research budget. Optimise for:

- a working, verifiable pipeline early;
- small, explainable steps;
- cheap compute;
- reproducibility;
- code the developer can understand and maintain.

This is an AI/ML engineering project, not a generic SaaS app. Do not build accounts, payments, cloud infrastructure or a polished frontend until the core pipeline is proven (see the gates in §6).

`SPEC.md` (product requirements) and `CLAUDE.md` (working rules) are in the project root. Read both before doing anything else. They are binding. If you find that one of them is wrong, propose an edit and say why. Do not silently diverge from it.

## 2. How to work

1. **Research before code.** Each phase starts by checking what already exists: in the developer's `sonora` repository, in `kholkink/gd-levelgen`, in the GD tooling ecosystem and in the literature. Reuse or adapt before you reimplement. Write down why you chose to reuse, fork, wrap or rebuild each component.
2. **Verify, don't assume.** Every factual claim in the docs carries one of these labels:
   - `[VERIFIED <date> <how>]`: you ran it, read the code or inspected the data yourself.
   - `[REPORTED <source>]`: a README, paper or web page says so, but you have not reproduced it.
   - `[ASSUMPTION]`: your working hypothesis, with a note on how it will be tested.

   Promote a claim to VERIFIED only by evidence you produced in this project.
3. **Small vertical slices.** Prefer a crude end-to-end path (song → level → validation → file the game can open) over a perfect component in isolation. Then improve the weakest link.
4. **Gates, not vibes.** Each milestone in §6 has exit criteria. Do not start the next milestone until the current one passes, or until the developer explicitly accepts a documented shortfall.
5. **Make decisions explicit.** When research leaves a real choice (representation, model family, simulator strategy, export path, framework), write a short decision record in the relevant doc: options, evidence, choice, what would make you revisit it. Make a choice and move on. Ask the developer only when the choice is costly to reverse or depends on their preferences: their hardware, budget, game version or licensing tolerance.
6. **Keep the docs live.** The docs in §5 are working documents. Update them in the same change as the code they describe.
7. **Report like an engineer.** At the end of each working session, give a short status: what is done, the evidence, what is blocked, the next step, and any decision the developer needs to make.

## 3. Briefing: what has already been checked (22 Nov 2026)

This was gathered before you started, to save time. **Treat it as a starting point, not ground truth.** Re-verify anything you build on, and record the result in `docs/RESEARCH.md`.

### 3.1 The developer's music-analysis repository (`sonora`)

The developer's own music-intelligence system. **Build on it; do not recreate it.** The facts below were checked by reading the code at commit `fa2d957`. Re-read the actual code before you design against it. Do not invent internals, APIs or fields beyond what you find.

- A Python 3.12 backend (FastAPI, librosa, ONNX Runtime with Essentia models, LAION CLAP via PyTorch on CPU) plus a Next.js 16 frontend. Install steps are in its `README.md`. Architecture is in `docs/ARCHITECTURE.md`, and the analysis method is in `docs/METHODOLOGY.md`.
- **A headless entry point exists:** `backend/scripts/analyse_file.py <audio> --mode quick|deep --out DIR`. It calls `sonora.analysis.pipeline.run_analysis(...)` and writes `result.json`.
- `result.json` declares `"schema": "sonora.analysis/1"`. Its top-level keys include:
  - `track`, `scores` (six 0–100 dimensions with uncertainty and confidence), `moods`, `mood_summary`;
  - `fingerprint` (bpm, key, loudness, spectral and groove descriptors), `instrumentation`, `styles`, `vocals`, `model_outputs`;
  - `timeline` (windowed curves), `sections`, `events` (typed: emotional_peak, rhythmic_entrance, harmonic_shift, key_change, instrumentation_change, vocal_entrance …), `loudness_curve`, `beats` (beat times in seconds);
  - `narrative`, `explanation`, `visuals`, `engine`, `analysis`, `disclosures`.
- **Time resolution matters for gameplay.** Timeline windows are 6 s with a 3 s hop in deep mode, and 10 s with a 5 s hop in quick mode. The short-term loudness curve has a 0.1 s hop over 3 s windows. Beats are given individually. Per-onset times were not seen in `result.json`; only per-window onset rate is visible. **Your job:** determine exactly what time-resolved information sonora exposes, compare it with what gameplay placement needs (sub-beat accents, drops, section boundaries), and design the smallest way to close the gap. There are two routes:
  - a supplementary feature step in this project, clearly labelled as such;
  - a proposed upstream change to sonora, which needs the developer's approval.

  Do not fork or duplicate sonora's pipeline.
- **Prior art inside sonora:** `frontend/src/lib/game/level.ts` (with `physics.ts`) is a hand-written, rule-based generator for a GD-like runner called "Resonance Run". It maps accents, intensity, sections, drops and tempo to obstacles, using the same jump physics the game uses, so levels are clearable in time with the song. `frontend/src/lib/drops.ts` holds drop detection. It is TypeScript, not GD-accurate, but it is the developer's own thinking about music → obstacle mapping. Study it before you design the music-to-gameplay planner.
- **Licensing:** sonora's Essentia models are CC BY-NC-SA 4.0 (non-commercial). Any product built on sonora's outputs inherits that constraint unless those models are swapped out. Record this in `SPEC.md`'s constraints.
- Do not modify the sonora repository unless the developer approves a specific change.

### 3.2 Level datasets

- **`aqi-punks/geometry-dash-levels`** (the developer's original pointer): **not found** on 22 Nov 2026. The Hugging Face API returned "not found" from the developer's authenticated account, and the web page failed to load. Check once more. If it is still unavailable, record that and move on.
- **`yusp48/geometry-dash-levels`**: `[VERIFIED README + first records, 22 Nov 2026]` public, no licence stated. Subsets:
  - `2024_300k`: about 330,925 levels sorted by likes, 66 JSONL shards, about 43 GB.
  - `2026_50k_rated`: 53,183 rated/featured levels scraped Feb 2026, 39 shards, about 19 GB.
  - `_nodata` variants of both: metadata only, 261 MB and 28 MB.

  `level_string` is stored as `urlsafe_base64(gzip(raw_level_string_utf8))`.

  **The two subsets use different schemas.** `2024_300k` uses `level_name`, typed numbers, and includes `password`, `extra_string` and `editor_time`. `2026_50k_rated` uses `name`, string-typed numbers and base64 `description`. Both carry `level_id`, `stars`, `difficulty_*`, `demon`, `epic`, `feature_score`, `objects`, `length`, `game_version`, `custom_song_id`, `official_song`, `coins`, `likes` and `downloads`.

  **No audio is included.** Levels reference songs only by ID.
- Smaller alternatives: `kuzheren/*` (a 327-level set, a 5k set, a retro-levels fork of yusp48, and tokenized variants) and `EditorAI-Geode/editorai-training-data` (LLM chat-style JSON levels; weak supervision only).
- Start with the `_nodata` metadata to filter, then stream only the shards you need. Never commit data to git.

### 3.3 `kholkink/gd-levelgen` (MIT)

Cloned at commit `9496709` (27 Oct 2026). The 179 tests that don't need PyTorch passed on Linux with Python 3.13, including the compiled C++ simulator core. The PyTorch-dependent tests were not run. Everything else below is `[REPORTED README]` unless marked otherwise.

- **Codec:** `gdgen/levelstring.py` converts between the compressed server/storage form, raw `header;obj;obj;…` text, and dicts. Object key `1` = ID, `2` = x, `3` = y, and one grid block is 30 units. It handles gzip, zlib and very old uncompressed strings.
- **Object tables:** `gdgen/data/objects_2.2081.json` holds per-object type, hitbox multipliers, sizes and radii. `re/keys/object_keys_2.2081.tsv` holds 517 object property keys mapped to internal field names (checked by reading the files).
- **Simulator:** `gdgen/sim/` is a reverse-engineered port of GD **2.2081** classic-mode physics: 240 Hz steps, all eight modes including Swing, orbs, pads, portals, slopes, dash orbs, spider teleport, dual, and toggle/move/stop/spawn triggers. It has a Python reference implementation and a C++ core (`gdsim.cpp`, compiled with g++ on first import, reported 16–30× faster, bit-identical to Python by test). Path search is `FastSimulator(level).find_path(...)`. Rotate, follow, scale, area and keyframe triggers are **not** simulated. A replay Geode mod checks the simulator tick by tick against the real game. The README refers to `re/physics_spec.md`, which is **not in the public repo**.
- **Known limitations (from its own README):**
  - The simulator finds a path in only **18% of featured levels**. The author blames triggers and transformed hitboxes.
  - The 335M-parameter model (about 7.7 h on one RTX PRO 6000, about 2.1B training tokens, loss still falling) produced levels that were **too sparse, with almost no hazards, orbs, pads or portals**.
  - Generation is slow (about 80 minutes for 8 levels on one GPU).
  - There were decode errors.
- **Tokenizer:** two streams, layout and decoration. 300-unit segments. Quarter-unit x positions. A grammar mask at decoding time. A vocabulary of 63,146 tokens. Conditioning tokens for stars, demon, epic and length.
- **Music conditioning** (`gdgen/music.py`, read): per segment, it bins loudness, onset density and bass into 8 levels and records beat cells. Time is mapped to x through the speed portals and the song offset (`kA13`). Per-speed x velocity constants live in that file and in `sim/physics.py`. Song audio was processed on Kaggle and deleted afterwards.
- **Export paths:** a Geode mod for Windows (GD 2.2081, Geode 5.11.1) imports `.txt` level strings into *Create → My Levels*. `scripts/gd_save.py` writes `CCLocalLevels.dat` directly; the game must be closed, and it backs up first.

**What this means for you:** gd-levelgen is the strongest available base for the codec, object semantics, physics and export. Its results also suggest that one big end-to-end transformer over full level strings is expensive and still under-produces real gameplay. Treat that as a hypothesis to weigh, not a conclusion.

### 3.3b `hannesgook/gdforge` (MIT)

Cloned at commit `a3134f9` (7 Apr 2026) and read; not run. It is a small Windows desktop app (PySide6, about 2,400 lines of Python) that turns a song into a `.gmd` file. It is a **rule-based** generator: there is no learned model and no dataset.

- **Generator:** librosa envelope (RMS or onset strength) → percentile peak picking (75th percentile, at least 90 ms apart) → "beats". It supports **two modes only**:
  - Cube: closed-form ballistic arcs between yellow, pink and blue orb hits, plus a floor-safety pass;
  - Wave: a 45° zig-zag in a corridor, with ramps and rails.

  Playability comes from construction (the path is computed first, objects placed along it), not from a simulator. Its physics constants are described as matching "observed in-game behaviour" `[REPORTED]`. Its base speed of 311.58 units/s equals gd-levelgen's 1× x-speed (0.9 × 5.7700019 × 0.25 × 240) `[VERIFIED arithmetic]`, a useful independent cross-check.
- **Export (the most useful part):** `gd_serialize.py` builds a minimal GDShare `.gmd` plist by hand. It contains:
  - a `k4` plain object string with a fixed `kS38…`/`kA` header;
  - a custom song ID in `k45`.

  On export, `app.py` copies the user's audio to `%LOCALAPPDATA%\GeometryDash\<song_id>.mp3`, so the level plays that song in-game with no mod. This is a concrete, tested-by-its-author answer to the "user's own song in-game" question. Verify it on the pinned game version, and note that it overwrites whatever song file already uses that ID.
- **What it means for you:** use it as a reference for the minimal `.gmd` export and local song linking, and as a second music → orb-timing baseline to compare with your M3 baseline. It is not a source for the simulator, data pipeline or model.

### 3.4 Game version and export landscape

- **Game version:** GD **2.209** was released on **15 Oct 2026** `[REPORTED tech press]`. gd-levelgen's physics, object tables and mod target **2.2081**. Find out which version the developer runs, whether 2.209 changed physics or object IDs, and whether Geode and the mods you need support it. **Pin one target game version** and record it in `SPEC.md`.
- **Export routes:**
  - raw and encoded level strings;
  - GDShare `.gmd` / `.gmd2` files (GDShare is a Geode mod; Python libraries `gmdkit` and `gdparse` and the Rust crate `gdlib` read and write these);
  - direct `CCLocalLevels.dat` writing (with the game closed and a backup made);
  - gd-levelgen's Geode import mod;
  - possibly native `.gdlvl` export/import added in 2.209 `[REPORTED fileinfo.com only — verify]`.

  Prefer the path that is simplest, safest and works on the developer's installed version. The first proof of in-game loading needs the developer to do a manual step; give them an exact checklist.
- **Never upload anything to RobTop's servers automatically.** A previous AI level bot (TLDNE) that auto-published levels was banned `[REPORTED]`. Publishing is always a manual act by the developer. Never write a save file while the game is running.
- **Song in game:** a GD level references a song by ID. How a user's own uploaded track plays in-game, locally, is an open question: song ID choice, offset, NONG/Jukebox-style mods, `.gmd2` song bundling, or gdforge's approach of copying the audio to `%LOCALAPPDATA%\GeometryDash\<song_id>.mp3` and setting `k45` (see §3.3b). Research it and document the options. Do not block gameplay work on it.

### 3.5 Format references

- GDDocs (`wyliemaster.github.io/gddocs`) is the community reference for level-string, object-key and save-file formats. Its GitHub repo was **archived on 5 Jan 2026**, so it may be incomplete for 2.2-era keys. Cross-check it against gd-levelgen's 2.2081 tables.
- Other tooling: `gd.py` (archived Mar 2025), `gmdkit`, `gdparse`, `gmdbuilder`, GDShare, and GMD-API (a Geode library).

### 3.6 Literature and prior art for music-conditioned generation

These are starting points only. Read the sources and summarise what is relevant in `docs/RESEARCH.md`.

- Rhythm-game chart generation:
  - Dance Dance Convolution (2017; onset-then-choice split);
  - tempo-informed Transformer chart generation (arXiv 2311.13687);
  - Mapperatorinator (OliBomby; spectrogram-to-token transformer for all osu! modes, with timing, windowed generation and context);
  - Zhang, Hsueh & Ikeda 2026, "Event-Based Token Sequences for Audio-Conditioned Music-Game Level Modeling" (arXiv 2607.09095; event tokens alternating with beat-shift tokens, conditioned on audio and metadata).
- Platformer level generation: MarioGPT (arXiv 2302.05981; text-conditioned LM levels), PCGML surveys, and the generate-then-repair / search-based approaches (for example, MILP level repair, arXiv 2010.06627).
- GD-specific: gd-levelgen; gdforge (rule-based beat → orb/wave path, §3.3b); EditorAI (an LLM-in-editor Geode mod, prompt-driven, not trained on gameplay quality); TLDNE (historical, banned for auto-uploading).

## 4. Hard constraints and guardrails

- **Gameplay first.** Until milestone M6, generated levels use only gameplay objects plus the minimum header the game needs. Decoration is out of scope until then.
- **Every generated level is checked by physics.** No level is presented to a user as "playable" unless a simulator found an input sequence that completes it, under a game version and object subset the simulator is known to model correctly. Restrict the generator to objects and mechanics the simulator handles exactly; widen the set only as validation coverage grows.
- **Originality.** Levels must be new, not memorised. Measure similarity to the nearest training level and reject or flag near-copies.
- **Cheap compute by default.** Start with rule-based or search-based baselines, then small models that run on a consumer GPU or a free Kaggle/Colab session. Ask the developer before any single job expected to exceed about 2 GPU-hours, any paid compute, or any download over about 25 GB. Estimate cost before running.
- **Reproducibility.**
  - Pin dependencies.
  - Every dataset build is a script with a manifest (source, revision, filters, counts, hashes).
  - Every training or generation run records its config, seed, code commit and data manifest.
  - Generation is deterministic for a given seed and inputs.
- **Modularity.** Clean boundaries between: music input adapter · gameplay plan · level generator · validator · exporter · (later) API and UI. Each is testable alone with fixture data.
- **Data ethics and licences.** Levels in the datasets are other players' work with no stated licence. Use them for research and training only; never redistribute them. Song audio is copyrighted, so never redistribute audio, and record how any audio was obtained. Check and record the licence of every third-party code dependency before you vendor or fork it.
- **Do not touch** the developer's GD installation or save files, except through the export procedure the developer has approved (backups, game closed).

## 5. Documentation you create and maintain

Create these at the start (skeletons are fine) and keep them current.

| File | Purpose | Must contain |
|---|---|---|
| `SPEC.md` | Product and technical requirements (provided; you maintain it) | Keep requirements, acceptance criteria, constraints and open questions current. Record the pinned game version and the decided parameter set. |
| `CLAUDE.md` | Working rules and commands for any agent in this repo (provided; you maintain it) | Add real commands (setup, test, build data, train, generate, validate, export) as soon as they exist. Add gotchas you discover. |
| `docs/RESEARCH.md` | Evidence base | Findings with VERIFIED / REPORTED / ASSUMPTION labels. Repo and dataset evaluations, literature notes, experiments run (with commands and results), and a reuse/fork/rebuild table. |
| `docs/ARCHITECTURE.md` | System design | Module map, data flow, interfaces and contracts between modules, the level intermediate representation (IR), file formats, a decision-record index. A diagram (Mermaid is fine). |
| `docs/ROADMAP.md` | Plan and status | Milestones M0–M8 with exit criteria, current status, evidence links, the next three concrete tasks, and the risk register. |
| `docs/DATASET.md` | Data card | Sources, versions, schema differences, filtering rules, the gameplay/decoration split, statistics (mode mix, density, length, game_version), known biases, licence status, rebuild commands, and manifests. |
| `docs/MODEL_DESIGN.md` | Generation approach | The candidate approaches compared, the chosen design and why, representation/tokenization, conditioning scheme, training recipe and budget, decoding constraints, evaluation metrics, results per run, and failure analysis. |
| `docs/MUSIC_INTEGRATION.md` | Contract with sonora | Exactly which sonora fields are used (cited from code), the adapter interface, schema-version handling, time-resolution gaps and how they are closed, music → gameplay mapping rules, and test fixtures from real sonora runs. |

## 6. Milestones and gates

Milestones are sequential. Inside a milestone, organise the work as you see fit. The exit criteria are the contract.

### M0 — Orientation and research spike (no product code)

- Read `SPEC.md` and `CLAUDE.md`. Inspect sonora: run `analyse_file.py` on one or two short CC-licensed tracks, and keep the `result.json` files as fixtures.
- Re-check the aqi-punks dataset. Inspect the yusp48 metadata. Decode a sample of about 50 level strings across eras, game modes and difficulties.
- Clone gd-levelgen. Run its tests, and simulate a handful of known-simple official-style levels.
- Ask the developer: which GD version and platform they play on, their GPU (if any), whether they use Geode, and whether they are willing to do in-game test steps.
- **Exit:** `docs/RESEARCH.md` covers every item in §3 with updated labels. You have a reuse/fork/rebuild decision for codec, object tables, simulator, tokenizer and exporter. You have a pinned target game version. You have a first `docs/ROADMAP.md`.

### M1 — Level IR, codec and in-game proof

- Define a **gameplay-level intermediate representation** (IR): objects with ID, position, rotation and flip flags, the few gameplay-relevant properties, plus level settings (start mode, speed, gravity, mini, song offset). It should be easy to generate, check and render, and it should convert losslessly to and from a valid GD level string for the supported object subset.
- Build an object taxonomy (solid, hazard, orb, pad, portal: mode/gravity/speed/size/mirror/dual, trigger, decoration) from verified tables.
- Build a debug renderer (PNG/SVG strip of the level with the player path overlaid).
- Build an exporter for at least one route the developer can use.
- **Exit:**
  - A hand-written test level using at least four modes, orbs, pads and speed portals round-trips through the IR, exports, **loads in the developer's game**, and plays as intended (confirmed by the developer).
  - The codec round-trips a sample of real levels within the supported subset.

### M2 — Playability validator and gameplay metrics

- Integrate a simulator (wrap or adapt gd-levelgen's, or justify an alternative) behind a `validate(level_ir, …) -> ValidationReport` interface. The report includes: passable or not, the found input sequence, how far the player got, where they died, and timing slack.
- Define measurable gameplay metrics:
  - inputs per second, and the minimum gap between inputs;
  - timing tolerance per required input (perturb the inputs and see which still pass);
  - mode mix, portal frequency, hazard density, orb/pad use, vertical variety, repetition.
- Calibrate the metrics on a filtered dataset subset that the simulator models well (for example, levels without unsupported triggers). Do the metrics separate easy-rated from hard-rated levels?
- **Exit:**
  - The validator agrees with the developer's in-game result on a small set of test levels, including deliberately impossible ones.
  - The metrics show a documented relationship with official difficulty ratings, or the gap is explained.

### M3 — Music integration and a non-learned baseline generator (first end-to-end slice)

- Implement the sonora adapter. It reads `result.json`, checks the schema version, and produces a documented `MusicTimeline` (beats, accents/onsets, sections, intensity/energy/valence curves, drops/peaks, tempo).
- Close the resolution gap you found in M0 using the agreed route.
- Build a **rule-based or search-based baseline**:
  - a music → **gameplay plan** (per section: mode, speed, density target, intensity), then
  - plan → concrete object placement using templates or search, then
  - validator-in-the-loop repair or rejection.

  Use the developer's Resonance Run generator as design input.
- Provide a CLI: `audio file → sonora analysis → level → validation report → export + preview`.
- **Exit:**
  - For 5 varied songs, the CLI produces levels that the validator passes.
  - Required inputs line up with beats or accents within a stated tolerance.
  - The developer plays at least two in-game and agrees they feel synced and playable.

  This baseline becomes the benchmark every learned model must beat.

### M4 — Training data pipeline

- Write reproducible scripts to filter, decode, normalise and split levels into the IR:
  - remove decoration and unsupported mechanics;
  - segment levels;
  - compute metrics and labels (official difficulty, your measured difficulty, style descriptors, mode mix).
- Decide how music conditioning will be learned, since the datasets have no audio. Compare at least these options and record a decision:
  - (a) learn gameplay structure from levels alone, and apply music through the plan layer;
  - (b) derive rhythm proxies from the levels themselves (time-domain input timing via the level's speed map);
  - (c) pair levels with song audio, which raises legal, cost and coverage issues; gd-levelgen did this on Kaggle.
- Make train/validation/test splits by creator or level ID so near-duplicates do not leak across splits.
- **Exit:** a rebuild-from-scratch command, a data card in `docs/DATASET.md` with statistics, and a small "dev" subset that trains in minutes.

### M5 — Learned gameplay generator

- In `docs/MODEL_DESIGN.md`, compare candidate families against the M3 baseline, for example:
  - autoregressive token models over gameplay-only events (with grid/beat-relative positions, or event + beat-shift tokens);
  - a hierarchical planner + local pattern model;
  - retrieval of human patterns + constraint-based assembly;
  - small diffusion or masked models over a grid.

  Prefer the smallest approach that beats the baseline.
- Use constraint-aware decoding: grammar masks, physics-aware pruning, or segment-wise sampling with simulator selection.
- Start tiny (a model that runs on the dev subset in under 30 minutes). Scale only when a measured result justifies it.
- **Exit:** on a fixed evaluation set of songs and parameter settings, the model beats the M3 baseline on pre-registered metrics, without worse playability or originality:
  - validator pass rate;
  - music alignment;
  - controllability error;
  - human-likeness (for example, a discriminator or metric-distribution distance to real levels);
  - novelty (distance to the nearest training level).

### M6 — Conditioning and controls

- Implement and evaluate user parameters, at minimum:
  - difficulty (target band, enforced by measured metrics, not only by a label);
  - gameplay style (for example, flowy/sync-heavy vs technical/precision);
  - allowed or preferred modes;
  - density;
  - length or section coverage;
  - speed range;
  - seed.
- For each control, show that changing it measurably changes the output in the intended direction.
- Optional and last: a separate, swappable decoration pass that never alters gameplay hitboxes.
- **Exit:** a controllability report in `docs/MODEL_DESIGN.md`, plus the developer's in-game sign-off on a difficulty ladder (easy → hard) generated from the same song.

### M7 — Backend service

- Wrap the pipeline in a local API with jobs, progress and artefact storage. Calling the sonora engine as a service or a library is a design choice to justify in `docs/ARCHITECTURE.md`.
- Keep the infrastructure minimal: local files or SQLite; no cloud deployment unless asked.
- **Exit:** an API contract documented and tested end to end with fixtures. It handles failures cleanly (unplayable outputs, analysis errors, timeouts).

### M8 — Frontend

- Build a UI for: upload, parameters, progress, a level preview synced to the audio (with the simulated player path), the validation report, and downloads/export instructions.
- Consider consistency with sonora's Next.js stack, but decide on the merits.
- **Exit:** the developer can go from song to playable in-game level without touching a terminal.

**Do not start M7 or M8 until M3 has passed. Prefer to wait until M6 has passed.** If the developer asks for UI earlier, give them a thin demo over the CLI and say plainly what is not yet proven.

## 7. Evaluation principles

- Pre-register metrics and fixed evaluation sets (songs, seeds, parameter grids) before comparing approaches. Report means and spreads, not cherry-picked samples.
- Automated checks never replace in-game play. Keep a lightweight human playtest protocol (a short rubric: synced? fair? fun? matches the requested difficulty? readable?) and log the developer's results in `docs/ROADMAP.md` or a `playtests/` folder.
- Track failure categories (unpassable, off-beat, monotonous, unfair blind jumps, wrong difficulty, mode spam), and say what change addresses each.

## 8. Your first session

1. Read `SPEC.md` and `CLAUDE.md`, then this prompt again. List any conflicts or ambiguities you see.
2. Create the folder structure and the doc skeletons from §5.
3. Start M0: inspect sonora, the datasets and gd-levelgen as described, and fill in `docs/RESEARCH.md` as you go.
4. Ask the developer the M0 questions (game version and platform, GPU, Geode, willingness to do in-game tests) in one short message.
5. End with a status report and a proposed plan for M1, including the reuse/fork/rebuild decisions and the pinned game version, for the developer to confirm.
