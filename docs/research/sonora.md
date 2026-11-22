# sonora as gd-maker's music front end (M0 research spike)

Scope: what sonora's `result.json` contains, at what time resolution, how well it times
beats, sections and drops, and the smallest way to get what gameplay placement needs.
sonora is the developer's own repository, read at commit `fa2d957`; nothing in it was
modified. All runs on 2026-11-22.

Labels: `[VERIFIED 2026-11-22 <how>]` = run or read here; `[REPORTED <source>]` = a document
says so; `[ASSUMPTION]` = hypothesis, with the test that would settle it. File references
without a prefix are relative to `sonora/backend/sonora/`.

---

## 1. Environment and install result

| Item | Value | Label |
|---|---|---|
| Machine | Windows 11 Home 10.0.26300, Intel Core Ultra 5 322 (6 cores / 6 threads), 15.5 GB RAM, no NVIDIA GPU | `[VERIFIED 2026-11-22 Get-CimInstance]` |
| Python | 3.12.10 (`py -3.12`) | `[VERIFIED 2026-11-22 py -3.12 --version]` |
| FFmpeg | 9.0.2 (gyan.dev full build) on PATH | `[VERIFIED 2026-11-22 ffmpeg -version]` |
| Smart App Control | On (blocks unsigned/unknown DLLs) | `[REPORTED developer brief]`, effect confirmed below |

### 1.1 What was run

```text
cd sonora/backend
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install torch==2.15.0 --index-url https://download.pytorch.org/whl/cpu   # 42 s
.venv\Scripts\python -m pip install -r requirements.txt                                            # 66 s
```

Both installs succeeded with the pinned versions. `[VERIFIED 2026-11-22 pip output]`

### 1.2 Which binary imports load under Smart App Control

`.venv\Scripts\python -c "import <m>"` for each module `[VERIFIED 2026-11-22 import test]`:

