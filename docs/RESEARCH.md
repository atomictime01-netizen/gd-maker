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

### 2.18 M5a: cutting real levels into reusable chunks (2026-11-26)

- **Developer direction (2026-11-26):** "Richer gameplay, continue with M5", after the proposal to keep music in the planner and let the learned part choose obstacle patterns. Read as a go-ahead for the D-013 update `[my reading of the reply]`.
- **First attempt, isolated obstacles on bare ground: too little.** Rule: a group of objects with at least 4 empty columns on both sides. On the 214 usable levels of the dev subset this gave 100 groups, 58 distinct, and the common ones were the single, double and triple spike the baseline already has. 643 of 1,296 groups were wider than 14 blocks: real cube gameplay is continuous terrain. `[VERIFIED 2026-11-26, scratch script on data/processed/v1/dev.jsonl.gz]`
- **Second attempt, cuts at rest spots** (`gdmaker/data/chunks.py`): cut where at least 3 columns of flat floor have 4 free rows above them, at any height, and store heights relative to the entry floor. Same 214 levels: 495 chunks, 314 distinct. `[VERIFIED 2026-11-26]`
- **Full run on the training split** (`scripts/m5_patterns.py mine`, 96 s) `[VERIFIED 2026-11-26 data/patterns/v1/chunks.json.gz, runs/m5_mine_v1.log]`:
  - 4,032 static levels pass the length/object filter; 2,294 of them give at least one chunk; 19,054 chunks, **5,750 distinct**.
  - Dropped candidates: object not allowed 18,356; wider than 16 blocks 4,798; hazard pit below the entry floor 2,094; empty 791; block cut by the floor 147; scaled object 97.
  - **Most distinct chunks are one-offs:** 5,121 were built by a single creator, 249 by two, **380 by three or more** (those 380 cover 58% of all chunk occurrences).
- **Measured in the simulator** (`m5_patterns.py measure`, then `margin`) `[VERIFIED 2026-11-26 data/patterns/v1/library.json, runs/m5_measure_v1.log]`:
  - Of 5,750 chunks: 2,829 are playable (easy) on their own; 999 cannot be passed from a ground run; 1,811 are outside the easy limits (a tap window under 100 ms, a triple spike, too many orbs/pads); 37 die when every press is at its window centre; 74 no-press chunks have no safety margin (below).
  - By required presses: none 1,452; one 1,325; two 47; three 5.
  - **Built by 3+ creators: 234 patterns** (123 with one to three presses, 111 that need no press). The baseline has 5 templates.
  - 19 min for 5,750 chunks with 4 workers, after a speed-up of the timing-window code (below).
- **Known bias of the measurement:** the easy band's orb/pad density limit is applied to the short test level, so a chunk with three or more orbs or pads is rejected whatever it plays like. `[VERIFIED by reading gdmaker/boundaries.py; not yet corrected]`
- **Safety margin for no-press chunks.** A chunk that needs no press has no timing window, so nothing shows how close it comes to a hazard. One library pattern was a small spike floating about 2 units above the cube's head. No-press chunks are now replayed with every hazard thickened by 6 units on all sides and must survive; 74 of 1,526 did not. `[VERIFIED 2026-11-26 m5_patterns.py margin]` `[ASSUMPTION: 6 units is enough; no in-game evidence]`
- **Speed-up, profiled first:** 80% of `playability.timing_windows` was `FastSimulator.view()`, which copies about 60 fields into a dict on every simulated tick. Reading x, dead and mode straight from the C struct made 22 sample chunks take 5.2 s instead of 47.7 s with identical results. This also speeds up every level validation. `[VERIFIED 2026-11-26]`
- **What a chunk can look like is limited** (contact sheets in `runs/m5_library_preview/`): single to double spikes, one- and two-block steps, spikes under a low ceiling block, short platforms, pads carrying the cube over spikes, floating blocks. There are no long structures: anything wider than 16 blocks is not a chunk, and the big ones are almost all one-offs.
- **First levels from the library (run p1)** `[VERIFIED 2026-11-26 runs/m5_eval/20261126-061548]`: 5/5 playable (easy) and synced, 38/38 segments playable before repair, 14 to 65 distinct obstacle patterns per level (baseline 3 to 4). **But not denser:** 31.6 gameplay objects per 100 blocks against the baseline's 31.9 and 382 in real levels. Full table and the pre-registered verdicts: MODEL_DESIGN "Results per run". M5 is not passed.
- **What limits the yield:** 1,069 candidate chunks (dev subset) were dropped for containing an object class the generator may not place. In the cube stretches of those levels, 106,131 of 160,244 gameplay objects (66%) are outside the 11 allowed classes; the biggest are outline blocks (canonical IDs 506, 508, 468) and ground spikes (61, 9). Widening the allow-list is the obvious next lever, but each new class needs its hitbox checked in-game first.

### 2.19 M5b: a small model that generates chunks (2026-11-26)

- **Kaggle access:** the Kaggle CLI on the dev PC was already signed in; the in-app browser was not. All Kaggle work went through the CLI. The developer approved uploading the training file as a private dataset. `[VERIFIED 2026-11-26]`
- **Run g1:** 2.0 M-weight transformer over chunk tokens, 11.5 min on a T4, worked on the first run. Best validation loss 1.150 at epoch 25 of 60. `[VERIFIED 2026-11-26 Kaggle log in runs/kaggle_m5b/output/]`
- **Pass rate:** 1,254 of a random 4,000 generated chunks are playable (easy): 31.4%, against 49% for real chunks. The asked number of presses is met in 59% of the playable ones. `[VERIFIED 2026-11-26 runs/m5_measure_generated.log]`
- **What it adds:** 739 of the 1,254 are at least 6 columns wide; the real chunks that 3+ creators built include only 6 that wide. After the similarity filter (at most half the cells shared with a one-off real chunk) and a 4-object minimum, 714 are usable.
- **In a level:** RAIZHELL g1 is playable (easy) and synced with 27 model chunks among 58; density 42 objects per 100 blocks (p1: 32, v4: 21, real levels: 382). Tables: MODEL_DESIGN "Results per run".
- **Estimate that was wrong:** the run was announced as "well under 0.1 GPU-hours"; it took about 0.2 (the sampling loop is not cached). Far below the 2 GPU-hour ask-first limit, but twice the figure given.

### 2.20 Developer review of RAIZHELL g1: fidelity and purpose (2026-11-26)

- **The review** (written refinement instructions, 2026-11-26; point 3 arrived cut off after "3. Introdu"):
  1. *Dataset fidelity over creative experimentation.* Mimic the structures of the training data; "You are explicitly allowed to reproduce existing dataset structures and patterns"; only minor modifications; conventional gameplay over novelty.
  2. *Every generated block must have a gameplay purpose.* No isolated floating blocks, nothing above the playable area without a reason, nothing placed to fill space. "If removing an object would have absolutely no impact on gameplay or intentional level design, it should generally not be generated."
- **What in g1 broke these rules** `[VERIFIED 2026-11-26 artifacts/generated/raizhell_g1_s0/report.json]`: 20 of its 60 placed pieces were "scenery" (no-press pieces added to fill space), and 27 pieces were invented by the chunk model.
- **A purpose test with the simulator** (`gdmaker.generate.patterns.prune`): split a chunk into groups of touching objects; measure the chunk without one group; if the presses, their timing windows and the landing are unchanged, nothing the player does or risks depends on that group, and it is removed.
  - **Floating plain blocks are judged more strictly.** The first f1 level still had single blocks hanging beside jumps: they narrowed a timing window slightly, so the test kept them. Now a group made only of solid blocks goes if it does not stand on the ground, the cube never comes within 2 units of it, and the chunk needs the same number of presses without it. A hazard that narrows a window (a spike over a jump) stays.
  - A first version of that stricter rule compared press positions and removed only one more group, because widening a window also moves its centre. `[VERIFIED 2026-11-26: 775 → 776 groups]`
- **Result on the real-level library** (`m5_patterns.py prune`, 6 min) `[VERIFIED 2026-11-26 runs/m5_prune_v1.log, data/patterns/v1/library_purpose.json]`:
  - **697 of the 1,377 press patterns (51%) contained at least one group without a gameplay purpose;** 793 groups were removed.
  - After merging patterns that became identical: **921 patterns**. 786 of them come from a single creator.
  - The 1,452 no-press patterns are not carried over at all.
- **RAIZHELL f1** (`configs/generate_patterns_f1.json`, seed 0) `[VERIFIED 2026-11-26 runs/generate_raizhell_f1.log, m5_eval]`: playable (easy), 7/7 segments before repair, 39/39 taps on their hit (largest offset 4.5 ms), longest empty stretch 3.9 s, 37 library pieces (27 of them from a single creator, at most 3 from one real level), 39 distinct obstacle patterns, no scenery, no model pieces.
  - **It is clean but sparse again:** 20.4 gameplay objects per 100 blocks, the same as v4 (21.2); g1 had 42, real levels have 382. Removing the purposeless objects removed most of what had made p1 and g1 look fuller.
  - **What that shows:** the fullness of real levels is not extra objects around obstacles. It is that the obstacles are joined into continuous terrain. Single pieces on flat ground cannot reach it however well each piece is chosen.
- **Why real chunks carried dead objects:** a chunk is cut by columns, so it also takes whatever else stood in those columns: pieces of a neighbouring structure, a ceiling the cube never reaches, another route. In the source level those objects belonged to something; cut out, they float. `[ASSUMPTION from reading contact sheets; not counted by cause]`
- **Limits of the test:**
  - it works on groups, not single objects: a purposeless block touching a purposeful one stays;
  - "purpose" is only gameplay effect. The developer's list also allows "a deliberate structural or decorative arrangement consistent with the dataset"; the test cannot recognise that and removes it. Example: a spike hanging from a block high above a jump is removed, although creators place such things as a visual threat;
  - tolerances (6 units, 3 ticks, half a block) are first values `[ASSUMPTION]`.

### 2.21 Terrain mode: runs of real levels on built floors (2026-11-26)

- **Developer decision (2026-11-26):** asked "May a level reuse longer stretches (several seconds) of one real level, lightly adapted?", the developer answered "Yes, allow stretches". Recorded as D-015.
- **What a run is** (`gdmaker.data.chunks.sequence_of_region`, `runs_of_items`): the pieces between the rest spots of one cube stretch, in order, each with the change of floor height after it. Two cases were missing before and are now cut too: a floor that simply rises (a *step*: the piece is the first columns of the higher floor) and a floor that simply ends (a *drop*).
- **Mining again with steps and runs** `[VERIFIED 2026-11-26 runs/m5_mine_v1.log, data/patterns/v1/runs.json.gz]`: 21,316 chunks (6,584 distinct; 834 new, mostly steps) and **3,187 runs** in 1,341 of the 4,032 levels; 11,612 chunks lie in a run. Run length: 2 pieces 1,512; 3 pieces 645; 4 to 9 pieces 907; 10 or more 123.
- **Measured and purpose-tested again** `[VERIFIED 2026-11-26 runs/m5_measure_v1.log, runs/m5_prune_v1.log]`:
  - 3,274 of the 6,584 chunks are playable (easy) on their own (908 new ones measured, the rest reused).
  - The purpose test now also judges no-press chunks, by the cube's path: a group goes when the path is the same without it. **2,187 of the 3,274 chunks lost at least one group (2,955 groups); 1,148 no-press chunks had nothing left at all**: they were flat floor with objects around it. Left: 1,446 patterns (1,027 with presses, 419 purposeful no-press ones such as pad launches).
  - This supersedes the counts of §2.20 (697 of 1,377 press patterns), which were taken before steps existed and before no-press chunks were tested.
- **Runs that can be placed** (every piece replaced by its purpose-tested pattern; cut where a piece is not playable on its own, has more than 3 presses, is a no-press piece, or changes height by a fraction of a block) `[VERIFIED 2026-11-26 terrain.load_runs]`: **1,655 runs from 784 levels**, 5,186 pieces. 923 have 2 pieces, 347 have 3, 385 have 4 or more.
- **What real runs look like in the object set we may place:**
  - 84% of the pieces are followed by no height change; 10% by one block up.
  - **Most runs repeat themselves:** 468 runs use one piece only, 952 use two, 235 use three or more distinct pieces (107 of those with a height change).
  - The pieces are small: 80% of the pieces in runs have one or two objects.
