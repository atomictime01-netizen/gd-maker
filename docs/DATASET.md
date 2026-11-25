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

## 14. Statistics still to compute (M4)

Per-difficulty metrics on the filtered corpus; measured simulator pass rate on a sample of static levels; one early (2.2-heavy) and one late (≤2.0) 2026 shard to test the shard ↔ era mapping.
