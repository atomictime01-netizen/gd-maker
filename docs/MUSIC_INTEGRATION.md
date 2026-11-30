# MUSIC_INTEGRATION — contract with sonora

Status: **adapter built (M3, 2026-11-23):**
- `gdmaker/music/adapter.py`: `build_timeline(result.json, audio) -> MusicTimeline`;
- `gdmaker/music/supplement.py`: the labelled supplementary step.

M0 findings below still hold. Full evidence, with file:line citations into sonora at `fa2d957`, is in [research/sonora.md](research/sonora.md).

## 1. How we get the analysis

- Command (run with sonora's own venv, from the sonora repo):
  `backend\.venv\Scripts\python.exe backend\scripts\analyse_file.py <audio> --mode deep --out <dir>` → `<dir>/result.json` `[VERIFIED 2026-11-22, 18 runs]`
- **Deep mode only.** Quick mode returns `sections: []` and `events: []`. `[VERIFIED 2026-11-22 fixtures]`
- CLAP (PyTorch) is blocked by Smart App Control on the dev PC. sonora skips it cleanly, and no gameplay-relevant field depends on it. `[VERIFIED 2026-11-22 code read clap.py:40-48 + runs]`
- Wall time is 21–69 s per song, mostly process start-up. `[VERIFIED 2026-11-22]`
- sonora is read-only from this project. Upstream changes need the developer's approval (§6).

## 2. Schema handling

- `result.json` declares `"schema": "sonora.analysis/1"` (`pipeline.py:31`). The adapter accepts exactly this value and **fails loudly** on any other (SPEC FR-3).
- We record `schema`, `engine.version` and `analysis.config` in every run manifest.

## 3. Fields used (planned)

| sonora field | Type / resolution | Use in gd-maker | Caveat |
|---|---|---|---|
| `track.duration` | s | Level length | — |
| `beats` | list of s, quantised to 23.22 ms frames | Beat grid (after refinement, §5) | About +18 ms late on average; only 61% within ±20 ms on the synthetic track `[VERIFIED 2026-11-22]` |
| `fingerprint.bpm` | float | **Not used for the grid.** Sanity check only | Lag-quantised: 128 BPM is reported as 129.2. Fit tempo from `beats` |
| `fingerprint.syncopation`, `rhythmic_complexity`, `onset_rate_per_s`, `groove_pattern_16` | global scalars / 16-step pattern | Style and density priors | — |
| `scores.energy`, `danceability`, `emotional_intensity` | 0–100 global | Global intensity / difficulty priors | — |
| `sections[]` (deep) | 0.5 s boundary grid; `label`, `energy`, `intensity`, `loudness_lufs` | Section plan: mode changes at boundaries, per-section density | Boundaries can be off by 0.5 s (and −3.5 s at a drop riser). Snap them to downbeats |
| `events[]` (deep) | `time`, `type`, `magnitude` | Drop/peak candidates (`energy_surge`, `rhythmic_entrance`, `instrumentation_change`, `emotional_peak`) | A false `dynamic_drop` at ~3.0 s on quiet openings (smoothing bug, `structure.py:230`). Ignore `dynamic_drop` before 4 s |
| `loudness_curve` | 0.1 s hop, 3 s window, LUFS | Intensity curve, drop refinement | **Anchor:** we treat `values[i]` as timed at the window **end** (`0.1·i + 3.0` s). That located both steps on the synthetic track with 0.0 s error. sonora's own code uses three different anchors |
| `timeline` (deep) | 6 s windows, 3 s hop | Coarse energy/valence arcs for pacing | Too coarse for placement |

Not used: moods, styles, instrumentation, narrative, explanation, visuals (possible later for theming/decoration).

## 4. Time-resolution gap

| Gameplay need | Target | sonora gives | Gap |
|---|---|---|---|
| Accent / onset times with strength | ±20 ms | Nothing per onset (only rates) | **Missing** |
| Beat grid | ±20 ms | `beats`, +18 ms bias | Needs refinement |
| Downbeats | Correct bar phase | Computed internally, not exported | **Missing** |
| Section boundaries | On a bar line | 0.5 s grid | Snap to downbeats |
| Drop times | Exact downbeat | No drop field | Derive from fused candidates |

## 5. Decision: close the gap with a supplementary step in gd-maker (route a)

**Context.** Gameplay needs ±20 ms onsets and downbeats. sonora doesn't export them.

**Options.**
- (a) A clearly labelled supplementary step inside gd-maker.
- (b) An upstream sonora change.

**Evidence.** On the synthetic 128 BPM track `[VERIFIED 2026-11-22 scripts/measure_sonora_timing.py]`:
- sonora's own onset recipe at a 5.8 ms hop (128 samples) found 88% of true onsets, all within ±20 ms (+5.5 ms bias).
- Snapping sonora's beats to those onsets brought beats from 61% to 98% within ±20 ms.
- Exporting sonora's internal 23 ms onsets would reach only 59%. So (b) needs the same new code, plus a schema change and sonora's regression tests.

**Decision.** (a) for M3. Planned module: `gdmaker/music/supplement.py`, labelled "supplementary". Steps:
1. Decode the audio exactly as sonora does (FFmpeg → 22,050 Hz mono float32).
2. Detect fine onsets (log-mel flux at hop 128) with their band strengths.
3. Refine the beat grid: fit tempo to `beats`, then remove latency by snapping to onsets.
4. Find downbeats (phase of the strongest low-band onsets).
5. Build the accent list with grid positions.
6. Find drops: fuse candidates, refine them on the loudness curve, snap to downbeats.

This adds one extra decode and STFT, a few seconds per song. librosa, numba and llvmlite load under Smart App Control. `[VERIFIED 2026-11-22]`

**Revisit if:**
- the developer approves the upstream change (b) in [research/sonora.md §6.2](research/sonora.md) — the code can move upstream unchanged; or
- real-music tests show the fine onsets don't meet ±20 ms.

## 6. Proposed upstream change (needs the developer's approval; not implemented)

Proposed as an additive `sonora.analysis/1.1`:
- export a `rhythm` object (fine onsets, downbeats, beat strengths, tempo stability);
- export momentary loudness;
- document the `loudness_curve` anchor;
- fix the false `dynamic_drop` near 3 s;
- fix the `download_models.py` certificate error.

Details: [research/sonora.md §6.2](research/sonora.md). Not needed for M3.

## 7. Music → gameplay mapping (design input for M3)

From sonora's Resonance Run generator (`frontend/src/lib/game/level.ts`, `drops.ts`; [research/sonora.md §4](research/sonora.md)):
- **Keep:**
  - phrase-based action budgets from an intensity blend;
  - accent ranking with downbeat bonuses;
  - drop candidates fused from events, section starts and loudness rises, then snapped to the beat grid;
  - vehicle choice from musical character;
  - difficulty expressed as density.
- **Replace:**
  - accents taken from the 3 s loudness curve (too coarse);
  - tempo-scaled jump physics (GD physics is fixed — map tempo to GD speed and spacing instead);
  - hover/coyote mechanics;
  - seconds as x (GD needs units, through speed portals).

## 7b. What the adapter produces (built)

`MusicTimeline` fields:
- **Timing:** `duration`, `tempo_bpm` (median beat period of the refined beats), `beat_period`.
- **Grid:** `beats` (refined), `downbeats` (`beats[phase::4]`).
- **Onsets:** `onset_times` / `onset_strength` / `onset_low` (hop 128, 5.8 ms).
- **Structure:** `sections` (start, end, label, energy, intensity, loudness).
- **Loudness:** `loud_t` / `loud_v` (loudness curve, window-end anchor, normalised 5th–95th percentile to 0–1).
- **Drops:** section starts ≥ 2 LU louder than the section before, plus `energy_surge` events, snapped to downbeats.
- **Helpers:** `intensity(t)`, `accent(t)`.

Measured `[VERIFIED 2026-11-23]`:
- **Synthetic 128 BPM track:** refined beats 100% within ±20 ms of the truth (median +3.8 ms).
- **RAIZHELL (NCS phonk, 127 s):**
  - tempo 122.95 BPM (sonora `bpm` 123.05);
  - sonora's beats moved by −17.4 ms (median snap), matching the known +18 ms lateness;
  - 65 downbeats, 304 onsets;
  - drops at 16.4 s and 76.9 s;
  - about 8 s for decode + onsets.

**Run order:** sonora is run once per audio file (cached by sha256 under `data/sonora_runs/<hash>/deep/`), then the supplementary step decodes the same file again.

## 7c. Features without sonora (M4 song pilot)

`gdmaker.music.supplement.standalone(audio) -> (Supplement, duration)` computes the same beat grid and onsets directly from the audio (librosa beat tracker on the same onset envelope), with no sonora run. It exists so hundreds of dataset songs can be analysed in seconds each; sonora's sections, loudness and events are **not** produced. On our test songs its beats match the sonora-based ones within 1 ms `[VERIFIED 2026-11-25]`. `scripts/m4_song_pilot.py fetch` stores, per song: duration, tempo, downbeat phase, beats, onset times, onset strength, low-band onset strength.

Result of pairing 289 songs with real levels: object positions follow onsets only weakly (RESEARCH §2.16, D-013). Fine sync therefore stays the job of the planner and placement step.

## 7d. Two additions of 2026-11-30

- **The supplement may run under sonora's interpreter.** On the dev PC Smart App Control began to refuse scipy's compiled files in gd-maker's own environment for good (a reinstall of the same pinned version and a copy outside OneDrive were refused too; the same files load from sonora's environment). `supplement.compute` now tests the imports and, when they fail, runs this very file with `<sonora>\backend\.venv` (`_compute_elsewhere`): same code, same numbers, nothing in sonora is changed or imported.
- **Fields the decoration designer reads** `[VERIFIED 2026-11-30 on two result.json files, one quick, one deep]`: `scores.<energy|danceability|valence|acousticness|emotional_intensity>.value` (0-100), `moods[].{id, name, score}`, `model_outputs.classifier_probabilities.mood_*`, `fingerprint.{key, mode, bpm}`, `styles[].{genre, style}`, `timeline.curves.energy`, `sections[].{start, end, label}`, `track.duration`. Missing fields fall back to neutral values (`design.song_facts`). **What leaves the machine:** only when the developer's sonora has a language model configured, `design.song_summary` (those numbers and labels; no audio, title, artist or file name) goes to that model once per job.

