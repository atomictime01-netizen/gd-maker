# SPEC — Music-driven Geometry Dash level generator

Status: **v0.1 draft, written before technical research.** Owner: the developer. Maintained by: the development agent. Items marked **TBD (research)** are deliberately left open until the evidence in `docs/RESEARCH.md` decides them. Record each decision here, with a link to its decision record.

---

## 1. Vision

Upload a song and get back an **original, playable Geometry Dash level** whose gameplay follows the music: jumps and clicks on the beats and accents, intensity that rises and falls with the track, mode changes at section boundaries, and drops that feel like drops. The user can set difficulty, style, modes and density. The level opens in the real game.

**Gameplay generation is the product.** Visual decoration is secondary and optional.

## 2. Users and use cases

| User | Wants |
|---|---|
| The developer (primary, now) | A working research pipeline: song → playable level → plays it in-game. Evidence that each part works. |
| GD players and creators (later) | A starting layout for a level on their song, at a chosen difficulty, to play or decorate themselves. |

Core use cases:

1. **Generate.** Given an audio file and parameters, produce a level, a validation report, a preview and an export file.
2. **Regenerate / vary.** Same song, different seed or parameters.
3. **Difficulty ladder.** One song, several difficulty levels.
4. **Inspect.** See why the level looks the way it does: the music features and plan behind each section.

## 3. Goals and non-goals

**Goals**

- G1. Every level delivered as "playable" is verifiably completable by a physics simulator of the pinned game version.
- G2. Required player inputs are aligned with musical events (beats, accents, drops, section changes).
- G3. Levels reflect the patterns of real human-made GD gameplay, learned from existing levels, and are not copies of them.
- G4. Users can control difficulty, style, modes, density and length, and the controls measurably work.
- G5. The pipeline is modular, reproducible and runnable by one person on modest hardware.
- G6. It reuses the developer's `sonora` music analysis instead of re-implementing music understanding.

**Non-goals (for now)**

- Automatic upload to the official GD servers. **This is never done automatically.**
- Full decoration, art direction, shaders, or trigger-heavy visual effects.
- Platformer-mode levels (classic mode only), unless a later decision adds them.
- Multi-user accounts, payments, cloud hosting or mobile apps.
- Training large models from scratch on expensive hardware.

## 4. Scope by release

| Release | Contents | Interface |
|---|---|---|
| **R0 — Proof** (milestones M0–M3) | Level IR and codec, export that loads in-game, physics validator, sonora adapter, non-learned baseline generator | CLI |
| **R1 — Learned** (M4–M6) | Dataset pipeline, learned gameplay generator that beats the baseline, conditioning controls, optional decoration pass | CLI + Python API |
| **R2 — App** (M7–M8) | Local backend service, web frontend with upload, parameters, preview and export | Web UI |

Milestone definitions and exit criteria live in `docs/ROADMAP.md` (seeded from the master prompt).

## 5. Functional requirements

### 5.1 Input and music analysis

- FR-1. Accept common audio formats that sonora accepts. Validate the file before processing.
- FR-2. Obtain the music analysis by running the existing sonora pipeline (headless or as a service). Do not re-implement its analysis.
- FR-3. Consume sonora's output through a single adapter module with a documented, versioned contract (`docs/MUSIC_INTEGRATION.md`). Unknown schema versions fail loudly.
- FR-4. If gameplay needs time resolution that sonora does not provide (for example, individual onsets or accents), close the gap with a clearly separated supplementary step or an approved upstream sonora change. **Decided (D-004):** a supplementary onset/downbeat step in gd-maker. See `docs/MUSIC_INTEGRATION.md`.

### 5.2 Generation

- FR-5. Produce a level for the full song length (or a requested excerpt), with level time aligned to song time, including speed changes and the song offset.
- FR-6. Support all eight classic game modes: Cube, Ship, Ball, UFO, Wave, Robot, Spider, Swing. Also support gravity, size (mini), mirror, speed and dual portals, as the validator supports them.
- FR-7. Support core interactive objects: blocks and slabs, spikes and other hazards, jump orbs and pads of each type, dash orbs where supported, and portals. **The exact object subset is an allow-list set at M1**, limited to what the validator models exactly and what has been checked in-game on 2.2091.
  - Excluded for now: dual, mirror and solo portals, and all triggers (not modelled by the simulator, D-005).
  - FR-6's dual and mirror portals therefore wait until the simulator supports them.