- **Three attempts on RAIZHELL** `[VERIFIED 2026-11-26 artifacts/generated/raizhell_t1*_s0/report.json]`:

  | Attempt | How runs are chosen | Sections with built floor | Distinct obstacle patterns | Objects per 100 blocks | Note |
  |---|---|---:|---:|---:|---|
  | 1 | weight = number of pieces | 1 of 4 | (not counted) | (not counted) | most drawn runs are flat, as in the source levels |
  | 2 | × (1 + 4 × height changes) | 3 of 4 | 6 | 62 | one piece used 21 times: long runs of the same piece win |
  | 3 | distinct pieces squared × (1 + 4 × height changes) ÷ (1 + uses in this level) | 4 of 4 | 24 | 85 | kept |

  - All three were playable (easy) and synced. In attempt 3 one section failed in the simulator on its first build ("died ... on block") and was rebuilt from other runs.
  - Attempt 3 still had small holes under platform edges (the cut had only the platform's top row) and one empty stretch of 4.03 s. Both fixed afterwards: the three columns a rising piece ends on are filled from the old floor to the new one, and the ends of a section use the baseline's half-allowance rule.
- **Five songs in terrain mode (run t1, after the fixes)** `[VERIFIED 2026-11-26 runs/m5_eval/20261126-094034, artifacts/generated/*_t1_s0]`: all playable (easy) and synced; all 23 cube sections were built as terrain (none fell back to flat ground), 20 of them on the first attempt; 87.7 gameplay objects per 100 blocks on average against 31.9 for the baseline and 382 for real levels. Table and verdicts: MODEL_DESIGN "Terrain mode, run t1".
  - A first batch without the single-spike fallback had empty stretches of 4.03, 4.82 and 5.09 s on three songs: a large piece that does not fit near a section end blocked every later hit. With the fallback the longest are 3.3 to 4.15 s.
- **What still limits it: the object set.** Estimate on the 214 usable levels of the dev subset, cutting only (no simulator) `[VERIFIED 2026-11-26 scratch run; the cutter's ALLOWED set replaced in memory]`:

  | Object classes a piece may contain | Chunks | Chunks with 6+ objects | Runs | Runs with 3+ distinct pieces |
  |---|---:|---:|---:|---:|
  | Today: 11 classes | 581 | 256 | 82 | 26 |
  | Every box-shaped block and spike (64 classes), any 30-wide block counts as floor | 1,140 | 649 | 138 | 52 |

  About twice as much real terrain, and 2.5 times as many larger pieces. The new classes are plain boxes the simulator already models from the same table, but none has been checked against the game. `[ASSUMPTION: the simulator pass rate of the new chunks is similar; not measured]`

### 2.22 Rated and popular levels only; limits pegged to Stereo Madness (2026-11-26)

- **Developer's observation:** the terrain levels are simpler than Stereo Madness, the game's first official level. Then two decisions (D-016): (1) "everything in Stereo Madness is fair game" as the playability bar; (2) "you must use rated levels ... The dataset should not include anyone and everyone's levels, but actually verified and popular levels."
- **Where the t1 levels had drawn from** `[VERIFIED 2026-11-26 level IDs in artifacts/generated/*_t1_s0/report.json against data/raw/yusp48/*_nodata]`: 45 real levels across the five songs; 43 of them unrated, most with 2,000 to 10,000 downloads, several of them copies of official levels by name. Two rated ones (Square Madness, 7 stars; Music Madness, 4 stars).
- **Why the output was simpler than Stereo Madness:** my own filters, stacked.
  - The easy band asked 100 ms per tap and at most 2 spikes in a row at 1x. A triple spike measures 46 ms (obstacle table), and Stereo Madness has triple spikes `[REPORTED: common knowledge of the level; a decoded copy has not been measured here]`. So the band was stricter than the game's first level.
  - 11 object classes; pieces at most 16 blocks wide; each piece must pass alone; no-press pieces not placed; flat floor stretched to fit the music.
- **New band `sm`** (`configs/playability_sm.json`): 45 ms per tap; 3 spikes in a row at 1x and faster, 2 at 0.5x. The `easy` band is kept unchanged for the earlier levels and tests.
- **The published sets** `[VERIFIED 2026-11-26 metadata files, Hugging Face file list at e85bb2c]`: `2026_50k_rated` has 53,183 levels, all but 2 rated, in 39 files (19.15 GB); median downloads of a rated level 37,951, lower quartile 16,418. `2024_300k` has 40,341 rated among 330,925. All 39 rated files are now on disk (35 downloaded today, 17 GB, under the 25 GB ask-first limit).
- **The problem with rated levels:** only 1.3% of them are fully static (53 of 4,113 in the pilot), which is why the first library came almost entirely from unrated levels. Fix: the dataset record now carries a `moved` flag per object, and the cutter rejects pieces, not levels: a piece is fine when none of its own objects is moved. Levels in dual mode or with triggers that change the player or the rules are still left out.
- **Pilot on 4 of the 39 rated files** (dataset `r0`, library `r0`; at least 1 star and 10,000 downloads) `[VERIFIED 2026-11-26 runs/build_dataset_r0.log, m5_mine_r0.log, m5_measure_r0.log, m5_prune_r0.log]`:
  - 1,477 usable levels; only 285 give any piece; 598 chunks (315 distinct), 47 runs.
  - Candidates dropped: **moved object 5,807**; object not allowed 3,008; wider than 16 blocks 1,670; scaled 154; pit 118.
  - With the `sm` limits 203 of 315 chunks pass (64%; cannot be passed 67, outside the limits 43). After the purpose test: 69 press patterns, 18 purposeful no-press ones; **24 placeable runs from 18 rated levels**.
  - Real rated cube stretches have 1,032 gameplay objects per 100 blocks, 67% of them in row 9 or higher (validation split, 51 levels).
  - **RAIZHELL r0** (`configs/generate_terrain_r0.json`): playable (sm), 36/36 taps on their hit, largest offset 36 ms; nine rated source levels (4 to 7 stars, 11,000 to 238,000 downloads). **It does not look richer than t1:** low platforms with single spikes. What survives of a rated level under my constraints is again its simplest part.
- **Reading:** the source filter alone does not raise the quality of the output. The three constraints that discard the interesting parts of rated levels are, in order of pieces lost: moved objects, object classes, piece width.
- **Full rebuild started** (dataset `r1`: all 39 rated files plus the rated levels of the 7 `2024_300k` files). `[ASSUMPTION: about ten times the pilot's yield, so roughly 700 press patterns and 240 runs]`

### 2.23 M5 redesign, step 1: how much of rated levels a section model could learn from (2026-11-26)

- **Context:** after an outside review of the session the developer asked for a redesign of M5 (a learned section generator, `docs/M5_REDESIGN.md`) and approved it with "Approve, start step 1". Step 1 is three measurements before any training.
- **New code:** `gdmaker/data/sections.py` (sections, settling of moved objects with gd-levelgen's trigger timeline, collision grid, redraw), `scripts/m5r_step1.py`.
- **Dataset r1 built:** 50,109 rated levels (2 h 7 min); 3,871 fully static; stars: harder 17,470, hard 12,817, demon 8,870, insane 7,733, normal 1,963, easy 603, auto 653 `[VERIFIED data/processed/r1/stats.json]`.
- **Results** (240 levels, 4,781 sections; details and tables in M5_REDESIGN §13):
  - (a) 22.0% of sections are eligible when moved objects are settled (11.8% when any moved object disqualifies). About 87,000 eligible cube sections over the full set.
  - (b) one search over the whole level reaches a median of 10% of the level; 19,325 cube sections with a jump list extrapolated (bar 20,000), and most of those need no press. In 194 of 240 levels the search stops in a section that is excluded anyway.
  - (c) 76.3% of compared sections keep the same number of presses when redrawn from the half-block grid (bar 90%); only 139 sections could be compared.
- **Verdict:** bars for (b) and (c) not met; both were measured with a method that cannot reach most eligible sections. Training not started. Proposed: measure section by section (step 1b).
- **Step 1b, section by section** (`scripts/m5r_step1b.py`, `sections.sub_level`, `sections.spawn_heights`; M5_REDESIGN §14) `[VERIFIED 2026-11-26 runs/m5r_step1b/20261126-143948]`:
  - (b) **met:** the simulator plays 680 of 810 eligible tap-mode sections (84%) when each is started on its own. 173 cube sections need at least one press: 0.72 per level, 31,841 over the full set, about 26 hours. They are short (median 2.2 s) and almost all from levels of 4 stars or more.
  - (c) **failed:** redrawn from the half-block grid, only 38% of the sections that need presses keep their number of presses (47% with hazards at their exact place; bar 90%). The grid makes sections easier: mean required presses 1.55 → 1.11.
  - Likely cause `[ASSUMPTION]`: thin solids (outline blocks, 1.5 to 3 units thick) cover too little of a cell to count and vanish; off-grid blocks shift.
  - Consequence: no training; the collision-grid representation is dropped. Proposed: exact merged rectangles (step 1c).
- **Step 1c, rectangles** (`sections.merge_rectangles`, `sections.sub_level_rect`, `scripts/m5r_step1c.py`; M5_REDESIGN §15) `[VERIFIED 2026-11-26 runs/m5r_step1c/20261126-152354 and -153448]`:
  - Solids merged into rectangles with real edges; share of sections needing presses that keep their number: 80.2% at a 5-unit step, 86.2% at 2.5, 87.6% at 1, **90.7% at 0.5** (bar 90%: met). No drift in the mean number of presses at any step.
  - One rectangle replaces 4.1 solid objects; a section is a median of 12 rectangles and 18 hazards, about 300 tokens (170 per second) with two tokens per coordinate.
  - About 91% seems to be the ceiling of the test itself (different search routes, lost one-way flags) `[ASSUMPTION]`.
  - **Step 1 of the redesign is passed.** Representation: rectangles on a 0.5-unit grid.
- **A surprise worth keeping:** the whole-level search fails ("no input sequence survives") on 126 of 240 *verified* rated levels, and stops most often in sections with slopes (67). So the simulator's reach on real rated levels is small; whatever is learned from them has to come from the parts it can play.

### 2.9 Ethics and history

- **TLDNE:** its ban is reported only by one undated secondary source. No RobTop statement was found. `[REPORTED]`
- **Geode index rules ban mods that use AI to place level objects.** That's why EditorAI is off-index. `[REPORTED docs.geode-sdk.org]`
- Our rule stands: never upload automatically; publishing is the developer's manual act.

---

### 2.24 M5 redesign, step 2: Stereo Madness measured, the timing measure corrected (2026-11-26)

- **The game's own levels are on the dev PC:** `C:\Program Files (x86)\Steam\steamapps\common\Geometry Dash\Resources\levels\<n>.txt` (1 = Stereo Madness), same compressed format as the dataset. Read in place; never copied, never redistributed. `[VERIFIED 2026-11-26 LevelIR.from_text]`
- **Stereo Madness, whole level:** passes the simulator (search 161 s); 84.7 s, cube 70%, ship 30%, 77 required cube taps. `[VERIFIED runs/validate/official/1_report.json]`
- **`timing_windows` under-reports real levels.** It gave 34 of the 77 taps under 45 ms (many at 17 ms). Causes: the search lands at the very end of each platform in a jump chain, and it presses for one tick where a player holds. `[VERIFIED scratch replays: on the slab staircase the path lands 5 units before each slab's end]`
- **`playability.comfortable`** (left-to-right re-timing to window middles, press-and-hold in cube mode, look-ahead of one press): Stereo Madness tightest 71, 88, 142 ms; none under 45; median 392 ms. `[VERIFIED 2026-11-26]`
- **Stereo Madness's triple spikes are squeezed:** spikes at 26-unit spacing (x = 16877, 16903, 16929). Alone on flat ground: 75 ms. A triple on the 30-unit grid: 46 ms. `[VERIFIED tests/test_metrics_playability.py::test_comfortable_does_not_widen_a_plain_triple_spike]`
- **Consequence:** the `sm` tap limit is 70 ms, not 45 (D-017).
- **Back On Track:** tightest 75, 75, 117 ms. **Polargeist:** orb clicks about 54 ms. `[VERIFIED data/sections/ref_official]`
- **The structural run rule misfires on real levels:** a spike bed under platforms counts as one run (Stereo Madness: 7, 25, 52, 84). Open.
- **Reference list from the developer (33 levels):** all in `2024_300k/levels-v1-00000.jsonl`; 32 ratings confirmed by ID, creators not checkable; its star ranges for hard, harder and insane were off by one. Details: `docs/research/reference_levels.md`.
- **Reference levels through the section builder:** 1,124 of 1,974 sections eligible; 227 of 284 simulated tap sections played; 70 cube sections with a jump list. Median window 388 ms (Level Easy) against 46 ms (Bloodbath): the measure separates difficulty, on small samples. `[VERIFIED data/sections/ref_candidates/stats.json]`
- **Section dataset builder** (`scripts/build_sections.py`, M5_REDESIGN §17): format, rest-point cuts and the kept platform at a section's start are described there. Full build `s1` started 2026-11-26, finished 2026-11-28 (numbers in DATASET §15b).

### 2.25 M5 redesign, run R: the learned section generator fails its stop rule (2026-11-29)

- **Question:** can a small transformer (6.6 M weights, 60 GPU-minutes, 20 M tokens of rated sections) write cube sections that are beatable in `sm` and press on the requested beats?
- **Command:** Kaggle kernel `atomictime/gdmaker-m5r-run-r3` (2x T4), then `.venv\Scripts\python.exe -I scripts\m5r_check_samples.py runs\kaggle_m5r\R\output\section_samples_<arm>_<mode>.json --workers 4`.
- **Result:** all 192 deciding samples were well-formed (grammar rules at sampling), but 11.5% were beatable with a press (bar 30%) and 9.1% of those were on rhythm (bar 25%). Samples are about twice as busy as real sections. The model trained on half the levels scored the same. `[VERIFIED 2026-11-29]`
- **Decision:** the stop rule fixed beforehand fails; terrain mode stays the generator (M5_REDESIGN §18).

### 2.26 Decoration: what rated levels are made of, and decoration d1 (2026-11-30)

Before writing a decorator, the objects were looked up in data instead of taken from memory (scratch scripts, not kept; numbers from `data/raw/yusp48` via `gdmaker.data.source.SourceLevels`, seeded samples of the rated, popular levels of section dataset s1).

- **The workhorses** `[VERIFIED 2026-11-30, 300 levels]`: of 4,092 object IDs, 3,255 are type Decoration. Used by the most levels: 211 plain square (220 levels, 971,571 objects), 503 / 504 / 505 gradient strips (187 / 154 / 58), 1011 / 1012 / 1013 gradient blocks (176 / 121 / 31), light triangles 693 / 694 (150 each), outline pieces 472-474, small shapes 1764 / 917 / 916, rings 1835-1838, grid lines 1753 / 1754 / 1757, chains 41 / 106, cogwheels 85-87, clouds 129-131, ground spikes 18-21. Every ID in `configs/decoration_d1.json` was also looked at as a sprite (the installed game's sprite sheets through gd-levelgen's Renderer).
- **Triggers** `[VERIFIED 2026-11-30, 200 levels]`: 55,410 pulse triggers (1006), most in the form colour (7/8/9) + fade out (47) + target (51) with no key 52, i.e. aimed at a colour channel; fade out quartiles 0.2 / 0.4 / 0.6 s. 20,737 colour triggers (899), most as 7/8/9 + fade (10) + channel (23) + opacity (35), blending (17) on a quarter; fade quartiles 0 / 0.06 / 0.3 s.
- **Scale keys** `[VERIFIED 2026-11-30, 60 levels]`: an even scale is written as key 32 alone (445,578 objects), an uneven one as keys 128 and 129 without 32 (102,251). The decorator writes them the same way.
- **Background and ground pictures:** header `kA6` is 13 (a flat picture) or 0 in 80 of 200 levels, the rest spread over many numbers; `kA7` is 0 or 1 in 98. The installed game has 59 background and 22 ground pictures; they were looked at to pick one per kit `[key meaning REPORTED: GD key lists; in-game check pending]`.
- **Result (decoration d1):** on RAIZHELL's bare level (3,308 objects) the rules design adds about 7,350 objects in 0.1 s; the validated presses play out the same. Pictures with the game's sprites were looked at for three kits (neon, forge, sky). The renderer shows sprites, colours and layers but not the game's glow blending, pulses or animations. **Nobody has seen it in the game.**
- **Found while testing:** a hazard's hitbox is smaller than its picture (a ground spike's starts 9 units above the floor), so "stands on a surface" needs a tolerance of half a block; a white background cannot be repaired by lightening the outline (above a luminance of about 0.21 nothing reaches a contrast of 4), so the background is capped at 0.2; decoration placed after the last gameplay object would make the level longer, so it is cut there.

### 2.27 Decoration d1 in the game, colour in rated levels, and decoration d2 (2026-11-30)

- **The developer's verdict on d1** (editor screenshot of RAIZHELL d1; `playtests/2026-11-30_decoration.md`): "there's no colour and the deco isn't really pleasing to the eye". The screenshot matches `look.png` at the same place: fills, edge lines and glow are drawn as gd-levelgen's renderer drew them `[VERIFIED 2026-11-30 developer's screenshot]`. It says nothing about play: the editor shows the starting colours only, no colour changes and no pulses.
- **Why d1 had no colour:** every large area was near black. The language model chose background `#080b19` and fill `#090d1c` because its task asked for a "very dark" fill and a "dark to medium" background, and `design.clean` capped the background at a luminance of 0.2 and the fill at 0.12. The colour sat only in lines 2.5 units thick and in dim shapes.
- **Why some blocks were flat cyan:** `merge_rectangles` cuts an irregular shape into narrow columns; d1 asked each rectangle whether it was thinner than 8 units and painted it as a bright bar. Thinness is now judged on the whole shape (`place.thin_rects`).
- **How rated levels use colour** `[VERIFIED 2026-11-30, 400 rated, popular levels with a 2.x header, seed 1; scratch script, not kept: header kS38 for the starting colours, colour triggers 899 aimed at channel 1000, key 21 of solid blocks]`:

  | What | n | near black (value < 0.15) | grey or white | vivid (saturation >= 0.5, value >= 0.4) | luminance > 0.2 |
  |---|---|---|---|---|---|
  | background at the start | 400 | 55% | 6% | 21% | 19% |
  | background set by a colour trigger | 6,080 | 39% | 28% | 13% | 34% |
  | ground at the start | 400 | 68% | 2% | 22% | 5% |
  | the colour channel most solid blocks use | 310 | 27% | 38% | 25% | 56% |

  40% of the levels have a vivid background at some point; a level goes through 2 different background colours at the median (quartiles 1 / 2 / 6, 15 at the 90th percentile). **Reading:** a dark background is normal; dark blocks on a dark background are not. The colour is in the blocks, or the blocks are dark against a vivid background. **Limits of the measure:** the block colour is the channel's colour at the start (triggers may change it), blocks without a colour key are not counted, and 90 levels had no usable channel.
- **Decoration d2** (`configs/decoration_d2.json`, D-020): a scene must be one of the two (contrast of at least 3 between blocks and background, and one of them vivid; `design.repair_scene`); blocks get a gradient, seams, edge line and glow; the background gets a band of light along the horizon, rows of silhouettes and large shapes on the music's bar lines.
- **Result:** the model's design 'Voltage Mirage' adds 11,035 objects to RAIZHELL's bare level, the rule-based neon, sky and forge looks 10,996, 11,099 and 11,068; the validated presses play out the same on all four; about 13 s each including the picture. The pictures were looked at as whole levels and as one close-up at about the game's size, at the place of the developer's screenshot. **Nobody has seen d2 in the game.**
- **Found while building:** a scene in one hue reads as one colour even when it is saturated (first d2 picture: pink blocks on a pink-lit background), so the blocks are turned 25 to 50 degrees away from the background's hue (kit `block_turn`); additive light on a vivid background goes nearly white at the ground and weakens the white edge of the default hazards, so the horizon is weaker there; a dark-blocks design needs a background luminance of at least about 0.1 (below that not even black reaches a contrast of 3), so `repair_scene` brightens such a background instead of flipping the scheme.

### 2.28 Trajectory generator: calibrated motifs, measured chains, pads and orbs (2026-12-15, D-022)

Branch `trajectory`; copy mode untouched (tag `copy-c1`). Plan and bars: `docs/TRAJECTORY_PLAN.md`.

- **A motif measured alone behaves the same anywhere the player stands before it.** Slice 0 composed 18 motifs per
  20 s stretch from their stand-alone calibrations; the whole-stretch validator measured every window within 4.7 ms
  of the calibration (one 240 Hz tick plus rounding), seeds 0-4. `[VERIFIED 2026-12-15 scripts/traj_slice0.py]`
- **Single-motif facts at 1x** `[VERIFIED 2026-12-15 gdmaker.generate.trajectory.calibrate]`:
  - windows: 1 spike 238 ms, 2 spikes 142 ms, 2/3/4-block pits 350/250/154 ms, a 1-row step 392 ms, a 2-row step
    242 ms;
  - a cube walking off a terrace crosses a 2-block pit one row down, and a 2- or 3-block pit two rows down, by
    falling: those need no press and are rejected;
  - a yellow pad on the last block of a floor launches 40.6 units before the anchor. A pad a plain jump could
    replace (any pit with a 1- or 2-row rise up to 3 blocks wide) is **optional**: Werq s1's validator path jumped
    over one and its next press became a 54 ms window off the beat. Only pads no single press can replace are kept
    (`calibrate._jump_does_it`): rises of 3-4 rows, and two ground-level cases;
  - an orb above a pit is never touched by a single press that clears the motif: that press's window equals the
    plain jump's. An orb alone would be an object without a purpose.
- **Chains measured as they stand match calibration exactly.** `chain.measure_chain` on a motif alone gives the
  calibrated window to the tick (p3, u1, s1). In a chain, press k is measured with presses 1..k-1 at their centres and
  the later presses on their hits; an anchor moved by the centre's offset converges to within 2 units in 1-4 steps.
  Werq's first stretch got two presses one beat apart (0.48 s) with 242 and 225 ms windows.
  `[VERIFIED 2026-12-15 tests/test_trajectory.py]`
- **A jump to an orb serves two hits 0.3-0.46 s apart:** a 5-6 block pit, the orb moved until its press window is on
  the second hit; both windows 158-192 ms, centres within 2 units of the hits on three seeds.
  `[VERIFIED 2026-12-15 orb-pair probe]`
- **The whole-level validator times a chain press from where *its* path pressed before,** not from the window
  centres: Werq s1's chain presses showed 146-171 ms windows centred 50 ms off the beat (the beat still inside the
  window). D-012's median rule absorbs this; a chain press is not "off" because of it.
