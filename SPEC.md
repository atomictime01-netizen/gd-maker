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
| 2026-11-22 | Heavy compute (training, bulk simulation) runs on free Kaggle/Colab. The dev PC has no NVIDIA GPU, and Smart App Control blocks PyTorch there. The local pipeline is numpy/librosa plus an MSVC-built simulator core | `docs/RESEARCH.md` D-001 |
| 2026-11-22 | Pin GD 2.2091 (Steam, Windows). The simulator's 2.2081 physics is provisional until in-game parity checks pass | `docs/RESEARCH.md` D-002 |
| 2026-11-22 | Export via native `.gdlvl` import; `CCLocalLevels.dat` write as fallback; no Geode needed for now | `docs/RESEARCH.md` D-003 |
| 2026-11-22 | Close sonora's timing gap with a labelled supplementary onset/downbeat step in gd-maker; an upstream sonora change is only a proposal | `docs/RESEARCH.md` D-004, `docs/MUSIC_INTEGRATION.md` |
| 2026-11-22 | Wrap gd-levelgen's simulator. Verdicts are pass/fail/unknown, with a route check. Dual, mirror, solo and triggers are excluded from generation | `docs/RESEARCH.md` D-005 |
| 2026-11-22 | Vendor gd-levelgen's codec and 2.2081 object tables (MIT). Rebuild the tokenizer later | `docs/RESEARCH.md` D-006, D-007 |
| 2026-11-26 | Generated levels have no stretch longer than about 4 s without something to play (`cube.accents.max_empty_s`); gaps get light obstacles on beats (backlog B-1) | `docs/MODEL_DESIGN.md`, `configs/generate_easy.json` |
| 2026-11-26 | Song pilot ran (289 songs analysed, audio deleted). Real levels follow their songs too weakly to pass the pre-set bar, so no more songs are downloaded. Proposed: music enters through the plan, and the model learns obstacle patterns from static levels (awaiting the developer's confirmation) | `docs/RESEARCH.md` §2.16, D-013 |
| 2026-11-25 | M3 passed. Baseline = accent placement + build-up/drop rule (v3). Backlog B-1: no long empty stretches | `docs/ROADMAP.md`, `playtests/2026-11-23_m3_generated.md` |
| 2026-11-23 | Music sync tolerance: every required tap's timing window contains its beat, and the median window-centre offset is ≤ 50 ms | `docs/RESEARCH.md` D-012 |
| 2026-11-22 | Easy band also limits flying-section gaps (ship ≥ 2.0 after the M2 playtest, UFO ≥ 2.5, wave ≥ 3 blocks) and densities (orbs+pads ≤ 0.93/s, portals ≤ 1.17/s). A flying column narrower than the player is a proven "fail" | `docs/RESEARCH.md` D-011, §2.11 |
| 2026-11-22 | "Playable (easy)" also requires the easy-band limits: every required tap ≥ 100 ms; plain-jump spike runs ≤ 1/2/3 at 0.5×/1×/2×+; speeds 0.5–2×; ≤ 10 mode changes | `docs/RESEARCH.md` D-010, §2.10; `configs/playability_easy.json` |