| Module | Result |
|---|---|
| numpy 2.5.4, scipy 1.18.1, soundfile 0.14.0, soxr 1.1.0 | OK |
| numba 0.68.1, llvmlite 0.50.0 (JIT also runs: librosa's beat tracker executed in every analysis below) | OK |
| librosa 1.0.0, scikit-learn 1.9.1, pyloudnorm 0.2.0 | OK |
| onnxruntime 1.31.1 (Essentia models ran in every analysis) | OK |
| safetensors 0.8.0, tokenizers 0.23.3, transformers 5.22.1, fastapi 0.162.0 | OK |
| **torch 2.15.0+cpu** | **BLOCKED** |

Exact error:

```text
OSError: [WinError 4551] An Application Control policy has blocked this file. Error loading
"C:\Users\atomi\OneDrive\Documents\ClaudeCodePro\sonora-root\sonora\backend\.venv\Lib\site-packages\torch\lib\torch_python.dll"
or one of its dependencies.
```

Same DLL and error as in the developer's other venv. Only torch is affected.

### 1.3 Model download

`python scripts/download_models.py` failed before any file was written `[VERIFIED 2026-11-22 run]`:

```text
urllib.error.URLError: <urlopen error [SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed:
unable to get local issuer certificate (_ssl.c:1010)>
```

The script uses `urllib` with Python's default SSL context (`scripts/download_models.py:39-40`).
pip downloads worked, and pip uses the operating-system trust store through `truststore`
`[REPORTED pip documentation]`. Workaround that changes no sonora file and does not disable
verification: inject `truststore` (installed in the venv as a dependency of the requirements) and run
the script unchanged. That it worked confirms the OS store validates essentia.upf.edu where Python's
default context does not `[VERIFIED 2026-11-22 run]`:

```text
.venv\Scripts\python -c "import sys, truststore, runpy; truststore.inject_into_ssl(); sys.argv=['download_models.py','--essentia']; runpy.run_path('scripts/download_models.py', run_name='__main__')"
```

Result: 19 Essentia `.onnx` files, 33.5 MB, in `backend/model_store/essentia/` (git-ignored); 71 s.
The tracked `.json` model cards were skipped because they already exist (`download_models.py:35-36`),
so `git status` stays clean. `[VERIFIED 2026-11-22 run + git status]`

**CLAP (~780 MB) was deliberately not downloaded.** It needs torch, which cannot load here.
`ClapEngine.installed()` wraps `import torch` in `try/except Exception` and returns `False`
(`models/clap.py:40-48`), so the pipeline skips the CLAP stage and adds the warning
"CLAP is not installed, so open-vocabulary mood similarity is unavailable." (`analysis/learned.py:120-122`).
Deep mode then runs to completion. `[VERIFIED 2026-11-22 code read + every deep run below]`
To fetch CLAP later: `python scripts/download_models.py --clap` (it uses `huggingface_hub`, not
`urllib`; whether it hits the same certificate error is untested `[ASSUMPTION]`).

**CLAP does not affect any gameplay-relevant field.** CLAP feeds only mood evidence
(`analysis/moods.py:63-65`); the six dimensions (`analysis/scores.py`, no CLAP reference),
beats (`analysis/features.py`), loudness (`analysis/loudness.py`), sections and events
(`analysis/structure.py`, no CLAP reference) and the timeline curves are CLAP-free. Without CLAP,
`mood_summary.open_vocabulary` and `model_outputs.clap_similarity_top` are empty and
`mood_summary.clap_used` is `false`. `[VERIFIED 2026-11-22 grep + result.json]`

**Conclusion:** sonora runs fully for gd-maker's purposes on this machine without torch.
Use `--mode deep` (quick mode has no sections or events, §2).

---

## 2. `result.json` contract

Written by `run_analysis` (`analysis/pipeline.py:189-474`) as compact JSON. `"schema": "sonora.analysis/1"`
(`pipeline.py:31`). 26 top-level keys in both modes, in this order `[VERIFIED 2026-11-22 code read
pipeline.py:373-471 + all six result.json files]`. Treat it as an external contract (CLAUDE.md).

### 2.1 Top-level keys

| Key | Type | Content | Modes | Gameplay use |
|---|---|---|---|---|
| `schema` | str | `"sonora.analysis/1"` | both | check on load |
| `id` | str | analysis id; `"cli"` from `analyse_file.py` | both | – |
| `track` | obj (17) | `title, artist, album, date, genre_tag, filename, duration` (s, 3 dp), `container, codec, codec_long, sample_rate, channels, channel_layout, bit_rate, bits_per_sample, size_bytes, sha256` (null from the CLI) | both | duration |
| `scores` | obj of 6 | `energy, danceability, valence, acousticness, instrumentalness, emotional_intensity`; each obj(16): `key, label, value` (0–100), `category, confidence` (0–1), `confidence_label, uncertainty` (±), `agreement, coverage, model_evidence_share, components, missing_components, explanation, description, nature, method` | both | global difficulty/style priors |
| `moods` | list[32] of obj(15) | `id, name, group, description, score, evidence_coverage, evidence_agreement, evidence, uses_trained_models, uses_clap, calibrated_probability, strength, explanation, timestamps[] {start, end, peak, peak_time}, supporting_features` | both (timestamps on the timeline grid) | theme/colour later |
| `mood_summary` | obj(6) | `detected, blends, open_vocabulary, clap_used, calibrated, score_semantics` | both | – |
| `fingerprint` | obj(49) | rhythm: `bpm, tempo_confidence, tempo_alternatives[{bpm, relation, periodicity}], pulse_clarity, beat_strength, beat_regularity, groove_consistency, syncopation, rhythmic_complexity, onset_rate_per_s, onset_strength_mean, groove_pattern_16` (16 floats, median bar of percussive onset strength on a 16th grid, max = 1); harmony: `key, key_confidence, mode, mode_tendency, mode_tendency_label, key_runner_up, relative_key, chroma_entropy, harmonic_change_rate_per_min, tonal_tension, harmonic_complexity, dominant_pitch_classes, chroma_profile`; loudness: `integrated_lufs, loudness_range_lu, true_peak_dbtp, sample_peak_dbfs, plr_db, clipped_sample_ratio, rms_dbfs, dynamic_range_db`; spectrum/production: `stereo_width, stereo_correlation, spectral_centroid_hz, spectral_bandwidth_hz, spectral_rolloff_hz, spectral_flatness, zero_crossing_rate, harmonicity, percussive_ratio, band_energy_share, sub_bass_share, spectral_tilt_db_per_octave, musical_density, repetition, mfcc_mean, spectral_contrast_db` (`pipeline.py:322-352`) | both | tempo, syncopation, density |
| `fingerprint_table` | list of obj(8) | display rows `key, label, value, unit, description, kind, interpretation, group` | both | – |
| `instrumentation` | list[8] of obj(3) | top instrument tags | both | – |
| `styles` | list[5] of obj(3) | top Discogs styles | both | – |
| `vocals` | obj(3) | `voice_probability, vocal_time_share, vocal_prominence` | both | – |
| `model_outputs` | obj(7) | `classifier_probabilities, arousal_valence, engagement, approachability, mtg_moodtheme_top, msd_tags_top, clap_similarity_top` | both | – |
| `signal_indicators` | obj(28) | 0–1 DSP indicators used by scoring | both | – |
| `timeline` | obj(6) | windowed curves, §3 | both (coarser in quick) | intensity curve |
| `sections` | list of obj(17) | §3 | **deep only** (`[]` in quick) | structure |
| `events` | list of obj(5) | `time, type, label, magnitude, description`, §3 | **deep only** (`[]` in quick) | drop candidates |
| `loudness_curve` | obj(3) | `hop_s` 0.1, `window_s` 3.0, `values` (LUFS, 2 dp), §3 | both | drops, intensity |
| `audio_llm_caption` | null/obj | opt-in remote model caption | – | – |
| `beats` | list of float | beat times (s, 3 dp), §3 | both (identical) | beat grid |
| `narrative` | obj(4) | `text, beats[{time, text}], energy_arc, intensity_arc`. `narrative.beats` are *story* beats (section starts and events, `analysis/explain.py:188-244`), not musical beats | deep (empty in quick) | – |
| `explanation` | obj(6) | `source, summary, paragraphs, observations, interpretations, caveats` | both | – |
| `llm_explanation` | null | always null in the job (`pipeline.py:427`) | – | – |
| `visuals` | obj | metadata for `visuals/{stft,mel,cqt,chroma}.u8` files written next to `result.json`: `frames, bins, fps, min, max, layout: "time-major uint8", unit, ...` (`pipeline.py:85-119`); cqt in deep only | both | chroma used by Resonance Run |
| `engine` | obj(4) | `version` ("sonora-engine-1.0.0"), `models` (Essentia licence + cards, CLAP info, LLM), `reference_corpus, calibration` | both | record in run manifest |
| `analysis` | obj(8) | `mode, mode_description, created_at, processing_s, stage_timings_s, warnings, config {dsp_sample_rate 22050, n_fft 2048, hop 512, model_sample_rate 16000, effnet/musicnn patch hops, timeline_window_s, timeline_hop_s, clap_window_s, llm_used}, ai_summary` | both | record in run manifest |
| `disclosures` | list[4] of str | includes "Essentia models are licensed CC BY-NC-SA 4.0 (non-commercial use)." | both | licence constraint |

### 2.2 Time-resolved fields in detail

| Field | Fields per item | Source |
|---|---|---|
| `beats` | float seconds | `features.py:209-212, 247`; `pipeline.py:418` |
| `loudness_curve.values[i]` | short-term loudness (LUFS, BS.1770 K-weighted, floor −90) of audio `[0.1·i, 0.1·i + 3.0]` s | `loudness.py:95, 162-178, 205-210` |
| `timeline.times[]` | window centres (s) | `timeline.py:105-153` |
| `timeline.curves` | `energy, danceability, valence, acousticness, instrumentalness, emotional_intensity` (0–100, smoothed 0.25/0.5/0.25), `loudness_lufs, tension, vocal_presence, brightness_hz` (unsmoothed), one value per window | `timeline.py:94-100, 143-147` |
| `timeline.windows[]` | `start, end, time, dims{6}, moods[top 4]{id,name,score}, features{loudness_lufs, onset_rate (/s), centroid_hz, percussive_ratio, tension, local_key, mode, vocal_presence, arousal, valence_raw}` | `timeline.py:122-139` |
| `sections[]` | `start, end, duration` (s, 2 dp), `cluster` (A, B…), `occurrence, repeats, loudness_lufs, energy, valence, intensity, danceability, vocal_presence, label` (Intro/Verse/Chorus/Bridge/Drop/Breakdown/Outro or null), `label_confidence, evidence[], name, neutral_name` | `structure.py:122-218` |
| `events[]` | `time` (s, 2 dp), `type`, `label`, `magnitude`, `description`. Types: `energy_surge, dynamic_drop, rhythmic_entrance, harmonic_shift, key_change, instrumentation_change, vocal_entrance, emotional_peak` | `structure.py:221-328` |

---

## 3. Time resolution

All DSP runs on a 22 050 Hz mono decode with STFT `n_fft` 2048, hop 512: one frame = **23.22 ms**
(43.07 frames/s) (`features.py:16-19`, `pipeline.py:201`). `[VERIFIED 2026-11-22 code read]`

| Field | Grid / resolution | How it is made | Notes |
|---|---|---|---|
| `beats` | individual times, rounded to 1 ms but **quantised to 23.22 ms frames** | `librosa.beat.beat_track(onset_envelope=onset_env, sr=22050, hop_length=512, trim=False)` with all other parameters at librosa's defaults (`start_bpm` 120, `tightness` 100 `[REPORTED librosa docs]`); `onset_env` = `librosa.onset.onset_strength(S=log-mel dB)` (128 mels, 20 Hz–11 kHz) (`features.py:124-138, 209-212`) | Dynamic-programming tracker (Ellis 2007, `[REPORTED librosa docs]`). `trim=False` keeps weak edge beats: on the synthetic track it added one beat after the last kick (§5). Inter-beat intervals alternate between 20 and 21 frames when the tempo falls between (§5). Same beats in quick and deep. |
| `fingerprint.bpm` | one global float (2 dp) | tempo returned by the same `beat_track` call (`features.py:209-210, 242`) | **Quantised to the autocorrelation lag grid:** true 128 BPM is reported as **129.2** = 60 × 43.066 / 20 frames (§5). Do not build a grid from `bpm`; fit it to `beats`. |
| `loudness_curve` | **0.1 s hop, 3 s window** | 100 ms K-weighted sub-blocks, 30-block moving mean (`loudness.py:95, 168-169`) | `values[i]` covers `[0.1 i, 0.1 i + 3]` s. Consumers disagree on the anchor: `timeline.py:36` and `structure.py:229` use the window centre; `structure.py:237` then subtracts 1.5 s (window start); the frontend uses the centre (`frontend/src/lib/drops.ts:86`); the comment at `loudness.py:205` says "aligned to the end". gd-maker must pick one convention explicitly (§5 shows window *end* locates steps best). |
| Momentary loudness (400 ms, 0.1 s hop) | **computed, not exported** | `loudness.py:168`; only its maximum is kept (`max_momentary_lufs`, `loudness.py:198`), and that is not copied into `result.json` | 7.5× finer window than the exported curve; useful for drops and accents. |
| `timeline` | deep: **6 s windows, 3 s hop**; quick: **10 s windows, 5 s hop** | `timeline.py:105` | Window `onset_rate` counts onsets per window; individual onset times are not kept. |
| `sections` | boundaries on a **0.5 s block grid**; deep only | 0.5 s blocks of MFCC + chroma + RMS + EffNet-SVD features, 2 s moving average, cosine self-similarity, Foote novelty with a ±8 s kernel, peaks ≥ 8 s apart with prominence ≥ 0.08, at most `clip(round(duration/22), 2, 14)` boundaries, segments < 6 s merged (`structure.py:22, 35-94`) | Tracks shorter than 32 s get one section (`structure.py:75-76`). Labels are rule-based (`structure.py:158-210`); **"Drop" needs** an electronic-danceable track (acousticness < 40, danceability > 55), a *recurring* loudest cluster ≥ +1 LU above median and a ≥ +3 LU jump at entry (`structure.py:132, 178-184`). A one-off drop never gets the label. |
| `events: energy_surge, dynamic_drop` | loudness curve (0.1 s), smoothed 1 s, change over 3 s ≥ 6 LU, peaks ≥ 8 s apart; `time` = `0.1·p` (window start) | `structure.py:225-239` | Edge artefact: `np.convolve(..., mode="same")` zero-pads in the LUFS domain, so the first ~0.5 s of the smoothed curve is pulled towards 0 LUFS. Result: a **spurious `dynamic_drop` at 3.0 s** whenever the opening is quieter than about −12 LUFS (seen on the synthetic track and on Volatile Reaction, §5). |
| `events: rhythmic_entrance` | percussive onset envelope (23 ms frames), 1 s moving average | needs ≥ 4 s below 0.3 × max, then ≥ 0.55 × max within 3 s; `time` = first frame back above 0.3 (`structure.py:240-260`) | – |
| `events: harmonic_shift` | 0.5 s blocks | chroma Foote novelty, ±6 s kernel, top 5, ≥ 12 s apart (`structure.py:261-270`) | – |
| `events: key_change` | 5 s grid | 20 s windows every 5 s (`structure.py:271-281`) | – |
| `events: instrumentation_change` | 1 s grid | EffNet embedding novelty, 6 s context each side (`learned.py:258-273`; `structure.py:282-302`) | EffNet patches: 2.048 s, hop 0.992 s deep / 2.048 s quick (`essentia_onnx.py:32-35, 74-77`; `learned.py:85`) |
| `events: vocal_entrance, emotional_peak` | timeline window grid (3 s deep) | `structure.py:303-318` | – |
| all events | same-type events within 6 s merged (keep larger magnitude) | `structure.py:320-327` | – |
| `visuals/*.u8` | `fps = 43.07 / max(2, ceil(frames/6000))` → **21.53 fps (46.4 ms)** for tracks up to ~278 s; max-pooled (mean for chroma), uint8 | `pipeline.py:92-119` | Derived spectrogram images, not event lists. |

### 3.1 Computed internally but not exported

`[VERIFIED 2026-11-22 code read: compared rhythm_analysis() output (features.py:241-325) with the fingerprint dict (pipeline.py:322-352)]`

| Internal value | Where | Resolution | Why it matters |
|---|---|---|---|
| Onset times (`librosa.onset.onset_detect` on `onset_env`) | `features.py:250` (only the rate is kept, `:251`); recomputed in `timeline.py:107` | 23.22 ms frames | the accent list gameplay needs; but at hop 512 only 59 % of true onsets are found within ±20 ms (§5.4) |
| Per-frame onset envelopes `onset_env` (full band), `onset_perc` (percussive, after HPSS), `onset_low` (< 200 Hz) | `features.py:138-142` | 23.22 ms | accent strength per band (kick vs snare/hat) |
| `downbeat_phase` (0–3: which beat phase has the strongest low-band onsets) | `features.py:275-277, 316` | per track | the downbeat grid; not in `result.json` |
| `beat_count, ibi_cv, tempo_variability, bar_repetition, pattern_entropy` | `features.py:246, 307-314` | per track | tempo stability check |
| Momentary loudness curve | `loudness.py:168` | 0.4 s window, 0.1 s hop | finer drop/accent signal |
| Foote novelty curve, self-similarity matrix | `structure.py:77` (discarded at `pipeline.py:307`) | 0.5 s | boundary confidence |
| Per-frame RMS, chroma, tension, chroma entropy | `features.py:111, 408-418, 453-474` | 23.22 ms | – |

---

## 4. Resonance Run prior art (sonora frontend)

Files read: `frontend/src/lib/game/level.ts` (1348 lines), `game/physics.ts` (325), `lib/drops.ts` (239).
TypeScript, a GD-like runner, **not GD-accurate**. It is the developer's own thinking on music → obstacles.
`[VERIFIED 2026-11-22 code read]`

### 4.1 Fields it consumes

`track.duration`, `id`, `beats`, `timeline.times`, `timeline.curves.{energy, valence, tension}`,
`timeline.windows[].features.{onset_rate, percussive_ratio, centroid_hz}`, `timeline.windows[].moods[0].id`,
`sections[].{start, end, label, name, energy, vocal_presence}`, `events[]` (types `emotional_peak, energy_surge,
key_change`, and in `findDrops` also `rhythmic_entrance, vocal_entrance, instrumentation_change, harmonic_shift`),
`loudness_curve.{values, hop_s, window_s}`, `fingerprint.{key, syncopation}`, `scores.{energy, valence, danceability}`,
`moods[].{id, group}`, and the `visuals/chroma.u8` matrix (pitch lanes, melodic height) (`level.ts:266-342, 366-403`).

### 4.2 Coordinate system and physics constants

- x = song time in seconds; y = jump heights (1 = apex of a plain jump) (`level.ts:8-9`). Scroll speed is cosmetic.
- Player box `PW` 0.06 s × `PH` 0.3; spike 0.45 high × 0.075 s wide (`level.ts:31-34`).
- **Jump scaled to tempo:** air time `J = clamp(0.85 × IBI, 0.34, 0.5)` s, `g = 8 / J²`, `v0 = 4 / J`
  (apex exactly 1 at `J/2`), `maxHover = 2.2 × IBI`, wave speed `clamp(1.5 / IBI, 2.2, 4.5)`; IBI = median
  beat interval clamped to 0.25–1.5 s (`level.ts:371-378`, `drops.ts:73-79`).
- Vehicle constants (`physics.ts:57-68`): robot `0.8·v0` for up to 0.14 s boost; UFO `g·0.55`, impulse `0.62·v0`,
  max fall `0.8·v0`; ball `0.85·g`; ship acceleration `0.4·g`, speed cap `0.5·v0`.
- Coyote time 0.07 s (`physics.ts:114`); the cube can hover at the apex while held (`physics.ts:204-206`) —
  not a GD mechanic.
- **Difference from GD:** GD's jump arc is fixed per mode and speed; it cannot be rescaled to the tempo. Our
  planner must do the inverse: choose GD speed and spacing so that fixed jumps land on beats.

### 4.3 Music → obstacle mapping

1. **Accent of a time t:** `accentAt(t) = loud(t + 0.15) − loud(t − 0.35)` on the 3 s loudness curve, read at the
   window centre (`level.ts:337-342`). Normalised per song between the 20th and 90th percentile of beat accents
   (`level.ts:540-542`). This is coarse: a 3 s window cannot tell one beat's accent from its neighbour's.
2. **Bar phase (its own downbeat estimate):** the beat offset 0–3 whose beats sum the most accent (`level.ts:667-678`).
   Phrases are 8 beats from that phase (`level.ts:730-733`).
3. **Intensity** `I(t) = clamp(0.32·energy/100 + 0.28·ridge + 0.2·onsetRate_norm + 0.2·sectionEnergyRank + peakBoost − 0.08, 0, 1)`
   (`level.ts:297-301`); `ridge = 0.65 × loudness percentile + 0.35 × tension` (`drops.ts:194-220`);
   `peakBoost` up to 0.25 around drops, 0.2 around peaks/surges, 0.15 in Chorus/Drop sections (`level.ts:289-296`).
4. **Density / difficulty:** actions per 8-beat phrase `n = clamp(round((1.8 + 6.5·I) × dens), 1, 7)` (8 on hard),
   `dens` = 0.6 / 0.85 / 1.15 for easy / normal / hard (`level.ts:379, 700`).
5. **Which beats get actions:** candidates are the phrase's beats, scored by accent + 2 on bar downbeats + 0.8 on
   beat 3; off-beat 8ths are added when `I > 0.55`, not easy, and `syncopation > 0.3` (`level.ts:701-707`); sometimes a
   run of consecutive beats anchored on the strongest accent (`level.ts:710-719`); minimum spacing
   `min(0.98·IBI, 1.25·J)` (`level.ts:722`).
6. **Construct choice:** one action → hop / wide-hop / gap / step-up / step-down / glide, weighted by percussiveness,
   brightness, intensity and a terrain target height `clamp(2.6·(I − 0.25), 0, 2.2)`; several actions → stairs /
   platforms / hop-chain / pillar (`level.ts:665, 768-818`). Each builder places geometry around the physics
   trajectory of an on-time press (`level.ts:561-662`).
7. **Vehicles per span:** sections are cut at drops into ~16 s chunks snapped to beats (`level.ts:1138-1162`); each
   chunk picks a vehicle by score — cube = punchy, robot = high accent variance, ship = sparse onsets/sustain,
   wave = dense × intense, ball = syncopation, UFO = bouncy and calm, spider = climax or drop at its start — with
   penalties for repeats (`level.ts:1164-1222`). Speed multiplier 0.9 / 1 / 1.15 / 1.3 by intensity (`level.ts:1224`).
8. **Breaks:** quiet, low-vocal sections become "echo" call-and-response segments, at most a third of the song
   (`level.ts:428-439`). Key changes trigger gravity flips (`level.ts:731, 741-745`).
9. **Clearability** is by construction: the generator records the reference input stream (`level.ts:169, 531-534`) and
   flies vehicles through the same physics (`level.ts:887-941`). No separate automated checker was found
   (`grep` for check/verify/simulate). `[VERIFIED 2026-11-22 grep]`

### 4.4 Drop detection (`drops.ts:106-191`)

1. Candidates: events weighted `energy_surge` 1.0, `rhythmic_entrance` 0.85, `emotional_peak` 0.75, `vocal_entrance` 0.6,
   `key_change` 0.5, `instrumentation_change` 0.4, `harmonic_shift` 0.3; every section start (0.9 if Chorus/Drop else
   0.4, plus `clamp(ΔE/40, −0.3, 0.4)`); and beats where `rise(t) = mean(loud[t, t+1.5]) − mean(loud[t−3, t]) ≥ 2 LU`
   is a local maximum (0.35 if ≥ 4 LU else 0.2).
2. Each candidate snaps to the beat within ±1.5 s that maximises `rise(b) − 2·|b − t|`.
3. Score = weight + `clamp(rise/8, −0.3, 0.5)`. Greedy pick, strongest first, ≥ 9 s apart, not before 8 s or in the
   last 2 s, not where loudness falls (rise < −1.5); at most `max(3, duration/15)` strong (score ≥ 0.5), at least
   `max(3, duration/30)` in total.
4. Build-up window before each drop: `clamp(8·IBI, 3.5, 7)` s. Timing windows of the drop mini-game: perfect ±60 ms,
   great ±120 ms, good ±200 ms (`drops.ts:26`).

### 4.5 What to carry into gd-maker's planner

- Keep: phrase-based action budgeting from an intensity blend; accent ranking with downbeat bonuses; drop
  candidates fused from events, section starts and loudness rises, then snapped to the beat grid; vehicle choice
  from musical character; difficulty as density.
- Replace: accents from a 3 s loudness curve (too coarse to separate beats); tempo-scaled jump physics (impossible
  in GD — map tempo to GD speed and spacing instead); hover/coyote mechanics; seconds as x (GD needs units through
  speed portals).

---

## 5. Runs and measurements

### 5.1 Test audio

| Track | File | Source | Licence | Length |
|---|---|---|---|---|
| Werq — Kevin MacLeod (electronic dance) | `sonora/backend/test-audio/werq.mp3` (5.2 MB, 256 kb/s) | https://incompetech.com/music/royalty-free/mp3-royaltyfree/Werq.mp3 (sonora `scripts/fetch_test_audio.py` CORPUS) | CC BY 4.0 — Kevin MacLeod (incompetech.com) | 162.3 s |
| Volatile Reaction — Kevin MacLeod (rock / metal; file tag spells "Volitile") | `sonora/backend/test-audio/volatile_reaction.mp3` (5.3 MB) | https://incompetech.com/music/royalty-free/mp3-royaltyfree/Volatile%20Reaction.mp3 (same CORPUS) | CC BY 4.0 — Kevin MacLeod (incompetech.com) | 165.4 s |
| synthetic_128 (generated, known ground truth) | `gd-maker/data/audio/synthetic_128.wav` + `.json` | `python scripts/make_synthetic_track.py` (deterministic; two runs gave identical MD5) | ours | 40.0 s |

Licences as listed in sonora's CORPUS `[REPORTED fetch_test_audio.py]`. The audio stays in git-ignored folders and is
not redistributed. `[VERIFIED 2026-11-22 curl + ffprobe]`

**synthetic_128 ground truth:** 128 BPM (beat 0.46875 s), first beat 0.5 s, 84 beats / 21 bars. Kick on every beat;
hi-hat on every off-beat; intro 0.5–8.0 s quiet; **section change at 8.0 s** (louder kick + hats, bass on downbeats,
Am–F–C–G progression); noise riser 19.25–23.0 s; **drop at 23.0 s** (loudest; claps on beats 2 and 4, sub-bass,
3-3-2 saw stabs at beats 0, 1.5 and 3 of each bar). 168 distinct percussive/stab onsets, all sample-accurate.

### 5.2 Commands and timings

From `sonora-root/`:

```text
sonora\backend\.venv\Scripts\python sonora\backend\scripts\analyse_file.py <audio> --mode deep  --out gd-maker\data\sonora_runs\<track>\deep
sonora\backend\.venv\Scripts\python sonora\backend\scripts\analyse_file.py <audio> --mode quick --out gd-maker\data\sonora_runs\<track>\quick
```

All 18 runs (6 configurations × 3) exited 0; deep runs warned only about CLAP. `[VERIFIED 2026-11-22 run]`

| Track | Mode | `processing_s` runs 1 / 2 / 3 | wall-clock s runs 2 / 3 |
|---|---|---|---|
| synthetic_128 (40 s) | deep | 24.2 / 31.7 / 48.1 | 47.1 / 68.5 |
| synthetic_128 | quick | 24.7 / 14.0 / 27.6 | 26.5 / 51.0 |
| werq (162 s) | deep | 55.8 / 18.5 / 48.7 | 22.2 / 59.1 |
| werq | quick | 39.7 / 16.7 / 49.2 | 20.6 / 67.7 |
| volatile_reaction (165 s) | deep | 21.4 / 20.4 / 43.5 | 24.3 / 56.7 |
| volatile_reaction | quick | 17.5 / 42.9 / 21.3 | 49.4 / 27.8 |

Timings vary 2–3× between identical runs, and quick is not reliably faster than deep. The cost is mostly process
launches, not DSP: `ffmpeg -version` alone took 6.9 s, `ffprobe -version` 2.1 s, decoding the 40 s WAV 6.7–8.1 s, and
importing librosa + onnxruntime + scikit-learn 12.0 s (bare Python start: 0.3 s). Each analysis launches ffprobe once and
ffmpeg three times (`audio/io.py:121-212`, `pipeline.py:201-206`, `loudness.py:110`); the stage timings show `decode`
alone at 9.5–14.5 s for the 40 s file. FFmpeg here is a 228 MB static build. `[VERIFIED 2026-11-22 timed runs]`
Cause: `[ASSUMPTION]` per-launch security scanning (Smart App Control / Defender) of large binaries, plus OneDrive sync
load (OneDrive.Sync.Service was the top CPU consumer). Test: time `ffmpeg -version` from a copy outside OneDrive and
with sync paused. sonora's README reports Quick ~15–30 s and Deep ~1–3 min per track on a 4-core laptop
`[REPORTED sonora README]`, so the observed range is acceptable for interactive M3 use.

### 5.3 Fixtures

Copied to `gd-maker/tests/fixtures/sonora/` (all well under 1 MB; no audio, no local paths):

| File | Bytes |
|---|---|
| `synthetic_128_deep.json` | 99 103 |
| `synthetic_128_quick.json` | 91 419 |
| `synthetic_128_truth.json` (ground truth) | 6 165 |
| `werq_deep.json` | 141 884 |
| `werq_quick.json` | 120 993 |
| `volatile_reaction_deep.json` | 144 868 |
| `volatile_reaction_quick.json` | 121 477 |

The `visuals/*.u8` side files (up to 3.7 MB for `stft.u8`) were not copied. Beats, sections and events were identical
across repeated runs of the same file. `[VERIFIED 2026-11-22 ls + rerun comparison]`

### 5.4 Synthetic track: sonora versus ground truth

Command (from `gd-maker/`; sonora's venv supplies librosa; output also in `data/sonora_runs/synthetic_128/<mode>/timing_report.json`):

```text
..\sonora\backend\.venv\Scripts\python -I scripts\measure_sonora_timing.py data\audio\synthetic_128.json data\sonora_runs\synthetic_128\deep\result.json --audio data\audio\synthetic_128.wav --onsets
```

Matching is one-to-one, closest pairs first, within the stated tolerance. `[VERIFIED 2026-11-22 run]`

**Beats** (deep and quick are identical):

| Measure | Value |
|---|---|
| `fingerprint.bpm` | **129.2** (truth 128.0) |
| Beats detected / true | 85 / 84 — the extra one is at 39.892 s, after the last kick (39.406 s), from `trim=False` |
| Within ±70 ms | 84 / 84 (recall 1.0, precision 0.988) |
| Error (detected − true) | mean **+17.6 ms** (all late), mean abs 17.6 ms, **max 32.8 ms** |
| Within ±20 ms | **61 %** (51 / 84) |
| Inter-beat intervals | 0.464–0.465 s (20 frames) × 68, 0.487–0.488 s (21 frames) × 16 |
| Constant-tempo grid fitted to sonora's beats | period 0.46876 s = **127.997 BPM**; offset +17.2 ms; vs truth mean +17.6 ms, max **18.1 ms**, 100 % within ±20 ms (plus 2 extra grid points at the track edges) |

So the beat *sequence* carries the exact tempo, the frame quantisation is averaged out by a grid fit, and what remains
is a constant **~+18 ms latency**.

**Sections** (deep only; quick returns `[]`):

| Truth | sonora | Error |
|---|---|---|
| Section change 8.0 s | boundary 8.5 s ("Intro" 0–8.5, label confidence 0.7) | +0.5 s |
| Drop 23.0 s | boundary **19.5 s** (≈ riser start 19.25 s); no boundary near 23.0 | −3.5 s (missed) |
| Labels | Intro only; the drop section is "Section C" — no "Drop" label, as the rules require a recurring cluster (§3) | – |

**Events** (deep only): `dynamic_drop` 3.0 s (spurious, edge artefact §3), `energy_surge` **7.6 s** (truth 8.0: −0.4 s),
`harmonic_shift` 8.0 s (0.0 s), `key_change` 14.98 s (spurious: chord progression), `instrumentation_change` **22.0 s**
(drop −1.0 s), `emotional_peak` 36.0 s. **No `energy_surge` at the drop:** the riser pre-raises the level, so the
3 s rise stays below the 6 LU threshold.

**Loudness curve** (identical in both modes): with `values[i]` timed at the window *end* (`0.1 i + 3`) and the
steepest 1 s rise searched within ±4 s of a candidate time, the step is located at **8.0 s (error 0.0 s, +7.3 LU/s,
−33.1 → −23.1 LUFS)** and **23.0 s (error 0.0 s, +2.6 LU/s, −23.2 → −19.1 LUFS)**; grid 0.1 s. Using the window
start or centre instead would put the steps 3.0 s or 1.5 s early. This localises a known candidate; it is not a
standalone drop detector.

**Candidate supplementary step: onset detection on the same audio** (sonora's log-mel flux recipe; peak picking by
`librosa.onset.onset_detect` defaults; 168 true onsets). Hop 512 without backtracking reproduces the onset list sonora
computes internally and discards.

| Hop (frame) | Backtrack | Within ±20 ms: matched / precision / recall | Mean signed / max abs error of ±20 ms matches | Share of ±50 ms matches inside ±20 ms | Recall ±20 ms kick / hat / clap / stab |
|---|---|---|---|---|---|
| 512 (23.2 ms) = sonora internal | no | 99 / 0.52 / **0.59** | +11.6 / 19.8 ms | 64 % (mean +16.4 ms) | 0.70 / 0.48 / 0.72 / 0.52 |
| 512 | yes | 62 / 0.33 / 0.37 | −10.9 / 19.6 ms | 47 % | 0.27 / 0.46 / 0.28 / 0.30 |
| 256 (11.6 ms) | no | 143 / 0.69 / 0.85 | +9.3 / 16.1 ms | 96 % | 0.93 / 0.77 / 1.00 / 0.82 |
| 256 | yes | 72 / 0.35 / 0.43 | −7.9 / 18.8 ms | 50 % | 0.13 / 0.73 / 0.11 / 0.48 |
| **128 (5.8 ms)** | **no** | **148 / 0.74 / 0.88** | **+5.5 / 15.3 ms** | **100 %** | **0.94 / 0.82 / 1.00 / 0.96** |
| 128 | yes | 134 / 0.67 / 0.80 | −5.6 / 17.4 ms | 93 % | 0.80 / 0.80 / 1.00 / 0.82 |

Backtracking (moving each onset to the preceding energy minimum) makes things worse at every hop. At hop 128, the
52 unmatched detections are extra onsets (pad, bass, riser, stab tails) that a strength threshold or band filter
must remove before gameplay use.

**Beat refinement:** snapping each sonora beat to the nearest hop-128 onset within ±50 ms gives mean error **+5.3 ms**,
**97.6 %** within ±20 ms (max 28.0 ms, one beat), versus +17.6 ms / 61 % unrefined.

**Downbeats:** sonora's own downbeat recipe (`features.py:275-277`: the beat phase 0–3 with the strongest < 200 Hz
onset strength), recomputed on sonora's exported beats, picks phase 0 (phase means 35.4 vs 21.5–23.1) and finds all
21 true downbeats within ±70 ms (one extra at the track end). This value exists inside sonora but is not exported.

### 5.5 Real tracks (no ground truth)

```text
..\sonora\backend\.venv\Scripts\python -I scripts\sonora_beat_offsets.py "werq|..\sonora\backend\test-audio\werq.mp3|data\sonora_runs\werq\deep\result.json" ...
```

For each sonora beat, the signed distance to the nearest hop-128 onset (beats with an onset within ±50 ms only)
`[VERIFIED 2026-11-22 run]`:

| Track | BPM (beats / onsets per s) | Beats with an onset ±50 ms | Beat − onset: median (p10–p90) | Beats within ±20 ms of an onset |
|---|---|---|---|---|
| synthetic_128 | 129.2 (85 / 5.0) | 93 % | +11.9 ms (+5.4 to +23.0) | 77 % |
| werq | 123.05; median IBI gives 123.2 (339 / 2.2) | 86 % | **+17.4 ms** (+5.8 to +28.7) | 53 % |
| volatile_reaction | 152.0 (426 / 3.3) | 64 % | **+23.0 ms** (+11.2 to +34.7) | 28 % |

The late bias seen on the synthetic track holds on real music and is larger on the rock track. FFmpeg and
librosa/soundfile decode both MP3s with **0 samples** of relative offset, so the gd-maker step and sonora see the same
timeline when both decode with FFmpeg.

Sections on real tracks are not beat-aligned: boundaries sit −0.24 to +0.20 s from the nearest beat (werq: 7
boundaries, volatile_reaction: 8). Labels found: werq — Breakdown 61.5 s, Outro 151.5 s, no Drop and no
`energy_surge`; volatile_reaction — Intro, **Drop at 29.5 s and 133.0 s** (an `energy_surge` at 29.7 s agrees with the
first), plus the spurious `dynamic_drop` at 3.0 s.

Caveat: the synthetic track has clean, sample-accurate transients, so its numbers are a best case.

---

## 6. Gap analysis and recommendation

### 6.1 Needs versus what sonora exports

| Gameplay need | Target | sonora exports | Measured (§5) | Gap |
|---|---|---|---|---|
| Individual accent / onset times with strength | ±20 ms | **nothing**: only `fingerprint.onset_rate_per_s` and per-window `onset_rate` | sonora's internal hop-512 onsets: 59 % of true onsets within ±20 ms, +16 ms bias | **missing**; and exporting the internal list as-is would still miss the target |
| Beat grid | ±20 ms | `beats` (23 ms frames), `fingerprint.bpm` (lag-quantised) | 84/84 within ±70 ms, but mean +17.6 ms, max 32.8 ms, 61 % within ±20 ms; real tracks lag onsets by a median +17 / +23 ms. A grid fit recovers the exact tempo (127.997 BPM) | **bias correction and refinement needed** |
| Downbeats / bar phase | correct phase | not exported (`downbeat_phase` is internal) | sonora's recipe gives the right phase on the synthetic track | **missing field** |
| Section boundaries | snap to a bar line | `sections` (deep only), 0.5 s grid | +0.5 s on the section change; the drop boundary was placed at the riser (−3.5 s); real boundaries sit up to ±0.24 s off the beat | **coarse**: use as candidates, snap to downbeats |
| Drop times | exact downbeat | no drop field; "Drop" label only for a recurring loud cluster in electronic tracks; `energy_surge` needs ≥ 6 LU in 3 s | synthetic drop: no label, no surge; nearest signals `instrumentation_change` −1.0 s and boundary −3.5 s; the loudness curve localises the step to 0.0 s given a ±4 s candidate | **derive in gd-maker** from fused candidates, refine on the loudness curve, snap to a downbeat |
| Intensity / energy curve | per phrase (~4–8 s) | `timeline` (3 s hop deep), `loudness_curve` (0.1 s) | adequate | none |

### 6.2 Recommendation: (a) a supplementary step inside gd-maker, now; (b) upstream later, if the developer approves

**Do (a) for M3.** Add a clearly labelled *supplementary* feature step to gd-maker's music adapter
(module name to be decided at M3, e.g. `gdmaker/music/supplement.py`). It reads sonora's deep `result.json` for
everything sonora already does well (tempo, beats, sections, events, loudness curve, timeline, scores) and adds only
what is missing:

1. **Decode** the same file exactly as sonora does: FFmpeg → float32, 22 050 Hz, mono (`audio/io.py:180-212`).
2. **Fine onsets:** sonora's own log-mel spectral-flux recipe (`features.py:103-138`) at **hop 128 (5.8 ms)** instead
   of 512, `onset_detect` without backtracking. Keep each onset's strength, and band strengths (< 200 Hz for kicks,
   the rest for snares/hats) to classify accents. Measured: 88 % recall, 100 % of matches within ±20 ms, +5.5 ms bias
   on the synthetic track.
