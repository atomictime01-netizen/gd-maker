# DATASET — data card

Status: **M0 probe only; no training dataset built yet (M4).** Full evidence, commands and manifest: [research/datasets.md](research/datasets.md).

## 1. Sources

| Source | Revision | Status | Licence | Use |
|---|---|---|---|---|
| `yusp48/geometry-dash-levels` (Hugging Face) | `e85bb2c` | **Primary** | None stated | Research and training only. Never redistributed, never committed |
| `aqi-punks/geometry-dash-levels` | — | **Does not exist.** No user or org of that name on the Hub (authenticated and anonymous checks, 2026-11-22) | — | — |
| `kuzheren/*` (327-level set, 5k set, retro fork, tensor/tokenized sets) | various | Not used. Redundant or lossy. The retro-tokenized-v2 **dedup/split method** is worth copying | None, or self-declared over unlicensed data | Methods only |
| `EditorAI-Geode/editorai-training-data` | `70b50b3` | Not used | None | Weak supervision at most |
| `YLMJprojectadminister/GeometryDashEdition` | — | **Do not use** (unlicensed song audio) | None | — |

## 2. yusp48 subsets `[VERIFIED 2026-11-22 m0_dataset_probe.py]`

| | `2024_300k` | `2026_50k_rated` |
|---|---|---|
| Records | 330,925 | 53,183 |
| Size (full / `_nodata`) | ~43 GB / 273 MB | ~19 GB / 29 MB |
| Ordering | By likes, descending | Roughly by descending `level_id` (shard position ≈ era) |
| Rated | 12.2% | ≈100% (82.6% featured) |
| Era share | 2.1 53%, 2.0 28%, 1.7–1.9 14%, 2.2 4% | 2.1 50%, 2.2 35%, 2.0 8% |
| Platformer (`length == 5`) | 3,454 | 3,066 |

- **Overlap:** 39,888 of the 2026 level IDs (75%) are also in 2024. Together there are 344,220 unique levels.
- **No audio anywhere.** Levels reference songs only by ID (83–95% use custom songs).

### Schema differences (both verified on the full `_nodata` files)

- **2024:**
  - uses `level_name`, typed numbers, `difficulty_numerator`/`_denominator`;
  - has extra fields `password`, `extra_string`, `editor_time*`, `demon_difficulty`.
- **2026:**
  - uses `name`, numbers as strings (except `level_id`, an int), `difficulty_num`/`_den`;
  - `description` is base64;
  - has no `demon_difficulty`.

### Known data problems

- In 2024, `demon`, `auto`, `two_player`, `verified_coins` and `is_gauntlet` are **false for every record**. Demon status = `stars == 10`; demon tier = `demon_difficulty` where `stars == 10`.
- Metadata `objects` is 0 for almost all pre-2.1 levels and capped at 65,535. **Count objects after decoding.**
- `game_version` reflects the uploading client, not always the era: 47 levels have version ≤ 19 but ID > 60M.
- Upload dates are relative strings ("8 years"), measured from the scrape date.

## 3. Encoding

`level_string` = `urlsafe_base64(gzip(raw_level_text))` for all 7,399 decoded levels, including 146 from GD 1.0–1.6. There were 0 zlib, 0 plain-text and 0 decode errors. `[VERIFIED 2026-11-22 two full shards]`

## 4. Gameplay vs decoration

In a shard of 1,023 rated levels, **76% of objects are decoration**:
- solids 15%;
- hazards 3.7%;
- orbs, pads and portals together about 0.5%.

`[VERIFIED 2026-11-22]` The gameplay/decoration split for M4 uses the object table's types. Text and particle objects (914, 1586, 1700, 2065, 1615), which gd-levelgen labels as triggers, are overridden to decoration.

## 5. Simulator-friendliness (structural screen, not a pass rate)

Each tier is a stricter filter than the one before:
- **A:** no trigger the simulator doesn't run, no dual, not platformer.
- **A2:** like A, but unsupported triggers are allowed if they don't touch gameplay objects.
- **B:** the conservative estimate that gd-levelgen's simulator models the gameplay exactly.
- **C:** gameplay fully static.