- **Downbeats place background shapes** (decoration d2, 2026-11-30): large background shapes stand on bar lines, taken from `MusicTimeline.downbeats` (every 4th, 2nd or every bar). They are decoration behind the play: a wrong downbeat phase shifts a shape by a beat and changes nothing the player must do.

## 8. Open items

1. **Game audio alignment.** Does GD (FMOD) trim MP3 encoder delay the same way FFmpeg does? A ~25 ms disagreement would use up the whole budget. Test at M3 with a click-track level in-game. `[ASSUMPTION]`
2. Fine-onset accuracy on real music (only the synthetic track has ground truth).
3. Tempo changes: needs a piecewise grid fit and a test track.
4. Downbeat reliability on real music.
5. False positives in the hop-128 onsets (precision 0.74 on the synthetic track): the planner needs a strength/band filter.

## 9. Test fixtures

`tests/fixtures/sonora/` (real sonora output, 91–145 KB each) `[VERIFIED 2026-11-22]`:

| Fixture | Audio source | Licence |
|---|---|---|
| `werq_deep.json`, `werq_quick.json` | "Werq", Kevin MacLeod (incompetech.com) | CC BY 4.0 |
| `volatile_reaction_deep.json`, `volatile_reaction_quick.json` | "Volatile Reaction", Kevin MacLeod (incompetech.com) | CC BY 4.0 |
| `synthetic_128_deep.json`, `synthetic_128_quick.json`, `synthetic_128_truth.json` | Rendered by `scripts/make_synthetic_track.py` (known beats, section change at 8.0 s, drop at 23.0 s) | Our own |

The audio itself stays out of git: real tracks in sonora's git-ignored `backend/test-audio/`, synthetic WAV in `data/audio/`.