3. **Beat refinement:** fit a constant-tempo grid to sonora's `beats` (piecewise if the tempo drifts), then remove the
   latency: per-beat snap to the nearest fine onset within ±50 ms, or shift the grid by the median beat-to-onset
   offset. Measured: +17.6 ms → +5.3 ms, 61 % → 98 % within ±20 ms.
4. **Downbeats:** sonora's recipe (strongest low-band onset phase) on the refined beats.
5. **Accent list for the planner:** each fine onset with time, strength, band and grid position (beat, 8th, 16th or
   off-grid) relative to the refined beats.
6. **Drops:** fuse candidates as Resonance Run does (§4.4) from sonora's section starts, `Drop` labels and
   `energy_surge` / `rhythmic_entrance` / `instrumentation_change` events; refine each on the loudness curve (window-end
   convention, §5.4); snap to the nearest downbeat.

Cost: one extra FFmpeg decode and one STFT at hop 128 — seconds per song. librosa, numba and llvmlite load under Smart
App Control (§1.2), so gd-maker can depend on librosa.

**Why (a) and not (b) first — evidence:**

- Exporting what sonora already computes is not enough: its internal hop-512 onsets put only 59 % of true onsets within
  ±20 ms, with a +16 ms bias (§5.4). An upstream fix therefore needs a *new* fine-hop pass inside sonora — the same code
  as (a), plus a schema change, the developer's approval and sonora regression tests.