Tier definitions: [research/datasets.md §7](research/datasets.md).

| Tier | 2026 rated shard (1,023) | 2024 shard (6,376) |
|---|---:|---:|
| A strict | 10.4% | 54.3% |
| A2 | 24.7% | 58.3% |
| **B conservative** | **12.5%** (featured 10.6%; 2.2-era only ~4%) | **45.7%** |
| C static gameplay | 1.8% | 36.0% |

- **Main blockers in rated levels:**
  - unsupported triggers acting on collidable groups (67%);
  - touch-triggered movers (52%);
  - logic triggers (35%);
  - **dual portals (29%)**.
- gd-levelgen's simulator code does **not** model dual mode, although its README says it does (`collide.py`, `gdsim.cpp`).
- These shares match gd-levelgen's reported 18% simulator completion on featured levels.

**Implication.** Rated 2.1/2.2 levels are mostly not simulator-friendly. A B-filtered, gameplay-only training corpus would be roughly 10–16% of rated levels (~6k from the 2026 subset `[ASSUMPTION — extrapolated from one mid-2.1 shard]`), plus a larger share of older and unrated 2024 levels. The real pass rate must be measured with the simulator at M2/M4.

## 6. Filters (draft for M4)

1. Exclude platformer (`length == 5`).
2. Deduplicate the two subsets on `level_id`. Group near-duplicates by `copied_id` and Jaccard similarity, and keep each group within one split (the kuzheren tokenized-v2 method).
3. Ignore metadata `objects`. Recount after decoding.
4. Keep tier B (or C for the strictest corpus). Strip decoration.
5. Split by creator / level ID so near-duplicates don't leak across splits.

## 7. Licence and ethics

- No licence is stated on any level dataset. They are other players' work.
- Use them for research and training only. Never commit, redistribute or surface level content or `password` fields.
- Song audio is copyrighted and is never stored from datasets.

## 8. Rebuild commands