- **...but not always: a chain's second window can open after its beat on the validator's raw path.** `sync.measure`
  times taps with `playability.timing_windows` on the search's own path, whose presses lie up to ~190 ms from the
  hits. Pixelland s1: four second presses of two-press chains got 83-138 ms windows starting 15-31 ms after their
  beats, while the first presses were centred on theirs. The same level measured on the comfortable path
  (`sync.tap_windows`) has all 89 targets inside their windows, and every cube stretch of all five songs is survived
  with each required tap moved onto its hit (`scripts/traj_eval.py`, on-hit replay; bar T2 since D-023).
  `[VERIFIED 2026-12-15]`
- **A chain is only robust if its later press holds its hit wherever the earlier press lands in its window.** Checking
  the window edges and the validator's comfortable placement (`stretch._holds_with_jitter`) took RAIZHELL from one
  58 ms tap off its beat to 37/37 (max offset 36 -> 5 ms). It did not change Pixelland's four taps (previous item).
  `[VERIFIED 2026-12-15 runs/traj_eval/s1_third_run.json, s1.json]`
- **Composing cost:** chain trials are O(ticks^2) simulator steps (every press tick, each run to the goal).
  Stopping a trial once the player stands on the exit floor with no press left halved composing (Volatile Reaction:
  210 -> 112 s); caching chain and orb trials across the re-compositions of a stretch took the song from 717 to
  485 s. Validation (sub-levels, then the whole level) is the rest. `[VERIFIED 2026-12-15 cProfile]`
- **Slice 1 on five songs:** TRAJECTORY_PLAN §11 (all playable (sm) in the simulator; density 269-317 objects per
  100 blocks; 0 pads jumped over; 90-485 s per song).


**Slice 1b findings (2026-12-15, TRAJECTORY_PLAN §12)** `[VERIFIED 2026-12-15 simulator, 1x]`:

- **A jump-to-orb pair fits a half-beat, not a beat.** A cube jump is over after about 0.43 s; with the orb one beat
  later at 114.8 BPM (0.522 s) no pit, rise or orb height works, at 0.45 s the best window is 96 ms, at 0.261 s
  (a half-beat) windows are 217-229 ms.
- **An orb pair over a pit one jump can cross is an orb the search skips.** The validator crossed a 5-block pit one row
  up with a single 4 ms jump and judged that jump. Pits no single press crosses at 1x: 6-7 blocks (any rise -2..2), or
  5 blocks climbing 2 rows (`calibrate.plain_jump_crosses`). The same rule as pads (§2.28).
- **Pink pads add nothing here:** all 21 shapes tried (2-4 block pits, 0-2 rows up) are crossed by a plain jump.
  Only tall yellow pads (3-4 rows up) calibrate.
- **A press one beat after a jump chains only if the jump lands in time:** pressed at the late edge of its window, a
  3-4 block pit, a pit and climb or spikes land at most 0.552 s after the hit and every motif chained one beat later;
  a 2-block pit, a down-step or a one-row climb land 0.565-0.619 s after it and nothing chained (the window edge, not
  the centre, decides, because chains must hold wherever the earlier press falls in its window).
- **New one-press shapes:** `p2u2` 125-221 ms, `p3u2` 121 ms (25 ms from the ground), `p4u1` 100 ms, `p5d1` 100 ms,
  `p5d2` 138 ms (42 ms onto the ground); a straight 3-row step has no working press.

**Rated cube sections against s1b (2026-12-15, CREATIVE_PLAN §2)** `[VERIFIED 2026-12-15 section dataset s1:
26,174 cube sections at 1x, normal size, simulator pass, at least 1.5 s, from 10,968 rated levels]`: required presses
per second (median) 0.88 (normal), 0.81 (hard), 0.85 (harder); s1b 0.98. Press gaps under 0.35 s are 24-25% in every
band, s1b 3%; gaps of 1 s or more 15-21%, s1b 38%. So the press count was not what made s1 "too simple"; the rhythm
mix is. (Withdrawn the same day: "median height span of a section 10-12 blocks; s1b's path uses 5-6 rows" compared all
of a section's geometry, scenery included, with s1b's path. Step B1 below measures height along the path.)

**Step B1: what rated cube gameplay is made of, press by press (2026-12-15, CREATIVE_PLAN §8)** `[VERIFIED
scripts/mine_blueprints.py, 17,356 clean train sections of 45,053 tried]`: a quarter of presses use an orb (11% in
normal, 26% in harder); half of the jumps climb 1-2 rows, a sixth go down; half go over a pit; 18-30% have a ceiling
within 3 blocks and 13-30% a hazard hanging above; landings (easy-hard) are pillars or narrow steps 25%, ground 22%,
floating decks 18%, slabs 14%, filled terraces 14%. Gaps: 21% under 0.30 s, 20% 0.30-0.46 s, 26% 0.46-0.75 s.
27% of sections die when their stored presses are replayed and are left out.

**Phase A: clean grid, floor kinds and ceilings (2026-12-15, CREATIVE_PLAN §9)** `[VERIFIED
scripts/traj_eval.py runs/traj_eval/a1.json, scripts/measure_structure.py runs/structure/a1.json]`:
- The floor kind under a motif (filled, 1-block deck, 2-block thick, bridged) does not change any calibrated window:
  every vocabulary motif measured identically on five kind pairs.
- Floors on the 30-unit grid with a 25 ms margin rule: Pixelland and RAIZHELL pass T1-T3, T5-T7 with no cell holding
  two objects (s1b: 285 such cells, 5,346 blocks off the grid). The price: the median hit sits 78-88 ms inside its
  window instead of 98 ms, the closest 27-28 ms (s1b 50 ms).
- A stretch playable alone can still fail inside the whole level: RAIZHELL a1's whole-level search pressed 260 ms early,
  then held a press into an orb, and the next press had 33 ms. Two checks now: no orb pair one held press clears
  (`chain.held_press_crosses`), and whole-level repair rounds in the generator.