- FR-8. Gameplay is driven by a plan derived from the music: section boundaries, intensity, drops/peaks, tempo and accents.
- FR-9. Generation is deterministic for a given (audio hash, analysis version, parameters, seed, model version).
- FR-10. Generated levels must be original. Each level gets a nearest-neighbour similarity score against the training set, and near-copies are rejected or flagged.

### 5.3 User parameters

Initial set. Final names, ranges and semantics are decided during M6 and recorded here.

| Parameter | Meaning | Notes |
|---|---|---|
| `difficulty` | Target difficulty band | Enforced by measured gameplay metrics, not only by a label. Mapping to GD's ratings (Easy … Demon tiers) is TBD (research). |
| `style` | Gameplay character, e.g. sync-focused/flowy vs technical/precision | Exact style axes TBD (research), derived from data. |
| `modes` | Allowed and/or preferred game modes, with optional weights | Must also allow "cube only". |
| `density` | How busy the gameplay is (inputs per beat or second) | Bounded by the difficulty band. |
| `length` | Full song, or a time range | |
| `speed` | Allowed speed range (0.5×–4×) | |
| `seed` | Reproducibility | |
| `decoration` | none / minimal (later) | Must never change gameplay hitboxes. |

### 5.4 Validation

- FR-11. Every generated level is simulated with the pinned game version's physics. The validation report contains:
  - pass/fail;
  - one winning input sequence;
  - furthest progress;
  - death locations and causes;
  - per-input timing tolerance;
  - gameplay metrics (inputs/second, minimum input gap, mode mix, hazard/orb/portal density, repetition).
- FR-12. A level is labelled "playable" only if the validator passes it **and** it uses only validator-supported mechanics **and** it respects the human-playability limits of its difficulty band (`configs/playability_<band>.json`, D-010). For example, for the easy band every required tap must tolerate ≥ 100 ms of timing error. "A path exists" alone is not enough: the first M1 test level passed the simulator but was unplayable in-game.
- FR-13. Measured difficulty and music-sync metrics are reported for every level.

### 5.5 Output and export

- FR-14. Outputs:
  - a GD level string (raw and encoded);
  - at least one file format the developer's game can import. **Decided (D-003):** native 2.209+ `.gdlvl` import. Fallback: direct `CCLocalLevels.dat` write (game closed, backup first);
  - a preview image or animation with the simulated path;
  - a JSON report;
  - a run manifest.
- FR-15. Any save-file write requires the game to be closed and makes a backup first.
- FR-16. Export instructions for the user explain how to hear their song in-game. The options are **TBD (research)**.

### 5.6 Interfaces (later releases)

- FR-17 (R1). A Python API and CLI covering generate, validate, export and inspect.
- FR-18 (R2). A local HTTP API with job status and progress, and a web UI for upload, parameters, progress, synced preview and download.

## 6. Quality and acceptance criteria

| ID | Criterion | Target (provisional; finalised at M2/M5) |
|---|---|---|
| Q1 Playability | Share of delivered levels the validator passes | 100% of levels labelled playable; ≥ 95% of generation attempts produce a playable level after repair or retry |
| Q2 Validator accuracy | Agreement of the validator with in-game outcomes on the in-game test set | No disagreements on the supported object subset |
| Q3 Music sync | Share of required inputs within ± tolerance of a musical event | Tolerance and target set at M3 |
| Q4 Controllability | Measured metric moves monotonically with each control | All controls in §5.3 |
| Q5 Originality | Similarity to nearest training level | Below a threshold set at M4 |
| Q6 Human-likeness | Metric-distribution distance to real levels at the same difficulty | Beats the M3 baseline at M5 |
| Q7 Player judgement | Developer's in-game rubric (synced, fair, fun, readable, right difficulty) | Logged per milestone; must improve from M3 to M6 |
| Q8 Performance | Time from song to level on the developer's machine | Target set after M3; aim for minutes, not hours |

## 7. Non-functional requirements