M0 probe (from `gd-maker\`, project venv):
```text
.venv\Scripts\python.exe -I scripts\m0_dataset_probe.py fetch-meta
.venv\Scripts\python.exe -I scripts\m0_dataset_probe.py meta-stats
.venv\Scripts\python.exe -I scripts\m0_dataset_probe.py fetch-shards
.venv\Scripts\python.exe -I scripts\m0_dataset_probe.py scan-shards --workers 6
```
Full list and download manifest (sha256 per file): [research/datasets.md §10](research/datasets.md). The M4 build script replaces these.

M4 build (dataset v1, §12), from nothing (6.3 GB download, then 2 h 40 min):
```text
.venv\Scripts\python.exe -I scripts\m0_dataset_probe.py fetch-shards --shards 2026_50k_rated/levels-v2-00020.jsonl 2026_50k_rated/levels-v2-00024.jsonl 2026_50k_rated/levels-v2-00028.jsonl 2026_50k_rated/levels-v2-00032.jsonl
.venv\Scripts\python.exe -I scripts\m0_dataset_probe.py fetch-shards --shards 2024_300k/levels-v1-00003.jsonl 2024_300k/levels-v1-00013.jsonl 2024_300k/levels-v1-00023.jsonl 2024_300k/levels-v1-00033.jsonl
.venv\Scripts\python.exe -I scripts\m0_dataset_probe.py fetch-shards --shards 2024_300k/levels-v1-00043.jsonl 2024_300k/levels-v1-00053.jsonl 2024_300k/levels-v1-00063.jsonl
.venv\Scripts\python.exe -I scripts\build_dataset.py --name v1 --workers 4 --dev-size 300
```
The download is split in three because `fetch-shards` refuses more than 3 GB per call (a safety budget from M0); files already on disk are skipped. The build reads whatever shards are in `data\raw\yusp48\<subset>\`; the manifest records which.

## 9. Real levels vs our allow-list (M1)

Our generator allow-list is deliberately narrow: two solids (1, 40) and three spikes (8, 39, 103). Real levels mostly use other IDs with similar hitboxes, for example:
- solids 507, 94, 508, 468, 547, 579, 143, 583;
- hazards 61, 216, 1725, 218.

So only a few percent of real levels have *all* their gameplay inside the allow-list (1.9% of a 1,000-level random sample across both shards; 4.7% of the first 300 levels of the 2024 shard) `[VERIFIED 2026-11-22 scripts/m1_roundtrip_real.py]`.

For M4, map gameplay-equivalent objects (same category and hitbox) onto allow-listed ones instead of dropping those levels `[ASSUMPTION — check hitbox equality from the object table]`.

## 10. Playability study data (M2, 2026-11-22)

- **Extra downloads:** three more shards of `2026_50k_rated` (`levels-v2-00024`, `-00028`, `-00032`, about 500 MB each) were downloaded to `data/raw/yusp48/` at the same revision, for more easy levels.
  - Their sha256 values are in `runs/m2_playability_study/20261122-214408/manifest.json`.
  - Total local data is now about 3 GB.
- **Rated easy levels are scarce.** The four 2026 shards hold 57 easy (2★) and 155 normal (3★) non-platformer levels; the 2024 shard holds none.
- **Results:** RESEARCH.md §2.10.

## 11. Dataset v0: first build (M4, 2026-11-25)

- **Command:** `.venv\Scripts\python.exe -I scripts\build_dataset.py --name v0 --workers 5` (21 min).
- **Output:** `data/processed/v0/` (git-ignored): `train/val/test.jsonl.gz`, `dev.jsonl.gz`, `stats.json`, `manifest.json`.
- **Input:** the 4 local shards of `2026_50k_rated` (4,114 rated non-platformer levels).
- **Record format** (`gdmaker/data/extract.py`): one level per line.
  - Gameplay objects only, as rows `[t, x, y, cid, oid, rot, flip, scale]`.
  - `t` = song time through the speed portals plus `kA13`.
  - `cid` = canonical object: 549 gameplay IDs collapse into 198 classes (33 solid, 51 hazard hitbox classes).
  - Each record also carries start state, flags, labels (stars, band, mode share, objects per second), creator, song ID and a gameplay hash.
- **Splits:** by creator, hash-stable, 90/5/5. Copies go with their original's creator.

**Numbers** `[VERIFIED 2026-11-25 data/processed/v0/stats.json]`:

| | Levels |
|---|---:|
| Kept (1 had no gameplay objects; 0 decode errors; 0 exact duplicates) | 4,113 |
| train / val / test | 3,710 / 158 / 245 |
| With a custom song (2,258 distinct songs) | 4,085 |
| Simulator-friendly (`sim_friendly`) | 590 (14%) |
| **Fully static gameplay** (`static_gameplay`) | **53 (1.3%)** |
| Gameplay objects in total (median 6,800 per level) | 36.7 M |

**Why so few are static.** In rated 2.1/2.2 levels, the median level has **45–49% of its collidable objects in groups driven by position-changing triggers** (move, rotate, follow, scale…). Show/hide toggles are a negligible part (median 0.4%). `[VERIFIED: v0 flags; 400-level probe separating movers from toggles]`

| Position-moved share of collidables | Levels (of 4,113) | And no dual |
|---|---:|---:|
| 0 | 96 (2%) | 57 (1%) |
| ≤ 5% | 235 (6%) | 154 (4%) |
| ≤ 10% | 393 (10%) | 259 (6%) |
| ≤ 20% | 704 (17%) | 463 (11%) |

The first blockers per level: moving gameplay 1,361, dual 1,328, on-death trigger 482, other logic triggers 352.

**Consequences for M4** `[ASSUMPTION until measured]`:
1. **Rated modern levels alone give too little clean data:** about 4–10% usable, so roughly 2,000–5,000 of the 50,000.
2. **The `2024_300k` subset is the better source of static gameplay.** The M0 probe found 36% fully static there (older and simpler levels, mostly unrated but liked). One 0.69 GB shard holds about 2,300 static levels.
3. **Later option:** recover the true obstacle positions of moved objects with gd-levelgen's trigger engine (it runs move triggers), instead of dropping those levels.

## 12. Dataset v1: both level sets (M4, 2026-11-26)

- **Command (rebuild from scratch):** `.venv\Scripts\python.exe -I scripts\build_dataset.py --name v1 --workers 4 --dev-size 300` (2 h 40 min).
- **Input:** the 4 local `2026_50k_rated` shards (indices 20, 24, 28, 32) plus 7 of the 66 `2024_300k` shards (indices 3, 13, 23, 33, 43, 53, 63; 4.4 GB), at dataset revision `e85bb2c`. The manifest lists every input file with its sha256.
- **What changed in the script:** it reads both schemas, removes repeated `level_id`s (the rated copy wins), stores the `subset` per level, and adds an `unrated` band (stars = 0).
- **Output:** `data/processed/v1/` (git-ignored, 1.0 GB): `train/val/test.jsonl.gz`, `dev.jsonl.gz` (the first 300 static-gameplay training levels), `stats.json`, `manifest.json`.

**Numbers** `[VERIFIED 2026-11-26 data/processed/v1/stats.json and runs/v1_stats.log]`:

| | Levels |
|---|---:|
| Source levels read | 39,627 |
| Skipped: repeated `level_id` / platformer / no gameplay objects / same gameplay as another level / decode error | 491 / 357 / 515 / 657 / 1 |
| **Kept** | **38,454** |
| From `2026_50k_rated` / `2024_300k` | 4,113 / 34,341 |
| train / val / test (by creator; 28,241 creators) | 34,586 / 1,875 / 1,993 |
| With a custom song (6,351 distinct songs) | 32,837 |
| Simulator-friendly | 16,741 (44%) |
| **Fully static gameplay** | **12,171 (32%)**: 12,118 from `2024_300k`, 53 from the rated set |
| Static, train / val / test | 10,916 / 609 / 646 |
| Gameplay objects in total | 193 M |

Bands: unrated 30,597; harder 2,768; hard 2,108; demon 1,467; insane 1,017; normal 289; easy 105; auto 103. The `2024_300k` set is almost entirely unrated, so star ratings exist for about one level in five.

**Many static levels are tiny.** `[VERIFIED 2026-11-26 runs/v1_stats.log]`

| Static-gameplay levels | Count | Median length | Median gameplay objects |
|---|---:|---:|---:|
| All | 12,171 | 18 s (10% are under 4 s) | 549 |
| At least 30 s and 100 objects | 4,520 | 67 s | 2,302 |
| …and with a custom song | 2,980 | 64 s | 2,486 |

- **So the training set that counts is about 4,500 levels today**, not 12,000. A quality filter (length 30–300 s, at least 100 gameplay objects) belongs in the loader; it is not applied in the files yet.
- **A few levels have absurd lengths** (one object placed billions of units away makes the level "years" long). The same filter removes them; until then use medians, never sums.
- **Game versions of the static levels:** 2.1: 4,883; 2.0: 3,622; 1.9: 2,466; older: about 1,120; 2.2: 80.
- **Mode mix of the static levels (share of level time, mean):** cube 37%, wave 24%, ship 21%, UFO 8%, ball 5%, spider 3%, robot 2%.
- **Scaling up:** the 59 other `2024_300k` shards would add about 38,000 more levels of that quality `[ASSUMPTION: same yield per shard; the set is sorted by likes, so later shards may be weaker]`. That is a 39 GB download, above the 25 GB ask-first limit.

## 13. Song features (M4 pilot, 2026-11-26)

- `data/songs/features/<song id>.json.gz` (git-ignored, 2 MB in total): duration, tempo, downbeat phase, beat times, onset times, onset strength, low-band onset strength, source, byte size. 289 songs (11 of the 300 chosen are no longer on Newgrounds).
- `data/songs/pilot/`: `songs.json` (the 300 songs and their 348 levels), `urls.jsonl` (lookup result per song), `fetch.jsonl` (download and analysis result per song), `alignment.json` and `alignment_v1_all.json` (level↔song alignment per level).
- The audio itself was deleted after analysis and is not stored anywhere in this project.
- **Finding:** levels follow their songs only weakly at object level (RESEARCH §2.16). The features stay useful for evaluation, less so for training.

## 14. Pattern library v1 (M5a, 2026-11-26)

- **What it is:** short cube chunks cut from the static training levels of dataset v1, each measured alone in the simulator. Used by the pattern generator (`configs/generate_patterns.json`) and as training material for the chunk model.
- **Files** (`data/patterns/v1/`, git-ignored, about 1 MB, never redistributed):
  - `chunks.json.gz`: 5,750 distinct chunks with cells, width, exit rise, occurrences, number of levels and creators, up to 20 source level IDs, speeds seen;
  - `library.json`: the 2,829 chunks that are playable (easy), with press points, timing windows and length (schema `gdmaker.patterns/1`);
  - `rejected.json`: why each of the others was dropped; `reference.json`: shape statistics of real cube stretches (229 validation levels: 382 gameplay objects per 100 blocks); `manifest.json`.
- **Rebuild** (about 21 min in total; `measure` applies the no-press safety margin itself):
  ```text
  .venv\Scripts\python.exe -I scripts\m5_patterns.py mine --dataset v1 --name v1
  .venv\Scripts\python.exe -I scripts\m5_patterns.py measure --name v1 --workers 4
  ```
- **Input filter:** `static_gameplay`, 30 to 300 s, at least 100 gameplay objects (4,032 training levels).
- **Chunk rules:** cube mode, normal size, known normal gravity; cut at rest spots (3+ columns of flat floor with 4 free rows); at most 16 columns; only the 11 object classes block, slab, three spikes, yellow/pink/red orb and pad; nothing below the entry floor.
- **Numbers:** see RESEARCH §2.18. In short: 234 patterns were built by 3 or more creators and are the only ones placed in generated levels (D-014).
- **`library_purpose.json`** (`m5_patterns.py prune`, 10 min): the patterns of `library.json` with every object group removed that has no gameplay purpose (RESEARCH §2.20, §2.21), re-measured, identical ones merged: 1,446 patterns (1,027 with presses, 419 purposeful no-press ones). The library of the f1 and t1 configs.
- **`runs.json.gz`** (`m5_patterns.py mine`): 3,187 runs of consecutive chunks, each with level ID, creator, speed, and per item the raw chunk ID (or none for a drop), the height change and the length of the following flat floor.
- **`prune_map.json`** (`m5_patterns.py prune`): raw chunk ID → pattern ID in `library_purpose.json` ("" when nothing but flat floor was left).
- **Counts changed on 2026-11-26** when steps were added to the cutter: 21,316 chunks, 6,584 distinct, 3,274 playable (easy). The numbers above this line are from the first run of the same day.
- **From the chunk model** (`data/patterns/v1/kaggle/`, git-ignored): `generated_chunks.json` (23,199 sequences the model produced, downloaded from the private notebook), `generated_library.json` (the 1,254 of a 4,000 sample that are playable (easy), each with its similarity to the nearest one-off real chunk).
- **Licence and ethics:** as §7. The library holds fragments of other players' levels with their level IDs. It stays on this PC; anything sent elsewhere needs the developer's OK first.
- **Sent to Kaggle (developer's OK, 2026-11-26):** `kaggle/chunk_tokens.json` (0.78 MB; `m5_patterns.py export-tokens`): 5,328 chunks as integer sequences plus the vocabulary, without level IDs, creators or counts. It is the **private** dataset `atomictime/gdmaker-chunks-v1` (licence field "unknown"), used only by the private notebook that trains the chunk model. 317 chunks with a rare value and 105 longer than 128 tokens are left out.

## 15. Rated-only data (2026-11-26, D-016)

- **Raw:** all 39 files of `2026_50k_rated` are on disk (18 GB, 53,183 levels), plus the 7 `2024_300k` files as before.
- **Record change:** objects have a 9th column `moved` (1 = in a group a mover trigger targets). Records of datasets v0 and v1 have 8 columns.
- **Records also carry** `downloads`, `likes`, `featured`, `epic`.
- **`data/processed/r0`:** pilot from 4 rated files (4,113 levels, 16 min). **`data/processed/r1`:** all rated levels of both sets (`build_dataset.py --name r1 --subsets 2026_50k_rated 2024_300k --min-stars 1`), build started 2026-11-26.
- **The build now reads each level from its file inside the worker.** Holding every level string in memory does not fit in 16 GB once all rated files are used.
- **Libraries `data/patterns/r0`, `r1`:** as v1, but from levels with at least 1 star and 10,000 downloads, moving levels allowed, pieces with a moved object rejected, measured with band `sm`.

## 15b. Reference levels and the section dataset (2026-11-26, M5 redesign steps 2 and 3)

- **One more data file:** `2024_300k/levels-v1-00000.jsonl` (0.65 GB, the most downloaded levels of that set) was downloaded at the pinned revision, because it holds all 33 of the developer's reference levels ([research/reference_levels.md](research/reference_levels.md)). Dataset `r1` was not rebuilt with it; the section dataset does read it.
- **Official levels** are read from the installed game (`Resources\levels\<n>.txt`), never copied into `data/`.
- **Section dataset** `data/sections/<name>/` (git-ignored, never redistributed): `part-<subset>-<file>.jsonl.gz`, one level per line, schema `gdmaker.sections/1`; fields in M5_REDESIGN §17. `stats.json` and `manifest.json` are written when all parts are done or with `--stats`.
  - `s1`: the full build (45,711 rated, popular levels selected). **Finished 2026-11-28 22:00**, errors redone at 22:34. `[VERIFIED 2026-11-28 build_sections.py --stats]`
    - 45,647 level records, 30 of them still an error after the retry; 2,127,276 sections, of which 817,240 eligible (cube 396,652, ship 130,551, ball 90,927, ufo 87,899, robot 44,623, spider 34,264, wave 29,954, swing 2,370).
    - Main reasons a section is not eligible (a section can have several): slope 695,299; object moving while the player is near 679,147; rotate/follow/scale/area/keyframe 277,823; dual 121,723; rule-changing trigger 71,759.
    - Simulated 209,294 (tap modes): pass 150,156, fail 26,241, unknown 32,897.
    - Cube sections with required presses: 47,618 (46.0 hours of play, 179,659 presses; by band: auto 637, easy 767, normal 1,947, hard 11,160, harder 14,042, insane 8,716, demon 10,349). Press windows: p1 4 ms, p5 29 ms, p25 117 ms, median 225 ms. 2,618 not retimed.
    - Build time: 737,656 core-seconds (about 205 core-hours; 4 workers).
  - A record with an `error` field holds no sections. It is not a statement about the level: 134 levels of the second part failed while the PC was out of memory. `build_sections.py --retry-errors` redoes them (M5_REDESIGN §17); in `s1` it brought 191 errors down to 30.
  - `ref_official`: official levels 1 to 3. `ref_candidates`: the 33 reference levels.
- **Selection** is made from the metadata-only files (stars at least 1, downloads at least 10,000, no platformer levels); a level ID is taken once, from the rated set first. **Splits** by creator with the rule of `build_dataset.py`; a level's split here can differ from `r1` for copies whose original is not in `r1`.
- **Training file of the section model** (`scripts/export_section_tokens.py` -> `data/sections/s1/kaggle/section_tokens.json`, schema `gdmaker.section_tokens/1`; uploaded only as the PRIVATE Kaggle dataset `atomictime/gdmaker-sections-s1`, licence unknown). Filters since 2026-11-27 (run R, M5_REDESIGN §18):
  - **Sections with an empty layout are left out.** One rated 5-star level is 759,352 blocks long; it gave 11,360 cube sections, 11,327 of them empty, which was 23% of the 14-part file's training sequences `[VERIFIED 2026-11-27]`.
  - **At most 200 sections per level** (a random choice when a level has more), so that no single level dominates.
  - Run R's file (28 data files, 2026-11-27 23:30): 25,156 levels, 104,828 eligible cube sections; left out 14,910 empty, 9,980 longer than 1,024 words, 5,010 not expressible, 102 over the per-level cap, 2,781 for a rare word. 68,521 training sequences (20.2 M words; 31,808 with a jump list; median 220 words), half model 34,392 (10.2 M words); 3,332 validation sequences, 625 of them ask for at least one press; vocabulary 3,125 words.

## 15c. Copy index (2026-11-29, copy mode, D-018)

- **File:** `data/sections/s1/copy_index.json.gz` (git-ignored, never redistributed), schema `gdmaker.copy_index/1`, written by `scripts/build_copy_index.py --name s1` in about 3 minutes (most of it reading the parts; the replays take 31 s with 4 workers).
- **Record per section:** `key` (level id : section index), `level_id`, `source` (the original's ID when the level is a copy), `creator`, `stars`, `band`, `fix` (the level's two physics-fix flags), `length` (units), `seconds`, `spawn_y` (world y of the entry), `presses` [x where the comfortable press starts, ticks held, window ms], `rects` and `objects` as in the section dataset (hazards rewritten as their allow-listed hitbox twin; the portal that opened the section dropped), `rests` [x from, x to, world y]: where the player stands with the button up, and `path_y` [lowest, highest world y of the player's centre].
- **Filters** in M5_REDESIGN §19. First build `[VERIFIED 2026-11-29]`: 3,645 candidates replayed; kept 2,898 sections from 1,544 levels (1,543 sources), 933 with presses; 4.95 hours of play. Dropped: other speed/size/gravity 75,763; hazard without an allowed twin 9,333 (most often: ground spikes of other shapes, saw blades); press under 70 ms 5,164; portal inside 4,803; gravity-flipping orb or pad 2,729; teleport/passable/multi-activate key 830; replay of the stored presses dies 685; slope 495; scaled hazard 469; hazard off the 90-degree grid 338.
- **Hitbox twins** (same size and hitbox share in the object table): 144, 177, 216, 3034 -> spike 8; 205, 217 -> half spike 39; 145, 218 -> small spike 103; with the pending ground spikes, 1715 -> 9 and 446, 1719, 1728 -> 61 `[VERIFIED 2026-11-29 hitbox_twins((9, 61))]`.

## 15d. Mode indexes: ship, UFO, wave, ball, spider, robot (2026-11-30, copy mode)

The first ship index described below (670 sections, allowed hitbox twins only) was replaced the same day by `scripts/build_mode_index.py`, one index per portal mode with wider object rules: ship 1,688 sections (1,232 levels), UFO 381 (308), wave 75 (59), ball 409 (398), spider 12, robot 18; files `copy_index_<mode>.json.gz`, schema `gdmaker.copy_index_mode/1`. Fields as below, plus `mode`, `gravity` (the section can turn gravity over), `verified` ("flown" or "trust"), `presses` for tap modes; `stats.pending_ids` lists the object classes not on the allow-list. Table and rules: M5_REDESIGN §19 "All portal modes".

### The first ship index

- **File:** `data/sections/s1/copy_index_ship.json.gz` (git-ignored, never redistributed), schema `gdmaker.copy_index_ship/1`, written by `scripts/build_ship_index.py --name s1 --fly --time-limit 20` in about 8 minutes (422 s of flying with 4 workers).
- **Record per section:** `key`, `level_id`, `source`, `creator`, `stars`, `band`, `fix`, `length`, `seconds`, `portal_y` (level y of the ship portal that opened the ship part), `starts_at_portal`, `bottom` (level y of the corridor's bottom in the source level), `rects` and `objects` clipped to the corridor (source coordinates, x from the section start), `gap_blocks` (tightest squeeze), `flown`, and for flown sections `entry_y`, `exit_y`, `holds`.
- **First build** `[VERIFIED 2026-11-30]`: 734 candidates after the static filters, 61 tighter than 2 blocks, 3 undecided by the search, **670 kept from 486 levels** (517 flown and passed; 153 continuations of a ship part, not flown; 1.1 hours; by band: hard 249, harder 140, normal 104, insane 71, easy 59, demon 33, auto 14; median tightest squeeze 3.0 blocks). Filters and what they dropped: M5_REDESIGN §19 "Ship stretches copied too".

## 15b. Two-stage s7 training examples (TASK-003, 2026-12-15)

`scripts/export_pathgrid_data.py` -> `data/learned/<name>/` (git-ignored, local only): `model_config.json`,
`train_NNN.npz` / `val_NNN.npz` (`gdmaker/learned/dataset_v2.pack`: `cond` [N,10], `yq0`, `fix` (level physics
settings), `s1_off`/`dy`/`act` (steps), `s2_off` + `solid`/`pin`/`var`/`rot`/`fx`/`fy`/`size` [columns, 40] uint8),
`export_summary.json`. Sources: cube sections the build played (`sim == "pass"`, own spawn height) and ship sections
that start at their own portal (flown from its height). Dropped: band "auto", longer than 256 steps, not played, any pin
outside `runs/learned/pin_vocab_s7.json`. Split by creator (`dataset_v2.creator_split`, one creator in ten to val). No
level ID, name or creator is written. Uploading it anywhere needs the developer's OK first (CLAUDE.md). Schema and
measured smoke numbers: LEARNED_DESIGN_PLAN §11.

**Exporter changes of 2026-12-18** (another agent's session, `docs/ASTRA_RUN.md` "Data experiments"): section
seconds now come from the section's own speed (they assumed 1x before, only where a section stored no `seconds`);
`--bands` limits an export to some bands; `--smooth-intensity` replaces the per-level intensity rank by a
within-mode comparison that keeps near ties together and stores `activity` and `transition_source` per example;
`--reserve-test` sets about one ninth of the training creators aside as a test split for a model trained from
scratch; an output folder that already holds shards is refused. `[REPORTED]` A low-band export
(`data/learned/astra_low_cpp`: 603 easy + 1,000 normal levels, no per-level cap, 1,349 train / 193 val examples, 469
creators, no overlap) exists as an experiment. It overlaps v1's levels: never join the two. v1 itself is unchanged
and is what is on Kaggle.

**v2 export of 2026-12-18/19** (TASK-008; `data/learned/s7_v2/`; uploaded on 2026-12-19 with the developer's OK as the private Kaggle dataset
`atomictime/gdmaker-s7-v2`, licence unknown, after `pathgrid_export_check.py` passed) `[VERIFIED 2026-12-19
export_summary.json + scripts/pathgrid_export_check.py]`: 3,500 levels a band and 12 sections a level allowed;
16,557 levels read (all 603 easy and 1,954 normal ones, 3,500 of each other band), **17,312 train + 1,801 val
examples** (cube 13,892, ship 5,221) from 3,050 + 324 creators, none in both splits; 5 train shards and 1 val
shard, 4.52 MB compressed, 725 MB packed in the trainer's memory. Same schema, sources, drops and creator split
as v1, so it contains v1's levels: never join the two. `scripts/pathgrid_export_check.py` is the check an export
must pass before an upload is asked for (no identity or path anywhere in the folder, every value inside the
model's classes, counts per condition, a load as the trainer does it). Numbers and limits: LEARNED_DESIGN_PLAN §14.

## 16. Statistics still to compute (M4)

Per-difficulty metrics on the filtered corpus; measured simulator pass rate on a sample of static levels; one early (2.2-heavy) and one late (≤2.0) 2026 shard to test the shard ↔ era mapping.