- Measured like the rated sections: landings 36-46% filled (s1b 89%, rated 11%), ceilings over 25-30% of jumps (rated
  20%), hazards under a jump 0.9 (s1b 0.5, rated 2.3); no hanging hazard over a jump yet (rated 15%).

**D-024 (approved by the developer 2026-12-15):** creative generator from mined rated-level design knowledge, a
phrase composer and an airy clean-grid builder; replaces decision B (filled terraces) and the T4 bar. Context, options
and evidence: docs/CREATIVE_PLAN.md; design: docs/CREATIVE_ARCHITECTURE.md, docs/BLUEPRINT_MINING_SPEC.md.

**Design-first generator (D-025, 2026-12-15):** after phase A's rejection, `gdmaker/generate/design/` composes cube
stretches from patterns of thin pieces on a ground and a sky layer, and ship stretches as a flight line with five
kinds of obstacles; the simulator checks each phrase. First 90 s of Pixelland: playable (sm), 685 objects, ten cube
patterns, tightest tap 142 ms, 53 of 102 taps on their hit (reported only). `[VERIFIED 2026-12-15
artifacts/generated/pixelland_d0_s0/report.json]` Details: CREATIVE_PLAN §10.

**Step language, L1 cube (2026-12-15, LEARNED_DESIGN_PLAN §8):** rated cube sections written as 12-token steps along
the player's path (`gdmaker/learned/steplang.py`) and built back by the simulator-guided builder play the same in
**75.3%** of 490 held-out sections (bar 70%; every speed 74-82%). Three things made the difference, each found from
pictures of failures: a step must say what its press saves the player from (the section replayed without that press:
where the player dies), where the player lands (pillars otherwise come back as wide platforms), and gaps must kill
(spikes under every gap, at the gap's own height). Only 27% of played cube sections can be encoded (mini and
upside-down starts 36%, presses that die on replay 14%, gravity flips 9%). `[VERIFIED 2026-12-15
runs/learned/l1_heldout_s7.json]` **The developer rejected the 12 pairs the same day:** watered down, stripped of what
makes the stretch fun. Measured on 120 "same" sections: near the path the rebuilds keep about a third of the solid
pieces, three fifths of the hazards and a third of the hanging hazards; their tightest taps are not looser. The press
count was the wrong fidelity measure (LEARNED_DESIGN_PLAN §8).

**Path-windowed 2D grid, L1-grid (2026-12-15, LEARNED_DESIGN_PLAN §9):** proposed by an outside review after §8. The
same 1,800 held-out sections drawn into a grid of ±5 blocks around the player's path keep their look (97-100% of solid
area near the path, 98% of hazards; caves and spike rows intact) but not their play: 59.3% play the same at 15-unit
cells with the review's 5% rule, 62.8% with rounded edges, 68.0% at 7.5 units (bar 80%). The window alone, with exact
geometry, keeps 82%: geometry further than 5 blocks from the path closes other routes. Redrawn sections need fewer
presses (3.1 to 2.6) and orbs (0.95 to 0.67). `[VERIFIED 2026-12-15 runs/learned/l1_grid.json, l1_grid_diag.json]`

**Canonical s7 grid, cube and ship (2026-12-15, LEARNED_DESIGN_PLAN §10; reviewer's decision, developer not yet
asked):** judged on its own path, the 7.5-unit grid with canonical pins (38 types: hazards by hitbox, saws by radius,
orbs/pads/portals exact as variants; 100% of 12.7 M pins in parts 31-39) keeps 300 held-out cube sections beatable
in 96.0% (solids 97.8%, hazards 98.3%) and 92 ship sections flyable in 98.9% (solids 96.3%, hazards 95.8%). Redrawn
cube sections stay slightly easier (presses 3.03 to 2.67, tightest tap 154 to 163 ms).
`[VERIFIED 2026-12-15 runs/learned/l1_grid_canonical.json, pin_vocab_s7.json]`

### 2.29 Flow levels, the first liked original level, and the first s7 training runs (2026-12-18)

Work of another agent's session (Astra), continued the same day; details in `docs/ASTRA_RUN.md`,
`docs/CREATIVE_PLAN.md` §11 and `docs/LEARNED_DESIGN_PLAN.md` §12.

- `[REPORTED playtests/2026-12-18_pixelland_flow.md]` Pixelland "Hybrid" (design generator, three ranked
  compositions a stretch, s7 pace cues) is the first original level the developer liked in the game: it held
  attention throughout and felt connected to the song.
- `[VERIFIED 2026-12-18 replays]` Flow edits (ship spikes, raised portals, pads and orbs on beats) keep a level
  playable (sm) when each edit is validated on the whole level and a too-tight assist is taken out again: Pixelland
  Flow and Pulse, Werq Flow. Pads fire 4-6 ms before their beat. Orbs fire on the beat only with a jump 110-190 ms
  before it; on the search's own path they are 86-97 ms late.
- `[REPORTED docs/ASTRA_RUN.md; parity VERIFIED 2026-12-18]` The two-stage s7 model trains and its weights match
  NumPy inference, but after 19 GPU-minutes on 5,252 examples it recovers 3% (pilot) to 14% (pin loss weight 16)
  of masked objects by typed F1; solids 85% IoU.
- `[VERIFIED 2026-12-18]` A long run started before an edit and finished after it gave a wrong negative (Werq
  "Flow edits failed"); the rerun passed.

### 2.30 What the first s7 checkpoints draw on their own (2026-12-18, TASK-006)

Details and the table: `docs/LEARNED_DESIGN_PLAN.md` §12 ("Free generation"). Command:
`.venv\Scripts\python.exe -I scripts\s7_sample_eval.py` (17 min an arm; second arm `--stage1-top-p 1.0 --tag topp1`).

- `[VERIFIED 2026-12-18 s7_eval_summary.json]` With the sampler's defaults 93% (pilot) and 88% (pin16) of 96
  generated sections pass the simulator, but only 10% and 17% of the cube sections pass with a required press: 85%
  of cube candidates are flat or need no press.
- `[VERIFIED 2026-12-18, 600 cube paths a checkpoint and setting]` The cause is the nucleus cut, not the model:
  `top_p` 0.95 gives 82% press-free cube paths, `top_p` 1.0 gives 21% (training sections: 12-24% by speed) and 0.81
  presses a second (training 0.59-0.90). An event that is rare at every single step (a press start: about once in
  23 steps at 1x) falls into the 5% tail that nucleus sampling drops. This applies to any step-by-step model of sparse
  actions.
- `[VERIFIED 2026-12-18 s7_eval_summary_topp1.json]` With real paths, cube pass rates fall to 46% and 54% and the
  active rates rise to 27% and 40%. What stage 2 draws around them is not terrain: 9-26 solid cells a second against
  128-221 in training sections, and hazards as heaps (pin16: 27 a second against 3-9). 74 of 76 failures pass once
  the hazards are removed.
- `[VERIFIED 2026-12-18]` A higher pin loss weight (pin16) raised object recall in the masked check and here turns
  into clutter: nine times the hazards of the pilot, tightest tap under 70 ms in 10 of 19 active cube passes.
- `[VERIFIED 2026-12-18]` Stage 1 follows the difficulty band in its press rate once sampled without the cut (0.70
  to 0.95 presses a second from easy to demon); stage 2's hazard density shows no reliable trend over bands. The
  cadence condition is close to ignored.
- Lesson for evaluation: **a pass rate must be split by whether the section asks anything of the player.** The
  first number (93%) was the pass rate of empty ground.

### 2.31 Two sampling faults in the s7 grid decoder, and what fixing them does (2026-12-18, TASK-007)

Details and tables: `docs/LEARNED_DESIGN_PLAN.md` §13. Commands:
`.venv\Scripts\python.exe -I scripts\s7_sample_eval.py --tag decode_v2 --out .agent-workflow\deliverables\TASK-007`
and the same with `--decode-mode legacy --tag legacy` (25 min each on the PC in use; local CPU, nothing uploaded).

- `[VERIFIED 2026-12-18 unit test + constant-probability model]` **Confidence-ordered unmasking starves a rare
  class.** A MaskGIT decoder that keeps the most confident cells of each pass keeps the cells that drew the
  majority class and redraws the rest: a model that says "solid: 0.2" everywhere ends with 5% solid cells.
  Revealing in a random order and sampling at temperature 1 keeps 20%. Lowering the temperature does the same
  harm (0.9 annealed to 0.25: 5.7%). This holds for any masked model of a sparse grid.
- `[VERIFIED 2026-12-18, 60 validation chunks]` **A class weight in the loss must be taken out before sampling.**
  Weighted cross-entropy multiplies the odds of the weighted classes by the weight: the pilot (weight 4) expects
  659 pins where 180 are true, and 182 once log 4 is subtracted from the pin logits. A focal loss bends the
  probabilities as well; the correction is in `infer_v2._unfocal`.
- `[VERIFIED 2026-12-18]` **A masked model can only be decoded through states it was trained on.** "All pins
  hidden, solids known" never occurs in v1 training; there the pilot expects 11,054 pins where 335 are true. A
  decoding order needs its masks in the training recipe first (done in the trainer, not run).
- `[VERIFIED 2026-12-18 s7_eval_summary_decode_v2.json against s7_eval_summary_legacy.json]` With both faults
  fixed (decode v2) and no retraining, the pilot draws 128 solid cells
  a second in cube sections instead of 21 (real 128-221) and
  278 instead of 55 in
  ship sections (real 204-453); pin16's hazards fall from 26.1 to
  6.2 a second in cube sections (real 2.9-9.5). Cube candidates that pass
  with a required press: pilot 27.1% to 37.5%,
  pin16 39.6% to 37.5%.
- `[VERIFIED 2026-12-18, the sheets]` **Amount is not design.** The terrain comes as ragged lumps in the air, not
  as floors, platforms or corridors, and hazards ignore it. A ship "corridor" counted as any solid within 4
  blocks of the path in 30% of the columns is met by 93.8% of the pilot's ship
  candidates (real sections: 72%); with a solid above and below, by 14.6% (real:
  37%). Choose measures a pile of lumps cannot pass.
- The old decoder reproduced TASK-006's 192 candidates exactly (layouts, verdicts, press counts) on a PC running
  2.5 times slower, so the 20 s search limit did not turn a verdict there.

### 2.32 A larger s7 training set, and what limits its size (2026-12-18/19, TASK-008)

`.venv\Scripts\python.exe -I scripts\export_pathgrid_data.py --modes cube ship --max-levels-per-band 3500 --cap-per-level 12 --zero-press-cube-keep-rate 0.15 --workers 4 --shard-size 4000 --out data\learned\s7_v2 --summary <file>`
(3 h 41 min), then `scripts\pathgrid_export_check.py --data data\learned\s7_v2`. Details: LEARNED_DESIGN_PLAN §14.

- `[VERIFIED 2026-12-19 export_summary.json]` **19,113 examples (17,312 train, 1,801 val), 3.6 times v1,** not
  the five times planned: the cap of 3,500 levels a band is only reached by hard, harder, insane and demon; the
  rated set has 603 easy and 1,954 normal levels in all. Easy is 3% of the examples (v1: 10%).
- `[VERIFIED 2026-12-19 scripts/pathgrid_export_check.py]` No creator in both splits, no pin outside the
  vocabulary, no identity or path in the folder, every band x mode cell filled in both splits; 4.52 MB on disk,
  725 MB packed in the trainer's memory.
- `[VERIFIED 2026-12-19]` Ship sections the search did not finish: 12.5% (v1: 8.2%); cube 2.3% (2.4%). The PC
  was loaded and the limit is 20 s of wall-clock time `[ASSUMPTION: the cause; not re-run on a quiet PC]`.
- `[ASSUMPTION from the pilot's speed]` With this set and the first settings (patience 5, 20 + 65 minutes) the
  first v2 run was more likely to end by patience than by the clock; the learning rate decays by time, so it
  would have stopped with a high rate. TASK-009 (2026-12-19) set patience 12, at most 400 epochs and 15 + 65
  minutes for that reason (LEARNED_DESIGN_PLAN §14); still not run.

### 2.33 A whole excerpt drawn by the s7 pilot, section by section (2026-12-19, TASK-009)

Design and numbers: LEARNED_DESIGN_PLAN §15. Command: `scripts/generate_level.py data/audio/pixelland.mp3
--s7-direct runs/astra/trained --seconds 30 --s7-band hard --s7-candidates 4 --out
artifacts/generated/pixelland_s7_direct_pilot_smoke` (552 s, exit code 0).

