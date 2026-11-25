# RESEARCH — evidence base

The index of what we know, how we know it, and what we decided. Detailed notes, with commands, outputs and file:line citations, are in `docs/research/`:

| Topic | Detail file | MASTER_PROMPT § |
|---|---|---|
| sonora: contract, runs, time-resolution gap, Resonance Run | [research/sonora.md](research/sonora.md) | 3.1 |
| Level datasets | [research/datasets.md](research/datasets.md) | 3.2 |
| gd-levelgen (codec, tables, simulator, tests) and gdforge | [research/gd-levelgen.md](research/gd-levelgen.md) | 3.3, 3.3b |
| Game version, export routes, song in-game, GDDocs, ethics | [research/game-version-and-export.md](research/game-version-and-export.md) | 3.4, 3.5 |
| Literature | [research/literature.md](research/literature.md) | 3.6 |

**Labels:**
- `[VERIFIED <date> <how>]`: we ran it or read it.
- `[REPORTED <source>]`: a README, paper or page says so.
- `[ASSUMPTION]`: a hypothesis, with how it will be tested.

M0 research ran on 2026-11-22.

---

## 1. Environment (the developer's PC)

| Fact | Label |
|---|---|
| Windows 11 26H2 (build 26300), Intel Core Ultra 5, 15.5 GB RAM, ~200 GB free, Intel integrated graphics only (no CUDA) | `[VERIFIED 2026-11-22 CIM queries]` |
| Python 3.12.10 via `py -3.12`; ffmpeg on PATH; Git installed; no WSL | `[VERIFIED 2026-11-22]` |
| **Smart App Control (SAC) is on.** It blocks `torch 2.15.0+cpu` (`torch_python.dll`, WinError 4551) in both gd-maker's and sonora's venvs | `[VERIFIED 2026-11-22]` |
| numpy, scipy, numba/llvmlite, librosa, onnxruntime, soundfile, soxr, scikit-learn, transformers and Pillow all load under SAC | `[VERIFIED 2026-11-22 import tests]` |
| **MSVC Build Tools 2022 are installed** (`cl` 14.44, not on PATH). A locally built, unsigned simulator DLL passes gd-levelgen's 103 C++-core tests | `[VERIFIED 2026-11-22; research/gd-levelgen.md §2.3]` |
| **SAC lets that DLL load only when the MSVC linker wrote it outside OneDrive** (`%LOCALAPPDATA%`, `%TEMP%`). Built inside the OneDrive-synced project folder → WinError 4551. Any copy of a DLL (even of a loadable one) → WinError 4551. The first load right after a build may be refused while a retry seconds later works | `[VERIFIED 2026-11-22 M1: four locations tested]` |
| Why SAC behaves like this | `[ASSUMPTION]` SAC trusts files whose origin claim says a signed tool (the linker) wrote them; copying and OneDrive sync lose that claim, and new files are checked asynchronously. Re-test after Windows updates; the Python engine stays as a fallback |
| Python's `urllib` fails TLS verification for some hosts on this PC (`CERTIFICATE_VERIFY_FAILED`); `truststore` fixes it | `[VERIFIED 2026-11-22]` |