- NFR-1 Reproducibility:
  - pinned dependencies;
  - scripted dataset builds with manifests;
  - each training or generation run records its config, seed, code commit and data manifest.
- NFR-2 Modularity: clean boundaries between music adapter · planner · generator · validator · exporter · API · UI, each testable with fixtures.
- NFR-3 Cost: runs on the developer's Windows PC. Training fits a consumer GPU or free notebook tiers. Any job over about 2 GPU-hours, any paid compute, or any download over about 25 GB needs the developer's approval.
- NFR-4 Simplicity: no cloud services, containers or databases beyond SQLite until a release needs them.
- NFR-5 Explainability: each level can be traced back to the music features and plan decisions behind it.
- NFR-6 Platform: Windows first (the developer's machine and GD install). Training and data scripts should also run on Linux (Kaggle/Colab).
  - The dev PC (Windows 11 26H2) has **Smart App Control on**. It blocks PyTorch's DLLs `[VERIFIED 2026-11-22 import torch → WinError 4551]`. numpy, librosa, onnxruntime and a locally MSVC-built simulator DLL all load `[VERIFIED 2026-11-22]`.
  - Code that must run locally (adapter, planner, generator, validator, exporter) uses only dependencies proven to load there. PyTorch work runs on Kaggle/Colab.

## 8. Constraints

- **Game version:** pinned target **GD 2.2091, Steam, Windows**: the developer's installed version (exact build to be confirmed in-game at M1).
  - The simulator (gd-levelgen) models **2.2081** physics. Until an in-game parity check passes for a mechanic, simulator verdicts on it are **provisional**, and no level using it is called "playable".
  - Fallback if parity fails: calibrate, or roll back to 2.2081.
  - Record: `docs/RESEARCH.md` D-002.
- **Licences:**
  - sonora's Essentia models are CC BY-NC-SA 4.0, so anything that depends on them is non-commercial unless those models are replaced;
  - gd-levelgen is MIT;
  - dataset levels have no stated licence; use them for research and training only and never redistribute them;
  - song audio is copyrighted; never redistribute it.
- **Game servers:** no automated uploads or bulk crawling of official servers when a public dataset exists. If crawling is ever unavoidable, it must be rate-limited and approved.
- **Sonora:** read-only from this project unless the developer approves a specific change.

## 9. Key risks

| Risk | Mitigation |
|---|---|
| The simulator does not match the game (version drift, unsupported mechanics) | Pin the version. Restrict the generator to validated mechanics. Validate in-game with the developer. |
| The learned model produces sparse or safe levels (as gd-levelgen's did) | Benchmark against the rule-based baseline. Use plan-driven conditioning and metric-targeted decoding. |
| No paired music–level data | Make an explicit M4 decision. Use the plan layer for music, and rhythm proxies from levels. |
| Difficulty labels are noisy | Use measured difficulty metrics, calibrated against official ratings. |
| Compute cost grows | Start tiny. Scale only on measured gains. Approval thresholds (NFR-3). |
| Scope creep into UI or decoration | Milestone gates; decoration is a separate optional pass. |

## 10. Open questions

1. ~~Which GD version and platform does the developer play on?~~ **Answered 2026-11-22:** Steam PC, 2.209x (pinned as 2.2091, D-002). Stable Geode and GDShare are 2.2081-only. We don't need them for now (D-003).
2. ~~Which export route is simplest and safest?~~ **Decided 2026-11-22 (D-003):** native `.gdlvl` import (2.209+), with a `CCLocalLevels.dat` write as fallback. Still open: does the game accept our `.gdlvl`? (M1 test)
3. How should the user's song play in-game? **Provisional (D-008):** a local file plus an unused `k45` ID, with safety rails. To be tested at M1/M3.
4. ~~What time resolution does gameplay need vs sonora?~~ **Answered 2026-11-22 (D-004):** ±20 ms onsets plus downbeats. sonora gives neither; a supplementary step closes the gap.
5. How will music conditioning be learned without paired audio? (M4)
6. Which style axes can actually be measured and learned from the data? (M2/M4)
7. ~~Is `aqi-punks/geometry-dash-levels` recoverable?~~ **Answered 2026-11-22:** it doesn't exist on Hugging Face (no such user or org). yusp48 is the source.
8. Does GD's audio playback start at the same sample as FFmpeg's decode (MP3 encoder delay)? A click-track test at M3.

## 11. Decisions log

| Date | Decision | Record |
|---|---|---|
| 2026-11-30 | The site builds the copied-decoration option first; bare and designed decoration are changed later (developer, after decoration d2 came out all black in the game). A copied result names the rated levels it is built from; copied decoration stays off a public server | `docs/RESEARCH.md` D-021; `playtests/2026-11-30_decoration.md`; ARCHITECTURE "Web tab" |
| 2026-11-30 | New decoration must have colour (developer, on decoration d1 in the game: "there's no colour and the deco isn't really pleasing to the eye"). Every scene is vivid blocks on a dark background or dark blocks on a vivid one: contrast of at least 3 between blocks and background, one of them vivid, background luminance at most 0.32 (was 0.2). Checked in code on every design, whoever made it | `docs/RESEARCH.md` §2.27, D-020; `configs/decoration_d2.json`; `playtests/2026-11-30_decoration.md` |
| 2026-11-30 | Web part started (developer: "start building the web portion of it. extend the sonora frontend website"): a tab in sonora's analysis page with the options (difficulty, modes as a checklist, decoration bare / copied / new, how many levels, and more), output one or more `.gdlvl` files. New decoration is designed from the song's moods and numbers by sonora's free language model (developer's choice), which only chooses; code places and checks every object. It runs on the developer's machine; a hosted site is wanted too but nothing is deployed, and it would offer only bare and new decoration | `docs/RESEARCH.md` D-019, §2.26; `docs/ARCHITECTURE.md` "Web tab", "Decoration d1" |
| 2026-11-22 | Heavy compute (training, bulk simulation) runs on free Kaggle/Colab. The dev PC has no NVIDIA GPU, and Smart App Control blocks PyTorch there. The local pipeline is numpy/librosa plus an MSVC-built simulator core | `docs/RESEARCH.md` D-001 |
| 2026-11-22 | Pin GD 2.2091 (Steam, Windows). The simulator's 2.2081 physics is provisional until in-game parity checks pass | `docs/RESEARCH.md` D-002 |
| 2026-11-22 | Export via native `.gdlvl` import; `CCLocalLevels.dat` write as fallback; no Geode needed for now | `docs/RESEARCH.md` D-003 |
| 2026-11-22 | Close sonora's timing gap with a labelled supplementary onset/downbeat step in gd-maker; an upstream sonora change is only a proposal | `docs/RESEARCH.md` D-004, `docs/MUSIC_INTEGRATION.md` |
| 2026-11-22 | Wrap gd-levelgen's simulator. Verdicts are pass/fail/unknown, with a route check. Dual, mirror, solo and triggers are excluded from generation | `docs/RESEARCH.md` D-005 |
| 2026-11-22 | Vendor gd-levelgen's codec and 2.2081 object tables (MIT). Rebuild the tokenizer later | `docs/RESEARCH.md` D-006, D-007 |
| 2026-11-26 | M5 direction (developer: "Richer gameplay, continue with M5"): music stays in the planner and placement; the learned part supplies obstacle patterns. First slice M5a = a library of chunks cut from real static levels, measured in the simulator | `docs/RESEARCH.md` D-013, §2.18; `docs/MODEL_DESIGN.md` |
| 2026-11-30 | Full copy (developer: "just do full copy"): a copied piece brings the source level's own objects, decoration and colours included; the rectangle version is only what the simulator validates. The rule "no scenery, every object needs a gameplay purpose" (2026-11-26) no longer applies to copied pieces | `docs/M5_REDESIGN.md` §19 "Full copy"; `gdmaker/data/source.py` |
| 2026-11-30 | Copy-mode bars set by the developer: C2 at least 80% of the aimed presses on their hit in every song (was all of them), C4 longest stretch without something to play at most 4 s (was 2.5 s). Ship stretches are copied from real ship sections too; sections of rated levels are pasted without a test of each one, every finished stretch is validated | `docs/M5_REDESIGN.md` §19; `scripts/m5_copy_eval.py` |
| 2026-11-29 | Copy mode (developer: "Go ahead with the copying of level portions instead of generating them"): cube stretches are filled with real sections of rated levels, presses matched to the song's important beats, quiet parts never bare, no two pieces of a level from the same source level. The learned section generator is dropped (run R failed its stop rule) | `docs/RESEARCH.md` D-018; `docs/M5_REDESIGN.md` §18-19; `configs/generate_copy_c1.json` |
| 2026-11-26 | Source levels must be rated and popular (at least 1 star and 10,000 downloads); unrated levels are no longer used. Playability bar for new levels = what Stereo Madness asks (band `sm`: 45 ms per tap, 3 spikes in a row at 1x) | `docs/RESEARCH.md` D-016, §2.22; `configs/playability_sm.json`, `configs/generate_terrain_r1.json` |
| 2026-11-26 | Timing windows are measured along a comfortable way of playing (left-to-right re-timing, press-and-hold in cube mode), not along the search's path. Band `sm` tap limit corrected from 45 ms to 70 ms after measuring the game's own Stereo Madness (tightest tap 71 ms; its triple spikes are 26 units apart) | `docs/RESEARCH.md` D-017, §2.24; `docs/M5_REDESIGN.md` §16; `configs/playability_sm.json` |
| 2026-11-26 | Longer stretches of one real level may be reused, lightly adapted (developer: "Yes, allow stretches"). Terrain mode: runs of consecutive real pieces in their real order and relative heights, on block floors, re-spaced to the music | `docs/RESEARCH.md` D-015, §2.21; `configs/generate_terrain_t1.json` |
| 2026-11-26 | Developer review of RAIZHELL g1: (1) dataset fidelity before novelty; reproducing dataset structures is allowed, with only minor modifications; (2) every generated object must have a gameplay purpose; nothing is placed to fill space. Supersedes the 3-creator rule for placed chunks; model-invented chunks and scenery are off by default | `docs/RESEARCH.md` §2.20, D-014 (revised); `configs/generate_patterns_f1.json` |
| 2026-11-26 | M5b: a small chunk model is trained on Kaggle (private dataset and notebook, developer's OK). Its chunks may be placed if they pass the simulator and share at most half their cells with any real chunk built by fewer than 3 creators | `docs/MODEL_DESIGN.md` "The M5b chunk model"; `configs/generate_patterns_g1.json` |
| 2026-11-26 | Generated levels may only contain real-level chunks that at least 3 creators built independently; rarer chunks are training material only | `docs/RESEARCH.md` D-014; `configs/generate_patterns.json` |
| 2026-11-26 | Generated levels have no stretch longer than about 4 s without something to play (`cube.accents.max_empty_s`); gaps get light obstacles on beats (backlog B-1) | `docs/MODEL_DESIGN.md`, `configs/generate_easy.json` |
| 2026-11-26 | Song pilot ran (289 songs analysed, audio deleted). Real levels follow their songs too weakly to pass the pre-set bar, so no more songs are downloaded. Proposed: music enters through the plan, and the model learns obstacle patterns from static levels (awaiting the developer's confirmation) | `docs/RESEARCH.md` §2.16, D-013 |
| 2026-11-25 | M3 passed. Baseline = accent placement + build-up/drop rule (v3). Backlog B-1: no long empty stretches | `docs/ROADMAP.md`, `playtests/2026-11-23_m3_generated.md` |
| 2026-11-23 | Music sync tolerance: every required tap's timing window contains its beat, and the median window-centre offset is ≤ 50 ms | `docs/RESEARCH.md` D-012 |
| 2026-11-22 | Easy band also limits flying-section gaps (ship ≥ 2.0 after the M2 playtest, UFO ≥ 2.5, wave ≥ 3 blocks) and densities (orbs+pads ≤ 0.93/s, portals ≤ 1.17/s). A flying column narrower than the player is a proven "fail" | `docs/RESEARCH.md` D-011, §2.11 |
| 2026-11-22 | "Playable (easy)" also requires the easy-band limits: every required tap ≥ 100 ms; plain-jump spike runs ≤ 1/2/3 at 0.5×/1×/2×+; speeds 0.5–2×; ≤ 10 mode changes | `docs/RESEARCH.md` D-010, §2.10; `configs/playability_easy.json` |