- `[VERIFIED 2026-12-19 report.json of that run]` With the pilot weights the stitcher gets a level that is
  playable (sm) in the simulator from 8 of 8 sections (38 candidates: 57.9% pass alone, 44.7% also keep the
  band's limits for one stretch, 31.6% are active as well). The picture is the pilot's lumps in the air with a
  few spikes to jump: a pipeline proof, not a level.
- `[VERIFIED 2026-12-19]` A candidate that passes the simulator can ask for an 8 ms tap (5 of 22 passing
  candidates were under 70 ms). Choosing by "passes" alone would have cost the whole level its verdict.
- `[VERIFIED 2026-12-19 ship_join_trial.json]` A section that is fair alone (175 ms) can get a 4 ms tap on the
  path the whole-level search takes; the level is checked as a whole and such a section laid flat (counted).
- `[VERIFIED 2026-12-19]` Band sm's `portals_per_s` counts every portal of a stack and `max_mode_changes` is 10:
  a first version that landed each ship section as a cube failed on the first and could not have passed a whole
  song on the second.
- `[VERIFIED 2026-12-19 simulator]` A ship lying on its corridor's floor has its centre at y = 15 like a standing
  cube; the simulator also reports "on ground" for a ship pressed against the ceiling (y = 261.7). A level
  started in ship mode at ground height has the corridor (0 to 300) of a ship portal on the ground.
- Reuse: copy mode's `rect_objects` lays the blocks (no second tiler); `music_v2.requests`,
  `assemble_v2.generate` and `_score`, `playability.comfortable`, `boundaries.check_flying`, `validate_quick`
  unchanged.

### 2.34 The first v2 run of the s7 model, and four whole songs drawn by v1 and v2 (2026-12-19, TASK-010)

Numbers, tables and commands: LEARNED_DESIGN_PLAN §16. Files: `.agent-workflow/deliverables/TASK-010/`
(`s7_eval_summary_task010.json`, `..._pinsjoint.json`, the sample sheets, `s7_direct_eval.json`), the four runs in
`artifacts/generated/{pixelland,werq}_s7_direct_{v1,v2}/`. Everything is a simulator verdict; nothing was played.

- `[VERIFIED 2026-12-19 Kaggle CLI + metrics.json]` The v2 run (17,312 train examples, three mask modes, pin
  weight 4, 15 + 65 minute budgets) took 41 minutes and 0.67 GPU-hours on a T4: both stages stopped on patience
  (stage 1 best at epoch 78 of 91, stage 2 at epoch 10 of 23). Local parity passes on the smoke kernel's and the
  trained weights.
- `[VERIFIED 2026-12-19 s7_eval_summary_task010.json]` Same seeds, conditions, decoder and candidate count: v1 and
  v2 pass 69.8% of 96 candidates each (the same pattern in only 6 of 24 conditions). v2's path model is better
  (cube paths without a press 2.7% against 21%; real sections 12-25%). v2's grid model draws less than half of
  v1's terrain (solid share of the free cells 0.055 against 0.111), frames no ship section (0 of 48; v1 0.146,
  real 0.22-0.35), and 9 of its 25 cube passes need a tap under 70 ms (v1: 4 of 24).
- `[VERIFIED 2026-12-19 s7_eval_summary_task010_pinsjoint.json]` Decoding v2 with the pins drawn jointly instead
  of after the terrain changes nothing of that (82 against 89 solid cells a second, framed rate 0): the sparse
  terrain is the weights, not the decoder order.
- `[VERIFIED 2026-12-19 report.json of the four runs]` Full-length Pixelland (234 s) and Werq (162 s) come out
  playable (sm) in the simulator from both weights, with 3 to 7 flat sections each (5% to 14% of song time), all
  of them cube sections and 18 of 20 laid flat for a tap of 4 to 63 ms found by the whole-level check. A third of
  the candidates are fair and active. Taps meet beats as often as chance would. 45 to 84 minutes a level.
- `[VERIFIED 2026-12-19 pixelland_s7_direct_v1_repair1/report.json]` A whole-level check that repairs one section
  a round does not converge on a long level: the first run ended not playable with five tap windows left. The
  repair now lays flat every section a round flags.
- `[VERIFIED 2026-12-19 kernel log]` With mask modes mixed, stage 2's auxiliary loss turns up after epoch 10 while
  the solid and pin losses still fall; the best epoch is chosen on their sum.
- `[VERIFIED 2026-12-19 v2_vs_benchmarks.json, scripts/s7_benchmarks.py]` Measured on the written files next to
  the Hybrid and Flow levels of the same songs: a designed level keeps 73-74% of its solid area in pieces of four
  blocks or more and 79-84% of its top surfaces in runs of three blocks or more, and its cube stands on blocks
  44-53% of its standing time; the model's levels 41-46%, 2-16% and 6-18%. Taps on a beat: 59% (Pixelland Hybrid
  and Flow) and 41% (Werq Flow) against 24-34%.
- `[VERIFIED 2026-12-19 same_mask_*.json]` Same masked cells of 64 `s7_v2` validation sections: typed F1 0.032
  (pilot), 0.153 (pin16), 0.110 (v2); solid IoU 0.822, 0.817, 0.854. pin16 as a third free-generation arm: pass
  0.740, framed rate 0, 61 and 121 solid cells a second.
- `[VERIFIED 2026-12-19 report.json of the four runs]` 14 of the 18 sections laid flat by the whole-level check
  had a second fair candidate that was never tried.
- Reading: more data and the new masks improved the paths and not the drawing. The next step is a decision about
  the grid model's objective or representation (a decision record once the reviewer and the developer have
  chosen), not a longer run.

### 2.35 Short taps on every press, and ship terrain by weights and pin order (2026-12-19, TASK-011)

Tables, definitions and commands: LEARNED_DESIGN_PLAN §17. Files: `.agent-workflow/deliverables/TASK-011/`
(`tap_windows_report.json`, `ship_matrix_report.json`, `ship_shared_paths_v2_s20261218.npz`). Measurements only;
no default changed. Simulator verdicts, apart from the player feedback quoted.

- `[VERIFIED 2026-12-19 tap_windows_report.json, scripts/s7_tap_windows.py]` With each required cube press
  replaced by a 4-tick tap and swept in time, all eight benchmark levels have taps with a window under 70 ms:
  22-24% of the presses in the designed levels (Pixelland Hybrid, Flow, Pulse; Werq Flow), 27-46% in the four
  drawn by the s7 model (on the own obstacle alone 20-21% against 24-35%; the rest are narrow only because the
  next saved press stays fixed). All eight are playable in the simulator. Six replay to the end with every cube
  press as a 4-tick tap; the two s7 v2 levels die at their one hold-only press. Presses held from a cube into a
  ship portal (1-4 a level) are kept as saved and not measured.
- `[VERIFIED 2026-12-19 tap_windows_report.json + playtests/2026-12-18_pixelland_flow.md]` The level a player
  enjoyed (Pixelland Hybrid) fails the check with 50 of 225 taps under 70 ms. The check as a yes/no gate is
  stricter than the one human verdict; only the share differs between designed and model levels.
- `[VERIFIED 2026-12-19 tap_windows_report.json]` `comfortable` reports no window under 70 ms on any of the eight
  because it presses earlier and holds: a median of 45-51 ticks earlier and 34.5-42 ticks held (range over the
  eight levels) on the presses where it says 70 ms or more, the tap says less and it holds longer than saved
  (13-46 a level). 24 to 50 presses a level are wide for it and under 70 ms for a tap. In Pixelland s7 v1 the first press is wide on its own obstacle (320.8 ms; saved route and comfortable
  320.8 ms) and has 4.2 ms only as a sequence window, because the next saved press does not move with it. Tight
  on their own obstacle are press 1 (16.7 ms; comfortable 312.5 ms, held 33 ticks) and press 2 at block 27
  (29.2 ms; comfortable 420.8 ms, held 52 ticks), where the developer died.
- `[VERIFIED 2026-12-19 ship_matrix_report.json, scripts/s7_ship_matrix.py]` On the same 48 ship paths (v2 path
  model, seed 20261218), with the pin order the decoder ran checked against the one asked for: v2's grid model
  draws 64-65 solid cells a second with pins joint or after and frames no section: the pin order is ruled out.
  The pilot draws 156-159 on those paths as trained (joint), framed rate 0.042. The pilot with pins after floods
  (727 cells a second, 17% pass): a control, not a candidate.
- `[VERIFIED 2026-12-19 ship_matrix_report.json + TASK-010 s7_eval_summary_task010.json]` The paths are
  implicated as well as the grid weights. Pilot grid model on its own paths (TASK-010): 278.2 solid cells a
  second, framed 0.146; on v2's paths: 158.9 and 0.042; v2 grid model on v2's paths: 65.4 and 0. The first step
  compares two separate runs, so no share of the drop is assigned to either. `[UNVERIFIED]` which of the three
  differences between the grid weights (training data, mask modes, saved epoch) matters.
- `[VERIFIED 2026-12-19 ship_matrix_report.json]` Pass rates do not show it: 85-88% of 48 in the three arms that
  do not flood, best of 4 always 100%.
- `[VERIFIED 2026-12-19 runs/s7_v2/trained/metrics.json]` Stage 2 of v2 was saved at epoch 10 of 23 (lowest
  validation sum). Solid plus pin loss was 3% lower at epoch 16 and the solid loss 10% lower at epoch 22, while
  the auxiliary loss rose from 2.07 to 2.48. `[UNVERIFIED]` whether a later epoch draws more: no later checkpoint
  exists, and the curve cannot show it.
- Reading: neither finding supports a quick fix. A tap gate needs a threshold set on played levels; the ship
  terrain is not a decoder setting, and both the v2 path model and the v2 grid model have a part in it.

### 2.36 An offline readability ranker against two simple rules (2026-12-20, TASK-012)

Method, tables and hashes: LEARNED_DESIGN_PLAN §18. Files: `.agent-workflow/deliverables/TASK-012/`. Labels are
synthetic proxies; no player judged anything; no default changed.

- `[VERIFIED 2026-12-20 ranker_vs_rules_report.json, scripts/s7_readability_ranker.py]` Pairs ordered as labelled:
  ranker 97.5% on 1,820 internal test pairs and 98.5% on 3,860 pairs of held-out families; composite rule 93.6% and
  93.6%; continuity rule 85.3% and 88.4%. Weakest for the ranker: hazard separation, 90.7% and 93.9%.
- `[VERIFIED 2026-12-20 pixelland_werq_diagnosis.json]` Designed levels score above both s7 versions for all three
  scorers. The ranker puts flat filler above drawn cube sections in 26%, 52%, 18% and 67% of comparisons (Pixelland
  v2, v1, Werq v2, v1); the rules, which carry a fixed penalty for flat, in none.
- `[VERIFIED 2026-12-20 matched_comparison_report.json, scripts/s7_readability_compare.py]` On one pool of 20 sections
  the ranker switched 8 of 12 cube choices, with mixed effect on the structure numbers, and no ship choice (0 to 2
  active candidates a section). All six joined levels pass the simulator and none passes the short-tap check.
- `[VERIFIED 2026-12-20 scratch reproduction + tests/test_readability_ranker.py]` The first freeze had feature faults
  found in review (HAG-27) and was replaced once, same seeds.
- `[ASSUMPTION]` That the score follows what players find readable. Tests: the blind set HAG-20 and a person's look at
  `human_review/`.

### 2.37 A whole-block cube builder from stage-1 routes: reproduction, ten held-out sections, press times against the song (2026-12-20, TASK-013)

Method, tables and hashes: LEARNED_DESIGN_PLAN §19. Files: `.agent-workflow/deliverables/TASK-013/`. Simulator
statements only; no player judged anything; no default changed.

- `[VERIFIED 2026-12-20 scripts/wb_v2_eval.py repro]` The outside pilot's builder (HAG-60), copied byte for byte into
  `gdmaker/learned/whole_block_v2.py`, reproduces exactly on Pixelland sections 2 and 5: 8 of 8 candidates pass, every
  compared value equal to `desktop-evidence/HAG-60/metrics.json`.
- `[VERIFIED 2026-12-20 scripts/wb_v2_eval.py ten, wb_v2_report.py compare]` Frozen, on the ten sections of HAG-56 and
  the same forty routes: 10 of 10 sections with a passing piece for both versions; press-count error 0.85 mean and
  3.97 largest (v1: 2.22 and 4.13; bars 0.75 and 1.50, both missed); 66 spikes against 44; 5 hold-only presses
  against 1; all 41 builder presses are needed (the player dies without each).
- `[VERIFIED 2026-12-20, same run]` The builder's presses are no closer to the song than chance: 20% within 35 ms of
  a half-beat (chance 28%), 15% of a beat (14%), 2% of an accent (8%). Its lattice is sixteenths of the section, which
  starts where sonora's section starts, not on a beat.
- `[VERIFIED 2026-12-20 scripts/wb_v2_report.py join]` 33 s of Pixelland from eight builder pieces, no flat stand-in:
  playable (sm) in the simulator, read back from disk and replayed past the goal; 0 ordinary taps under 17 ticks; 4
  presses that only work held.
- `[ASSUMPTION]` That whole blocks with grounded spikes read better to a player than the grid model's fragments.
  Test: the developer's look at the previews, or a try of the level.

### 2.38 Whole-block builder v3: presses placed on real beats, every press a short tap (2026-12-20, TASK-014)

Question: §2.37 found the second whole-block builder's presses no closer to the song than chance, with presses that
only work held. Can a builder place the press on a real beat first and draw the blocks around it, and what does that
cost? Full account: LEARNED_DESIGN_PLAN §20. Files: `.agent-workflow/deliverables/TASK-014/`.

- `[VERIFIED 2026-12-20 simulator sweep, scratch script]` At 1x a 4-tick tap clears a one-block step up anywhere
  in a 94-tick range before it, a two-column deck gap in 84 ticks, a one-block step down over a spike in 70, a
  single ground spike in 57, a double in 35. A two-block step down over spikes needs no press at all (walking off
  clears it), nor does a one-block step down whose only spike is in the next column: v2's step-down jumps were
  never forced.
- `[VERIFIED 2026-12-20 scripts/wb_v3_eval.py run; scripts/wb_v3_report.py compare]` Ten held-out sections, same
  forty stage-1 routes as v1 and v2: 35 of 40 candidates pass (v2 33, v1 31), 10 of 10 sections. On the builder's
  route: alive with every press as a 4-tick tap 10 of 10, hold-only presses 0, taps under 17 ticks 0, tightest
  window 187.5 ms. Presses within 35 ms of a beat 84.6% (chance 13.8%), of a beat or half-beat 94.9% (27.7%), of a
  strong onset 25.6% (8.3%); v2: 14.6%, 19.5%, 2.4%. All 39 presses needed.
