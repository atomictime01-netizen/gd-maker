# THIRD_PARTY — reused code, data and models

Every reuse, fork or rebuild decision, with licence and attribution. Reasoning and evidence live in `docs/RESEARCH.md` (reuse/fork/rebuild table).

## Code

| Component | Source | Pinned revision | Licence | How we use it | Status |
|---|---|---|---|---|---|
| gd-levelgen | https://github.com/kholkink/gd-levelgen (Copyright (c) 2026 NoJokes (kholkink)) | `9496709` (2026-10-27) | MIT | Reference clone in `external/gd-levelgen` (git-ignored). **Decided (RESEARCH.md D-005/D-006):** vendor the codec and 2.2081 object tables at M1, and wrap the simulator (C++ core built locally with MSVC) at M2. The tokenizer is not reused. `gd_save.py` may be forked as an export fallback | Decided; vendoring at M1 |
| gdforge | https://github.com/hannesgook/gdforge (Copyright (c) 2025-2026 Hannes Göök) | `a3134f9` (2026-04-07) | MIT | Reference clone in `external/gdforge` (git-ignored). Reference only: `.gmd` key list, local song linking, an M3 comparison baseline. No code copied | Reference |
| gmdkit | https://github.com/UHDanke/gmdkit (PyPI `gmdkit`) | 1.0.1 (in `requirements-lock.txt`) | MIT | **Test dependency only**: `tests/test_gdlvl.py` reads our `.gdlvl` files with it as an independent check. Installed with `--no-deps`: its metadata lists the obsolete `typing` backport | In use (tests) |
| gdlvl.js sample | https://github.com/MegaCode111REAL/gdlvl.js `test/fixtures/sample.gdlvl` | `acf3f66` | **None stated** | Read once as a **format reference** for `.gdlvl` (plist keys, gzip layout) and for the default header of a new 2.209 level. Only the game's default values were taken (`configs/level_header_2.2091.json`); the file itself is not copied or redistributed. To be replaced by the developer's own export | Reference |

### Vendored files (`gdmaker/vendor/gdlevelgen/`)

From kholkink/gd-levelgen @ `9496709`, MIT, "Copyright (c) 2026 NoJokes (kholkink)". Its `LICENSE` is copied alongside. The code is unchanged except a two-line attribution header on each `.py` file.

| File | Source path | sha256 (data files) |
|---|---|---|
| `levelstring.py` | `gdgen/levelstring.py` | — |
| `objects.py` | `gdgen/objects.py` | — |
| `data/objects_2.2081.json` | `gdgen/data/objects_2.2081.json` | `c1cd99fb6eac2e56fbe88b41d5a7c08440afca2d0637dcce3947c8b8cc82fb76` |
| `data/object_keys_2.2081.tsv` | `re/keys/object_keys_2.2081.tsv` | `a51ce949e88d751cd42ad266dc1f748f421e31eb03e466ba804b9bc5526966b9` |

`scripts/m4_song_pilot.py` also imports gd-levelgen's `GDClient` (MIT) from `external/gd-levelgen` for rate-limited song-link lookups; nothing is copied. The music-library CDN address pattern comes from its `scripts/fetch_song_urls.py`.

Since 2026-11-30 `gdmaker/data/source.py` and `scripts/render_game_look.py` also import gd-levelgen's `gdgen/render.py` (MIT) from `external/gd-levelgen`: `VisualState`, `parse_colors` and `default_channels` to read a source level's colours at a point of the level, and `Renderer` to draw a level with the game's sprites (it reads the installed game's sprite sheets in place; nothing of the game is copied). Nothing of gd-levelgen is copied for this either.

The simulator itself is **not** vendored. `gdmaker.sim` imports it from `external/gd-levelgen` (wrap, don't fork; D-005), and `scripts/build_simcore.ps1` compiles its `gdsim.cpp` locally.
| sonora | Developer's own repo (`../sonora`) | `fa2d957` + uncommitted changes | Developer's own; its Essentia models are CC BY-NC-SA 4.0 | Called as an external tool (`analyse_file.py`); `result.json` is an external contract. **Changed once, with the developer's approval of 2026-11-30 ("Frontend and backend"), for the web tab:** new `backend/sonora/gdlevels.py` and `frontend/src/components/gd/GeometryDashTab.tsx`; five lines in `backend/sonora/main.py`; the tab entry in `frontend/src/components/analysis/AnalysisScreen.tsx`; types and calls appended to `frontend/src/lib/api.ts`. Nothing else in sonora may be changed without a new approval. Its interpreter also runs `gdmaker/music/supplement.py` when gd-maker's own cannot load scipy | In use |

Before vendoring or forking any file, copy its licence header and add a row here.

## Data

| Dataset | Source | Licence | Use |
|---|---|---|---|
| yusp48/geometry-dash-levels | Hugging Face | None stated | Research and training only. Never redistributed. Stored under `data/` (git-ignored) |
| Song features (289 songs, M4 pilot) | Audio from Newgrounds and RobTop's music-library CDN, found through RobTop's `getGJSongInfo` (one lookup per 4 s) | Each song is its author's copyright | Downloaded one at a time, reduced to beat and onset times (`data/songs/features/`, git-ignored), then **deleted**. No audio kept, nothing redistributed. Source recorded per song in `data/songs/pilot/urls.jsonl` |

## Models

| Model | Source | Licence | Use |
|---|---|---|---|
| Essentia models (via sonora) | MTG/Essentia | CC BY-NC-SA 4.0 | Anything depending on sonora's outputs is non-commercial unless these are swapped out |

## Audio

| Track | Source | Licence | Use |
|---|---|---|---|
| RAIZHELL — "Faster Phonk" | NCS, provided by the developer (`Downloads\`) | NCS terms (free use with credit) `[REPORTED file name; terms not checked]` | M3 test song; stays local |
| Werq, Volatile Reaction, Pixelland | Kevin MacLeod, incompetech.com (via sonora's test corpus) | CC BY 4.0 | M3 test songs; stays local (`sonora/backend/test-audio/`, `data/audio/`) |
| synthetic_128 | rendered by `scripts/make_synthetic_track.py` | our own | timing ground truth |

## Python libraries (beyond the standard scientific stack)

| Library | Version | Licence | Use |
|---|---|---|---|
| librosa | 1.0.0 | ISC `[REPORTED PyPI]` | supplementary onset detection (same recipe and pin as sonora) |


Test audio is CC-licensed and stays local (`data/`, or sonora's git-ignored `backend/test-audio/`). Never redistributed. Each track's source and licence is recorded in `docs/RESEARCH.md`.

### Services

| Service | Use | Data sent | Status |
|---|---|---|---|
| Pollinations.ai (through sonora's own client, free tier, no key) | Decoration (d1, d2): one request per level job to choose the look; one more on 2026-11-30 from the agent session for RAIZHELL's d2 design, same content | The song's measurements and mood labels as text (`design.song_summary`): no audio, title, artist or file name. Only when the developer picks the designed decoration in the web tab and sonora has this model configured (developer's choice 2026-11-30) | In use (web tab) |
| Kaggle (developer's account, free tier) | Training the M5b chunk model (`kaggle/m5b_chunk_model.py`, PyTorch as provided by Kaggle) | Private dataset `atomictime/gdmaker-chunks-v1`: chunks of dataset levels as integer sequences, no level IDs (developer's OK 2026-11-26). Nothing public | In use (M5b) |