- (a) leaves sonora's external contract untouched and unblocks M3 now. It duplicates only one cheap feature (an onset
  envelope at a finer hop), not sonora's pipeline.
- Once (a) is proven on more songs, it can move upstream unchanged.

**(b) Proposed upstream change to sonora — for the developer's decision; not implemented.** Additive, so existing
consumers (the frontend) keep working; bump `schema` to `"sonora.analysis/1.1"`:

1. New top-level `rhythm` object:
   - `onsets`: `{"hop_s": 0.005805, "times": [...], "strength": [...], "low_strength": [...], "perc_strength": [...]}`
     from a hop-128 log-mel flux pass (new function next to `frame_features`, `features.py`), no backtracking.
   - `downbeat_phase` (already computed, `features.py:277`) and `downbeats` (= `beats[phase::4]`).
   - `beat_strengths` (onset strength at each beat; already sampled at `features.py:256`).
   - `beat_count, ibi_cv, tempo_variability` (already computed, `features.py:246, 307, 310`).
2. `loudness_momentary`: `{"hop_s": 0.1, "window_s": 0.4, "values": [...]}` (already computed, `loudness.py:168`).
3. Document the `loudness_curve` anchor: `values[i]` covers `[0.1 i, 0.1 i + 3]` s.
4. Bug fix: `structure.py:230` smooths with `np.convolve(..., mode="same")`, which zero-pads in the LUFS domain and
   creates a spurious `dynamic_drop` near 3 s on tracks that open quieter than about −12 LUFS. Pad with edge values
   before smoothing.