- `[VERIFIED same]` Costs: press count on the eight body sections 0.41 mean, 0.97 largest (v2 0.17, 0.44); route
  events moved by 120 ms in the median to reach a beat; the simulator's own search still finds hold-only presses on
  these pieces (10, against 5 on v2's), which is a statement about the search's route, not the builder's.
- `[VERIFIED 2026-12-20 scripts/wb_v3_report.py join]` Pixelland 0 to 33 s from eight pieces, no flat stand-in:
  340 objects, replayed from the file past the goal with 35 four-tick taps (34 on beats), playable (sm) in the
  simulator, 0 hold-only presses, 0 taps under 17 ticks, `passes_playtest_checks` true; not played.
- `[ASSUMPTION]` That presses on detected beats feel on the music. The alignment is by construction; sonora's
  beats lag true onsets by about 18 ms. Test: the developer plays previews A (v2) and B (v3).

### 2.39 Real cube sections written as structures and drawn again from the words alone (2026-12-20, TASK-015)

Question: §2.37 and §2.38 drew a few shapes by hand; the s7 grid draws lumps. Does a short list of named structures
keep what a rated cube section asks of the player? No training. Full account: LEARNED_DESIGN_PLAN §21. Files:
`.agent-workflow/deliverables/TASK-015/`.

- `[VERIFIED 2026-12-20 scripts/cube_struct_eval.py study]` 182 training sections, the original's presses replayed on
  the rebuilt section: a plain 30-unit grid keeps 140, a plain 15-unit grid 159, a 30-unit grid with every offset over
  one unit written 182, for 5% more words.
- `[VERIFIED 2026-12-20 scripts/cube_struct_eval.py val, frozen before]` 457 standard held-out sections: the same
  route survives on 444 (97.2%; easy 94.9, normal 99.0, hard 96.9), 4-tick taps on 442 of 447, solid overlap 0.996,
  hazard match 0.9997. Every bar met. 453 sections at other speeds, sizes or gravity: 442 (97.6%).
- `[VERIFIED same, diagnosis afterwards]` The 13 failures: six dropped offsets of one unit or less, five edges drawn
  together, one entry height below the ground, one most likely its rounded entry height. A one-unit change can decide
  a route: overlap of 0.98 says nothing about survival.
- `[VERIFIED 2026-12-20 scripts/cube_struct_audit.py duplicates]` 164 of 7,644 training sections are near-copies of, or
  in one family with, validation sections although no creator is shared; the largest family are remakes of the game's
  first levels. A creator split alone does not keep copies apart.
- `[VERIFIED 2026-12-20 dataset_audit.json]` Easy, normal and hard levels do not differ by section: 1.04, 1.04 and 1.05
  required presses a second in the median.
- `[ASSUMPTION]` That a model can write such lists. Test: TASK-016, after an independent review of this step.

### 2.40 Structural Cube sequence model (2026-12-21, TASK-016)

The [evaluation](../.agent-workflow/deliverables/TASK-016/lm_eval_summary.md) shows better prediction with larger training subsets and intact context. Raw active short-tap Cube yield was 7/36 versus 1/36 for the n-gram and 9/36 with altered history. Of 12 Normal samples only one combined basic success, a 17-tick minimum and game-checked IDs. Separate predictive improvement from reliable route generation. No player test or GPU run.

- `[VERIFIED 2026-12-21 scripts/cube_struct_lm_eval.py score]` On 456 held-out standard sections, negative log probability a word: 1.369 (100% of the data), 1.490 (50%), 1.708 (25%) against 1.872 for the full n-gram; the full model is better in 97% of sections and in every band (95% intervals over whole levels above zero). The second half after its own first half: 1.364; after another section's: 1.745.
- `[VERIFIED 2026-12-21 scripts/cube_struct_lm_eval.py audit]` 36 raw samples an arm, nothing filtered: route, a required press, 4-tick taps and a cube exit in 7 (model), 1 (n-gram), 9 (another section's history), 3 (temperature 1, no cut), 25 (real sections, same headers).
- `[VERIFIED 2026-12-21 replay of the saved samples]` 23 of the 30 samples whose search stopped in the first 10% die within two blocks whatever the input; 11 put a solid where the player appears (real sections: 0). The model does not place its first structures against the spawn (LEARNED_DESIGN_PLAN §22.2).
- `[ASSUMPTION]` Giving the model the support under the player's feet as context removes most of these failures. Test: the entry counts of §22.2 on fresh raw samples.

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

### D-014 M5a: which real-level chunks a generated level may contain (2026-11-26)

- **Context:** the developer wants levels that look designed, not single spikes on flat ground. The quickest source of real structure is real levels, but DATASET.md section 7 says dataset levels are other players' work and their content must not be surfaced.
- **Options:**
  1. Place any chunk that passes the simulator (2,829 patterns). Most of them exist in exactly one level, so a generated level would contain recognisable pieces of specific people's levels.
  2. Place only chunks that several creators built independently. Fewer and simpler patterns, but they are common vocabulary, not anyone's design.
  3. Place no real chunks at all; only train a model on them.
- **Evidence:** 5,121 of 5,750 distinct chunks come from a single creator; 380 from three or more (234 after the simulator).
- **Decision:** option 2 with a threshold of 3 creators (`cube.patterns.min_creators`), plus a cap for anything rarer if the threshold is ever lowered (at most 3 chunks per training level, never two in a row). The one-off chunks stay in the library file as training material for a generative chunk model (M5b, Kaggle), which is option 3 for everything rare.
- **Revisit if:** the developer decides otherwise (their call), or the chunk model produces enough new shapes to make copied ones unnecessary.
- **Revised by the developer on 2026-11-26** (review of RAIZHELL g1, §2.20): "You are explicitly allowed to reproduce existing dataset structures and patterns." Fidelity to real levels comes before novelty.
  - `configs/generate_patterns_f1.json` therefore places real chunks from any number of creators (`min_creators` = 1) and no model-invented chunks.
  - Kept from the old decision: chunks are at most 16 blocks wide, at most 3 come from one real level and never two in a row, so no stretch of a real level is rebuilt.
  - Unchanged hard rules: the dataset and the library are never redistributed; publishing a generated level is the developer's own act. A level built this way contains short pieces of other players' levels `[my note for that moment, not a decision]`.

### D-015 Longer stretches of one real level may be reused (2026-11-26)

- **Context:** single real pieces on flat ground (f1) obey the developer's two rules but are as sparse as the baseline. Real levels look built because their obstacles are joined; rebuilding that means taking several consecutive pieces of one level, which D-014 had capped at 3 pieces per level and never two in a row.
- **Options:** keep the cap; allow runs of consecutive pieces; allow whole sections unchanged.
- **Evidence:** f1 has 20 gameplay objects per 100 blocks against 382 in real levels (§2.20).
- **Decision (developer):** "Yes, allow stretches": a generated level may reuse longer stretches of one real level, lightly adapted. Implemented as terrain mode (`configs/generate_terrain_t1.json`): the pieces, their order and their relative floor heights come from the level; the flat floor between pieces is re-spaced to the music; floors are rebuilt from plain blocks. A run is not reused inside a level while unused ones remain.
- **Still in force:** the dataset and the library are never redistributed; publishing a generated level is the developer's own act. A terrain level contains recognisable stretches of other players' levels.
- **Revisit if:** levels are to be published, or a creator objects.

### D-016 Source levels must be rated and popular; playability bar = Stereo Madness (2026-11-26)

- **Context:** terrain mode drew almost only from unrated, little-known levels and produced levels simpler than the game's first official one.
- **Decision (developer):** (1) "everything in Stereo Madness is fair game": band `sm` replaces `easy` for new levels; (2) only rated and popular levels are sources.
- **How it is applied:** `m5_patterns.py mine --min-stars 1 --min-downloads 10000 --allow-moving`; 10,000 downloads is my choice `[ASSUMPTION; below the lower quartile of rated levels]`. Library `r1`, config `configs/generate_terrain_r1.json`.
- **Consequence to watch:** far less material (pilot: 24 runs from 4 files), until moved objects, object classes and piece width are dealt with.
- **Revisit if:** the developer wants a different popularity threshold, or featured/epic levels only.

### D-017 Timing windows are measured along a comfortable way of playing; `sm` tap limit 70 ms (2026-11-26)

- **Context:** step 2 of the M5 redesign measured the real Stereo Madness. With the windows as measured since M2 (each press alone, the others where the search put them, one-tick presses) the level failed its own band: 34 of 77 taps under 45 ms.
- **Options:** (a) keep the measure and accept that real levels cannot be judged; (b) centre every press and measure again; (c) re-time from left to right with press-and-hold in cube mode; (d) a search that prefers wide windows.
- **Evidence:** (b) halves the window at every step of a jump chain (jump 118 units, slabs 120 apart). (c) gives Stereo Madness 71 ms at its tightest tap, a squeezed triple spike, and leaves single obstacles on flat ground unchanged (grid triple spike 46 ms both ways). (d) would need changes inside gd-levelgen's search.
- **Decision:** (c), `playability.comfortable`, used by `boundaries.check_timing` and by the section dataset. The `sm` limit moves from 45 ms to **70 ms**: the tightest tap Stereo Madness asks is 71 ms. `timing_windows` stays for UFO taps, for the cases where re-timing finds no way, and for `gdmaker.sync`.
- **What it changes for generated levels:** a triple spike on the 30-unit grid (46 ms) is no longer inside `sm`; spikes 26 units apart are. Chains of jumps are judged as a player plays them.
- **Limits:** still a lower bound (another route may be more comfortable); in a level with flying parts the windows are right stretch by stretch only; the press-and-hold rule rests on the simulator's cube `[ASSUMPTION: the game behaves the same; the gotcha "holding makes the cube jump again the moment it lands" was seen in-game on 2026-11-22]`.
- **Revisit if:** an in-game test shows a window that the measure calls comfortable and a player cannot hit, or the developer wants the grid triple spike back (then the limit is 45 ms and Stereo Madness is no longer the bar).
- **Amended 2026-11-29:** when one press has no working moment in the re-timing, only that press keeps the search's moment and window (`retimed` False) and the pass goes on from the search's state; before, the whole level fell back to the search's raw windows (Volatile Reaction c1: 10 false violations from its first stretch on, caused by one press after a ship stretch at 85.6 s). Levels where the re-timing worked are measured exactly as before.

### D-018 Copy mode: real sections pasted onto the song, one source level per piece (2026-11-29)

- **Context:** the learned section generator failed its stop rule (run R, M5_REDESIGN §18) and was dropped. Terrain mode stays sparse: a few thousand short pieces, mostly single spikes on flat ground.
- **Decision (developer, 2026-11-29):** "Go ahead with the copying of level portions instead of generating them." Presses are matched to the song's important beats; parts of the song without important beats still get a copied piece, never bare floor; "no 2 sections are from the same level yet still being playable".
- **How it is applied:** `scripts/build_copy_index.py` (which sections, M5_REDESIGN §19), `gdmaker/generate/copy.py`, `configs/generate_copy_c1.json`. A piece is a real stretch between two places where the player stands with the button up; it is moved up or down to the current height, the ground rebuilt under it only if the original was played on the ground. One source level per piece and level (a copy counts as its original).
- **What is new in the game:** stretched blocks (block 1 with scale keys 128/129) and ground spikes 9/61 (with hitbox twins written as them). The simulator models both from the game's object table; the in-game check is the copy calibration level. Until it is played, copy-mode levels are "playable (sm) in the simulator, pending the calibration".
- **Consequence:** levels are made of other players' work, more than before (whole stretches of up to 8 s). They stay on the developer's PC; the dataset, the index and the levels are never redistributed; publishing remains the developer's manual act and choice (CLAUDE.md).
- **Revisit if:** the calibration level shows a hitbox difference; the bars C1-C6 fail; or the developer wants other speeds (0.5x and 2x are 35,000 more played cube sections) or more object classes.

### D-019 Web tab inside sonora; the model chooses, the code places (2026-11-30)

- **Context:** the developer played RAIZHELL f1 ("it seems good, just that some parts may be too difficult") and asked for the web part: upload in sonora, a new tab for the level, a difficulty choice, modes as a checklist, "all sorts of configurations", decoration bare / copied / new, new decoration "generated by AI, based on the moods and other stats of the song", one or more `.gdlvl` files as output.
- **Options considered:** a service and site of gd-maker's own (the old M7/M8 plan); a tab in sonora that starts gd-maker as a process (chosen: the developer asked for exactly this, sonora already has upload, analysis, a job model and a language model client); letting a model write level objects directly (rejected: models invent object IDs and keys, and nothing would guarantee that gameplay is untouched).
- **Decisions (developer's answers, 2026-11-30):** it should run on a hosted site too; the designer uses sonora's free model (Pollinations); sonora's frontend and backend may be changed for this.
- **How it is applied:** ARCHITECTURE "Web tab" and "Decoration d1". The model gets the song's measurements and mood labels (no audio, title, artist or file name) and a closed list of looks, shapes and fields; its answer is data that `design.clean` checks and repairs; a rule-based designer does the same job when there is no model or its answer cannot be used. The placer only uses object IDs and keys looked up in data (§2.26).
- **Hosted site:** not deployed. It would need gd-maker, the simulator core and the section library on the server, minutes of CPU per level, and may offer only bare and new decoration: copied decoration is other creators' blocks and art (CLAUDE.md: never redistribute dataset levels). Bare and new-decoration levels are still made of other creators' section layouts, which D-018 already keeps on the developer's PC, so going live needs the developer's explicit decision on that point too.
- **Unproven:** the look in the game; whether a free model's choices are better than the rules'; every option's effect on how a level plays (first values). "World class" is the goal the developer set, not something this version can claim.
- **Revisit if:** the in-game check shows layer, colour or trigger behaviour that differs from the picture; the developer wants the site live; or the options need to steer more than section choice.

### D-025 Design first, beats as a guide (2026-12-15)

- **Context:** phase A (D-024) met every measured bar and was rejected next to Stereo Madness: masses of blocks, no repeated patterns, no sky layer, no quiet, a predictable ship (playtests/2026-12-15_trajectory_a1.md).
- **Options considered:** (a) rework phase A's builder piece by piece against new numbers; (b) a generator that composes designed patterns and layers first and asks the simulator only whether they are fair (chosen).
- **Decision (developer, 2026-12-15):** stop measuring jump by jump; beats are a reference point, gameplay design and creativity come first. `gdmaker/generate/design/` builds cube and ship stretches from patterns of thin pieces and ground/sky layers (CREATIVE_PLAN §10). Band `sm` still decides fairness; on-hit sync (D-023) and the phase A margins are reported, not bars.
- **Revisit if:** the developer finds the designed levels too loose on the music in the game.

### D-023 Trajectory bar T2 is the on-hit replay (2026-12-15)

- **Context:** slice 1's Pixelland level had 85 of 89 taps "on the beat" by `sync.measure` (D-012), which times taps on the search's raw path. All four misses were the second press of a two-press chain, measured with the first press where the search happened to put it (up to ~190 ms from its hit). Every cube stretch of all five songs survives with each required tap moved exactly onto its hit (RESEARCH §2.28, TRAJECTORY_PLAN §11).
- **Options considered:** (a) keep T2 on `sync.measure` and make chains survive any first-press position the search may pick (costly: a full window scan per position); (b) measure on the comfortable path (`sync.tap_windows`, what copy mode's aimed sync uses; all 89 inside); (c) the on-hit replay: D-012's "a player pressing exactly on the hit survives" taken literally (chosen).
- **Decision (developer, 2026-12-15):** T2 for the trajectory generator is the on-hit replay in `scripts/traj_eval.py`: every cube stretch survived to its end with each of its required taps (one press of the search's own length) moved onto its musical hit. `sync.measure`'s numbers stay in every report. Other generators keep D-012 as it was.
- **Limits:** the replay keeps the search's own press lengths and its ship inputs, so it is judged stretch by stretch; it says a press exactly on each hit works, not how wide the window around each hit is (T1's timing check covers that).
- **Revisit if:** a level passes the replay and the developer finds a press off the beat in the game.

### D-022 A trajectory generator, beside copy mode (2026-12-15)

- **Context:** a design review by another model (`gemini_advice.md`, this repo) proposed building original levels "trajectory first". Checked against the code and turned into `docs/TRAJECTORY_PLAN.md`; the developer asked for it as **a new venture that keeps copy mode as the fallback**.
- **Options considered:** (a) keep improving copy mode only (it still waits for its in-game calibration; its levels are other creators' work and cannot be served publicly); (b) another learned generator (run R's lesson: no); (c) the M3 baseline's calibrated placement scaled up from single obstacles to calibrated terrain motifs (chosen).
- **Decisions (developer, 2026-12-15):**
  - **A.** The trajectory generator may build original shapes from allow-listed, in-game-checked objects. The fidelity rule of 2026-11-26 ("no invented shapes by default") keeps applying to copy mode.
  - **B (option 2).** A terrace is filled down to the ground and the fill counts as part of it (the walls and floor of a pit are what the player sees and dies on). Nothing is added for looks only; ceilings and overhead blocks wait until the developer has played this.
  - **C.** One speed (1x) until the cube part works.
- **Isolation:** copy mode's code, configs and indexes are not changed; the work is on the branch `trajectory`; the tag `copy-c1` marks the last commit before it. New code lives in `gdmaker/generate/trajectory/` and `gdmaker/timemap.py`.
- **Developer's notes for building (2026-12-15):** floors start at any x, joined with overlapping full blocks, never gaps or thin slivers; get density from elevation (climb to rows 2-5 early, the ground mainly for the spike beds of pits); presses on consecutive beats (under about 0.65 s apart) get multi-press chains simulated per song in slice 1, not rest spots or a fixed-BPM table.
- **Revisit if:** the developer finds trajectory levels unreadable or dull in the game (then: back to copy mode, which is unchanged), or the in-game calibration of copy mode passes and the developer prefers its look.

### D-021 The site puts copied decoration first (2026-11-30)

- **Context:** the developer played decoration d2 and it was all black; d1 had been rejected for having no colour. Their words: "carry on building the site, prioritising the 'copied decorations' option over the bare and bare with new decorations options. We can modify the latter later."
- **Options considered:** (a) find the d2 fault first (refused by the developer's order of work); (b) hide the designed decoration (not asked for; it stays, marked experimental, with the in-game result on the page); (c) make the copied path complete and honest on the page (chosen).
- **Decision:** copied is the first and default choice. A copied result shows the level as the game draws it, where every stretch of the song comes from, and the list of source levels; levels are kept across reloads; several levels download as one zip.
- **Credits:** a copied level is other creators' work put together, so every result names its sources (level name, ID, stars). The dataset has no creator names `[VERIFIED 2026-11-30: raw records carry `player_id` only]`.
- **Limits that stay:** copied decoration is never offered on a public server (CLAUDE.md: never redistribute dataset levels; sonora refuses it in public mode) and the page says the level is not for upload. A hosted site could therefore only offer bare and designed decoration, the two options the developer has set aside: **the hosted site and the copied priority pull in opposite directions**, and that is the developer's decision to make.
- **Unproven:** no copied level made through the tab has been played. `look.png` comes from the same renderer whose picture of d2 did not match the game in play; for a full copy it draws the source levels' own objects and colours, which is a different path from d2's triggers, but it is still a picture. Fades, glow, moving objects and effects of the sources are not copied or not drawn.
- **Revisit if:** the developer wants the site public (then decide what a public server may offer), or reports that a copied level looks unlike its picture.

### D-020 Decoration d2: a level must have colour (2026-11-30)

- **Context:** the developer saw decoration d1 in the game and rejected it: no colour, not pleasing (`playtests/2026-11-30_decoration.md`).
- **Options considered:** (a) lighten d1's fills and keep the rest; (b) take block designs from rated levels (that is the "copied" decoration, other creators' art, and stays its own option); (c) let the language model decide more (object IDs, positions): refused, a model's answer stays data that code can check; (d) a rule that guarantees colour, plus a richer drawing of blocks and background (chosen).
- **Evidence:** RESEARCH §2.27 (400 rated levels: bright or vivid blocks, or dark blocks on a vivid background).
- **Decision:** `configs/decoration_d2.json` and the rules in `design.repair_scene`: block/background contrast of at least 3, one of the two vivid, background luminance at most 0.32 (was 0.2). The language model's task says the same in words; the rule is enforced on its answer and on the rule-based designer alike. d1's own palette is a test case that must come out repaired.
- **In the game (2026-11-30, developer, played): all black.** Not the look that was designed; cause unknown (`playtests/2026-11-30_decoration.md`). Everything below about d2's look is therefore untested.
- **Unproven:** how d2 looks in the game; whether a background up to a luminance of 0.32 keeps every hazard readable in play (the official levels' own blue is 0.22); whether seams and bar-line shapes read as designed or as busy.
- **Revisit if:** the developer's verdict on d2 names a specific fault (it becomes a rule, as with the pad under hanging spikes), or asks for block designs beyond a gradient (then: mine block designs of rated levels as *patterns of object classes*, not as copied art).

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
| 2026-12-23 | First 33 s of Pixelland drawn by the structure model `lm_100`, best of 16 a section (TASK-017) | `scripts\cube_struct_lm_preview.py dev`, `rehearse`, `freeze`, `build`; `scripts\cube_struct_lm_preview_report.py` | 26 of 80 candidates pass, 5 of 5 sections filled, no stand-in; 113 objects, 16 taps, tightest 79.2 ms, playable (sm) in the simulator and `passes_playtest_checks` true, not played; 69% of the ride on bare ground, taps on beats no better than chance (12% against 14%); build 4.6 min on the CPU, 0 GPU. LEARNED_DESIGN_PLAN §23 |
| 2026-12-20 | Whole-block cube builder from stage-1 routes: reproduction, ten held-out sections, joined preview (TASK-013) | `scripts\wb_v2_eval.py repro`, `freeze`, `ten --at-most 3` (repeat); `scripts\wb_v2_report.py compare`, `join` | exact parity with HAG-60 (8/8); ten sections: 10/10 pass, press error 0.85 mean / 3.97 max (bars missed), presses on the song no better than chance, 5 hold-only presses; 33 s of Pixelland playable (sm) in the simulator, 4 hold-only presses. LEARNED_DESIGN_PLAN §19 |
| 2026-12-20 | Whole-block builder v3: presses on real beats, short taps only (TASK-014) | `scripts\wb_v3_eval.py dev`, `freeze`, `run --at-most 3` (repeat); `scripts\wb_v3_report.py compare`, `join` | 10 of 10 held-out sections, 35 of 40 candidates; builder's route: 4-tick taps alive 10 of 10, hold-only 0, under 17 ticks 0; presses within 35 ms of a beat 84.6% (chance 13.8%), beat or half-beat 94.9% (27.7%); press-count error on the eight body sections 0.41 mean (v2 0.17); joined 33 s of Pixelland playable (sm) in the simulator, `passes_playtest_checks` true, not played | LEARNED_DESIGN_PLAN §20; §2.38 |
| 2026-12-21 | Small NumPy model over the cube structure words, n-gram baseline, 25/50/100%, context test, raw generation (TASK-016) | `scripts\cube_struct_lm_eval.py cohort`, `tune`, `pilot`, `train --share 1.0 / 0.5 / 0.25`, `pick`, `freeze`, `score`, `sample`, `audit --minutes 60`, `copies`; `scripts\cube_struct_lm_report.py summary`, `sheets` | held-out 1.369 against 1.872 (n-gram); good raw samples 7/36 (model), 1/36 (n-gram), 9/36 (other history), 25/36 (real); 23 of 30 early failures die within two blocks; training 26-39 min a share, 0 GPU. LEARNED_DESIGN_PLAN §22 |
| 2026-12-20 | Cube sections as structures: audit, grid study, held-out reconstruction (TASK-015) | `scripts\cube_struct_audit.py index`, `duplicates`, `clutter`; `scripts\cube_struct_eval.py types`, `study_routes`, `study`, `study_report`, `freeze`, `val`; `scripts\cube_struct_report.py extract`, `audit`, `summary`, `sheets` | 444 of 457 standard held-out sections keep their route, all bars met; 442 of 453 others; see §2.39; about 25 min of route searches for the study, 65 min for validation |
| 2026-12-20 | Offline readability ranker against two rules (TASK-012) | `scripts\s7_readability_data.py --out runs\readability\v2 --per-family 60 --seed 20261219`; `s7_readability_ranker.py train ... --seed 0`; `s7_readability_compare.py diagnose`, `pool`, `compare` | synthetic pairs: ranker 97.5% / 98.5%, composite rule 93.6% / 93.6%; flat filler still beats 18-67% of drawn cube sections for the ranker alone; matched choices mixed, ship untested; see §2.36; data 8 min, training 2 min, pool 23 min, compare about 12 min |
| 2026-12-15 | s7 pre-Kaggle hardening (TASK-004) | `scripts\export_pathgrid_data.py --max-levels 40 --cap-per-level 8`; `pytest tests/test_pathgrid_pipeline.py` | TR with any i-1 neighbour: steady 26% (was 91%); zero-press cube sections are about half of played cube sections and are now dropped; packed loader, wall-clock LR, AMP, final attribute pass tested. LEARNED_DESIGN_PLAN §11 |
| 2026-12-15 | Two-stage s7 pipeline, local only (TASK-003) | `scripts\export_pathgrid_data.py --max-levels 200`, `pathgrid_roundtrip.py`, `pathgrid_cpu_bench.py` | 389 examples, 0 creator overlap, no IDs written; labels assembled back: cube 96.9% pass, ship 97.9%; NumPy chunk 1.9 s (8 steps). Not trained. LEARNED_DESIGN_PLAN §11 |
| 2026-12-15 | Canonical s7 grid, cube + ship (TASK-002) | `scripts\learned_l1_grid.py vocab`, `canonical-check --workers 4` | 38 pin types cover 100% (held-out 99.77%); cube beatable 96.0%, solids 97.8%, hazards 98.3%; ship flyable 98.9%, 96.3%, 95.8%; 667 s. LEARNED_DESIGN_PLAN §10 |
| 2026-12-15 | L1-grid: path-windowed 2D grid, three variants | `scripts\learned_l1_grid.py offsets`, `run --workers 4`, `pictures --variants c15 s7`; diagnostic scratch script (window only, exact geometry) | bar (a) failed: 59.3% / 62.8% / 68.0% play the same (bar 80%); bar (b) met: 97-100% solids, 98% hazards kept; window alone 82%; 71 min. LEARNED_DESIGN_PLAN §9 |
| 2026-12-15 | L1 cube: step language fidelity on held-out rated sections | `scripts\learned_l1.py fidelity --per-part 60 --parts 30 --seed 7 --out runs\learned\l1_heldout_s7.json`; `scripts\learned_l1.py pictures --src runs\learned\l1_heldout_s7.json` | 1,800 sampled, 490 encoded, 369 play the same: **75.3%, bar 70% met** (cube); 27% of sections encodable; 12 pairs for the developer in `runs\learned\l1_pictures\`; 178 s. LEARNED_DESIGN_PLAN §8 |
| 2026-11-30 | Decoration d2 end to end (30 s of RAIZHELL, designed decoration, the model's new brief) | `scripts\generate_level.py "<audio>" --config configs\generate_copy_c1.json --options <options.json> --design-brief <answer.txt> --out <folder>` | passed: playable (sm, simulator), 13 of 13 aimed presses synced, the design 'Voltage Mirage' accepted, 1,290 objects added, validated run unchanged, 156.5 s. The first try stopped at once because the simulator core was blocked again (CLAUDE.md gotcha); `scripts\build_simcore.ps1` fixed it |
| 2026-11-30 | Web tab, copied decoration, end to end (local sonora on port 8011, frontend copy on 3011, RAIZHELL, first 30 s, hard) | from the page: copied, 2 levels, Generate; reload during the run; server restart after it; then one bare level | both copied levels playable (sm) in the simulator, pending calibration: 13/13 and 10/10 aimed presses, 9 and 8 source levels, 1,315 and 765 copied objects (643 and 167 decoration), 66 s and 177 s to build; exported level checked by a new search (level 1) and by replay of the validated presses (level 2). Page: picture, song strip, source list, install command, zip of both; job picked up again after the reload; listed again after the restart. D-021 |
| 2026-11-30 | sonora's job runner with a stand-in generator | `backend\.venv\Scripts\python.exe -m pytest tests\test_gdlevels.py` (in `sonora\backend`) | 3 passed: report fields of a copied level, jobs kept across a restart, an interrupted job marked failed |
| 2026-11-30 | Decoration d2 in the game | developer, played one of the d2 RAIZHELL levels | **all black** instead of the designed colours; cause unknown, not investigated (developer set decoration aside); `playtests/2026-11-30_decoration.md` |
| 2026-11-30 | Decoration d2 on RAIZHELL's bare level: the model's new design and three rule-based looks | `scripts\redecorate.py artifacts\generated\raizhell_d1_s0 --tag d2 --brief ...\design_brief_d2.txt`; `--tag d2neon --look neon --rules` (also sky, forge) | the model's design 'Voltage Mirage' adds 11,035 objects to RAIZHELL's bare level, the rule-based neon, sky and forge looks 10,996, 11,099 and 11,068; the validated presses play out the same on all four; about 13 s each including the picture. |
| 2026-11-30 | How rated levels colour background, ground and blocks | scratch script over 400 rated levels of `data/raw/yusp48` (seed 1) | RESEARCH §2.27: blocks bright or vivid in 56%, near black in 27%; background near black at the start in 55% |
| 2026-11-30 | Decoration d1 in the game | developer, editor screenshot of `raizhell_d1.gdlvl` | rejected: "no colour", "not pleasing"; fills, lines and glow drawn as in the picture; `playtests/2026-11-30_decoration.md` |
| 2026-11-30 | Web tab end to end (local sonora on port 8011, frontend copy on 3011, synthetic track) | upload, tab "Geometry Dash level", Generate; once with copied decoration, once with decoration designed from the song | both jobs finished from the page: progress, result panel, preview, `.gdlvl` download. Designed run: the model's brief accepted ("Obsidian Circuit", kit neon), 3,506 objects added, validated run unchanged, `look.png` shown |
| 2026-11-30 | Decoration d1 on RAIZHELL's bare level, three kits | scratch script: `decorate.from_rules` + `decorate.decorate` + `same_play` + picture | about 7,350 objects added in 0.1 s per kit; validated run unchanged for all three; pictures looked at (RESEARCH §2.26) |
| 2026-11-30 | What rated levels decorate with | scratch scripts over 300 / 200 / 60 levels of `data/raw/yusp48` | RESEARCH §2.26 |
| 2026-11-30 | Copy mode with all portal modes, five songs (c6, c7) | `bash scripts/run_copy_songs.sh configs/generate_copy_c1.json c7`, then `scripts\m5_copy_eval.py` | c7: 5/5 playable (sm, simulator); modes per song vary (wave, ship, robot, ball, UFO); 14 of 15 mode stretches copied, one robot stretch fell back; all six bars pass (C2 0.957, C3 0.64, C4 3.38 s, C5 0.874, C6 1.0); c6 showed spider sections that need no press; M5_REDESIGN §19; 52 min |
| 2026-11-30 | Mode indexes | `.venv\Scripts\python.exe -I scripts\build_mode_index.py --name s1 --mode <mode> --fly --time-limit 12` for ship, ufo, wave, ball, spider, robot | kept: ship 1,688, UFO 381, wave 75, ball 409, spider 12, robot 18; 10 to 68 object classes per index are not on the allow-list; `runs\mode_indexes.log`; 34 min in all |
| 2026-11-30 | Copy mode with real ship sections, five songs (c5) | `bash scripts/run_copy_songs.sh configs/generate_copy_c1.json c5`, then `scripts\m5_copy_eval.py` | 5/5 playable (sm, simulator); all 15 ship stretches copied (44 sections); C2 lowest 0.957, C3 0.64, C4 3.38 s along the path (5.03 s by the old height rule), C5 0.874, C6 1.0; all six bars pass (developer's bars of 2026-11-30); 40 min |
| 2026-11-30 | Ship index; are sections of rated levels passable as drawn? | `.venv\Scripts\python.exe -I scripts\build_ship_index.py --name s1 --fly --time-limit 20` | 670 ship sections from 486 levels; of 520 flown alone 517 pass, 3 undecided; 153 continuations not flown. Cube sections for comparison: 85% of the decided ones pass (DATASET §15b); 8 min |
| 2026-11-30 | Ship search settings on 20 real ship sections | scratch probe: `find_path` with (states, input period) = (4000, 1), (4000, 4), (4000, 8), (1000, 4), 10 s each | pass 0, 7, 10 and 20 of 20; (1000, 4) takes 3.2 s at the median; `validate_quick` |
| 2026-11-30 | Copy mode, five songs, fourth round (c4) | `bash scripts/run_copy_songs.sh configs/generate_copy_c1.json c4`, then `.venv\Scripts\python.exe -I scripts\m5_copy_eval.py artifacts\generated\<song>_c4_s0 ... --out runs\m5_copy_eval\c4.json` | 5/5 playable (sm, simulator, timing per stretch); aimed presses on their hit 245/248; important beats pressed median 0.64; longest empty cube stretch 2.59 s; covered at least 0.874; 167 pieces, each level's from distinct source levels. Bars C2 and C4 fail narrowly; M5_REDESIGN §19; 75 min |
| 2026-11-29 | Copy mode, rounds c1 to c3 | same commands with tags c1, c2, c3 | c1: 3/5 playable, 14.9 s empty; c2: 3/5, 7.6 s; c3: 4/5, 28.6 s in one cut stretch. Causes and fixes in M5_REDESIGN §19 (content out of the player's reach, bare pieces, path-dependent timing windows, the hazard-run rule) |
| 2026-11-29 | Copy index from the section dataset | `.venv\Scripts\python.exe -I scripts\build_copy_index.py --name s1` | 2,898 sections from 1,544 levels kept of 3,645 replayed; 32,727 of 78,120 rectangles and objects are out of the player's reach and left out; DATASET §15c; 3 min |
| 2026-11-30 | Copy calibration level | `.venv\Scripts\python.exe scripts\make_copy_calibration.py` | simulator: playable (sm), 4 presses (blocks 29.5, 59.6, 69.5, 77.5), none in the tunnel or under the hanging spikes; in-game check open |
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
| 2026-11-26 | M5 redesign step 1: eligibility, simulator reach, grid redraw on 240 rated levels | `build_dataset.py --name r1 --subsets 2026_50k_rated 2024_300k --min-stars 1`; `m5r_step1.py --shards 8 --per-shard 30 --time-limit 0 [--near-s 0.5 --tolerance 7.5]`; `m5r_step1.py ... --time-limit 45 --rated-popular-levels 44172` | (a) 22% of sections eligible; (b) 19,325 cube sections with a jump list, mostly empty (bar 20,000); (c) 76% same presses (bar 90%); bars not met; see §2.23; 127 + 10 + 11 + 39 min |
| 2026-11-26 | M5 redesign step 2: the game's own Stereo Madness through the validator, old and new timing measure | `.venv\Scripts\python.exe scripts\validate_level.py "<GD>\Resources\levels\1.txt" --band sm --out runs\validate\official` | passes the simulator; tightest tap 17 ms as found, 71 ms along a comfortable path; `sm` limit set to 70 ms; see §2.24, D-017; 3 min |
| 2026-11-26 | Section builder on official levels 1 to 3 and on the 33 reference levels | `.venv\Scripts\python.exe -I scripts\build_sections.py --name ref_official --files <1.txt 2.txt 3.txt>`; `... --name ref_candidates --only-shards levels-v1-00000.jsonl --ids <33 IDs>` | 26 of 29 official cube sections played; reference levels: 1,124 of 1,974 sections eligible, 70 cube sections with a jump list; §2.24; 30 s and 3 min |
| 2026-11-26 | M5 redesign step 1c: sections redrawn from merged rectangles at four rounding steps | `.venv\Scripts\python.exe -I scripts\m5r_step1c.py --shards 8 --per-shard 30 --workers 4 [--steps 1.0 0.5]` | same presses in 80.2 / 86.2 / 87.6 / 90.7% of sections needing presses at 5 / 2.5 / 1 / 0.5 units (bar 90%: met at 0.5); see §2.23; 2 x 11 min |
| 2026-11-26 | M5 redesign step 1b: each eligible section played alone, original and redrawn from the grid | `.venv\Scripts\python.exe -I scripts\m5r_step1b.py --shards 8 --per-shard 30 --workers 4 --rated-popular-levels 44172` | (b) 84% playable; 31,841 cube sections with a jump list extrapolated (bar 20,000: met); (c) 38-47% keep their presses (bar 90%: failed); see §2.23; 11 min |
| 2026-11-26 | Rated-only pilot (4 of 39 rated files), `sm` limits | `build_dataset.py --name r0 --subsets 2026_50k_rated --min-stars 1 --only-shards ...`; `m5_patterns.py mine --dataset r0 --name r0 --min-stars 1 --min-downloads 10000 --allow-moving`; `measure --name r0 --band sm`; `prune --name r0`; `generate_level.py ... --config configs\generate_terrain_r0.json` | 69 press patterns, 24 runs from 18 rated levels; RAIZHELL r0 playable (sm) and synced, not richer than t1; see §2.22; 16 + 1 + 2 + 1 + 4 min |
| 2026-11-26 | Terrain mode on the five songs (run t1) and comparison with v4 | `... generate_level.py "<audio>" --config configs\generate_terrain_t1.json --name "<Song> t1" --song-id <id>` five times; `m5_eval.py --library v1 --baseline ... --model ...` | all playable and synced; density 87.7 vs 31.9 per 100 blocks (real 382); three pre-registered measures still fail; see MODEL_DESIGN; 30 min |
| 2026-11-26 | Runs of consecutive pieces; steps and drops; purpose test for no-press pieces | `m5_patterns.py mine`, `measure --reuse`, `prune` (all `--name v1`) | 3,187 runs mined, 1,655 placeable (784 levels); 3,274 playable chunks; 2,187 lost purposeless groups; 1,148 were only flat floor; see §2.21; 4 + 1.5 + 10 min |
| 2026-11-26 | Purpose test on the real-level library | `.venv\Scripts\python.exe -I scripts\m5_patterns.py prune --name v1 --workers 4` | 697 of 1,377 press patterns had object groups without a gameplay purpose; 793 groups removed; 921 patterns left; see §2.20; 6 min |
| 2026-11-26 | RAIZHELL f1 (real pieces only, purpose-pruned, no scenery) | `... generate_level.py "<raizhell>" --config configs\generate_patterns_f1.json --name "RAIZHELL f1" --song-id 1600001` | playable (easy), 39/39 synced, no scenery; 20.4 objects per 100 blocks (v4: 21.2); 5 min |
| 2026-11-26 | M5b chunk model, run g1 (Kaggle T4) | `m5_patterns.py export-tokens`; `kaggle datasets create -p .`; `kaggle kernels push -p .`; `kaggle kernels output ...` | best validation loss 1.150; 23,199 new sequences; 11.5 min; see §2.19 |
| 2026-11-26 | Simulator test of generated chunks; RAIZHELL g1 | `.venv\Scripts\python.exe -I scripts\m5_patterns.py measure-generated --name v1 --workers 4 --limit 4000`; `... generate_level.py "<raizhell>" --config configs\generate_patterns_g1.json --name "RAIZHELL g1" --song-id 1600001` | 31.4% playable (easy); level playable and synced, 42 objects per 100 blocks; 4.5 min + 3.3 min |
| 2026-11-26 | M5a levels for the five songs (run p1) and comparison with v4 | `... generate_level.py "<audio>" --config configs\generate_patterns.json --name "<Song> p1" --song-id <id>` five times, then `.venv\Scripts\python.exe -I scripts\m5_eval.py --library v1 --baseline ... --model ...` | all playable and synced; variety up 4 to 16 times; object density not improved (31.6 vs 31.9 per 100 blocks, real 382); 44 min for the five songs |
| 2026-11-26 | M5a chunk mining, full training split | `.venv\Scripts\python.exe -I scripts\m5_patterns.py mine --dataset v1 --name v1` | 4,032 levels, 19,054 chunks, 5,750 distinct; see §2.18; 96 s |
| 2026-11-26 | M5a chunk measurement in the simulator | `.venv\Scripts\python.exe -I scripts\m5_patterns.py measure --name v1 --workers 4`, then `... margin --name v1` | 2,829 playable (easy); 234 built by 3+ creators; see §2.18; 19 min |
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