**Consequence:** the local pipeline can use numpy/librosa plus an MSVC-built simulator core. PyTorch (training, and sonora's CLAP) runs on Kaggle/Colab (decision D-001).

---

## 2. Findings by briefing item

### 2.1 sonora (§3.1) → [research/sonora.md](research/sonora.md)

- **Headless entry point works.** `analyse_file.py --mode deep|quick` produced `result.json` with `"schema": "sonora.analysis/1"` and 26 top-level keys. All 18 runs (2 CC tracks + 1 synthetic, both modes, repeats) succeeded, taking 21–69 s each. `[VERIFIED 2026-11-22]`
- **CLAP doesn't matter for gameplay.** CLAP (torch) is skipped cleanly under SAC, and no beat, loudness, section or event field depends on it. `[VERIFIED code read clap.py:40-48 + runs]`
- **Quick mode returns no sections and no events.** Use deep mode only. `[VERIFIED fixtures]`
- **Time resolution.** All DSP uses 23.22 ms frames.
  - `beats` are frame-quantised.
  - `loudness_curve` has a 0.1 s hop over 3 s windows.
  - `timeline` is 6 s / 3 s.
  - `sections` sit on a 0.5 s grid.
  - **No per-onset times or downbeats are exported**, although both are computed internally (`features.py:250, 275-277`).

  `[VERIFIED code read]`
- **Measured accuracy** (synthetic 128 BPM track with ground truth) `[VERIFIED scripts/measure_sonora_timing.py]`:
  - Beats are on average **+17.6 ms late**; only 61% fall within ±20 ms.
  - `bpm` is lag-quantised (129.2 for 128).
  - The drop at 23.0 s was missed.
  - On the real tracks, beats lag onsets by a median +17 to +23 ms.
- **Fix measured.** A fine-hop onset pass (5.8 ms) plus snapping beats to onsets gives 98% of beats within ±20 ms. → decision D-004.
- **Quirks:** a false `dynamic_drop` near 3.0 s on quiet openings (`structure.py:230`), and three different loudness-curve time anchors inside sonora. `[VERIFIED]`
- **Resonance Run prior art** was read and summarised for the planner. See [MUSIC_INTEGRATION.md §7](MUSIC_INTEGRATION.md).
- **Licence:** the Essentia models are CC BY-NC-SA 4.0 (non-commercial), and sonora itself says so in `disclosures`. `[VERIFIED result.json disclosures]`

### 2.2 Datasets (§3.2) → [research/datasets.md](research/datasets.md), [DATASET.md](DATASET.md)

- **`aqi-punks/geometry-dash-levels` does not exist**, and neither does an `aqi-punks` user or org. `[VERIFIED 2026-11-22 HF API, authenticated + anonymous]`
- **yusp48 overview** `[VERIFIED]`:
  - Record counts confirmed: 330,925 and 53,183, with 344,220 unique levels combined.
  - Schema differences confirmed, plus three more.
  - Encoding confirmed on 7,399 levels: urlsafe base64 of gzip, with zero exceptions.
- **yusp48 metadata problems** `[VERIFIED]`:
  - 2024 booleans (`demon`, `auto`, …) are always false.
  - `objects` is 0 or capped at 65,535.
- **Composition** `[VERIFIED]`:
  - 76% of objects in rated levels are decoration; orbs, pads and portals are ~0.5%.
  - Only ~12.5% of rated levels pass a conservative "simulator models this exactly" screen (~4% of 2.2-era levels).
  - Dual portals appear in 29% of rated levels.
- No alternative dataset beats yusp48. No level dataset has a licence. `[VERIFIED cards]`

### 2.3 gd-levelgen (§3.3) → [research/gd-levelgen.md](research/gd-levelgen.md)

- **Commit 9496709, MIT.**
- **Tests on Windows / Python 3.12:**
  - 79 passed and 103 C++ tests skipped without a compiled core.
  - With an MSVC-built core: **182 of 202 pass**.
  - The 20 torch tests can't load under SAC.

  `[VERIFIED 2026-11-22]`
- **Corrections to the briefing** `[VERIFIED code read]`:
  - **Dual mode is not simulated**, despite the README: `collide.py` `UNSUPPORTED_TYPES`, `gdsim.cpp`.
  - **Mirror and solo portals are silently ignored.**
  - The key table has 517 rows but 516 distinct keys, and lacks keys 2–9, 29, 32, 36 and 54.
  - `re/physics_spec.md` is left out of the repo on purpose.
  - `gd_save.py` is WSL-only (`wslpath`).
  - The "import mod" is part of the replay mod (Geode 5.11.1 / GD 2.2081).
- **Simulator probe on 6 hand-built levels** `[VERIFIED scripts/m0_sim_probe.py; tests/fixtures/levels/m0_*.txt]`:
  - All verdicts were correct once the search wasn't pruned.
  - The C++ core is 9–43× faster than Python. A ship section took 17 s in C++; the Python run was stopped at 120 s.
  - **Search cap matters:** at the README's cap of 256 states, two passable levels were reported as failing. A pruned "fail" must count as *unknown*.
  - **"Pass" means alive at the goal, not "took the intended route".** The search found shortcuts around portals. Our validator must check the planned route.
- **Constants** `[VERIFIED from objects_2.2081.json and sim code]`:
  - Object IDs for all orbs, pads and portals are tabulated in [research/gd-levelgen.md §4](research/gd-levelgen.md).
  - x-speeds: 251.16 / 311.58 / 387.42 / 468.0 / 576.0 units/s for 0.5×/1×/2×/3×/4×.
  - 240 Hz steps.
- **gdforge (§3.3b)** `[VERIFIED code read]`:
  - It writes a 17-key `.gmd` with an uncompressed `k4`.
  - It copies audio byte-for-byte to `%LOCALAPPDATA%\GeometryDash\<id>.mp3`, overwriting any existing file.
  - It has no simulator.
  - Its 311.58 units/s matches gd-levelgen exactly. Its gravity and orb impulse are 2–4% low, but its jump arc is within 1%.

### 2.4 Game version and export (§3.4) → [research/game-version-and-export.md](research/game-version-and-export.md)

- **The developer plays Steam PC "2.209"** `[VERIFIED developer answer 2026-11-22]`. The current Steam build is very likely **2.2091**, a hotfix whose note says "Fixed input so it matches 2.208" `[REPORTED Steam news API]`. Exact build to be confirmed in-game.
- **No physics, object-ID or level-string changes are listed in 2.209/2.2091.** `[REPORTED official notes]`
  - The Geode bindings diff shows one new gameplay-side class (a Progress trigger, ID unknown). `[VERIFIED bindings diff]`
  - The save dictionary gained keys `k126`–`k156`, and the binary version went 47 → 51. `[REPORTED/VERIFIED via gmdkit code]`
  - **Physics parity with 2.2081 is unproven.**
- **Export routes on 2.209x** `[REPORTED; partly VERIFIED by code read]`:
  - **Native My Levels → Import/Export of `.gdlvl`** exists, with no mod needed. The file is `base64url(gzip(plist))`. Whether the game accepts a file written by us is **untested**.
  - **`CCLocalLevels.dat` write** with the game closed works in principle.
  - GDShare (`.gmd`) and gd-levelgen's import mod are **2.2081-only**, and stable Geode is 2.2081-only. Geode 6 betas support 2.2091.
- **Rollback to 2.2081** is possible only by hand (Steam console `download_depot`). The manifest ID couldn't be verified, and no beta branch was found. `[REPORTED]`
- **Libraries:** gmdkit (MIT, Python ≥ 3.12, maintained) reads and writes `.gdlvl` and 2.209 save fields. gd.py is archived. `[VERIFIED PyPI/GitHub metadata + code read]`

### 2.5 Song in-game (§3.4)

- Levels reference audio by `k8` (official song) or `k45` (custom: Newgrounds, or music library at ≥ 10,000,000). Song time = level time + `kA13`. `[REPORTED GDDocs; VERIFIED gd-levelgen music.py]`
- **Options:**
  - A: a local file plus an unused custom ID (gdforge style);
  - B: the Jukebox/NONG Geode mod (not yet released for 2.2091);
  - C: a `.gmd2` bundle (not usable);
  - D: an official or library song (for timing tests);
  - E: Newgrounds upload.
- See decision D-008.

### 2.6 Format references (§3.5)

- **GDDocs** is archived (5 Jan 2026), MIT, last commit a50d30b (2025-10-02). It **predates 2.208 and 2.209**: use it for level-string, header and save encodings, and cross-check 2.2-era keys against gd-levelgen's 2.2081 tables and gmdkit. `[REPORTED/VERIFIED git clone]`

### 2.7 Literature (§3.6) → [research/literature.md](research/literature.md)

- **IDs:** all seven IDs resolve and match.
  - 2311.13687's real title is "Beat-Aligned Spectrogram-to-Sequence Generation of Rhythm-Game Charts".
  - 2607.09095 exists (Zhang, Hsueh, Ikeda; ICMR '26).
  - Mapperatorinator is a README only (~219M params, ~5,700 GPU-hours).

  `[REPORTED arXiv/GitHub]`
- **Beat-relative time is important.** Triplet F1 was 59.2 beat-aligned vs 9.2 without, in 2311.13687. `[REPORTED]`
- **Placement vs choice.** DDC splits *where* events go from *what* goes there. Our music analysis already supplies "where", so learn only "what". `[REPORTED + ASSUMPTION]`
- **No music-game paper tests playability in-game.** MarioGPT's agent completed 88.4% of levels; MILP repair took Zelda from 24.3% to 100% playable. GD physics is a trajectory problem, so repair = local search against the simulator. `[REPORTED + ASSUMPTION]`

### 2.8 M1 findings (2026-11-22)

- **Reference `.gdlvl` decoded** `[VERIFIED decode with gdmaker.export.read_gdlvl]`. This is a 2.209x in-game export: the gdlvl.js sample, gzip OS byte 0x0a.
  - **Plist:** kCEK=4, k2 (s), k4 (s, encoded level string), k101 (s, 20 zeros), k13 (true), k21=2, k80 (i), k156 (s, list with a unix time), k50=51, k48 (i), kI1–kI3 (r), kI5 (i), kI6 (dict of 14 "0" strings).
  - **New-level header** has kA32=1 and kA39=1, plus about 30 other kA flags.
  - **Every object carries key 155**, which is `m_mainColorKeyIndex` in the key table, so cosmetic.
  - Our writer copies this structure minus k156 (unknown meaning). Whether the game accepts it is still untested.
- **gmdkit 1.0.1 reads our `.gdlvl` files** (name, song ID and binary version come back correctly). `[VERIFIED tests/test_gdlvl.py]`
- **Editor snapping** `[VERIFIED 250 rated levels, yusp48 2026 shard 00020]`:
  - pads sit at y mod 30 = 2 (yellow, pink), 2.5 (red), 3 (blue);
  - half spikes at 6, small spikes at 9;
  - all other gameplay objects at 15 (the cell centre).
- **M1 test level** (cube → ship → ball → UFO → wave → cube; 3 orb types, 2 pad types, 3 speeds):
  - the simulator passes it on the planned route, with all 13 transitions in order;
  - C++ engine, frontier cap 4000 (reached in the flying sections, but a pass is a pass), 56–76 s;
  - about 26 s of game time.

  `[VERIFIED scripts/make_m1_test_level.py; provisional physics (D-002)]`
- **Real-level codec round trip:** see §5.

### 2.10 Human playability: M1 playtest and the easy-band study (2026-11-22)

- **Playtest** ([playtests/2026-11-22_m1_test.md](../playtests/2026-11-22_m1_test.md)):
  - **Import works in-game.** Native `.gdlvl` import accepted our file (D-003 confirmed). `[VERIFIED developer]`
  - **The first test level was not humanly playable.** The simulator's path relied on inputs with 12 ms and 21 ms windows (search precision is 4.2 ms).
  - **The yellow pad behaves the same in the game and the simulator.** Running onto it with no input dies on the third spike after it, as the developer saw. That is first in-game evidence for physics parity, for the yellow pad and the cube jump. `[VERIFIED developer + replay]`
- **Timing-window method** (`gdmaker/playability.py`):
  - **How:** for each press, try every start tick between the neighbouring presses, starting from saved states. The window is the widest contiguous survivable range; a press is optional if leaving it out also survives.
  - **Limitations** `[ASSUMPTION; M2 work]`:
    - it judges one press at a time;
    - in rapid-press modes (UFO, ship, wave) single presses look optional, so those sections are not really checked yet;
    - a two-input alternative (an orb used instead of a plain jump) is not considered.
- **Obstacle table** (`scripts/m2_obstacle_table.py`, `runs/m2_obstacle_table/20261122-215719`; simulator, provisional physics) `[VERIFIED]`. Narrowest required window in ms; "auto" = no input needed:

  | Obstacle (cube, flat run-up) | 0.5× | 1× | 2× | 3× |
  |---|---|---|---|---|
  | 1 spike | 196 | 238 | 271 | 279 |
  | 2 spikes | 75 | 142 | 196 | 213 |
  | 3 spikes | impossible | 46 | 117 | 150 |
  | 4 spikes | impossible | impossible | 42 | 83 |
  | yellow pad + 2 spikes right after | auto | auto | auto | auto |
  | yellow pad + 4 spikes 3 blocks after (first M1 level) | impossible | 50 | auto | auto |
  | pink pad + 1 spike right after | auto | auto | auto | auto |
  | yellow orb (row 1, 1 block before) + 3-block platform | — | 162 | — | — |
  | step up 1 / 2 blocks | 379 / 208 | 392 / 242 | 396 / 254 | 383 / 229 |

  - A plain yellow pad at 1× lands the cube 5.5 blocks after the pad.
  - A yellow orb over 3–4 spikes gives no more slack than a plain jump (29–100 ms).
- **Real-level study** (`scripts/m2_playability_study.py`, `runs/m2_playability_study/20261122-214408`; 4 shards of `2026_50k_rated`; 57 easy and 155 normal levels, plus 150-level samples of each harder band) `[VERIFIED]`:
  - **Speeds used by easy levels:** 0.5× 90%, 1× 63%, 2× 26%, 3×/4× 18%.
  - **Modes used by easy levels:** ship 93%, cube 79%, UFO 60%, ball 58%, robot 37%, wave 35%, spider 32%, swing 0%.
  - **Mode changes:** median 5, 90th percentile 10 (easy) vs 27 (demon).
  - **Longest plain-jump spike run in cube sections (easy):** median 1 spike (119 ms).
    - The upper tail (5–22 "spikes") is noise: the structural metric cannot tell spikes the player must jump from spikes under a block path.
  - **Timing windows on real easy levels:**
    - median 171 ms, 25th percentile 96 ms (77 inputs);
    - normal: 192 / 117 ms (263 inputs).
    - These are a lower bound on human slack.
  - **Simulator coverage of real rated levels is poor.** Only 19 of 57 easy levels qualify (dual, gameplay triggers and approximated movers exclude the rest). Of those, 2 pass, 7 fail and 10 are "unknown".
    - The fails on rated (so completable) levels point at simulator gaps or our filters. `[ASSUMPTION: to investigate at M2]`
- **Decision D-010 (easy-band limits)** → `configs/playability_easy.json`:
  - every required tap tolerates ≥ 100 ms;
  - plain-jump spike runs: ≤ 1 at 0.5×, ≤ 2 at 1×, ≤ 3 at 2×/3×;
  - speeds 0.5×/1×/2×;
  - ≤ 10 mode changes;
  - swing excluded.

  **Evidence:** above. **Revisit if:** playtests show 100 ms is too tight or too loose, or once flying-mode limits exist.
- **M1 test level v2** satisfies these limits: required taps 142–925 ms, route 13/13, 26 s.
  - **Developer completed it in about 10 attempts, nothing unfair; most deaths were in the (new to them) wave section.** `[VERIFIED developer playtest 2026-11-22]`
  - First evidence that the 100 ms easy rule produces fair levels.
  - The 14 objects it uses are marked `playtest-ok` in the allow-list.

### 2.11 M2: metrics vs difficulty, flying modes, validator behaviour (2026-11-22)

- **Metrics follow the star ratings** (`scripts/m2_difficulty_metrics.py`, `runs/m2_difficulty_metrics/20261122-222458`; all 4,113 rated non-platformer levels in 4 shards of `2026_50k_rated`; structure only) `[VERIFIED]`:

  | Metric (`gdmaker.metrics.summary`) | Spearman ρ vs stars | AUC easy+normal vs 6★+ | Median easy → demon |
  |---|---|---|---|
  | mode changes | 0.59 | 0.89 | 5 → 25 |
  | share of the level at 3×/4× speed | 0.55 | 0.82 | 0 → 0.54 |
  | portals per second (mode, gravity, size, speed) | 0.51 | 0.85 | 0.39 → 1.54 |
  | orbs + pads per second | 0.50 | 0.86 | 0.29 → 1.82 |
  | hazards per second | 0.49 | 0.87 | 5.3 → 34.5 |
  | objects per second (all, incl. decoration) | 0.38 | 0.73 | 398 → 845 |
  | longest plain-jump spike run (cube) | 0.20 | 0.71 | 1 → 5 |
  | tightest ship / wave / UFO gap (blocks) | −0.25 / −0.30 / −0.24 | (tighter = harder) | 2.5 → 1.0 / 3.3 → 1.6 / 3.0 → 1.6 |
  | duration | 0.23 | 0.58 | 64 s → 73 s |

  This meets M2 exit criterion 2: the metrics have a documented, monotone relationship with official difficulty.
  - **Gap:** no single metric separates bands cleanly (AUC ≤ 0.89).
  - **Noise in the counts:** they include hazards and solids the player never touches (no route information).
  - **Noise in the flying gaps:** low percentiles are 0 where portals are decorative or free-mode `[ASSUMPTION]`.
- **Rejected: coarse-input-grid check for flying modes** `[VERIFIED 2026-11-22]`.
  - **The idea:** "the level passes when the input may only change every 100 ms, at any alignment".
  - **What happened:** it passed everything, including the unplayable v1 section and a 46 ms triple spike.
  - **Why:** holding the button makes the cube jump again the moment it lands, so jumps happen at physics-timed moments regardless of the input grid.
  - **Instead:** flying modes are judged structurally (tightest gap per section, `gdmaker.metrics.flying_gaps`).
- **Why the simulator fails real easy rated levels** (`scripts/m2_sim_failures.py`; 21 replayable failures) `[VERIFIED replay; interpretation ASSUMPTION]`:
  - the killing object was a **solid in a group** (key 57, i.e. moved by triggers) in 14/21, and several die within the first 3 blocks;
  - 2/21 were solids rotated by non-90° angles, which the simulator drops but 2.2 levels can keep;
  - 4 were killed by a solid far above the player, again moving blocks.

  None of these mechanics occur in generated levels (no groups, triggers or odd rotations). This limits real-level timing data, not our validator.
- **Determinism of verdicts** `[VERIFIED 2026-11-22]`. The search is bounded by ticks and its state cap, but its `time_limit` is wall-clock time. With another job loading all cores, the M1 level's verdict at a 120 s limit flipped from pass to "unknown" (max_x 5567 / 5401 / 5484 on three runs). The validator now uses a 900 s safety stop, and a timeout is always "unknown", never "fail".
- **Structural impossibility.** In a flying section, a column whose largest opening is smaller than the player's hitbox (30 units; wave 20, spider 27 `[VERIFIED gd-levelgen physics.py:31]`) makes the level impossible. The validator uses this to turn an inconclusive search into "fail" (the blocked ship tunnel VT7).
- **D-011 (easy band, extended)** → `configs/playability_easy.json`:
  - flying sections must keep a gap of at least ship 2.5 / UFO 2.5 / wave 3 blocks (easy medians);
  - orbs+pads ≤ 0.93 per second and portals ≤ 1.17 per second (easy 90th percentiles).
- **Validator test set** (`scripts/make_m2_validator_set.py`, `artifacts/m2/`): 8 short levels with predictions from `validate()`, saved to `artifacts/m2/predictions.json` before the developer plays them (blind):
  - 2 playable (easy): VT1, VT5;
  - 3 passable but not easy: VT2 triple spikes, VT6 2-block ship squeeze, VT8 2-block wave squeeze;
  - 3 impossible: VT3 quad spike, VT4 wall, VT7 blocked ship.

  **In-game results (2026-11-22): 8/8 agree on possible vs impossible.** On the difficulty band, VT6 (2-block ship squeeze) felt super easy, so the easy ship limit was lowered to 2.0 blocks (D-011 revised); VT2 triple spikes was borderline ("easy but needed timing"). `[VERIFIED developer playtest, playtests/2026-11-22_m2_validator_set.md]`
  - **Bonus:** real 2.209x exports of our levels show the game keeps our header and objects unchanged (it drops `k80` and adds `k95`/`k34` play data).

### 2.12 M3: song → level, rule-based baseline (2026-11-23)

- **Pipeline:** `scripts/generate_level.py`. ARCHITECTURE "Generation pipeline" and MODEL_DESIGN "The M3 baseline" describe it.
- **Template calibration in the simulator** `[VERIFIED 2026-11-23 gdmaker.generate.templates.calibrate]`. Press point = centre of the widest window, as x offset from the anchor; window width in brackets:

  | Template | 0.5× | 1× | 2× |
  |---|---|---|---|
  | spike | −52 (196 ms) | −67 (238 ms) | −86 (271 ms) |
  | double | — | −52 (142 ms) | −71 (196 ms) |
  | step | −76 (379 ms) | −91 (392 ms) | −110 (396 ms) |
  | orb_up | — | +0.4 (162 ms) | +3.3 (138 ms) |
  | pad_over (launch point, no press) | −26 | −26 | −26 |

- **Five songs, seed 0, easy band, 1×** (`artifacts/generated/*_s0/report.json`) `[VERIFIED 2026-11-23]`:

  | Song | Length | BPM (fitted) | Plan | Validation (full level, planned route) | Required taps on the beat | Median / max offset | Repairs | Time |
  |---|---|---|---|---|---|---|---|---|
  | RAIZHELL "Faster Phonk" (NCS) | 127 s | 122.95 | 7 segments, 3 ship | playable (easy), route ✔ | 43/43 | 2.8 / 27.7 ms | 0 | 17 min |
  | Werq (K. MacLeod) | 162 s | 124.53 | 8 segments, 3 ship | playable (easy), route ✔ | 74/74 | 2.9 / 82.1 ms | 0 | 19 min |
  | Volatile Reaction (K. MacLeod) | 165 s | 154.27 | 8 segments, 3 ship | playable (easy), route ✔ | 69/69 | 2.8 / 4.4 ms | 0 | 20 min |
  | Synthetic 128 | 40 s | 127.6 | 3 segments, 1 ship | playable (easy), route ✔ | 19/19 | 3.1 / 4.3 ms | 0 | 5 min |
  | Pixelland (K. MacLeod) | 234 s | 114.84 | 12 segments, 5 ship (10 mode changes = the limit) | playable (easy), route ✔ | 127/127 | 2.8 / 35.0 ms | 0 | 25 min |

- **Sync metric** (`gdmaker/sync.py`): a tap is "on the beat" when the beat lies inside its timing window. The ~3 ms median offset is the residue of calibrating at the anchor block. The 80 ms outliers in Werq are taps right after a landing (the previous template narrows the window from one side); they are still on the beat.
- **Caveats:**
  - all of this is in FFmpeg-decoded song time; whether GD's audio starts at the same sample is untested (ROADMAP R11);
  - "playable" uses the 2.2081 simulator plus the easy limits, so a human playtest is still needed (M3 exit criterion 3);
  - ship sections are deliberately simple (wide corridors).
- **In-game, 2026-11-23** `[VERIFIED developer]`:
  - with `install_song.py` having copied the audio to `%LOCALAPPDATA%\GeometryDash\<id>.mp3` and the level's `k45` set to that ID, the imported level plays the user's song on 2.209x. This confirms **D-008 option A**; without the file there is no song;
  - the ship section starting on the climax was noticed;
  - beat sync couldn't be judged in sparse levels.
  - A **blind sync check** (`scripts/make_sync_check.py`): self-playing pad levels on the synthetic 128 BPM track at −60/−30/0/+30/+60 ms, under shuffled labels.
    - **Result 2026-11-25:** all five felt the same `[VERIFIED developer]`. So any GD audio offset is not perceptible at gameplay scale, and no correction is applied.
    - **RAIZHELL version, 2026-11-25:** the developer's tentative pick was B = 0 ms, our unshifted beat times, while still saying "they all feel the same" `[VERIFIED developer]`.
    - **Lesson:** on a constant pulse every placement "sounds in time". Sync is felt through rhythm patterns, so the next generator change follows accents and busy/quiet parts instead of a fixed stride.
- **Bug found and fixed:** relative audio paths broke the sonora call (sonora runs from its own folder). Audio paths are now resolved to absolute.

### 2.13 Musicality v2: obstacles on the music's accents (2026-11-25)

- **Why:** the developer found the v1 levels "too simple, the spikes might have been random". The blind sync checks showed the timing itself was right (B = 0 ms picked on RAIZHELL), so the problem was *where* obstacles go, not *when*.
- **Change** (`gdmaker.generate.baseline.cube_segment_accents`, `configs/generate_easy.json` → `cube.accents`):
  - **Candidates:** beats and half-beats with a real hit (onset strength ≥ 0.12, full band or kick).
  - **Score:** onset strength + 0.6 × kick + downbeat bonus − offbeat penalty.
  - **Order and density:** strongest first. The local density target grows from 0.1 to 0.9 taps/s with (loudness and busyness)².
  - **Templates:** big downbeat hits get a step or orb; offbeats get only single spikes.
  - **Repeats:** a section sonora marks as a repeat (same cluster) reuses its pattern.
- **Result on RAIZHELL** (`artifacts/generated/raizhell_v2_s0`) `[VERIFIED 2026-11-25]`:

  | | v1 (fixed stride) | v2 (accents) |
  |---|---|---|
  | required taps | 43 | 29 |
  | taps on a detected hit (strength ≥ 0.12) | 19 (44%) | **29 (100%)** |
  | mean hit strength at the taps | 0.10 | 0.25 |
  | offbeat targets | 0 | 5 |
  | obstacles per cube section (intro, loud, loud, outro) | 7, 16, 12, 9 | 6, 11, 10, 3 |
  | validation | playable (easy) | playable (easy) |
  | sync (taps whose target is inside the window) | 43/43, median 2.8 ms | 29/29, median 3.1 ms |

  More than half of v1's taps fell where nothing happens in the music, which explains the "random" feel.
- **Environment finding** `[VERIFIED 2026-11-25]`: Smart App Control started blocking the simulator DLL that had loaded for two days (WinError 4551, three attempts).
  - Generation then silently ran on the Python engine, and the ship sections timed out ("unknown"; first v2 attempt, 2,790 s).
  - Rebuilding with `scripts/build_simcore.ps1` fixed it at once.
  - `generate_level.py` now refuses to run without the C++ core (unless `--allow-slow`), and reports label timeouts correctly.

### 2.14 Build-ups and drops (2026-11-25)

- **Playtest of RAIZHELL v2:** "more musical", but the first ship started at the start of the build-up (0:16, sonora's section boundary) instead of at the drop. The other two ship starts were right. `[VERIFIED developer]`
- **Fix** (`gdmaker.plan.refine_drops`, config `drop_refine`):
  - when a ship segment opens ≥ 0.15 quieter than its plateau (75th percentile of loudness), the ship starts where loudness first reaches the plateau, minus 1.5 s (half of sonora's 3 s window, timed at its end), on a downbeat;
  - the build-up stays cube.
  - On RAIZHELL it flags only the first ship: 0:16.4 → 0:24.1.
- **RAIZHELL v3** (`artifacts/generated/raizhell_v3_s0`): playable (easy); 34/34 required taps on their hit; median offset 3.0 ms. Developer: "seems good" (2026-11-25).
- **v3 on the other four songs** (seed 0; `artifacts/generated/*_v3_s0`) `[VERIFIED 2026-11-25]`:

  | Song | Validation | Taps on their musical hit | Median / max offset | Time |
  |---|---|---|---|---|
  | Werq v3 | playable (easy), route ✔ | 26/26 | 2.6 / 4.4 ms | 22 min |
  | Volatile Reaction v3 | playable (easy), route ✔ | 36/36 | 2.8 / 4.5 ms | 20 min |
  | Synthetic 128 v3 | playable (easy), route ✔ | 15/15 | 1.2 / 21.9 ms | 3 min |
  | Pixelland v3 | playable (easy), route ✔ | 84/84 | 3.0 / 5.6 ms | 23 min |

### 2.15 M4: dataset v0 and the moving-obstacle problem (2026-11-25)

- **Pipeline built:** `gdmaker/data/filters.py` (flags), `gdmaker/data/extract.py` (gameplay-only records, canonical objects, song-time mapping), `scripts/build_dataset.py` (splits by creator, manifest). Details and numbers: DATASET.md §11.
- **Finding:** of 4,113 rated levels, only **53 (1.3%) have fully static gameplay**.
  - The median rated level has 45–49% of its collidable objects driven by position-changing triggers.
  - Dual appears in 32% of levels.
  - `[VERIFIED data/processed/v0/stats.json + 400-level probe]`
- **Implication:** clean training data must come mostly from the older `2024_300k` subset (36% static in the M0 probe), or from recovering moved positions with the trigger engine.
- **Song pairing scale:** D-013.

### 2.16 M4 song pilot: do real levels line up with their songs? (2026-11-26)

Script: `scripts/m4_song_pilot.py` (steps `select`, `urls`, `fetch`, `align`). Approved by the developer on 2026-11-25 with hard limits (300 songs, one lookup per 4 s, audio deleted after analysis).

- **What ran** `[VERIFIED 2026-11-26 data/songs/pilot/*.json(l)]`:
  - 300 most-used custom songs among usable v0 levels (no dual, at most 20% of obstacles moved by triggers), covering 348 levels.
  - 300 link lookups on RobTop's server, 4 s apart: 289 songs still downloadable, 11 gone from Newgrounds.
  - 289 songs downloaded one at a time (2.05 GB in total, 16.6 hours of music, median 3 min 30 s), analysed with `gdmaker.music.supplement.standalone` (beats, onsets, low-band onsets), then deleted. No audio is left on disk; the features are 2 MB in `data/songs/features/`.
- **The measure:** per level, the share of orbs and pads whose song time falls within ±50 ms of a detected onset ("hit"), minus the same after 30 random time shifts ("baseline"). The difference is the **lift**. Only levels with at least 10 orbs/pads inside the song count.
- **The rule, fixed before the first result:** go on to 1,000 songs only if the median lift is at least 0.10 and at least half of the levels have a lift above 0.10.
- **Result: NO-GO** `[VERIFIED 2026-11-26 alignment.json]`. 299 levels: median hit 0.286, median baseline 0.261, **median lift 0.007**; 14% of levels above 0.10. The pilot stopped at 300 songs.
- **Why so low? Three checks afterwards** `[VERIFIED 2026-11-26, scratch diagnostics; numbers below]`:
  1. **The link is real but weak, and it sits about 80 ms off.** Averaging every level's hit-versus-shift curve gives a clear peak when orbs/pads are moved **80 ms earlier** (10 times the noise level; the same peak shows for portals at 60–100 ms). Likely reason: the player touches an object with its front edge, about one block before its centre reaches the object's centre (one block is 96 ms at 1×, 52 ms at 4×) `[ASSUMPTION: geometry; not checked in the simulator]`. Our own generated levels don't have this problem because the templates place the press point, not the object, on the hit.
  2. **Even with that correction the lift stays small:** median 0.028, 19% of levels above 0.10 (reported as `lift_contact`; never used for the go/no-go because it was chosen after seeing the data).
  3. **No coarse link either:** per level, the rank correlation between objects per 4 s window and the song's onset energy per window has median −0.02 (same as with the song rotated by half its length); speed versus energy: −0.02. Mode and speed portals do sit on the beat grid more than chance (phase concentration 0.30 over whole levels, 0.45 before the first speed portal, against about 0.12 for random placement).
- **What this does and doesn't show:**
  - It does **not** show that creators ignore the music. Players are synced through *presses*, and a press can sit anywhere in a window of a block or more around an orb, so object positions are a blurry record of the rhythm.
  - It **does** show that object positions in these levels (2026 rated, trigger-heavy) carry very little onset-level information we can read, so a model trained on them would learn little about fine music sync from this pairing.
  - Possible measurement faults not yet excluded: time changes we don't model inside levels (time-warp and song triggers, reverse, moved speed portals), songs edited on Newgrounds after the level was made, and our onset detector's taste.
- **Same test on the older levels, with no new downloads** (`align --dataset v1 --all-levels`: every usable v1 level whose song is among the 289) `[VERIFIED 2026-11-26 alignment_v1_all.json]`:

  | Levels | Count | Median lift | Median lift, 80 ms earlier | Share above 0.10 (80 ms earlier) |
  |---|---:|---:|---:|---:|
  | `2026_50k_rated` | 299 | 0.007 | 0.028 | 19% |
  | `2024_300k` (older, mostly unrated) | 533 | 0.000 | 0.003 | 9% |
  | Static gameplay (both sets) | 280 | 0.000 | 0.000 | 9% |

  The older, simpler levels line up with their songs even less than the rated ones. So the weak link is not caused by triggers moving things around.
- **Tie bias found and fixed:** `best_lag_ms` took the first of several equally good shifts, which leaned negative. It now takes the middle one. The 80 ms finding came from averaged curves and is not affected.
- **Consequence:** see D-013 (updated). Tests: `tests/test_data.py::test_alignment_measure_sees_sync_and_the_contact_lead`.

### 2.17 Dataset v1 and the no-empty-stretch rule (2026-11-26)

- **Dataset v1** (`scripts/build_dataset.py --name v1`; DATASET.md §12) `[VERIFIED 2026-11-26 stats.json, runs/v1_stats.log]`:
  - 38,454 levels from 11 shards (4 rated, 7 of the 66 `2024_300k` shards); **12,171 have fully static gameplay** (32%), against 53 in v0. The M0 estimate for `2024_300k` (36% static) held: 12,118 of 34,341 = 35%.
  - Half of the static levels are shorter than 18 s. With at least 30 s and 100 gameplay objects, 4,520 remain (2,980 with a custom song).
  - Only 430 static levels have a star rating; the rest are unrated.
- **Backlog B-1, no long empty stretches** (developer, Werq v3 playtest):
  - **Rule:** in cube sections, any stretch longer than 4 s without an obstacle gets a single spike on a beat near its middle (downbeat preferred), repeated until no gap is longer. At the two ends of a section only half the allowance is left, because the next section has its own quiet run on the other side.
  - **Why the half rule:** the first build had a 5.6 s gap across the join of two cube sections, although each side obeyed 4 s.
  - **Metric:** `metrics.empty_stretches(level)`. It counts hazards, orbs, pads, mode portals, low solid blocks, and columns of two or more blocks (pillars, funnels). Before the column rule it could not see ceiling pillars and reported 4.8 s of "nothing" at the end of every ship section.
  - **Result, Werq** `[VERIFIED 2026-11-26 artifacts/generated/werq_v4_s0/report.json; metric recomputed on the .gdlvl]`:

    | | v3 | v4 |
    |---|---:|---:|
    | Longest stretch with nothing to play | 20.4 s (twice) | 3.9 s |
    | Required taps, all on a musical hit | 26 | 43 |
    | Obstacles added by the rule | — | 17 |
    | Validation | playable (easy) | playable (easy) |
    | Generation time | 22 min | 32 min |

  - **Result, the other three songs** (regenerated with the same rule, seed 0) `[VERIFIED 2026-11-26 artifacts/generated/<name>_v4_s0/report.json, runs/generate_*_v4.log]`:

    | Song (v4) | Longest empty stretch, v3 → v4 | Required taps on their hit, v3 → v4 | Obstacles added by the rule | Validation | Generation time |
    |---|---:|---:|---:|---|---:|
    | RAIZHELL | 7.8 s → 3.6 s | 34 → 39 (39/39) | 5 | playable (easy) | 16 min |
    | Volatile Reaction | 5.6 s → 3.4 s | 36 → 44 (44/44) | 8 | playable (easy) | 21 min |
    | Pixelland | 5.5 s → 3.7 s | 84 → 87 (87/87) | 3 | playable (easy) | 27 min |

    - Synthetic 128 was not regenerated: its v3 level already had no stretch longer than 3.3 s, so the rule has nothing to add.
    - All four v4 levels: every stretch is under 4 s, and every required tap sits within 6 ms of its musical hit (tolerance 50 ms).
  - **Not yet known:** whether the added spikes feel musical in-game (they sit on beats, not on detected hits). Playtest pending.

### 2.9 Ethics and history

- **TLDNE:** its ban is reported only by one undated secondary source. No RobTop statement was found. `[REPORTED]`
- **Geode index rules ban mods that use AI to place level objects.** That's why EditorAI is off-index. `[REPORTED docs.geode-sdk.org]`
- Our rule stands: never upload automatically; publishing is the developer's manual act.

---

## 3. Reuse / fork / rebuild

| Component | Decision | Source and licence | Why | Risks and mitigations |
|---|---|---|---|---|
| Level-string codec | **Reuse (vendor)** `levelstring.py` with its MIT header; add our own lossless-formatting layer | gd-levelgen @9496709, MIT | Small and correct; decoded 7,399 dataset levels with no errors; tests pass on Windows | Number formatting and key order for lossless round trips are ours to add |
| Object tables | **Reuse (vendor data)** `objects_2.2081.json`, key TSV, `objects.py` categories; plus a hand-written **allow-list** of M1 IDs | gd-levelgen, MIT | The only machine-extracted table | It's 2.2081 data → check each allow-listed object in-game on 2.2091 (M1). The key TSV lacks some basic keys → document them ourselves |
| Simulator | **Wrap**: one adapter module around `gdgen/sim`. Default engine is the MSVC-built C++ core via `GDGEN_SIM_LIB`; the Python engine is fallback and reference | gd-levelgen, MIT | The hardest part; tested bit-identical between engines; rebuilding isn't justified | 2.2081 physics, unproven on 2.2091 → in-game parity test. Dual, mirror, solo and most triggers aren't modelled → excluded from generation. Search false negatives → cap ≥ 4000 and an "unknown" verdict. Flying-mode frontier blow-up → C++ core plus segment-wise validation |
| Tokenizer | **Rebuild later** (M4/M5), small and gameplay-only; borrow ideas (segments, grammar mask) | gd-levelgen ideas, credited | Its 63k vocabulary is shaped by decoration and triggers | — |
| Exporter `.gdlvl` | **Rebuild** a small writer matched to a real export from the developer's game; use **gmdkit** (MIT) as an independent reader for cross-checks | Own; gmdkit as a test dependency | The route that works on 2.2091 with no mod | Format is undocumented → copy the keys from a real export. Acceptance is unproven → first M1 in-game test |
| Exporter `CCLocalLevels.dat` | **Fork** `gd_save.py` (Windows paths, binary version from `LLM_02`), as a **fallback only** | gd-levelgen, MIT | Works with no mod | High risk to the developer's save → game closed, backup first, developer approves each write |
| Exporter `.gmd` (GDShare) | **Not now** | gdforge key list as reference | GDShare doesn't run on 2.2091 | Revisit when GDShare is ported |
| Geode replay/import mod | **Defer** | gd-levelgen, MIT | Needs a Geode 6 port | Its tick replay is the only route to exact physics validation. Revisit if in-game parity checks are not enough |
| Music analysis | **Use sonora as an external tool**, plus a labelled supplementary onset/downbeat step | Developer's own; Essentia CC BY-NC-SA | Rule: don't recreate sonora | See D-004 |
| gdforge generator | **Reference only** (an M3 comparison baseline) | MIT | No simulator; cube/wave only | — |

---

## 4. Decision records

Format: context · options · evidence · decision · revisit if.

### D-001 Compute (2026-11-22)
- **Context:** no NVIDIA GPU; SAC blocks PyTorch locally.
- **Options:** Kaggle/Colab; WSL2; turn SAC off; another machine.
- **Evidence:** §1.
- **Decision (developer):** heavy compute (training, bulk simulation) runs on free Kaggle/Colab. The local pipeline is numpy/librosa plus the MSVC-built simulator core.
- **Revisit if:** Kaggle/Colab limits block M5, or the developer gets a GPU machine.

### D-002 Target game version (2026-11-22)
- **Context:** the developer plays Steam 2.209x; gd-levelgen's physics and tables are for 2.2081.
- **Options:**
  - pin 2.2091 and treat the simulator as provisional;
  - roll back to 2.2081 (manual depot download, unverified manifest, save-compatibility risk).
- **Evidence:** no listed physics, object or level-format changes; a bindings diff shows only a Progress trigger; the 2.2091 input fix restores 2.208 behaviour; rollback is fragile (§2.4).
- **Decision:** **pin GD 2.2091 (Steam, Windows), the developer's installed version.** The exact build is to be confirmed in-game (M1 checklist step 1).
  - The simulator's 2.2081 physics counts as **provisional**. No level is called "playable" until the in-game parity check passes for every mechanic it uses.
  - The generator's object allow-list grows only as mechanics are checked in-game.
- **Revisit if:** the in-game parity check disagrees with the simulator on any allow-listed mechanic → either calibrate, or roll back to 2.2081.

### D-003 Export route (2026-11-22)
- **Context:** we need a file the developer's 2.2091 game can load.
- **Options:**
  - native `.gdlvl` import;
  - `CCLocalLevels.dat` write;
  - GDShare `.gmd`;
  - a Geode import mod.
- **Evidence:** §2.4. GDShare and the import mod are 2.2081-only; native import exists with no mod.
- **Decision:**
  - **Primary: native `.gdlvl` import.** No mod, no save-file writes, and the developer imports manually.
  - **Fallback: `CCLocalLevels.dat` write** (game closed, backup first, developer approval per write).
  - Geode is **not needed for now**.
- **Revisit if:** the game rejects our `.gdlvl` files and we can't match a real export.

### D-004 Closing sonora's time-resolution gap (2026-11-22)
- **Context:** gameplay needs ±20 ms onsets and downbeats; sonora exports neither, and its beats run +18 ms late.
- **Options:**
  - (a) a supplementary step in gd-maker;
  - (b) an upstream sonora change.
- **Evidence:** fine onsets put 98% of beats within ±20 ms; exporting sonora's internal 23 ms onsets reaches only 59%, so (b) needs the same new code (§2.1).
- **Decision:** (a), labelled "supplementary", in the music adapter (M3). (b) is written up as a proposal ([MUSIC_INTEGRATION.md §6](MUSIC_INTEGRATION.md)) for the developer to accept or decline.
- **Revisit if:** the developer approves (b), or real-music tests miss ±20 ms.

### D-005 Simulator strategy (2026-11-22)
- **Context:** the validator must decide playability.
- **Options:**
  - wrap gd-levelgen's simulator (Python or C++);
  - write our own;
  - rely on construction alone (gdforge).
- **Evidence:** 182/202 tests pass with the MSVC core; the probe gave correct verdicts; the C++ core is 9–43× faster (§2.3).
- **Decision:** wrap gd-levelgen's simulator.
  - **Engine:** C++ core built with MSVC (build script in M2), with Python as fallback.
  - **Verdicts:** `pass` / `fail` / `unknown`. A pruned or timed-out search is `unknown`.
  - **Route check:** a pass must replay the inputs and match the planned route: portals hit, and the mode, gravity and speed timeline.
  - **Excluded from generation:** dual, mirror, solo and all triggers.
- **Revisit if:** the in-game parity check fails; SAC starts blocking the DLL; or validation is too slow for generate-and-repair.

### D-006 Codec and object tables (2026-11-22)
- **Decision:** vendor gd-levelgen's codec and 2.2081 tables (MIT). Allow-list only the M1 gameplay subset.
- **Revisit if:** 2.2091 objects differ from the table in-game.

### D-007 Tokenizer (2026-11-22)
- **Decision:** don't reuse gd-levelgen's tokenizer. Design a small gameplay-only, beat-relative representation at M4/M5.
- **Revisit if:** the M5 design needs decoration or triggers.

### D-008 User's song in-game (2026-11-22; option A verified in-game 2026-11-23)
- **Decision:** option A (a local file plus an unused custom song ID), with safety rails:
  - never overwrite a file we didn't create, and keep a manifest of the IDs we own;
  - convert the audio to real MP3;
  - the developer turns on "No Song Limit".
- **Next steps:** test it at M1/M3. Use an official or library song for the first timing tests. Don't block gameplay work on this.
- **Revisit if:** Jukebox ships for 2.2091 and per-ID mapping is acceptable.

### D-010 Easy-band human-playability limits (2026-11-22)
- **Context:** the M1 test level passed the simulator, but a human couldn't play it.
- **Decision:** a level is "playable (easy)" only if the simulator passes it **and** it meets `configs/playability_easy.json` (checked by `gdmaker.boundaries`).
- **Evidence:** §2.10.
- **Revisit if:** playtests disagree, or flying-mode limits are measured.

### D-011 Flying-mode and density limits; structural impossibility (2026-11-22)
- **Context:** per-press timing can't judge flying modes, and the coarse-grid idea failed (§2.11).
- **Decision:**
  - flying sections are judged by their tightest gap against easy-level medians;
  - densities are capped at the easy 90th percentile;
  - a flying column narrower than the player's hitbox counts as impossible.
- **Revisit if:** the M2 in-game validator set disagrees, or a trajectory-aware flying check is built.

### D-013 How music conditioning is learned (2026-11-25; pilot approved and run 2026-11-26: NO-GO for more songs)
- **Context:** the level datasets have no audio, only song IDs (MASTER_PROMPT M4).
- **Options:**
  - (a) structure from levels, music only through the planner;
  - (b) rhythm proxies from the levels themselves;
  - (c) pair levels with their real songs.
- **Decision (developer):** **(c)**, pair levels with real songs. (a)/(b) stay as fallbacks, and the level-side pipeline serves all three.
- **Scale** `[VERIFIED 2026-11-25 from the `2026_50k_rated` metadata]`:
  - **Levels:** 47,266 rated non-platformer levels use a custom song.
  - **Songs:** 11,781 distinct (10,833 Newgrounds, 948 music-library).
  - **Coverage:** the top 500 songs cover 34% of those levels, the top 1,000 cover 49%, the top 5,000 cover 85%; 6,264 songs are used by one level only.
  - **Size:** about 5 MB per song, so all songs ≈ 60 GB and 500 songs ≈ 2.5 GB `[ASSUMPTION: typical MP3 size]`.
- **What it needs that the project rules say to ask first** (CLAUDE.md "Ask first"):
  - **Crawling a game server.** Newgrounds song URLs come from RobTop's `getGJSongInfo` endpoint, one request per song; music-library songs sit on RobTop's CDN. gd-levelgen did this with a 4 s delay and back-off `[VERIFIED read scripts/fetch_song_urls.py @9496709]`.
  - **Download size:** above 25 GB if all songs are fetched.
  - **Copyright:** the audio is copyrighted. Derive features, delete the audio, never redistribute, and record the source of every file.
- **Proposed first step (awaiting the developer's explicit OK):** a pilot.
  - **Scope:** the ~300 most-used songs among levels we already have locally.
  - **Rate:** URL lookups at ≤ 1 request per 4 s.
  - **Audio:** about 1.5 GB, deleted after feature extraction.
- **Revisit if:** the pilot shows poor level↔song time alignment (speed-portal assumption, song offsets), or the developer prefers (a)/(b).
- **Pilot outcome (2026-11-26, §2.16):** the developer approved the pilot on 2026-11-25 and allowed up to 1,000 songs if levels line up with their songs. They don't, by the rule fixed in advance (median lift 0.007 against a bar of 0.10), so **no more songs were downloaded**.
  - **What stays true:** the level-side pipeline, the 289 song feature files, and the pairing code all work and are kept.
  - **What changes for M5** (proposal, for the developer to confirm):
    - Don't make the learned model responsible for fine music sync. Keep that in the part that already does it well and was confirmed in-game: the planner and the placement step put each *press* on a musical hit (D-012).
    - Train the model on what levels do contain: which obstacle patterns exist, how they chain, how hard they are. That is option (a), with (c) reduced to coarse signals if a later check finds any.
    - Unpaired levels need no "no music" placeholder under this plan, because music enters through the plan, not through the training pairs.
  - **Revisit if:** a cleaner measurement shows real alignment. Candidates: measure presses from a simulator replay instead of object positions (needs levels the simulator can play, so static ones), or model the in-level time changes listed in §2.16.

### D-012 Music sync tolerance (2026-11-23)
- **Context:** M3 exit criterion 2 needs "a stated tolerance".
- **Decision:** a level is synced when **every** required tap's timing window contains its beat, **and** the median distance from window centre to beat is ≤ 50 ms (`gdmaker/sync.py`).
- **Revisit if:** the in-game playtest reports audible offsets (R11). Then measure GD's audio start offset with a click-track level and add it as `kA13`, or shift the placement.

### D-009 Generator direction (2026-11-22, provisional; final choice at M5)
- **Context:** gd-levelgen's end-to-end model produced too-sparse levels; the literature favours beat-relative time and explicit placement.
- **Decision:**
  - **M3 baseline:** placement from music (planner) → template/search choice → simulator validation and repair.
  - **Learned models (M5):** target the *choice* stage first, in beat-relative tokens, and must beat the baseline on pre-registered metrics ([literature.md](research/literature.md) "Implications (e)").
- **Revisit if:** an end-to-end model beats the staged approach at M5.

---

## 5. Experiments run

| Date | What | Command | Result |
|---|---|---|---|
| 2026-11-22 | sonora deep/quick on 3 tracks | `backend\.venv\Scripts\python.exe backend\scripts\analyse_file.py <audio> --mode deep --out <dir>` | 18/18 OK; fixtures in `tests/fixtures/sonora/` |
| 2026-11-22 | sonora timing vs ground truth | `.venv\Scripts\python.exe scripts\measure_sonora_timing.py` | beats +17.6 ms (61% ±20 ms) → 98% with refinement |
| 2026-11-22 | gd-levelgen tests, Windows | `python -m pytest -q tests` (in `external/gd-levelgen`) | 79 pass / 103 skip / 20 blocked; with MSVC core, 182/202 |
| 2026-11-22 | Simulator probe, 6 levels | `.venv\Scripts\python.exe scripts\m0_sim_probe.py` | all verdicts correct at cap 4000; C++ 9–43× faster |
| 2026-11-22 | Dataset probe | `.venv\Scripts\python.exe -I scripts\m0_dataset_probe.py <subcommand>` | see [research/datasets.md §10](research/datasets.md) |
| 2026-11-22 | M1 unit tests | `.venv\Scripts\python.exe -m pytest` / `-m slow` | 51 passed (~2 s) / 1 passed (76 s) |
| 2026-11-22 | M1 fixtures through `gdmaker.sim` | (inside the tests) | 5/5 known verdicts correct; ship tunnel 6.9 s with the C++ core vs 101 s in Python |
| 2026-11-22 | M1 test level | `.venv\Scripts\python.exe scripts\make_m1_test_level.py` | pass, route 13/13 as planned; exported `artifacts/m1/*.gdlvl` |
| 2026-11-22 | Real-level round trip, first 300 levels (2024 shard) | `... scripts\m1_roundtrip_real.py --limit 300` | 300/300 full (3.86 M objects) and subset round trips; 0 decode errors; 4.7% of levels fully inside the allow-list; 203 s |
| 2026-11-22 | Obstacle timing table | `.venv\Scripts\python.exe scripts\m2_obstacle_table.py` | see §2.10 |
| 2026-11-22 | Easy-band playability study (812 levels, 272 simulated) | `.venv\Scripts\python.exe -I scripts\m2_playability_study.py --per-band 150 --sim-hard 60 --workers 5 --time-limit 45` | see §2.10; ~10 min |
| 2026-11-22 | Metrics vs difficulty (4,113 rated levels) | `.venv\Scripts\python.exe -I scripts\m2_difficulty_metrics.py --workers 5` | see §2.11; ~25 min |
| 2026-11-22 | Simulator failures on real easy levels | `.venv\Scripts\python.exe -I scripts\m2_sim_failures.py runs\m2_playability_study\20261122-214408` | see §2.11 |
| 2026-11-22 | Validator test set + predictions | `.venv\Scripts\python.exe scripts\make_m2_validator_set.py` | 2 playable, 3 passable-not-easy, 3 impossible; `artifacts/m2/predictions.json` |
| 2026-11-26 | RAIZHELL, Volatile Reaction, Pixelland v4 (same rule) | `... generate_level.py "<audio>" --name "<Song> v4" --song-id <1600001/3/5>`, one after another | all playable (easy) and synced; longest empty stretch 3.6 / 3.4 / 3.7 s; see §2.17; 64 min in total |
| 2026-11-26 | Werq v4, no-empty-stretch rule | `... generate_level.py "<werq>" --name "Werq v4" --song-id 1600002` | playable (easy), 43/43 on their hit, longest empty stretch 3.9 s (v3 20.4 s); see §2.17 |
| 2026-11-26 | Alignment of v1 levels with the 289 pilot songs | `.venv\Scripts\python.exe -I scripts\m4_song_pilot.py align --dataset v1 --all-levels` | 832 levels; median lift 0.001; see §2.16; 8 min |
| 2026-11-26 | Song pilot: 300 lookups, 289 songs analysed and deleted, alignment | `.venv\Scripts\python.exe -I scripts\m4_song_pilot.py select`, then `urls`, `fetch`, `align` | **NO-GO**: median lift 0.007 (bar 0.10); see §2.16; about 1 h 20 min |
| 2026-11-26 | Dataset v1 build (both level sets) | `.venv\Scripts\python.exe -I scripts\build_dataset.py --name v1 --workers 4 --dev-size 300` | 38,454 levels; 12,171 static; see §2.17; 2 h 40 min |
| 2026-11-25 | Dataset v0 build | `.venv\Scripts\python.exe -I scripts\build_dataset.py --name v0 --workers 5` | 4,113 levels; 53 static; see §2.15 |
| 2026-11-25 | RAIZHELL v2, accent placement | `... generate_level.py "<RAIZHELL>" --name "RAIZHELL v2" --song-id 1600001` | playable (easy), 29/29 on their hit; see §2.13 |
| 2026-11-23 | M3 generation, 5 songs | `.venv\Scripts\python.exe scripts\generate_level.py "<audio>" --seed 0 --name "<name>"` | all playable (easy) and synced; see §2.12 |
| 2026-11-22 | Real-level round trip, M1 sample (500 random levels per shard, seed 0) | `... scripts\m1_roundtrip_real.py --sample-per-shard 500 --seed 0` | **1000/1000 full and subset round trips** (29.1 M objects; 1.29 M allow-listed); 0 decode errors; 1.9% of levels fully inside the allow-list; 1,960 s. Report: `runs/m1_roundtrip/20261122-212548/` |

---

## 6. Open questions (carried into M1+)

1. Exact game build (2.209 vs 2.2091), and whether a Steam beta branch exists (developer checklist).
2. Does native import accept a `.gdlvl` we wrote?
3. Simulator physics parity on 2.2091 for each M1 mechanic.
4. Does GD (FMOD) trim MP3 encoder delay the way FFmpeg does? A ~25 ms disagreement would use up the whole sync budget. Click-track test at M3.
5. Does the game play a local `<id>.mp3` for an unused song ID? What are the local file names of library songs?
6. sonora upstream change (D-004 option b): yes or no?
7. The object ID of the 2.209 Progress trigger, and the meaning of save keys `k126`–`k156` (low priority; we don't generate triggers).