5. Bug fix: `scripts/download_models.py` fails with `CERTIFICATE_VERIFY_FAILED` on this machine; use the OS trust store
   (`truststore`) or `certifi`.

Size impact: about 3–6 onsets/s × 4 numbers plus 10 momentary values/s — roughly 30–50 KB per 3-minute track
`[ASSUMPTION]`, estimated from the counts in §5.5.

---

## 7. Open questions

1. **Game audio alignment.** FFmpeg and librosa agree on the MP3 start offset (0 samples), but whether Geometry Dash
   (FMOD) trims the MP3 encoder delay the same way is unknown. A ~25 ms disagreement would use the whole ±20 ms budget.
   `[ASSUMPTION]` Test at M3: a click-track level with one obstacle per beat, checked in game.
2. **Fine-onset accuracy on real music.** Only the synthetic track has ground truth (+5.5 ms bias). Test with 2–3
   real excerpts labelled by hand, or with tracks rendered from MIDI so onsets are known.
3. **Tempo changes.** The grid fit assumes a constant tempo. Needs a piecewise fit and a test track with a tempo change
   or rubato.
4. **Downbeat reliability on real music.** Verified only on the synthetic track. Test on tracks with annotated bars.
5. **Loudness-curve anchor.** sonora's own code uses three conventions (§3). Which does the developer intend? The
   answer goes into the upstream documentation fix.
6. **Upstream change (b).** Does the developer want sonora to export onsets, downbeats and momentary loudness (§6.2)?
   gd-maker does not need it for M3.
7. **Smart App Control blocks PyTorch.** CLAP does not matter for gameplay, but the same block (in gd-maker's venv too)
   will stop any PyTorch training or inference at M5. Options: the developer changes the setting (their decision; it is a
   security setting), WSL2/Docker, or a cloud machine. Decide before M5.
8. **Run time.** 21–69 s wall-clock per song (14–56 s inside the pipeline), dominated by process launches (§5.2). Fine for M3. If batch analysis is
   ever needed, calling `run_analysis` in one long-lived process would avoid repeated launches `[ASSUMPTION]`.
9. **Licence.** sonora's Essentia models are CC BY-NC-SA 4.0 (non-commercial); anything built on these outputs inherits
   that unless the models are swapped (`pipeline.py:470`, `[REPORTED sonora disclosures + MASTER_PROMPT §3.1]`).
   Record in `SPEC.md` constraints.
10. **Hop-128 false positives.** 52 extra onsets on the synthetic track (precision 0.74). The planner needs a
    strength or band filter; tune it on real tracks.
